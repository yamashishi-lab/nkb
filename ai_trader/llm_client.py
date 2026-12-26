import json
import os
import re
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
    """AI Trader 用の Gemini API 共通ラッパー"""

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
    ) -> Dict[str, Any]:
        """JSON オブジェクト応答を強制して呼び出す"""
        if not _HAS_GENAI:
            return {"ok": False, "error": "google-genai package is not installed", "data": None}
        if not self.api_key:
            return {"ok": False, "error": "GEMINI_API_KEY is not set", "data": None}
        if self._client is None:
            return {"ok": False, "error": "Failed to initialize Gemini client", "data": None}

        try:
            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=float(temperature),
                response_mime_type="application/json",
            )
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
                "data": parsed,
            }
        except Exception as e:
            return {
                "ok": False,
                "error": f"{type(e).__name__}: {str(e)[:240]}",
                "data": None,
            }
