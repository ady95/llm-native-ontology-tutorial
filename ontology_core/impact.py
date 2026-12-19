"""변경 영향 분석 (40장). 정의 변경 하나가 무엇을 다시 확인하게 만드는지 정의와 컴파일 결과에서 찾는다.

    python -m ontology_core.impact mvo-v0.5.0              # 그 커밋·태그와 작업 트리 비교
    python -m ontology_core.impact ch35 ch36 --json out.json

diff.py가 "무엇이 바뀌었나"(정의 단위, 버전 수준)를 답한다면, 이 모듈은 "그래서 어디를 다시 봐야 하나"를 답한다.

    1. 바뀐 정의          diff 결과 (개념, 관계, 매핑, 지표, 규칙, 행동, 흐름)
    2. 바뀐 sem 뷰        두 시점의 compile_views SQL을 비교하고, 바뀐 뷰를 읽는 뷰로 넓힌다
    3. 결과가 바뀔 수 있는 정의
                          바뀐 뷰를 읽는 지표(집계 개념과 차원 경로), 규칙(적용 개념과 조건 SQL의 sem 뷰), 행동, 흐름.
                          바뀐 규칙을 쓰는 행동(block·notify), 흐름의 할 일, 지표 순위, 예외 규칙
    4. 바뀐 도구          함수 등록부(35장)의 지문 비교. 에이전트가 도구 설명을 캐시하고 있으면 다시 받아야 한다
    5. 다시 잴 질문       benchmark/questions/depends.yaml의 질문별 의존 정의와 3의 교집합
    6. 리뷰·통보 부서     바뀐 정의의 소유 부서(리뷰), 결과가 바뀔 수 있는 정의의 소유 부서(통보, MAJOR면 승인)

DB와 LLM 없이 돈다. "결과가 바뀔 수 있다"는 정의상의 가능성이다. 실제로 값이 바뀌었는지는
release.py가 DB에서 이전·이후 결과를 비교해 확인한다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from ontology_core.diff import RANK, diff, owner_of
from ontology_core.loader import CORE, action_key, load, map_key, metric_key, rule_key, workflow_key
from ontology_core.model import Ontology
from ontology_core.semantic import SCHEMA, compile_views, view_name

DEPENDS = CORE.parent / "benchmark" / "questions" / "depends.yaml"
VIEW_REF = re.compile(rf"\b{SCHEMA}\.(\w+)")


@dataclass
class Impact:
    base: str
    head: str
    changes: list[tuple[str, str, str]]
    level: str | None
    views: dict[str, str] = field(default_factory=dict)            # 뷰 → 이유
    affected: dict[str, list[str]] = field(default_factory=dict)   # 정의 키 → 이유
    tools: dict[str, str] = field(default_factory=dict)            # 도구 → 변경
    questions: list[str] = field(default_factory=list)
    reviewers: list[str] = field(default_factory=list)
    notified: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def base_key(key: str) -> str:
    """'R-04 (규칙) 버전 3.0', 'R-04 (규칙) 대상 MaintenanceOrder' → 'R-04 (규칙)'."""
    return re.sub(r" (버전|대상) .*$", "", key)


def _views(onto: Ontology) -> tuple[dict[str, str], str | None]:
    try:
        return dict(compile_views(onto)), None
    except Exception as e:  # 정의끼리 맞지 않으면 뷰를 만들 수 없다. 그 자체가 결과다
        return {}, f"{type(e).__name__}: {e}"


def changed_views(old: Ontology, new: Ontology) -> tuple[dict[str, str], list[str]]:
    (a, ea), (b, eb) = _views(old), _views(new)
    errors = [f"뷰 컴파일 실패 ({w}): {e}" for w, e in (("이전", ea), ("이후", eb)) if e]
    out = {}
    for v in sorted(a.keys() | b.keys()):
        if v not in b:
            out[v] = "삭제"
        elif v not in a:
            out[v] = "추가"
        elif a[v] != b[v]:
            out[v] = "SQL 변경"
    # 바뀐 뷰를 읽는 뷰도 결과가 바뀐다 (하위 개념 뷰는 상위 개념 뷰를 읽는다)
    grew = True
    while grew:
        grew = False
        for v, sql in b.items():
            if v in out:
                continue
            if hit := sorted(set(VIEW_REF.findall(sql)) & set(out)):
                out[v] = f"{SCHEMA}.{hit[0]}을(를) 읽음"
                grew = True
    return out, errors


def _metric_concepts(onto: Ontology, mid: str) -> set[str]:
    m = onto.metrics[mid]
    out = {v.over for v in m.versions}
    for path in m.dimensions.values():
        for rid in path:
            r = onto.relationships.get(rid)
            if r:
                out |= {r.source, r.target}
    return out


def readers(onto: Ontology, views: dict[str, str]) -> dict[str, list[str]]:
    """바뀐 뷰를 읽는 정의."""
    concept_of = {view_name(c): c for c in onto.concept_maps}
    hit = {concept_of[v] for v in views if v in concept_of}
    rel_views = {v for v in views if v in onto.relationship_maps}
    out = defaultdict(list)
    for c in sorted(hit):
        out[map_key(c)].append(f"뷰 {SCHEMA}.{view_name(c)} {views[view_name(c)]}")
    for r in sorted(rel_views):
        out[map_key(r)].append(f"뷰 {SCHEMA}.{r} {views[r]}")
    for mid, m in onto.metrics.items():
        used = _metric_concepts(onto, mid) & hit
        paths = {rid for p in m.dimensions.values() for rid in p} & rel_views
        if used or paths:
            out[metric_key(mid)].append(f"읽는 뷰가 바뀜: {', '.join(sorted(used | paths))}")
    for rid, r in onto.rules.items():
        used = set()
        for c in r.checks:
            if c.applies_to in hit:
                used.add(c.applies_to)
            for text in (c.when, c.require, c.detail):
                for v in VIEW_REF.findall(text or ""):
                    if v in concept_of and concept_of[v] in hit:
                        used.add(concept_of[v])
                    elif v in rel_views:
                        used.add(v)
        if used:
            out[rule_key(rid)].append(f"판정 대상·조건의 뷰가 바뀜: {', '.join(sorted(used))}")
    for aid, a in onto.actions.items():
        used = ({a.creates, a.updates} | {p.concept for p in a.parameters}) & hit
        if used:
            out[action_key(aid)].append(f"기록·입력 개념의 뷰가 바뀜: {', '.join(sorted(used))}")
    for wid, w in onto.workflows.items():
        if w.concept in hit:
            out[workflow_key(wid)].append(f"상태를 읽는 개념의 뷰가 바뀜: {w.concept}")
    return out


def dependents(onto: Ontology, keys: set[str], how: str = "변경") -> dict[str, list[str]]:
    """정의끼리의 참조로 넓힌다: 규칙 → 행동·흐름·지표 순위·예외 규칙, 행동 → 흐름, 개념 → 매핑·하위 개념 매핑.
    how는 이유 문구다: 정의 자체가 바뀌었으면 "변경", 읽는 뷰가 바뀌어 결과만 달라질 수 있으면 "결과 영향"."""
    out = defaultdict(list)
    for cid, c in onto.concepts.items():
        if cid in keys and cid in onto.concept_maps:
            out[map_key(cid)].append(f"개념 {cid} {how}")
        if c.parent and c.parent in keys and cid in onto.concept_maps:
            out[map_key(cid)].append(f"상위 개념 {c.parent} {how}")
    for rid in onto.relationships:
        if rid in keys and rid in onto.relationship_maps:
            out[map_key(rid)].append(f"관계 {rid} {how}")
    changed_rules = {k for k in onto.rules if rule_key(k) in keys}
    changed_actions = {k for k in onto.actions if action_key(k) in keys}
    for aid, a in onto.actions.items():
        if used := sorted(changed_rules & set(a.block + a.notify)):
            out[action_key(aid)].append(f"쓰는 규칙 {how}: {', '.join(used)}")
    for wid, w in onto.workflows.items():
        acts = {t.action for t in w.transitions if t.action} | {x for t in w.tasks for x in t.closed_by}
        rules = {t.when_rule for t in w.tasks}
        if used := sorted((changed_actions & acts) | (changed_rules & rules)):
            out[workflow_key(wid)].append(f"전이·할 일의 행동·규칙 {how}: {', '.join(used)}")
    for mid, m in onto.metrics.items():
        if m.ranking and m.ranking.rule in changed_rules:
            out[metric_key(mid)].append(f"순위 규칙 {m.ranking.rule} {how}")
    for rid, r in onto.rules.items():
        if r.exception_of in changed_rules:
            out[rule_key(rid)].append(f"예외 대상 규칙 {r.exception_of} {how}")
    return out


def changed_tools(old: Ontology, new: Ontology, profile: str = "b9") -> dict[str, str]:
    from ontology_core.registry import functions
    try:
        a = {f.name: f.fingerprint for f in functions(old, profile)}
        b = {f.name: f.fingerprint for f in functions(new, profile)}
    except Exception as e:
        return {"(등록부)": f"만들 수 없음: {type(e).__name__}: {e}"}
    out = {}
    for n in sorted(a.keys() | b.keys()):
        if n not in b:
            out[n] = "삭제"
        elif n not in a:
            out[n] = "추가"
        elif a[n] != b[n]:
            out[n] = f"지문 {a[n]} → {b[n]}"
    return out


def questions(affected: set[str], path: Path = DEPENDS) -> list[str]:
    """depends.yaml: 세트 → 질문 ID나 템플릿 → 의존 정의 키. 질문 파일의 template이 있으면 템플릿으로 찾는다."""
    if not path.exists():
        return []
    deps = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for qset, table in deps["sets"].items():
        qfile = path.parent / f"{qset}.yaml"
        qs = yaml.safe_load(qfile.read_text(encoding="utf-8"))["questions"]
        for q in qs:
            need = table.get(q["id"]) or table.get(q.get("template", ""), [])
            if set(need) & affected:
                out.append(q["id"])
    return out


def analyze(old: Ontology, new: Ontology, base: str = "base", head: str = "head") -> Impact:
    changes = diff(old, new)
    level = max((lv for lv, _, _ in changes), key=RANK.get, default=None)
    keys = {base_key(k) for _, k, _ in changes}
    views, errors = changed_views(old, new)
    affected = defaultdict(list)
    for k in sorted(keys):
        affected[k].append("정의 변경")
    for src in (readers(new, views), readers(old, {v: w for v, w in views.items() if w == "삭제"}), dependents(new, keys)):
        for k, why in src.items():
            affected[k] += [w for w in why if w not in affected[k]]
    # 넓힌 결과로 한 번 더: 결과가 바뀌는 규칙을 쓰는 행동·흐름
    for k, why in dependents(new, set(affected) - keys, "결과 영향").items():
        affected[k] += [w for w in why if w not in affected[k]]
    owners = {**old.owners, **new.owners}
    reviewers = sorted({owner_of(owners, k) for k in keys})
    notified = sorted({owner_of(owners, k) for k in affected} - set(reviewers))
    return Impact(base, head, changes, level, views, dict(affected), changed_tools(old, new),
                  questions(set(affected)), reviewers, notified, errors)


def render(imp: Impact) -> str:
    lines = [f"{imp.base} → {imp.head}: 변경 {len(imp.changes)}건, 필요한 버전 올림 {imp.level or '없음'}"]
    lines += [f"  오류: {e}" for e in imp.errors]
    lines.append(f"\n[바뀐 sem 뷰] {len(imp.views)}개")
    lines += [f"  {SCHEMA}.{v}: {w}" for v, w in imp.views.items()]
    direct = {k: w for k, w in imp.affected.items() if "정의 변경" in w}
    other = {k: w for k, w in imp.affected.items() if "정의 변경" not in w}
    lines.append(f"\n[바뀐 정의] {len(direct)}개")
    lines += [f"  {k}" + (f" ({'; '.join(x for x in w if x != '정의 변경')})" if len(w) > 1 else "")
              for k, w in direct.items()]
    lines.append(f"\n[결과가 바뀔 수 있는 정의] {len(other)}개")
    lines += [f"  {k}: {'; '.join(w)}" for k, w in sorted(other.items())]
    lines.append(f"\n[바뀐 도구] {len(imp.tools)}개")
    lines += [f"  {n}: {w}" for n, w in imp.tools.items()]
    lines.append(f"\n[다시 잴 질문] {len(imp.questions)}개: {', '.join(imp.questions)}")
    lines.append(f"\n[리뷰] {', '.join(imp.reviewers) or '없음'}  [통보] {', '.join(imp.notified) or '없음'}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", help="비교 기준 git 커밋·태그")
    ap.add_argument("head", nargs="?", help="비교 대상 커밋·태그 (생략하면 작업 트리)")
    ap.add_argument("--json", help="결과를 JSON 파일로 저장")
    args = ap.parse_args()
    old, new = load(level=5, ref=args.base), load(level=5, ref=args.head)
    imp = analyze(old, new, args.base, args.head or "작업 트리")
    print(render(imp))
    if args.json:
        Path(args.json).write_text(json.dumps(asdict(imp), ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if imp.errors else 0


if __name__ == "__main__":
    sys.exit(main())
