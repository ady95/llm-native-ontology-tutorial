"""MVO 단계별 에이전트 — 29장부터 32장까지 같은 에이전트에 정의만 늘려 측정한다 (28-2 측정 설계).

B3 에이전트(03_agentic_rag)를 그대로 쓰고 도구 하나만 더한다.
  lookup_ontology   ontology_core 정의를 찾아 읽는다. MVO 단계(level)에 따라 돌려주는 내용이 늘어난다
                    level 1: 개념(정의, 동의어, 상위·하위 개념, 헷갈리기 쉬운 개념)
                    level 2: + 관계(출발 → 도착, 개수, 설명)
나머지 도구(문서 검색, 스키마, SQL, 정비 요청 등록)와 모델은 B3와 같다.

    python -m benchmark.runners.run_seed --system mvo1 --runs 3
    python -m benchmark.runners.run_seed --system mvo2 --runs 3
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from langchain_core.tools import tool

from ontology_core.loader import load
from ontology_core.lookup import lookup

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("b3_agent", ROOT / "implementations" / "03_agentic_rag" / "agent.py")
b3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b3)

# B3의 SYSTEM에 한 줄만 더한다. 질문 유형별 지시는 넣지 않는다.
LINE = "- 회사의 공식 개념 정의{what}는 lookup_ontology로 확인합니다. 용어가 무엇을 가리키는지 먼저 확인하세요.\n"
ANCHOR = "- 생산·품질·정비 데이터는"
assert ANCHOR in b3.SYSTEM


class MVOAgent(b3.Agent):
    def __init__(self, level: int, max_steps: int = 30):
        super().__init__(max_steps)
        self.level = level
        self.onto = load(level=level)

    def system_prompt(self, actor: str) -> str:
        what = "(동의어, 헷갈리기 쉬운 개념)" if self.level == 1 else "와 개념 사이의 관계"
        return b3.SYSTEM.replace(ANCHOR, LINE.format(what=what) + ANCHOR).format(actor=actor)

    def _tools(self, emp_id: str, actions: list):
        onto = self.onto

        @tool
        def lookup_ontology(term: str) -> str:
            """회사의 공식 개념 정의를 찾는다. 용어(예: 설비, 정비 이력)를 주면 정의, 동의어, 헷갈리기 쉬운 개념,
            개념 사이의 관계를 돌려준다. 빈 문자열이면 정의된 개념 목록을 돌려준다."""
            return lookup(onto, term)

        return [lookup_ontology, *super()._tools(emp_id, actions)]
