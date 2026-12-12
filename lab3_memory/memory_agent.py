"""메모리 붙인 장애 진단 Agent (4강 07장 · 실습 03)

단기 메모리  checkpointer = SqliteSaver(memory.db)   → 같은 thread_id면 재시작해도 이어짐
장기 메모리  store = SqliteStore(memory.db)          → thread가 달라도 remember/recall로 꺼냄
요약         SummarizationMiddleware                → 길어지면 앞 대화 압축
메모장       NOTES.md (Scratchpad)                   → 요약에서 빠지면 안 되는 것만 따로 적기
"""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from langchain.agents import create_agent
from langchain.agents.middleware import SummarizationMiddleware
from langchain.tools import ToolRuntime, tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore

from common.llm import build_llm
from common.ops_tools import get_server_status, read_logs

HERE = Path(__file__).parent
NOTES = Path(os.getenv("NOTES_PATH", HERE / "NOTES.md"))
NOTES_MAX = int(os.getenv("NOTES_MAX_CHARS", 1200))
USER = os.getenv("MEMORY_USER", "u1")

SYSTEM = f"""너는 장애 진단 Agent야.
- 서버 상태 · 로그 도구로 근거를 찾고 3줄 이내로 답
- 사용자가 알려 준 규칙 · 선호 · 장애 결론은 remember로 장기 메모리에 저장
- 예전 일을 물으면 recall로 먼저 찾아보기
- 작업 중 꼭 잃으면 안 되는 것(목표 · 결정 · 남은 일 · 주의)은 write_notes로 메모장에 기록
- 메모장은 {NOTES_MAX}자 상한 · 넘으면 끝난 항목을 지우고 현재 상태만 남기기"""


@tool
def remember(fact: str, runtime: ToolRuntime) -> str:
    """오래 기억할 내용을 장기 메모리에 저장 (규칙 · 선호 · 지난 장애 결론)"""
    key = datetime.now().strftime("%Y%m%d%H%M%S%f")
    runtime.store.put(("user", USER), key, {"fact": fact, "at": datetime.now().isoformat(timespec="seconds")})
    return f"기억했어요 · {fact}"


@tool
def recall(query: str, runtime: ToolRuntime) -> str:
    """장기 메모리에서 관련 기억 검색 (키워드 · 없으면 최근 것)"""
    items = runtime.store.search(("user", USER), limit=50)
    words = [w for w in query.split() if len(w) >= 2]
    hits = [i for i in items if any(w in i.value["fact"] for w in words)] or items[-5:]
    return "\n".join(f"- ({i.value['at']}) {i.value['fact']}" for i in hits) or "기억 없음"


@tool
def read_notes() -> str:
    """메모장(NOTES.md) 읽기"""
    return NOTES.read_text(encoding="utf-8") if NOTES.exists() else "(메모장 비어 있음)"


@tool
def write_notes(content: str) -> str:
    """메모장 전체를 덮어쓰기 · 목표 / 결정 / 남은 일 / 주의 칸으로 정리해서"""
    if len(content) > NOTES_MAX:
        return f"거절 · {len(content)}자 > 상한 {NOTES_MAX}자 · 끝난 항목 지우고 다시 써"
    NOTES.write_text(content, encoding="utf-8")
    return f"메모장 저장 · {len(content)}자"


def build_agent(db_path: str | None = None, summary_tokens: int | None = None):
    db = db_path or os.getenv("MEMORY_DB", str(HERE / "memory.db"))
    # 같은 파일 · 연결은 따로 (store와 checkpointer가 트랜잭션을 각자 관리)
    store = SqliteStore(sqlite3.connect(db, check_same_thread=False, isolation_level=None))
    store.setup()
    saver = SqliteSaver(sqlite3.connect(db, check_same_thread=False))
    saver.setup()
    llm = build_llm()
    trigger = summary_tokens or int(os.getenv("SUMMARY_TRIGGER_TOKENS", 4000))
    return create_agent(
        model=llm,
        tools=[get_server_status, read_logs, remember, recall, read_notes, write_notes],
        system_prompt=SYSTEM,
        checkpointer=saver,
        store=store,
        middleware=[SummarizationMiddleware(model=llm, trigger=("tokens", trigger), keep=("messages", 6))],
    )
