"""A2A 서버 · 직접 구현한 최소 버전 (4강 2-1 슬라이드 형식 그대로)

GET  /.well-known/agent-card.json   → Agent Card (명함)
POST /a2a   JSON-RPC 2.0
  message/send  → Agent 실행 → Task(completed) + artifacts
  tasks/get     → 이미 끝난 Task 다시 조회

권한 2단계 (4강 qa-routing)
  Authorization: Bearer <OWNER_TOKEN>  → 주인 그래프 · 도구 전부 (쓰기 포함)
  그 밖 (다른 Agent · 다른 사람)        → chat 그래프 · 읽기 도구만
"""
import os
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from common.llm import llm_mode


def _err(rid, code: int, msg: str) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}})


def _text_of(message: dict) -> str:
    return "\n".join(p.get("text", "") for p in message.get("parts", []) if p.get("kind") == "text").strip()


def build_app(card: dict[str, Any], owner_graph, chat_graph) -> FastAPI:
    app = FastAPI(title=card["name"])
    tasks: dict[str, dict] = {}
    owner_token = os.getenv("OWNER_TOKEN", "")

    @app.get("/.well-known/agent-card.json")
    def agent_card():
        return card

    @app.get("/health")
    def health():
        return {"ok": True, "agent": card["name"], "llm": llm_mode()}

    @app.post("/a2a")
    async def a2a(req: Request):
        try:
            body = await req.json()
        except Exception:
            return _err(None, -32700, "Parse error")
        rid, method, params = body.get("id"), body.get("method"), body.get("params") or {}

        if method == "tasks/get":
            task = tasks.get(params.get("id", ""))
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": task} if task else
                                {"jsonrpc": "2.0", "id": rid, "error": {"code": -32001, "message": "Task not found"}})
        if method != "message/send":
            return _err(rid, -32601, f"Method not found: {method}")

        message = params.get("message") or {}
        text = _text_of(message)
        if not text:
            return _err(rid, -32602, "text part 필요")
        context_id = message.get("contextId") or f"ctx-{uuid.uuid4().hex[:8]}"

        auth = req.headers.get("authorization", "")
        is_owner = bool(owner_token) and auth == f"Bearer {owner_token}"
        graph = owner_graph if is_owner else chat_graph

        result = await graph.ainvoke(
            {"messages": [{"role": "user", "content": text}]},
            config={"configurable": {"thread_id": context_id}},  # 같은 contextId면 대화 이어짐
        )
        answer = result["messages"][-1].content
        if not isinstance(answer, str):
            answer = " ".join(p.get("text", "") for p in answer if isinstance(p, dict))

        task = {
            "kind": "task",
            "id": f"t-{uuid.uuid4().hex[:8]}",
            "contextId": context_id,
            "status": {"state": "completed"},
            "artifacts": [{"parts": [{"kind": "text", "text": answer}]}],
            "metadata": {"caller": "owner" if is_owner else "other"},
        }
        tasks[task["id"]] = task
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": task})

    return app


def make_card(name: str, description: str, port: int, skills: list[dict]) -> dict:
    base = os.getenv("PUBLIC_URL") or f"http://localhost:{port}"
    return {
        "name": name,
        "description": description,
        "url": f"{base}/a2a",
        "version": "1.0.0",
        "capabilities": {"streaming": False},
        "defaultInputModes": ["text"],
        "defaultOutputModes": ["text"],
        "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
        "skills": skills,
    }
