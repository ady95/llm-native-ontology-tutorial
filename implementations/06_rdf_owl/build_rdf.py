"""PostgreSQL의 기준 정보와 정비 이력을 RDF(Turtle)로 옮긴다 — 12-3.

    python implementations/06_rdf_owl/build_rdf.py          → data/mfg-data.ttl

옮기는 범위: 공장, 라인, 설비, ERP 자산, 부품과 장착 관계, 정비 작업, 직원, 부서.
생산 실적과 검사 기록(지표 계산용)은 옮기지 않는다. 지표는 30장 Semantic Layer에서 다룬다.

데이터베이스에 없는 대응 지식은 이 파일에 직접 적었다. 출처는 각 상수의 주석에 있다.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import XSD

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from common.database.db import connect  # noqa: E402

MFG = Namespace("https://example.org/ai-mfg/ontology#")
BASE = "https://example.org/ai-mfg/id/"
OUT = HERE / "data" / "mfg-data.ttl"

# 공장 코드 대응. 데이터베이스에는 없고 규정 문서(policies/equipment_id_management.md 3절)에만 있다.
MES_TO_ERP_FACTORY = {"PT": "F100", "GM": "F200", "CW": "F300"}

# MES 설비 유형 → 어휘의 클래스
TYPE_CLASS = {"CNC가공기": MFG.CNCMachine, "프레스": MFG.Press, "사출성형기": MFG.InjectionMoldingMachine,
              "도장설비": MFG.PaintingSystem, "비전검사기": MFG.VisionInspector, "컨베이어": MFG.Conveyor,
              "용접로봇": MFG.WeldingRobot, "조립로봇": MFG.AssemblyRobot}

# ERP 자산명에 설비 ID가 들어 있다: "용접로봇 (E-305)", "용접로봇 (E-305 교체분)"
ASSET_EQUIPMENT = re.compile(r"\((E-\d+)")
# 교체 내역은 ERP 자산 비고에 있다: "... 후속 자산 EQ-000412"
SUCCESSOR = re.compile(r"후속 자산\s*(EQ-\d+)")


def iri(kind: str, code: str) -> URIRef:
    return URIRef(f"{BASE}{kind}/{code}")


def rows(cur, sql: str):
    cur.execute(sql)
    return cur.fetchall()


def build() -> Graph:
    g = Graph()
    g.bind("mfg", MFG)
    for kind in ("factory", "line", "equipment", "asset", "part", "mo", "employee", "dept"):
        g.bind(kind, Namespace(f"{BASE}{kind}/"))

    def node(kind, code, cls, label=None):
        s = iri(kind, code)
        g.add((s, RDF.type, cls))
        g.add((s, MFG.code, Literal(code)))
        if label:
            g.add((s, URIRef("http://www.w3.org/2000/01/rdf-schema#label"), Literal(label, lang="ko")))
        return s

    with connect() as conn, conn.cursor() as cur:
        erp_to_mes = {v: k for k, v in MES_TO_ERP_FACTORY.items()}
        for code, name, _region in rows(cur, "SELECT factory_code, factory_name, region FROM erp.factory"):
            f = node("factory", code, MFG.Factory, name)
            g.add((f, MFG.erpCode, Literal(code)))
            g.add((f, MFG.mesCode, Literal(erp_to_mes[code])))

        for line_id, name, plant in rows(cur, "SELECT line_id, line_name, plant_code FROM mes.line"):
            ln = node("line", line_id, MFG.Line, name)
            g.add((ln, MFG.inFactory, iri("factory", MES_TO_ERP_FACTORY[plant])))

        for eid, line_id, etype, model, mes_asset, installed in rows(
                cur, "SELECT equipment_id, line_id, equipment_type, model, erp_asset_no, installed_on FROM mes.equipment"):
            e = node("equipment", eid, TYPE_CLASS[etype], f"{etype} {eid}")
            g.add((e, MFG.inLine, iri("line", line_id)))
            g.add((e, MFG.model, Literal(model)))
            g.add((e, MFG.installedOn, Literal(installed, datatype=XSD.date)))
            if mes_asset:
                g.add((e, MFG.mesErpAssetNo, Literal(mes_asset)))

        for aid, name, status, acquired, remark in rows(
                cur, "SELECT asset_id, asset_name, status, acquired_on, COALESCE(remark, '') FROM erp.asset"):
            a = node("asset", aid, MFG.Asset, name)
            g.add((a, MFG.assetStatus, Literal(status)))
            g.add((a, MFG.acquiredOn, Literal(acquired, datatype=XSD.date)))
            if remark:
                g.add((a, MFG.remark, Literal(remark)))
            if m := SUCCESSOR.search(remark):
                g.add((a, MFG.replacedBy, iri("asset", m.group(1))))
            if m := ASSET_EQUIPMENT.search(name):
                e = iri("equipment", m.group(1))
                g.add((e, MFG.currentAsset if status == "ACTIVE" else MFG.hasAsset, a))

        for part, name, spec in rows(cur, "SELECT part_no, part_name, spec FROM cmms.component"):
            p = node("part", part, MFG.Component, name)
            g.add((p, MFG.spec, Literal(spec)))
        for aid, part in rows(cur, "SELECT asset_id, part_no FROM cmms.equipment_component"):
            g.add((iri("asset", aid), MFG.hasComponent, iri("part", part)))

        for dept, name, fac in rows(cur, "SELECT dept_code, dept_name, factory_code FROM erp.department"):
            d = node("dept", dept, MFG.Department, name)
            if fac:
                g.add((d, MFG.departmentOf, iri("factory", fac)))
        for emp, dept, role in rows(cur, "SELECT emp_id, dept_code, role FROM erp.employee"):
            # 직원 이름은 옮기지 않는다. 식별자와 소속, 직무만 필요하다.
            e = node("employee", emp, MFG.Employee)
            g.add((e, MFG.inDepartment, iri("dept", dept)))
            g.add((e, MFG.role, Literal(role)))

        for (oid, aid, otype, stopped, req_by, req_at, done_at, cost, appr_by, appr_at) in rows(
                cur, """SELECT order_id, asset_id, order_type, line_stopped, requested_by, requested_at,
                               completed_at, cost_krw, NULLIF(approved_by, ''), approved_at
                        FROM cmms.maintenance_order"""):
            o = node("mo", oid, MFG.MaintenanceOrder)
            g.add((o, MFG.onAsset, iri("asset", aid)))
            g.add((o, MFG.orderType, Literal(otype)))
            g.add((o, MFG.lineStopped, Literal(stopped)))
            g.add((o, MFG.requestedBy, iri("employee", req_by)))
            g.add((o, MFG.requestedAt, Literal(req_at, datatype=XSD.dateTime)))
            g.add((o, MFG.costKrw, Literal(cost)))
            if done_at:
                g.add((o, MFG.completedAt, Literal(done_at, datatype=XSD.dateTime)))
            if appr_by:
                g.add((o, MFG.approvedBy, iri("employee", appr_by)))
                g.add((o, MFG.approvedAt, Literal(appr_at, datatype=XSD.dateTime)))
    return g


def main() -> None:
    t0 = time.perf_counter()
    g = build()
    t1 = time.perf_counter()
    OUT.parent.mkdir(exist_ok=True)
    g.serialize(OUT, format="turtle")
    t2 = time.perf_counter()
    print(f"트리플 {len(g):,}개 · 주어 {len(set(g.subjects())):,}개 · 변환 {t1 - t0:.2f}초 · 저장 {t2 - t1:.2f}초")
    print(f"저장: {OUT.relative_to(HERE.parents[1])} ({OUT.stat().st_size / 1024:,.0f} KB)")


if __name__ == "__main__":
    main()
