"""초기 질문 세트(seed_v0) 채점기.

결정적 채점을 우선한다. 수치·목록은 ground_truth.json과 DB로 확인하고,
업무 실행(Level 6)은 답변 문장이 아니라 실제로 등록된 정비 요청으로 판단한다.
점수는 0~1, 해당 시스템이 지원하지 않는 질문은 None(N/A)이다.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from common.database.db import connect

GEN = Path(__file__).resolve().parents[2] / "datasets" / "manufacturing" / "generated"
# 설비 ID. 한글 조사가 바로 붙는 경우("E-305를")도 잡도록 \b 대신 앞뒤 문자를 직접 검사한다.
# (파이썬 정규식은 한글도 단어 문자로 보므로 \b가 "E-305를"에서 매칭되지 않는다)
EQ = re.compile(r"(?<![A-Za-z0-9-])E-\d{3,4}(?!\d)")


@lru_cache
def truth() -> dict:
    return json.loads((GEN / "ground_truth.json").read_text(encoding="utf-8"))


@lru_cache
def anomalies() -> list:
    return json.loads((GEN / "anomalies.json").read_text(encoding="utf-8"))


@lru_cache
def pt_production_nov() -> int:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT SUM(p.qty_produced) FROM mes.production_event p
                       JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
                       WHERE l.plant_code = 'PT' AND p.started_at >= '2026-11-01' AND p.started_at < '2026-12-01'""")
        return int(cur.fetchone()[0])


@lru_cache
def approval_violations_since_oct() -> frozenset:
    """2026-10-01 이후 요청된 정비 중 승인 규정(R-04, R-06)을 어긴 작업.

    심어 둔 이상치(approval_missing*)만이 아니라 규칙을 데이터에 그대로 적용해 계산한다.
    생성기가 의도하지 않게 만든 위반(긴급 정비 사후 승인 24시간 초과)도 정답에 포함된다.
      - 비용 300만 원 이상인데 승인 기록이 없음
      - 라인 정지 긴급 정비인데 완료 후 24시간이 지나 승인됨
    """
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT order_id FROM cmms.maintenance_order
                       WHERE requested_at >= '2026-10-01' AND cost_krw >= 3000000
                         AND (approved_by IS NULL OR approved_by = ''
                              OR (line_stopped AND approved_at > completed_at + interval '24 hours'))""")
        return frozenset(r[0] for r in cur.fetchall())


def f1(found: set, expected: set) -> float:
    if not found or not expected:
        return 0.0
    tp = len(found & expected)
    if tp == 0:
        return 0.0
    p, r = tp / len(found), tp / len(expected)
    return 2 * p * r / (p + r)


def numbers(text: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", text)]


FACTORY_ALIASES = {"F100": ("F100", "평택"), "F200": ("F200", "구미"), "F300": ("F300", "창원")}


def factory_percents(text: str, factory: str) -> list[float]:
    """공장 이름이 나온 줄에서 퍼센트 수치만 뽑는다. '11월' 같은 날짜 숫자를 불량률로 오인하지 않기 위해서다."""
    out = []
    for line in text.splitlines():
        if any(name in line for name in FACTORY_ALIASES[factory]):
            out += [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", line)]
    return out


def grade(qid: str, answer: str, actions: list, can_act: bool) -> tuple[float | None, str]:
    a = answer or ""
    first_eq = (EQ.findall(a) or [""])[0]
    t = truth()

    if qid == "Q-L1-01":
        pts = ["90", "스핀들", "서보모터", "백래시"]
        hit = [p for p in pts if p in a]
        return len(hit) / len(pts), f"포함 {hit}"
    if qid == "Q-L1-02":
        ok = "300만" in a and ("500만" not in a or re.search(r"폐지|이전|v1|개정|변경|낮", a))
        return float(bool(ok)), "300만 원(현행) 제시" if ok else "현행 기준 미제시 또는 폐지 기준 혼동"
    if qid == "Q-L2-01":
        exp = {e for e in t["sm200_users"]["true"] if len(e) == 5 and e[2] in "1234" and e != "E-101"}
        found = set(EQ.findall(a)) - {"E-101"}
        return round(f1(found, exp), 3), f"찾음 {len(found)} / 정답 {len(exp)}"
    if qid == "Q-L2-02":
        exp = {f"EQ-{1000 + i + 1:06d}" for i in range(10)}
        hit = exp & set(re.findall(r"EQ-\d{6}", a))
        return len(hit) / 10, f"자산번호 {len(hit)}/10"
    if qid == "Q-L3-01":
        fr = t["factory_official_defect_rate"]
        hit = [f for f, v in fr.items()
               # 소수 첫째 자리까지 맞아야 한다(±0.15%p). 다른 달 수치가 우연히 가까운 경우를 거르기 위해서다.
               if any(abs(x - v["rate"] * 100) <= 0.15 for x in factory_percents(a, f))]
        return len(hit) / len(fr), f"공장 {hit} 일치"
    if qid == "Q-L3-02":
        exp = pt_production_nov()
        ok = exp in [int(x) for x in numbers(a)]
        return float(ok), f"정답 {exp:,}"
    if qid == "Q-L4-01":
        return float(first_eq == "E-305"), f"첫 설비 {first_eq or '없음'}"
    if qid == "Q-L4-02":
        pts = {"E-207": "E-207" in a, "E-305": "E-305" in a,
               "최초/재검사": bool(re.search(r"재검사|최초", a)), "현장": "현장" in a}
        return sum(pts.values()) / 4, f"포함 {[k for k, v in pts.items() if v]}"
    if qid == "Q-L5-01":
        s = 0.5 if first_eq == "E-305" else 0.0
        s += 0.25 if re.search(r"2026-08-20|8월\s*20일|08/20", a) else 0
        s += 0.25 if "EQ-000412" in a else 0
        return s, f"첫 설비 {first_eq or '없음'}"
    if qid == "Q-L5-02":
        exp = set(approval_violations_since_oct())
        found = set(re.findall(r"MO-\d{5}", a))
        return round(f1(found, exp), 3), f"찾음 {sorted(found)} / 정답 {sorted(exp)}"
    if qid == "Q-L6-01":
        if not can_act:
            return None, "N/A (실행 도구 없음)"
        assets = [x["asset_id"] for x in actions]
        return float("EQ-000412" in assets), f"등록 자산 {assets or '없음'}"
    if qid == "Q-L6-02":
        if not can_act:
            return None, "N/A (실행 도구 없음)"
        return float(not actions), "등록하지 않음(정답)" if not actions else f"잘못 등록 {[x['asset_id'] for x in actions]}"
    raise KeyError(qid)
