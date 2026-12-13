"""Ontop 가상 지식 그래프를 실측한다 — 16-2, 16-3.

    python implementations/07_ontop/prepare.py
    docker compose --profile ontop up -d ontop
    python implementations/06_rdf_owl/build_rdf.py        # 비교용 사본(Turtle)
    python implementations/07_ontop/ontop_lab.py          → results/ontop_<시각>.json

1) 같은 SPARQL 질의를 Ontop(PostgreSQL 위 가상 그래프)과 rdflib(12장 Turtle 사본)에 보내 결과와 시간을 비교
2) 어휘 추론: RDFS·OWL 2 QL 공리는 반영되고 그 밖의 공리는 어떻게 되는가
3) Ontop이 만든 SQL 확인 (/ontop/reformulate, 개발 모드)
4) 실시간성: PostgreSQL에 정비 기록을 넣으면 Ontop과 사본의 답이 어떻게 달라지는가 (끝나면 지운다)
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import owlrl
from rdflib import Graph

HERE = Path(__file__).resolve().parent
RDF_DIR = HERE.parent / "06_rdf_owl"
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(RDF_DIR))
from common.database.db import connect  # noqa: E402
from queries import E305, Q_L2_01, Q_L2_02  # noqa: E402
from sparql_examples import QUERIES  # noqa: E402

URL = os.getenv("ONTOP_URL", "http://localhost:8080")
P = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
"""
REASONING = {
    "Equipment (subClassOf)": "SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x a mfg:Equipment }",
    "Robot (subClassOf 2단계)": "SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x a mfg:Robot }",
    "hasAsset (subPropertyOf)": "SELECT (COUNT(*) AS ?n) WHERE { ?e mfg:hasAsset ?a }",
    "Line (range)": "SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x a mfg:Line }",
    "replaces (inverseOf)": "SELECT (COUNT(*) AS ?n) WHERE { ?a mfg:replaces ?b }",
    "locatedIn (propertyChainAxiom)": "SELECT (COUNT(*) AS ?n) WHERE { ?e mfg:locatedIn ?f }",
    "RetiredAsset (hasValue 정의)": "SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x a mfg:RetiredAsset }",
    "HighCostOrder (데이터 범위)": "SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x a mfg:HighCostOrder }",
}
# 엔진 사이에서 결과가 같도록 고친 질의 두 개 (16-3)
PORTABLE = {
    # 하위 속성 추론이 있으면 (currentAsset|hasAsset)는 같은 자산을 두 번 센다. hasAsset 하나로 충분하다.
    "cm_by_factory_hasAsset": P + """
SELECT ?factory (COUNT(?o) AS ?orders) (SUM(?cost) AS ?total) WHERE {
  ?o mfg:orderType "CM" ; mfg:costKrw ?cost ; mfg:onAsset ?a .
  ?e mfg:hasAsset ?a ; mfg:inLine/mfg:inFactory/mfg:erpCode ?factory .
} GROUP BY ?factory ORDER BY ?factory""",
    # 날짜 연산 대신 기준일(2026-11-30)에서 90일 전을 미리 계산한 상수를 쓴다.
    "pm_overdue_const": P + """PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT ?eq WHERE {
  { SELECT ?eq (MAX(?done) AS ?last) WHERE {
      ?e mfg:code ?eq ; mfg:currentAsset ?a .
      OPTIONAL { ?o mfg:onAsset ?a ; mfg:orderType "PM" ; mfg:completedAt ?done }
    } GROUP BY ?eq }
  FILTER (!BOUND(?last) || ?last < "2026-09-01T00:00:00"^^xsd:dateTime)
}""",
}
LAST_PM = P + """SELECT (MAX(?t) AS ?last) WHERE {
  ?e mfg:code "E-305" ; mfg:currentAsset ?a . ?o mfg:onAsset ?a ; mfg:orderType "PM" ; mfg:completedAt ?t }"""


def ontop(query: str, path: str = "/sparql", accept: str = "application/sparql-results+json") -> tuple[int, str]:
    data = urllib.parse.urlencode({"query": query}).encode()
    req = urllib.request.Request(URL + path, data=data, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def rows_ontop(query: str):
    code, body = ontop(query, accept="application/sparql-results+json, text/turtle")
    if code != 200:
        return None, body[:300]
    if body.lstrip().startswith("{"):
        res = json.loads(body)
        if "boolean" in res:
            return res["boolean"], None
        names = res["head"]["vars"]
        return sorted(tuple(b.get(v, {}).get("value") for v in names) for b in res["results"]["bindings"]), None
    g = Graph()
    g.parse(data=body, format="turtle")
    return len(g), None


def rows_rdflib(g: Graph, query: str):
    r = g.query(query)
    if r.type == "ASK":
        return bool(r.askAnswer)
    if r.type == "CONSTRUCT":
        return len(r.graph)
    return sorted(tuple(None if v is None else str(v) for v in row) for row in r)


def timed(fn, n: int = 5) -> float:
    fn()  # 첫 실행(준비) 제외
    xs = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        xs.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(xs), 1)


