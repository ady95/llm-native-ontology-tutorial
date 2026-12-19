"""템플릿 확장 질문 세트(bench_v1)를 만든다 — 39장.

    python -m benchmark.questions.gen_bench_v1            # benchmark/questions/bench_v1.yaml 생성

손으로 쓴 질문(seed_v0 등 52문항)은 12문항짜리 세트가 많아 시스템 사이 차이가 작으면 우연과 구별되지 않는다.
같은 질문 틀(템플릿)에 공장·월·설비를 바꿔 넣어 문항 수를 늘린다. 정답은 이 파일의 SQL로 DB에서 계산한다.

정답 SQL은 온톨로지 정의(ontology_core)를 쓰지 않는다. 데이터 생성기가 데이터를 만든 규칙을 그대로 따른다.
  - 공장: MES 공장 코드 PT·GM·CW가 ERP 공장 F100·F200·F300과 같다.
  - 설비와 ERP 자산: 자산 이름의 "(E-xxx" 가 설비 ID다. 교체된 E-305는 옛 자산과 새 자산을 모두 가진다.
    MES의 erp_asset_no는 비어 있거나(5대) 교체 전 번호로 남아 있어(E-305) 정답 계산에 쓰지 않는다.
  - 공식 불량률(v2, 2026-09-01 시행): 유효한 최초 검사 중 불합격 / 유효한 최초 검사.
  - 승인 규정: 요청일이 2026-10-01 이후면 300만 원(v2), 이전이면 500만 원(v1) 이상에 공장장 승인.
    라인 정지 긴급 정비는 완료 후 24시간 안에 사후 승인하면 된다(R-06).
  - 예방정비 주기: 90일(R-09), 기준 시각 2026-11-30.

Level은 seed_v0과 같은 뜻이다: 2 관계, 3 데이터 조회, 4 업무 의미, 5 규칙 판단.

설비를 고르는 방식: 식별자 함정이 있는 설비(E-305, erp_asset_no 누락 설비)와 함정이 없는 설비를 같은 수로 뽑는다.
함정 설비만 고르면 온톨로지에 유리하고, 빼면 불리하다. 결과는 두 묶음을 나눠서도 보고한다(trap 필드).
"""
from __future__ import annotations

import random
import re
from datetime import date
from pathlib import Path

import yaml

from common.database.db import connect

OUT = Path(__file__).resolve().parent / "bench_v1.yaml"
SEED = 20261219
AS_OF = date(2026, 11, 30)
FACTORIES = [("F100", "평택공장", "PT"), ("F200", "구미공장", "GM"), ("F300", "창원공장", "CW")]
MONTHS = [9, 10, 11]


def month_range(m: int) -> tuple[str, str]:
    return f"2026-{m:02d}-01", (f"2026-{m + 1:02d}-01" if m < 12 else "2027-01-01")


def equipment_assets(cur) -> dict[str, list[str]]:
    """설비 ID -> ERP 자산번호 목록 (자산 이름 기준, 교체 전후 모두)."""
    cur.execute("SELECT asset_id, asset_name FROM erp.asset")
    out: dict[str, list[str]] = {}
    for aid, name in cur.fetchall():
        m = re.search(r"\((E-\d+)", name)
        if m:
            out.setdefault(m.group(1), []).append(aid)
    return out


def trap_equipment(cur) -> set[str]:
    cur.execute("SELECT equipment_id FROM mes.equipment WHERE COALESCE(erp_asset_no, '') = ''")
    missing = {r[0] for r in cur.fetchall()}
    return missing | {"E-305"}


def t1_production(cur) -> list[dict]:
    qs = []
    for fcode, fname, plant in FACTORIES:
        for m in MONTHS:
            lo, hi = month_range(m)
            cur.execute("""SELECT SUM(p.qty_produced) FROM mes.production_event p
                           JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
                           WHERE l.plant_code = %s AND p.started_at >= %s AND p.started_at < %s""", (plant, lo, hi))
            qs.append({"id": f"T-PRD-{fcode}-{m:02d}", "template": "production", "level": 3, "category": "data_aggregation",
                       "question": f"2026년 {m}월 {fname}의 생산 수량은 몇 개인가요?",
                       "expected": {"number": int(cur.fetchone()[0]), "rel_tol": 0.0}, "trap": False})
    return qs


def t2_defect_rate(cur) -> list[dict]:
    qs = []
    for fcode, fname, plant in FACTORIES:
        for m in MONTHS:
            lo, hi = month_range(m)
            cur.execute("""SELECT COUNT(*) FILTER (WHERE i.result = 'FAIL'), COUNT(*)
                           FROM qms.inspection i JOIN mes.production_event p USING (lot_no)
                           JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
                           WHERE l.plant_code = %s AND i.inspected_at >= %s AND i.inspected_at < %s
                             AND NOT i.is_reinspection AND i.is_valid""", (plant, lo, hi))
            fail, total = cur.fetchone()
            qs.append({"id": f"T-DFR-{fcode}-{m:02d}", "template": "defect_rate", "level": 4, "category": "business_semantics",
                       "question": f"2026년 {m}월 {fname}의 공식 불량률은 몇 %인가요?",
                       "expected": {"percent": round(100 * fail / total, 2), "abs_tol": 0.1,
                                    "fail": fail, "inspections": total}, "trap": False})
    return qs


