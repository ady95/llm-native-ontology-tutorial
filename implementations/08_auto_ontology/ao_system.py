"""seed_v0 벤치마크용 Auto Ontology 어댑터 — 20장.

    python benchmark/runners/run_seed.py --system ao --runs 3

Auto Ontology는 읽기 전용이므로 Level 6(정비 요청 등록)은 실행할 수 없다(채점기에서 N/A).
기본 설정에서는 답변 합성이 꺼져 있어 응답 문장에 숫자가 없고 결과 행에 들어 있다.
웹 UI가 문장과 표를 함께 보여 주는 것처럼, 채점용 답은 응답 문장과 결과 행(최대 30행)을 이어 붙인다.
행은 "열 이름: 값 | ..." 한 줄로 쓰고, 열 이름이 백분율을 뜻하면(%, 퍼센트, pct, percent) 값 뒤에 %를 붙인다.
저장된 결과는 reformat()으로 같은 규칙을 다시 적용할 수 있다(python ao_system.py --reformat 파일).
토큰 수는 공개 API가 돌려주지 않으므로 0으로 기록한다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ao_api  # noqa: E402

MAX_ROWS = 30


PCT = re.compile(r"%|퍼센트|pct|percent", re.I)


def fmt_row(row) -> str:
    if not isinstance(row, dict):
        return str(row)
    return " | ".join(f"{k}: {v}{'%' if PCT.search(str(k)) else ''}" for k, v in row.items())


def reformat(path: Path) -> None:
    """저장된 결과 파일의 답변에 현재 fmt_row 규칙을 다시 적용한다. 채점은 run_seed --rescore로."""
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    cell = re.compile(r"(?P<k>[^|:\n]+): (?P<v>-?\d+(?:\.\d+)?)(?=\s*(\||$))", re.M)
    for r in rows:
        r["answer"] = cell.sub(lambda m: m.group(0) + ("%" if PCT.search(m["k"]) and not m.group(0).endswith("%") else ""),
                               r["answer"])
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def rows_of(answer: dict) -> list:
    rows = []
    for chunk in answer.get("sql_response_from_db") or []:
        try:
            part = json.loads(chunk) if isinstance(chunk, str) else chunk
        except json.JSONDecodeError:
            part = [chunk]
        rows.extend(part if isinstance(part, list) else [part])
    return rows


class AOSystem:
    def __init__(self):
        self.s = ao_api.session()

    def answer(self, question: str, actor: str | None = None) -> dict:
        res = ao_api.ask(question, self.s)
        a = res["answer"] or {}
        rows = rows_of(a)
        text = a.get("response") or ""
        if rows:
            text += "\n\n결과:\n" + "\n".join(fmt_row(r) for r in rows[:MAX_ROWS])
        if res["error"] and not a:
            text = f"(실패) {res['error']}"
        thoughts = [t for t in (a.get("thoughts") or "").splitlines() if t.strip()]
        return {"answer": text, "actions": [], "sql": a.get("sql_code"), "row_count": len(rows),
                "steps": res["steps"], "tool_calls": len(thoughts), "llm_calls": 0,
                "input_tokens": 0, "output_tokens": 0, "latency_s": res["latency_s"]}


if __name__ == "__main__":
    if sys.argv[1:2] == ["--reformat"]:
        for f in sys.argv[2:]:
            reformat(Path(f))
