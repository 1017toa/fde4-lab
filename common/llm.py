"""LLM 만들기 · 진짜 모델(OpenAI 호환 주소) 또는 키 없이 도는 가짜 모델

settings.local
  LLM_MODE=real | fake          # fake면 키 없이 실행 · CI 테스트도 fake
  LLM_BASE_URL=https://openrouter.ai/api/v1   # llama.cpp · vLLM · Ollama /v1 도 그대로
  LLM_API_KEY=sk-or-...
  LLM_MODEL=openai/gpt-5.4-nano
"""
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

load_dotenv(Path(__file__).resolve().parent.parent / "settings.local")  # 키 파일 · git에 안 올라감


def llm_mode() -> str:
    return os.getenv("LLM_MODE", "fake").strip().lower()


def build_llm():
    if llm_mode() == "fake":
        return FakeOpsLLM()
    from langchain_openai import ChatOpenAI

    kwargs: dict[str, Any] = {}
    if os.getenv("LLM_DISABLE_THINKING", "").lower() in ("1", "true", "yes"):
        # Qwen 계열 로컬 모델 · 생각 모드 끄기 (4강 qwen-4-agent 예제와 같음)
        kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    return ChatOpenAI(
        base_url=os.environ["LLM_BASE_URL"],
        api_key=os.environ["LLM_API_KEY"],
        model=os.environ["LLM_MODEL"],
        temperature=0,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# 가짜 모델 · 규칙으로 답하고 도구도 부른다 (키 없이 흐름 확인 · 테스트용)
# ---------------------------------------------------------------------------
THANKS = re.compile(r"(고마워|감사|좋아요|ㅇㅋ|👍|잘 자)")


def _text(msg: BaseMessage) -> str:
    c = msg.content
    if isinstance(c, str):
        return c
    return " ".join(p.get("text", "") for p in c if isinstance(p, dict))


class FakeOpsLLM(BaseChatModel):
    """키워드를 보고 도구를 고르는 가짜 모델

    - 마지막 메시지가 도구 결과 → 결과를 요약해서 답
    - 사람 메시지 → 키워드에 맞는 도구 호출 · 없으면 짧은 답
    - 폭주 방지 규칙(RULE)이 붙어 있으면 태그로 답 ([[REACT]] · [[END]])
    """

    tool_names: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "fake-ops"

    def bind_tools(self, tools, **kwargs):
        names = [getattr(t, "name", None) or t.get("name") for t in tools]
        return self.model_copy(update={"tool_names": names})

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._answer(messages))])

    # 규칙 -----------------------------------------------------------------
    def _answer(self, messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if isinstance(last, ToolMessage):
            body = _text(last).replace("\n", " ")[:300]
            return AIMessage(content=f"[fake] {last.name} 결과 · {body}")

        text = _text(last) if isinstance(last, HumanMessage) else _text(last)
        if "Messages to summarize" in text or "Context Extraction" in text:
            return AIMessage(content="[fake 요약] 앞 대화 요약본")

        has_rule = "[[NO_REPLY]]" in text
        user = text.split("\n\n규칙:")[0].strip()

        if has_rule and THANKS.search(user):
            return AIMessage(content="[[REACT:heart]]")

        if re.search(r"(롤백|되돌려)", user) and "rollback" not in self.tool_names:
            return AIMessage(content="[fake] 롤백은 쓰기 작업이라 주인 확인이 필요해요")

        call = self._pick_tool(user)
        if call:
            return AIMessage(content="", tool_calls=[{"name": call[0], "args": call[1], "id": f"call_{uuid.uuid4().hex[:8]}"}])

        quoted = user.replace("[fake]", "").strip()[:40]
        reply = f"[fake] '{quoted}' 내용 확인했어요, 고마워요"
        if has_rule and re.search(r"(끝|마무리|됐어|정리 완료)", user):
            reply += " [[END]]"
        return AIMessage(content=reply)

    def _pick_tool(self, user: str):
        t = set(self.tool_names)
        server = (re.search(r"(web-\d+|db-\d+|api-\d+)", user) or [None])[0]
        if "rollback" in t and re.search(r"(롤백|되돌려)", user):
            commit = (re.search(r"[0-9a-f]{7}", user) or [None])[0]
            return "rollback", {"service": "api", "to_commit": commit or "7be03d1"}
        # 숙제(hw_zabbix) MCP 도구 · 도구 이름이 있을 때만 (ops/dev agent 에는 영향 없음)
        host = (re.search(r"(chwijung-ec2|tencent-lighthouse|chwimong-web)", user) or [None])[0]
        if "metric_trend" in t and re.search(r"(추이|언제부터|흐름)", user):
            return "metric_trend", {"host": host or "chwijung-ec2"}
        if "web_checks" in t and re.search(r"(접속|응답|사이트|웹)", user):
            return "web_checks", {}
        if "backend_errors" in t and re.search(r"(에러|오류|로그)", user):
            return "backend_errors", {"hours": 1}
        if "current_problems" in t and re.search(r"(장애|문제|알람|이상)", user):
            return "current_problems", {"host": host or ""}
        if "host_overview" in t and re.search(r"(상태|자원|메모리|CPU|cpu|디스크|컨테이너)", user):
            return "host_overview", {"host": host or "chwijung-ec2"}
        if "list_hosts" in t and re.search(r"(호스트|목록)", user):
            return "list_hosts", {}
        if "remember" in t and re.search(r"기억해", user):
            return "remember", {"fact": user.replace("기억해", "").strip(" .줘")}
        if "recall" in t and re.search(r"(기억|뭐였|지난번)", user):
            return "recall", {"query": user}
        if "write_notes" in t and re.search(r"메모(에|해)", user):
            return "write_notes", {"content": user}
        if "read_notes" in t and re.search(r"메모", user):
            return "read_notes", {}
        if "read_logs" in t and re.search(r"(로그|에러|원인)", user):
            return "read_logs", {"server": server or "api-1"}
        if "list_deploys" in t and re.search(r"(배포)", user):
            return "list_deploys", {}
        if "get_server_status" in t and re.search(r"(상태|장애|서버)", user):
            return "get_server_status", {"server": server or "all"}
        if "list_commits" in t and re.search(r"(커밋|변경)", user):
            return "list_commits", {}
        return None

    @property
    def _identifying_params(self) -> dict:
        return {"tools": json.dumps(self.tool_names)}
