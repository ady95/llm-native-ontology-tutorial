"""B4 LLM-wiki 에이전트: 위키만 읽고 답한다(데이터베이스 조회 없음).

도구 3개를 쓴다.
  read_index   위키 목차(index.md). Karpathy 패턴처럼 먼저 목차를 읽는다
  read_page    위키 페이지 하나를 읽는다
  search_wiki  위키 페이지를 키워드(BM25)로 찾는다

구조는 08장의 B3와 같고 도구만 다르다. 위키라는 "미리 정리된 지식"의 효과만 보기 위해서다.
"""
from __future__ import annotations

import os
import time
from functools import lru_cache

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from common.llm.client import chat_model
from common.retrieval import BM25
from wiki import Wiki

SYSTEM = """당신은 AI Manufacturing Corp.의 업무 지원 어시스턴트입니다.
회사 위키를 도구로 읽고 질문에 답하세요. 먼저 read_index로 목차를 보고, 필요한 페이지를 read_page로 읽으세요.
위키에 근거가 있는 내용만 답하고, 근거가 된 위키 페이지 경로를 적으세요. 위키에서 찾을 수 없으면 찾을 수 없다고 답하세요.
오늘은 2026-11-30이며, "지난달"은 2026년 11월입니다.
질문자: {actor}"""


@lru_cache
def wiki_search_index():
    wiki = Wiki()
    paths = wiki.pages()
    return wiki, paths, BM25([p + "\n" + (wiki.read(p) or "") for p in paths])


@tool
def read_index() -> str:
    """위키 목차(index.md)를 돌려준다. 모든 페이지의 경로와 한 줄 요약이 있다."""
    return Wiki().index()


@tool
def read_page(path: str) -> str:
    """위키 페이지 하나를 읽는다. path 예: entities/E-305.md, concepts/공식-불량률.md"""
    return Wiki().read(path.strip().strip("[]")) or f"페이지 없음: {path}"


@tool
def search_wiki(query: str) -> str:
    """위키 페이지를 키워드로 찾아 상위 5개의 경로와 요약을 돌려준다."""
    wiki, paths, bm25 = wiki_search_index()
    scores = bm25.scores(query)
    top = sorted(range(len(paths)), key=lambda i: -scores[i])[:5]
    return "\n".join(f"{paths[i]} — {wiki.summaries.get(paths[i], '')}" for i in top if scores[i] > 0) or "결과 없음"


TOOLS = [read_index, read_page, search_wiki]


class WikiAgent:
    def __init__(self, max_steps: int = 30):
        self.max_steps = max_steps
        self.llm = ChatOpenAI(model=chat_model(), base_url=os.getenv("OPENAI_BASE_URL"),
                              timeout=180, use_responses_api=False).bind_tools(TOOLS)
        g = StateGraph(MessagesState)
        g.add_node("agent", lambda state: {"messages": [self.llm.invoke(state["messages"])]})
        g.add_node("tools", ToolNode(TOOLS))
        g.add_edge(START, "agent")
        g.add_conditional_edges("agent", tools_condition)
        g.add_edge("tools", "agent")
        self.graph = g.compile()

    def answer(self, question: str, actor: str | None = None) -> dict:
        t0 = time.perf_counter()
        messages = [SystemMessage(SYSTEM.format(actor=actor or "본사 생산기술부 엔지니어")), HumanMessage(question)]
        error = ""
        try:
            msgs = self.graph.invoke({"messages": messages}, {"recursion_limit": self.max_steps})["messages"]
        except Exception as e:  # noqa: BLE001 - 단계 초과 등은 실패로 기록한다
            msgs, error = messages, f"{type(e).__name__}: {e}"
        ai = [m for m in msgs if isinstance(m, AIMessage)]
        usage = [m.usage_metadata or {} for m in ai]
        return {"answer": ai[-1].content if ai and not error else f"(실패) {error}",
                "actions": [],
                "tool_calls": sum(isinstance(m, ToolMessage) for m in msgs),
                "tools_used": [tc["name"] for m in ai for tc in (m.tool_calls or [])],
                "llm_calls": len(ai),
                "input_tokens": sum(u.get("input_tokens", 0) for u in usage),
                "output_tokens": sum(u.get("output_tokens", 0) for u in usage),
                "latency_s": round(time.perf_counter() - t0, 2)}
