import json
import math
import os
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import requests

from ai_trader.agents_jp import run_jp_agents
from ai_trader.agents_us import run_us_agents
from ai_trader.llm_client import LLMClient
from ai_trader.reviewer import (
    append_decision_log,
    review_pending_decisions,
    settle_account_from_reviews,
)
from ai_trader.risk_guard import build_stage_risk_config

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
        "last_pnl_date": datetime.now(JST).strftime("%Y-%m-%d"),
        "consecutive_losses": 0,
        "last_loss_at_jst": "",
    }


def detect_market(now_jst: datetime) -> str:
    """現在時刻（JST）から実行対象市場を自動判定する"""
    if TARGET_MARKET in ("jp", "us"):
        return TARGET_MARKET
    hour = now_jst.hour
    if 15 <= hour <= 18:
        return "jp"
    return "us"


def load_kv_from_supabase(key: str) -> Any:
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


def _register_new_open_positions(
    account_state: Dict[str, Any],
    result: Dict[str, Any],
    history_logs: List[Dict[str, Any]],
) -> None:
    """今回承認された BUY / SHORT シグナルを仮想保有リストへ登録する"""
    executed_at = str(result.get("executed_at_jst") or "")
    market = str(result.get("market") or "us").lower()
    open_positions = [p for p in (account_state.get("open_positions") or []) if isinstance(p, dict)]
    held_syms = {str(p.get("symbol") or "").upper() for p in open_positions}
    price_map = result.get("price_map") if isinstance(result.get("price_map"), dict) else {}

    entry_price_by_id = {
        str(r.get("id") or ""): float(r.get("entry_price") or 0.0)
        for r in history_logs
        if isinstance(r, dict) and r.get("entry_price")
    }

    for dec in (result.get("decisions") or []):
        if not isinstance(dec, dict):
            continue
        action = str(dec.get("decision") or "WAIT").upper()
        sym = str(dec.get("symbol") or "").upper()
        pos_val = float(dec.get("position_value") or 0.0)
        if action not in ("BUY", "SHORT") or not dec.get("approved") or not sym or pos_val <= 0:
            continue
        if sym in held_syms:
            continue
        rec_id = f"{market}:{executed_at[:19]}:{sym}:{action}"
        entry_px = entry_price_by_id.get(rec_id) or float(price_map.get(sym) or 0.0)
        open_positions.append({
            "entry_id": rec_id,
            "symbol": sym,
            "side": "LONG" if action == "BUY" else "SHORT",
            "action": action,
            "entry_price": round(entry_px, 2) if entry_px > 0 else 0.0,
            "position_value": round(pos_val, 2),
            "stop_loss_pct": float(dec.get("stop_loss_pct") or 0.0),
            "opened_at_jst": executed_at,
        })
        held_syms.add(sym)

    account_state["open_positions"] = open_positions


def main():
    now_jst = datetime.now(JST)
    market = detect_market(now_jst)

    print("=== YAMASHISHI LAB AI Trader Runner ===")
    print(f"実行時刻 (JST): {now_jst.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"対象市場: {market.upper()} (指定: {TARGET_MARKET})")
    print(f"Gemini API Key: {'設定済み' if GEMINI_API_KEY else '未設定'}")

    llm = LLMClient(api_key=GEMINI_API_KEY)

    account_key = f"{ACCOUNT_KV_KEY}_{market}"
    history_key = f"{HISTORY_KV_KEY}_{market}"
    review_summary_key = f"{REVIEW_SUMMARY_KV_KEY}_{market}"

    account_state = load_kv_from_supabase(account_key)
    if not isinstance(account_state, dict):
        account_state = _default_account_state(market)
        print(f"[Info] 初期仮想口座ステートを作成しました: key={account_key}")

    history = load_kv_from_supabase(history_key)
    if not isinstance(history, list):
        history = []

    # 1) 先に過去判断の自動採点・仮想口座決済を実行（最新残高と学習フィードバックを反映するため）
    reviewed_history, review_summary = review_pending_decisions(
        history=history,
        now_jst=now_jst,
        min_elapsed_days=3,
        threshold_pct=1.5,
    )
    account_state = settle_account_from_reviews(reviewed_history, account_state, now_jst=now_jst)

    stage_cfg, _ = build_stage_risk_config(float(account_state.get("equity") or 0.0), market)
    print(
        f"資金ステージ: {stage_cfg.stage} / 資産: {account_state.get('equity')} {account_state.get('currency')} "
        f"/ 保有: {len(account_state.get('open_positions') or [])}銘柄"
    )

    # 2) エージェント実行（複数銘柄スキャン ＋ 過去採点フィードバック注入）
    if not llm.is_ready:
        result = {
            "market": market,
            "mode": "shadow",
            "stage": stage_cfg.stage,
            "decision": "WAIT",
            "symbol": "",
            "position_value": 0.0,
            "decisions": [],
            "price_map": {},
            "note": "LLMClient 未初期化のため実行をスキップしました",
            "executed_at_jst": now_jst.strftime("%Y-%m-%d %H:%M:%S"),
        }
    elif market == "jp":
        print("[JP] 日本株マルチ銘柄エージェント（Long / Short / PM / Stage Risk Guard）を開始...")
        result = run_jp_agents(
            llm=llm,
            account_state=account_state,
            risk_config=stage_cfg,
            review_summary=review_summary,
            recent_history=reviewed_history,
        )
        result["executed_at_jst"] = now_jst.strftime("%Y-%m-%d %H:%M:%S")
    else:
        print("[US] 米国株マルチ銘柄エージェント（Long / Short / PM / Stage Risk Guard）を開始...")
        result = run_us_agents(
            llm=llm,
            account_state=account_state,
            risk_config=stage_cfg,
            review_summary=review_summary,
            recent_history=reviewed_history,
        )
        result["executed_at_jst"] = now_jst.strftime("%Y-%m-%d %H:%M:%S")

    # 3) 今回の判断を履歴へ追記し、承認された銘柄を仮想保有リストへ登録
    updated_history = append_decision_log(
        reviewed_history,
        result,
        max_items=200,
        price_map=result.get("price_map"),
    )
    _register_new_open_positions(account_state, result, updated_history)

    review_summary["total_logs"] = len(updated_history)
    result["review_summary"] = review_summary

    # Supabase 保存サイズ節約のため実行結果から巨大な price_map は除去
    result_for_save = {k: v for k, v in result.items() if k != "price_map"}

    print("実行結果:")
    print(json.dumps(result_for_save, ensure_ascii=False, indent=2))

    # 4) 5キー保存
    save_kv_to_supabase(STATUS_KV_KEY, result_for_save)
    save_kv_to_supabase(f"{STATUS_KV_KEY}_{market}", result_for_save)
    save_kv_to_supabase(account_key, account_state)
    save_kv_to_supabase(history_key, updated_history)
    save_kv_to_supabase(review_summary_key, review_summary)


if __name__ == "__main__":
    main()
