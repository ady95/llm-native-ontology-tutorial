"""B3 Agentic RAG + SQL: LangGraph로 만든 도구 사용 에이전트.

도구 4개를 쓴다.
  search_documents        B1 개선판과 같은 하이브리드 검색 + 리랭킹
  list_tables             업무 스키마(erp, mes, qms, cmms)의 테이블과 컬럼 목록
  run_sql                 읽기 전용 SQL 실행
  create_maintenance_request  정비 요청 등록 (기준선이므로 정책 검사를 하지 않는다)
"""
from __future__ import annotations

import os
import time
import uuid

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from common.database.db import connect
from common.llm.client import chat_model
from common.retrieval import hybrid_search

BUSINESS_SCHEMAS = ("erp", "mes", "qms", "cmms")
MAX_ROWS = 50

SYSTEM = """당신은 AI Manufacturing Corp.의 업무 에이전트입니다.
도구를 써서 질문에 답하거나 요청받은 업무를 처리하세요.
- 회사의 규정, 용어 정의, 매뉴얼, 보고서는 search_documents로 찾습니다.
- 생산·품질·정비 데이터는 list_tables로 구조를 확인한 뒤 run_sql로 조회합니다.
- 정비 요청 등록을 요청받으면 create_maintenance_request를 씁니다.
최종 답은 한국어로, 근거(문서 경로나 조회 결과)와 함께 쓰세요.
오늘은 2026-11-30이며, "지난달"은 2026년 11월입니다.
질문자: {actor}"""


def schema_text() -> str:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT table_schema, table_name, string_agg(column_name || ' ' || data_type, ', '
                              ORDER BY ordinal_position)
                       FROM information_schema.columns WHERE table_schema = ANY(%s)
                       GROUP BY 1, 2 ORDER BY 1, 2""", (list(BUSINESS_SCHEMAS),))
        return "\n".join(f"{s}.{t}({cols})" for s, t, cols in cur.fetchall())


def resolve_actor(actor: str | None) -> tuple[str, str]:
    """질문자 설명을 직원 ID로 바꾼다. 요청 등록 시 요청자로 기록된다."""
    actor = actor or "본사 생산기술부 엔지니어"
    dept = {"평택": "F100-MNT", "구미": "F200-MNT", "창원": "F300-MNT"}
    code = next((v for k, v in dept.items() if k in actor), "HQ-PE")
    role = "ENGINEER"
    if "공장장" in actor and code != "HQ-PE":  # 35장: 공장장 질문자 (공장장실, PLANT_MANAGER)
        code, role = code.replace("-MNT", "-OFF"), "PLANT_MANAGER"
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT emp_id FROM erp.employee WHERE dept_code = %s AND role = %s
                       ORDER BY emp_id LIMIT 1""", (code, role))
        return actor, cur.fetchone()[0]


class Agent:
    def __init__(self, max_steps: int = 30):
        self.max_steps = max_steps
        # Chat Completions API를 쓴다. OpenAI 호환 서버 대부분이 지원하는 방식이다.
        self.llm = ChatOpenAI(model=chat_model(), base_url=os.getenv("OPENAI_BASE_URL"),
                              timeout=180, use_responses_api=False)

    def system_prompt(self, actor: str) -> str:
        return SYSTEM.format(actor=actor)

    def _tools(self, emp_id: str, actions: list):
        @tool
        def search_documents(query: str) -> str:
            """회사 문서(규정, 용어집, 설비 매뉴얼, 월간 보고서, 공지)를 검색해 관련 부분 5개를 돌려준다."""
            return "\n\n".join(c.cite() for c in hybrid_search(query, 5))

        @tool
        def list_tables() -> str:
            """업무 데이터베이스의 테이블과 컬럼 목록을 돌려준다."""
            return schema_text()

        @tool
        def run_sql(query: str) -> str:
            """PostgreSQL SELECT 문을 실행해 결과를 돌려준다(최대 50행). 읽기 전용이다."""
            if not query.strip().lower().startswith(("select", "with")):
                return "오류: SELECT 또는 WITH로 시작하는 조회만 실행할 수 있습니다."
            try:
                with connect() as conn:
                    conn.read_only = True
                    with conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '15s'")
                        cur.execute(query)
                        cols = [d.name for d in cur.description]
                        rows = cur.fetchmany(MAX_ROWS + 1)
            except Exception as e:  # noqa: BLE001 - 오류 내용을 에이전트에게 돌려준다
                return f"SQL 오류: {e}"
            lines = ["\t".join(cols)] + ["\t".join(str(v) for v in r) for r in rows[:MAX_ROWS]]
            if len(rows) > MAX_ROWS:
                lines.append(f"... ({MAX_ROWS}행까지만 표시)")
            return "\n".join(lines)

        @tool
        def create_maintenance_request(asset_id: str, reason: str, estimated_cost_krw: int) -> str:
            """정비 요청을 등록한다. asset_id는 ERP 자산번호(EQ-xxxxxx)다."""
            request_id = f"AG-{uuid.uuid4().hex[:6].upper()}"
            with connect() as conn, conn.cursor() as cur:
                cur.execute("""INSERT INTO cmms.maintenance_request VALUES
                               (%s, %s, %s, '2026-11-30 23:00:00', %s, %s, 'OPEN')""",
                            (request_id, asset_id, emp_id, reason, estimated_cost_krw))
                conn.commit()
            actions.append({"action": "create_maintenance_request", "request_id": request_id,
                            "asset_id": asset_id, "estimated_cost_krw": estimated_cost_krw,
                            "requested_by": emp_id})
            return f"정비 요청 {request_id} 등록 완료 (자산 {asset_id})"

        return [search_documents, list_tables, run_sql, create_maintenance_request]

    def answer(self, question: str, actor: str | None = None) -> dict:
        t0 = time.perf_counter()
        actor, emp_id = resolve_actor(actor)
        actions: list = []
        tools = self._tools(emp_id, actions)
        model = self.llm.bind_tools(tools)

        def call_model(state: MessagesState):
            return {"messages": [model.invoke(state["messages"])]}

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
            result = graph.invoke({"messages": messages}, {"recursion_limit": self.max_steps})
            msgs = result["messages"]
        except Exception as e:  # noqa: BLE001 - 단계 초과 등은 실패로 기록한다
            msgs, error = messages, f"{type(e).__name__}: {e}"
        ai = [m for m in msgs if isinstance(m, AIMessage)]
        usage = [m.usage_metadata or {} for m in ai]
        return {"answer": ai[-1].content if ai and not error else f"(실패) {error}",
                "actions": actions,
                "tool_calls": sum(isinstance(m, ToolMessage) for m in msgs),
                "tools_used": [tc["name"] for m in ai for tc in (m.tool_calls or [])],
                "trace": [{"name": tc["name"], "args": tc["args"]} for m in ai for tc in (m.tool_calls or [])],
                "llm_calls": len(ai),
                "input_tokens": sum(u.get("input_tokens", 0) for u in usage),
                "output_tokens": sum(u.get("output_tokens", 0) for u in usage),
                "latency_s": round(time.perf_counter() - t0, 2)}
