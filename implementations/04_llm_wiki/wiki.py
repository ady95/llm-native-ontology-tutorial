"""B4 LLM-wiki: Karpathy의 LLM Wiki 패턴을 최소한으로 구현한다.

원천 문서(raw)는 읽기만 하고, LLM이 위키(wiki/)를 쓰고 고친다. 규칙은 schema/AGENTS.md 에 있다.

    python implementations/04_llm_wiki/wiki.py build        # 원천 26개를 차례로 ingest
    python implementations/04_llm_wiki/wiki.py lint         # 위키 점검(모순, 오래된 주장, 누락)

ingest 는 원천 1개당 LLM을 두 번 부른다.
  1) 계획: 목차(index.md)와 원천을 보고 만들거나 고칠 페이지를 고른다
  2) 작성: 고를 페이지의 현재 내용과 원천을 보고 페이지 전체를 다시 쓴다
index.md 와 log.md 는 LLM이 준 한 줄 요약으로 프로그램이 갱신한다.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

from common.llm.client import chat_client, chat_model

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW_DIR = ROOT / "datasets" / "manufacturing" / "generated" / "documents"
WIKI_DIR = HERE / "wiki"
SCHEMA = (HERE / "schema" / "AGENTS.md").read_text(encoding="utf-8")
CATEGORIES = ("sources", "entities", "concepts")
PATH_RE = re.compile(r"^(sources|entities|concepts)/[^/\\]+\.md$")
MAX_PAGES_PER_SOURCE = 12

USAGE = {"llm_calls": 0, "input_tokens": 0, "output_tokens": 0}


# ---------- 위키 저장소 ----------
class Wiki:
    def __init__(self, root: Path = WIKI_DIR):
        self.root = root
        self.summaries_file = root / ".summaries.json"
        self.summaries: dict[str, str] = (json.loads(self.summaries_file.read_text(encoding="utf-8"))
                                          if self.summaries_file.exists() else {})

    @classmethod
    def create(cls, root: Path = WIKI_DIR) -> "Wiki":
        if root.exists():
            shutil.rmtree(root)
        for c in CATEGORIES:
            (root / c).mkdir(parents=True)
        shutil.copy(HERE / "schema" / "AGENTS.md", root / "AGENTS.md")
        (root / "log.md").write_text("# 작업 기록\n", encoding="utf-8")
        wiki = cls(root)
        wiki.write_index()
        return wiki

    def pages(self) -> list[str]:
        return sorted(p.relative_to(self.root).as_posix()
                      for c in CATEGORIES for p in (self.root / c).glob("*.md"))

    def read(self, path: str) -> str | None:
        p = self.root / path
        return p.read_text(encoding="utf-8") if PATH_RE.match(path) and p.exists() else None

    def write(self, path: str, content: str, summary: str) -> None:
        (self.root / path).write_text(content.strip() + "\n", encoding="utf-8")
        self.summaries[path] = summary.strip().replace("\n", " ")

    def write_index(self) -> None:
        lines = ["# 위키 목차", "", "페이지마다 한 줄 요약을 붙인다. 질문에 답할 때 이 목차를 먼저 읽는다.", ""]
        for c in CATEGORIES:
            lines += [f"## {c}", ""]
            lines += [f"- [[{p}]] — {self.summaries.get(p, '')}" for p in self.pages() if p.startswith(c + "/")]
            lines.append("")
        (self.root / "index.md").write_text("\n".join(lines), encoding="utf-8")
        self.summaries_file.write_text(json.dumps(self.summaries, ensure_ascii=False, indent=1), encoding="utf-8")

    def index(self) -> str:
        return (self.root / "index.md").read_text(encoding="utf-8")

    def log(self, op: str, title: str, detail: str) -> None:
        with (self.root / "log.md").open("a", encoding="utf-8") as f:
            f.write(f"\n## [2026-11-30] {op} | {title}\n{detail.strip()}\n")


# ---------- LLM 호출 ----------
def llm_json(user: str, retries: int = 2) -> dict:
    """JSON 모드로 LLM을 부르고 결과를 dict로 돌려준다. 형식이 깨지면 다시 시도한다."""
    for attempt in range(retries + 1):
        resp = chat_client().chat.completions.create(
            model=chat_model(),
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": "당신은 회사 위키를 관리하는 편집자입니다. 아래 스키마를 지키세요.\n\n"
                                                    + SCHEMA + "\n\n응답은 반드시 JSON 객체 하나입니다."},
                      {"role": "user", "content": user}])
        USAGE["llm_calls"] += 1
        if resp.usage:
            USAGE["input_tokens"] += resp.usage.prompt_tokens
            USAGE["output_tokens"] += resp.usage.completion_tokens
        try:
            return json.loads(resp.choices[0].message.content or "")
        except json.JSONDecodeError:
            if attempt == retries:
                raise
    return {}


# ---------- ingest ----------
def ingest(wiki: Wiki, source: Path) -> list[str]:
    rel = source.relative_to(RAW_DIR).as_posix()
    text = source.read_text(encoding="utf-8")
    plan = llm_json(f"""[현재 위키 목차]
{wiki.index()}

