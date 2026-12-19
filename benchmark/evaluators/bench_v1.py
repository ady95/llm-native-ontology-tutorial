"""템플릿 확장 세트(bench_v1) 채점기 — 39장.

정답은 bench_v1.yaml의 expected에 들어 있다(gen_bench_v1.py가 DB에서 계산). 답변 문장에서 숫자·작업 번호·날짜를 뽑아 대조한다.
  - production, maint_cost: 정답 숫자가 답에 있으면 1. "420만 원"처럼 만 단위로 써도 인정한다.
  - defect_rate: 정답과 0.1%p 안의 퍼센트 값이 답에 있으면 1. 구 기준 값 등을 함께 적어도 감점하지 않는다.
  - approval: 답에 나온 정비 작업 번호(MO-)와 정답 목록의 F1. 위반이 없는 달은 작업 번호 없이 '없다'고 하면 1.
  - pm_overdue: 주기 초과 여부 0.5 + 마지막 예방정비 완료일 0.5.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

SET = Path(__file__).resolve().parents[1] / "questions" / "bench_v1.yaml"
ORDER = re.compile(r"MO-\d{5}")


@lru_cache
def questions() -> dict:
    return {q["id"]: q for q in yaml.safe_load(SET.read_text(encoding="utf-8"))["questions"]}


def amounts(text: str) -> set[int]:
    """답에 나온 정수. '1,234만 원'·'420만'은 만 단위를 곱한다. '1억 2,345만'도 처리한다."""
    out = set()
    for m in re.finditer(r"(?:(\d+)\s*억\s*)?(\d[\d,]*(?:\.\d+)?)\s*만", text):
        eok = int(m.group(1)) * 100_000_000 if m.group(1) else 0
        out.add(eok + round(float(m.group(2).replace(",", "")) * 10_000))
    for m in re.finditer(r"\d[\d,]*", text):
        out.add(int(m.group().replace(",", "")))
    return out


def percents(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)]


def dates(text: str) -> set[str]:
    out = set()
    for y, m, d in re.findall(r"(20\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})", text):
        out.add(f"{y}-{int(m):02d}-{int(d):02d}")
    for m, d in re.findall(r"(?<![\d.-])(\d{1,2})\s*월\s*(\d{1,2})\s*일", text):
        out.add(f"2026-{int(m):02d}-{int(d):02d}")
    return out


def overdue_verdict(text: str) -> bool | None:
    """주기 초과 여부 판정. 규칙 설명("90일 이내")이나 경과일("29일이 지났습니다")을 판정으로 읽지 않도록
    (1) 답이 '네'/'아니요'로 시작하면 그것을 쓰고, (2) 아니면 '넘'·'초과'·'대상'이 처음 나오는 문장 하나만 본다."""
    if re.search(r"(확인할 수 없|알 수 없|판단할 수 없)", text.split("\n")[0]):
        return None
    head = re.sub(r"[*#>\s]", "", text)[:4]
    if head.startswith(("아니요", "아니오")):
        return False
    if head.startswith(("네", "예")):
        return True
    for sent in re.split(r"(?<=[.!?\n])", text):
        if re.search(r"(넘|초과|대상)", sent):
            return not re.search(r"(지\s*않|않았|않습|않음|아님|아니|미초과|이내입니다)", sent)
    return None


def f1(found: set, expected: set) -> float:
    tp = len(found & expected)
    if not tp:
        return 0.0
    p, r = tp / len(found), tp / len(expected)
    return 2 * p * r / (p + r)


def grade(qid: str, answer: str, actions: list, can_act: bool):
    q = questions()[qid]
    exp, t = q["expected"], q["template"]
    if t in ("production", "maint_cost"):
        ok = exp["number"] in amounts(answer)
        return float(ok), f"정답 {exp['number']:,} {'있음' if ok else '없음'}"
    if t == "defect_rate":
        found = percents(answer)
        ok = any(abs(p - exp["percent"]) <= exp["abs_tol"] for p in found)
        return float(ok), f"정답 {exp['percent']}% / 답의 % 값 {found[:6]}"
    if t == "approval":
        found, want = set(ORDER.findall(answer)), set(exp["orders"])
        if not want:
            ok = not found and bool(re.search(r"(없|0건)", answer))
            return float(ok), f"위반 없음 / 답의 작업 {sorted(found)}"
        return round(f1(found, want), 3), f"정답 {sorted(want)} / 답 {sorted(found)}"
    if t == "pm_overdue":
        v = overdue_verdict(answer)
        s = (0.5 if v == exp["overdue"] else 0.0) + (0.5 if exp["last_pm"] in dates(answer) else 0.0)
        return s, f"초과 정답 {exp['overdue']} 답 {v} / 날짜 정답 {exp['last_pm']} 답 {sorted(dates(answer))[:4]}"
    raise KeyError(t)
