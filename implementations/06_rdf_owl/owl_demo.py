"""OWL 2 RL 추론이 하는 일과 하지 않는 일 — 13-2.

    python implementations/06_rdf_owl/owl_demo.py

시나리오마다 작은 그래프를 따로 만들어 owlrl(OWL 2 RL)로 추론하고,
새로 생긴 sameAs, locatedIn, 오류 메시지를 출력한다.
"""
from __future__ import annotations

import owlrl
from rdflib import OWL, Graph, Namespace

ERR = Namespace("http://www.daml.org/2002/03/agents/agent-ont#")

TBOX = """
@prefix mfg:  <https://example.org/ai-mfg/ontology#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix id:   <https://example.org/ai-mfg/id/> .

mfg:inLine    a owl:ObjectProperty ; rdfs:domain mfg:Equipment ; rdfs:range mfg:Line .
mfg:inFactory a owl:ObjectProperty .
mfg:locatedIn a owl:ObjectProperty ; owl:propertyChainAxiom ( mfg:inLine mfg:inFactory ) .
mfg:code      a owl:DatatypeProperty .
"""

SCENARIOS = {
    "1 domain 함정 + 서로소 선언": """
mfg:Equipment owl:disjointWith mfg:Line .
id:L-03 a mfg:Line ; mfg:inLine id:L-04 .
""",
    "2 속성 사슬": """
id:E-305 mfg:inLine id:L-03 .
id:L-03  mfg:inFactory id:F100 .
""",
    "3 함수 속성에 값 두 개": """
mfg:currentAsset a owl:ObjectProperty, owl:FunctionalProperty .
id:E-305 mfg:currentAsset id:EQ-000412, id:EQ-000305 .
""",
    "4 함수 속성 + 서로 다름 선언": """
mfg:currentAsset a owl:ObjectProperty, owl:FunctionalProperty .
id:E-305 mfg:currentAsset id:EQ-000412, id:EQ-000305 .
id:EQ-000412 owl:differentFrom id:EQ-000305 .
""",
    "5 hasKey로 출처가 다른 개체 합치기": """
mfg:Equipment owl:hasKey ( mfg:code ) .
id:E-305    a mfg:Equipment ; mfg:code "E-305" .
id:doc-e305 a mfg:Equipment ; mfg:code "E-305" .
id:doc-e306 a mfg:Equipment ; mfg:code "E-306" .
""",
    "6 필수 속성 누락": """
mfg:Equipment rdfs:subClassOf [ a owl:Restriction ; owl:onProperty mfg:inLine ;
                                owl:cardinality 1 ] .
id:E-999 a mfg:Equipment .
""",
}


def short(term) -> str:
    return str(term).rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def run(abox: str) -> dict:
    g = Graph()
    g.parse(data=TBOX + abox, format="turtle")
    before = len(g)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    same = sorted({f"{short(s)} = {short(o)}" for s, o in g.subject_objects(OWL.sameAs)
                   if s != o and str(s) < str(o)})
    located = sorted(f"{short(s)} locatedIn {short(o)}"
                     for s, o in g.subject_objects(Namespace("https://example.org/ai-mfg/ontology#").locatedIn))
    errors = sorted(short(m) if len(str(m)) < 40 else str(m).replace("https://example.org/ai-mfg/", "")
                    for m in g.objects(None, ERR.error))
    return {"triples": f"{before} → {len(g)}", "sameAs": same, "locatedIn": located, "errors": errors}


def hermit_haskey_check() -> None:
    """시나리오 5를 HermiT로 확인한다. owlready2는 HermiT가 추론한 sameAs를 돌려주지 않으므로,
    differentFrom을 더했을 때 모순이 나는지로 간접 확인한다 (Java 필요)."""
    import tempfile
    from pathlib import Path

    from owlready2 import OwlReadyInconsistentOntologyError, World, sync_reasoner_hermit

    decl = "<https://example.org/t> a owl:Ontology . mfg:Equipment a owl:Class .\n"
    for extra in ("id:E-305 owl:differentFrom id:doc-e305 .", "id:E-305 owl:differentFrom id:doc-e306 ."):
        g = Graph()
        g.parse(data=TBOX + decl + SCENARIOS["5 hasKey로 출처가 다른 개체 합치기"] + extra, format="turtle")
        path = Path(tempfile.mkdtemp()) / "kb.nt"
        g.serialize(path, format="nt")
        world = World()
        world.get_ontology(path.as_uri()).load(format="ntriples")
        try:
            sync_reasoner_hermit(world, debug=0)
            verdict = "일관됨 (같은 개체로 보지 않음)"
        except OwlReadyInconsistentOntologyError:
            verdict = "모순 (hasKey로 같은 개체가 됨)"
        print(f"  HermiT    {extra.replace('id:', '')} → {verdict}")


if __name__ == "__main__":
    for name, abox in SCENARIOS.items():
        r = run(abox)
        print(f"[{name}] 트리플 {r['triples']}")
        for k in ("locatedIn", "sameAs", "errors"):
            for v in r[k]:
                print(f"  {k:9} {v}")
        if not (r["sameAs"] or r["locatedIn"] or r["errors"]):
            print("  (새로 드러난 것 없음)")
    print("[5 hasKey를 HermiT로 확인]")
    hermit_haskey_check()