[새 원천: {rel}]
{text}

이 원천을 위키에 반영하려면 어떤 페이지를 새로 만들거나 고쳐야 하는지 고르세요.
- 이 원천의 요약 페이지(sources/ 아래) 1개를 반드시 포함합니다.
- 이 원천이 언급하는 설비, 부품, 설비 유형, 공장, 부서는 entities/, 규정, 지표, 용어는 concepts/ 페이지입니다.
- 이미 목차에 있는 페이지라면 같은 경로를 쓰세요.
- 최대 {MAX_PAGES_PER_SOURCE}개.
형식: {{"pages": [{{"path": "entities/E-305.md", "reason": "..."}}]}}""")
    paths = []
    for p in plan.get("pages", []):
        path = str(p.get("path", "")).strip().lstrip("/")
        if PATH_RE.match(path) and path not in paths:
            paths.append(path)
    paths = paths[:MAX_PAGES_PER_SOURCE]

    current = "\n\n".join(f"### {p}\n{wiki.read(p) or '(새 페이지)'}" for p in paths)
    result = llm_json(f"""[원천: {rel}]
{text}

[고칠 페이지의 현재 내용]
{current}

위 페이지들에 이 원천의 내용을 반영해 각 페이지의 최종 전체 내용을 쓰세요.
기존 내용은 보존하고, 스키마의 규칙(출처, 버전·시행일, 날짜, 충돌, [[링크]])을 지키세요.
형식: {{"pages": [{{"path": "...", "summary": "한 줄 요약", "content": "# 제목\\n..."}}], "log": "이번 반영 내용 한두 줄"}}""")
    written = []
    for p in result.get("pages", []):
        path = str(p.get("path", "")).strip().lstrip("/")
        if PATH_RE.match(path) and p.get("content"):
            wiki.write(path, p["content"], p.get("summary", ""))
            written.append(path)
    wiki.write_index()
    wiki.log("ingest", rel, result.get("log", "") + "\n수정한 페이지: " + ", ".join(written))
    return written


def build(limit: int | None = None) -> None:
    wiki = Wiki.create()
    sources = sorted(RAW_DIR.rglob("*.md"))[:limit]
    t0 = time.perf_counter()
    for i, src in enumerate(sources, 1):
        written = ingest(wiki, src)
        print(f"[{i}/{len(sources)}] {src.relative_to(RAW_DIR).as_posix()} → 페이지 {len(written)}개 "
              f"(누적 {len(wiki.pages())}개, {time.perf_counter() - t0:.0f}초)", flush=True)
    print(f"\n완료: 원천 {len(sources)}개 → 위키 페이지 {len(wiki.pages())}개, {time.perf_counter() - t0:.0f}초")
    print(f"LLM 호출 {USAGE['llm_calls']}회, 입력 토큰 {USAGE['input_tokens']:,}, 출력 토큰 {USAGE['output_tokens']:,}")


# ---------- lint ----------
def lint() -> None:
    wiki = Wiki()
    issues = []
    for c in ("concepts", "entities"):
        body = "\n\n".join(f"### {p}\n{wiki.read(p)}" for p in wiki.pages() if p.startswith(c + "/"))
        r = llm_json(f"""[위키 목차]
{wiki.index()}

[{c} 페이지 전체]
{body}

이 위키를 점검하세요. 다음 유형의 문제를 찾아 JSON으로 답하세요.
- contradiction: 페이지 사이 또는 페이지 안에서 서로 모순되는 내용
- stale: 날짜 없이 현재 사실처럼 적힌 시점 정보, 폐지된 규정을 유효처럼 적은 내용
- missing_link: 서로 관련 있는데 연결되지 않은 페이지
- duplicate: 같은 대상을 다루는 페이지가 둘 이상
형식: {{"issues": [{{"type": "...", "pages": ["..."], "description": "..."}}]}}""")
        issues += r.get("issues", [])
    out = HERE / "lint_report.json"
    out.write_text(json.dumps(issues, ensure_ascii=False, indent=1), encoding="utf-8")
    for t in ("contradiction", "stale", "missing_link", "duplicate"):
        print(f"{t}: {sum(i.get('type') == t for i in issues)}건")
    print(f"LLM 호출 {USAGE['llm_calls']}회, 입력 토큰 {USAGE['input_tokens']:,}, 출력 토큰 {USAGE['output_tokens']:,}")
    print(f"보고서: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "build":
        build(int(sys.argv[2]) if len(sys.argv) > 2 else None)
    elif cmd == "lint":
        lint()
    else:
        print(__doc__)
