"""메모리 Agent와 대화 (터미널)

python -m lab3_memory.chat --thread 1
  /thread 2   대화방 바꾸기 (단기 메모리는 비고 장기 메모리는 남음)
  /history    이 대화방 메시지 수 · 요약 여부
  /notes      메모장 보기
  /quit
"""
import argparse
import sys

from lab3_memory.memory_agent import NOTES, build_agent


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--thread", default="1")
    thread = p.parse_args().thread
    agent = build_agent()
    print(f"대화방 {thread} · /thread N · /history · /notes · /quit")
    while True:
        try:
            text = input(f"\n[{thread}] 나 > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text == "/quit":
            break
        if text.startswith("/thread"):
            thread = text.split(maxsplit=1)[1] if " " in text else thread
            print(f"→ 대화방 {thread}")
            continue
        cfg = {"configurable": {"thread_id": thread}}
        if text == "/history":
            msgs = agent.get_state(cfg).values.get("messages", [])
            summ = [m for m in msgs if "summary" in str(m.content).lower()[:200] or "요약" in str(m.content)[:200]]
            print(f"메시지 {len(msgs)}개 · 요약 메시지 {len(summ)}개")
            continue
        if text == "/notes":
            print(NOTES.read_text(encoding="utf-8") if NOTES.exists() else "(비어 있음)")
            continue
        result = agent.invoke({"messages": [{"role": "user", "content": text}]}, cfg)
        for m in result["messages"][-4:]:
            if m.type == "ai" and m.tool_calls:
                print(f"  ↳ 도구 {[c['name'] for c in m.tool_calls]}")
        print(f"Agent > {result['messages'][-1].content}")


if __name__ == "__main__":
    main()
