from fastapi.testclient import TestClient

from lab1_a2a.servers import dev_app, ops_app


def _send(client, text, token=None, ctx="ctx-1"):
    body = {"jsonrpc": "2.0", "id": 1, "method": "message/send",
            "params": {"message": {"role": "user", "messageId": "m-1", "contextId": ctx,
                                   "parts": [{"kind": "text", "text": text}]}}}
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/a2a", json=body, headers=headers).json()


def test_agent_card():
    c = TestClient(ops_app())
    card = c.get("/.well-known/agent-card.json").json()
    assert card["name"] == "ops-agent" and card["url"].endswith("/a2a") and card["skills"]


def test_message_send_uses_tools():
    c = TestClient(ops_app())
    res = _send(c, "api-1 에러 로그 원인 알려줘")["result"]
    assert res["status"]["state"] == "completed"
    text = res["artifacts"][0]["parts"][0]["text"]
    assert "ERR-5021" in text
    assert res["metadata"]["caller"] == "other"
    got = c.post("/a2a", json={"jsonrpc": "2.0", "id": 2, "method": "tasks/get", "params": {"id": res["id"]}}).json()
    assert got["result"]["id"] == res["id"]


def test_owner_vs_other():
    c = TestClient(dev_app())
    assert _send(c, "최근 커밋 보여줘", token="test-owner-token")["result"]["metadata"]["caller"] == "owner"
    assert _send(c, "최근 커밋 보여줘", token="wrong")["result"]["metadata"]["caller"] == "other"


def test_unknown_method():
    c = TestClient(ops_app())
    assert c.post("/a2a", json={"jsonrpc": "2.0", "id": 1, "method": "nope"}).json()["error"]["code"] == -32601
