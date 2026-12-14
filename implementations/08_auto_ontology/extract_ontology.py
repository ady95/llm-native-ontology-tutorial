"""Auto Ontology가 만든 의미 모델을 AO 메타 DB에서 꺼내 JSON으로 저장하고 채점한다 (19장).

AO 메타 DB(Postgres)는 실습 스택 안에서만 열려 있으므로 docker exec + psql로 읽는다.

    python extract_ontology.py --out results/ontology_run1.json
    python extract_ontology.py --score results/ontology_run*.json   # 저장한 실행들을 비교

채점 기준(EXPECTED)은 17-3의 가설 표와 22장 데이터 설계에서 정한 '정답 관계'다.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

CONTAINER = "ao-tutorial-postgres-1"

QUERY = r"""
with col as (
  select c.id, s.name||'.'||t.name||'.'||c.name as fq, t.id as table_id
  from catalog_column c join catalog_table t on t.id=c.table_id
  join catalog_schema s on s.id=t.schema_id
), tbl as (
  select t.id, s.name||'.'||t.name as fq, t.is_junction_table
  from catalog_table t join catalog_schema s on s.id=t.schema_id
)
select json_build_object(
  'terms', (select json_agg(json_build_object(
      'table', tbl.fq, 'term', te.name, 'description', te.description,
      'synonyms', te.synonyms, 'status', te.generation_status) order by tbl.fq)
    from table__term tt join term te on te.id=tt.term_id join tbl on tbl.id=tt.table_id),
  'tables_without_term', (select json_agg(fq order by fq) from tbl
    where id not in (select table_id from table__term)),
  'attributes', (select json_agg(json_build_object(
      'column', col.fq, 'attribute', ca.name, 'term', ca.term_name,
      'description', ca.description) order by col.fq)
    from column__has_attribute h join column_attribute ca on ca.id=h.attribute_id
    join col on col.id=h.column_id),
  'declared_fks', (select json_agg(json_build_object('from', a.fq, 'to', b.fq) order by a.fq)
    from column__foreign_key f join col a on a.id=f.source_column_id
    join col b on b.id=f.target_column_id),
  'semantic_fks', (select json_agg(json_build_object(
      'from', col.fq, 'to_term', ca.term_name,
      'to', (select tbl.fq from tbl where tbl.id=ca.table_id)||'.'||ca.source_column,
      'use_in_join_paths', f.use_in_join_paths) order by col.fq)
    from column__semantic_fk f join col on col.id=f.column_id
    join column_attribute ca on ca.id=f.attribute_id),
  'sql_attributes', (select json_agg(json_build_object(
      'name', name, 'expression', expression, 'source', source)) from sql_attribute),
  'compilations', (select json_agg(json_build_object(
      'started_at', started_at, 'finished_at', finished_at, 'status', status) order by id)
    from semantic_compilation_history)
)
"""

# 정답 관계: (출발 컬럼, 도착 컬럼, 설명). 선언 FK가 없는 시스템 간 관계가 핵심이다.
EXPECTED = [
    ("cmms.maintenance_order.asset_id", "erp.asset.asset_id", "정비지시→ERP 자산"),
    ("cmms.maintenance_request.asset_id", "erp.asset.asset_id", "정비요청→ERP 자산"),
    ("cmms.equipment_component.asset_id", "erp.asset.asset_id", "설비부품→ERP 자산"),
    ("mes.equipment.erp_asset_no", "erp.asset.asset_id", "MES 설비→ERP 자산"),
    ("mes.production_event.product_code", "erp.product.product_code", "생산실적→제품"),
    ("qms.inspection.inspector_id", "erp.employee.emp_id", "검사자→직원"),
    ("cmms.maintenance_order.requested_by", "erp.employee.emp_id", "정비 요청자→직원"),
    ("cmms.maintenance_order.approved_by", "erp.employee.emp_id", "정비 승인자→직원"),
    ("cmms.maintenance_request.requested_by", "erp.employee.emp_id", "요청 등록자→직원"),
    ("qms.inspection.lot_no", "mes.production_event.lot_no", "검사 LOT→생산 LOT"),
    ("mes.line.plant_code", "erp.factory.factory_code", "MES 공장 코드→ERP 공장 (값 변환 필요)"),
]


def extract() -> dict:
    out = subprocess.run(
        ["docker", "exec", "-i", CONTAINER, "psql", "-U", "postgres",
         "-d", "auto_ontology", "-tA", "-v", "ON_ERROR_STOP=1"],
        input=QUERY, capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def score(onto: dict) -> dict:
    found = {(f["from"], f["to"]) for f in onto["semantic_fks"] or []}
    declared = {(f["from"], f["to"]) for f in onto["declared_fks"] or []}
    rows = [{"from": a, "to": b, "label": label, "found": (a, b) in found}
            for a, b, label in EXPECTED]
    inferred = sorted(found - declared)
    wrong = [f"{a} -> {b}" for a, b in inferred
             if (a, b) not in {(x, y) for x, y, _ in EXPECTED}]
    return {
        "terms": len(onto["terms"] or []),
        "attributes": len(onto["attributes"] or []),
        "semantic_fks": len(found),
        "declared_fks_kept": len(found & declared),
        "inferred_fks": len(inferred),
        "expected_found": sum(r["found"] for r in rows),
        "expected_total": len(rows),
        "unexpected_inferred": wrong,
        "sql_attributes": len(onto["sql_attributes"] or []),
        "detail": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--score", nargs="*", type=Path)
    args = ap.parse_args()

    if args.score:
        table = {}
        for p in args.score:
            s = score(json.loads(p.read_text(encoding="utf-8"))["ontology"])
            table[p.stem] = s
            print(f"{p.stem}: 용어 {s['terms']}, 속성 {s['attributes']}, "
                  f"의미FK {s['semantic_fks']} (선언 {s['declared_fks_kept']} + 추론 {s['inferred_fks']}), "
                  f"정답 {s['expected_found']}/{s['expected_total']}, 오답 {len(s['unexpected_inferred'])}")
        labels = [label for _, _, label in EXPECTED]
        for i, label in enumerate(labels):
            marks = " ".join("O" if t["detail"][i]["found"] else "-" for t in table.values())
            print(f"  {marks}  {label}")
        return 0

    onto = extract()
    result = {"ontology": onto, "score": score(onto)}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    s = result["score"]
    print(json.dumps({k: v for k, v in s.items() if k != "detail"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
