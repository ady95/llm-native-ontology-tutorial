"""GraphDB Free에 제조 온톨로지를 올리고 추론·일관성 검사·SHACL 검증을 실측한다 — 15장.

    docker compose --profile graphdb up -d graphdb     # secrets/graphdb.license 필요
    python implementations/06_rdf_owl/build_rdf.py     # data/mfg-data.ttl
    python implementations/06_rdf_owl/graphdb_lab.py [e1 e2 e3 e4 e5]   → results/graphdb_<시각>.json

e1 규칙셋별 적재와 추론 (empty, rdfs-optimized, owl2-rl-optimized), hasKey 예제
e2 증분 갱신: 트리플을 넣고 지울 때 추론 결과가 따라오는가
e3 일관성 검사: 13장 오류 6종을 트랜잭션으로 넣어 본다
e4 SHACL 저장소: 셰이프를 건 저장소에 데이터와 오류를 넣어 본다
e5 14-1의 SPARQL 질의를 GraphDB와 rdflib에 보내 답과 시간을 비교한다
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from rdflib import RDF, Graph, Namespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
from benchmark.evaluators.seed_v0 import f1, truth  # noqa: E402
from owl_demo import SCENARIOS, TBOX  # noqa: E402
from owl_reason import faults  # noqa: E402

URL = os.getenv("GRAPHDB_URL", "http://localhost:7200")
SH = Namespace("http://www.w3.org/ns/shacl#")
SHAPE_GRAPH = "http://rdf4j.org/schema/rdf4j#SHACLShapeGraph"
FILES = ["ontology/mfg.ttl", "ontology/mfg-owl.ttl", "data/mfg-data.ttl"]
PREFIX = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""


# ---------- HTTP ----------

def http(method: str, path: str, data: bytes | None = None, ctype: str | None = None,
         accept: str | None = None) -> tuple[int, str, float]:
    req = urllib.request.Request(URL + path, data=data, method=method)
    if ctype:
        req.add_header("Content-Type", ctype)
    if accept:
        req.add_header("Accept", accept)
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            body = r.read().decode("utf-8", "replace")
            code = r.status
    except urllib.error.HTTPError as e:
        body, code = e.read().decode("utf-8", "replace"), e.code
    return code, body, round(time.perf_counter() - t, 2)


def repo_config(rid: str, ruleset: str, consistency: bool, same_as: bool, shacl: bool) -> str:
    graphdb = f"""sail:sailType "graphdb:Sail" ;
            graphdb:ruleset "{ruleset}" ;
            graphdb:disable-sameAs "{str(not same_as).lower()}" ;
            graphdb:check-for-inconsistencies "{str(consistency).lower()}" """
    sail = (f"""sail:sailType "rdf4j:ShaclSail" ;
        shacl:rdfsSubClassReasoning "true" ;
        shacl:validationEnabled "true" ;
        sail:delegate [ {graphdb} ]""" if shacl else graphdb)
    return f"""@prefix rep: <http://www.openrdf.org/config/repository#> .
@prefix sr: <http://www.openrdf.org/config/repository/sail#> .
@prefix sail: <http://www.openrdf.org/config/sail#> .
@prefix graphdb: <http://www.ontotext.com/config/graphdb#> .
@prefix shacl: <http://rdf4j.org/config/sail/shacl#> .
[] a rep:Repository ; rep:repositoryID "{rid}" ;
   rep:repositoryImpl [ rep:repositoryType "graphdb:SailRepository" ;
     sr:sailImpl [ {sail} ] ] .
