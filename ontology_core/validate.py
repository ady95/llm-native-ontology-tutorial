"""정의 파일을 검증하고 요약을 출력한다. JSON Schema를 다시 만들 때도 쓴다.

    python -m ontology_core.validate                  # 검증 + 요약. 오류가 있으면 종료 코드 1
    python -m ontology_core.validate --export-schema  # schema/*.schema.json 다시 생성
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from ontology_core.loader import CORE, OntologyError, load
from ontology_core.model import ActionFile, ConceptFile, MappingFile, MetricFile, RelationshipFile, RuleFile, WorkflowFile

SCHEMAS = {"concepts.schema.json": ConceptFile, "relationships.schema.json": RelationshipFile,
           "mappings.schema.json": MappingFile, "metrics.schema.json": MetricFile, "rules.schema.json": RuleFile,
           "actions.schema.json": ActionFile, "workflows.schema.json": WorkflowFile}


def schema_text(model) -> str:
    return json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export-schema", action="store_true")
    args = ap.parse_args()
    if args.export_schema:
        for name, model in SCHEMAS.items():
            (CORE / "schema" / name).write_text(schema_text(model), encoding="utf-8", newline="\n")
            print(f"생성: ontology_core/schema/{name}")
        return 0
    try:
        onto = load(level=5)
    except OntologyError as e:
        print(f"검증 실패\n{e}")
        return 1
    print(f"{onto.manifest.name} v{onto.manifest.version}: 개념 {len(onto.concepts)}개, 관계 {len(onto.relationships)}개")
    defs = [o for k, o in onto.owners.items() if k in onto.concepts or k in onto.relationships]
    for owner, n in sorted(Counter(defs).items()):
        print(f"  {owner}: {n}개")
    print(f"  동의어 {sum(len(c.synonyms) for c in onto.concepts.values())}개, "
          f"하위 개념 {sum(c.parent is not None for c in onto.concepts.values())}개, "
          f"구분 설명 {sum(len(c.not_to_confuse) for c in onto.concepts.values())}개")
    print(f"  매핑: 개념 {len(onto.concept_maps)}개, 관계 {len(onto.relationship_maps)}개, "
          f"코드 대응표 {len(onto.code_maps)}개 (매핑 없는 개념 {len(onto.concepts) - len(onto.concept_maps)}개)")
    print(f"  지표 {len(onto.metrics)}개(버전 {sum(len(m.versions) for m in onto.metrics.values())}개, "
          f"보고서 대조 {sum(len(m.reconcile) for m in onto.metrics.values())}건), "
          f"규칙 {len(onto.rules)}개(버전 {sum(len(r.versions) for r in onto.rules.values())}개, "
          f"경계값 예제 {sum(len(c.examples) for r in onto.rules.values() for c in r.checks)}개)")
    print(f"  행동 {len(onto.actions)}개(막는 규칙 {sum(len(a.block) for a in onto.actions.values())}개, "
          f"알리는 규칙 {sum(len(a.notify) for a in onto.actions.values())}개)")
    for w in onto.workflows.values():
        print(f"  흐름 {w.id}: 상태 {len(w.states)}개, 전이 {len(w.transitions)}개"
              f"(행동 {sum(1 for t in w.transitions if t.action)}개), 할 일 {len(w.tasks)}개")
    stale = [n for n, m in SCHEMAS.items() if (CORE / "schema" / n).read_text(encoding="utf-8") != schema_text(m)]
    if stale:
        print(f"JSON Schema가 모델과 다릅니다: {stale} (--export-schema로 다시 만드세요)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
