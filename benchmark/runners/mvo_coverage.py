"""질문별 MVO 요구 요소 집계 — 28장.

    python benchmark/runners/mvo_coverage.py

questions/mvo_requirements.yaml의 주석(질문마다 필요한 요소)을 집계한다.
질문 하나가 요구하는 가장 높은 MVO 단계를 그 질문의 "필요 단계"로 본다. 새로 측정하지 않는다.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REQ = yaml.safe_load((ROOT / "benchmark/questions/mvo_requirements.yaml").read_text(encoding="utf-8"))
LEVELS, QS = REQ["levels"], REQ["questions"]
NAMES = {"C": "개념", "R": "관계", "M": "매핑", "K": "지표", "U": "규칙", "A": "실행"}

def need_level(q: str) -> int:
    return max(LEVELS[e] for e in QS[q]["needs"])


def main():
    out = ["## 요소별 질문 수 (27개)", "", "| 요소 | MVO 단계 | 질문 수 |", "|---|---|---|"]
    cnt = Counter(e for q in QS.values() for e in q["needs"])
    for e, lv in LEVELS.items():
        out.append(f"| {e} {NAMES[e]} | {lv} | {cnt[e]} |")
    out.append(f"| (문서 근거 필요) | - | {sum(1 for q in QS.values() if q.get('doc'))} |")

    out += ["", "## 필요한 최고 단계별 질문 수", "", "| 최고 단계 | 질문 수 | 누적 | 질문 |", "|---|---|---|---|"]
    by = defaultdict(list)
    for q in QS:
        by[need_level(q)].append(q)
    acc = 0
    for lv in range(0, 6):
        acc += len(by[lv])
        out.append(f"| MVO-{lv} | {len(by[lv])} | {acc} | {', '.join(by[lv])} |")

    print("\n".join(out))


if __name__ == "__main__":
    main()
