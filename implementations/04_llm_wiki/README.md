# 04_llm_wiki

B4. LLM-wiki + Agent — 책 09장

Andrej Karpathy의 LLM Wiki 패턴(<https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f>)을 Python으로 최소 구현했다.

| 파일 | 내용 |
|---|---|
| schema/AGENTS.md | 위키 스키마: 디렉터리 구조와 작성 규칙(출처, 버전·시행일, 날짜, 충돌, 링크) |
| wiki.py | `build`: 원천 26개를 차례로 ingest (원천당 LLM 2회: 계획 → 작성), `lint`: 위키 점검 |
| agent.py | B4 에이전트: 위키 도구(read_index, read_page, search_wiki)만 쓰는 LangGraph 에이전트 |
| wiki/ | 2026-12-11 실측 때 생성된 위키 (페이지 109개, index.md, log.md) |
| lint_report.json | 위 위키의 lint 결과 |

```bash
pip install -e ".[agent]"
python implementations/04_llm_wiki/wiki.py build    # 약 50분, LLM 52회 (실측 기준)
python implementations/04_llm_wiki/wiki.py lint
python -m benchmark.runners.run_seed --system b4 --runs 3
```

`build` 는 wiki/ 를 지우고 새로 만든다. 저장소의 wiki/ 는 책의 실측 결과이므로, 비교해 보려면 먼저 복사해 두자.
index.md 와 log.md 는 LLM이 준 한 줄 요약과 작업 내용으로 프로그램이 갱신한다(.summaries.json).
