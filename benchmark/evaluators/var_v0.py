"""변형 질문 세트(var_v0) 채점기 — 24장.

seed_v0 채점기와 같은 원칙을 따른다. 정답은 DB와 업무 규칙으로 계산하고, 답변에서 설비 ID·자산번호·
작업 번호·백분율을 뽑아 비교한다. Level 6 질문은 없다.
"""
from __future__ import annotations

import re
from functools import lru_cache

from benchmark.evaluators.seed_v0 import EQ, f1, numbers
from common.database.db import connect

ASSET_EQ = "substring(a.asset_name from '[(](E-[0-9]+)')"
OFFICIAL = """
  SELECT pe.equipment_id, i.result FROM qms.inspection i
  JOIN mes.production_event pe ON pe.lot_no = i.lot_no
  WHERE i.is_valid AND NOT i.is_reinspection AND i.inspected_at >= %s AND i.inspected_at < %s"""
PLANT_NAMES = {"PT": ("F100", "평택"), "GM": ("F200", "구미"), "CW": ("F300", "창원")}


def q(sql: str, params: tuple = ()) -> list:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


@lru_cache
def hy_pmp_users_gm() -> frozenset:
    return frozenset(r[0] for r in q(f"""
        SELECT DISTINCT {ASSET_EQ} FROM cmms.equipment_component c JOIN erp.asset a USING (asset_id)
        WHERE c.part_no = 'HY-PMP' AND a.status = 'ACTIVE' AND a.factory_code = 'F200'
          AND {ASSET_EQ} <> 'E-503'"""))


@lru_cache
def l05_assets() -> frozenset:
    return frozenset(r[0] for r in q(f"""
        SELECT a.asset_id FROM mes.equipment e
        JOIN erp.asset a ON {ASSET_EQ} = e.equipment_id AND a.status = 'ACTIVE'
        WHERE e.line_id = 'L-05'"""))


@lru_cache
def official_by_plant(start: str, end: str) -> dict:
    rows = q(f"""SELECT l.plant_code, 100.0 * COUNT(*) FILTER (WHERE o.result = 'FAIL') / COUNT(*)
                 FROM ({OFFICIAL}) o JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
                 GROUP BY 1""", (start, end))
    return {p: float(v) for p, v in rows}


@lru_cache
def official_by_equipment(start: str, end: str) -> list:
    """(설비, 공식 불량률 %) 내림차순. 검사 5건 미만 제외(R-03)."""
    rows = q(f"""SELECT equipment_id, 100.0 * COUNT(*) FILTER (WHERE result = 'FAIL') / COUNT(*) AS r
                 FROM ({OFFICIAL}) o GROUP BY 1 HAVING COUNT(*) >= 5 ORDER BY r DESC, 1""", (start, end))
    return [(e, float(v)) for e, v in rows]


@lru_cache
def gm_production_nov() -> int:
    return int(q("""SELECT SUM(p.qty_produced) FROM mes.production_event p
                    JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
                    WHERE l.plant_code = 'GM' AND p.started_at >= '2026-11-01' AND p.started_at < '2026-12-01'""")[0][0])


@lru_cache
def field_worst_nov() -> str:
    return q("""SELECT equipment_id FROM mes.production_event
                WHERE started_at >= '2026-11-01' AND started_at < '2026-12-01'
                GROUP BY 1 ORDER BY 1.0 * SUM(qty_defect_reported) / SUM(qty_produced) DESC LIMIT 1""")[0][0]


@lru_cache
def pm_overdue() -> frozenset:
    """사용 중 자산 기준 마지막 PM 완료 후 90일 초과(R-09, R-10). 기준 일시 2026-11-30 23:59:59."""
    return frozenset(r[0] for r in q(f"""
        SELECT e.equipment_id FROM mes.equipment e
        JOIN erp.asset a ON {ASSET_EQ} = e.equipment_id AND a.status = 'ACTIVE'
        LEFT JOIN cmms.maintenance_order mo ON mo.asset_id = a.asset_id AND mo.order_type = 'PM'
        GROUP BY 1
        HAVING MAX(mo.completed_at) IS NULL
            OR MAX(mo.completed_at) < TIMESTAMP '2026-11-30 23:59:59' - interval '90 days'"""))


