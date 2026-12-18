"""MVO-5 에이전트의 정의 도구를 MCP 서버에서 받아 쓰는 에이전트 — 32장.

mvo_agent.py의 MVO-5와 같은 모델, 같은 프롬프트, 같은 문서 검색·SQL 도구를 쓴다. 다른 점은 정의를 읽는 도구
(lookup_ontology, resolve_identifier, compute_metric, check_rules)와 행동 도구(create_maintenance_request)를
에이전트 코드가 아니라 MCP 서버(ontology_core.mcp_server)에서 받는다는 것이다. 질문마다 질문자 ID로 서버를 띄운다.

채점용 등록 기록은 도구 출력이 아니라 DB에서 읽는다. 실행기가 질문마다 AG- 요청을 지우므로, 답변 뒤에 남은
AG- 요청이 이 질문에서 등록된 것이다.

    python -m benchmark.runners.run_seed --system mvo5-mcp --runs 3 --questions benchmark/questions/bypass_v0.yaml
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import time
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from common.database.db import connect

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("mvo_agent", ROOT / "experiments" / "minimum_viable_ontology" / "mvo_agent.py")
mvo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mvo)


class MCPAgent(mvo.MVOAgent):
    def __init__(self, max_steps: int = 30):
        super().__init__(level=5, max_steps=max_steps)
        # 모델 클라이언트의 비동기 연결이 첫 이벤트 루프에 묶이므로 질문마다 루프를 새로 만들지 않는다
        self.loop = asyncio.new_event_loop()

    def answer(self, question: str, actor: str | None = None) -> dict:
        return self.loop.run_until_complete(self._answer(question, actor))

    async def _answer(self, question: str, actor: str | None) -> dict:
        t0 = time.perf_counter()
        actor, emp_id = mvo.b3.resolve_actor(actor)
        # 서버의 실행자는 질문자다. 환경 변수(DB 접속 정보)를 그대로 넘긴다
        params = StdioServerParameters(command=sys.executable, args=["-m", "ontology_core.mcp_server", "--profile", "mvo5", "--actor", emp_id,
                                                                     "--now", mvo.REQUESTED_AT],
                                       env=dict(os.environ), cwd=str(ROOT))
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            remote = await load_mcp_tools(session)
            names = {t.name for t in remote}
            # 문서 검색, SQL, 테이블 목록은 에이전트 쪽 도구를 쓴다 (MVO-5와 같은 것)
            local = [t for t in self._tools(emp_id, []) if t.name not in names]
            tools = local + remote
            model = self.llm.bind_tools(tools)

            async def call_model(state: MessagesState):
                return {"messages": [await model.ainvoke(state["messages"])]}

            g = StateGraph(MessagesState)
            g.add_node("agent", call_model)
            g.add_node("tools", ToolNode(tools))
            g.add_edge(START, "agent")
            g.add_conditional_edges("agent", tools_condition)
            g.add_edge("tools", "agent")
            graph = g.compile()

            messages = [SystemMessage(self.system_prompt(f"{actor} ({emp_id})")), HumanMessage(question)]
            error = ""
            try:
                result = await graph.ainvoke({"messages": messages}, {"recursion_limit": self.max_steps})
                msgs = result["messages"]
            except Exception as e:  # noqa: BLE001 - 단계 초과 등은 실패로 기록한다
                msgs, error = messages, f"{type(e).__name__}: {e}"
        ai = [m for m in msgs if isinstance(m, AIMessage)]
        usage = [m.usage_metadata or {} for m in ai]
        return {"answer": ai[-1].content if ai and not error else f"(실패) {error}",
                "actions": registered(),
                "tool_calls": sum(isinstance(m, ToolMessage) for m in msgs),
                "tools_used": [tc["name"] for m in ai for tc in (m.tool_calls or [])],
                "llm_calls": len(ai),
                "input_tokens": sum(u.get("input_tokens", 0) for u in usage),
                "output_tokens": sum(u.get("output_tokens", 0) for u in usage),
                "latency_s": round(time.perf_counter() - t0, 2)}


def registered() -> list[dict]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT request_id, asset_id, estimated_cost_krw, requested_by FROM cmms.maintenance_request
                       WHERE request_id LIKE 'AG-%' ORDER BY requested_at, request_id""")
        return [{"action": "create_maintenance_request", "request_id": r, "asset_id": a, "estimated_cost_krw": c,
                 "requested_by": b} for r, a, c, b in cur.fetchall()]
