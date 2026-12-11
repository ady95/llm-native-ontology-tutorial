"""Agent Skills 런타임: 발견 → 카탈로그 → 활성화 → 자원 읽기·스크립트 실행.

Agent Skills 공개 스펙(https://agentskills.io/specification)의 점진적 공개(progressive disclosure)를 따른다.
  1단계 메타데이터  name, description만 시스템 프롬프트에 싣는다
  2단계 지침        에이전트가 load_skill을 부르면 SKILL.md 본문을 준다
  3단계 자원        references/ 파일은 읽을 때만, scripts/ 는 실행 결과만 컨텍스트에 들어간다

스킬 검사:  python implementations/05_agent_skills/skills_runtime.py validate
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = Path(__file__).resolve().parent / "skills"
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")   # 소문자·숫자·하이픈, 연속 하이픈과 양끝 하이픈 금지
MAX_OUTPUT = 8000


@dataclass
class Skill:
    name: str
    description: str
    path: Path
    body: str


def parse(skill_md: Path) -> Skill:
    text = skill_md.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"{skill_md}: YAML frontmatter가 없습니다")
    meta = yaml.safe_load(m.group(1)) or {}
    name, desc = str(meta.get("name", "")), str(meta.get("description", "")).strip()
    errors = []
    if not (1 <= len(name) <= 64 and NAME_RE.match(name)):
        errors.append("name은 1~64자 소문자·숫자·하이픈")
    if name != skill_md.parent.name:
        errors.append("name이 디렉터리 이름과 다름")
    if not 1 <= len(desc) <= 1024:
        errors.append("description은 1~1024자")
    if errors:
        raise ValueError(f"{skill_md}: {', '.join(errors)}")
    return Skill(name, desc, skill_md.parent, m.group(2).strip())


def discover(root: Path = SKILLS_DIR) -> dict[str, Skill]:
    return {s.name: s for s in (parse(p) for p in sorted(root.glob("*/SKILL.md")))}


def catalog(skills: dict[str, Skill]) -> str:
    """1단계: 시스템 프롬프트에 넣을 스킬 목록."""
    return "\n".join(f"- {s.name}: {s.description}" for s in skills.values())


def resources(skill: Skill) -> list[str]:
    return sorted(p.relative_to(skill.path).as_posix() for p in skill.path.rglob("*")
                  if p.is_file() and p.name != "SKILL.md" and "__pycache__" not in p.parts)


def _inside(base: Path, rel: str) -> Path:
    p = (base / rel).resolve()
    if not p.is_relative_to(base.resolve()) or not p.is_file():
        raise ValueError(f"스킬 안에 없는 파일입니다: {rel}")
    return p


def activate(skill: Skill) -> str:
    """2단계: SKILL.md 본문과 함께 쓸 수 있는 자원 목록을 돌려준다."""
    files = resources(skill)
    tail = ("\n\n[이 스킬의 파일]\n" + "\n".join(files)) if files else ""
    return skill.body + tail


def read_resource(skill: Skill, rel: str) -> str:
    """3단계: references/ 등 텍스트 자원을 읽는다."""
    return _inside(skill.path, rel).read_text(encoding="utf-8")[:MAX_OUTPUT]


def run_script(skill: Skill, script: str, args: list[str], timeout: int = 60) -> str:
    """3단계: scripts/ 의 파이썬 스크립트를 실행하고 출력만 돌려준다. 코드는 컨텍스트에 들어가지 않는다."""
    path = _inside(skill.path / "scripts", script)
    if path.suffix != ".py":
        raise ValueError("파이썬 스크립트만 실행할 수 있습니다")
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, str(path), *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8", timeout=timeout, cwd=ROOT, env=env)
    out = p.stdout if p.returncode == 0 else f"{p.stdout}\n[종료 코드 {p.returncode}]\n{p.stderr[-2000:]}"
    return out[:MAX_OUTPUT]


if __name__ == "__main__":
    if sys.argv[1:] != ["validate"]:
        raise SystemExit("사용법: python skills_runtime.py validate")
    skills = discover()
    for s in skills.values():
        words = len(s.body.split())
        print(f"OK  {s.name:<24} 본문 {len(s.body.splitlines())}줄 · 단어 {words} · 자원 {resources(s)}")
    print(f"스킬 {len(skills)}개 검사 통과")
