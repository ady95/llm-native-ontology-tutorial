"""이 책의 정의 릴리스(mvo-v0.1.0 ~ v0.7.0)를 영향 분석으로 다시 본다 (40장). DB와 LLM 없이 돈다.

    python experiments/ontology_operations/history.py        # results/history.json

mvo-v0.6.0(35장)과 v0.7.0(36장)은 ontology.yaml의 버전만 올리고 태그를 남기지 않았다. 40장에서 그 커밋(ch35, ch36)에 태그를 붙였다.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from ontology_core.diff import bump_level
from ontology_core.impact import analyze
from ontology_core.loader import load

TAGS = ["mvo-v0.1.0", "mvo-v0.2.0", "mvo-v0.3.0", "mvo-v0.4.0", "mvo-v0.5.0", "mvo-v0.6.0", "mvo-v0.7.0"]
CHAPTER = {"mvo-v0.1.0": "29장 개념", "mvo-v0.2.0": "29장 관계", "mvo-v0.3.0": "30장 매핑", "mvo-v0.4.0": "31장 지표·규칙",
           "mvo-v0.5.0": "32장 행동", "mvo-v0.6.0": "35장 바꾸는 행동·권한 규칙", "mvo-v0.7.0": "36장 흐름"}
OUT = Path(__file__).resolve().parent / "results" / "history.json"


def main() -> None:
    rows = []
    for a, b in zip(TAGS, TAGS[1:]):
        old, new = load(level=5, ref=a), load(level=5, ref=b)
        imp = analyze(old, new, a, b)
        direct = sum("정의 변경" in w for w in imp.affected.values())
        kinds = Counter(what.split(" ")[0] if what.endswith(("추가", "삭제")) else "수정" for _, _, what in imp.changes)
        rows.append({"from": a, "to": b, "chapter": CHAPTER[b], "bump": bump_level(old.manifest.version, new.manifest.version),
                     "need": imp.level, "changes": len(imp.changes),
                     "levels": dict(Counter(lv for lv, _, _ in imp.changes)),
                     "added": sum(w.endswith("추가") for _, _, w in imp.changes),
                     "removed": sum(w.endswith("삭제") for _, _, w in imp.changes),
                     "views": len(imp.views), "definitions": direct, "downstream": len(imp.affected) - direct,
                     "tools": len(imp.tools), "questions": len(imp.questions),
                     "reviewers": imp.reviewers, "notified": imp.notified})
        r = rows[-1]
        print(f"{a} → {b} ({r['chapter']}): 변경 {r['changes']} (추가 {r['added']}, 삭제 {r['removed']}), "
              f"필요 {r['need']} / 실제 {r['bump']}, 뷰 {r['views']}, 도구 {r['tools']}, 질문 {r['questions']}, 리뷰 {r['reviewers']}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {OUT}")


if __name__ == "__main__":
    main()
