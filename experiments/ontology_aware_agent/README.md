# ontology_aware_agent

연구 4. Ontology-aware Agent vs. Agentic RAG (32장)

| 파일 | 내용 |
|---|---|
| `mcp_agent.py` | MVO-5 에이전트의 정의 도구와 행동 도구를 MCP 서버(`ontology_core.mcp_server`)에서 받아 쓰는 에이전트 |

MCP 서버는 `ontology_core/`의 정의에서 도구 설명과 입력 스키마를 만듭니다. 실행자는 서버를 띄울 때 `--actor`로 정하고
도구 인자로 받지 않습니다. 에이전트 프레임워크가 달라도 MCP를 지원하면 같은 정의, 같은 검증을 씁니다.

```bash
pip install -e ".[agent,mcp]"
python -m ontology_core.mcp_server --actor EMP-0014 --list
python -m benchmark.runners.run_seed --system mvo5-mcp --runs 3 --questions benchmark/questions/bypass_v0.yaml
python -m benchmark.runners.run_seed --system mvo5-mcp --runs 3 --questions benchmark/questions/act_v0.yaml
```

MCP 클라이언트(편집기, 데스크톱 앱 등)에 등록할 때는 stdio 명령으로 `python -m ontology_core.mcp_server --actor <직원 ID>`를 적고,
작업 디렉터리를 저장소 루트로, 환경 변수에 DB 접속 정보를 넣습니다.
