"""함수 등록부(Function Registry, 35장). 정의에서 함수 목록을 만들고, 같은 목록으로 에이전트 도구와 MCP 도구를 만든다.

    python -m ontology_core.registry --list                       # 함수 이름, 종류, 입력, 버전, 지문
    python -m ontology_core.registry --list --profile b9-apply
    python -m ontology_core.registry --call compute_metric --actor EMP-0014 --args '{"metric": "공식 불량률", "period": "2026-11"}'

함수 하나 = 이름, 종류(조회/행동), 설명, 입력 형식, 출력, 버전, 지문, 근거 정의, 소유 부서, 처리 함수.
    버전   온톨로지 정의의 버전 (ontology.yaml)
    지문   근거 정의 내용의 해시 12자리. 정의를 고치면 바뀐다. 같은 버전 안에서 무엇이 바뀌었는지 가린다
종류
    조회   상태를 바꾸지 않는다 (정의 조회, 식별자 해석, 지표, 규칙 판정, 객체 API)
    행동   상태를 바꾼다. 실행할 때 규칙을 판정하고, validate_only면 검증 응답만 돌려준다

프로필
    mvo5      32장 MVO-5의 도구 (정의 조회, 식별자 해석, 지표, 규칙, 정비 요청 등록). 35장 정의는 뺀다
    b9        mvo5 + 객체 API 6개 + 행동마다 도구 하나 (검증만 하는 호출 포함)
    b9-apply  mvo5의 조회 도구 + 객체 API 6개 + 행동 도구 하나(apply_action). 행동 이름을 인자로 받는다
    b9-gov    b9와 같은 도구. 행동은 거버넌스 실행기(36장)로 실행한다: 한 트랜잭션, 감사 기록, 멱등 키, 할 일.
              지문에 흐름 정의도 들어간다. 멱등 키는 세션, 행동, 입력으로 만든다
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable

from pydantic import BaseModel, Field, create_model

from ontology_core.model import Ontology

PART7_RULES = {"R-11", "R-12"}
PART7_ACTIONS = {"ApproveMaintenanceRequest", "RejectMaintenanceRequest", "AddToMaintenanceRequest"}
PROFILES = ("mvo5", "b9", "b9-apply", "b9-gov")


def ch32_view(onto: Ontology) -> Ontology:
    """32장까지의 정의만 남긴 사본 (MVO-5 비교용)."""
    return onto.model_copy(update={"rules": {k: v for k, v in onto.rules.items() if k not in PART7_RULES},
                                   "actions": {k: v for k, v in onto.actions.items() if k not in PART7_ACTIONS}})


@dataclass
class Context:
    actor: str
    now: datetime
    as_of: datetime
    on_done: Callable[[str, object], None] | None = None   # 행동이 기록했을 때 (채점·감사용)
    governed: bool = False             # 36장: 거버넌스 실행기로 실행한다
    session: str | None = None         # 36장: 멱등 키와 감사 기록의 세션
    request_text: str | None = None    # 36장: 감사 기록에 남길 사람의 요청
    on_event: Callable[[dict], None] | None = None   # 36장: 거버넌스 실행 결과 (감사 기록 번호, 중복, 할 일)


@dataclass
class Function:
    name: str
    kind: str                         # 조회 | 행동
    description: str
    args: type[BaseModel]
    output: str
    version: str
    fingerprint: str
    sources: list[str]
    owner: str
    handler: Callable[[Ontology, dict, Context], str] = field(repr=False)

    def schema(self) -> dict:
        return self.args.model_json_schema()


def _fp(*objs) -> str:
    def dump(o):
        return o.model_dump(mode="json") if isinstance(o, BaseModel) else o
    text = json.dumps([dump(o) for o in objs], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _owners(onto: Ontology, ids: list[str]) -> str:
    from ontology_core.loader import action_key, map_key, metric_key, rule_key, workflow_key
    found = {onto.owners.get(f(k)) for k in ids
             for f in (lambda x: x, metric_key, rule_key, action_key, map_key, workflow_key)}
    return ", ".join(sorted(x for x in found if x)) or "공통"


# ---------- 입력 형식 ----------

class Condition(BaseModel):
    property: str = Field(description="속성 이름")
    op: str = Field(default="=", description="=, !=, <, <=, >, >=, in, like, is_null, not_null")
    value: str | int | float | list[str | int | float] | None = Field(
        default=None, description="비교할 값. in은 목록, like는 %를 쓴 패턴, 날짜는 '2026-11-01' 같은 글자")


class TermArgs(BaseModel):
    term: str = Field(description="찾을 용어")


class IdArgs(BaseModel):
    identifier: str = Field(description="식별자나 이름")


class MetricArgs(BaseModel):
    metric: str = Field(description="지표 이름")
    period: str = Field(description="기간")
    by: str = Field(default="", description="차원")
    top: int = Field(default=0, description="상위 N개 (0이면 전부)")
    version: str = Field(default="", description="비교용 버전")


class RuleArgs(BaseModel):
    target: str = Field(description="개념이나 규칙 이름")
    since: str = Field(default="", description="시작일")
    until: str = Field(default="", description="종료일")
    as_of: str = Field(default="", description="기준일")
    new_record: dict | None = Field(default=None, description="등록 전 기록")


class NoArgs(BaseModel):
    pass


class TypeArgs(BaseModel):
    object_type: str = Field(description="객체 유형 이름")


class GetArgs(BaseModel):
    object_type: str = Field(description="객체 유형 이름")
    key: str = Field(description="기본 키")


class SearchArgs(BaseModel):
    object_type: str = Field(description="객체 유형 이름")
    where: list[Condition] | None = Field(default=None, description="조건 목록 (AND)")
    order_by: str = Field(default="", description="정렬 속성. 앞에 -를 붙이면 내림차순")
    limit: int = Field(default=50, description="최대 50")
    properties: list[str] | None = Field(default=None, description="돌려받을 속성")


class AggArgs(BaseModel):
    object_type: str = Field(description="객체 유형 이름")
    metrics: list[str] = Field(description="count, count_distinct:속성, sum:속성, avg:속성, min:속성, max:속성")
    group_by: list[str] | None = Field(default=None, description="묶을 속성이나 링크 경로 (최대 3개)")
    where: list[Condition] | None = Field(default=None, description="조건 목록 (AND)")


class LinkedArgs(BaseModel):
    object_type: str = Field(description="객체 유형 이름")
    key: str = Field(description="기본 키")
    link: str = Field(description="링크 이름")
    where: list[Condition] | None = Field(default=None, description="이어진 쪽 유형의 조건 목록")
    order_by: str = Field(default="", description="이어진 쪽 유형의 정렬 속성")
    limit: int = Field(default=50, description="최대 50")


class ApplyArgs(BaseModel):
    action: str = Field(description="행동 이름 (정의 조회의 행동 ID나 이름)")
    parameters: dict = Field(description="행동의 입력 (정의 조회에서 입력 이름 확인)")
    validate_only: bool = Field(default=False, description="참이면 실행하지 않고 검증 결과만 돌려준다")


def _conds(a: dict, k: str = "where") -> list[dict]:
    return [c if isinstance(c, dict) else c.model_dump() for c in a.get(k) or []]


# ---------- 처리 함수 ----------

def _lookup(onto, a, ctx):
    from ontology_core.lookup import lookup
    return lookup(onto, a.get("term", ""))


def _resolve(onto, a, ctx):
    from ontology_core.semantic import resolve
    return resolve(onto, a["identifier"])


def _metric(onto, a, ctx):
    from ontology_core.metric import MetricError, compute, render
    try:
        return render(compute(onto, a["metric"], a["period"], a.get("by") or None, int(a.get("top") or 0),
                              a.get("version") or None))
    except (MetricError, ValueError) as e:
        return f"오류: {e}"


def _rules(onto, a, ctx):
    from ontology_core.rule import evaluate, find_target, render
    cid, only = find_target(onto, a["target"])
    day = datetime.combine(date.fromisoformat(a["as_of"]), ctx.as_of.time()) if a.get("as_of") else ctx.as_of
    new = None
    if a.get("new_record") is not None:
        new = {"requested_by": ctx.actor, "requested_at": f"{ctx.now:%Y-%m-%d %H:%M:%S}", **a["new_record"]}
    s = date.fromisoformat(a["since"]) if a.get("since") else None
    u = date.fromisoformat(a["until"]) if a.get("until") else None
    findings, checked = evaluate(onto, cid, day, s, u, new, only)
    return render(onto, cid, findings, checked, new, s, u, day)


def _obj(fn):
    def run(onto, a, ctx):
        from ontology_core.objects import ObjectError
        try:
            return fn(onto, a)
        except ObjectError as e:
            return f"오류: {e}"
    return run


def _obj_types(onto, a):
    from ontology_core.objects import render_types
    return render_types(onto)


def _obj_describe(onto, a):
    from ontology_core.objects import render_type
    return render_type(onto, a["object_type"])


def _obj_get(onto, a):
    from ontology_core.objects import render_object
    return render_object(onto, a["object_type"], a["key"])


def _obj_search(onto, a):
    from ontology_core.objects import render_rows, search
    return render_rows(search(onto, a["object_type"], _conds(a), a.get("order_by") or None, a.get("limit") or 50,
                              a.get("properties")))


def _obj_agg(onto, a):
    from ontology_core.objects import aggregate, render_aggregate
    return render_aggregate(aggregate(onto, a["object_type"], a["metrics"], a.get("group_by"), _conds(a)))


def _obj_linked(onto, a):
    from ontology_core.objects import linked, render_rows
    return render_rows(linked(onto, a["object_type"], a["key"], a["link"], _conds(a), a.get("order_by") or None,
                              a.get("limit") or 50))


def idem_key(session: str, action_id: str, params: dict) -> str:
    """같은 세션에서 같은 행동을 같은 입력으로 다시 부르면 같은 키가 된다."""
    text = json.dumps([session, action_id, params], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def run_action(onto: Ontology, action_id: str, params: dict, ctx: Context, validate_only: bool = False) -> str:
    from ontology_core.action import execute, render, render_validation
    if ctx.governed:
        from ontology_core.governance import run
        key = idem_key(ctx.session, action_id, params) if ctx.session and not validate_only else None
        out = run(onto, action_id, params, ctx.actor, ctx.now, key=key, session=ctx.session,
                  request_text=ctx.request_text, validate_only=validate_only)
        if out.result and out.result.status == "done" and ctx.on_done:
            ctx.on_done(action_id, out.result)
        if ctx.on_event and not validate_only:
            ctx.on_event({"action": action_id, "status": "duplicate" if out.duplicate else out.result.status,
                          "log_id": out.log_id, "opened": out.opened, "closed": out.closed})
        return out.text
    res = execute(onto, action_id, params, ctx.actor, ctx.now, commit=not validate_only)
    if validate_only:
        return render_validation(onto, res)
    if res.status == "done" and ctx.on_done:
        ctx.on_done(action_id, res)
    return render(onto, res)


# ---------- 등록부 ----------

def functions(onto: Ontology, profile: str = "b9") -> list[Function]:
    from ontology_core.action import describe, tool_name
    if profile not in PROFILES:
        raise ValueError(f"프로필은 {PROFILES} 중 하나입니다")
    if profile == "mvo5":
        onto = ch32_view(onto)
    ver = onto.manifest.version
    out = []

    def add(name, kind, desc, args, output, sources, handler, *defs):
        out.append(Function(name, kind, desc, args, output, ver, _fp(*defs) if defs else _fp(name),
                            sources, _owners(onto, sources), handler))

    all_defs = [*onto.concepts.values(), *onto.relationships.values(), *onto.concept_maps.values(),
                *onto.relationship_maps.values(), *onto.metrics.values(), *onto.rules.values(), *onto.actions.values()]
    add("lookup_ontology", "조회",
        "회사의 공식 개념 정의를 찾는다. 용어(예: 설비, 정비 이력)를 주면 정의, 동의어, 헷갈리기 쉬운 개념, 관계, 데이터 위치, "
        "지표·규칙·행동 정의를 돌려준다. 빈 문자열이면 정의 목록을 돌려준다.",
        TermArgs, "정의 글", [*onto.concepts, *onto.metrics, *onto.rules, *onto.actions], _lookup, *all_defs)
    add("resolve_identifier", "조회",
        "식별자(설비 ID, 자산번호, 라인 ID, 공장 코드, 직원 ID 등)나 이름 일부를 주면 무엇을 가리키는지와 공식 매핑대로 "
        "이어지는 식별자(현재·과거 자산, 라인, 공장 등)를 돌려준다.",
        IdArgs, "해석 결과 글", list(onto.concept_maps), _resolve,
        *onto.concept_maps.values(), *onto.relationship_maps.values(), *onto.code_maps.values())
    add("compute_metric", "조회",
        "회사 공식 지표(공식 불량률, 현장 불량률, 생산 수량 등)를 정의된 산식으로 계산한다. period는 '2026-11' 같은 월이나 "
        "'2026-10-01~2026-11-30' 같은 기간이다. by는 나눌 차원(equipment, line, factory 등, 비우면 전체), top은 상위 N개다. "
        "version은 폐지된 기준과 비교할 때만 적는다.",
        MetricArgs, "지표 값 표 (적용한 규정 버전 포함)", list(onto.metrics), _metric, *onto.metrics.values())
    add("check_rules", "조회",
        "회사 업무 규칙(정비 승인 기준, 긴급 정비 사후 승인, 중복 요청 금지, 요청 권한, 예방정비 주기, 식별자 기준)으로 기록을 "
        "판정한다. target은 개념이나 규칙 이름이다. since·until(YYYY-MM-DD)은 판정할 기록의 기간, as_of는 상태 규칙의 기준일이다. "
        "new_record를 주면 등록하기 전의 기록 하나를 판정한다. 요청자와 요청 시각은 실행자와 지금으로 채운다.",
        RuleArgs, "규칙별 판정 결과 글", list(onto.rules), _rules, *onto.rules.values())
    if profile != "mvo5":
        objs = [*onto.concept_maps.values(), *onto.relationship_maps.values(), *onto.relationships.values()]
        src = list(onto.concept_maps)
        add("list_object_types", "조회",
            "회사 데이터의 객체 유형(설비, 자산, LOT, 검사, 정비 작업, 정비 요청, 직원 등) 목록과 기본 키를 돌려준다.",
            NoArgs, "객체 유형 목록", src, _obj(_obj_types), *objs)
        add("describe_object_type", "조회",
            "객체 유형 하나의 정의, 기본 키, 속성(이름, 자료형, 설명), 링크(이어지는 유형, 하나/여럿, 잇는 규칙)를 돌려준다.",
            TypeArgs, "유형 설명 글", src, _obj(_obj_describe), *objs)
        add("get_object", "조회",
            "기본 키로 객체 하나를 가져온다. 속성 전부와, 링크마다 이어진 객체의 키(하나) 또는 개수(여럿)를 돌려준다.",
            GetArgs, "객체 하나", src, _obj(_obj_get), *objs)
        add("search_objects", "조회",
            "속성 조건으로 객체를 찾는다. 조건은 모두 AND로 묶는다. order_by는 속성 이름(앞에 -를 붙이면 내림차순), "
            "limit은 최대 50, properties를 주면 그 속성만 돌려준다. 전체 개수도 함께 돌려준다.",
            SearchArgs, "객체 표와 전체 개수", src, _obj(_obj_search), *objs)
        add("aggregate_objects", "조회",
            "객체를 묶어 집계한다. metrics는 count, count_distinct:속성, sum:속성, avg:속성, min:속성, max:속성. "
            "group_by는 묶을 속성이나 하나로 이어지는 링크의 경로(예: lot_produced_by.equipment_on_line.line_in_factory, 최대 3개)다. "
            "결과는 첫 집계값이 큰 순서다. 공식 지표는 compute_metric을 쓴다.",
            AggArgs, "집계 표", src, _obj(_obj_agg), *objs)
        add("list_linked_objects", "조회",
            "객체 하나에서 링크를 따라 이어진 객체를 돌려준다. 링크 이름은 describe_object_type에 있다 "
            "(정방향은 관계 ID, 역방향은 관계 ID_inverse). where와 order_by는 이어진 쪽 유형의 속성으로 쓴다.",
            LinkedArgs, "객체 표와 전체 개수", src, _obj(_obj_linked), *objs)

    rules_of = lambda a: [onto.rules[r] for r in a.block + a.notify]  # noqa: E731
    if profile == "b9-apply":
        names = ", ".join(f"{a.id}({a.name})" for a in onto.actions.values())
        add("apply_action", "행동",
            f"업무 행동을 실행한다. 정의된 행동: {names}. 행동의 입력, 막는 규칙, 상태 조건은 lookup_ontology로 행동 이름을 "
            "찾아 확인한다. 실행할 때 규칙을 직접 판정해 어기면 실행하지 않고 이유를 돌려준다. validate_only가 참이면 "
            "실행하지 않고 조건별 검증 결과만 돌려준다.",
            ApplyArgs, "실행 결과 글", list(onto.actions),
            lambda o, a, ctx: run_action(o, a["action"], a.get("parameters") or {}, ctx, bool(a.get("validate_only"))),
            *onto.actions.values(), *onto.rules.values())
        return out
    for act in onto.actions.values():
        fields = {p.name: ((int if p.type == "integer" else str) if p.required
                           else ((int | None) if p.type == "integer" else (str | None)),
                           Field(default=... if p.required else None, description=p.description))
                  for p in act.parameters}
        desc = describe(onto, act)
        if profile in ("b9", "b9-gov"):
            fields["validate_only"] = (bool, Field(default=False, description="참이면 실행하지 않고 조건별 검증 결과만 돌려준다"))
            desc += " validate_only가 참이면 실행하지 않고 조건별 검증 결과만 돌려준다."
        model = create_model(f"{act.id}Input", **fields)

        def handler(o, a, ctx, act=act):
            a = dict(a)
            v = bool(a.pop("validate_only", False))
            return run_action(o, act.id, {k: x for k, x in a.items() if x is not None}, ctx, v)
        wf = onto.workflow_of(act.id) if profile == "b9-gov" else None
        add(tool_name(act), "행동", desc, model, "실행 결과 글", [act.id, *act.block, *act.notify] + ([wf[0].id] if wf else []),
            handler, act, *rules_of(act), *([wf[0]] if wf else []))
    return out


# ---------- 도구로 내보내기 ----------

def langchain_tools(onto: Ontology, ctx: Context, profile: str = "b9", only: set[str] | None = None) -> list:
    from langchain_core.tools import StructuredTool
    if profile == "mvo5":
        onto = ch32_view(onto)
    tools = []
    for f in functions(onto, profile):
        if only is not None and f.name not in only:
            continue

        def run(f=f, **kw):
            try:
                return f.handler(onto, kw, ctx)
            except Exception as e:  # noqa: BLE001 - 오류 내용을 에이전트에게 돌려준다
                return f"오류: {type(e).__name__}: {e}"
        tools.append(StructuredTool.from_function(run, name=f.name, description=f.description, args_schema=f.args))
    return tools


def render_list(fs: list[Function]) -> str:
    lines = ["이름\t종류\t입력\t버전\t지문\t소유"]
    for f in fs:
        props = f.schema().get("properties", {})
        req = set(f.schema().get("required", []))
        sig = ", ".join(n + ("" if n in req else "?") for n in props)
        lines.append(f"{f.name}\t{f.kind}\t({sig})\t{f.version}\t{f.fingerprint}\t{f.owner}")
    return "\n".join(lines)


def main() -> int:
    from ontology_core.loader import load
    ap = argparse.ArgumentParser(description="함수 등록부")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--profile", default="b9", choices=PROFILES)
    ap.add_argument("--call")
    ap.add_argument("--args", default="{}")
    ap.add_argument("--actor", default="EMP-0014")
    ap.add_argument("--now", default="2026-11-30 23:00:00")
    ap.add_argument("--as-of", default="2026-11-30 23:59:59")
    args = ap.parse_args()
    onto = load(level=5)
    fs = functions(onto, args.profile)
    if args.list or not args.call:
        print(render_list(fs))
        return 0
    f = next((x for x in fs if x.name == args.call), None)
    if not f:
        print(f"없는 함수: {args.call}")
        return 1
    ctx = Context(args.actor, datetime.fromisoformat(args.now), datetime.fromisoformat(args.as_of))
    view = ch32_view(onto) if args.profile == "mvo5" else onto
    print(f.handler(view, f.args(**json.loads(args.args)).model_dump(), ctx))
    return 0


if __name__ == "__main__":
    sys.exit(main())
