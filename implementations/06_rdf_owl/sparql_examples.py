"""SPARQL 질의 예제와 SQL 대조 — 14-1.

    python implementations/06_rdf_owl/build_rdf.py         # data/mfg-data.ttl
    python implementations/06_rdf_owl/sparql_examples.py   → results/sparql_<시각>.json

추론 없이 원래 트리플(어휘 + 데이터)만 질의한다. 같은 질문을 SQL로도 계산해 결과를 대조한다.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

from rdflib import Graph

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from common.database.db import connect  # noqa: E402

P = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
PREFIX asset: <https://example.org/ai-mfg/id/asset/>
"""

QUERIES = {
    # 1. 속성 경로: 교체 사슬을 끝까지 따라간다 (0단계 이상)
    "replacement_chain": P + """
SELECT ?code ?status WHERE {
  asset:EQ-000305 mfg:replacedBy* ?a .
  ?a mfg:code ?code ; mfg:assetStatus ?status .
}""",
    # 2. 집계: 공장별 사후정비(CM) 건수와 비용 합계
    "cm_by_factory": P + """
SELECT ?factory (COUNT(?o) AS ?orders) (SUM(?cost) AS ?total) WHERE {
  ?o mfg:orderType "CM" ; mfg:costKrw ?cost ; mfg:onAsset ?a .
  ?e (mfg:currentAsset|mfg:hasAsset) ?a ; mfg:inLine/mfg:inFactory/mfg:erpCode ?factory .
} GROUP BY ?factory ORDER BY ?factory""",
    # 3. 부재 확인: 질의 안에서는 닫힌 세계로 '승인 기록이 없음'을 확인할 수 있다
    "highcost_without_approval": P + """
SELECT (COUNT(?o) AS ?n) WHERE {
  ?o mfg:costKrw ?cost .
  FILTER (?cost >= 3000000)
  FILTER NOT EXISTS { ?o mfg:approvedBy ?who }
}""",
    # 4. 날짜 연산(rdflib 확장): R-09 마지막 PM 후 90일 초과 설비, 기준일 2026-11-30
    "pm_overdue": P + """
SELECT ?eq ?last WHERE {
  {
    SELECT ?eq (MAX(?done) AS ?last) WHERE {
      ?e mfg:code ?eq ; mfg:currentAsset ?a .
      OPTIONAL { ?o mfg:onAsset ?a ; mfg:orderType "PM" ; mfg:completedAt ?done .
                 FILTER (?done < "2026-12-01T00:00:00"^^xsd:dateTime) }
    } GROUP BY ?eq
  }
  FILTER (!BOUND(?last) || ?last < "2026-11-30T00:00:00"^^xsd:dateTime - "P90D"^^xsd:dayTimeDuration)
}""",
    # 5. CONSTRUCT: 설비가 있는 공장(locatedIn) 트리플을 질의로 만든다
    "construct_locatedIn": P + """
CONSTRUCT { ?e mfg:locatedIn ?f } WHERE { ?e mfg:inLine/mfg:inFactory ?f }""",
    # 6. ASK: 라인에 소속 라인이 적힌 데이터가 있는가
    "ask_line_in_line": P + """
ASK { ?l a mfg:Line ; mfg:inLine ?x }""",
}

SQL = {
    "cm_by_factory": """SELECT a.factory_code, COUNT(*), SUM(o.cost_krw) FROM cmms.maintenance_order o
                        JOIN erp.asset a USING (asset_id) WHERE o.order_type = 'CM'
                        GROUP BY 1 ORDER BY 1""",
    "highcost_without_approval": """SELECT COUNT(*) FROM cmms.maintenance_order
                                    WHERE cost_krw >= 3000000 AND COALESCE(approved_by, '') = ''""",
}


def as_rows(result) -> list | bool | int:
    if result.type == "ASK":
        return bool(result.askAnswer)
    if result.type == "CONSTRUCT":
        return len(result.graph)
    return [[None if v is None else str(v) for v in r] for r in result]


def main() -> None:
    g = Graph()
    g.parse(HERE / "ontology" / "mfg.ttl")
    g.parse(HERE / "data" / "mfg-data.ttl")
    out: dict = {}
    for name, q in QUERIES.items():
        t = time.perf_counter()
        rows = as_rows(g.query(q))
        out[name] = {"rows": rows, "ms": round((time.perf_counter() - t) * 1000, 1)}
    with connect() as conn, conn.cursor() as cur:
        for name, sql in SQL.items():
            cur.execute(sql)
            out[name]["sql"] = [[str(v) for v in r] for r in cur.fetchall()]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    d = HERE / "results"
    d.mkdir(exist_ok=True)
    p = d / f"sparql_{datetime.now():%Y%m%d-%H%M%S}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", p.relative_to(HERE.parents[1]))


if __name__ == "__main__":
    main()