"""


def create_repo(rid: str, ruleset: str = "empty", consistency: bool = False, same_as: bool = True,
                shacl: bool = False) -> None:
    http("DELETE", f"/rest/repositories/{rid}")
    boundary = "----mfg"
    cfg = repo_config(rid, ruleset, consistency, same_as, shacl)
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"config\"; filename=\"c.ttl\"\r\n"
            f"Content-Type: text/turtle\r\n\r\n{cfg}\r\n--{boundary}--\r\n").encode("utf-8")
    code, msg, _ = http("POST", "/rest/repositories", body, f"multipart/form-data; boundary={boundary}")
    if code not in (200, 201):
        raise RuntimeError(f"저장소 생성 실패 {code}: {msg[:300]}")


def drop(rid: str) -> None:
    """Free 라이선스는 저장소 5개까지만 허용하므로 실험이 끝난 저장소는 지운다."""
    http("DELETE", f"/rest/repositories/{rid}")


def load(rid: str, ttl: str, graph: str | None = None) -> dict:
    q = "?context=" + urllib.parse.quote(f"<{graph}>") if graph else ""
    code, msg, sec = http("POST", f"/repositories/{rid}/statements{q}", ttl.encode("utf-8"), "text/turtle")
    return {"ok": code in (200, 204), "code": code, "seconds": sec, "message": msg[:400]}


def update(rid: str, sparql: str) -> dict:
    code, msg, sec = http("POST", f"/repositories/{rid}/statements",
                          urllib.parse.urlencode({"update": PREFIX + sparql}).encode(),
                          "application/x-www-form-urlencoded")
    return {"ok": code in (200, 204), "code": code, "seconds": sec, "message": msg[:400]}


def select(rid: str, sparql: str) -> list[list[str]]:
    code, body, _ = http("POST", f"/repositories/{rid}",
                         urllib.parse.urlencode({"query": PREFIX + sparql}).encode(),
                         "application/x-www-form-urlencoded", "application/sparql-results+json")
    if code != 200:
        raise RuntimeError(f"질의 실패 {code}: {body[:300]}")
    res = json.loads(body)
    names = res["head"]["vars"]
    return [[b.get(v, {}).get("value") for v in names] for b in res["results"]["bindings"]]


def ask(rid: str, where: str) -> bool:
    # 변수 없는 패턴에 COUNT(*)를 쓰면 GraphDB 11.5.3은 0을 돌려준다(실측). 참·거짓은 ASK로 묻는다.
    code, body, _ = http("POST", f"/repositories/{rid}",
                         urllib.parse.urlencode({"query": PREFIX + f"ASK {{ {where} }}"}).encode(),
                         "application/x-www-form-urlencoded", "application/sparql-results+json")
    if code != 200:
        raise RuntimeError(f"질의 실패 {code}: {body[:300]}")
    return json.loads(body)["boolean"]


def count(rid: str, where: str, frm: str = "") -> int:
    return int(select(rid, f"SELECT (COUNT(*) AS ?n) {frm} WHERE {{ {where} }}")[0][0])


def read(path: str) -> str:
    return (HERE / path).read_text(encoding="utf-8")


def triples_text(triples) -> str:
    return " .\n".join(" ".join(t.n3() for t in tr) for tr in triples) + (" ." if triples else "")


Q_L2_01 = """SELECT DISTINCT ?eq WHERE {
  ?e mfg:code ?eq ; mfg:inLine/mfg:inFactory/mfg:erpCode "F100" ;
     mfg:currentAsset/mfg:hasComponent/mfg:code "SM-200" .
  FILTER (?eq != "E-101") }"""


# ---------- e1 규칙셋 ----------

def e1() -> dict:
    out = {}
    exp = {e for e in truth()["sm200_users"]["true"] if len(e) == 5 and e[2] in "1234" and e != "E-101"}
    for rs in ("empty", "rdfs-optimized", "owl2-rl-optimized"):
        rid = f"mfg-{rs}"
        create_repo(rid, rs, same_as=True)
        loads = [load(rid, read(f)) for f in FILES]
        r = {"load_seconds": round(sum(x["seconds"] for x in loads), 2), "load_ok": all(x["ok"] for x in loads),
             "explicit": count(rid, "?s ?p ?o", "FROM <http://www.ontotext.com/explicit>"),
             "implicit": count(rid, "?s ?p ?o", "FROM <http://www.ontotext.com/implicit>")}
        for cls in ("Equipment", "Robot", "RetiredAsset", "ReplacedAsset", "HighCostOrder"):
            r[cls] = count(rid, f"?x a mfg:{cls}")
        r["locatedIn"] = count(rid, "?e mfg:locatedIn ?f")
        r["sameAs_pairs"] = count(rid, "?a owl:sameAs ?b FILTER (?a != ?b)")
        t = time.perf_counter()
        found = {x[0] for x in select(rid, Q_L2_01)}
        r["Q-L2-01_f1"] = round(f1(found, exp), 3)
        r["Q-L2-01_ms"] = round((time.perf_counter() - t) * 1000, 1)
        out[rs] = r
        print("e1", rs, json.dumps(r, ensure_ascii=False))

    # 13-2 시나리오 5: hasKey (owlrl 7.6.2는 코드가 다른 개체까지 합쳤다)
    create_repo("mfg-haskey", "owl2-rl-optimized", same_as=True)
    load("mfg-haskey", TBOX + SCENARIOS["5 hasKey로 출처가 다른 개체 합치기"])
    out["hasKey"] = [f"{a.rsplit('/', 1)[-1]} = {b.rsplit('/', 1)[-1]}" for a, b in select(
        "mfg-haskey", "SELECT ?a ?b WHERE { ?a owl:sameAs ?b FILTER (STR(?a) < STR(?b)) }")]
    print("e1 hasKey", out["hasKey"])

    # 날짜 연산 지원 여부 (14-1)
    try:
        out["date_arith"] = select("mfg-empty", 'SELECT ("2026-11-30T00:00:00"^^xsd:dateTime - '
                                                '"P90D"^^xsd:dayTimeDuration AS ?d) WHERE {}')
    except RuntimeError as e:
        out["date_arith"] = f"오류: {str(e)[:200]}"
    print("e1 date", out["date_arith"])
    for rid in ("mfg-haskey", "mfg-empty", "mfg-rdfs-optimized"):
        drop(rid)  # mfg-owl2-rl-optimized는 e2에서 쓴다
    return out


# ---------- e2 증분 갱신 ----------

def e2() -> dict:
    rid = "mfg-owl2-rl-optimized"
    if http("GET", f"/repositories/{rid}/size")[0] != 200:  # e2만 따로 돌릴 때
        create_repo(rid, "owl2-rl-optimized")
        for f in FILES:
            load(rid, read(f))
    new = """equipment:E-999 a mfg:Conveyor ; mfg:code "E-999" ; mfg:inLine line:L-03 ."""
    pre = """PREFIX equipment: <https://example.org/ai-mfg/id/equipment/>
