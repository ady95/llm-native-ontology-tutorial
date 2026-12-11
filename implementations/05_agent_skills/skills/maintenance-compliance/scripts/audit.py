"""정비 규정 점검.

    python audit.py approvals --since 2026-10-01     승인 규정(R-04/R-05, R-06) 위반
    python audit.py pm-overdue [--as-of 2026-11-30]  예방정비 주기(R-09) 초과
"""
from __future__ import annotations

import argparse
import re
from datetime import date, timedelta

from common.database.db import connect

V2_FROM = date(2026, 10, 1)
PM_CYCLE_DAYS = 90


def equipment_id(asset_name: str) -> str:
    m = re.search(r"\((E-\d+)", asset_name or "")
    return m.group(1) if m else "?"


def approvals(cur, since: date) -> None:
    cur.execute("""SELECT o.order_id, o.asset_id, a.asset_name, o.requested_at, o.completed_at, o.cost_krw,
                          o.line_stopped, NULLIF(o.approved_by, ''), o.approved_at
                   FROM cmms.maintenance_order o LEFT JOIN erp.asset a USING (asset_id)
                   WHERE o.requested_at >= %s ORDER BY o.requested_at""", (since,))
    found = []
    for oid, asset, name, req, done, cost, stopped, approver, appr_at in cur.fetchall():
        limit, rule = (3_000_000, "R-04 v2") if req.date() >= V2_FROM else (5_000_000, "R-05 v1")
        if cost < limit:
            continue
        if not approver:
            why = f"승인 기록 없음 ({rule}: {limit // 10_000}만 원 이상)"
        elif stopped and done and appr_at > done + timedelta(hours=24):
            why = f"긴급 정비 사후 승인이 완료 후 {(appr_at - done).total_seconds() / 3600:.0f}시간 뒤 (R-06: 24시간 이내)"
        elif not stopped and done and appr_at > done:
            why = f"작업 완료 후 승인 ({rule}: 작업 전 승인)"
        else:
            continue
        found.append(f"{oid} {asset}({equipment_id(name)}) 요청 {req:%Y-%m-%d} 비용 {cost:,}원 - {why}")
    print(f"{since} 이후 요청된 정비 중 승인 규정 위반 {len(found)}건")
    print("\n".join(found) or "없음")


def pm_overdue(cur, as_of: date) -> None:
    cur.execute("""SELECT a.asset_id, a.asset_name, a.factory_code, MAX(o.completed_at)::date
                   FROM erp.asset a LEFT JOIN cmms.maintenance_order o
                        ON o.asset_id = a.asset_id AND o.order_type = 'PM' AND o.completed_at <= %s
                   WHERE a.status = 'ACTIVE' GROUP BY 1, 2, 3 ORDER BY 4 NULLS FIRST""",
                (as_of + timedelta(days=1),))
    rows = [(aid, name, fac, last) for aid, name, fac, last in cur.fetchall()
            if last is None or (as_of - last).days > PM_CYCLE_DAYS]
    print(f"{as_of} 기준 마지막 예방정비 후 {PM_CYCLE_DAYS}일 초과 설비 {len(rows)}대 (R-09)")
    for aid, name, fac, last in rows:
        since = f"마지막 PM {last}, {(as_of - last).days}일 경과" if last else "PM 기록 없음"
        print(f"{equipment_id(name)} {aid} {name} ({fac}) - {since}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("approvals")
    s1.add_argument("--since", default="2026-10-01")
    s2 = sub.add_parser("pm-overdue")
    s2.add_argument("--as-of", default="2026-11-30")
    a = ap.parse_args()
    with connect() as conn, conn.cursor() as cur:
        if a.cmd == "approvals":
            approvals(cur, date.fromisoformat(a.since))
        else:
            pm_overdue(cur, date.fromisoformat(a.as_of))


if __name__ == "__main__":
    main()
