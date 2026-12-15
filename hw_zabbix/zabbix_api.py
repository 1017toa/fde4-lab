"""Zabbix API 최소 클라이언트 · 읽기 전용 (4강 숙제 02)

읽기 전용을 두 겹으로 막는다
  1) Zabbix 쪽: 읽기 권한만 있는 사용자(mcp-reader)의 API 토큰
  2) 코드 쪽: 아래 ALLOWED 메서드(*.get 등)만 호출 · 그 밖은 바로 거절

설정 (settings.local 또는 환경 변수 · 레포에 값 없음)
  ZABBIX_URL=http://host.docker.internal:8080/api_jsonrpc.php
  ZABBIX_TOKEN=<mcp-reader 토큰>
"""
import os

import httpx

ALLOWED = {
    "apiinfo.version", "host.get", "hostgroup.get", "item.get", "history.get", "trend.get",
    "problem.get", "event.get", "trigger.get", "httptest.get",
}


class ZabbixError(RuntimeError):
    pass


def call(method: str, params: dict | list | None = None) -> list | dict:
    if method not in ALLOWED:
        raise ZabbixError(f"읽기 전용 MCP · 허용하지 않는 메서드: {method}")
    url = os.getenv("ZABBIX_URL", "")
    token = os.getenv("ZABBIX_TOKEN", "")
    if not url or (not token and method != "apiinfo.version"):
        raise ZabbixError("ZABBIX_URL · ZABBIX_TOKEN 설정 필요 (settings.local)")
    headers = {"Content-Type": "application/json-rpc"}
    if token and method != "apiinfo.version":
        headers["Authorization"] = f"Bearer {token}"
    r = httpx.post(url, json={"jsonrpc": "2.0", "method": method, "params": params or {}, "id": 1},
                   headers=headers, timeout=15)
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        raise ZabbixError(f"{method}: {body['error'].get('data') or body['error'].get('message')}")
    return body["result"]