PREFIX line: <https://example.org/ai-mfg/id/line/>
"""
    q_loc = """SELECT ?f WHERE { <https://example.org/ai-mfg/id/equipment/E-999> mfg:locatedIn/mfg:code ?f }"""
    out = {"insert": update(rid, pre + f"INSERT DATA {{ {new} }}")}
    out["after_insert"] = {"locatedIn": select(rid, q_loc),
                           "is_equipment": ask(rid, "<https://example.org/ai-mfg/id/equipment/E-999> a mfg:Equipment")}
    out["delete"] = update(rid, pre + f"DELETE DATA {{ {new} }}")
    out["after_delete"] = {"locatedIn": select(rid, q_loc),
                           "is_equipment": ask(rid, "<https://example.org/ai-mfg/id/equipment/E-999> a mfg:Equipment")}
    print("e2", json.dumps(out, ensure_ascii=False))
    drop(rid)
    return out


# ---------- e3 일관성 검사 ----------

def fault_updates() -> dict[str, tuple[str, str]]:
    g = Graph()
    g.parse(HERE / "data" / "mfg-data.ttl")
    res = {}
    for name, (add, remove) in faults(g).items():
        do = (f"DELETE DATA {{ {triples_text(remove)} }} ;\n" if remove else "") + \
             (f"INSERT DATA {{ {triples_text(add)} }}" if add else "")
        undo = (f"DELETE DATA {{ {triples_text(add)} }} ;\n" if add else "") + \
               (f"INSERT DATA {{ {triples_text(remove)} }}" if remove else "")
        res[name] = (do.rstrip(" ;\n"), undo.rstrip(" ;\n"))
    return res


def e3() -> dict:
    rid = "mfg-consistency"
    create_repo(rid, "owl2-rl-optimized", consistency=True, same_as=True)
    loads = [load(rid, read(f)) for f in FILES]
    out = {"load": [{k: v for k, v in x.items() if k != "message"} for x in loads],
           "load_messages": [x["message"][:200] for x in loads if not x["ok"]], "faults": {}}
    for name, (do, undo) in fault_updates().items():
        r = update(rid, do)
        r["sameAs_pairs"] = count(rid, "?a owl:sameAs ?b FILTER (?a != ?b)")
        r["RetiredAsset"] = count(rid, "?x a mfg:RetiredAsset")
        if r["ok"]:
            u = update(rid, undo)
            r["undo_ok"] = u["ok"]
            r["sameAs_after_undo"] = count(rid, "?a owl:sameAs ?b FILTER (?a != ?b)")
        r["message"] = r["message"][:300]
        out["faults"][name] = r
        print("e3", name, json.dumps(r, ensure_ascii=False))
    drop(rid)
    return out


# ---------- e4 SHACL ----------

def shapes_text(core_only: bool, drop_warnings: bool = False) -> str:
    g = Graph()
    g.parse(HERE / "shapes" / "mfg-shapes.ttl")
    if core_only:
        for s, o in list(g.subject_objects(SH.sparql)):
            g.remove((s, SH.sparql, o))
    if drop_warnings:
        for pred in (SH.property, SH.sparql):
            for s, o in list(g.subject_objects(pred)):
                if (o, SH.severity, SH.Warning) in g:
                    g.remove((s, pred, o))
    return g.serialize(format="turtle")


def report_summary(body: str) -> dict:
    """저장소가 거부하면서 돌려준 SHACL 검증 보고서를 셰이프 메시지별로 센다."""
    g = Graph()
    for fmt in ("nt", "turtle"):
        try:
            g.parse(data=body, format=fmt)
            break
        except Exception:  # noqa: BLE001
            g = Graph()
    by: dict[str, set] = {}
    for res in g.subjects(RDF.type, SH.ValidationResult):
        sev = str(g.value(res, SH.resultSeverity) or "").rsplit("#", 1)[-1]
        msg = g.value(res, SH.resultMessage)
        if msg is None:  # 메시지가 없으면 셰이프에서 찾는다
            msg = g.value(g.value(res, SH.sourceShape), SH.message)
        key = f"{sev} | {str(msg or g.value(res, SH.sourceConstraintComponent))[:60]}"
        focus = str(g.value(res, SH.focusNode) or "").rsplit("/", 1)[-1]
        by.setdefault(key, set()).add(focus)
    return {"results": sum(len(v) for v in by.values()),
            "by_message": {k: {"n": len(v), "focus": sorted(v)[:6]} for k, v in sorted(by.items())}}


OK_ORDER = """<https://example.org/ai-mfg/id/mo/MO-99999> a mfg:MaintenanceOrder ;
    mfg:code "MO-99999" ; mfg:onAsset <https://example.org/ai-mfg/id/asset/EQ-000412> ;
    mfg:requestedBy <https://example.org/ai-mfg/id/employee/EMP-0001> ; mfg:orderType "PM" ;
    mfg:costKrw 1200000"""


def e4() -> dict:
    """SHACL 저장소: 셰이프를 먼저 넣고 데이터를 적재한다. 위반이 있으면 트랜잭션 전체가 거부된다."""
    out = {}
    configs = {"full": (False, False), "full_no_warning": (False, True),
               "core": (True, False), "core_no_warning": (True, True)}
    for label, (core_only, no_warn) in configs.items():
        rid = f"mfg-shacl-{label.replace('_', '-')}"
        create_repo(rid, "empty", shacl=True)
        load(rid, read("ontology/mfg.ttl"))
        shp = load(rid, shapes_text(core_only, no_warn), SHAPE_GRAPH)
        q = f"/repositories/{rid}/statements"
        code, body, sec = http("POST", q, read("data/mfg-data.ttl").encode("utf-8"), "text/turtle")
        r = {"shapes_ok": shp["ok"], "data_accepted": code in (200, 204), "code": code, "seconds": sec}
        if not r["data_accepted"]:
            r.update(report_summary(body))
            if not r["results"]:
                r["message"] = body[:300]
        else:
            r["explicit"] = count(rid, "?s ?p ?o", "FROM <http://www.ontotext.com/explicit>")
            gate = {}
            for name, (do, undo) in fault_updates().items():
                code, body, sec = http("POST", q, urllib.parse.urlencode({"update": PREFIX + do}).encode(),
                                       "application/x-www-form-urlencoded")
                g = {"accepted": code in (200, 204), "seconds": sec}
                if g["accepted"]:
                    update(rid, undo)
                else:
                    g.update(report_summary(body))
                gate[name] = g
            u = update(rid, f"INSERT DATA {{ {OK_ORDER} }}")
            gate["정상 정비 요청"] = {"accepted": u["ok"], "seconds": u["seconds"],
                                   "message": "" if u["ok"] else u["message"][:200]}
            r["gate"] = gate
        out[label] = r
        print("e4", label, json.dumps(r, ensure_ascii=False))
        drop(rid)
    return out


# ---------- e5 질의 ----------

def run_query(rid: str, q: str) -> tuple[object, float]:
    """14장 질의를 그대로 보낸다(PREFIX 포함). SELECT는 행, ASK는 참·거짓, CONSTRUCT는 트리플 수."""
    kind = "CONSTRUCT" if "CONSTRUCT" in q else "ASK" if "\nASK" in q else "SELECT"
    accept = "application/n-triples" if kind == "CONSTRUCT" else "application/sparql-results+json"
    t = time.perf_counter()
    code, body, _ = http("POST", f"/repositories/{rid}", urllib.parse.urlencode({"query": q}).encode(),
                         "application/x-www-form-urlencoded", accept)
    sec = time.perf_counter() - t
    if code != 200:
        return f"오류 {code}: {body[:200]}", sec
    if kind == "CONSTRUCT":
        return len([ln for ln in body.splitlines() if ln.strip()]), sec
    res = json.loads(body)
    if kind == "ASK":
        return res["boolean"], sec
    names = res["head"]["vars"]
    return [[b.get(v, {}).get("value") for v in names] for b in res["results"]["bindings"]], sec


def e5() -> dict:
    """14-1의 질의 6개를 GraphDB(추론 없음 / RDFS)와 rdflib에 보내 답과 시간을 비교한다."""
    from sparql_examples import QUERIES, as_rows
    g = Graph()
    g.parse(HERE / "ontology" / "mfg.ttl")
    g.parse(HERE / "data" / "mfg-data.ttl")
    ref = {}
    for name, q in QUERIES.items():
        times = []
        for _ in range(5):
            t = time.perf_counter()
            rows = as_rows(g.query(q))
            times.append((time.perf_counter() - t) * 1000)
        ref[name] = (rows, sorted(times)[2])
    out = {}
    for rs in ("empty", "rdfs-optimized"):
        rid = f"mfg-query-{rs}"
        create_repo(rid, rs)
        for f in ("ontology/mfg.ttl", "data/mfg-data.ttl"):
            load(rid, read(f))
        r = {}
        for name, q in QUERIES.items():
            times, rows = [], None
            for _ in range(5):
                rows, _sec = run_query(rid, q)
                times.append(_sec * 1000)  # HTTP 왕복 포함
            exp = ref[name][0]
            same = (sorted(map(str, rows)) == sorted(map(str, exp))) if isinstance(rows, list) else rows == exp
            r[name] = {"same_as_rdflib": same, "graphdb_ms_median": round(sorted(times)[2], 1),
                       "rdflib_ms_median": round(ref[name][1], 1),
                       "rows": rows if not isinstance(rows, list) else rows[:5],
                       "rdflib_rows": exp if not isinstance(exp, list) else exp[:5]}
        out[rs] = r
        print("e5", rs, json.dumps({k: (v["same_as_rdflib"], v["graphdb_ms_median"], v["rdflib_ms_median"])
                                    for k, v in r.items()}, ensure_ascii=False))
        drop(rid)
    return out


def main(parts: list[str]) -> None:
    code, body, _ = http("GET", "/rest/info/version")
    if code != 200:
        sys.exit(f"GraphDB에 연결할 수 없습니다: {URL}")
    res: dict = {"version": json.loads(body)}
    for name in parts or ["e1", "e2", "e3", "e4", "e5"]:
        res[name] = globals()[name]()
    d = HERE / "results"
    d.mkdir(exist_ok=True)
    p = d / f"graphdb_{datetime.now():%Y%m%d-%H%M%S}.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", p.relative_to(HERE.parents[1]))


if __name__ == "__main__":
    main(sys.argv[1:])
