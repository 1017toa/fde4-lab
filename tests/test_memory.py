from lab3_memory import memory_agent
from lab3_memory.vector_pitfall import search, search_fixed


def test_long_term_memory_survives_thread_change(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_agent, "NOTES", tmp_path / "NOTES.md")
    agent = memory_agent.build_agent(str(tmp_path / "m.db"))
    agent.invoke({"messages": [{"role": "user", "content": "운영 DB 재시작 금지 기억해"}]}, {"configurable": {"thread_id": "a"}})
    # 다른 대화방 · 새 프로세스처럼 Agent 다시 만들기
    agent2 = memory_agent.build_agent(str(tmp_path / "m.db"))
    out = agent2.invoke({"messages": [{"role": "user", "content": "지난번 DB 관련 규칙 뭐였지?"}]}, {"configurable": {"thread_id": "b"}})
    assert "재시작 금지" in out["messages"][-1].content


def test_short_term_memory_persists(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_agent, "NOTES", tmp_path / "NOTES.md")
    db = str(tmp_path / "m.db")
    memory_agent.build_agent(db).invoke({"messages": [{"role": "user", "content": "안녕"}]}, {"configurable": {"thread_id": "t"}})
    state = memory_agent.build_agent(db).get_state({"configurable": {"thread_id": "t"}})
    assert len(state.values["messages"]) >= 2


def test_notes_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_agent, "NOTES", tmp_path / "NOTES.md")
    assert "거절" in memory_agent.write_notes.invoke({"content": "x" * (memory_agent.NOTES_MAX + 1)})
    assert "저장" in memory_agent.write_notes.invoke({"content": "목표 · 결제 장애 원인"})


def test_vector_pitfall():
    assert search("불이 났다")[0]["outcome"] == "fail"
    assert search_fixed("불이 났다")[0]["outcome"] == "success"


def test_summarization_kicks_in(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_agent, "NOTES", tmp_path / "NOTES.md")
    agent = memory_agent.build_agent(str(tmp_path / "m.db"), summary_tokens=200)
    cfg = {"configurable": {"thread_id": "long"}}
    for i in range(6):
        agent.invoke({"messages": [{"role": "user", "content": f"api-1 서버 상태 {i}번째 확인"}]}, cfg)
    msgs = agent.get_state(cfg).values["messages"]
    assert any("요약" in str(m.content) for m in msgs)
