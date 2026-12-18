"""합의 대장 (37장). 정의 파일(ontology_core)의 근거(source)를 분류해, 정의가 어디에 기대고 있는지 센다.

    python experiments/incremental_ontology/readiness/agreement.py
    python experiments/incremental_ontology/readiness/agreement.py --history ch29,ch30,ch31,ch32,ch35,ch36 \
        --out experiments/incremental_ontology/results/agreement.json

근거 분류
    문서          규정·용어집·보고서·매뉴얼 (POL-, GLS-, RPT-, 설비 매뉴얼)
    문서+데이터   문서와 함께 데이터 확인(프로파일링 등 책의 절)을 근거로 적은 것. 문서와 데이터가 달라 정한 것
    해석          근거에 '해석'이 있는 것. 문서가 비워 둔 곳을 구축하는 사람이 메운 것
    스키마        DB 구조(22-2 데이터 스키마)만 근거인 것. 업무 문서에는 없다
    설계 가정     가상 기업 설계(22-1, 22-2 공통 도메인 모델)가 근거인 것. 실제 기업이라면 인터뷰로 채울 곳
그 밖에 소유 부서가 다른 정의끼리의 의존, 여러 정의에 붙은 같은 이름, 혼동 주의(not_to_confuse), 규정 버전을 센다.
DB는 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from ontology_core.loader import action_key, load, map_key, metric_key, rule_key, workflow_key  # noqa: E402

DOC = re.compile(r"POL-|GLS-|RPT-|매뉴얼")
SECTION = re.compile(r"\b\d{2}-\d\b")
ORDER = ["문서", "문서+데이터", "해석", "스키마", "설계 가정", "기타"]


def classify(source: str) -> str:
    if "해석" in source:
        return "해석"
    doc, sec = bool(DOC.search(source)), SECTION.search(source)
    if doc and sec:
        return "문서+데이터"
    if doc:
        return "문서"
    if "데이터 스키마" in source:
        return "스키마"
    if sec:
        return "설계 가정"
    return "기타"


def items(onto) -> list[dict]:
    out = []

    def add(kind, ident, source, owner):
        out.append({"kind": kind, "id": ident, "source": source, "class": classify(source), "owner": owner})

    for c in onto.concepts.values():
        add("개념", c.id, c.source, onto.owners[c.id])
    for k, m in onto.code_maps.items():
        add("코드 대응표", k, m.source, onto.owners.get(map_key(k), "?"))
    for k, m in onto.concept_maps.items():
        add("개념 매핑", k, m.source, onto.owners.get(map_key(k), "?"))
    for k, m in onto.relationship_maps.items():
        add("관계 매핑", k, m.source, onto.owners.get(map_key(k), "?"))
    for m in onto.metrics.values():
        for v in m.versions:
            add("지표 버전", f"{m.id} v{v.version}", v.source, onto.owners[metric_key(m.id)])
    for r in onto.rules.values():
        for v in r.versions:
            add("규칙 버전", f"{r.id} v{v.version}", v.source, onto.owners[rule_key(r.id)])
    for a in onto.actions.values():
        add("행동", a.id, a.source, onto.owners[action_key(a.id)])
    for w in onto.workflows.values():
        add("흐름", w.id, w.source, onto.owners[workflow_key(w.id)])
    return out


def cross_owner(onto) -> list[dict]:
    """정의가 기대는 개념·규칙의 소유 부서가 다를 때. 한쪽이 바뀌면 다른 부서의 정의가 영향을 받는다."""
    deps = []
    own = onto.owners
    for m in onto.metrics.values():
        for v in m.versions:
            deps.append((metric_key(m.id), v.over))
    for r in onto.rules.values():
        for chk in r.checks:
            deps.append((rule_key(r.id), chk.applies_to))
    for a in onto.actions.values():
        deps.append((action_key(a.id), a.target))
        deps += [(action_key(a.id), rule_key(x)) for x in [*a.block, *a.notify]]
    for w in onto.workflows.values():
        deps.append((workflow_key(w.id), w.concept))
    out, seen = [], set()
    for src, dst in deps:
        if (src, dst) in seen or dst not in own or own[src] == own[dst]:
            continue
        seen.add((src, dst))
        out.append({"from": src, "from_owner": own[src], "to": dst, "to_owner": own[dst]})
    return out


def shared_labels(onto) -> dict[str, list[str]]:
    labels = defaultdict(set)
    for kind, store in (("개념", onto.concepts), ("지표", onto.metrics), ("규칙", onto.rules), ("행동", onto.actions)):
        for x in store.values():
            for lab in [x.name, *x.synonyms]:
                labels[lab.strip().lower()].add(f"{x.id}")
    return {k: sorted(v) for k, v in sorted(labels.items()) if len(v) > 1}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", help="git 태그나 커밋의 정의로 센다 (예: ch31)")
    ap.add_argument("--history", help="쉼표로 나눈 태그들의 근거 분류를 함께 센다 (예: ch29,ch30,ch31)")
    ap.add_argument("--out")
    args = ap.parse_args()
    onto = load(level=5, ref=args.ref)
    history = {}
    for ref in (args.history or "").split(","):
        if ref:
            old = items(load(level=5, ref=ref))
            c = Counter(i["class"] for i in old)
            history[ref] = {"version": load(level=1, ref=ref).manifest.version, "items": len(old),
                            "by_class": {k: c.get(k, 0) for k in ORDER}}
    its = items(onto)
    by_class = Counter(i["class"] for i in its)
    by_kind = defaultdict(Counter)
    for i in its:
        by_kind[i["kind"]][i["class"]] += 1
    cross = cross_owner(onto)
    shared = shared_labels(onto)
    confuse = sum(len(c.not_to_confuse) for c in onto.concepts.values())
    versioned = {r.id: len(r.versions) for r in onto.rules.values() if len(r.versions) > 1}
    versioned |= {m.id: len(m.versions) for m in onto.metrics.values() if len(m.versions) > 1}
    res = {"ref": args.ref or "worktree", "version": onto.manifest.version, "items": len(its),
           "by_class": {k: by_class.get(k, 0) for k in ORDER},
           "by_kind": {k: dict(v) for k, v in by_kind.items()},
           "owners": dict(Counter(i["owner"] for i in its)),
           "cross_owner": cross, "shared_labels": shared, "not_to_confuse": confuse,
           "multi_version": versioned,
           "needs_decision": [i for i in its if i["class"] in ("해석", "문서+데이터")],
           "history": history}
    print(f"정의 {res['items']}개 (온톨로지 {res['version']}, {res['ref']})")
    print("  근거: " + ", ".join(f"{k} {v}" for k, v in res["by_class"].items()))
    for k, v in res["by_kind"].items():
        print(f"  {k:<8} " + ", ".join(f"{c} {n}" for c, n in sorted(v.items(), key=lambda x: ORDER.index(x[0]))))
    print("  소유 부서: " + ", ".join(f"{k} {v}" for k, v in res["owners"].items()))
    print(f"[결정이 들어간 정의] {len(res['needs_decision'])}개")
    for i in res["needs_decision"]:
        print(f"  {i['class']:<6} {i['kind']} {i['id']}: {i['source']}")
    print(f"[부서를 넘는 의존] {len(cross)}개")
    for c in cross:
        print(f"  {c['from']}({c['from_owner']}) -> {c['to']}({c['to_owner']})")
    print(f"[여러 정의에 붙은 이름] {len(shared)}개: " + "; ".join(f"{k} {'/'.join(v)}" for k, v in shared.items()))
    print(f"[혼동 주의] {confuse}개, [버전이 둘 이상] " + ", ".join(f"{k} {v}" for k, v in versioned.items()))
    for ref, h in history.items():
        print(f"  {ref} ({h['version']}) 정의 {h['items']}: " + ", ".join(f"{k} {v}" for k, v in h["by_class"].items() if v))
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
