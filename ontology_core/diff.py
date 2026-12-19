"""두 시점의 정의를 비교해 변경을 MAJOR·MINOR·PATCH로 분류하고, 버전 올림이 충분한지 검사한다.

    python -m ontology_core.diff mvo-v0.1.0             # 그 커밋·태그와 작업 트리 비교
    python -m ontology_core.diff mvo-v0.1.0 mvo-v0.2.0  # 두 커밋 비교

분류 기준 (정의를 쓰는 도구·에이전트·질의가 깨지는가)
    MAJOR  개념·관계 삭제, 상위 개념 변경, 관계의 출발·도착·개수 변경
    MINOR  개념·관계 추가, 대표 이름 변경, 동의어 삭제, 폐기 예고(deprecated)
    PATCH  정의·근거·구분 설명 수정, 동의어 추가

매핑(30장)은 sem 뷰를 조회하는 쪽이 깨지는지로 본다
    MAJOR  매핑 삭제, 뷰의 키·열 이름 변경, 내보내는 열 삭제
    MINOR  매핑 추가, 열 추가, 행 조건(filter)·원천·SQL·코드 대응 변경 (같은 질의의 결과가 달라진다)
    PATCH  규칙 설명·근거 수정, 필수 여부·대조 출처 변경 (검사만 달라진다)

지표·규칙(31장)은 이미 낸 결과(지난 기간의 지표 값, 지난 기록의 판정)가 바뀌는지로 본다
    MAJOR  지표·규칙·규정 버전 삭제, 기존 규정 버전의 유효 기간·산식·값(params) 변경, 기간 열·단위·순위 기준 변경,
           판정 조건(when·require)·버전 선택 열·결과 종류·예외 관계 변경, 차원 삭제
    MINOR  지표·규칙·규정 버전·판정 대상 추가, 현재 버전의 종료일 지정(규정 개정은 새 버전을 더하고 현재 버전을 닫는다),
           차원 추가, 대표 이름 변경
    PATCH  정의·근거·메시지·예제·보고서 대조 수정, 동의어 추가

행동(32장)은 행동을 부르는 도구가 깨지거나 같은 입력의 실행 결과(기록할지 막을지)가 바뀌는지로 본다
    MAJOR  행동 삭제, 만드는 개념·입력·실행자가 채우는 값(set) 변경, 막는 규칙(block) 추가·삭제
    MINOR  행동 추가, 알리는 규칙(notify) 변경, 대표 이름 변경
    PATCH  설명·근거 수정, 동의어 추가

바꾸는 행동(35장)의 바꾸는 개념·키 입력·상태 조건(requires) 변경은 MAJOR, 판정하지 않는 규칙(skip) 변경은 PATCH다.

흐름(36장)은 같은 행동이 지금 상태에서 허용되는지가 바뀌는지로 본다
    MAJOR  흐름 삭제, 개념·상태 열·상태 목록·전이 변경
    MINOR  흐름 추가, 할 일(tasks) 변경, 대표 이름 변경
    PATCH  설명·근거 수정

필요한 수준보다 버전을 적게 올렸으면 종료 코드 1을 돌려준다. 리뷰 전에 CI에서 돌리는 용도다.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict

from ontology_core.loader import action_key, load, map_key, metric_key, rule_key, workflow_key
from ontology_core.model import Ontology

RANK = {"PATCH": 1, "MINOR": 2, "MAJOR": 3}


def _compare(kind: str, old: dict, new: dict, rules: dict) -> list[tuple[str, str, str]]:
    out = []
    for key in sorted(old.keys() - new.keys()):
        out.append(("MAJOR", key, f"{kind} 삭제"))
    for key in sorted(new.keys() - old.keys()):
        out.append(("MINOR", key, f"{kind} 추가"))
    for key in sorted(old.keys() & new.keys()):
        a, b = old[key], new[key]
        for field, level in rules.items():
            va, vb = getattr(a, field), getattr(b, field)
            if va == vb:
                continue
            if field == "synonyms":
                gone, added = set(va) - set(vb), set(vb) - set(va)
                if gone:
                    out.append(("MINOR", key, f"동의어 삭제 {sorted(gone)}"))
                if added:
                    out.append(("PATCH", key, f"동의어 추가 {sorted(added)}"))
            elif field == "columns":
                gone, added = set(va) - set(vb), set(vb) - set(va)
                if gone:
                    out.append(("MAJOR", key, f"열 삭제 {sorted(gone)}"))
                if added:
                    out.append(("MINOR", key, f"열 추가 {sorted(added)}"))
            elif field == "dimensions":
                for dim in sorted(va.keys() - vb.keys()):
                    out.append(("MAJOR", key, f"차원 삭제 {dim}"))
                for dim in sorted(vb.keys() - va.keys()):
                    out.append(("MINOR", key, f"차원 추가 {dim}"))
                for dim in sorted(va.keys() & vb.keys()):
                    if va[dim] != vb[dim]:
                        out.append(("MAJOR", key, f"차원 {dim} 경로 변경"))
            elif field == "effective_to" and va is None:
                out.append(("MINOR", key, f"유효 종료일 지정 {vb} (개정: 그날 이후 기록부터 새 버전으로 판정)"))
            elif field == "status":
                out.append(("MINOR", key, f"상태 {va} → {vb}"))
            elif level == "PATCH":
                out.append((level, key, f"{field} 수정"))
            else:
                out.append((level, key, f"{field}: {va} → {vb}"))
    return out


# 필드별 분류표. 표에 없는 필드는 비교하지 않으므로, 모델에 필드를 더하면 여기에도 넣어야 한다.
# coverage()와 tests/test_ontology_core.py가 빠진 필드를 찾는다 (40장: 39장에 더한 rename이 빠져 있었다).
concept_rules = {"parent": "MAJOR", "name": "MINOR", "synonyms": None, "status": None,
                 "definition": "PATCH", "not_to_confuse": "PATCH", "source": "PATCH"}
rel_rules = {"source": "MAJOR", "target": "MAJOR", "cardinality": "MAJOR", "status": None,
             "name": "PATCH", "definition": "PATCH", "inverse": "PATCH"}
cmap_rules = {"table": "MINOR", "key": "MAJOR", "label": "MINOR", "columns": None, "filter": "MINOR",
              "rename": "MINOR", "source": "PATCH"}
rmap_rules = {"column": "MAJOR", "fk": "MINOR", "sql": "MINOR", "rule": "PATCH", "required": "PATCH", "evidence": "PATCH",
              "source": "PATCH"}
metric_rules = {"unit": "MAJOR", "period": "MAJOR", "ranking": "MAJOR", "dimensions": None, "name": "MINOR",
                "synonyms": None, "concept": "PATCH", "definition": "PATCH", "period_basis": "PATCH", "reconcile": "PATCH"}
mver_rules = {"effective_from": "MAJOR", "effective_to": "MAJOR", "over": "MAJOR", "where": "MAJOR",
              "numerator": "MAJOR", "denominator": "MAJOR", "rule": "PATCH", "source": "PATCH"}
rule_rules = {"exception_of": "MAJOR", "name": "MINOR", "synonyms": None, "kind": "PATCH", "statement": "PATCH"}
rver_rules = {"effective_from": "MAJOR", "effective_to": "MAJOR", "params": "MAJOR", "rule": "PATCH", "source": "PATCH"}
check_rules = {"basis": "MAJOR", "when": "MAJOR", "require": "MAJOR", "outcome": "MAJOR",
               "message": "PATCH", "detail": "PATCH", "examples": "PATCH"}
action_rules = {"creates": "MAJOR", "updates": "MAJOR", "key": "MAJOR", "parameters": "MAJOR", "set": "MAJOR",
                "requires": "MAJOR", "block": "MAJOR", "notify": "MINOR", "skip": "PATCH",
                "name": "MINOR", "synonyms": None, "statement": "PATCH", "source": "PATCH"}
flow_rules = {"concept": "MAJOR", "state": "MAJOR", "states": "MAJOR", "transitions": "MAJOR", "tasks": "MINOR",
              "name": "MINOR", "statement": "PATCH", "source": "PATCH"}
code_rules = {"pairs": "MINOR", "name": "PATCH", "from_system": "PATCH", "to_system": "PATCH", "source": "PATCH"}

# 비교에 쓰지 않는 필드: 키(비교할 짝을 고르는 이름)와 따로 비교하는 하위 목록
NOT_COMPARED = {"id", "concept", "relationship", "version", "applies_to", "versions", "checks"}


def diff(old: Ontology, new: Ontology) -> list[tuple[str, str, str]]:
    return (_compare("개념", old.concepts, new.concepts, concept_rules)
            + _compare("관계", old.relationships, new.relationships, rel_rules)
            + _compare("개념 매핑", _m(old.concept_maps), _m(new.concept_maps), cmap_rules)
            + _compare("관계 매핑", _m(old.relationship_maps), _m(new.relationship_maps), rmap_rules)
            + _compare("코드 대응표", _m(old.code_maps), _m(new.code_maps), code_rules)
            + _compare("지표", _k(old.metrics, metric_key), _k(new.metrics, metric_key), metric_rules)
            + _compare("지표 버전", _versions(old.metrics, metric_key), _versions(new.metrics, metric_key), mver_rules)
            + _compare("규칙", _k(old.rules, rule_key), _k(new.rules, rule_key), rule_rules)
            + _compare("규칙 버전", _versions(old.rules, rule_key), _versions(new.rules, rule_key), rver_rules)
            + _compare("판정 대상", _checks(old.rules), _checks(new.rules), check_rules)
            + _compare("행동", _k(old.actions, action_key), _k(new.actions, action_key), action_rules)
            + _compare("흐름", _k(old.workflows, workflow_key), _k(new.workflows, workflow_key), flow_rules))


def coverage() -> list[str]:
    """분류표에 없는 모델 필드. 비어 있어야 한다. 있으면 그 필드의 변경은 diff에 나타나지 않는다."""
    from ontology_core import model as M
    tables = {M.Concept: concept_rules, M.Relationship: rel_rules, M.ConceptMapping: cmap_rules,
              M.RelationshipMapping: rmap_rules, M.CodeMap: code_rules, M.Metric: metric_rules,
              M.MetricVersion: mver_rules, M.Rule: rule_rules, M.RuleVersion: rver_rules, M.RuleCheck: check_rules,
              M.Action: action_rules, M.Workflow: flow_rules}
    return [f"{cls.__name__}.{f}" for cls, table in tables.items()
            for f in cls.model_fields if f not in table and f not in NOT_COMPARED]


def _m(d: dict) -> dict:
    return {map_key(k): v for k, v in d.items()}


def _k(d: dict, key) -> dict:
    return {key(k): v for k, v in d.items()}


def _versions(d: dict, key) -> dict:
    return {f"{key(k)} 버전 {v.version}": v for k, x in d.items() for v in x.versions}


def _checks(rules: dict) -> dict:
    return {f"{rule_key(k)} 대상 {c.applies_to}": c for k, r in rules.items() for c in r.checks}


def owner_of(owners: dict, key: str) -> str:
    """규정 버전·판정 대상은 그 지표·규칙의 소유 부서가 리뷰한다."""
    return owners.get(key) or owners.get(key.split(")")[0] + ")", "?")


def bump_level(old: str, new: str) -> str | None:
    a, b = [tuple(map(int, v.split("."))) for v in (old, new)]
    if b <= a:
        return None
    return "MAJOR" if b[0] > a[0] else "MINOR" if b[1] > a[1] else "PATCH"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", help="비교 기준 git 커밋·태그")
    ap.add_argument("head", nargs="?", help="비교 대상 커밋·태그 (생략하면 작업 트리)")
    args = ap.parse_args()
    old, new = load(level=5, ref=args.base), load(level=5, ref=args.head)
    changes = diff(old, new)
    owners = {**old.owners, **new.owners}

    by_owner = defaultdict(list)
    for level, key, what in changes:
        by_owner[owner_of(owners, key)].append((level, key, what))
    print(f"{old.manifest.version} → {new.manifest.version}: 변경 {len(changes)}건")
    for owner in sorted(by_owner):
        print(f"\n[리뷰: {owner}]")
        for level, key, what in sorted(by_owner[owner], key=lambda x: (-RANK[x[0]], x[1])):
            print(f"  {level:<5} {key}: {what}")

    need = max((level for level, _, _ in changes), key=RANK.get, default=None)
    got = bump_level(old.manifest.version, new.manifest.version)
    print(f"\n필요한 버전 올림: {need or '없음'} / 실제: {got or '없음'}")
    if need and (got is None or RANK[got] < RANK[need]):
        print("버전 올림이 부족합니다. ontology.yaml의 version을 고치세요.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
