"""Zabbix MCP 서버 (4강 숙제 02) · 읽기 도구 6개 · streamable-http

python -m hw_zabbix.mcp_server            # http://0.0.0.0:8765/mcp
compose 에서는 zabbix-mcp 서비스 (서버 안 네트워크에서만 접근)

도구 설계 원칙 (3강 Tool calling)
- 이름·설명만 보고 고를 수 있게 · 한 도구 = 한 질문
- 결과는 짧은 JSON (모델 문맥 아끼기) · 원본 대신 요약값(최소·평균·최대·마지막)
"""
import json
import os
import time

from mcp.server.fastmcp import FastMCP

from hw_zabbix import zabbix_api as z

SEVERITY = ["미분류", "정보", "경고", "보통", "높음", "재난"]
KEYS = {  # host_overview 에서 보는 대표 지표
    "system.cpu.util": "cpu_pct",
    "vm.memory.size[pavailable]": "mem_available_pct",
    "vfs.fs.dependent.size[/,pused]": "disk_used_pct",
    "system.cpu.load[all,avg5]": "load5",
    "system.uptime": "uptime_sec",
}

mcp = FastMCP("zabbix", host=os.getenv("MCP_HOST", "0.0.0.0"), port=int(os.getenv("MCP_PORT", 8765)))


