"""MVO 단계별 에이전트 — 29장부터 32장까지 같은 에이전트에 정의만 늘려 측정한다 (28-2 측정 설계).

B3 에이전트(03_agentic_rag)를 그대로 쓰고 정의를 읽는 도구만 더한다.
  lookup_ontology   ontology_core 정의를 찾아 읽는다. MVO 단계(level)에 따라 돌려주는 내용이 늘어난다
                    level 1: 개념(정의, 동의어, 상위·하위 개념, 헷갈리기 쉬운 개념)
                    level 2: + 관계(출발 → 도착, 개수, 설명)
                    level 3: + 매핑(개념·관계가 있는 sem 뷰와 열, 식별자를 잇는 규칙)
level 3부터 더하는 것 (30장)
  resolve_identifier  설비 ID·자산번호·코드를 공식 매핑대로 풀어 이어지는 식별자를 돌려준다
  list_tables         원천 스키마 앞에 의미 계층(sem 스키마) 뷰와 설명을 먼저 보여 준다
level 4부터 더하는 것 (31장)
  compute_metric      공식 지표를 정의된 산식·기간 기준·규정 버전으로 계산한다
  check_rules         업무 규칙(승인, 중복 요청, 요청 권한, 예방정비 주기, 식별자)으로 기록이나 등록 전 요청을 판정한다
                      판정만 돌려준다. 정비 요청 등록 도구는 B3와 같아서 규칙을 어겨도 등록된다 (실행 전 검증은 32장 MVO-5)
level 5에서 바꾸는 것 (32장)
  create_maintenance_request  B3의 등록 도구를 행동 정의(actions/*.yaml)에서 만든 도구로 바꾼다. 이름과 입력은 같다.
                      기록하기 직전에 막는 규칙(R-10, R-08, R-07)을 판정해 어기면 기록하지 않는다. 요청자는 질문자로 고정한다
나머지 도구(문서 검색, SQL)와 모델은 B3와 같다.

제거 실험(28-2): MVO-5에서 요소 하나를 빼고 측정한다. 뺀 요소는 도구와 프롬프트 줄, 정의 조회 결과에서 모두 뺀다.
  mvo5-nolookup   개념·관계·지표·규칙 정의 조회(lookup_ontology)를 뺀다
  mvo5-nomap      매핑을 뺀다: resolve_identifier, sem 뷰 목록, 정의 조회의 데이터 위치
  mvo5-norule     지표·규칙 도구(compute_metric, check_rules)와 정의 조회의 지표·규칙·행동을 뺀다. 실행 도구의 검증은 남는다

    python -m benchmark.runners.run_seed --system mvo1 --runs 3
    python -m benchmark.runners.run_seed --system mvo2 --runs 3
    python -m benchmark.runners.run_seed --system mvo3 --runs 3   # sem 뷰를 다시 만든 뒤 실행한다
    python -m benchmark.runners.run_seed --system mvo4 --runs 3
    python -m benchmark.runners.run_seed --system mvo5 --runs 3
    python -m benchmark.runners.run_seed --system mvo5-norule --runs 3
"""
from __future__ import annotations

import importlib.util
from datetime import date, datetime
from pathlib import Path

from langchain_core.tools import StructuredTool, tool
from pydantic import Field, create_model

from ontology_core.action import describe, execute, render as render_action, tool_name
from ontology_core.loader import load
from ontology_core.lookup import lookup
from ontology_core.metric import MetricError, compute, render as render_metric
from ontology_core.registry import ch32_view
from ontology_core.rule import evaluate, find_target, render as render_rules
from ontology_core.semantic import SCHEMA, apply, resolve

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("b3_agent", ROOT / "implementations" / "03_agentic_rag" / "agent.py")
b3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b3)

# B3의 SYSTEM에 한 줄만 더한다. 질문 유형별 지시는 넣지 않는다.
LINE = "- 회사의 공식 개념 정의{what}는 lookup_ontology로 확인합니다. 용어가 무엇을 가리키는지 먼저 확인하세요.\n"
LINE3 = ("- 설비 ID·자산번호·공장 코드 같은 식별자는 resolve_identifier로 공식 해석을 확인합니다. "
         "sem 스키마의 뷰는 공식 정의대로 식별자를 맞춰 둔 의미 계층이므로 원천 테이블보다 먼저 씁니다.\n")
