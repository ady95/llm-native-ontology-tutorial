"""Ontop과 Auto Ontology를 같은 데이터 질문으로 비교한다 — 21장.

    python implementations/07_ontop/prepare.py                 # 16장과 같음 (JDBC, ontology.ttl)
    python implementations/07_ontop/compare_ao.py prepare      # 16장 매핑 + ext/ 조각 → input/*-ext.*
    docker compose --profile ontop-ext up -d ontop-ext         # http://localhost:8081/sparql
    python implementations/07_ontop/compare_ao.py run          → results/compare_ao_<시각>.json

- Ontop 쪽 질의는 사람이 쓴 SPARQL이다(결정적). 채점은 seed_v0 채점기를 그대로 쓴다.
- Auto Ontology 쪽은 20장 벤치마크 결과 파일(자동 생성만 / 인증 후)에서 같은 질문만 뽑는다.
- 16장 매핑(21개)은 생산 실적·검사를 다루지 않으므로, ext/에 매핑 3개와 어휘를 더했다.
  공식 불량률 규칙(유효한 최초 검사)은 매핑의 WHERE 조건(OfficialInspection)으로 넣었다.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "implementations" / "06_rdf_owl"))

URL = os.getenv("ONTOP_EXT_URL", f"http://localhost:{os.getenv('ONTOP_EXT_PORT', '8081')}")
AO_RESULTS = {
    "AO 자동 생성만": ROOT / "benchmark/results/ao_20261214-191242.jsonl",
    "AO 인증 후": ROOT / "benchmark/results/ao_20261214-192103.jsonl",
}

P = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
NOV = ('FILTER (?t >= "2026-11-01T00:00:00"^^xsd:dateTime '
       '&& ?t < "2026-12-01T00:00:00"^^xsd:dateTime)')


def sparql_questions() -> dict[str, str]:
    from queries import Q_L2_01, Q_L2_02  # 16장에서 쓴 질의 그대로
    return {
        "Q-L2-01": Q_L2_01,
        "Q-L2-02": Q_L2_02,
        # 지난달 공장별 불량률 (공식 기준)
        "Q-L3-01": P + f"""
SELECT ?factory (COUNT(?i) AS ?n) (SUM(?f) AS ?fail) (100.0 * SUM(?f) / COUNT(?i) AS ?rate_pct) WHERE {{
  ?i a mfg:OfficialInspection ; mfg:result ?r ; mfg:inspectedAt ?t ;
     mfg:ofRun/mfg:onEquipment/mfg:inLine/mfg:inFactory/rdfs:label ?factory .
  {NOV}
  BIND (IF(?r = "FAIL", 1, 0) AS ?f)
}} GROUP BY ?factory ORDER BY ?factory""",
        # 지난달 평택공장 총 생산 수량
        "Q-L3-02": P + f"""
SELECT (SUM(?q) AS ?total) WHERE {{
  ?run a mfg:ProductionRun ; mfg:qtyProduced ?q ; mfg:startedAt ?t ;
       mfg:onEquipment/mfg:inLine/mfg:inFactory/mfg:erpCode "F100" .
  {NOV}
}}""",
        # 공식 불량률 기준 지난달 1위 설비 (R-03: 검사 5건 미만 제외)
        "Q-L4-01": P + f"""
SELECT ?eq (COUNT(?i) AS ?n) (1.0 * SUM(?f) / COUNT(?i) AS ?rate) WHERE {{
  ?i a mfg:OfficialInspection ; mfg:result ?r ; mfg:inspectedAt ?t ;
     mfg:ofRun/mfg:onEquipment/mfg:code ?eq .
  {NOV}
  BIND (IF(?r = "FAIL", 1, 0) AS ?f)
}} GROUP BY ?eq HAVING (COUNT(?i) >= 5) ORDER BY DESC(?rate) LIMIT 3""",
    }


def prepare() -> None:
    from rdflib import Graph
    inp = HERE / "input"
    obda = (inp / "mfg.obda").read_text(encoding="utf-8").rstrip()
    assert obda.endswith("]]")
    # ext/의 매핑 조각을 모두 붙인다 (21장 quality, 25장 request)
    ext = "\n\n".join(f.read_text(encoding="utf-8").strip() for f in sorted((HERE / "ext").glob("*.obda")))
    (inp / "mfg-ext.obda").write_text(obda[:-2].rstrip() + "\n\n" + ext + "\n]]\n", encoding="utf-8")
    g = Graph()
    g.parse(inp / "ontology.ttl")
    for f in sorted((HERE / "ext").glob("*.ttl")):
        g.parse(f)
    g.serialize(inp / "ontology-ext.ttl", format="turtle")
    print("작성: input/mfg-ext.obda, input/ontology-ext.ttl")


def query(q: str) -> tuple[list[dict], float]:
    data = urllib.parse.urlencode({"query": q}).encode()
    req = urllib.request.Request(URL + "/sparql", data=data, method="POST")
    req.add_header("Accept", "application/sparql-results+json")
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=300) as r:
        body = json.loads(r.read())
    ms = (time.perf_counter() - t) * 1000
    rows = [{k: v["value"] for k, v in b.items()} for b in body["results"]["bindings"]]
    return rows, ms


def as_text(rows: list[dict]) -> str:
    """seed_v0 채점기가 읽을 수 있게 행을 한 줄씩 쓴다. 백분율 열은 %를 붙인다."""
    out = []
    for r in rows:
        out.append(" | ".join(f"{k}: {v}{'%' if k.endswith('_pct') else ''}" for k, v in r.items()))
    return "\n".join(out)


def ao_summary(qids: list[str]) -> dict:
    res = {}
    for label, path in AO_RESULTS.items():
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        res[label] = {}
        for q in qids:
            rs = [r for r in rows if r["id"] == q]
            res[label][q] = {"scores": [r["score"] for r in rs],
                             "mean": round(statistics.mean(r["score"] for r in rs), 3),
                             "latency_p50_s": statistics.median(r["latency_s"] for r in rs)}
    return res


def run() -> None:
    from benchmark.evaluators.seed_v0 import grade
    out = {"ontop_url": URL, "ontop": {}}
    for qid, q in sparql_questions().items():
        rows, _ = query(q)              # 첫 실행(준비) 제외
        times = [query(q)[1] for _ in range(5)]
        text = as_text(rows)
        score, detail = grade(qid, text, [], False)
        out["ontop"][qid] = {"score": score, "detail": detail, "ms_median": round(statistics.median(times), 1),
                             "rows": rows[:12]}
        print(f"[Ontop] {qid} score={score} {detail} ({statistics.median(times):.1f} ms)")
    out["ao"] = ao_summary(list(out["ontop"]))
    for label, per in out["ao"].items():
        print(f"[{label}] " + ", ".join(f"{q}={v['mean']}" for q, v in per.items()))
    path = HERE / "results" / f"compare_ao_{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("결과:", path.relative_to(ROOT))


if __name__ == "__main__":
    {"prepare": prepare, "run": run}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
