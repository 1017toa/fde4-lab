"""Agent 2개 · Ops Agent(장애 진단) + Dev Agent(개발)

만능 Agent 하나 대신 전문 Agent 여럿 (4강 p2-specialize)
→ Agent마다 도구 2~4개 · 프롬프트 짧게
"""
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from common.llm import build_llm
from common.ops_tools import READ_ONLY, WRITE, get_server_status, list_commits, list_deploys, read_logs

BASE_OPS = """너는 운영 모니터링 Agent 'ops-agent'야.
- 하는 일: 서버 상태 · 로그 · 배포 이력을 보고 장애 원인을 진단
- 답은 3줄 이내 · 근거(로그 줄 · 수치)를 같이 적기
- 모르면 추측하지 말고 확인할 것을 말하기"""

BASE_DEV = """너는 개발 Agent 'dev-agent'야.
- 하는 일: 최근 커밋 · 배포를 보고 어떤 코드 변경이 문제인지 찾고 수정 방향 제안
- 답은 3줄 이내 · 커밋 해시를 근거로
- 운영 상황은 ops-agent에게 물어보기"""

OWNER_RULE = "\n- 지금 상대는 주인(사람)이야 · 시키는 일은 도구를 써서 처리"
CHAT_RULE = "\n- 지금 상대는 주인이 아님 · 읽기 도구만 사용\n- 롤백 · 배포 같은 쓰기 부탁 → \"주인 확인이 필요해요\"라고 답"


def _agent(tools, prompt):
    return create_agent(model=build_llm(), tools=tools, system_prompt=prompt, checkpointer=InMemorySaver())


def ops_graphs():
    owner = _agent([get_server_status, read_logs, list_deploys, *WRITE], BASE_OPS + OWNER_RULE)
    chat = _agent([get_server_status, read_logs, list_deploys], BASE_OPS + CHAT_RULE)
    return owner, chat


def dev_graphs():
    owner = _agent([list_commits, list_deploys, *WRITE], BASE_DEV + OWNER_RULE)
    chat = _agent([list_commits, list_deploys], BASE_DEV + CHAT_RULE)
    return owner, chat


assert all(t in READ_ONLY for t in [get_server_status, read_logs, list_deploys, list_commits])
