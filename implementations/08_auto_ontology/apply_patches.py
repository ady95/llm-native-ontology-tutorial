"""Auto Ontology v1.4.0 소스에 OpenAI 호환 API용 수정 세 가지를 적용한다 — 18장.

    python implementations/08_auto_ontology/apply_patches.py implementations/08_auto_ontology/upstream

세 수정 모두 환경 변수로 켤 때만 동작한다. 변수를 두지 않으면 upstream과 똑같이 동작한다.

P1 OPENAI_STRIP_PROVIDER_PREFIX=true
   Auto Ontology는 모델 이름이 openai/로 시작해야 OpenAI 클라이언트(ChatOpenAI)를 쓰고,
   그 이름을 그대로 API에 보낸다. NVIDIA 추론 게이트웨이는 접두어 붙은 이름을 받지만
   OpenAI API는 gpt-... 처럼 접두어 없는 이름만 받는다. 보낼 때만 접두어를 뗀다.
P2 STRUCTURED_OUTPUT_METHOD=function_calling
   구조화 출력을 json_schema(response_format) 대신 tool calling으로 받는다.
   chat 엔드포인트가 json_schema를 지원하지 않는 OpenAI 호환 서버용이다.
P3 EMBED_VECTOR_SIZE=1024
   벡터 차원이 Nemotron 임베딩에 맞춰 2048로 고정되어 있다. 다른 임베딩 모델
   (bge-m3 1024, text-embedding-3-small 1536 등)을 쓰려면 차원을 맞춰야 한다.
"""
from __future__ import annotations

import sys
from pathlib import Path

PATCHES = [
    ("auto_ontology/utils/llm_invoke.py",
     """        return ChatOpenAI(
            model=model,
            api_key=api_key,""",
     """        return ChatOpenAI(
            # [tutorial P1] OpenAI API는 openai/ 접두어가 붙은 모델 이름을 받지 않는다.
            model=(model.removeprefix("openai/")
                   if os.getenv("OPENAI_STRIP_PROVIDER_PREFIX", "").lower() == "true" else model),
            api_key=api_key,"""),
    ("auto_ontology/utils/llm_invoke.py",
     """    if _is_claude(llm):
        return {"method": "function_calling", "tool_choice": None}
    return {}""",
     """    if _is_claude(llm):
        return {"method": "function_calling", "tool_choice": None}
    # [tutorial P2] json_schema를 지원하지 않는 OpenAI 호환 서버는 tool calling으로 받는다.
    if os.getenv("STRUCTURED_OUTPUT_METHOD", "") == "function_calling":
        return {"method": "function_calling"}
    return {}"""),
    ("auto_ontology/vdb/postgres.py",
     """        self.vector_size: Optional[int] = kwargs.get("vector_size", 2048)""",
     """        # [tutorial P3] 2048은 Nemotron 임베딩의 차원. 다른 모델은 EMBED_VECTOR_SIZE로 맞춘다.
        self.vector_size: Optional[int] = kwargs.get(
            "vector_size", int(os.getenv("EMBED_VECTOR_SIZE") or "2048"))"""),
]


def main(src: Path) -> None:
    for rel, old, new in PATCHES:
        p = src / rel
        text = p.read_text(encoding="utf-8")
        if new in text:
            print(f"이미 적용됨: {rel}")
            continue
        if text.count(old) != 1:
            sys.exit(f"수정할 위치를 찾지 못했습니다 (버전이 다른가요?): {rel}")
        text = text.replace(old, new)
        if "\nimport os\n" not in text:
            sys.exit(f"{rel}에 import os가 없습니다")
        p.write_text(text, encoding="utf-8")
        print(f"적용: {rel}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "upstream"))
