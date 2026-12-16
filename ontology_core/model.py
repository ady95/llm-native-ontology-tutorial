"""경량 Ontology Core의 데이터 모델 (29장).

YAML 정의 파일의 형식을 Pydantic으로 정한다. 같은 모델에서 JSON Schema를 만들어 편집기 검증에 쓴다
(schema/*.schema.json, python -m ontology_core.validate --export-schema).

    MVO-1 개념(Concept)        concepts/*.yaml
    MVO-2 관계(Relationship)   relationships/*.yaml
    MVO-3 매핑(Mapping)        mappings/*.yaml  개념·관계를 테이블·컬럼에 연결 (30장)

파일 하나는 소유 부서 하나가 관리한다(owner). 리뷰 요청은 owner에게 간다.
"""
from __future__ import annotations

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
    filter: str | None = Field(default=None, description="개체가 되는 행의 조건 (SQL)")
    source: str

    @model_validator(mode="after")
    def table_needs_key(self):
        if self.table and not self.key:
            raise ValueError(f"{self.concept}: table이 있으면 key도 있어야 합니다")
        if not self.table and not self.filter:
            raise ValueError(f"{self.concept}: table이 없으면 상위 개념을 거를 filter가 있어야 합니다")
        return self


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
