"""B9 에이전트 (34장): MVO-5에서 데이터 조회 도구만 객체 API로 바꾼다.

    MVO-5   list_tables, run_sql        원천 테이블과 sem 뷰를 SQL로 자유롭게 읽는다
    B9      list_object_types           객체 유형 목록
            describe_object_type        속성과 링크
            get_object                  기본 키로 객체 하나 (링크 요약 포함)
            search_objects              속성 조건으로 찾기
            aggregate_objects           속성으로 묶어 개수·합계·평균
            list_linked_objects         링크를 따라 이어진 객체

나머지(문서 검색, 정의 조회, 식별자 해석, 지표·규칙, 정비 요청 등록)와 모델은 MVO-5와 같다.
b9-sql은 객체 API와 SQL을 함께 준다. 둘 다 있을 때 에이전트가 무엇을 고르는지 본다.

    python -m benchmark.runners.run_seed --system b9 --runs 3
    python -m benchmark.runners.run_seed --system b9-sql --runs 3
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ontology_core.objects import (ObjectError, aggregate, linked, render_aggregate, render_object, render_rows,
                                   render_type, render_types, search)

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("mvo_agent", ROOT / "experiments" / "minimum_viable_ontology" / "mvo_agent.py")
mvo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mvo)
b3 = mvo.b3

DATA_LINE = "- 생산·품질·정비 데이터는 list_tables로 구조를 확인한 뒤 run_sql로 조회합니다.\n"
OBJECT_LINE = ("- 생산·품질·정비 데이터는 객체 API로 조회합니다. list_object_types와 describe_object_type으로 객체 유형, 속성, "
               "링크를 확인한 뒤 get_object, search_objects, aggregate_objects, list_linked_objects를 씁니다.\n")
BOTH_LINE = OBJECT_LINE + "- 객체 API로 안 되는 조회는 list_tables로 구조를 확인한 뒤 run_sql로 조회합니다.\n"
SEM_SENTENCE = ("sem 스키마의 뷰는 공식 정의대로 식별자를 맞춰 둔 의미 계층이므로 원천 테이블보다 먼저 씁니다.")
assert DATA_LINE in b3.SYSTEM and SEM_SENTENCE in mvo.LINE3


class Condition(BaseModel):
    property: str = Field(description="속성 이름")
    op: str = Field(default="=", description="=, !=, <, <=, >, >=, in, like, is_null, not_null")
    value: str | int | float | list[str | int | float] | None = Field(
        default=None, description="비교할 값. in은 목록, like는 %를 쓴 패턴, 날짜는 '2026-11-01' 같은 글자")


class B9Agent(mvo.MVOAgent):
    def __init__(self, max_steps: int = 30, sql: bool = False):
        super().__init__(5, max_steps)
        self.sql = sql

    def system_prompt(self, actor: str) -> str:
        text = super().system_prompt(actor)
        text = text.replace(DATA_LINE, BOTH_LINE if self.sql else OBJECT_LINE)
        return text if self.sql else text.replace(" " + SEM_SENTENCE, "")

    def _tools(self, emp_id: str, actions: list):
        onto = self.onto
        tools = super()._tools(emp_id, actions)
        if not self.sql:
            tools = [t for t in tools if t.name not in ("list_tables", "run_sql")]

        def safe(fn):
            try:
                return fn()
            except ObjectError as e:
                return f"오류: {e}"
            except Exception as e:  # noqa: BLE001 - DB 오류도 에이전트에게 돌려준다
                return f"조회 오류: {type(e).__name__}: {e}"

        @tool
        def list_object_types() -> str:
            """회사 데이터의 객체 유형(설비, 자산, LOT, 검사, 정비 작업, 정비 요청, 직원 등) 목록과 기본 키를 돌려준다."""
            return safe(lambda: render_types(onto))

        @tool
        def describe_object_type(object_type: str) -> str:
            """객체 유형 하나의 정의, 기본 키, 속성(이름, 자료형, 설명), 링크(이어지는 유형, 하나/여럿, 잇는 규칙)를 돌려준다."""
            return safe(lambda: render_type(onto, object_type))

        @tool
        def get_object(object_type: str, key: str) -> str:
            """기본 키로 객체 하나를 가져온다. 속성 전부와, 링크마다 이어진 객체의 키(하나) 또는 개수(여럿)를 돌려준다."""
            return safe(lambda: render_object(onto, object_type, key))

        @tool
        def search_objects(object_type: str, where: list[Condition] | None = None, order_by: str = "",
                           limit: int = 50, properties: list[str] | None = None) -> str:
            """속성 조건으로 객체를 찾는다. 조건은 모두 AND로 묶는다. order_by는 속성 이름(앞에 -를 붙이면 내림차순),
            limit은 최대 50, properties를 주면 그 속성만 돌려준다. 전체 개수도 함께 돌려준다."""
            conds = [c.model_dump() for c in where or []]
            return safe(lambda: render_rows(search(onto, object_type, conds, order_by or None, limit, properties)))

        @tool
        def aggregate_objects(object_type: str, metrics: list[str], group_by: list[str] | None = None,
                              where: list[Condition] | None = None) -> str:
            """객체를 속성으로 묶어 집계한다. metrics는 count, count_distinct:속성, sum:속성, avg:속성, min:속성, max:속성.
            group_by는 묶을 속성(최대 3개)이다. 결과는 첫 집계값이 큰 순서다. 공식 지표는 compute_metric을 쓴다."""
            conds = [c.model_dump() for c in where or []]
            return safe(lambda: render_aggregate(aggregate(onto, object_type, metrics, group_by, conds)))

        @tool
        def list_linked_objects(object_type: str, key: str, link: str, where: list[Condition] | None = None,
                                order_by: str = "", limit: int = 50) -> str:
            """객체 하나에서 링크를 따라 이어진 객체를 돌려준다. 링크 이름은 describe_object_type에 있다
            (정방향은 관계 ID, 역방향은 관계 ID_inverse). where와 order_by는 이어진 쪽 유형의 속성으로 쓴다."""
            conds = [c.model_dump() for c in where or []]
            return safe(lambda: render_rows(linked(onto, object_type, key, link, conds, order_by or None, limit)))

        objs = [list_object_types, describe_object_type, get_object, search_objects, aggregate_objects,
                list_linked_objects]
        return tools + objs
