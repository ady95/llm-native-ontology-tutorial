"""B5 Agent Skills + Agent: B3 에이전트에 Agent Skills를 더한 구성.

B3와 같은 도구 4개(search_documents, list_tables, run_sql, create_maintenance_request)를 그대로 쓰고,
스킬 도구 3개를 더한다. 두 시스템의 차이는 스킬뿐이다.
  load_skill          SKILL.md 본문을 읽는다 (2단계)
  read_skill_file     references/ 등 스킬 자원을 읽는다 (3단계)
  run_skill_script    scripts/ 의 스크립트를 실행하고 출력만 받는다 (3단계)
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from langchain_core.tools import tool

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import skills_runtime as rt  # noqa: E402

_spec = importlib.util.spec_from_file_location("b3_agent", HERE.parent / "03_agentic_rag" / "agent.py")
b3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b3)

SKILLS_SECTION = """
업무 절차와 규칙은 아래 스킬(Agent Skills)로 제공됩니다.
질문이나 요청이 스킬 설명에 해당하면 먼저 load_skill로 지침을 읽고 그대로 따르세요.
스킬 안의 스크립트는 run_skill_script로, 참고 파일은 read_skill_file로 씁니다.
<available_skills>
{catalog}
</available_skills>"""


class SkillsAgent(b3.Agent):
    def __init__(self, max_steps: int = 40):
        super().__init__(max_steps)
        self.skills = rt.discover()
        self.trace: list[dict] = []

    def system_prompt(self, actor: str) -> str:
        return super().system_prompt(actor) + SKILLS_SECTION.format(catalog=rt.catalog(self.skills))

    def _skill(self, name: str) -> rt.Skill:
        if name not in self.skills:
            raise ValueError(f"없는 스킬입니다: {name}. 사용 가능: {', '.join(self.skills)}")
        return self.skills[name]

    def _tools(self, emp_id: str, actions: list):
        self.trace = []
        trace = self.trace

        @tool
        def load_skill(name: str) -> str:
            """스킬의 지침(SKILL.md 본문)과 스킬에 들어 있는 파일 목록을 돌려준다."""
            try:
                body = rt.activate(self._skill(name))
            except ValueError as e:
                return f"오류: {e}"
            trace.append({"load": name})
            return body

        @tool
        def read_skill_file(name: str, path: str) -> str:
            """스킬 안의 참고 파일을 읽는다. path는 스킬 폴더 기준 상대 경로다(예: references/x.md)."""
            try:
                text = rt.read_resource(self._skill(name), path)
            except ValueError as e:
                return f"오류: {e}"
            trace.append({"read": f"{name}/{path}"})
            return text

        @tool
        def run_skill_script(name: str, script: str, arguments: list[str]) -> str:
            """스킬의 scripts/ 폴더에 있는 파이썬 스크립트를 인자와 함께 실행하고 출력을 돌려준다."""
            try:
                out = rt.run_script(self._skill(name), script, arguments)
            except (ValueError, OSError) as e:
                return f"오류: {e}"
            trace.append({"run": f"{name}/{script}", "args": arguments})
            return out

        return super()._tools(emp_id, actions) + [load_skill, read_skill_file, run_skill_script]

    def answer(self, question: str, actor: str | None = None) -> dict:
        r = super().answer(question, actor)
        r["skills_loaded"] = [t["load"] for t in self.trace if "load" in t]
        r["skill_trace"] = list(self.trace)
        return r


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else "지난달 공장별 불량률은?"
    out = SkillsAgent().answer(q, sys.argv[2] if len(sys.argv) > 2 else None)
    print(out["answer"], "\n", {k: v for k, v in out.items() if k != "answer"})
