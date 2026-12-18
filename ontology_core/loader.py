"""YAML 정의 파일을 읽어 Ontology 객체로 만든다.

    from ontology_core.loader import load
    onto = load(level=2)            # 작업 트리의 정의
    old = load(ref="mvo-v0.1.0")     # git 커밋·태그 시점의 정의 (버전 비교용)

level은 MVO 단계다. 1이면 개념만, 2이면 관계까지, 3이면 매핑까지, 4이면 지표와 규칙까지, 5이면 행동과 상태 전이(흐름, 36장)까지 읽는다.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import yaml
from pydantic import ValidationError

from ontology_core.model import (ActionFile, ConceptFile, Manifest, MappingFile, MetricFile, Ontology, RelationshipFile,
                                 RuleFile, WorkflowFile)

CORE = Path(__file__).resolve().parent
ROOT = CORE.parent
PREFIX = "ontology_core"


class OntologyError(Exception):
    pass


def map_key(k: str) -> str:
    """매핑의 소유 부서를 owners에 적을 때 쓰는 이름. 개념 ID와 겹치지 않게 한다."""
    return f"{k} (매핑)"


def metric_key(k: str) -> str:
    return f"{k} (지표)"


def action_key(k: str) -> str:
    return f"{k} (행동)"


def workflow_key(k: str) -> str:
    return f"{k} (흐름)"


def rule_key(k: str) -> str:
    return f"{k} (규칙)"


def _files_worktree(sub: str) -> dict[str, str]:
    return {f"{PREFIX}/{sub}/{p.name}": p.read_text(encoding="utf-8")
            for p in sorted((CORE / sub).glob("*.yaml"))}


def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def _files_git(ref: str, sub: str) -> dict[str, str]:
    names = [n for n in _git("ls-tree", "--name-only", ref, f"{PREFIX}/{sub}/").split() if n.endswith(".yaml")]
    return {n: _git("show", f"{ref}:{n}") for n in names}


def _parse(path: str, text: str, model):
    try:
        return model.model_validate(yaml.safe_load(text))
    except ValidationError as e:
        raise OntologyError(f"{path}\n{e}") from None


def load(level: int = 2, ref: str | None = None) -> Ontology:
    if ref:
        files = lambda sub: _files_git(ref, sub)  # noqa: E731
        manifest_text = _git("show", f"{ref}:{PREFIX}/ontology.yaml")
    else:
        files = _files_worktree
        manifest_text = (CORE / "ontology.yaml").read_text(encoding="utf-8")
    manifest = _parse("ontology.yaml", manifest_text, Manifest)

    concepts, relationships, owners = {}, {}, {}
    for path, text in files("concepts").items():
        f = _parse(path, text, ConceptFile)
        for c in f.concepts:
            if c.id in concepts:
                raise OntologyError(f"{path}: 개념 ID {c.id}가 다른 파일에도 있습니다")
            concepts[c.id], owners[c.id] = c, f.owner
    if level >= 2:
        for path, text in files("relationships").items():
            f = _parse(path, text, RelationshipFile)
            for r in f.relationships:
                if r.id in relationships:
                    raise OntologyError(f"{path}: 관계 ID {r.id}가 다른 파일에도 있습니다")
                relationships[r.id], owners[r.id] = r, f.owner
    maps: dict[str, dict] = {"code_maps": {}, "concept_maps": {}, "relationship_maps": {}}
    if level >= 3:
        for path, text in files("mappings").items():
            f = _parse(path, text, MappingFile)
            for kind, items, key in (("code_maps", f.code_maps, "id"), ("concept_maps", f.concepts, "concept"),
                                     ("relationship_maps", f.relationships, "relationship")):
                for m in items:
                    k = getattr(m, key)
                    if k in maps[kind]:
                        raise OntologyError(f"{path}: {k}의 매핑이 다른 파일에도 있습니다")
                    maps[kind][k] = m
                    owners[map_key(k)] = f.owner
    metrics, rules = {}, {}
    if level >= 4:
        for sub, model, attr, store, key in (("metrics", MetricFile, "metrics", metrics, metric_key),
                                             ("rules", RuleFile, "rules", rules, rule_key)):
            for path, text in files(sub).items():
                f = _parse(path, text, model)
                for x in getattr(f, attr):
                    if x.id in store:
                        raise OntologyError(f"{path}: {x.id}가 다른 파일에도 있습니다")
                    store[x.id], owners[key(x.id)] = x, f.owner
    actions = {}
    if level >= 5:
        for path, text in files("actions").items():
            f = _parse(path, text, ActionFile)
            for a in f.actions:
                if a.id in actions:
                    raise OntologyError(f"{path}: {a.id}가 다른 파일에도 있습니다")
                actions[a.id], owners[action_key(a.id)] = a, f.owner
    workflows = {}
    if level >= 5:
        for path, text in files("workflows").items():
            f = _parse(path, text, WorkflowFile)
            for w in f.workflows:
                if w.id in workflows:
                    raise OntologyError(f"{path}: {w.id}가 다른 파일에도 있습니다")
                workflows[w.id], owners[workflow_key(w.id)] = w, f.owner
    try:
        return Ontology(manifest=manifest, concepts=concepts, relationships=relationships, owners=owners, **maps,
                        metrics=metrics, rules=rules, actions=actions, workflows=workflows)
    except ValidationError as e:
        raise OntologyError(str(e)) from None
