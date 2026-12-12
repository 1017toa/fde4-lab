"""두 Agent를 A2A로 대화시키기 · 폭주 방지 켜고/끄고 비교

python -m lab2_cicd.talk "api-1 502 장애 원인 같이 찾아보자"
python -m lab2_cicd.talk "..." --no-guard --max 8      # 폭주 체험 (최대 8번에서 강제 중단)
python -m lab2_cicd.talk "..." --auto                  # 사람 확인 단계에서 자동 '계속'

dev-agent(:9002)가 먼저 말을 걸고 ops-agent(:9001)가 받는 구조
"""
import argparse
import os
import sys
import uuid

from lab1_a2a.client import answer_of, fetch_card, send
from lab2_cicd.guards import RULE, Conversation, Guard, RateLimiter, Settings


def run(opening: str, a_url: str, b_url: str, guard_on: bool = True, hard_max: int = 30,
        auto: bool = False, settings: Settings | None = None, ask=input, out=print) -> str:
    s = settings or Settings()
    cards = {"A": fetch_card(a_url), "B": fetch_card(b_url)}
    names = {k: c["name"] for k, c in cards.items()}
    ctx = f"ctx-{uuid.uuid4().hex[:8]}"
    guard = Guard(s)
    convs = {"A": Conversation(), "B": Conversation()}
    limiters = {k: RateLimiter(s.rate_per_min, s.min_gap_sec) for k in "AB"}

    msg, sender, receiver = opening, "A", "B"
    out(f"[{names['A']}] {opening}")
    for _ in range(hard_max):
        conv = convs[receiver]
        if guard_on:
            reason = guard.before_model(conv, msg)
            if reason == "hold":
                yes = auto or ask(f"\n{names[receiver]}가 {conv.turns}턴째 · 계속할까요? (계속/중단) ").strip() in ("계속", "y", "yes")
                if not yes:
                    return _end(out, "사람이 중단")
                out(f"  … 사람 확인 · {conv.turns}턴째 '계속' 승인")
                guard.approve_more(conv)
            elif reason:
                return _end(out, reason)

        task = send(cards[receiver], msg + (RULE if guard_on else ""), context_id=ctx)
        answer = answer_of(task)

        if guard_on:
            body, react, end, reason = guard.after_model(conv, answer)
            if react:
                out(f"[{names[receiver]}] (리액션 {react})")
            if reason:
                return _end(out, reason)
            waited = limiters[receiver].wait()
            if waited:
                out(f"  … 속도 제한 {waited:.1f}초 대기")
        else:
            body, end = answer, False

        guard.record(conv, msg, body)
        out(f"[{names[receiver]}] {body}")
        if end:
            return _end(out, "목적 달성")
        msg, sender, receiver = body, receiver, sender
    return _end(out, f"강제 중단 (--max {hard_max}) · 가드가 없으면 여기까지 계속 돎")


def _end(out, reason: str) -> str:
    out(f"\n■ 대화 종료 · {reason}")
    return reason


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("opening")
    p.add_argument("--a", default=os.getenv("DEV_URL", "http://localhost:9002"))
    p.add_argument("--b", default=os.getenv("OPS_URL", "http://localhost:9001"))
    p.add_argument("--no-guard", action="store_true")
    p.add_argument("--max", type=int, default=30)
    p.add_argument("--auto", action="store_true")
    a = p.parse_args()
    run(a.opening, a.a, a.b, guard_on=not a.no_guard, hard_max=a.max, auto=a.auto)