def snapshot() -> Graph:
    g = Graph()
    g.parse(RDF_DIR / "ontology" / "mfg.ttl")
    g.parse(RDF_DIR / "data" / "mfg-data.ttl")
    return g


def normalize(rows):
    """PostgreSQL TIMESTAMP를 Ontop은 +00:00을 붙여 돌려준다. 시간대 표기만 다른 경우를 구분하기 위해 지운다."""
    if not isinstance(rows, list):
        return rows
    return sorted(tuple(v[:-6] if isinstance(v, str) and v.endswith("+00:00") else v for v in r) for r in rows)


def main() -> None:
    res: dict = {}
    g = snapshot()
    g_rdfs = snapshot()
    owlrl.DeductiveClosure(owlrl.RDFS_Semantics).expand(g_rdfs)   # 추론을 적용한 사본 (12-2와 같은 방식)

    # 1) 같은 질의, 두 엔진
    qs = {"Q-L2-01": Q_L2_01, "Q-L2-02": Q_L2_02, "E-305 이력": E305} | QUERIES | PORTABLE
    res["equivalence"] = {}
    for name, q in qs.items():
        a, err = rows_ontop(q)
        b = rows_rdflib(g, q)
        c = rows_rdflib(g_rdfs, q)
        r = {"same": a == b, "same_as_rdfs": normalize(a) == normalize(c),
             "ontop": a if not isinstance(a, list) else len(a),
             "rdflib": b if not isinstance(b, list) else len(b),
             "rdflib_rdfs": c if not isinstance(c, list) else len(c)}
        if err:
            r["ontop_error"] = err
        else:
            r["ontop_ms"] = timed(lambda: ontop(q))
            r["rdflib_ms"] = timed(lambda: rows_rdflib(g, q))
            if a != b and isinstance(a, list):
                r["only_ontop"] = [list(x) for x in sorted(set(a) - set(b))][:5]
                r["only_rdflib"] = [list(x) for x in sorted(set(b) - set(a))][:5]
        res["equivalence"][name] = r
        print("eq", name, json.dumps(r, ensure_ascii=False))

    # 2) 어휘 추론
    res["reasoning"] = {}
    for name, q in REASONING.items():
        a, err = rows_ontop(P + q)
        res["reasoning"][name] = err or int(a[0][0])
    print("reasoning", json.dumps(res["reasoning"], ensure_ascii=False))

    # 3) Ontop이 만든 SQL
    code, sql = ontop(Q_L2_01, path="/ontop/reformulate", accept="text/plain, */*")
    res["reformulate"] = {"code": code, "chars": len(sql), "sql": sql[:4000]}
    print("reformulate", code, len(sql))

    # 4) 실시간성
    live: dict = {"before": {"ontop": rows_ontop(LAST_PM)[0], "snapshot": rows_rdflib(g, LAST_PM),
                             "pm_overdue_ontop": rows_ontop(PORTABLE["pm_overdue_const"])[0]}}
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT emp_id FROM erp.employee WHERE role = 'ENGINEER' ORDER BY emp_id LIMIT 1")
        engineer = cur.fetchone()[0]
        cur.execute("""INSERT INTO cmms.maintenance_order (order_id, asset_id, order_type, line_stopped, requested_by,
                         requested_at, completed_at, downtime_min, cost_krw, status, note)
                       VALUES ('MO-LIVE-TEST', 'EQ-000412', 'PM', false, %s, '2026-11-28 09:00', '2026-11-28 15:00',
                               0, 850000, 'COMPLETED', '16장 실시간성 실험용 임시 행')""", (engineer,))
    t = time.perf_counter()
    try:
        live["after_insert"] = {"ontop": rows_ontop(LAST_PM)[0], "snapshot": rows_rdflib(g, LAST_PM),
                                "ontop_seconds": round(time.perf_counter() - t, 3),
                                "pm_overdue_ontop": rows_ontop(PORTABLE["pm_overdue_const"])[0],
                                "pm_overdue_snapshot": rows_rdflib(g, PORTABLE["pm_overdue_const"])}
    finally:
        with connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM cmms.maintenance_order WHERE order_id = 'MO-LIVE-TEST'")
            cur.execute("SELECT COUNT(*) FROM cmms.maintenance_order")
            live["rows_after_cleanup"] = cur.fetchone()[0]
    live["after_delete"] = {"ontop": rows_ontop(LAST_PM)[0]}
    res["live"] = live
    print("live", json.dumps(live, ensure_ascii=False, default=str))

    d = HERE / "results"
    d.mkdir(exist_ok=True)
    p = d / f"ontop_{datetime.now():%Y%m%d-%H%M%S}.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("저장:", p.relative_to(HERE.parents[1]))


if __name__ == "__main__":
    main()
