"""B9 에이전트 (34~36장): 문서 검색 외의 도구를 모두 함수 등록부(ontology_core/registry.py)에서 받는다.

    MVO-5     list_tables, run_sql로 데이터를 읽고, 32장 정의(행동 1개)를 쓴다
    b9        객체 API 6개 + 정의 조회·식별자 해석·지표·규칙 + 행동마다 도구 하나(검증만 하는 호출 포함)
    b9-apply  행동 도구를 apply_action 하나로 바꾼다. 행동 이름과 입력을 인자로 받는다 (35장 비교)
    b9-sql    b9에 list_tables, run_sql을 더한다 (34장 비교)
    b9-gov    b9와 같은 도구. 행동을 거버넌스 실행기로 실행한다: 한 트랜잭션, 감사 기록, 멱등 키, 할 일 (36장)
              질문 하나가 세션 하나다. 결과에 세션 ID를 남겨 감사 기록과 맞춰 본다

35장부터 B9는 정의 전체(바꾸는 행동 3개, 규칙 R-11·R-12 포함)를 쓴다. MVO-5는 32장 정의 그대로다.

    python -m benchmark.runners.run_seed --system b9 --runs 3
    python -m benchmark.runners.run_seed --system b9-apply --runs 3 --questions benchmark/questions/flow_v0.yaml
"""
from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime
from pathlib import Path

from ontology_core.action import tool_name
from ontology_core.loader import load
from ontology_core.registry import Context, langchain_tools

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
VARIANTS = ("b9", "b9-apply", "b9-sql", "b9-gov")


class B9Agent(mvo.MVOAgent):
    def __init__(self, max_steps: int = 30, variant: str = "b9"):
        assert variant in VARIANTS
        super().__init__(5, max_steps)
        self.variant = variant
        self.sql = variant == "b9-sql"
        self.onto = load(level=5)   # MVO 단계와 달리 정의 전체를 쓴다
        self.shown = self.onto

    _session: str | None = None
    _question: str | None = None
    _events: list = []

    def answer(self, question: str, actor: str | None = None) -> dict:
        self._session, self._question, self._events = f"S-{uuid.uuid4().hex[:12]}", question, []
        out = super().answer(question, actor)
        if self.variant != "b9-gov":
            return out
        return {**out, "session": self._session, "gov_events": self._events}

    def system_prompt(self, actor: str) -> str:
        text = super().system_prompt(actor)
        text = text.replace(DATA_LINE, BOTH_LINE if self.sql else OBJECT_LINE)
        return text if self.sql else text.replace(" " + SEM_SENTENCE, "")

    def _tools(self, emp_id: str, actions: list):
        onto = self.onto

        def done(action_id: str, res) -> None:  # 채점은 실제로 기록된 것으로 한다
            a = onto.actions[action_id]
            row = {"action": tool_name(a), "request_id": res.key, "requested_by": emp_id}
            if a.creates:
                row.update(asset_id=res.record.get("asset_id"), estimated_cost_krw=res.record.get("estimated_cost_krw"))
            else:
                row["changes"] = {k: str(v) for k, v in res.record.items()}
            actions.append(row)

        ctx = Context(emp_id, datetime.fromisoformat(mvo.REQUESTED_AT), mvo.AS_OF, done,
                      governed=self.variant == "b9-gov", session=self._session, request_text=self._question,
                      on_event=self._events.append)
        base = [t for t in b3.Agent._tools(self, emp_id, []) if t.name == "search_documents"
                or (self.sql and t.name in ("list_tables", "run_sql"))]
        if self.sql:  # 34장과 같이 sem 뷰 목록을 함께 보여 준다
            base = [t for t in mvo.MVOAgent._all_tools(self, emp_id, []) if t.name == "list_tables"] + \
                   [t for t in base if t.name != "list_tables"]
        profile = {"b9-apply": "b9-apply", "b9-gov": "b9-gov"}.get(self.variant, "b9")
        return base + langchain_tools(onto, ctx, profile)
