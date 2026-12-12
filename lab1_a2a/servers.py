"""A2A 서버 실행

python -m lab1_a2a.servers ops   # :9001
python -m lab1_a2a.servers dev   # :9002
"""
import os
import sys

import uvicorn

from lab1_a2a.a2a_server import build_app, make_card
from lab1_a2a.agents import dev_graphs, ops_graphs


def ops_app():
    port = int(os.getenv("OPS_PORT", 9001))
    card = make_card("ops-agent", "서버 상태 · 로그 · 배포 이력으로 장애 진단", port, [{
        "id": "incident-diagnosis", "name": "장애 진단",
        "description": "서버 상태 · 에러 로그 조회 후 원인 추정",
        "examples": ["api-1 지금 상태 어때?", "api-1 에러 로그 원인 알려줘"],
    }])
    return build_app(card, *ops_graphs())


def dev_app():
    port = int(os.getenv("DEV_PORT", 9002))
    card = make_card("dev-agent", "최근 커밋 · 배포를 보고 문제 코드 변경 추적", port, [{
        "id": "change-tracking", "name": "변경 추적",
        "description": "최근 커밋 · 바뀐 파일 · 배포 연결",
        "examples": ["최근 커밋 중에 DB 쪽 바꾼 거 있어?"],
    }])
    return build_app(card, *dev_graphs())


if __name__ == "__main__":
    which = (sys.argv[1:] or ["ops"])[0]
    app = ops_app() if which == "ops" else dev_app()
    port = int(os.getenv("OPS_PORT", 9001)) if which == "ops" else int(os.getenv("DEV_PORT", 9002))
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=port)
