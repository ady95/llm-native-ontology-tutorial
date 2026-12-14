"""B6용 RDF 사본을 만든다 — 25장.

    python implementations/06_rdf_owl/build_b6.py          → data/mfg-b6.nt

1. 12장 build_rdf.py의 기준 정보·정비 이력에 어휘(mfg.ttl, mfg-owl.ttl)를 더해 OWL 2 RL 추론(owlrl)을 적용한다.
2. 추론이 필요 없는 생산 실적, 품질 검사, 정비 요청을 더한다. 어휘와 IRI는 21·25장 Ontop 확장 매핑과 같다.
   공식 불량률 산정 대상 검사(OfficialInspection)도 Ontop 매핑과 같은 조건으로 넣는다.
3. 추론 결과까지 포함한 그래프를 N-Triples로 저장한다. B6 에이전트는 이 파일을 읽어 메모리에서 질의한다.

사본이므로 원천 DB가 바뀌면 다시 만들어야 한다. 에이전트가 등록한 정비 요청도 다시 만들기 전에는 보이지 않는다.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import owlrl
from rdflib import RDF, RDFS, Graph, Literal
from rdflib.namespace import XSD

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
from build_rdf import MFG, build, iri  # noqa: E402
from common.database.db import connect  # noqa: E402

ONTO = [HERE / "ontology" / "mfg.ttl", HERE / "ontology" / "mfg-owl.ttl"]
EXT = sorted((HERE.parent / "07_ontop" / "ext").glob("*.ttl"))
OUT = HERE / "data" / "mfg-b6.nt"


def add_quality_and_requests(g: Graph) -> int:
    n0 = len(g)
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT event_id, equipment_id, lot_no, started_at, qty_produced, qty_defect_reported
                       FROM mes.production_event""")
        for eid, eq, lot, started, qty, dq in cur.fetchall():
            r = iri("run", eid)
            g.add((r, RDF.type, MFG.ProductionRun))
            g.add((r, MFG.onEquipment, iri("equipment", eq)))
            g.add((r, MFG.lotNo, Literal(lot)))
            g.add((r, MFG.startedAt, Literal(started, datatype=XSD.dateTime)))
            g.add((r, MFG.qtyProduced, Literal(qty)))
            g.add((r, MFG.qtyDefectReported, Literal(dq)))
        cur.execute("""SELECT i.inspection_id, pe.event_id, i.inspected_at, i.result,
                              i.is_valid AND NOT i.is_reinspection
                       FROM qms.inspection i JOIN mes.production_event pe ON pe.lot_no = i.lot_no""")
        for iid, eid, at, result, official in cur.fetchall():
            s = iri("insp", iid)
            g.add((s, RDF.type, MFG.Inspection))
            if official:   # Ontop 매핑 official-inspection과 같은 조건 (R-01)
                g.add((s, RDF.type, MFG.OfficialInspection))
            g.add((s, MFG.ofRun, iri("run", eid)))
            g.add((s, MFG.inspectedAt, Literal(at, datatype=XSD.dateTime)))
            g.add((s, MFG.result, Literal(result)))
        cur.execute("""SELECT request_id, asset_id, requested_by, requested_at, estimated_cost_krw, status, reason
                       FROM cmms.maintenance_request WHERE request_id NOT LIKE 'AG-%'""")
        for rid, aid, emp, at, cost, status, reason in cur.fetchall():
            s = iri("request", rid)
            g.add((s, RDF.type, MFG.MaintenanceRequest))
            g.add((s, MFG.code, Literal(rid)))
            g.add((s, MFG.onAsset, iri("asset", aid)))
            g.add((s, MFG.requestedBy, iri("employee", emp)))
            g.add((s, MFG.requestedAt, Literal(at, datatype=XSD.dateTime)))
            g.add((s, MFG.estimatedCostKrw, Literal(cost)))
            g.add((s, MFG.requestStatus, Literal(status)))
            g.add((s, MFG.reason, Literal(reason)))
    return len(g) - n0


def main() -> None:
    t0 = time.perf_counter()
    g = build()
    for f in ONTO:
        g.parse(f)
    base = len(g)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    # owlrl은 리터럴을 주어로 하는 트리플("2026-07-12T..." rdf:type xsd:dateTime)도 만든다.
    # 표준 RDF가 아니어서 N-Triples로 저장하면 다시 읽을 수 없으므로 뺀다.
    for t in [t for t in g if isinstance(t[0], Literal)]:
        g.remove(t)
    t1 = time.perf_counter()
    inferred = len(g) - base
    for f in EXT:
        g.parse(f)
    g.add((MFG.OfficialInspection, RDFS.subClassOf, MFG.Inspection))
    added = add_quality_and_requests(g)
    t2 = time.perf_counter()
    OUT.parent.mkdir(exist_ok=True)
    g.serialize(OUT, format="nt", encoding="utf-8")
    t3 = time.perf_counter()
    print(f"기준 정보+어휘 {base:,} → 추론 +{inferred:,} ({t1 - t0:.1f}초) · 생산·검사·요청 +{added:,} ({t2 - t1:.1f}초)")
    print(f"합계 트리플 {len(g):,}개 · 저장 {t3 - t2:.1f}초 · {OUT.relative_to(HERE.parents[1])} "
          f"({OUT.stat().st_size / 1024 / 1024:,.1f} MB)")


if __name__ == "__main__":
    main()
