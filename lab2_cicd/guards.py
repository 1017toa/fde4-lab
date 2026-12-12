"""Agent 폭주 방지 6가지 (4강 qa-settings 표 그대로)

1. 대화 종료 신호   모델이 [[END]] → 답장 후 종료
2. 최대 턴 수 제한  MAX_TURNS
3. 인사·감사 무응답 [[REACT:heart|check]] · [[NO_REPLY]] → 답장 대신 종료
4. 속도 제한        RATE_PER_MIN · MIN_GAP_SEC
5. 사람 확인 단계   HUMAN_CHECK_TURNS마다 "계속할까요?"
6. 반복 감지        최근 4개와 difflib 유사도 REPEAT_RATIO 이상이면 종료
"""
import difflib
import os
import re
import time
from collections import deque
from dataclasses import dataclass, field

RULE = """

규칙:
- 질문·요청·제안처럼 대답할 거리가 있을 때만 답장
- 맞장구·감사뿐이면 리액션 태그만: [[REACT:heart]] 또는 [[REACT:check]]
- 더 할 말이 없으면 [[NO_REPLY]] 만 출력
- 목적을 달성했으면 답장 끝에 [[END]]"""

TAG_REACT = re.compile(r"\[\[REACT:(heart|check)\]\]")


@dataclass
class Settings:
    max_turns: int = int(os.getenv("MAX_TURNS", 50))
    rate_per_min: int = int(os.getenv("RATE_PER_MIN", 6))
    min_gap_sec: float = float(os.getenv("MIN_GAP_SEC", 5))
    human_check_turns: int = int(os.getenv("HUMAN_CHECK_TURNS", 10))
    repeat_ratio: float = float(os.getenv("REPEAT_RATIO", 0.85))


def parse(answer: str) -> tuple[str, str | None, bool]:
    """모델 출력 → (본문, 리액션, 종료 신호) · 본문이 비면 답장 안 함"""
    m = TAG_REACT.search(answer)
    end = "[[END]]" in answer
    body = TAG_REACT.sub("", answer).replace("[[END]]", "").replace("[[NO_REPLY]]", "").strip()
    if "[[NO_REPLY]]" in answer or m:
        body = ""
    return body, (m.group(1) if m else None), end


def similar(text: str, history, ratio: float = 0.85, window: int = 4) -> bool:
    """최근 window개 중 하나라도 유사도 ratio 이상이면 True"""
    return any(difflib.SequenceMatcher(None, text, h).ratio() >= ratio for h in list(history)[-window:])


@dataclass
class Conversation:
    turns: int = 0
    allowed: int = 0  # 사람이 허락한 턴 수 (0이면 settings.human_check_turns로 시작)
    incoming: deque = field(default_factory=lambda: deque(maxlen=8))
    outgoing: deque = field(default_factory=lambda: deque(maxlen=8))
    closed: str = ""  # 종료 이유 · 비어 있으면 진행 중


class RateLimiter:
    """분당 전송 수 + 연속 전송 사이 최소 간격 · clock/sleep 주입 가능 (테스트용)"""

    def __init__(self, rate_per_min: int, min_gap_sec: float, clock=time.monotonic, sleep=time.sleep):
        self.rate, self.gap, self.clock, self.sleep = rate_per_min, min_gap_sec, clock, sleep
        self.sent: deque[float] = deque()

    def wait(self) -> float:
        waited = 0.0
        now = self.clock()
        while self.sent and now - self.sent[0] >= 60:
            self.sent.popleft()
        if self.sent and now - self.sent[-1] < self.gap:
            d = self.gap - (now - self.sent[-1])
            self.sleep(d); waited += d; now += d
        if len(self.sent) >= self.rate:
            d = 60 - (now - self.sent[0])
            if d > 0:
                self.sleep(d); waited += d; now += d
            self.sent.popleft()
        self.sent.append(now)
        return waited


class Guard:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or Settings()

    def before_model(self, conv: Conversation, text: str) -> str | None:
        """모델 부르기 전 검사 → 토큰 낭비 없음. 반환: None(진행) · 'hold'(사람 확인) · 종료 이유"""
        if conv.closed:
            return "이미 끝난 대화"
        if similar(text, conv.incoming, self.s.repeat_ratio):
            return "반복 감지(받은 말)"
        if conv.turns >= self.s.max_turns:
            return "턴 제한"
        if not conv.allowed:
            conv.allowed = self.s.human_check_turns
        if conv.turns >= conv.allowed:
            return "hold"
        return None

    def approve_more(self, conv: Conversation):
        conv.allowed += self.s.human_check_turns

    def after_model(self, conv: Conversation, answer: str) -> tuple[str, str | None, bool, str | None]:
        """모델 부른 뒤 검사 → (본문, 리액션, 종료 신호, 종료 이유)"""
        body, react, end = parse(answer)
        if not body:
            return body, react, end, "답장 불필요"
        if similar(body, conv.outgoing, self.s.repeat_ratio):
            return body, react, end, "반복 감지(내 답)"
        return body, react, end, None

    @staticmethod
    def record(conv: Conversation, incoming: str, outgoing: str):
        conv.turns += 1
        conv.incoming.append(incoming)
        conv.outgoing.append(outgoing)
