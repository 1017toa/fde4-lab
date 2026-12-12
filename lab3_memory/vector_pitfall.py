"""VectorDB 메모리 주의사항 체험 (4강 p4-vector-warn · 화재 예시)

유사도 순으로만 꺼내면 '실패했던 첫 시도'가 1위로 나온다.
→ 결과(outcome) · 시간을 같이 저장하고 다시 정렬하면 해결

python -m lab3_memory.vector_pitfall
키 없이 실행 · 임베딩 대신 글자 2-gram 코사인으로 흉내
"""
import math
import sys
from collections import Counter

MEMORIES = [
    {"t": 1, "text": "불이 난 상황 → 물을 끼얹는다", "outcome": "fail"},
    {"t": 2, "text": "물 붓자 불이 폭발적으로 번짐 · 기름화재 · Gameover", "outcome": "fail"},
    {"t": 3, "text": "기름화재엔 소화기 사용 · 불 꺼짐 · 성공", "outcome": "success"},
]


def vec(s: str) -> Counter:
    s = s.replace(" ", "")
    return Counter(s[i:i + 2] for i in range(len(s) - 1))


def cos(a: Counter, b: Counter) -> float:
    dot = sum(a[k] * b[k] for k in a)
    return dot / (math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values())) or 1)


def search(query: str):
    q = vec(query)
    return sorted(MEMORIES, key=lambda m: cos(q, vec(m["text"])), reverse=True)


def search_fixed(query: str):
    """유사도 + 결과 가중치 + 최신 가중치"""
    q = vec(query)
    bonus = {"success": 0.5, "fail": -0.2}
    return sorted(MEMORIES, key=lambda m: cos(q, vec(m["text"])) + bonus[m["outcome"]] + 0.05 * m["t"], reverse=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    query = "불이 났다"
    print(f"검색어: {query}\n\n[유사도 순]")
    for m in search(query):
        print(f"  {cos(vec(query), vec(m['text'])):.2f}  ({m['t']}) {m['text']}  [{m['outcome']}]")
    print("\n[유사도 + 결과 + 시간]")
    for m in search_fixed(query):
        print(f"  ({m['t']}) {m['text']}  [{m['outcome']}]")
