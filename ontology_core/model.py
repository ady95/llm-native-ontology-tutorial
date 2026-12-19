"""경량 Ontology Core의 데이터 모델 (29장).

YAML 정의 파일의 형식을 Pydantic으로 정한다. 같은 모델에서 JSON Schema를 만들어 편집기 검증에 쓴다
(schema/*.schema.json, python -m ontology_core.validate --export-schema).

    MVO-1 개념(Concept)        concepts/*.yaml
    MVO-2 관계(Relationship)   relationships/*.yaml
    MVO-3 매핑(Mapping)        mappings/*.yaml  개념·관계를 테이블·컬럼에 연결 (30장)
    MVO-4 지표(Metric)         metrics/*.yaml   공식 지표의 산식, 집계 기간 기준, 규정 버전 (31장)
          규칙(Rule)           rules/*.yaml     업무 규칙의 조건, 경계값, 예외, 규정 버전 (31장)
    MVO-5 행동(Action)         actions/*.yaml   상태를 바꾸는 행동의 입력, 실행자가 채우는 값, 막는 규칙과 알리는 규칙 (32장)

파일 하나는 소유 부서 하나가 관리한다(owner). 리뷰 요청은 owner에게 간다.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

VERSION_PATTERN = r"^\d+\.\d+\.\d+$"


class Strict(BaseModel):
    # 정의 파일에 모르는 키가 있으면 오류로 본다. 오타(synonym/synonyms)가 조용히 무시되지 않게 한다.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Distinction(Strict):
    concept: str = Field(description="헷갈리기 쉬운 다른 개념의 ID")
    difference: str = Field(min_length=5, description="두 개념의 차이")


class Concept(Strict):
    id: str = Field(pattern=r"^[A-Z][A-Za-z0-9]+$", description="개념 ID. 영문 PascalCase (예: Equipment)")
    name: str = Field(min_length=1, description="대표 이름 (한국어)")
    definition: str = Field(min_length=10)
    parent: str | None = Field(default=None, description="상위 개념 ID (예: 재검사 → 검사)")
    synonyms: list[str] = Field(default_factory=list, description="동의어, 영문, 약어")
    not_to_confuse: list[Distinction] = Field(default_factory=list)
    source: str = Field(description="근거 문서 ID 또는 문서 이름")
    status: Literal["active", "deprecated"] = "active"


class Relationship(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]+$", description="관계 ID. 영문 snake_case")
    name: str = Field(min_length=1, description="관계를 읽는 문장 (예: 설비는 라인에 설치된다)")
    source: str = Field(description="출발 개념 ID")
    target: str = Field(description="도착 개념 ID")
    cardinality: Literal["1:1", "N:1", "1:N", "N:M"] = Field(description="출발:도착 개수")
    definition: str = Field(min_length=10)
    inverse: str | None = Field(default=None, description="반대 방향으로 읽는 이름")
    status: Literal["active", "deprecated"] = "active"


SQL_NAME = r"^[a-z][a-z0-9_]*$"
TABLE = r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"


class CodeMap(Strict):
    id: str = Field(pattern=SQL_NAME, description="대응표 ID. 뷰 이름 sem.code_<id>가 된다")
    name: str
    from_system: str = Field(description="원래 코드를 쓰는 시스템 (예: MES)")
    to_system: str = Field(description="공식 코드를 쓰는 시스템 (예: ERP)")
    pairs: dict[str, str] = Field(min_length=1, description="원래 코드 → 공식 코드")
    source: str


class ConceptMapping(Strict):
    concept: str = Field(description="개념 ID")
    table: str | None = Field(default=None, pattern=TABLE,
                              description="원천 테이블 (schema.table). 하위 개념은 생략하고 상위 개념의 뷰를 거른다")
    key: str | None = Field(default=None, pattern=SQL_NAME, description="개체를 하나로 가리키는 열")
    label: str | None = Field(default=None, pattern=SQL_NAME, description="사람이 부르는 이름이 든 열")
    columns: list[str] = Field(default_factory=list, description="의미 계층에 내보낼 열. 나머지 열은 숨긴다")
    rename: dict[str, str] = Field(default_factory=dict,
                                   description="의미 계층 열 이름 -> 원천 열 이름. 원천 열 이름이 바뀌어도 "
                                               "규칙·지표가 쓰는 의미 계층 열 이름은 그대로 둔다 (39장)")
    filter: str | None = Field(default=None, description="개체가 되는 행의 조건 (SQL)")
    source: str

    @model_validator(mode="after")
    def table_needs_key(self):
        if self.table and not self.key:
            raise ValueError(f"{self.concept}: table이 있으면 key도 있어야 합니다")
        if not self.table and not self.filter:
            raise ValueError(f"{self.concept}: table이 없으면 상위 개념을 거를 filter가 있어야 합니다")
        if extra := sorted(set(self.rename) - set(self.columns)):
            raise ValueError(f"{self.concept}: rename의 {extra}이(가) columns에 없습니다")
        return self

    def source_column(self, col: str) -> str:
        return self.rename.get(col, col)


class Evidence(Strict):
    name: str = Field(description="같은 사실을 담은 다른 출처")
    sql: str = Field(description="source, target 두 열을 돌려주는 SELECT")


class RelationshipMapping(Strict):
    relationship: str = Field(description="관계 ID")
    column: str | None = Field(default=None, pattern=SQL_NAME,
                               description="N:1·1:1 관계를 출발 개념 뷰에 붙일 열 이름. 1:N·N:M은 생략(별도 뷰)")
    fk: str | None = Field(default=None, pattern=SQL_NAME, description="출발 개념 원천 테이블에 있는 도착 개념 키 열")
    sql: str | None = Field(default=None, description="source, target 두 열을 돌려주는 SELECT. fk로 안 될 때")
    rule: str = Field(min_length=10, description="식별자를 잇는 규칙을 사람 말로")
    required: bool = Field(default=False, description="모든 출발 개체에 도착이 있어야 한다 (최소 개수 1). 검사에서 확인한다")
    evidence: list[Evidence] = Field(default_factory=list, description="같은 사실을 담은 다른 출처. 검사에서 대조한다")
    source: str

    @model_validator(mode="after")
    def one_way(self):
        if bool(self.fk) == bool(self.sql):
            raise ValueError(f"{self.relationship}: fk와 sql 중 하나만 적습니다")
        return self


# ---------- MVO-4 지표와 규칙 (31장) ----------

RULE_ID = r"^R-\d{2}$"


class Version(Strict):
    """규정 버전 하나. 유효 기간이 겹치지 않아야 하고, 기간에 따라 자동으로 고른다."""
    version: str = Field(description="규정 문서의 버전 (예: 2.0)")
    effective_from: date
    effective_to: date | None = Field(default=None, description="마지막 유효일. 비우면 현재 유효")
    rule: str | None = Field(default=None, pattern=RULE_ID, description="규칙 정리본(rules.yaml)의 ID")
    source: str = Field(description="근거 문서와 조항")

    def covers(self, d: date) -> bool:
        return self.effective_from <= d and (self.effective_to is None or d <= self.effective_to)


def _check_versions(owner: str, versions: list) -> None:
    ordered = sorted(versions, key=lambda v: v.effective_from)
    for a, b in zip(ordered, ordered[1:]):
        if a.effective_to is None or a.effective_to >= b.effective_from:
            raise ValueError(f"{owner}: 버전 {a.version}과 {b.version}의 유효 기간이 겹칩니다")
    if len({v.version for v in versions}) != len(versions):
        raise ValueError(f"{owner}: 같은 버전이 두 번 있습니다")


class MetricVersion(Version):
    over: str = Field(description="집계할 행의 개념 ID (sem 뷰)")
    where: str | None = Field(default=None, description="집계에 넣을 행의 조건 (SQL)")
    numerator: str = Field(description="분자 또는 값을 내는 집계식 (SQL, 예: SUM(qty_produced))")
    denominator: str | None = Field(default=None, description="분모 집계식. 비율 지표에만 적는다")


class Reconcile(Strict):
    """공식 보고서 수치와 대조한다. 정의가 회사가 실제로 쓰는 계산과 같은지 확인하는 근거다."""
    name: str = Field(description="대조할 문서 (예: 2026년 10월 생산 실적 보고)")
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    by: str
    values: dict[str, float] = Field(min_length=1, description="차원 값 → 보고서 수치 (비율은 % 값)")
    counts: dict[str, int] = Field(default_factory=dict, description="차원 값 → 보고서의 분모 (검사 건수 등)")


class Ranking(Strict):
    by: str = Field(description="순위를 매기는 차원")
    min_denominator: int = Field(ge=1, description="순위에 넣을 최소 분모")
    rule: str = Field(pattern=RULE_ID)


class Metric(Strict):
    id: str = Field(pattern=r"^[A-Z][A-Za-z0-9]+$")
    name: str
    definition: str = Field(min_length=10)
    concept: str | None = Field(default=None, description="같은 뜻의 개념 ID (MVO-1)")
    synonyms: list[str] = Field(default_factory=list)
    unit: Literal["percent", "count", "quantity"]
    period: str = Field(pattern=SQL_NAME, description="기간을 거를 시각 열")
    period_basis: str = Field(min_length=10, description="그 열을 고른 이유와 근거")
    dimensions: dict[str, list[str]] = Field(description="차원 이름 → 관계 경로 (N:1 관계 ID 목록)")
    ranking: Ranking | None = None
    versions: list[MetricVersion] = Field(min_length=1)
    reconcile: list[Reconcile] = Field(default_factory=list)

    @model_validator(mode="after")
    def versions_do_not_overlap(self):
        _check_versions(self.id, self.versions)
        if self.unit == "percent" and not all(v.denominator for v in self.versions):
            raise ValueError(f"{self.id}: 비율 지표는 버전마다 denominator가 있어야 합니다")
        return self


class RuleVersion(Version):
    params: dict[str, int | float | str] = Field(default_factory=dict, description="조건에 {이름}으로 넣는 값")


class Example(Strict):
    """경계값 예제. 가짜 행 하나를 만들어 규칙을 실제 DB에서 돌려 본다 (python -m ontology_core.rule --test)."""
    note: str
    row: dict[str, int | float | str | bool | None]
    actor: str | None = Field(default=None, description="실행자 조건({actor})이 있는 규칙의 실행자 직원 ID")
    expect: Literal["ok", "violation", "approval", "due"]


class RuleCheck(Strict):
    applies_to: str = Field(description="규칙을 적용할 개념 ID (sem 뷰). YAML에서 on은 참·거짓으로 읽혀 쓰지 않는다")
    basis: str | None = Field(default=None, pattern=SQL_NAME,
                              description="규정 버전을 고를 날짜 열. 비우면 기준일(as_of)로 고른다")
    when: str | None = Field(default=None, description="규칙이 적용되는 행의 조건 (SQL)")
    require: str | None = Field(default=None, description="지켜야 하는 조건 (SQL). 거짓이면 결과(outcome)가 된다")
    outcome: Literal["violation", "approval", "due"] = Field(
        default="violation", description="violation 위반, approval 승인 필요(위반 아님), due 조치 대상")
    message: str
    detail: str | None = Field(default=None, description="결과마다 함께 보여 줄 값 (SQL 식)")
    examples: list[Example] = Field(default_factory=list)

    @model_validator(mode="after")
    def needs_condition(self):
        if self.outcome == "approval" and self.require:
            raise ValueError(f"{self.applies_to}: 승인 필요(approval)는 when만 적습니다")
        if self.outcome != "approval" and not self.require:
            raise ValueError(f"{self.applies_to}: require가 있어야 합니다")
        return self


class Rule(Strict):
    id: str = Field(pattern=RULE_ID)
    name: str
    statement: str = Field(min_length=10, description="규정 문장")
    kind: Literal["approval", "constraint", "permission", "threshold", "identity"]
    synonyms: list[str] = Field(default_factory=list)
    exception_of: str | None = Field(default=None, pattern=RULE_ID,
                                     description="이 규칙이 예외로 대신하는 규칙. 그 규칙의 when에 해당하는 행에만 적용된다")
    versions: list[RuleVersion] = Field(min_length=1)
    checks: list[RuleCheck] = Field(min_length=1)

    @model_validator(mode="after")
    def params_are_defined(self):
        _check_versions(self.id, self.versions)
        for chk in self.checks:
            used = set(re.findall(r"\{(\w+)(?::[^}]*)?\}", f"{chk.when or ''} {chk.require or ''} {chk.message}")) - {"as_of", "actor"}
            for v in self.versions:
                if used - set(v.params):
                    raise ValueError(f"{self.id} 버전 {v.version}: 값이 없는 {sorted(used - set(v.params))}")
        return self


# ---------- MVO-5 행동 (32장) ----------

class ActionParam(Strict):
    name: str = Field(pattern=SQL_NAME, description="입력 이름. 만들 개념 뷰의 열 이름과 같다")
    concept: str | None = Field(default=None, description="값이 이 개념의 키여야 한다 (예: Asset이면 있는 자산번호)")
    type: Literal["text", "integer"] | None = Field(default=None, description="concept가 없을 때의 값 형식")
    min: int | None = Field(default=None, description="integer의 최솟값")
    description: str = Field(min_length=5, description="에이전트에게 보여 줄 입력 설명")
    required: bool = Field(default=True, description="반드시 주어야 하는 입력인가 (35장)")
    apply: Literal["replace", "append"] = Field(
        default="replace", description="바꾸는 행동에서 기존 값을 바꿀지(replace), 뒤에 덧붙일지(append) (35장)")

    @model_validator(mode="after")
    def concept_or_type(self):
        if bool(self.concept) == bool(self.type):
            raise ValueError(f"{self.name}: concept와 type 중 하나만 적습니다")
        return self


class Precondition(Strict):
    """바꾸는 행동의 전제 조건. 바꾸기 전 기록(t)이 만족해야 한다. 상태 전이처럼 행동 자체의 조건만 적는다 (35장)."""
    condition: str = Field(description="바꾸기 전 기록의 조건 (SQL, 대상 행은 t)")
    message: str = Field(min_length=5, description="만족하지 않을 때 돌려줄 이유")


class Action(Strict):
    """상태를 바꾸는 행동. 실행 도구가 기록하기 직전에 규칙을 판정하고, block 규칙에 걸리면 기록하지 않는다.
    만드는 행동(creates)은 32장, 있는 기록을 바꾸는 행동(updates)은 35장."""
    id: str = Field(pattern=r"^[A-Z][A-Za-z0-9]+$", description="행동 ID. 영문 PascalCase. 도구 이름은 snake_case로 바꾼 것")
    name: str
    statement: str = Field(min_length=10, description="무엇을 하는 행동인가")
    synonyms: list[str] = Field(default_factory=list)
    creates: str | None = Field(default=None, description="새 기록을 만드는 개념 ID. 원천 테이블이 있는 매핑이어야 한다")
    updates: str | None = Field(default=None, description="있는 기록을 바꾸는 개념 ID. 입력 key가 그 기록을 가리킨다 (35장)")
    key: str | None = Field(default=None, pattern=SQL_NAME, description="바꿀 기록의 키를 받는 입력 이름 (updates일 때)")
    parameters: list[ActionParam] = Field(min_length=1, description="에이전트(사람)가 주는 입력")
    set: dict[str, str] = Field(default_factory=dict,
                                description="실행 환경이 채우는 값. $actor는 실행자, $now는 실행 시각. 에이전트가 바꿀 수 없다")
    requires: list[Precondition] = Field(default_factory=list, description="바꾸기 전 기록의 전제 조건 (updates일 때)")
    block: list[str] = Field(default_factory=list, description="위반이면 기록하지 않는 규칙 ID")
    notify: list[str] = Field(default_factory=list, description="기록하고 결과(승인 필요 등)를 알리는 규칙 ID")
    skip: dict[str, str] = Field(default_factory=dict,
                                 description="대상 개념에 적용되지만 이 행동에서는 판정하지 않는 규칙 ID → 이유 (35장)")
    source: str

    @model_validator(mode="after")
    def creates_or_updates(self):
        if bool(self.creates) == bool(self.updates):
            raise ValueError(f"{self.id}: creates와 updates 중 하나만 적습니다")
        if self.updates and not self.key:
            raise ValueError(f"{self.id}: updates에는 바꿀 기록의 키 입력(key)이 있어야 합니다")
        if self.creates and (self.key or self.requires):
            raise ValueError(f"{self.id}: key와 requires는 updates에만 씁니다")
        return self

    @property
    def target(self) -> str:
        return self.creates or self.updates


class State(Strict):
    id: str = Field(pattern=r"^[A-Z][A-Z_]*$", description="상태 값 (상태 열에 들어가는 값)")
    name: str
    final: bool = Field(default=False, description="끝 상태. 여기서 나가는 전이가 없다")
    note: str | None = None


class Transition(Strict):
    """상태 전이 하나. 행동(action)이 바꾸거나, 이 온톨로지 밖의 시스템(external)이 바꾼다 (36장)."""
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)
    action: str | None = Field(default=None, description="이 전이를 일으키는 행동 ID")
    external: str | None = Field(default=None, description="행동이 아니라 바깥 시스템이 바꾸는 전이의 설명")
    from_: list[str] = Field(default_factory=list, alias="from", description="전이 전 상태. 비우면 새 기록")
    to: str | None = Field(default=None, description="전이 뒤 상태. 비우면 상태를 바꾸지 않는 행동")

    @model_validator(mode="after")
    def action_or_external(self):
        if bool(self.action) == bool(self.external):
            raise ValueError("전이에는 action과 external 중 하나만 적습니다")
        return self


class Task(Strict):
    """알리는 규칙이 걸리면 만드는 할 일 (부수 효과, 36장). 담당자는 SQL로 정한다."""
    id: str = Field(pattern=r"^[A-Z][A-Za-z0-9]+$")
    name: str
    when_rule: str = Field(description="행동 결과에 이 알리는 규칙이 나오면 할 일을 만든다")
    assignee: str = Field(description="담당자 직원 ID를 돌려주는 SQL. 대상 기록은 t")
    closed_by: list[str] = Field(min_length=1, description="이 할 일을 닫는 행동 ID")


class Workflow(Strict):
    """한 개념의 상태 전이 정의 (36장). 행동의 상태 조건(requires)과 set의 상태 값은 이 정의와 맞아야 한다."""
    id: str = Field(pattern=r"^[A-Z][A-Za-z0-9]+$")
    name: str
    statement: str = Field(min_length=10)
    concept: str
    state: str = Field(pattern=SQL_NAME, description="상태 열 이름 (sem 뷰)")
    states: list[State] = Field(min_length=2)
    transitions: list[Transition] = Field(min_length=1)
    tasks: list[Task] = Field(default_factory=list)
    source: str


class MetricFile(Strict):
    owner: str
    metrics: list[Metric]


class RuleFile(Strict):
    owner: str
    rules: list[Rule]


class ActionFile(Strict):
    owner: str
    actions: list[Action]


class WorkflowFile(Strict):
    owner: str
    workflows: list[Workflow]


class MappingFile(Strict):
    owner: str
    code_maps: list[CodeMap] = Field(default_factory=list)
    concepts: list[ConceptMapping] = Field(default_factory=list)
    relationships: list[RelationshipMapping] = Field(default_factory=list)


class ConceptFile(Strict):
    owner: str = Field(description="이 파일을 관리하는 부서")
    concepts: list[Concept]


class RelationshipFile(Strict):
    owner: str
    relationships: list[Relationship]


class Manifest(Strict):
    name: str
    version: str = Field(pattern=VERSION_PATTERN)
    description: str


class Ontology(Strict):
    """파일 여러 개를 합친 전체 정의. 파일 하나만 봐서는 알 수 없는 검사(참조, 중복)를 여기서 한다."""
    manifest: Manifest
    concepts: dict[str, Concept]
    relationships: dict[str, Relationship]
    owners: dict[str, str] = Field(description="정의 ID → 소유 부서")
    code_maps: dict[str, CodeMap] = Field(default_factory=dict)
    concept_maps: dict[str, ConceptMapping] = Field(default_factory=dict)
    relationship_maps: dict[str, RelationshipMapping] = Field(default_factory=dict)
    metrics: dict[str, Metric] = Field(default_factory=dict)
    rules: dict[str, Rule] = Field(default_factory=dict)
    actions: dict[str, Action] = Field(default_factory=dict)
    workflows: dict[str, Workflow] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_references(self):
        errors = []
        ids = set(self.concepts)
        for c in self.concepts.values():
            if c.parent and c.parent not in ids:
                errors.append(f"개념 {c.id}: 상위 개념 {c.parent}이(가) 없습니다")
            for d in c.not_to_confuse:
                if d.concept not in ids:
                    errors.append(f"개념 {c.id}: 비교 대상 {d.concept}이(가) 없습니다")
        for r in self.relationships.values():
            for end in (r.source, r.target):
                if end not in ids:
                    errors.append(f"관계 {r.id}: 개념 {end}이(가) 없습니다")
        # 같은 이름이 두 개념을 가리키면 조회 도구가 어느 쪽을 줄지 정할 수 없다
        seen: dict[str, str] = {}
        for c in self.concepts.values():
            for label in [c.name, *c.synonyms]:
                key = normalize(label)
                if key in seen and seen[key] != c.id:
                    errors.append(f"이름 '{label}'이(가) {seen[key]}와 {c.id}에 함께 쓰였습니다")
                seen[key] = c.id
        # 상위 개념 순환 (A → B → A)
        for c in self.concepts.values():
            chain, cur = [c.id], c.parent
            while cur:
                if cur in chain:
                    errors.append(f"상위 개념 순환: {' → '.join(chain + [cur])}")
                    break
                chain.append(cur)
                cur = self.concepts[cur].parent if cur in self.concepts else None
        errors += self._check_mappings()
        errors += self._check_metrics_and_rules()
        errors += self._check_actions()
        errors += self._check_workflows()
        if errors:
            raise ValueError("\n".join(errors))
        return self

    def _check_mappings(self) -> list[str]:
        errors = []
        for m in self.concept_maps.values():
            c = self.concepts.get(m.concept)
            if not c:
                errors.append(f"매핑: 개념 {m.concept}이(가) 없습니다")
            elif not m.table and c.parent not in self.concept_maps:
                errors.append(f"매핑 {m.concept}: 테이블이 없는데 상위 개념 {c.parent}의 매핑도 없습니다")
        for m in self.relationship_maps.values():
            r = self.relationships.get(m.relationship)
            if not r:
                errors.append(f"매핑: 관계 {m.relationship}이(가) 없습니다")
                continue
            for end in (r.source, r.target):
                if end not in self.concept_maps:
                    errors.append(f"매핑 {r.id}: 개념 {end}의 매핑이 없습니다")
            # N:1·1:1은 출발 개체마다 값이 하나라 열로 붙이고, 1:N·N:M은 짝 목록이라 뷰로 둔다
            single = r.cardinality in ("N:1", "1:1")
            if single and not m.column:
                errors.append(f"매핑 {r.id}: {r.cardinality} 관계는 column이 필요합니다")
            if not single and m.column:
                errors.append(f"매핑 {r.id}: {r.cardinality} 관계는 column 없이 별도 뷰로 둡니다")
            if m.fk and r.source in self.concept_maps and not self.base_table(r.source):
                errors.append(f"매핑 {r.id}: fk를 찾을 원천 테이블이 없습니다")
        return errors

    def _check_metrics_and_rules(self) -> list[str]:
        errors = []
        for m in self.metrics.values():
            if m.concept and m.concept not in self.concepts:
                errors.append(f"지표 {m.id}: 개념 {m.concept}이(가) 없습니다")
            if m.ranking and m.ranking.by not in m.dimensions:
                errors.append(f"지표 {m.id}: 순위 차원 {m.ranking.by}이(가) 없습니다")
            if m.ranking and m.ranking.rule in self.rules:
                errors.append(f"지표 {m.id}: 순위 규칙 {m.ranking.rule}은 규칙 파일이 아니라 지표에 둡니다")
            for v in m.versions:
                if v.over not in self.concept_maps:
                    errors.append(f"지표 {m.id} {v.version}: 집계 개념 {v.over}의 매핑이 없습니다")
                    continue
                for dim, path in m.dimensions.items():
                    errors += [f"지표 {m.id} 차원 {dim}: {e}" for e in self._path_errors(v.over, path)]
            for rc in m.reconcile:
                if rc.by not in m.dimensions:
                    errors.append(f"지표 {m.id}: 대조 '{rc.name}'의 차원 {rc.by}이(가) 없습니다")
        for r in self.rules.values():
            if r.exception_of and r.exception_of not in self.rules:
                errors.append(f"규칙 {r.id}: 예외 대상 {r.exception_of}이(가) 없습니다")
            for chk in r.checks:
                if chk.applies_to not in self.concept_maps:
                    errors.append(f"규칙 {r.id}: 개념 {chk.applies_to}의 매핑이 없습니다")
                if r.exception_of in self.rules:
                    main = [x.applies_to for x in self.rules[r.exception_of].checks]
                    if not any(self.is_a(chk.applies_to, x) for x in main):
                        errors.append(f"규칙 {r.id}: {chk.applies_to}은(는) 예외 대상 {r.exception_of}의 적용 개념 {main}에 속하지 않습니다")
        return errors

    def writable(self, cid: str) -> dict[str, str]:
        """개념 뷰의 열 → 원천 테이블의 열. 원천 테이블에 바로 있는 열만 쓸 수 있다 (키는 실행 도구가 만든다)."""
        m = self.concept_maps.get(cid)
        if not m or not m.table:
            return {}
        cols = {c: m.source_column(c) for c in m.columns}
        for rid, r in self.relationships.items():
            rm = self.relationship_maps.get(rid)
            if r.source == cid and rm and rm.column and rm.fk:
                cols[rm.column] = rm.fk
        return cols

    def _check_actions(self) -> list[str]:
        errors = []
        for a in self.actions.values():
            cols = self.writable(a.target)
            if not cols:
                errors.append(f"행동 {a.id}: {a.target}은(는) 원천 테이블이 있는 매핑이 아니라 기록할 수 없습니다")
                continue
            params = {p.name: p for p in a.parameters}
            if a.updates:
                kp = params.get(a.key)
                if not kp or kp.concept != a.updates or not kp.required:
                    errors.append(f"행동 {a.id}: 키 입력 {a.key}은(는) {a.updates}를 가리키는 필수 입력이어야 합니다")
            given = [n for n in params if n != a.key] + list(a.set)
            for name in given:
                if name not in cols:
                    errors.append(f"행동 {a.id}: {name}은(는) {a.target}에 쓸 수 있는 열이 아닙니다 {sorted(cols)}")
            if len(given) != len(set(given)):
                errors.append(f"행동 {a.id}: 입력과 set에 같은 열이 두 번 있습니다")
            for p in a.parameters:
                if p.apply == "append" and (a.creates or p.type != "text"):
                    errors.append(f"행동 {a.id}: 입력 {p.name}의 append는 바꾸는 행동의 text 입력에만 씁니다")
                if a.creates and not p.required:
                    errors.append(f"행동 {a.id}: 만드는 행동의 입력 {p.name}은(는) 선택 입력일 수 없습니다")
            if a.creates:
                for rid, r in self.relationships.items():  # 반드시 있어야 하는 관계(required)의 열은 채워야 한다
                    rm = self.relationship_maps.get(rid)
                    if r.source == a.creates and rm and rm.required and rm.column not in given:
                        errors.append(f"행동 {a.id}: 필수 관계 {rid}의 열 {rm.column}을(를) 채우지 않습니다")
            for p in a.parameters:
                if p.concept and p.concept not in self.concept_maps:
                    errors.append(f"행동 {a.id}: 입력 {p.name}의 개념 {p.concept}에 매핑이 없습니다")
            for v in a.set.values():
                if v.startswith("$") and v not in ("$actor", "$now"):
                    errors.append(f"행동 {a.id}: 알 수 없는 값 {v} ($actor, $now만 쓸 수 있다)")
            # 이 개념에 걸린 규칙은 모두 block, notify, skip(이유와 함께) 중 하나에 있어야 한다.
            # 규칙을 새로 만들고 행동에 연결하지 않으면 여기서 멈춘다.
            applies = {r.id: [c.outcome for c in r.checks
                              if self.is_a(a.target, c.applies_to) or self.is_a(c.applies_to, a.target)]
                       for r in self.rules.values()}
            applies = {k: v for k, v in applies.items() if v}
            listed = a.block + a.notify + list(a.skip)
            for rid in listed:
                if rid not in self.rules:
                    errors.append(f"행동 {a.id}: 규칙 {rid}이(가) 없습니다")
                elif rid not in applies:
                    errors.append(f"행동 {a.id}: 규칙 {rid}은(는) {a.target}에 적용되지 않습니다")
            for rid in {x for x in listed if listed.count(x) > 1}:
                errors.append(f"행동 {a.id}: 규칙 {rid}이(가) block, notify, skip 중 두 곳 이상에 있습니다")
            for rid, outcomes in applies.items():
                if rid not in listed:
                    errors.append(f"행동 {a.id}: 규칙 {rid}이(가) {a.target}에 적용되는데 block·notify·skip 어디에도 없습니다")
                elif rid in a.block and "violation" not in outcomes:
                    errors.append(f"행동 {a.id}: 규칙 {rid}은(는) 위반을 내지 않아 block에 둘 수 없습니다")
            for rid, why in a.skip.items():
                if len(why.strip()) < 5:
                    errors.append(f"행동 {a.id}: 규칙 {rid}을(를) 판정하지 않는 이유를 적어야 합니다")
        return errors

    def workflow_of(self, action_id: str) -> tuple[Workflow, Transition] | None:
        for w in self.workflows.values():
            for t in w.transitions:
                if t.action == action_id:
                    return w, t
        return None

    def _check_workflows(self) -> list[str]:
        errors = []
        for w in self.workflows.values():
            if w.concept not in self.concepts:
                errors.append(f"흐름 {w.id}: 개념 {w.concept}이(가) 없습니다")
                continue
            if w.state not in self.writable(w.concept):
                errors.append(f"흐름 {w.id}: 상태 열 {w.state}은(는) {w.concept}에 쓸 수 있는 열이 아닙니다")
            states = {s.id: s for s in w.states}
            if len(states) != len(w.states):
                errors.append(f"흐름 {w.id}: 같은 상태가 두 번 있습니다")
            seen = []
            for t in w.transitions:
                label = t.action or t.external
                for x in [*t.from_, *([t.to] if t.to else [])]:
                    if x not in states:
                        errors.append(f"흐름 {w.id}: {label}의 상태 {x}이(가) states에 없습니다")
                for x in t.from_:
                    if x in states and states[x].final:
                        errors.append(f"흐름 {w.id}: 끝 상태 {x}에서 나가는 전이 {label}이(가) 있습니다")
                if not t.action:
                    continue
                a = self.actions.get(t.action)
                if not a:
                    errors.append(f"흐름 {w.id}: 행동 {t.action}이(가) 없습니다")
                    continue
                seen.append(a.id)
                if a.target != w.concept:
                    errors.append(f"흐름 {w.id}: 행동 {a.id}의 대상 {a.target}이(가) {w.concept}가 아닙니다")
                if a.set.get(w.state) != t.to:
                    errors.append(f"흐름 {w.id}: 행동 {a.id}의 set.{w.state}({a.set.get(w.state)})이(가) 전이 뒤 상태 {t.to}와 다릅니다")
                if a.creates and t.from_:
                    errors.append(f"흐름 {w.id}: 만드는 행동 {a.id}에는 전이 전 상태가 없어야 합니다")
                if a.updates:
                    # 행동의 상태 조건이 전이 전 상태와 같은지 본다. t.status = 'X' 또는 t.status IN ('X', 'Y')
                    pat = re.compile(rf"^\s*t\.{w.state}\s*(?:=\s*'([A-Z_]+)'|IN\s*\(([^)]*)\))\s*$", re.I)
                    found = None
                    for r in a.requires:
                        m = pat.match(r.condition)
                        if m:
                            found = {m.group(1)} if m.group(1) else set(re.findall(r"'([A-Z_]+)'", m.group(2)))
                    if found != set(t.from_):
                        errors.append(f"흐름 {w.id}: 행동 {a.id}의 상태 조건 {sorted(found or [])}이(가) "
                                      f"전이 전 상태 {sorted(t.from_)}와 다릅니다")
                # 행동별 실행 권한: 상태를 바꾸는 행동마다 권한 규칙(permission)이 block에 하나 이상 있어야 한다
                if not any(self.rules[r].kind == "permission" for r in a.block if r in self.rules):
                    errors.append(f"흐름 {w.id}: 행동 {a.id}의 block에 권한 규칙(permission)이 없습니다")
            for a in self.actions.values():
                if a.target == w.concept and a.id not in seen:
                    errors.append(f"흐름 {w.id}: {w.concept}을(를) 바꾸는 행동 {a.id}이(가) 전이에 없습니다")
            for x in {x for x in seen if seen.count(x) > 1}:
                errors.append(f"흐름 {w.id}: 행동 {x}이(가) 전이에 두 번 있습니다")
            for k in w.tasks:
                if not any(k.when_rule in self.actions[x].notify for x in seen):
                    errors.append(f"흐름 {w.id}: 할 일 {k.id}의 규칙 {k.when_rule}을(를) 알리는 행동이 없습니다")
                for x in k.closed_by:
                    if x not in seen:
                        errors.append(f"흐름 {w.id}: 할 일 {k.id}을(를) 닫는 행동 {x}이(가) 전이에 없습니다")
        return errors

    def _path_errors(self, start: str, path: list[str]) -> list[str]:
        """관계 경로가 start 개념에서 N:1 관계로 이어지는지 본다."""
        errors, cur = [], start
        for rid in path:
            r, m = self.relationships.get(rid), self.relationship_maps.get(rid)
            if not r or not m:
                return [f"관계 {rid}의 정의나 매핑이 없습니다"]
            if not m.column:
                errors.append(f"관계 {rid}는 N:1·1:1이 아니라 경로에 쓸 수 없습니다")
            if not self.is_a(cur, r.source):
                errors.append(f"관계 {rid}는 {r.source}에서 출발하는데 경로의 현재 개념은 {cur}입니다")
            cur = r.target
        return errors

    def is_a(self, cid: str, ancestor: str) -> bool:
        while cid:
            if cid == ancestor:
                return True
            cid = self.concepts[cid].parent if cid in self.concepts else None
        return False

    def base_table(self, cid: str) -> ConceptMapping | None:
        """개념의 원천 테이블 매핑. 하위 개념은 상위 개념을 따라 올라간다."""
        while cid in self.concept_maps:
            m = self.concept_maps[cid]
            if m.table:
                return m
            c = self.concepts.get(cid)
            cid = c.parent if c else None
        return None


def normalize(text: str) -> str:
    return "".join(text.lower().split())
