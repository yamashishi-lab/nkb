import os
import json
import math
import requests
from datetime import datetime, timezone, timedelta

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

# 実行ステータス・履歴を保存する Supabase のキー名
STATUS_KV_KEY = "ai_trader_last_run"


def _sanitize_json_obj(obj):
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _sanitize_json_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json_obj(v) for v in obj]
    return obj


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


def save_status_to_supabase(payload: dict) -> bool:
    """Supabase REST API (kv_store: key, val, updated_at) へ実行結果を UPSERT する"""
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("[Info] SUPABASE_URL / KEY 未設定のため保存をスキップします。")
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
        "key": STATUS_KV_KEY,
        "val": json.dumps(_sanitize_json_obj(payload), ensure_ascii=False, allow_nan=False),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        res = requests.post(endpoint, headers=headers, json=body, timeout=10)
        if res.status_code in (200, 201, 204):
            print(f"[Supabase] 保存成功: key={STATUS_KV_KEY}")
            return True
        print(f"[Supabase Error] status={res.status_code}, body={res.text}")
        return False
    except Exception as e:
        print(f"[Supabase Exception] {e}")
        return False


def run_jp_cycle(now_jst: datetime) -> dict:
    """日本株専用サイクル（Phase 1 最小スタブ）"""
    print("[JP] 日本株専用エージェント（yfinance 日足ベース）を開始...")
    # ここに今後 agents_jp.py の呼び出しを追加
    return {
        "market": "jp",
        "mode": "shadow",
        "data_source": "yfinance",
        "decision": "WAIT",
        "note": "JP最小構成の稼働テスト完了",
        "executed_at_jst": now_jst.strftime("%Y-%m-%d %H:%M:%S"),
    }


def run_us_cycle(now_jst: datetime) -> dict:
    """米国株専用サイクル（Phase 1 最小スタブ）"""
    print("[US] 米国株専用エージェントを開始...")
    # ここに今後 agents_us.py の呼び出しを追加
    return {
        "market": "us",
        "mode": "shadow",
        "data_source": "moomoo_or_yfinance",
        "decision": "WAIT",
        "note": "US最小構成の稼働テスト完了",
        "executed_at_jst": now_jst.strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    now_jst = datetime.now(JST)
    market = detect_market(now_jst)

    print("=== YAMASHISHI LAB AI Trader Runner ===")
    print(f"実行時刻 (JST): {now_jst.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"対象市場: {market.upper()} (指定: {TARGET_MARKET})")
    print(f"Gemini API Key: {'設定済み' if GEMINI_API_KEY else '未設定'}")

    if market == "jp":
        result = run_jp_cycle(now_jst)
    else:
        result = run_us_cycle(now_jst)

    print("実行結果:")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    save_status_to_supabase(result)


if __name__ == "__main__":
    main()
