"""B2 GraphRAG 실행 도우미.

저장소 .env 의 OPENAI_*, EMBED_* 값을 GraphRAG 설정(settings.yaml)의 GRAPHRAG_* 변수로 넘기고
graphrag CLI를 실행한다. GraphRAG는 의존성이 많아 별도 가상환경에 설치하는 것을 권장한다.

    python3 -m venv .venv-graphrag
    .venv-graphrag/bin/pip install graphrag==3.3.0

    python implementations/02_graphrag/run.py prompts      # 기본 프롬프트 생성 (graphrag init)
    python implementations/02_graphrag/run.py index        # 인덱싱
    python implementations/02_graphrag/run.py query local "설비 E-101의 정기 점검 방법은?"

graphrag 실행 파일 위치는 GRAPHRAG_BIN 환경 변수로 바꿀 수 있다
(기본값: 저장소의 .venv-graphrag/bin/graphrag, 없으면 PATH의 graphrag).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load_dotenv(path: Path) -> None:
    """의존성 없이 .env 를 읽는다. 이미 설정된 환경 변수는 덮어쓰지 않는다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())


def graphrag_env() -> dict:
    load_dotenv(ROOT / ".env")
    e = os.environ
    chat_key = e.get("OPENAI_API_KEY") or "not-needed"
    env = dict(e)
    env.update({
        "GRAPHRAG_CHAT_MODEL": e["OPENAI_MODEL"],
        "GRAPHRAG_CHAT_BASE": e.get("OPENAI_BASE_URL") or "https://api.openai.com/v1",
        "GRAPHRAG_CHAT_KEY": chat_key,
        "GRAPHRAG_EMBED_MODEL": e.get("EMBED_MODEL", "text-embedding-3-small"),
        "GRAPHRAG_EMBED_BASE": e.get("EMBED_BASE_URL") or e.get("OPENAI_BASE_URL") or "https://api.openai.com/v1",
        "GRAPHRAG_EMBED_KEY": e.get("EMBED_API_KEY") or chat_key,
    })
    return env


def graphrag_bin() -> str:
    if os.getenv("GRAPHRAG_BIN"):
        return os.environ["GRAPHRAG_BIN"]
    local = ROOT / ".venv-graphrag" / "bin" / "graphrag"
    return str(local) if local.exists() else "graphrag"


def make_prompts() -> None:
    """graphrag init 으로 기본 프롬프트를 만들어 prompts/ 에 복사한다(settings.yaml은 그대로 둔다)."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([graphrag_bin(), "init", "--root", tmp, "-m", "gpt-4.1-mini",
                        "-e", "text-embedding-3-small"], check=True, stdin=subprocess.DEVNULL)
        dst = HERE / "prompts"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(Path(tmp) / "prompts", dst)
    print(f"프롬프트 {len(list(dst.iterdir()))}개 생성: {dst.relative_to(ROOT)}")


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("prompts", "index", "query"):
        print(__doc__)
        return 1
    cmd = sys.argv[1]
    if cmd == "prompts":
        make_prompts()
        return 0
    if cmd == "index":
        args = [graphrag_bin(), "index", "--root", str(HERE)]
    else:
        method, question = sys.argv[2], sys.argv[3]
        args = [graphrag_bin(), "query", "--root", str(HERE), "--method", method, question]
    return subprocess.run(args, env=graphrag_env(), cwd=HERE).returncode


if __name__ == "__main__":
    sys.exit(main())