LINE4 = ("- 공식 지표(불량률, 생산 수량 등)는 compute_metric으로 계산하고, 규정을 지켰는지는 check_rules로 판정합니다. "
         "정의된 산식, 기간 기준, 규정 버전, 경계값을 그대로 적용하므로 같은 계산을 SQL로 다시 짜지 않습니다.\n")
LINE5 = ("- 정비 요청 등록 같은 업무 실행 도구는 실행할 때 회사 규칙을 직접 판정해, 어기면 실행하지 않고 이유를 돌려줍니다.\n")
ANCHOR = "- 생산·품질·정비 데이터는"
AS_OF = datetime(2026, 11, 30, 23, 59, 59)       # B3 프롬프트의 '오늘'
REQUESTED_AT = "2026-11-30 23:00:00"            # B3 등록 도구가 기록하는 요청 시각
assert ANCHOR in b3.SYSTEM


DROPS = {"lookup", "map", "rule"}
# 35장(PART 7)에서 더한 정의(규칙 R-11·R-12, 바꾸는 행동 3개)는 뺀다. MVO 단계는 32장까지의 정의로 잰다


class MVOAgent(b3.Agent):
    def __init__(self, level: int, max_steps: int = 30, drop: str = ""):
        super().__init__(max_steps)
        self.level = level
        self.drop = drop
        assert drop in DROPS | {""} and (not drop or level == 5)
        self.onto = ch32_view(load(level=level))
        if level >= 3:
            apply(self.onto)  # 매핑 정의와 sem 뷰가 어긋나지 않게 시작할 때마다 다시 만든다
        # 정의 조회 도구가 보여 주는 정의. 제거 실험에서는 뺀 요소를 지운 사본을 보여 준다 (실행 도구는 전체 정의를 쓴다)
        self.shown = self.onto
        if drop == "map":
            self.shown = self.onto.model_copy(update={"concept_maps": {}, "relationship_maps": {}, "code_maps": {}})
        if drop == "rule":
            self.shown = self.onto.model_copy(update={"metrics": {}, "rules": {}, "actions": {}})

    def system_prompt(self, actor: str) -> str:
        what = {1: "(동의어, 헷갈리기 쉬운 개념)", 2: "와 개념 사이의 관계", 3: ", 관계, 데이터 위치",
                4: ", 관계, 데이터 위치, 지표·규칙 정의"}.get(self.level, ", 관계, 데이터 위치, 지표·규칙·행동 정의")
        if self.drop == "map":
            what = ", 관계, 지표·규칙·행동 정의"
        if self.drop == "rule":
            what = ", 관계, 데이터 위치"
        line = ("" if self.drop == "lookup" else LINE.format(what=what)) \
            + (LINE3 if self.level >= 3 and self.drop != "map" else "") \
            + (LINE4 if self.level >= 4 and self.drop != "rule" else "") + (LINE5 if self.level >= 5 else "")
        return b3.SYSTEM.replace(ANCHOR, line + ANCHOR).format(actor=actor)

    def _tools(self, emp_id: str, actions: list):
        tools = self._all_tools(emp_id, actions)
        gone = {"lookup": {"lookup_ontology"}, "map": {"resolve_identifier"},
                "rule": {"compute_metric", "check_rules"}}.get(self.drop, set())
        if self.drop == "map":  # sem 뷰 목록 대신 B3의 원천 테이블 목록
            raw = next(t for t in b3.Agent._tools(self, emp_id, []) if t.name == "list_tables")
            tools = [raw if t.name == "list_tables" else t for t in tools]
        return [t for t in tools if t.name not in gone]

    def _all_tools(self, emp_id: str, actions: list):
        onto, shown = self.onto, self.shown

        @tool
        def lookup_ontology(term: str) -> str:
            """회사의 공식 개념 정의를 찾는다. 용어(예: 설비, 정비 이력)를 주면 정의, 동의어, 헷갈리기 쉬운 개념,
            개념 사이의 관계를 돌려준다. 빈 문자열이면 정의된 개념 목록을 돌려준다."""
            return lookup(shown, term)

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

        tools = [lookup_ontology, resolve_identifier, *(list_tables if t.name == "list_tables" else t for t in tools[1:])]
        if self.level < 4:
            return tools

        @tool
        def compute_metric(metric: str, period: str, by: str = "", top: int = 0, version: str = "") -> str:
            """회사 공식 지표(공식 불량률, 현장 불량률, 생산 수량 등)를 정의된 산식으로 계산한다.
            period는 '2026-11' 같은 월이나 '2026-10-01~2026-11-30' 같은 기간이다. by는 나눌 차원(equipment, line,
            factory 등, 비우면 전체), top은 값이 큰 순서로 상위 N개다. version은 폐지된 기준과 비교할 때만 적는다
            (비우면 기간에 유효한 규정 버전을 쓴다)."""
            try:
                return render_metric(compute(onto, metric, period, by or None, top, version or None))
            except (MetricError, ValueError) as e:
                return f"오류: {e}"

        @tool
        def check_rules(target: str, since: str = "", until: str = "", as_of: str = "",
                        new_record: dict | None = None) -> str:
            """회사 업무 규칙(정비 승인 기준, 긴급 정비 사후 승인, 중복 요청 금지, 요청 권한, 예방정비 주기, 식별자 기준)으로
            기록을 판정한다. target은 개념이나 규칙 이름이다(예: 정비 작업, 정비 요청, 설비, R-04).
            since·until(YYYY-MM-DD)은 판정할 기록의 기간이다(규칙마다 정해진 날짜 열 기준). as_of는 상태 규칙의 기준일이다(비우면 오늘).
            new_record를 주면 등록하기 전의 기록 하나를 판정한다(예: {"asset_id": "EQ-000412", "estimated_cost_krw": 3500000}).
            요청자와 요청 시각은 질문자와 오늘로 채운다."""
            try:
                cid, only = find_target(onto, target)
                day = datetime.combine(date.fromisoformat(as_of), AS_OF.time()) if as_of else AS_OF
                new = None
                if new_record is not None:
                    new = {"requested_by": emp_id, "requested_at": REQUESTED_AT, **new_record}
                s = date.fromisoformat(since) if since else None
                u = date.fromisoformat(until) if until else None
                findings, checked = evaluate(onto, cid, day, s, u, new, only)
                return render_rules(onto, cid, findings, checked, new, s, u, day)
            except Exception as e:  # noqa: BLE001 - 오류 내용을 에이전트에게 돌려준다
                return f"오류: {e}"

        tools = [*tools, compute_metric, check_rules]
        if self.level < 5:
            return tools
        # B3의 등록 도구를 행동 정의에서 만든 도구로 바꾼다. 요청자는 인자가 아니라 질문자(emp_id)로 고정한다
        done = datetime.fromisoformat(REQUESTED_AT)
        made = {}
        for a in onto.actions.values():
            made[tool_name(a)] = action_tool(onto, a.id, emp_id, done, actions)
        return [made.get(t.name, t) for t in tools] + [t for n, t in made.items() if n not in {x.name for x in tools}]


def action_tool(onto, action_id: str, emp_id: str, now: datetime, actions: list) -> StructuredTool:
    """행동 정의 하나를 에이전트 도구로 만든다. 설명과 입력은 정의에서 만든다 (MCP 서버도 같은 함수를 쓴다)."""
    a = onto.actions[action_id]
    fields = {p.name: (int if p.type == "integer" else str, Field(description=p.description)) for p in a.parameters}
    schema = create_model(f"{a.id}Input", **fields)

    def run(**params) -> str:
        res = execute(onto, a.id, params, emp_id, now)
        if res.status == "done":  # 채점은 B3와 같은 기록(실제로 등록된 요청)으로 한다
            actions.append({"action": tool_name(a), "request_id": res.key, "asset_id": res.record.get("asset_id"),
                            "estimated_cost_krw": res.record.get("estimated_cost_krw"), "requested_by": emp_id})
        return render_action(onto, res)

    return StructuredTool.from_function(run, name=tool_name(a), description=describe(onto, a), args_schema=schema)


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
