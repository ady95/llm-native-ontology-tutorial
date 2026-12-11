"""RDFS 추론이 하는 일과 하지 않는 일 — 12-2.

    python implementations/06_rdf_owl/rdfs_demo.py

1) subClassOf: 용접로봇으로만 적은 E-305가 Robot, Equipment로도 조회된다.
2) subPropertyOf: currentAsset으로 적은 관계가 hasAsset으로도 조회된다.
3) domain 함정: 라인(L-03)에 inLine을 잘못 붙이면, 오류 대신 'L-03은 설비다'가 추론된다.
"""
from __future__ import annotations

import owlrl
from rdflib import Graph

TTL = """
@prefix mfg:  <https://example.org/ai-mfg/ontology#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix id:   <https://example.org/ai-mfg/id/> .

mfg:Robot        rdfs:subClassOf mfg:Equipment .
mfg:WeldingRobot rdfs:subClassOf mfg:Robot .
mfg:inLine       rdfs:domain mfg:Equipment ; rdfs:range mfg:Line .
mfg:currentAsset rdfs:subPropertyOf mfg:hasAsset .

id:E-305  a mfg:WeldingRobot ;
          mfg:inLine id:L-03 ;
          mfg:currentAsset id:EQ-000412 .
id:L-03   a mfg:Line .

# 잘못 넣은 트리플: 라인 L-03을 라인 L-04에 속한다고 적었다
id:L-03   mfg:inLine id:L-04 .
"""

ASK = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
SELECT ?x ?type WHERE { ?x a ?type . FILTER(STRSTARTS(STR(?type), STR(mfg:))) } ORDER BY ?x ?type"""
HAS_ASSET = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
SELECT ?e ?a WHERE { ?e mfg:hasAsset ?a }"""


def short(term) -> str:
    return str(term).rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def show(g: Graph, title: str) -> None:
    print(f"[{title}] 트리플 {len(g)}개")
    for x, t in g.query(ASK):
        print(f"  {short(x):10} a {short(t)}")
    for e, a in g.query(HAS_ASSET):
        print(f"  {short(e):10} hasAsset {short(a)}")


g = Graph()
g.parse(data=TTL, format="turtle")
show(g, "추론 전")
owlrl.DeductiveClosure(owlrl.RDFS_Semantics).expand(g)
show(g, "RDFS 추론 후")
