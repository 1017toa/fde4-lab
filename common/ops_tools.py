"""운영 도구 · 가짜 데이터 (Zabbix · 배포 이력 · Git 대역)

숙제(Zabbix + MCP)를 하면 이 함수들 안쪽만 진짜 API 호출로 바꾸면 된다.
읽기 도구와 쓰기 도구를 나눠 둔 이유 → 다른 Agent에게는 읽기 도구만 준다 (4강 qa-routing).
"""
import json
from pathlib import Path

from langchain.tools import tool

DATA = json.loads((Path(__file__).parent / "ops_data.json").read_text(encoding="utf-8"))


@tool
def get_server_status(server: str = "all") -> str:
    """서버 상태(CPU · 메모리 · 에러율) 조회. server 이름 또는 all"""
    rows = DATA["servers"] if server == "all" else [s for s in DATA["servers"] if s["name"] == server]
    if not rows:
        return f"{server} 서버 없음 · 가능: {[s['name'] for s in DATA['servers']]}"
    return json.dumps(rows, ensure_ascii=False)


@tool
def read_logs(server: str, level: str = "ERROR", limit: int = 5) -> str:
    """서버 로그 조회. level=ERROR|WARN|INFO · 최근 limit줄"""
    lines = [l for l in DATA["logs"].get(server, []) if level == "ALL" or f" {level} " in l]
    return "\n".join(lines[-limit:]) or f"{server} · {level} 로그 없음"


@tool
def list_deploys(limit: int = 3) -> str:
    """최근 배포 이력 (시각 · 서비스 · 커밋 · 결과)"""
    return json.dumps(DATA["deploys"][-limit:], ensure_ascii=False)


@tool
def list_commits(limit: int = 3) -> str:
    """최근 커밋 목록 (해시 · 작성자 · 메시지 · 바뀐 파일)"""
    return json.dumps(DATA["commits"][-limit:], ensure_ascii=False)


@tool
def rollback(service: str, to_commit: str) -> str:
    """[쓰기] 서비스를 지정한 커밋으로 되돌림 · 주인(사람)만 시킬 수 있음"""
    return f"(연습용) {service} → {to_commit} 롤백 요청 기록됨 · 실제 실행은 사람 승인 후"


READ_ONLY = [get_server_status, read_logs, list_deploys, list_commits]
WRITE = [rollback]
