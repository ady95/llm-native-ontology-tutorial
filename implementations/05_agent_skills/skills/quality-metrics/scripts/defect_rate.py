"""월간 불량률을 공장별 또는 설비별로 계산한다.

    python defect_rate.py --month 2026-11 --by factory
    python defect_rate.py --month 2026-11 --by equipment --top 5 [--metric official|v1|field]
"""
from __future__ import annotations

import argparse
from datetime import date

from common.database.db import connect

PLANTS = {"PT": "F100 평택공장", "GM": "F200 구미공장", "CW": "F300 창원공장"}
MIN_FOR_RANKING = 5   # R-03
DEFINITIONS = {
    "official": "공식 불량률(v2) = 유효 최초 검사 중 불합격 / 유효 최초 검사 (재검사·무효 검사 제외)",
    "v1": "구 기준(v1, 폐지) = 전체 검사 중 불합격 / 전체 검사 (재검사 포함)",
    "field": "현장 불량률(참고 지표) = 현장 집계 불량 수량 / 생산 수량",
}


def month_range(month: str) -> tuple[date, date]:
    y, m = map(int, month.split("-"))
    return date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1)


def compute(cur, metric: str, by: str, start: date, end: date) -> list[tuple[str, int, int]]:
    key = "e.equipment_id" if by == "equipment" else "l.plant_code"
    if metric == "field":
        cur.execute(f"""SELECT {key}, SUM(p.qty_defect_reported), SUM(p.qty_produced)
                        FROM mes.production_event p
                        JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
                        WHERE p.started_at >= %s AND p.started_at < %s GROUP BY 1""", (start, end))
    else:
        cond = "AND NOT i.is_reinspection AND i.is_valid" if metric == "official" else ""
        having = f"HAVING COUNT(*) >= {MIN_FOR_RANKING}" if by == "equipment" else ""
        cur.execute(f"""SELECT {key}, COUNT(*) FILTER (WHERE i.result = 'FAIL'), COUNT(*)
                        FROM qms.inspection i
                        JOIN mes.production_event p ON p.lot_no = i.lot_no
                        JOIN mes.equipment e ON e.equipment_id = p.equipment_id
                        JOIN mes.line l ON l.line_id = e.line_id
                        WHERE i.inspected_at >= %s AND i.inspected_at < %s {cond}
                        GROUP BY 1 {having}""", (start, end))
    return [(k, int(bad), int(total)) for k, bad, total in cur.fetchall() if total]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", required=True, help="YYYY-MM")
    ap.add_argument("--by", choices=["factory", "equipment"], default="factory")
    ap.add_argument("--metric", choices=list(DEFINITIONS), default="official")
    ap.add_argument("--top", type=int, default=0)
    a = ap.parse_args()
    start, end = month_range(a.month)
    with connect() as conn, conn.cursor() as cur:
        rows = compute(cur, a.metric, a.by, start, end)
    rows.sort(key=lambda r: (-r[1] / r[2], r[0]))
    if a.top:
        rows = rows[:a.top]
    unit = "불량 수량/생산 수량" if a.metric == "field" else "불합격/검사 건수"
    print(f"{a.month} {DEFINITIONS[a.metric]}")
    if a.by == "equipment" and a.metric != "field":
        print(f"(월간 검사 {MIN_FOR_RANKING}건 미만 설비는 순위에서 제외, R-03)")
    for i, (k, bad, total) in enumerate(rows, 1):
        name = PLANTS.get(k, k)
        print(f"{i}. {name}: {bad / total * 100:.2f}% ({unit} {bad:,}/{total:,})")


if __name__ == "__main__":
    main()
