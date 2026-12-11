"""B1 Basic RAG와 개선판(Hybrid Search + Reranking).

    from rag import RAG
    RAG(mode="basic").answer("설비 E-101의 정기 점검 방법은?")
"""
from __future__ import annotations

import time

from common.llm.client import chat_client, chat_model
from common.retrieval import hybrid_search, vector_search

SYSTEM = """당신은 AI Manufacturing Corp.의 업무 지원 어시스턴트입니다.
아래 [검색된 문서]만 근거로 한국어로 답하세요. 문서에서 답을 찾을 수 없으면 찾을 수 없다고 답하세요.
답의 근거가 된 문서 경로를 함께 적으세요. 오늘은 2026-11-30이며, "지난달"은 2026년 11월입니다."""


class RAG:
    def __init__(self, mode: str = "basic", k: int = 5):
        assert mode in ("basic", "advanced")
        self.mode, self.k = mode, k

    def retrieve(self, question: str):
        if self.mode == "basic":
            return vector_search(question, self.k)
        return hybrid_search(question, self.k)

    def answer(self, question: str, actor: str | None = None) -> dict:
        t0 = time.perf_counter()
        chunks = self.retrieve(question)
        context = "\n\n".join(c.cite() for c in chunks)
        user = f"[검색된 문서]\n{context}\n\n[질문]\n{question}"
        if actor:
            user = f"[질문자] {actor}\n" + user
        resp = chat_client().chat.completions.create(
            model=chat_model(),
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
        u = resp.usage
        return {"answer": resp.choices[0].message.content or "",
                "retrieved": [c.chunk_id for c in chunks], "actions": [],
                "tool_calls": 0, "llm_calls": 1,
                "input_tokens": u.prompt_tokens if u else 0,
                "output_tokens": u.completion_tokens if u else 0,
                "latency_s": round(time.perf_counter() - t0, 2)}
