# 4강 숙제 · Zabbix + MCP · Agent 협업 설계

| 숙제 | 한 것 | 파일 |
|---|---|---|
| 01 서버에 Zabbix 설치·로그 수집 | 텐센트 Lighthouse 에 Zabbix 7.0 LTS(Docker compose). 감시 대상 3개: 텐센트 자신, 취몽 운영 EC2(agent2 active+PSK), 취몽 외부 응답(웹 시나리오) | 서버 `~/zabbix/` (레포 밖) |
| 02 Zabbix 정보를 MCP 로 | `zabbix-mcp` · 읽기 도구 6개 | `mcp_server.py`, `zabbix_api.py` |
| 03 서버 안 Agent 가 Zabbix 확인 | `zabbix-agent` (A2A :9003, 서버 자신에서만) · 도구를 MCP 로 받아 씀 | `agent.py`, `lab1_a2a/servers.py` |
| 04 다른 진단 로그도 MCP 로 | `ops-logs` · EC2 안쪽 상태, 백엔드 오류 요약, DB 느린 쿼리. **출처마다 따로 켬 (기본 꺼짐)** | `ops_logs.py` |

```
[취몽 EC2] agent2 ──active·PSK──▶ [텐센트] Zabbix 서버 ◀── 웹 시나리오(1분) ── chwimong.com · back.chwimong.com/health
                                        │ API (읽기 전용 계정 mcp-reader)
                                        ▼
                         zabbix-mcp :8765 ──┐
   CloudWatch · SSM · DB (켤 때만) ── ops-logs :8766 ──┤ MCP (streamable-http, compose 안 네트워크)
                                                   ▼
                                 zabbix-agent :9003 (A2A) ◀── dev-agent · 사람 · (총괄 Agent)
```

## MCP 도구

| 서버 | 도구 | 언제 |
|---|---|---|
| zabbix | `list_hosts` | 어떤 서버가 있는지 |
| | `current_problems(host)` | 지금 장애가 있는지 |
| | `host_overview(host)` | 자원(CPU·메모리·디스크·부하)과 컨테이너 상태 |
| | `metric_trend(host, key, hours)` | 언제부터 나빠졌는지 (최소·평균·최대·12구간) |
| | `web_checks()` | 사용자가 접속되는지 (상태 코드·응답 시간) |
| | `recent_events(hours)` | 지나간 문제(해결된 것 포함) · 배포 직후 이상 |
| ops-logs | `ec2_diagnose()` | 지표로 안 보이는 서버 안쪽 (메모리 상위 프로세스·OOM·재시작) |
| | `backend_errors(hours)` | 어떤 오류가 늘었는지 (모양별 개수 + 가린 예시) |
| | `db_slow_queries()` | 느린 게 DB 쪽인지 |

## 안전장치

- **읽기 전용 두 겹**: Zabbix 사용자 `mcp-reader`(읽기 권한·웹 로그인 금지) + 코드의 메서드 허용 목록(`*.get` 만). 쓰기 시도는 둘 다에서 거절
- **조치 없음**: Agent 에 쓰기 도구가 없음. 재시작·롤백은 사람이 취몽 SSM 레버(`Chwijung-*`)로
- **운영 데이터는 단계적으로**: `ops-logs` 출처는 기본 꺼짐. 켜도 원문 대신 요약·가림(이메일·UUID·JWT·IP·전화번호)
- **포트**: MCP 는 compose 안에서만, Agent 는 `127.0.0.1:9003`. 클라우드 방화벽에 새로 연 것 없음
- **비밀값**: 토큰·DSN 은 서버 `settings.local` 에만 (레포·Secrets 에 없음)

## 고민해 보기

### 1. 장애가 나면 · 개발 Agent ↔ Zabbix Agent

역할을 겹치지 않게 나눈다. **zabbix-agent 는 사실(언제·어디서·얼마나), dev-agent 는 원인 후보(무엇이 바뀌었나)**.