def _j(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _ts(clock) -> str:
    """한국 시각 (컨테이너는 UTC · slim 이미지라 tzdata 없이 +9 고정)"""
    return time.strftime("%m-%d %H:%M", time.gmtime(int(clock) + 9 * 3600)) + " KST"


def _hostid(host: str) -> str:
    rows = z.call("host.get", {"filter": {"host": [host]}, "output": ["hostid"]})
    if not rows:
        names = [h["host"] for h in z.call("host.get", {"output": ["host"]})]
        raise z.ZabbixError(f"호스트 {host} 없음 · 가능: {names}")
    return rows[0]["hostid"]


@mcp.tool()
def list_hosts() -> str:
    """감시 중인 호스트 목록과 agent 연결 상태. 어떤 서버가 있는지 모를 때 먼저 호출"""
    rows = z.call("host.get", {"output": ["host", "name", "status", "active_available"],
                               "selectInterfaces": ["available"], "selectHostGroups": ["name"]})
    out = []
    for h in rows:
        passive = (h.get("interfaces") or [{}])[0].get("available")
        out.append({"host": h["host"], "name": h["name"], "groups": [g["name"] for g in h.get("hostgroups", [])],
                    "enabled": h["status"] == "0",
                    "agent": {"1": "정상", "2": "끊김"}.get(h.get("active_available") if h.get("active_available") != "0" else passive, "확인 전")})
    return _j(out)


@mcp.tool()
def current_problems(host: str = "") -> str:
    """지금 발생 중인 문제(트리거) 목록. host 를 비우면 전체. 장애가 있는지 확인할 때 호출"""
    params = {"filter": {"value": 1}, "monitored": True, "skipDependent": True, "expandDescription": True,
              "selectHosts": ["host"], "output": ["description", "priority", "lastchange"], "sortfield": "priority", "sortorder": "DESC"}
    if host:
        params["hostids"] = [_hostid(host)]
    rows = z.call("trigger.get", params)
    return _j([{"host": r["hosts"][0]["host"], "problem": r["description"], "severity": SEVERITY[int(r["priority"])],
                "since": _ts(r["lastchange"])} for r in rows] or "현재 문제 없음")


@mcp.tool()
def host_overview(host: str) -> str:
    """호스트 하나의 현재 자원(CPU·메모리·디스크·부하·가동시간)과 Docker 컨테이너 실행 상태"""
    hid = _hostid(host)
    items = z.call("item.get", {"hostids": [hid], "filter": {"key_": list(KEYS)}, "output": ["key_", "lastvalue", "lastclock"]})
    out = {KEYS[i["key_"]]: round(float(i["lastvalue"]), 1) for i in items if i["lastclock"] != "0"}
    cont = z.call("item.get", {"hostids": [hid], "search": {"key_": "docker.container_info.state.running"},
                               "output": ["name", "lastvalue", "lastclock"]})
    out["containers"] = {c["name"].split("/")[-1].split(":")[0]: ("running" if c["lastvalue"] == "1" else "stopped")
                         for c in cont if c["lastclock"] != "0"}
    newest = max([int(i["lastclock"]) for i in items] or [0])
    out["data_age_sec"] = int(time.time()) - newest if newest else None
    return _j(out)


@mcp.tool()
def metric_trend(host: str, key: str = "vm.memory.size[pavailable]", hours: int = 6) -> str:
    """지표 하나의 최근 추이(최소·평균·최대·마지막과 12구간 샘플). 언제부터 나빠졌는지 볼 때.
    key 예: system.cpu.util, vm.memory.size[pavailable], vfs.fs.dependent.size[/,pused]"""
    hours = max(1, min(int(hours), 72))
    hid = _hostid(host)
    it = z.call("item.get", {"hostids": [hid], "filter": {"key_": [key]}, "output": ["itemid", "value_type", "units"]})
    if not it:
        return _j(f"{host} 에 {key} 항목 없음")
    it = it[0]
    if it["value_type"] not in ("0", "3"):
        return _j(f"{key} 는 숫자 지표가 아님")
    rows = z.call("history.get", {"itemids": [it["itemid"]], "history": int(it["value_type"]),
                                  "time_from": int(time.time()) - hours * 3600, "sortfield": "clock", "sortorder": "ASC"})
    if not rows:
        return _j(f"최근 {hours}시간 값 없음")
    vals = [float(r["value"]) for r in rows]
    step = max(1, len(rows) // 12)
    return _j({"key": key, "units": it["units"], "hours": hours, "n": len(vals),
               "min": round(min(vals), 2), "avg": round(sum(vals) / len(vals), 2), "max": round(max(vals), 2),
               "last": round(vals[-1], 2),
               "samples": [[_ts(r["clock"]), round(float(r["value"]), 1)] for r in rows[::step]][-12:]})


@mcp.tool()
def web_checks() -> str:
    """외부에서 잰 웹 응답(서비스 주소별 상태 코드·응답 시간·실패 여부). 사용자가 접속되는지 볼 때"""
    rows = z.call("item.get", {"webitems": True, "search": {"key_": "web.test."}, "selectHosts": ["host"],
                               "output": ["key_", "lastvalue", "lastclock"]})
    out: dict[str, dict] = {}
    for r in rows:
        k = r["key_"]
        name = k.split("[", 1)[1].split(",")[0].rstrip("]")
        d = out.setdefault(name, {"host": r["hosts"][0]["host"]})
        if k.startswith("web.test.fail["):
            d["failed_step"] = int(r["lastvalue"] or 0)
        elif k.startswith("web.test.rspcode["):
            d["status"] = int(r["lastvalue"] or 0)
        elif k.startswith("web.test.time[") and k.endswith(",resp]"):
            d["resp_sec"] = round(float(r["lastvalue"] or 0), 3)
        if r["lastclock"] != "0":
            d["checked"] = _ts(r["lastclock"])
    return _j(out)


@mcp.tool()
def recent_events(hours: int = 24) -> str:
    """최근 N시간 동안 생겼던 문제 이벤트(해결된 것 포함). 간헐적 장애·배포 직후 이상을 볼 때"""
    hours = max(1, min(int(hours), 168))
    rows = z.call("event.get", {"source": 0, "object": 0, "value": 1, "time_from": int(time.time()) - hours * 3600,
                                "selectHosts": ["host"], "output": ["name", "severity", "clock", "r_eventid"],
                                "sortfield": ["clock"], "sortorder": "DESC", "limit": 30})
    return _j([{"host": (e.get("hosts") or [{}])[0].get("host"), "event": e["name"], "severity": SEVERITY[int(e["severity"])],
                "at": _ts(e["clock"]), "resolved": e["r_eventid"] != "0"} for e in rows] or f"최근 {hours}시간 이벤트 없음")


TOOLS = ["list_hosts", "current_problems", "host_overview", "metric_trend", "web_checks", "recent_events"]

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
