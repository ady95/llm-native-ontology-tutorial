"""전체 데이터에 OWL 추론을 적용하고, 오류를 넣어 무엇이 드러나는지 본다 — 13-2, 13-3.

    python implementations/06_rdf_owl/build_rdf.py      # data/mfg-data.ttl
    python implementations/06_rdf_owl/owl_reason.py     → results/owl_<시각>.json

추론기 두 개를 쓴다.
- owlrl: OWL 2 RL 규칙을 파이썬으로 전방 연쇄 (순수 파이썬, Java 불필요)
- HermiT: OWL 2 DL 완전 추론기 (owlready2에 포함, Java 필요)
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import owlrl
from rdflib import OWL, RDF, Graph, Namespace, URIRef

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from benchmark.evaluators.seed_v0 import f1, truth  # noqa: E402

MFG = Namespace("https://example.org/ai-mfg/ontology#")
ID = "https://example.org/ai-mfg/id/"
ERR = Namespace("http://www.daml.org/2002/03/agents/agent-ont#")


def base_graph() -> Graph:
    g = Graph()
    for f in ("ontology/mfg.ttl", "ontology/mfg-owl.ttl", "data/mfg-data.ttl"):
        g.parse(HERE / f)
    return g


def iri(kind: str, code: str) -> URIRef:
    return URIRef(f"{ID}{kind}/{code}")


# ---------- 넣어 볼 오류 ----------

def faults(g: Graph) -> dict:
    first_order = sorted(g.subjects(RDF.type, MFG.MaintenanceOrder))[0]
    return {
        "F1 라인에 소속 라인을 적음": ([(iri("line", "L-03"), MFG.inLine, iri("line", "L-04"))], []),
        "F2 정비 작업을 설비 유형으로 분류": ([(first_order, RDF.type, MFG.Press)], []),
        "F3 다른 설비의 자산을 현재 자산으로 연결": (
            [(iri("equipment", "E-306"), MFG.currentAsset, iri("asset", "EQ-000305"))], []),
        "F3b 같은 유형 설비의 자산을 현재 자산으로 연결": (
            [(iri("equipment", "E-405"), MFG.currentAsset, iri("asset", "EQ-000305"))], []),
        "F4 설비의 소속 라인 누락": ([], [(iri("equipment", "E-410"), MFG.inLine, iri("line", "L-04"))]),
        "F5 없는 라인 코드": ([(iri("equipment", "E-410"), MFG.inLine, iri("line", "L-99"))],
                           [(iri("equipment", "E-410"), MFG.inLine, iri("line", "L-04"))]),
    }


def short(term) -> str:
    return str(term).replace(ID, "").replace(str(MFG), "")


def owlrl_run(g: Graph) -> dict:
    n0 = len(g)
    t = time.perf_counter()
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    sec = time.perf_counter() - t
    same = {(s, o) for s, o in g.subject_objects(OWL.sameAs) if s != o and str(s) < str(o)}
    errs = sorted({short(m) for m in g.objects(None, ERR.error)})
    return {"triples_before": n0, "triples_after": len(g), "seconds": round(sec, 2),
            "errors": len(errs), "error_samples": errs[:3],
            "sameAs": sorted(f"{short(s)} = {short(o)}" for s, o in same)[:10], "sameAs_pairs": len(same)}


def count(g: Graph, cls: URIRef) -> int:
    return len(set(g.subjects(RDF.type, cls)))


Q_L2_01 = """PREFIX mfg: <https://example.org/ai-mfg/ontology#>
SELECT DISTINCT ?eq WHERE {
  ?e mfg:code ?eq ; mfg:locatedIn/mfg:erpCode "F100" ;
     mfg:currentAsset/mfg:hasComponent/mfg:code "SM-200" .
  FILTER (?eq != "E-101") }"""


# ---------- HermiT (owlready2) ----------

def hermit_run(g: Graph) -> dict:
    from owlready2 import OwlReadyInconsistentOntologyError, World, sync_reasoner_hermit

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "kb.nt"
        g.serialize(path, format="nt", encoding="utf-8")
        world = World()
        world.get_ontology(path.as_uri()).load(format="ntriples")
        t = time.perf_counter()
        try:
            # xsd:date는 OWL 2 데이터형 목록에 없어 HermiT가 거부한다. 그 값은 무시하고 추론한다.
            sync_reasoner_hermit(world, infer_property_values=False, debug=0, ignore_unsupported_datatypes=True)
            ok = True
        except OwlReadyInconsistentOntologyError:
            ok = False
        sec = round(time.perf_counter() - t, 2)
        out = {"consistent": ok, "seconds": sec}
        if ok:
            for name in ("Equipment", "Robot", "RetiredAsset", "ReplacedAsset", "HighCostOrder",
                         "UnapprovedHighCostOrder"):
                cls = world[str(MFG[name])]
                out[name] = len(list(cls.instances())) if cls is not None else None
        return out


def main(only: list[str]) -> None:
    """only가 주어지면 이름에 그 문자열이 들어간 오류 시나리오만 실행한다 (예: F3b)."""
    res: dict = {}
    if only:
        run_faults(res, only)
        save(res, "owl_faults")
        return
    g = base_graph()
    r = owlrl_run(g)
    rows = {str(x[0]) for x in g.query(Q_L2_01)}
    exp = {e for e in truth()["sm200_users"]["true"] if len(e) == 5 and e[2] in "1234" and e != "E-101"}
    r.update({cls: count(g, MFG[cls]) for cls in
              ("Equipment", "Robot", "RetiredAsset", "ReplacedAsset", "HighCostOrder", "UnapprovedHighCostOrder")})
    r["Q-L2-01_locatedIn_f1"] = round(f1(rows, exp), 3)
    r["replaces"] = [f"{short(s)} replaces {short(o)}" for s, o in g.subject_objects(MFG.replaces)]
    res["owlrl_clean"] = r
    print("owlrl clean", json.dumps(r, ensure_ascii=False))

    res["hermit_clean"] = hermit_run(base_graph())
    print("hermit clean", res["hermit_clean"])

    run_faults(res, [])
    save(res, "owl")


def run_faults(res: dict, only: list[str]) -> None:
    res["faults"] = {}
    for name, (add, remove) in faults(base_graph()).items():
        if only and not any(o in name for o in only):
            continue
        out = {}
        for engine in ("owlrl", "hermit"):
            g = base_graph()
            for t in remove:
                g.remove(t)
            for t in add:
                g.add(t)
            if engine == "owlrl":
                o = owlrl_run(g)
                out["owlrl"] = {k: o[k] for k in ("seconds", "errors", "error_samples", "sameAs_pairs", "sameAs")}
            else:
                out["hermit"] = hermit_run(g)
        res["faults"][name] = out
        print(name, json.dumps(out, ensure_ascii=False))


def save(res: dict, prefix: str) -> None:
    d = HERE / "results"
    d.mkdir(exist_ok=True)
    p = d / f"{prefix}_{datetime.now():%Y%m%d-%H%M%S}.json"
    p.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", p.relative_to(HERE.parents[1]))


if __name__ == "__main__":
    main(sys.argv[1:])
