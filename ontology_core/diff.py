"""두 시점의 정의를 비교해 변경을 MAJOR·MINOR·PATCH로 분류하고, 버전 올림이 충분한지 검사한다.

    python -m ontology_core.diff mvo-v0.1.0             # 그 커밋·태그와 작업 트리 비교
    python -m ontology_core.diff mvo-v0.1.0 mvo-v0.2.0  # 두 커밋 비교

분류 기준 (정의를 쓰는 도구·에이전트·질의가 깨지는가)
    MAJOR  개념·관계 삭제, 상위 개념 변경, 관계의 출발·도착·개수 변경
    MINOR  개념·관계 추가, 대표 이름 변경, 동의어 삭제, 폐기 예고(deprecated)
    PATCH  정의·근거·구분 설명 수정, 동의어 추가

필요한 수준보다 버전을 적게 올렸으면 종료 코드 1을 돌려준다. 리뷰 전에 CI에서 돌리는 용도다.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict

from ontology_core.loader import load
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
            elif field == "status":
                out.append(("MINOR", key, f"상태 {va} → {vb}"))
            elif level == "PATCH":
                out.append((level, key, f"{field} 수정"))
            else:
                out.append((level, key, f"{field}: {va} → {vb}"))
    return out


def diff(old: Ontology, new: Ontology) -> list[tuple[str, str, str]]:
    concept_rules = {"parent": "MAJOR", "name": "MINOR", "synonyms": None, "status": None,
                     "definition": "PATCH", "not_to_confuse": "PATCH", "source": "PATCH"}
    rel_rules = {"source": "MAJOR", "target": "MAJOR", "cardinality": "MAJOR", "status": None,
                 "name": "PATCH", "definition": "PATCH", "inverse": "PATCH"}
    return (_compare("개념", old.concepts, new.concepts, concept_rules)
            + _compare("관계", old.relationships, new.relationships, rel_rules))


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
    old, new = load(ref=args.base), load(ref=args.head)
    changes = diff(old, new)
    owners = {**old.owners, **new.owners}

    by_owner = defaultdict(list)
    for level, key, what in changes:
        by_owner[owners.get(key, "?")].append((level, key, what))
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
