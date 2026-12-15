"""zabbix-agent (4강 숙제 03) · 서버 안 Agent 가 MCP 로 Zabbix·운영 로그를 본다

python -m lab1_a2a.servers zabbix     # A2A :9003 (compose 에서는 127.0.0.1 로만 공개)

도구는 코드에 직접 쓰지 않고 MCP 서버 2개에서 받아 온다 (3강: MCP 는 툴을 어디서·어떻게 가져오느냐의 표준)
  zabbix   http://zabbix-mcp:8765/mcp    지표·문제·웹 응답
  ops-logs http://ops-logs:8766/mcp      EC2 안쪽·백엔드 오류·DB 쿼리 (출처별로 켜야 동작)
쓰기 도구는 없다 → 주인이든 아니든 같은 읽기 도구 (조치는 사람이 SSM 레버로)
"""
import asyncio
import os
import time

from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import InMemorySaver

from common.llm import build_llm

PROMPT = """너는 운영 모니터링 Agent 'zabbix-agent'야. Zabbix(MCP)로 취몽 서비스와 서버를 본다.
호스트: chwijung-ec2(취몽 운영 EC2, 2GB) · tencent-lighthouse(감시 서버) · chwimong-web(외부 응답 감시)
- 순서: current_problems → host_overview → 필요하면 metric_trend · web_checks · recent_events → 그래도 모르면 ops-logs 도구
- 답은 4줄 이내 · 근거 수치와 시각을 같이 · 추측은 '추측'이라고 표시
- 조치(재시작·롤백·설정 변경)는 하지 않는다 · 필요하면 '사람 승인 필요: <레버 이름>'으로 제안만
- 도구가 '꺼져 있음'을 돌려주면 그 출처 없이 판단하고, 무엇을 켜면 확인할 수 있는지 말한다"""

MCP_SERVERS = {
    "zabbix": {"transport": "streamable_http", "url": os.getenv("ZABBIX_MCP_URL", "http://127.0.0.1:8765/mcp")},
    "ops-logs": {"transport": "streamable_http", "url": os.getenv("OPS_LOGS_MCP_URL", "http://127.0.0.1:8766/mcp")},
}


async def _load_tools(retries: int = 20):
    client = MultiServerMCPClient(MCP_SERVERS)
    for i in range(retries):            # compose 에서 MCP 서버보다 먼저 뜰 수 있음
        try:
            return await client.get_tools()
        except Exception:
            if i == retries - 1:
                raise
            time.sleep(3)


def zabbix_graphs(tools=None):
    tools = tools if tools is not None else asyncio.run(_load_tools())
    graph = create_agent(model=build_llm(), tools=tools, system_prompt=PROMPT, checkpointer=InMemorySaver())
    return graph, graph   # 읽기 도구뿐이라 주인·그 밖 같은 그래프
