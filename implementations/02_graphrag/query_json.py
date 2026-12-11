"""GraphRAG 질의를 한 번 실행하고 결과를 JSON 한 줄로 출력한다. GraphRAG 가상환경에서 실행한다.

    .venv-graphrag/bin/python implementations/02_graphrag/query_json.py local "질문"

평가 러너(benchmark/runners/run_seed.py)가 graphrag_system.py 를 거쳐 이 스크립트를 부른다.
LLM 호출 수와 토큰은 GraphRAG의 LLM 클라이언트를 감싸서 센다.
"""
from __future__ import annotations

import contextlib
import json
import sys
import time
from pathlib import Path

import tiktoken
from graphrag.cli import query as cli
from graphrag_llm.completion.lite_llm_completion import LiteLLMCompletion

HERE = Path(__file__).resolve().parent
USAGE = {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0}
ENC = tiktoken.get_encoding("o200k_base")
_original = LiteLLMCompletion.completion_async


def _tokens(text) -> int:
    return len(ENC.encode(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)))


async def _counted(self, /, **kwargs):
    """GraphRAG의 LLM 호출을 감싸 호출 수와 토큰을 센다.

    스트리밍 호출(Local·Basic 검색의 최종 답)은 응답에 사용량이 없으므로
    입력 메시지와 받은 텍스트를 o200k_base 토크나이저로 센다.
    """
    USAGE["llm_calls"] += 1
    messages = kwargs.get("messages", "")
    response = await _original(self, **kwargs)
    if not kwargs.get("stream"):
        usage = getattr(response, "usage", None)
        if usage:
            USAGE["input_tokens"] += usage.prompt_tokens or 0
            USAGE["output_tokens"] += usage.completion_tokens or 0
        return response
    USAGE["input_tokens"] += _tokens(messages)

    async def chunks():
        async for chunk in response:
            for choice in getattr(chunk, "choices", None) or []:
                USAGE["output_tokens"] += _tokens(getattr(choice.delta, "content", None) or "")
            yield chunk

    return chunks()


LiteLLMCompletion.completion_async = _counted


def main() -> None:
    method, question = sys.argv[1], sys.argv[2]
    runners = {"local": cli.run_local_search, "global": cli.run_global_search,
               "basic": cli.run_basic_search}
    t0 = time.perf_counter()
    kwargs = dict(data_dir=None, root_dir=HERE, streaming=False, query=question, verbose=False,
                  response_type="Multiple Paragraphs")
    if method in ("local", "global"):
        kwargs.update(community_level=2)  # CLI 기본값과 같다
    if method == "global":
        kwargs.update(dynamic_community_selection=False)
    with contextlib.redirect_stdout(sys.stderr):  # CLI 함수가 답을 print 하므로 stderr로 돌린다
        response, _context = runners[method](**kwargs)
    print(json.dumps({"answer": str(response), **USAGE,
                      "latency_s": round(time.perf_counter() - t0, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
