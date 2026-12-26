import json
import math
import os
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import requests

from ai_trader.agents_jp import run_jp_agents
from ai_trader.agents_us import run_us_agents
from ai_trader.llm_client import LLMClient
from ai_trader.reviewer import append_decision_log, review_pending_decisions
from ai_trader.risk_guard import RiskConfig

JST = timezone(timedelta(hours=9))

# GitHub Secrets から読み込む環境変数（空白・引用符・空文字対策済み）
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().strip('"').strip("'").rstrip("/")
SUPABASE_KEY = (
    os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip().strip('"').strip("'")
    or os.getenv("SUPABASE_KEY", "").strip().strip('"').strip("'")
)
KV_TABLE = os.getenv("SUPABASE_KV_TABLE", "").strip() or "kv_store"
TARGET_MARKET = os.getenv("TARGET_MARKET", "auto").strip().lower()

# Supabase kv_store で使用するキー名
STATUS_KV_KEY = "ai_trader_last_run"
ACCOUNT_KV_KEY = "ai_trader_account_state"
HISTORY_KV_KEY = "ai_trader_history"
REVIEW_SUMMARY_KV_KEY = "ai_trader_review_summary"


def _sanitize_json_obj(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _sanitize_json_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json_obj(v) for v in obj]
    return obj


def _default_account_state(market: str) -> Dict[str, Any]:
    """シャドーモード用の初期仮想口座ステート"""
    return {
        "mode": "shadow",
        "market": market,
        "equity": 1000000.0 if market == "jp" else 10000.0,
        "currency": "JPY" if market == "jp" else "USD",
        "open_positions": [],
        "daily_pnl_pct": 0.0,
        "consecutive_losses": 0,
    }


def detect_market(now_jst: datetime) -> str:
    """現在時刻（JST）から実行対象市場を自動判定する"""
    if TARGET_MARKET in ("jp", "us"):
        return TARGET_MARKET

    hour = now_jst.hour
    # 15:00〜18:59 JST は日本株（引け後バッチ）
    if 15 <= hour <= 18:
        return "jp"
    # それ以外（夜間〜早朝）は米国株
    return "us"


def load_kv_from_supabase(key: str) -> Any:
    """Supabase REST API (kv_store: key, val) から値を取得する"""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return None

    encoded_key = urllib.parse.quote(str(key), safe="")
    endpoint = f"{SUPABASE_URL}/rest/v1/{KV_TABLE}?key=eq.{encoded_key}&select=val&limit=1"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Accept": "application/json",
        "User-Agent": "YamashishiLab/3.0",
    }

    try:
        res = requests.get(endpoint, headers=headers, timeout=10)
        if res.status_code != 200:
            print(f"[Supabase Read Error] key={key}, status={res.status_code}")
            return None
        rows = res.json()
        if isinstance(rows, list) and len(rows) > 0:
            raw_val = rows[0].get("val")
            if isinstance(raw_val, str):
                return json.loads(raw_val)
            return raw_val
    except Exception as e:
        print(f"[Supabase Read Exception] key={key}, err={e}")
    return None


def save_kv_to_supabase(key: str, payload: Any) -> bool:
    """Supabase REST API (kv_store: key, val, updated_at) へ UPSERT する"""
    if not SUPABASE_URL or not SUPABASE_KEY:
        print(f"[Info] SUPABASE_URL / KEY 未設定のため保存をスキップします: key={key}")
        return False

    endpoint = f"{SUPABASE_URL}/rest/v1/{KV_TABLE}?on_conflict=key"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
        "User-Agent": "YamashishiLab/3.0",
    }
    body = {
        "key": str(key),
        "val": json.dumps(_sanitize_json_obj(payload), ensure_ascii=False, allow_nan=False),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        res = requests.post(endpoint, headers=headers, json=body, timeout=10)
        if res.status_code in (200, 201, 204):
            print(f"[Supabase] 保存成功: key={key}")
            return True
        print(f"[Supabase Error] key={key}, status={res.status_code}, body={res.text}")
        return False
    except Exception as e:
        print(f"[Supabase Exception] key={key}, err={e}")
        return False


def main():
    now_jst = datetime.now(JST)
    market = detect_market(now_jst)

    print("=== YAMASHISHI LAB AI Trader Runner ===")
    print(f"実行時刻 (JST): {now_jst.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"対象市場: {market.upper()} (指定: {TARGET_MARKET})")
    print(f"Gemini API Key: {'設定済み' if GEMINI_API_KEY else '未設定'}")

    llm = LLMClient(api_key=GEMINI_API_KEY)
    risk_config = RiskConfig()

    # 市場別の仮想口座ステートを読み込み（未作成なら初期値で生成）
    account_key = f"{ACCOUNT_KV_KEY}_{market}"
    account_state = load_kv_from_supabase(account_key)
    if not isinstance(account_state, dict):
        account_state = _default_account_state(market)
        print(f"[Info] 初期仮想口座ステートを作成しました: key={account_key}")

    # 市場別の過去判断履歴を読み込み
    history_key = f"{HISTORY_KV_KEY}_{market}"
    review_summary_key = f"{REVIEW_SUMMARY_KV_KEY}_{market}"
    history = load_kv_from_supabase(history_key)
    if not isinstance(history, list):
        history = []

    if not llm.is_ready:
        result = {
            "market": market,
            "mode": "shadow",
            "decision": "WAIT",
            "note": "LLMClient 未初期化のため実行をスキップしました",
            "executed_at_jst": now_jst.strftime("%Y-%m-%d %H:%M:%S"),
        }
    elif market == "jp":
        print("[JP] 日本株マルチエージェント（Long / Short / PM / Risk Guard）を開始...")
        result = run_jp_agents(llm=llm, account_state=account_state, risk_config=risk_config)
        result["executed_at_jst"] = now_jst.strftime("%Y-%m-%d %H:%M:%S")
    else:
        print("[US] 米国株マルチエージェント（Long / Short / PM / Risk Guard）を開始...")
        result = run_us_agents(llm=llm, account_state=account_state, risk_config=risk_config)
        result["executed_at_jst"] = now_jst.strftime("%Y-%m-%d %H:%M:%S")

    # 過去判断の自動振り返り・採点 ＋ 今回の判断を履歴に追記
    reviewed_history, review_summary = review_pending_decisions(
        history=history,
        now_jst=now_jst,
        min_elapsed_days=3,
        threshold_pct=1.5,
    )
    updated_history = append_decision_log(reviewed_history, result, max_items=200)
    review_summary["total_logs"] = len(updated_history)
    result["review_summary"] = review_summary

    print("実行結果:")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    # 実行結果・口座ステート・履歴・採点サマリーを Supabase へ保存
    save_kv_to_supabase(STATUS_KV_KEY, result)
    save_kv_to_supabase(f"{STATUS_KV_KEY}_{market}", result)
    save_kv_to_supabase(account_key, account_state)
    save_kv_to_supabase(history_key, updated_history)
    save_kv_to_supabase(review_summary_key, review_summary)


if __name__ == "__main__":
    main()
