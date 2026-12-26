import json
import os
import random
import re
import time
from typing import Any, Dict, Optional

try:
    from google import genai
    from google.genai import types
    _HAS_GENAI = True
except Exception:
    genai = None
    types = None
    _HAS_GENAI = False

DEFAULT_MODEL = os.getenv("AI_TRADER_GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"

# 一時エラー判定用キーワード
_RETRYABLE_KEYWORDS = (
    "503",
    "unavailable",
    "429",
    "resource_exhausted",
    "rate limit",
    "high demand",
    "deadline exceeded",
    "timed out",
    "timeout",
    "connection reset",
)


def _is_retryable_error(err_msg: str) -> bool:
    s = (err_msg or "").lower()
    return any(k in s for k in _RETRYABLE_KEYWORDS)


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    """応答文字列から JSON オブジェクトを安全に取り出す"""
    if not text:
        return None
    s = text.strip()
    try:
        parsed = json.loads(s)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    # ```json ... ``` ブロックの救済
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, flags=re.DOTALL | re.IGNORECASE)
    if m:
        try:
            parsed = json.loads(m.group(1))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    # 最初と最後の波括弧での救済
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            parsed = json.loads(s[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None


class LLMClient:
    """AI Trader 用の Gemini API 共通ラッパー（自動リトライ対応）"""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = (api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")).strip()
        self.model = (model or DEFAULT_MODEL).strip()
        self._client = None
        if _HAS_GENAI and self.api_key:
            try:
                self._client = genai.Client(api_key=self.api_key)
            except Exception:
                self._client = None

    @property
    def is_ready(self) -> bool:
        return self._client is not None

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_retries: int = 3,
        base_delay: float = 2.0,
    ) -> Dict[str, Any]:
        """JSON オブジェクト応答を強制して呼び出す（503 / 429 は自動リトライ）"""
        if not _HAS_GENAI:
            return {"ok": False, "error": "google-genai package is not installed", "data": None}
        if not self.api_key:
            return {"ok": False, "error": "GEMINI_API_KEY is not set", "data": None}
        if self._client is None:
            return {"ok": False, "error": "Failed to initialize Gemini client", "data": None}

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=float(temperature),
            response_mime_type="application/json",
        )

        last_error = ""
        attempts = max(1, int(max_retries) + 1)

        for attempt in range(attempts):
            try:
                resp = self._client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=config,
                )
                raw_text = (getattr(resp, "text", None) or "").strip()
                parsed = _extract_json_block(raw_text)
                if parsed is None:
                    return {
                        "ok": False,
                        "error": "Failed to parse JSON from model response",
                        "raw": raw_text[:500],
                        "data": None,
                    }
                return {
                    "ok": True,
                    "error": None,
                    "model": self.model,
                    "attempts": attempt + 1,
                    "data": parsed,
                }
            except Exception as e:
                last_error = f"{type(e).__name__}: {str(e)[:240]}"
                if attempt < attempts - 1 and _is_retryable_error(last_error):
                    wait_sec = base_delay * (2 ** attempt) + random.uniform(0.2, 0.8)
                    print(f"[LLM Retry] 一時エラー検知 ({attempt + 1}/{max_retries})。{wait_sec:.1f}秒後に再試行します...")
                    time.sleep(wait_sec)
                    continue
                return {
                    "ok": False,
                    "error": last_error,
                    "attempts": attempt + 1,
                    "data": None,
                }

        return {
            "ok": False,
            "error": last_error or "Unknown error",
            "attempts": attempts,
            "data": None,
        }