def pick_equipment(cur, rng: random.Random, n_each: int, candidates: set[str]) -> list[str]:
    traps = sorted(trap_equipment(cur) & candidates)
    normal = sorted(candidates - set(traps))
    chosen = (["E-305"] if "E-305" in traps else []) + rng.sample([t for t in traps if t != "E-305"], n_each - 1)
    return chosen + rng.sample(normal, n_each)


def t3_maint_cost(cur, rng: random.Random, assets: dict[str, list[str]]) -> list[dict]:
    lo, hi = month_range(11)
    cost = {}
    for eq, aids in assets.items():
        cur.execute("""SELECT COALESCE(SUM(cost_krw), 0), COUNT(*) FROM cmms.maintenance_order
                       WHERE asset_id = ANY(%s) AND requested_at >= '2026-06-01' AND requested_at < %s""", (aids, hi))
        total, n = cur.fetchone()
        if n:
            cost[eq] = (int(total), n)
    qs = []
    for eq in pick_equipment(cur, rng, 4, set(cost)):
        total, n = cost[eq]
        qs.append({"id": f"T-MNT-{eq}", "template": "maint_cost", "level": 2, "category": "relationship",
                   "question": f"설비 {eq}의 2026년 6월~11월 정비 비용 합계는 얼마인가요?",
                   "expected": {"number": total, "rel_tol": 0.0, "orders": n},
                   "trap": eq in trap_equipment(cur)})
    return qs


def violations(cur, lo: str, hi: str) -> list[str]:
    # 승인자는 그 설비가 있는 공장의 공장장이어야 한다.
    cur.execute("""SELECT o.order_id FROM cmms.maintenance_order o JOIN erp.asset a USING (asset_id)
                   LEFT JOIN (erp.employee pm JOIN erp.department d USING (dept_code))
                          ON pm.emp_id = o.approved_by AND pm.role = 'PLANT_MANAGER' AND d.factory_code = a.factory_code
                   WHERE o.requested_at >= %s AND o.requested_at < %s
                     AND o.cost_krw >= CASE WHEN o.requested_at >= '2026-10-01' THEN 3000000 ELSE 5000000 END
                     AND (pm.emp_id IS NULL
                          OR (o.line_stopped AND o.approved_at > o.completed_at + interval '24 hours')
                          OR (NOT o.line_stopped AND o.approved_at > o.completed_at))
                   ORDER BY o.order_id""", (lo, hi))
    return [r[0] for r in cur.fetchall()]


def t4_approval(cur) -> list[dict]:
    qs = []
    for m in [7, 8, 9, 10, 11]:
        lo, hi = month_range(m)
        qs.append({"id": f"T-APR-{m:02d}", "template": "approval", "level": 5, "category": "rule",
                   "question": f"2026년 {m}월에 요청된 정비 작업 중 승인 규정을 어긴 작업이 있나요? 있으면 작업 번호를 알려주세요.",
                   "expected": {"orders": violations(cur, lo, hi)}, "trap": False})
    return qs


def t5_pm(cur, rng: random.Random, assets: dict[str, list[str]]) -> list[dict]:
    last = {}
    for eq, aids in assets.items():
        cur.execute("""SELECT MAX(completed_at)::date FROM cmms.maintenance_order
                       WHERE asset_id = ANY(%s) AND order_type = 'PM' AND completed_at <= '2026-11-30 23:59:59'""", (aids,))
        d = cur.fetchone()[0]
        if d:
            last[eq] = d
    qs = []
    for eq in pick_equipment(cur, rng, 4, set(last)):
        d = last[eq]
        days = (AS_OF - d).days
        qs.append({"id": f"T-PM-{eq}", "template": "pm_overdue", "level": 5, "category": "knowledge_data",
                   "question": f"2026년 11월 30일 기준으로 설비 {eq}는 예방정비 주기를 넘겼나요? 마지막 예방정비 완료일도 알려주세요.",
                   "expected": {"last_pm": d.isoformat(), "days": days, "overdue": days > 90},
                   "trap": eq in trap_equipment(cur)})
    return qs


def main() -> None:
    rng = random.Random(SEED)
    with connect() as conn, conn.cursor() as cur:
        assets = equipment_assets(cur)
        qs = t1_production(cur) + t2_defect_rate(cur) + t3_maint_cost(cur, rng, assets) + t4_approval(cur) \
            + t5_pm(cur, rng, assets)
    doc = {"dataset": "manufacturing-v0.1", "as_of": "2026-11-30 23:59:59", "generator": "gen_bench_v1.py",
           "seed": SEED, "questions": qs}
    header = ("# 템플릿 확장 질문 세트 (bench_v1) — gen_bench_v1.py가 생성. 손으로 고치지 않는다.\n"
              "# 정답(expected)은 평가용이다. 평가 대상 에이전트에게 주지 않는다.\n")
    OUT.write_text(header + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
    print(f"{len(qs)}문항 -> {OUT.name}")
    for q in qs:
        print(q["id"], q["trap"], q["expected"])


if __name__ == "__main__":
    main()
