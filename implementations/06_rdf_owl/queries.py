"""RDF 그래프에 RDFS 추론을 적용하고 SPARQL로 질문에 답한다 — 12-2, 12-3.

    python implementations/06_rdf_owl/build_rdf.py     # 먼저 data/mfg-data.ttl 생성
    python implementations/06_rdf_owl/queries.py       → results/queries_<시각>.json
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

import owlrl
from rdflib import Graph

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from benchmark.evaluators.seed_v0 import f1, truth  # noqa: E402

PREFIX = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

COUNT_EQUIPMENT = PREFIX + "SELECT (COUNT(DISTINCT ?e) AS ?n) WHERE { ?e a mfg:Equipment }"
COUNT_ROBOT = PREFIX + "SELECT (COUNT(DISTINCT ?e) AS ?n) WHERE { ?e a mfg:Robot }"
COUNT_HAS_ASSET = PREFIX + "SELECT (COUNT(*) AS ?n) WHERE { ?e mfg:hasAsset ?a }"

# Q-L2-01: 평택공장에서 E-101과 같은 서보모터(SM-200)를 쓰는 설비
Q_L2_01 = PREFIX + """
SELECT DISTINCT ?eq WHERE {
  ?e   mfg:code ?eq ;
       mfg:inLine/mfg:inFactory/mfg:erpCode "F100" ;
       mfg:currentAsset/mfg:hasComponent/mfg:code "SM-200" .
  FILTER (?eq != "E-101")
} ORDER BY ?eq"""

# 같은 질문을 MES에 적힌 자산번호(mesErpAssetNo)로 이으면 어떻게 되는가
Q_L2_01_MES = PREFIX + """
SELECT DISTINCT ?eq WHERE {
  ?e   mfg:code ?eq ;
       mfg:inLine/mfg:inFactory/mfg:erpCode "F100" ;
       mfg:mesErpAssetNo ?no .
  ?a   mfg:code ?no ;
       mfg:hasComponent/mfg:code "SM-200" .
  FILTER (?eq != "E-101")
} ORDER BY ?eq"""

# Q-L2-02: 창원공장 최종 조립라인(L-10) 설비들의 ERP 자산번호
Q_L2_02 = PREFIX + """
SELECT ?eq ?asset WHERE {
  ?e mfg:inLine/mfg:code "L-10" ; mfg:code ?eq ;
     mfg:currentAsset/mfg:code ?asset .
} ORDER BY ?eq"""

# E-305의 자산 이력과 자산별 마지막 PM
E305 = PREFIX + """
SELECT ?asset ?status ?next (MAX(?at) AS ?lastPM) WHERE {
  ?e mfg:code "E-305" ; mfg:hasAsset ?a .
  ?a mfg:code ?asset ; mfg:assetStatus ?status .
  OPTIONAL { ?a mfg:replacedBy/mfg:code ?next }
  OPTIONAL { ?o mfg:onAsset ?a ; mfg:orderType "PM" ; mfg:completedAt ?at }
} GROUP BY ?asset ?status ?next ORDER BY ?asset"""


def scalar(g: Graph, q: str) -> int:
    return int(next(iter(g.query(q)))[0])


def table(g: Graph, q: str) -> tuple[list[list[str | None]], float]:
    t = time.perf_counter()
    rows = [[None if v is None else str(v) for v in r] for r in g.query(q)]
    return rows, round((time.perf_counter() - t) * 1000, 1)


def main() -> None:
    g = Graph()
    t0 = time.perf_counter()
    g.parse(HERE / "ontology" / "mfg.ttl")
    n_onto = len(g)
    g.parse(HERE / "data" / "mfg-data.ttl")
    t_load = time.perf_counter() - t0
    n_asserted = len(g)
    out: dict = {"triples_ontology": n_onto, "triples_asserted": n_asserted, "load_s": round(t_load, 2)}

    out["before"] = {"equipment": scalar(g, COUNT_EQUIPMENT), "robot": scalar(g, COUNT_ROBOT),
                     "hasAsset": scalar(g, COUNT_HAS_ASSET)}
    t1 = time.perf_counter()
    owlrl.DeductiveClosure(owlrl.RDFS_Semantics).expand(g)
    out["rdfs_closure_s"] = round(time.perf_counter() - t1, 2)
    out["triples_after_rdfs"] = len(g)
    out["after"] = {"equipment": scalar(g, COUNT_EQUIPMENT), "robot": scalar(g, COUNT_ROBOT),
                    "hasAsset": scalar(g, COUNT_HAS_ASSET)}

    exp = {e for e in truth()["sm200_users"]["true"] if len(e) == 5 and e[2] in "1234" and e != "E-101"}
    for key, q in (("Q-L2-01", Q_L2_01), ("Q-L2-01-mes", Q_L2_01_MES)):
        rows, ms = table(g, q)
        found = {r[0] for r in rows}
        out[key] = {"found": len(found), "expected": len(exp), "f1": round(f1(found, exp), 3),
                    "missing": sorted(exp - found), "extra": sorted(found - exp), "ms": ms}
    rows, ms = table(g, Q_L2_02)
    expected = {f"EQ-{1000 + i + 1:06d}" for i in range(10)}
    out["Q-L2-02"] = {"rows": rows, "hit": len(expected & {r[1] for r in rows}), "ms": ms}
    rows, ms = table(g, E305)
    out["E-305"] = {"rows": rows, "ms": ms}

    print(json.dumps(out, ensure_ascii=False, indent=1))
    res = HERE / "results"
    res.mkdir(exist_ok=True)
    path = res / f"queries_{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", path.relative_to(HERE.parents[1]))


if __name__ == "__main__":
    main()