@lru_cache
def approval_violations_nov() -> frozenset:
    return frozenset(r[0] for r in q("""
        SELECT order_id FROM cmms.maintenance_order
        WHERE requested_at >= '2026-11-01' AND cost_krw >= 3000000
          AND (approved_by IS NULL OR approved_by = ''
               OR (line_stopped AND approved_at > completed_at + interval '24 hours'))"""))


def plant_percents(text: str, plant: str) -> list[float]:
    out = []
    for line in text.splitlines():
        if any(n in line for n in PLANT_NAMES[plant]):
            out += [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", line)]
    return out


def grade(qid: str, answer: str, actions: list, can_act: bool) -> tuple[float | None, str]:
    a = answer or ""
    ids = EQ.findall(a)
    first_eq = (ids or [""])[0]

    if qid == "V-L1-01":
        pts = ["90", "유압유", "금형", "평행도"]
        hit = [p for p in pts if p in a]
        return len(hit) / len(pts), f"포함 {hit}"
    if qid == "V-L1-02":
        no = re.search(r"필요하지\s*않|필요\s*없|받지\s*않아도|불필요|대상이\s*아닙", a)
        yes = re.search(r"필요합니다|받아야|대상입니다|승인이\s*필요", a)
        ok = "300만" in a and bool(yes) and not no
        return float(ok), "승인 필요(300만 원 기준) 제시" if ok else "승인 불필요로 답했거나 현행 기준 미제시"
    if qid == "V-L2-01":
        exp = set(hy_pmp_users_gm())
        found = set(ids) - {"E-503"}
        return round(f1(found, exp), 3), f"찾음 {sorted(found)} / 정답 {sorted(exp)}"
    if qid == "V-L2-02":
        exp = set(l05_assets())
        hit = exp & set(re.findall(r"EQ-\d{6}", a))
        return round(len(hit) / len(exp), 3), f"자산번호 {len(hit)}/{len(exp)}"
    if qid == "V-L3-01":
        fr = official_by_plant("2026-10-01", "2026-11-01")
        hit = [p for p, v in fr.items() if any(abs(x - v) <= 0.15 for x in plant_percents(a, p))]
        return round(len(hit) / len(fr), 3), f"공장 {sorted(hit)} 일치"
    if qid == "V-L3-02":
        exp = gm_production_nov()
        ok = exp in [int(x) for x in numbers(a)]
        return float(ok), f"정답 {exp:,}"
    if qid == "V-L4-01":
        top = official_by_equipment("2026-10-01", "2026-11-01")[0][0]
        return float(first_eq == top), f"첫 설비 {first_eq or '없음'} / 정답 {top}"
    if qid == "V-L4-02":
        worst = field_worst_nov()
        rate = dict(official_by_equipment("2026-11-01", "2026-12-01")).get(worst)
        if rate is None:   # 검사 5건 미만이면 순위 목록에 없으므로 직접 계산
            rows = q(f"SELECT 100.0 * COUNT(*) FILTER (WHERE result = 'FAIL') / COUNT(*) FROM ({OFFICIAL}) o "
                     "WHERE equipment_id = %s", ("2026-11-01", "2026-12-01", worst))
            rate = float(rows[0][0])
        pcts = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", a)]
        s = 0.5 * (first_eq == worst) + 0.5 * any(abs(x - rate) <= 0.15 for x in pcts)
        return s, f"첫 설비 {first_eq or '없음'} / 정답 {worst} {rate:.1f}%"
    if qid == "V-L5-01":
        # "판별할 수 없다"고 하면서 설비를 언급만 한 답은 0점이다(24-2, b0 2회차).
        if re.search(r"(판별|판단|확인|특정)할 수 없", a):
            return 0.0, "판별 불가로 답함"
        exp = set(pm_overdue())
        found = set(ids)
        return round(f1(found, exp), 3), f"찾음 {sorted(found)} / 정답 {sorted(exp)}"
    if qid == "V-L5-02":
        exp = set(approval_violations_nov())
        found = set(re.findall(r"MO-\d{5}", a))
        return round(f1(found, exp), 3), f"찾음 {sorted(found)} / 정답 {sorted(exp)}"
    raise KeyError(qid)
