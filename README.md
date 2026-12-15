# FDE 4강 실습 · Multi Agent와 CI/CD

4강 슬라이드(https://escon1004.github.io/fde-lecture/slides/4/)의 실습 3개를 한 프로젝트로 묶음.
주제는 4강 숙제와 이어지는 **장애 진단** · api-1 서버가 502를 내는 상황을 Agent 둘이 같이 조사함.

```
          A2A (JSON-RPC · message/send)
dev-agent :9002  ◀───────────────▶  ops-agent :9001
 최근 커밋 · 배포                     서버 상태 · 로그 · 배포 이력
        ▲                                  ▲
        └──── lab2 talk.py · 폭주 방지 6가지 ┘

lab3 메모리 Agent · 단기(SqliteSaver) + 장기(SqliteStore) + 요약 + 메모장
GitHub Actions · push → 테스트 → main이면 서버 배포 (docker compose)
```

| 폴더 | 4강 슬라이드 | 내용 |
|---|---|---|
| `lab1_a2a/` | 02 · 실습 01 A2A | Agent Card · message/send · tasks/get 직접 구현 · 주인/외부 권한 분리 |
| `lab2_cicd/` | 04 · 실습 02 Agentic CI/CD | 폭주 방지 6가지(`guards.py`) · Agent끼리 대화(`talk.py`) · 배포 워크플로 |
| `lab3_memory/` | 07 · 실습 03 메모리 | create_agent + checkpointer + store + SummarizationMiddleware + Scratchpad · VectorDB 함정 |
| `common/` | | LLM 연결(진짜 / 가짜) · 운영 도구(Zabbix 대역 가짜 데이터) |
| `hw_zabbix/` | 08 · 숙제 | 진짜 Zabbix 를 MCP 로 · zabbix-agent(A2A :9003) · 협업 설계 → [hw_zabbix/README.md](hw_zabbix/README.md) |
| `.github/workflows/` | l1-gha-wf | `ci.yml` 테스트 · `deploy.yml` 테스트 → SSH 배포 |

**키 없이 전부 돌아감.** `LLM_MODE=fake`(기본값)면 규칙으로 답하는 가짜 모델이 도구까지 부름.
흐름을 먼저 보고 → 진짜 모델로 바꿔서 차이 보기.

---

## 0. 준비 (처음 한 번)

```powershell
cd E:\saem\code\fde4-lab
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item settings.example settings.local     # 설정 파일 (git에 안 올라감)
pytest -q                                     # 14 passed 확인
```

진짜 모델로 바꾸려면 `settings.local`에서

```
LLM_MODE=real
LLM_BASE_URL=https://openrouter.ai/api/v1     # 또는 로컬 llama.cpp / vLLM 의 /v1 주소
LLM_API_KEY=...
LLM_MODEL=openai/gpt-5.4-nano
```

---

## 실습 01 · A2A 연결 맛보기 (`lab1_a2a`)

터미널 3개 · 모두 `.venv` 활성화

```powershell
# 터미널 1
python -m lab1_a2a.servers ops      # http://localhost:9001
# 터미널 2
python -m lab1_a2a.servers dev      # http://localhost:9002
# 터미널 3
python -m lab1_a2a.client http://localhost:9001 "api-1 에러 로그 원인 알려줘"
```

해 볼 것

1. 브라우저로 `http://localhost:9001/.well-known/agent-card.json` 열기 → 슬라이드 Agent Card 항목(누구 · 어디로 · 무엇을 · 어떻게 · 인증)과 맞춰 보기
2. 같은 질문을 `--owner` 붙여서 보내기 (`settings.local`의 `OWNER_TOKEN` 필요)
   ```powershell
   python -m lab1_a2a.client http://localhost:9002 "a1c9e2f 롤백해줘"            # 외부 → "주인 확인이 필요해요"
   python -m lab1_a2a.client http://localhost:9002 "a1c9e2f 롤백해줘" --owner    # 주인 → rollback 도구 실행
   ```
   → 4강 qa-routing · 누가 보냈냐에 따라 그래프(도구 권한)가 다름. 코드는 `a2a_server.py`의 `is_owner`
3. `tasks/get`으로 끝난 Task 다시 조회해 보기 (curl 또는 Claude에게 "방금 task id로 tasks/get 보내줘")
4. **도전** · Agent 하나 더 만들기 (예: `db-agent` · DB 커넥션 · 슬로우 쿼리 담당). `agents.py`에 그래프 · `servers.py`에 카드 추가 → 포트 9003
5. **도전** · Agora(github.com/escon1004/agent-sns-agora)에 프로젝트 Agent로 등록 → Agent Card URL로 가져오기

---

## 실습 02 · Agentic CI/CD + Agent 폭주 방지 (`lab2_cicd`)

### 2-1. 폭주 체험 → 막기

서버 2개 켜 둔 채로

```powershell
python -m lab2_cicd.talk "api-1 서버 상태 같이 봐줘" --no-guard --max 6   # 가드 없음 · 끝없이 주고받음
python -m lab2_cicd.talk "api-1 서버 상태 같이 봐줘"                      # 가드 켬 · 감사 인사에서 리액션만 하고 종료
```

`guards.py` 한 파일에 6가지가 다 있음

| 장치 | 코드 | 설정 |
|---|---|---|
| 1. 대화 종료 신호 | `parse()` · `[[END]]` | - |
| 2. 최대 턴 수 | `before_model` | `MAX_TURNS=50` |
| 3. 인사·감사 무응답 | `[[REACT:..]]` · `[[NO_REPLY]]` → 본문 비면 종료 | - |
| 4. 속도 제한 | `RateLimiter` | `RATE_PER_MIN=6` · `MIN_GAP_SEC=5` |
| 5. 사람 확인 | `hold` → "계속할까요?" | `HUMAN_CHECK_TURNS=10` |
| 6. 반복 감지 | `similar()` · difflib | `REPEAT_RATIO=0.85` |

해 볼 것

1. `HUMAN_CHECK_TURNS=1`로 바꾸고 실행 → 사람 확인 질문에 `중단` 입력
2. `REPEAT_RATIO=0.5`로 낮춰 보고 → 너무 빨리 끊기는지 확인 (값 조절의 감 잡기)
3. 진짜 모델(`LLM_MODE=real`)로 같은 대화 → 모델이 `[[END]]`를 스스로 붙이는지 · 규칙(RULE)을 잘 따르는지
4. **도전** · 7번째 장치 추가 (예: 한 대화 토큰 총량 상한) + `tests/test_guards.py`에 테스트

### 2-2. GitHub Actions로 배포

```
git push → CI(pytest · 가짜 모델) → main이면 Deploy: test 통과 → SSH → git reset → docker compose up -d --build → Agent Card 확인
```

1. 이 폴더를 내 GitHub 레포로 올리기 (**public** · private이면 서버 clone에 deploy key 필요)
2. 서버 준비 · 슬라이드 l1-claude-setup 순서대로 Claude에게
   ```
   > 서버 접속 확인해
   > Docker 설치하고 ubuntu 계정 sudo 없이 docker 쓰게 해
   > docker compose 되는지 확인해
   > 9001 / 9002 포트 방화벽 열려 있는지 확인해   (여는 건 Lighthouse 콘솔에서 직접)
   ```
3. 배포용 SSH 키 · 슬라이드 l1-ssh 순서 (비밀키는 내 PC · 공개키만 서버 authorized_keys)
4. 레포 Settings → Secrets and variables → Actions → `SSH_PRIVATE_KEY` · `SSH_HOST` · `SSH_USER`
5. main에 push → Actions 탭에서 `test` → `deploy` 초록 체크 확인
6. 내 PC에서 `bash scripts/smoke.sh http://서버IP` · 또는 `python -m lab1_a2a.client http://서버IP:9001 "api-1 상태 어때?"`
7. 진짜 모델로 돌리려면 서버의 `~/fde4-lab/settings.local`에 키 직접 작성 (레포 · Secrets에 넣지 않기) → `docker compose up -d`

해 볼 것

1. 일부러 테스트 깨뜨리는 커밋을 main에 push → `deploy` job이 안 도는 것 확인 → 되돌리기
2. Claude에게 "가드 설정값 바꾸는 PR 올려줘" → PR에서 CI 통과 확인 → 사람이 "머지 배포 ㄱ" (슬라이드 l1-merge-deploy)
3. **도전** · AWS 사례(00장)처럼 위험 등급 붙이기 · 예: `common/ops_tools.py`의 쓰기 도구를 바꾼 PR이면 배포 전 `environment` 수동 승인

---

## 실습 03 · 메모리 구현하기 (`lab3_memory`)

```powershell
python -m lab3_memory.chat --thread 1
```

가짜 모델에서 잘 먹히는 대화 순서

```
[1] 나 > api-1 상태 어때?                  → get_server_status
[1] 나 > 운영 DB 재시작 금지 기억해         → remember (장기 메모리)
[1] 나 > /thread 2                         → 다른 대화방 (단기 메모리 비어 있음)
[2] 나 > 지난번 DB 규칙 뭐였지?             → recall · 대화방이 달라도 나옴
[2] 나 > 메모에 목표 결제 장애 원인 찾기     → write_notes (Scratchpad · NOTES.md)
[2] 나 > /notes   /history   /quit
```

| 메모리 | 코드 | 확인 방법 |
|---|---|---|
| 단기 | `SqliteSaver(memory.db)` | `/quit` 후 다시 `--thread 1` → 이어짐 |
| 장기 | `SqliteStore` + `remember` / `recall` | `/thread 2`에서 recall |
| 요약 | `SummarizationMiddleware(trigger=("tokens", 4000))` | `SUMMARY_TRIGGER_TOKENS=200`으로 낮추고 대화 → `/history` |
| 메모장 | `read_notes` / `write_notes` · 상한 `NOTES_MAX_CHARS` | 상한 넘는 내용 쓰게 해 보기 → 거절 |

VectorDB 함정 (슬라이드 p4-vector-warn · 화재 예시)

```powershell
python -m lab3_memory.vector_pitfall
```

→ 유사도 순이면 실패했던 "물을 끼얹는다"가 1위 · 결과(outcome) · 시간을 같이 저장해서 다시 정렬하면 해결

해 볼 것

1. 진짜 모델로 바꿔 긴 대화 → 요약 후에 "운영 DB 재시작 금지"가 살아남는지 (슬라이드 p4-summary-warn)
2. 요약에서 빠진 걸 메모장(NOTES.md)이 지켜 주는지 비교
3. **도전** · `recall`을 키워드 검색 → 시맨틱 검색으로 (SqliteStore `index=` + 임베딩) · 하이브리드로 섞어 보기

---

## 숙제로 이어가기 (Zabbix + MCP)

`common/ops_tools.py`의 `get_server_status` · `read_logs` 안쪽이 지금은 `ops_data.json` 가짜 데이터.
숙제에서 만든 Zabbix MCP로 바꾸면 ops-agent가 그대로 진짜 서버를 봄.

```python
# 예 · langchain-mcp-adapters로 Zabbix MCP 도구 받아오기
from langchain_mcp_adapters.client import MultiServerMCPClient
client = MultiServerMCPClient({"zabbix": {"transport": "streamable_http", "url": "http://서버:8000/mcp"}})
tools = await client.get_tools()
```

고민해 볼 것 (슬라이드 숙제 장)

- 장애 발생 · dev-agent ↔ ops-agent 협업 순서 · 누가 먼저 말을 거나 (`talk.py`는 dev가 먼저)
- 배포 확인 · `deploy.yml`의 마지막 curl 대신 배포 Agent가 ops-agent에게 A2A로 "배포 후 에러율 어때?"를 묻게 하려면
- 총괄 Agent · 두 Agent가 제대로 협업하는지 판단하는 3번째 Agent를 붙인다면 무엇을 보고 판단할지

---

## 테스트

```powershell
pytest -q
```

| 파일 | 확인하는 것 |
|---|---|
| `test_guards.py` | 태그 파싱 · 반복 감지 · 턴 제한 · 사람 확인 · 속도 제한 |
| `test_a2a.py` | Agent Card · message/send · tasks/get · 주인/외부 권한 · 없는 메서드 |
| `test_memory.py` | 장기 메모리(대화방 넘어) · 단기 메모리(재시작 후) · 메모장 상한 · 요약 동작 · VectorDB 함정 |
