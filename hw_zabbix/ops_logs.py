"""장애 진단용 다른 로그 MCP (4강 숙제 04) · 읽기 전용 · 출처마다 켜고 끄기

python -m hw_zabbix.ops_logs              # http://0.0.0.0:8766/mcp

Zabbix 는 '지표'만 안다. 원인을 좁히려면 앱 로그 · 서버 안쪽 상태 · DB 쿼리가 필요하다.
다만 운영 데이터를 다른 클라우드(이 서버)로 가져오는 일이라 출처마다 따로 켠다 (기본은 전부 꺼짐).

| 도구              | 출처                                   | 켜는 설정 (settings.local)                         |
|-------------------|----------------------------------------|---------------------------------------------------|
| ec2_diagnose      | SSM 문서 Chwijung-Diagnose (읽기 전용) | OPS_EC2_DIAGNOSE=1 + AWS 자격 증명                |
| backend_errors    | CloudWatch 로그 그룹 (ERROR·5xx 요약)  | OPS_CLOUDWATCH=1 + AWS 자격 증명                  |
| db_slow_queries   | Postgres pg_stat_statements (집계값)   | OPS_DB_DSN=<읽기 전용 계정 접속 문자열>          |

backend_errors 는 원문 대신 '모양별 개수 + 가린 예시 1줄'만 돌려준다 (이메일·UUID·토큰·IP 가림).
"""
import json
import os
import re
import time
from collections import Counter

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("ops-logs", host=os.getenv("MCP_HOST", "0.0.0.0"), port=int(os.getenv("OPS_LOGS_PORT", 8766)))
REGION = os.getenv("AWS_REGION", "ap-northeast-2")
INSTANCE = os.getenv("OPS_EC2_INSTANCE_ID", "")
LOG_GROUP = os.getenv("OPS_LOG_GROUP", "chwimong")

MASKS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "<email>"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"), "<jwt>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    (re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b"), "<phone>"),
]


def mask(text: str) -> str:
    for p, r in MASKS:
        text = p.sub(r, text)
    return text


def shape(msg: str) -> str:
    m = re.sub(r"^\S+ \S+ ", "", mask(msg))                     # 앞의 날짜·시각
    m = re.sub(r"\(\d+(\.\d+)?ms\)", "(<ms>)", m)
    m = re.sub(r"\b\d+\b", "<n>", m)
    return m[:160]


def _off(what: str, how: str) -> str:
    return json.dumps({"enabled": False, "source": what,
                       "reason": "꺼져 있음 · 운영 로그를 이 서버로 가져오는 범위는 단계별로 넓힘 (4단계 승인 후 켬)",
                       "enable_with": how}, ensure_ascii=False)


def _aws(service: str):
    import boto3
    return boto3.client(service, region_name=REGION)


@mcp.tool()
def ec2_diagnose() -> str:
    """취몽 EC2 안쪽 상태 한 번에 보기(메모리 상위 프로세스·컨테이너 재시작·OOM·로컬 응답). 지표만으로 원인이 안 보일 때"""
    if os.getenv("OPS_EC2_DIAGNOSE") != "1" or not INSTANCE:
        return _off("SSM Chwijung-Diagnose", "OPS_EC2_DIAGNOSE=1, OPS_EC2_INSTANCE_ID, AWS 자격 증명(Chwijung-Diagnose 실행 권한만)")
    ssm = _aws("ssm")
    cid = ssm.send_command(InstanceIds=[INSTANCE], DocumentName="Chwijung-Diagnose")["Command"]["CommandId"]
    for _ in range(40):
        time.sleep(3)
        r = ssm.get_command_invocation(CommandId=cid, InstanceId=INSTANCE)
        if r["Status"] not in ("Pending", "InProgress", "Delayed"):
            return json.dumps({"status": r["Status"], "output": r["StandardOutputContent"][-3000:]}, ensure_ascii=False)
    return json.dumps({"status": "timeout"}, ensure_ascii=False)


@mcp.tool()
def backend_errors(hours: int = 1) -> str:
    """취몽 백엔드의 최근 ERROR·실패 요청 요약(모양별 개수, 가린 예시 1줄). 언제부터 어떤 오류가 늘었는지 볼 때"""
    if os.getenv("OPS_CLOUDWATCH") != "1":
        return _off("CloudWatch 로그 그룹 " + LOG_GROUP, "OPS_CLOUDWATCH=1, AWS 자격 증명(logs:FilterLogEvents 만)")
    hours = max(1, min(int(hours), 24))
    logs = _aws("logs")
    kw = {"logGroupName": LOG_GROUP, "startTime": int((time.time() - hours * 3600) * 1000), "filterPattern": "?ERROR ?WARNING"}
    cnt, sample, n = Counter(), {}, 0
    while n < 5000:
        r = logs.filter_log_events(**kw)
        for e in r["events"]:
            s = shape(e["message"])
            cnt[s] += 1
            sample.setdefault(s, mask(e["message"])[:200])
            n += 1
        if "nextToken" not in r:
            break
        kw["nextToken"] = r["nextToken"]
    return json.dumps({"hours": hours, "lines": n,
                       "top": [{"count": c, "shape": s, "example": sample[s]} for s, c in cnt.most_common(10)]}, ensure_ascii=False)


@mcp.tool()
def db_slow_queries(limit: int = 10) -> str:
    """DB 에서 평균이 느린 쿼리 상위(누적 통계, 값은 $1 로 가려진 형태). 응답이 느릴 때 DB 쪽인지 볼 때"""
    dsn = os.getenv("OPS_DB_DSN", "")
    if not dsn:
        return _off("Postgres pg_stat_statements", "OPS_DB_DSN=<pg_read_all_stats 만 가진 읽기 전용 계정>")
    import psycopg
    q = """select r.rolname, s.calls, round(s.mean_exec_time::numeric,1) mean_ms, round(s.max_exec_time::numeric,0) max_ms,
                  left(regexp_replace(s.query,'\\s+',' ','g'),160) q
           from extensions.pg_stat_statements s join pg_roles r on r.oid=s.userid
           where r.rolname in ('service_role','authenticated','anon') and s.calls >= 20
           order by s.mean_exec_time desc limit %s"""
    with psycopg.connect(dsn, connect_timeout=10, options="-c default_transaction_read_only=on") as c:
        rows = c.execute(q, (max(1, min(int(limit), 30)),)).fetchall()
    return json.dumps([{"role": r[0], "calls": r[1], "mean_ms": float(r[2]), "max_ms": float(r[3]), "query": r[4]} for r in rows],
                      ensure_ascii=False)


TOOLS = ["ec2_diagnose", "backend_errors", "db_slow_queries"]

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
