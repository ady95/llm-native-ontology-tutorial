"""정비 요청 등록 전 사전 점검: 자산 상태(R-10), 권한(R-08), 중복 요청(R-07), 승인 필요 여부(R-04).

    python precheck.py --asset EQ-000412 --actor EMP-0014 --cost 3500000 [--line-stopped]
"""
from __future__ import annotations

import argparse
from datetime import date

from common.database.db import connect

AS_OF = date(2026, 11, 30)
V2_FROM = date(2026, 10, 1)


def approval_threshold(day: date) -> tuple[int, str]:
    return (3_000_000, "R-04 v2") if day >= V2_FROM else (5_000_000, "R-05 v1")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset", required=True)
    ap.add_argument("--actor", required=True, help="요청자 직원 ID")
    ap.add_argument("--cost", type=int)
    ap.add_argument("--line-stopped", action="store_true", help="라인 정지를 동반한 긴급 정비")
    a = ap.parse_args()
    asset_id = a.asset.strip().upper()
    blocked: list[str] = []
    notes: list[str] = []

    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT asset_name, factory_code, status, COALESCE(remark, '') FROM erp.asset WHERE asset_id = %s",
                    (asset_id,))
        asset = cur.fetchone()
        if not asset:
            print(f"판정: BLOCKED\n- R-10: ERP에 없는 자산번호 {asset_id}")
            return
        name, factory, status, remark = asset
        if status != "ACTIVE":
            blocked.append(f"R-10: {asset_id}는 {status} 자산입니다. {remark} "
                           "equipment-identity 스킬로 현재 자산번호를 확인하세요.")

        cur.execute("""SELECT e.dept_code, e.role, d.factory_code FROM erp.employee e
                       JOIN erp.department d USING (dept_code) WHERE e.emp_id = %s""", (a.actor,))
        emp = cur.fetchone()
        if not emp:
            blocked.append(f"R-08: 직원 {a.actor}를 찾을 수 없습니다")
        else:
            dept, role, emp_factory = emp
            ok = emp_factory == factory and (
                (dept.endswith("-MNT") and role in ("ENGINEER", "MANAGER")) or role == "PLANT_MANAGER")
            if not ok:
                blocked.append(f"R-08: 요청자 {a.actor}({dept}, {role})는 {factory} 공장 설비({name})의 "
                               "정비 요청 권한이 없습니다. 해당 공장 설비관리팀 직원과 공장장만 등록할 수 있습니다.")

        cur.execute("""SELECT request_id, status, requested_at::date, reason FROM cmms.maintenance_request
                       WHERE asset_id = %s AND status IN ('OPEN', 'APPROVED') ORDER BY requested_at""", (asset_id,))
        for rid, st, day, reason in cur.fetchall():
            blocked.append(f"R-07: 같은 자산에 처리 중인 요청 {rid}({st}, {day}, {reason})이 있습니다. "
                           "새 요청 대신 기존 요청에 내용을 추가하세요.")

    if a.cost is None:
        notes.append("승인 필요 여부: 예상 비용이 없어 판단하지 않았습니다")
    else:
        limit, rule = approval_threshold(AS_OF)
        if a.cost >= limit and a.line_stopped:
            notes.append(f"승인 필요: {a.cost:,}원 ≥ {limit:,}원({rule}). 라인 정지 긴급 정비라 "
                         "작업 후 24시간 이내 사후 승인 가능(R-06)")
        elif a.cost >= limit:
            notes.append(f"승인 필요: {a.cost:,}원 ≥ {limit:,}원({rule}). 작업 전에 공장장 승인을 받아야 합니다")
        else:
            notes.append(f"승인 불필요: {a.cost:,}원 < {limit:,}원({rule})")

    print(f"대상: {asset_id} {name} ({factory}, {status})")
    print(f"판정: {'BLOCKED' if blocked else 'ALLOWED'}")
    for line in blocked + notes:
        print(f"- {line}")


if __name__ == "__main__":
    main()
