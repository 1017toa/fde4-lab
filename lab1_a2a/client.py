"""A2A 클라이언트 · Agent Card로 찾고 → message/send로 묻기

python -m lab1_a2a.client http://localhost:9001 "api-1 지금 상태 어때?"
python -m lab1_a2a.client http://localhost:9001 "api-1 롤백해줘" --owner   # 주인 토큰으로
"""
import os
import sys
import uuid

import httpx


def fetch_card(base: str) -> dict:
    """찾는 방법 1 · Well-Known URI"""
    r = httpx.get(f"{base.rstrip('/')}/.well-known/agent-card.json", timeout=10)
    r.raise_for_status()
    return r.json()


def send(card: dict, text: str, context_id: str | None = None, token: str | None = None, timeout: float = 120) -> dict:
    """Agent Card의 url로 JSON-RPC message/send · 결과 Task 반환"""
    body = {
        "jsonrpc": "2.0", "id": 1, "method": "message/send",
        "params": {"message": {
            "role": "user", "messageId": f"m-{uuid.uuid4().hex[:8]}",
            "contextId": context_id,
            "parts": [{"kind": "text", "text": text}],
        }},
    }
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = httpx.post(card["url"], json=body, headers=headers, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return data["result"]


def answer_of(task: dict) -> str:
    return "\n".join(p["text"] for a in task.get("artifacts", []) for p in a["parts"] if p.get("kind") == "text")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 2:
        sys.exit(__doc__)
    base, text = args[0], args[1]
    card = fetch_card(base)
    print(f"[card] {card['name']} · {card['description']} · skills={[s['name'] for s in card['skills']]}")
    token = os.getenv("OWNER_TOKEN") if "--owner" in sys.argv else None
    task = send(card, text, token=token)
    print(f"[task] {task['id']} · {task['status']['state']} · caller={task['metadata']['caller']}")
    print(answer_of(task))
