# === scripts/premarket_lock.py + .github/workflows/premarket_lock.yml PART 1/1 START ===

# -------------------------------------------------------------------------
# File 1: scripts/premarket_lock.py
# -------------------------------------------------------------------------
"""
scripts/premarket_lock.py

GitHub Actions / CLI から呼び出すヘッドレス寄り前自動ロック実行スクリプト。
環境変数 SUPABASE_URL / SUPABASE_KEY / SECRET_KEY / MOOMOO_* を読み込み、
storage_kv.db_get("active_market_roster", []) から TARGET_MARKET (JP / US) の
上位12銘柄を抽出して deep_dive.auto_lock_premarket_for_codes(codes) を実行する。
"""
import json
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import storage_kv
import deep_dive


def main() -> int:
    target_market = str(os.environ.get("TARGET_MARKET") or "JP").strip().upper()
    if target_market not in ("JP", "US"):
        print(f"[ERROR] Invalid TARGET_MARKET={target_market!r}. Must be 'JP' or 'US'.", file=sys.stderr)
        return 1

    sb_url, sb_key = storage_kv.get_supabase_config()
    if not sb_url or not sb_key:
        print("[WARN] SUPABASE_URL / SUPABASE_KEY が未設定のためローカルSQLiteのみで動作します。")

    roster = storage_kv.db_get("active_market_roster", [])
    if not isinstance(roster, list) or not roster:
        print("[WARN] active_market_roster が空のため処理をスキップします。")
        return 0

    codes = []
    for item in roster:
        if not isinstance(item, (list, tuple)) or len(item) < 1:
            continue
        fc = str(item[0] or "").strip().upper()
        if not fc:
            continue
        is_jp = fc.endswith(".T")
        if (target_market == "JP" and is_jp) or (target_market == "US" and not is_jp):
            if fc not in codes:
                codes.append(fc)
        if len(codes) >= 12:
            break

    print(f"[INFO] TARGET_MARKET={target_market} / 対象銘柄({len(codes)}件): {codes}")
    if not codes:
        print("[WARN] 対象市場の監視銘柄が0件のため終了します。")
        return 0

    result = deep_dive.auto_lock_premarket_for_codes(codes, style="デイトレード")
    print("[RESULT]", json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