```
트리거(예: backend 응답 실패 3분) ─▶ zabbix-agent
  1. current_problems → host_overview → metric_trend 로 "시작 시각 T, 영향 범위, 수치" 확정
  2. dev-agent 에게 A2A: "T±30분 사이 배포·커밋 있었나? 장애 요약: …" (contextId = 장애 ID)
dev-agent
  3. list_deploys · list_commits 로 T 직전 변경 찾고 '바뀐 파일·의심 이유' 답
zabbix-agent
  4. 두 사실을 맞춰 봄: 배포 시각 ≈ 지표가 꺾인 시각인가? → 원인 후보 1~2개 + 근거
  5. 사람에게: "사람 승인 필요: Chwijung-Rollback backend <이전 태그>" 처럼 레버 제안만
```

규칙
- 주장마다 도구 근거(수치·시각·커밋 해시)를 붙인다. 근거 없는 주장은 상대가 되묻는다
- 서로 상대 영역을 추측하지 않는다 (zabbix-agent 는 코드를, dev-agent 는 지표를 말하지 않음)
- 같은 장애는 같은 contextId 로 이어서, 대화가 장애 단위로 묶이게
- 왕복 상한·반복 감지·사람 확인은 실습 02 의 폭주 방지 6가지(`lab2_cicd/guards.py`)를 그대로 적용

### 2. 배포하면 · 배포 Agent ↔ Zabbix Agent (정상 배포 확인)

배포 성공(`deploy ok`)은 "컨테이너가 떴다"까지만 말해 준다. 사용자 입장에서 정상인지는 배포 전후 비교로 본다.

| 시점 | 배포 Agent | zabbix-agent 가 보는 것 |
|---|---|---|
| 배포 직전 | 기준 시각 B 기록, "기준값 찍어 줘" | `web_checks`, `metric_trend`(메모리·CPU 30분), `backend_errors(1)` |
| 배포 후 5분 | "빠른 확인" | 컨테이너 재시작 수, 웹 실패 0, 응답 시간 |
| 배포 후 30분 | "관찰 끝, 판정" | 기준 대비: 5xx 수, 응답 시간(2배 넘나), 메모리 추세(계속 오르나), 새 오류 모양 |

판정은 셋 중 하나로만: **정상 / 의심(사람 확인) / 실패(롤백 제안)**. 기준값을 숫자로 미리 정해 둔다 (예: 5xx 가 기준의 3배 이상, 응답 시간 2배 이상, 메모리 85% 접근이면 의심). 실패여도 롤백은 사람이 승인.
GitHub Actions 쪽에서는 `deploy` 뒤에 `verify` job 을 두고 zabbix-agent 에 A2A 로 묻는 형태가 자연스럽다.

### 3. 둘이 제대로 협업하는지 판단하는 총괄 Agent

총괄 Agent 는 일을 직접 하지 않고 **대화를 감독**한다.

- **진행 관리**: 장애·배포 이벤트마다 대화(contextId)를 열고, 누구에게 먼저 물을지 정함. 시간 상한(예: 10분)·왕복 상한을 넘으면 사람에게 넘김
- **근거 검사**: 결론에 쓰인 수치·시각을 같은 MCP 도구로 다시 불러 대조 (Agent 가 숫자를 지어내지 않았나)
- **모순 검사**: "배포 없음"(dev) vs "컨테이너 재시작"(zabbix) 같은 충돌을 찾아 되묻기
- **수렴 검사**: 같은 도구를 같은 인자로 반복 호출, 같은 말 반복(guards 의 반복 감지) → 막힌 것으로 보고 사람 호출
- **사후 채점**: 장애가 끝나면 대화 기록을 루브릭으로 채점 (근거 인용률, 첫 정확한 원인 후보까지 걸린 시간, 불필요한 도구 호출, 사람 개입 횟수). 점수가 낮은 패턴은 프롬프트·도구 설명 수정 PR 로

판단 기준을 총괄 Agent 의 감(LLM 판단)에만 맡기지 않고, 위 항목 중 셀 수 있는 것(시간·왕복 수·근거 대조 일치율)은 코드로 잰다.

## 실행

```bash
# 서버에서 (GitHub Actions 배포가 자동으로 함)
docker compose up -d --build
# zabbix-agent 에 묻기 (서버 안에서만)
python -m lab1_a2a.client http://127.0.0.1:9003 "지금 장애 있어?"
```

모델은 `settings.local` 의 `LLM_MODE` 를 따름 (기본 fake: 키 없이 도구 호출 흐름만, `real`: OpenAI 호환 모델).
