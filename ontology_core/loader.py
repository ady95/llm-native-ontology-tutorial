"""YAML 정의 파일을 읽어 Ontology 객체로 만든다.

    from ontology_core.loader import load
    onto = load(level=2)            # 작업 트리의 정의
    old = load(ref="mvo-v0.1.0")     # git 커밋·태그 시점의 정의 (버전 비교용)

level은 MVO 단계다. 1이면 개념만, 2이면 관계까지 읽는다.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import yaml
from pydantic import ValidationError

from ontology_core.model import ConceptFile, Manifest, Ontology, RelationshipFile

CORE = Path(__file__).resolve().parent
ROOT = CORE.parent
PREFIX = "ontology_core"


class OntologyError(Exception):
    pass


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
    try:
        return Ontology(manifest=manifest, concepts=concepts, relationships=relationships, owners=owners)
    except ValidationError as e:
        raise OntologyError(str(e)) from None
