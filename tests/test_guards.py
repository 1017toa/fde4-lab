from lab2_cicd.guards import Conversation, Guard, RateLimiter, Settings, parse, similar


def test_parse_tags():
    assert parse("좋아요 [[REACT:heart]]") == ("", "heart", False)
    assert parse("[[NO_REPLY]]") == ("", None, False)
    assert parse("원인은 N+1 쿼리예요 [[END]]") == ("원인은 N+1 쿼리예요", None, True)


def test_similar():
    assert similar("api-1 로그 확인해 주세요", ["api-1 로그 확인해 주세요!"])
    assert not similar("배포 이력 보여줘", ["api-1 로그 확인해 주세요"])


def test_max_turns_and_human_check():
    g = Guard(Settings(max_turns=4, human_check_turns=2, repeat_ratio=0.99))
    c = Conversation()
    for i in range(2):
        assert g.before_model(c, f"질문 {i} " + "x" * i) is None
        g.record(c, f"질문 {i}", f"답 {i}")
    assert g.before_model(c, "세 번째 질문") == "hold"
    g.approve_more(c)
    assert g.before_model(c, "세 번째 질문") is None
    c.turns = 4
    assert g.before_model(c, "다섯 번째") == "턴 제한"


def test_repeat_after_model():
    g = Guard(Settings())
    c = Conversation()
    g.record(c, "q", "api-1 DB 커넥션 풀이 부족해요")
    *_, reason = g.after_model(c, "api-1 DB 커넥션 풀이 부족해요.")
    assert reason == "반복 감지(내 답)"
    *_, reason = g.after_model(c, "[[REACT:check]]")
    assert reason == "답장 불필요"


def test_rate_limiter():
    now = [0.0]
    slept = []
    rl = RateLimiter(rate_per_min=2, min_gap_sec=5, clock=lambda: now[0], sleep=lambda d: (slept.append(d), now.__setitem__(0, now[0] + d)))
    rl.wait()                 # t=0
    now[0] = 1; rl.wait()     # 간격 5초 → 4초 대기 → t=5
    now[0] = 6; rl.wait()     # 간격 4초 대기(t=10) + 분당 2개 초과 → t=60까지 50초
    assert slept == [4, 4, 50]


def test_intentionally_broken():
    """실습 02 해 볼 것 1: 테스트가 깨지면 deploy job 이 돌지 않는지 확인 (바로 되돌림)"""
    assert 1 == 2
