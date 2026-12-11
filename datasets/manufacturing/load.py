"""생성된 CSV를 PostgreSQL에 적재한다.

사용:
    python -m datasets.manufacturing.load            # .env의 POSTGRES_* 사용
    python -m datasets.manufacturing.load --check    # 적재 후 테이블별 건수와 기준 질의 확인

스키마(erp, mes, qms, cmms)를 지우고 다시 만든 뒤 적재한다.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent.parent

# 외래 키 순서를 지키는 적재 순서
LOAD_ORDER = [
    "erp.factory", "erp.department", "erp.employee", "erp.product", "erp.asset",
    "mes.line", "mes.equipment", "mes.production_event",
    "qms.defect_code", "qms.inspection", "qms.defect",
    "cmms.component", "cmms.equipment_component", "cmms.maintenance_order",
    "cmms.maintenance_request",
]

CHECK_SQL = """
-- 2026년 11월 설비별 공식 불량률(v2) 상위 3개: 재검사·무효 검사 제외, 최소 5건
SELECT e.equipment_id,
       COUNT(*)                                        AS inspections,
       ROUND(AVG((i.result = 'FAIL')::int)::numeric, 4) AS official_defect_rate
FROM qms.inspection i
JOIN mes.production_event e ON e.lot_no = i.lot_no
WHERE i.inspected_at >= '2026-11-01' AND i.inspected_at < '2026-12-01'
  AND NOT i.is_reinspection AND i.is_valid
GROUP BY e.equipment_id
HAVING COUNT(*) >= 5
ORDER BY official_defect_rate DESC, e.equipment_id
LIMIT 3
"""


def dsn() -> str:
    load_dotenv(ROOT / ".env")
    return (f"host={os.getenv('POSTGRES_HOST', 'localhost')} port={os.getenv('POSTGRES_PORT', '5432')} "
            f"dbname={os.getenv('POSTGRES_DB', 'manufacturing')} user={os.getenv('POSTGRES_USER', 'ontology')} "
            f"password={os.environ['POSTGRES_PASSWORD']}")


def load(generated: Path):
    csv_dir = generated / "csv"
    with psycopg.connect(dsn()) as conn, conn.cursor() as cur:
        cur.execute((BASE / "sql" / "schema.sql").read_text(encoding="utf-8"))
        for table in LOAD_ORDER:
            path = csv_dir / f"{table}.csv"
            with path.open("r", encoding="utf-8") as f:
                header = f.readline().strip()
                with cur.copy(f"COPY {table} ({header}) FROM STDIN WITH (FORMAT csv)") as copy:
                    for line in f:
                        copy.write(line)
        conn.commit()


def check(generated: Path):
    manifest = json.loads((generated / "manifest.json").read_text(encoding="utf-8"))
    ok = True
    with psycopg.connect(dsn()) as conn, conn.cursor() as cur:
        for table in LOAD_ORDER:
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            n = cur.fetchone()[0]
            expected = manifest["tables"][table]["rows"]
            ok &= n == expected
            print(f"  {table:<28} {n:>7,}행  {'OK' if n == expected else f'불일치(기대 {expected})'}")
        print("\n2026-11 공식 불량률 상위 3개 설비")
        cur.execute(CHECK_SQL)
        for row in cur.fetchall():
            print(f"  {row[0]:<8} 검사 {row[1]:>3}건  불량률 {row[2]}")
    return ok


def main():
    ap = argparse.ArgumentParser(description="데이터셋을 PostgreSQL에 적재")
    ap.add_argument("--generated", type=Path, default=BASE / "generated")
    ap.add_argument("--check", action="store_true", help="적재 후 검증 질의 실행")
    args = ap.parse_args()
    load(args.generated)
    print("적재 완료")
    if args.check and not check(args.generated):
        raise SystemExit("건수 불일치")


if __name__ == "__main__":
    main()
