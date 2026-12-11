"""평가 러너용 B2 GraphRAG 시스템. GraphRAG 가상환경의 query_json.py 를 하위 프로세스로 부른다.

    from graphrag_system import GraphRAGSystem
    GraphRAGSystem("local").answer("설비 E-101의 정기 점검 방법은?")
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from run import ROOT, graphrag_env

HERE = Path(__file__).resolve().parent

# B1의 시스템 프롬프트와 같은 정보(기준일, 답변 언어)를 질문 앞에 붙인다.
PREFIX = "오늘은 2026-11-30이며, \"지난달\"은 2026년 11월입니다. 한국어로 답하세요.\n질문: "


def graphrag_python() -> str:
    if os.getenv("GRAPHRAG_PYTHON"):
        return os.environ["GRAPHRAG_PYTHON"]
    return str(ROOT / ".venv-graphrag" / "bin" / "python")


class GraphRAGSystem:
    def __init__(self, method: str = "local"):
        assert method in ("local", "global", "basic")
        self.method = method

    def answer(self, question: str, actor: str | None = None) -> dict:
        t0 = time.perf_counter()
        q = PREFIX + question
        if actor:
            q = f"[질문자] {actor}\n" + q
        p = subprocess.run([graphrag_python(), str(HERE / "query_json.py"), self.method, q],
                           env=graphrag_env(), cwd=HERE, capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            raise RuntimeError(p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "graphrag 실패")
        r = json.loads(p.stdout.strip().splitlines()[-1])
        return {"answer": r["answer"], "actions": [], "tool_calls": 0,
                "llm_calls": r["llm_calls"], "input_tokens": r["input_tokens"],
                "output_tokens": r["output_tokens"],
                "latency_s": round(time.perf_counter() - t0, 2)}
