import os

os.environ["LLM_MODE"] = "fake"  # CI · 로컬 테스트 모두 키 없이
os.environ["OWNER_TOKEN"] = "test-owner-token"
