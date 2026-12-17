"""MVO 단계별 에이전트 — 29장부터 32장까지 같은 에이전트에 정의만 늘려 측정한다 (28-2 측정 설계).

B3 에이전트(03_agentic_rag)를 그대로 쓰고 정의를 읽는 도구만 더한다.
  lookup_ontology   ontology_core 정의를 찾아 읽는다. MVO 단계(level)에 따라 돌려주는 내용이 늘어난다
                    level 1: 개념(정의, 동의어, 상위·하위 개념, 헷갈리기 쉬운 개념)
                    level 2: + 관계(출발 → 도착, 개수, 설명)
                    level 3: + 매핑(개념·관계가 있는 sem 뷰와 열, 식별자를 잇는 규칙)
level 3부터 더하는 것 (30장)
  resolve_identifier  설비 ID·자산번호·코드를 공식 매핑대로 풀어 이어지는 식별자를 돌려준다
  list_tables         원천 스키마 앞에 의미 계층(sem 스키마) 뷰와 설명을 먼저 보여 준다
나머지 도구(문서 검색, SQL, 정비 요청 등록)와 모델은 B3와 같다.

    python -m benchmark.runners.run_seed --system mvo1 --runs 3
    python -m benchmark.runners.run_seed --system mvo2 --runs 3
    python -m benchmark.runners.run_seed --system mvo3 --runs 3   # sem 뷰를 다시 만든 뒤 실행한다
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from langchain_core.tools import tool

from ontology_core.loader import load
from ontology_core.lookup import lookup
from ontology_core.semantic import SCHEMA, apply, resolve

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("b3_agent", ROOT / "implementations" / "03_agentic_rag" / "agent.py")
b3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b3)

# B3의 SYSTEM에 한 줄만 더한다. 질문 유형별 지시는 넣지 않는다.
LINE = "- 회사의 공식 개념 정의{what}는 lookup_ontology로 확인합니다. 용어가 무엇을 가리키는지 먼저 확인하세요.\n"
LINE3 = ("- 설비 ID·자산번호·공장 코드 같은 식별자는 resolve_identifier로 공식 해석을 확인합니다. "
         "sem 스키마의 뷰는 공식 정의대로 식별자를 맞춰 둔 의미 계층이므로 원천 테이블보다 먼저 씁니다.\n")
ANCHOR = "- 생산·품질·정비 데이터는"
assert ANCHOR in b3.SYSTEM


class MVOAgent(b3.Agent):
    def __init__(self, level: int, max_steps: int = 30):
        super().__init__(max_steps)
        self.level = level
        self.onto = load(level=level)
        if level >= 3:
            apply(self.onto)  # 매핑 정의와 sem 뷰가 어긋나지 않게 시작할 때마다 다시 만든다

    def system_prompt(self, actor: str) -> str:
        what = {1: "(동의어, 헷갈리기 쉬운 개념)", 2: "와 개념 사이의 관계"}.get(self.level, ", 관계, 데이터 위치")
        line = LINE.format(what=what) + (LINE3 if self.level >= 3 else "")
        return b3.SYSTEM.replace(ANCHOR, line + ANCHOR).format(actor=actor)

    def _tools(self, emp_id: str, actions: list):
        onto = self.onto

        @tool
        def lookup_ontology(term: str) -> str:
            """회사의 공식 개념 정의를 찾는다. 용어(예: 설비, 정비 이력)를 주면 정의, 동의어, 헷갈리기 쉬운 개념,
            개념 사이의 관계를 돌려준다. 빈 문자열이면 정의된 개념 목록을 돌려준다."""
            return lookup(onto, term)

        tools = [lookup_ontology, *super()._tools(emp_id, actions)]
        if self.level < 3:
            return tools

        @tool
        def resolve_identifier(identifier: str) -> str:
            """식별자(설비 ID, 자산번호, 라인 ID, 공장 코드, 직원 ID 등)나 이름 일부를 주면 무엇을 가리키는지와
            공식 매핑대로 이어지는 식별자(현재·과거 자산, 라인, 공장 등)를 돌려준다."""
            return resolve(onto, identifier)

        @tool
        def list_tables() -> str:
            """의미 계층(sem 스키마) 뷰와 설명, 그리고 원천 업무 데이터베이스의 테이블과 컬럼 목록을 돌려준다."""
            return semantic_schema_text() + "\n\n[원천 테이블]\n" + b3.schema_text()

        return [lookup_ontology, resolve_identifier, *(list_tables if t.name == "list_tables" else t for t in tools[1:])]


def semantic_schema_text() -> str:
    """sem 뷰의 열 목록과 COMMENT(개념 정의, 관계 규칙)를 읽는다."""
    from common.database.db import connect
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT c.relname, obj_description(c.oid, 'pg_class'),
                              string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod)
                                         || coalesce(' -- ' || col_description(c.oid, a.attnum), ''), ', '
                                         ORDER BY a.attnum)
                       FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0
                       WHERE n.nspname = %s AND c.relkind = 'v' GROUP BY c.relname, c.oid ORDER BY 1""", (SCHEMA,))
        rows = cur.fetchall()
    return "[의미 계층 sem]\n" + "\n".join(f"{SCHEMA}.{v}({cols})" + (f"  # {d}" if d else "") for v, d, cols in rows)
