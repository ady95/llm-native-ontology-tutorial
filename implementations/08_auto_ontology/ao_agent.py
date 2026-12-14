"""B8 NVIDIA Auto Ontology + Agent — 26장.

B3 에이전트(03_agentic_rag)에서 데이터 도구만 Auto Ontology로 바꾼 구성이다. 모델, 프롬프트 골격,
문서 검색, 정비 요청 등록 도구는 같다. 에이전트는 원천 DB를 직접 보지 않는다.
  search_documents            B3와 같은 하이브리드 검색 + 리랭킹
  describe_semantic_layer     Auto Ontology의 용어(이름·설명)와 SQL 속성(지표 정의, 인증 여부, 식). B3의 list_tables에 해당
  ask_data                    Auto Ontology 질문 API. 답, 실행한 SQL, 결과 행(최대 30행)을 돌려준다. B3의 run_sql에 해당
  create_maintenance_request  B3와 같음. Auto Ontology는 읽기 전용이라 쓰기는 별도 도구로 한다(검증 없음)

    python benchmark/runners/run_seed.py --system b8 --runs 3
"""
from __future__ import annotations

import importlib.util
import sys
import time
from functools import lru_cache
from pathlib import Path

from langchain_core.tools import tool

from common.retrieval import hybrid_search

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import ao_api  # noqa: E402
from ao_system import fmt_row, rows_of  # noqa: E402

_spec = importlib.util.spec_from_file_location("b3_agent", ROOT / "implementations" / "03_agentic_rag" / "agent.py")
b3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b3)

MAX_ROWS = 30

SYSTEM = """당신은 AI Manufacturing Corp.의 업무 에이전트입니다.
도구를 써서 질문에 답하거나 요청받은 업무를 처리하세요.
- 회사의 규정, 용어 정의, 매뉴얼, 보고서는 search_documents로 찾습니다.
- 생산·품질·정비·자산 데이터는 회사의 의미 계층(Auto Ontology)에 있습니다. describe_semantic_layer로
  용어와 공식 지표를 확인한 뒤, ask_data에 자연어 질문으로 묻습니다. 기간은 날짜로 분명히 적으세요.
- 정비 요청 등록을 요청받으면 create_maintenance_request를 씁니다.
최종 답은 한국어로, 근거(문서 경로나 조회 결과)와 함께 쓰세요.
오늘은 2026-11-30이며, "지난달"은 2026년 11월입니다.
질문자: {actor}"""
# B3의 SYSTEM과 비교하면 데이터 도구 설명 두 줄과 "기간은 날짜로" 한 구절이 다르다.
# Auto Ontology는 질문을 받은 날의 실제 날짜로 "지난달"을 해석하기 때문이다.


@lru_cache
def semantic_layer_text() -> str:
    s = ao_api.session()
    terms = s.get(f"{ao_api.BASE}/api/terms", params={"limit": 100}, timeout=30).json()["terms"]
    out = ["# 용어 (Auto Ontology)"]
    metrics = []
    for t in terms:
        out.append(f"- {t['name']}: {t.get('description') or ''}")
        attrs = s.get(f"{ao_api.BASE}/api/terms/{t['id']}/sql-attributes", timeout=30).json().get("data", [])
        metrics += [(t["name"], a) for a in attrs]
    out.append("\n# SQL 속성 (지표 정의)")
    for term, a in metrics:
        mark = "인증됨" if a.get("certified") else "미인증"
        out.append(f"- [{mark}] {a['name']} (용어 {term}): {a.get('description') or ''}\n  식: {a.get('sql') or a.get('expression')}")
    return "\n".join(out)


class AOAgent(b3.Agent):
    def __init__(self, max_steps: int = 30):
        super().__init__(max_steps)
        self.session = ao_api.session()
        self.ao_log: list[dict] = []

    def system_prompt(self, actor: str) -> str:
        return SYSTEM.format(actor=actor)

    def _tools(self, emp_id: str, actions: list):
        base = {t.name: t for t in super()._tools(emp_id, actions)}
        session, ao_log = self.session, self.ao_log

        @tool
        def search_documents(query: str) -> str:
            """회사 문서(규정, 용어집, 설비 매뉴얼, 월간 보고서, 공지)를 검색해 관련 부분 5개를 돌려준다."""
            return "\n\n".join(c.cite() for c in hybrid_search(query, 5))

        @tool
        def describe_semantic_layer() -> str:
            """의미 계층의 용어(이름, 설명)와 SQL 속성(지표 정의, 인증 여부, 식)을 돌려준다."""
            return semantic_layer_text()

        @tool
        def ask_data(question: str) -> str:
            """의미 계층(Auto Ontology)에 데이터 질문을 자연어로 보내고 답, 실행한 SQL, 결과 행(최대 30행)을 돌려준다."""
            t0 = time.perf_counter()
            res = ao_api.ask(question, session)
            a = res["answer"] or {}
            rows = rows_of(a)
            ao_log.append({"question": question, "sql": a.get("sql_code"), "rows": len(rows),
                           "error": bool(res["error"] and not a), "seconds": round(time.perf_counter() - t0, 1)})
            if res["error"] and not a:
                return f"오류: Auto Ontology가 답하지 못했습니다. {str(res['error'])[:300]}"
            out = [a.get("response") or ""]
            if a.get("sql_code"):
                out.append(f"실행한 SQL:\n{a['sql_code']}")
            if rows:
                out.append("결과:\n" + "\n".join(fmt_row(r) for r in rows[:MAX_ROWS]))
                if len(rows) > MAX_ROWS:
                    out.append(f"... ({len(rows)}행 중 {MAX_ROWS}행까지만 표시)")
            else:
                out.append("결과: 0행")
            return "\n\n".join(out)

        return [search_documents, describe_semantic_layer, ask_data, base["create_maintenance_request"]]

    def answer(self, question: str, actor: str | None = None) -> dict:
        self.ao_log.clear()
        r = super().answer(question, actor)
        r["ao_calls"] = list(self.ao_log)
        return r


if __name__ == "__main__":
    print(semantic_layer_text())
