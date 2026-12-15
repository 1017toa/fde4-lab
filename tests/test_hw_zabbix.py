"""4강 숙제 hw_zabbix · 키·서버 없이 도는 테스트 (Zabbix API 는 가짜 응답)"""
import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import tool

from hw_zabbix import mcp_server, ops_logs
from hw_zabbix import zabbix_api as z

FAKE = {
    "host.get": [{"hostid": "1", "host": "chwijung-ec2", "name": "chwijung EC2", "status": "0", "active_available": "1",
                  "interfaces": [], "hostgroups": [{"name": "chwijung"}]}],
    "trigger.get": [{"description": "취몽 backend 응답 실패 (3분 연속)", "priority": "4", "lastchange": "1765790000",
                     "hosts": [{"host": "chwimong-web"}]}],
}


@pytest.fixture
def fake_zabbix(monkeypatch):
    def call(method, params=None):
        if method == "item.get" and (params or {}).get("search", {}).get("key_", "").startswith("docker."):
            return [{"name": "Container /backend: Running", "lastvalue": "1", "lastclock": "1765790000"}]
        if method == "item.get" and (params or {}).get("webitems"):
            return [{"key_": "web.test.rspcode[backend,open]", "lastvalue": "200", "lastclock": "1765790000", "hosts": [{"host": "chwimong-web"}]},
                    {"key_": "web.test.time[backend,open,resp]", "lastvalue": "0.025", "lastclock": "1765790000", "hosts": [{"host": "chwimong-web"}]},
                    {"key_": "web.test.fail[backend]", "lastvalue": "0", "lastclock": "1765790000", "hosts": [{"host": "chwimong-web"}]}]
        if method == "item.get":
            return [{"key_": "vm.memory.size[pavailable]", "lastvalue": "42.8", "lastclock": "1765790000"},
                    {"key_": "system.cpu.util", "lastvalue": "1.6", "lastclock": "1765790000"}]
        return FAKE.get(method, [])
    monkeypatch.setattr(z, "call", call)


def test_readonly_allowlist(monkeypatch):
    monkeypatch.setenv("ZABBIX_URL", "http://example.invalid/api_jsonrpc.php")
    monkeypatch.setenv("ZABBIX_TOKEN", "x")
    for m in ("host.update", "item.delete", "script.execute", "user.create"):
        with pytest.raises(z.ZabbixError, match="읽기 전용"):
            z.call(m, {})


def test_tools(fake_zabbix):
    assert json.loads(mcp_server.list_hosts())[0]["agent"] == "정상"
    p = json.loads(mcp_server.current_problems())
    assert p[0]["severity"] == "높음" and p[0]["host"] == "chwimong-web"
    o = json.loads(mcp_server.host_overview("chwijung-ec2"))
    assert o["mem_available_pct"] == 42.8 and o["containers"] == {"backend": "running"}
    w = json.loads(mcp_server.web_checks())
    assert w["backend"]["status"] == 200 and w["backend"]["failed_step"] == 0


def test_ops_logs_off_by_default(monkeypatch):
    for k in ("OPS_EC2_DIAGNOSE", "OPS_CLOUDWATCH", "OPS_DB_DSN"):
        monkeypatch.delenv(k, raising=False)
    for f in (ops_logs.ec2_diagnose, ops_logs.backend_errors, ops_logs.db_slow_queries):
        out = json.loads(f())
        assert out["enabled"] is False and "4단계" in out["reason"]


def test_mask_and_shape():
    line = "2026-12-15 10:00:00 [ERROR] project_system - user a.b@x.com 3f2b1c4d-1111-2222-3333-444455556666 from 10.0.0.1 failed (12.3ms)"
    s = ops_logs.shape(line)
    assert "a.b@x.com" not in s and "<email>" in s and "<uuid>" in s and "<ip>" in s and "(<ms>)" in s


def test_zabbix_agent_a2a_with_fake_llm(fake_zabbix):
    from lab1_a2a.servers import zabbix_app

    @tool
    def current_problems(host: str = "") -> str:
        """지금 발생 중인 문제(트리거) 목록"""
        return mcp_server.current_problems(host)

    c = TestClient(zabbix_app(tools=[current_problems]))
    assert c.get("/.well-known/agent-card.json").json()["name"] == "zabbix-agent"
    body = {"jsonrpc": "2.0", "id": 1, "method": "message/send",
            "params": {"message": {"role": "user", "messageId": "m1", "parts": [{"kind": "text", "text": "지금 장애 있어?"}]}}}
    text = c.post("/a2a", json=body).json()["result"]["artifacts"][0]["parts"][0]["text"]
    assert "current_problems" in text and "응답 실패" in text
