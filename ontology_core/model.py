"""경량 Ontology Core의 데이터 모델 (29장).

YAML 정의 파일의 형식을 Pydantic으로 정한다. 같은 모델에서 JSON Schema를 만들어 편집기 검증에 쓴다
(schema/*.schema.json, python -m ontology_core.validate --export-schema).

    MVO-1 개념(Concept)        concepts/*.yaml
    MVO-2 관계(Relationship)   relationships/*.yaml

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
        if errors:
            raise ValueError("\n".join(errors))
        return self


def normalize(text: str) -> str:
    return "".join(text.lower().split())
