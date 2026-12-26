import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf

JST = timezone(timedelta(hours=9))


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _fetch_latest_price(symbol: str) -> Optional[float]:
    """yfinance で指定銘柄の最新終値を取得する"""
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    try:
        df = yf.download(sym, period="10d", interval="1d", auto_adjust=True, progress=False)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [c[0] for c in df.columns]
        close = df["Close"].dropna().astype(float)
        if close.empty:
            return None
        val = float(close.iloc[-1])
        return round(val, 2) if math.isfinite(val) and val > 0 else None
    except Exception:
        return None


def append_decision_log(
    history: Any,
    result: Dict[str, Any],
    max_items: int = 200,
) -> List[Dict[str, Any]]:
    """
    今回の実行結果を履歴リストへ追記して返す（重複防止・上限カット付き）。
    """
    logs: List[Dict[str, Any]] = [r for r in (history or []) if isinstance(r, dict)]
    executed_at = str(result.get("executed_at_jst") or datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S"))
    market = str(result.get("market") or "us").lower()
    symbol = str(result.get("symbol") or "").strip().upper()
    decision = str(result.get("decision") or "WAIT").strip().upper()

    pm = result.get("pm_proposal") if isinstance(result.get("pm_proposal"), dict) else {}
    confidence = int(pm.get("confidence") or 0)
    stop_loss_pct = _safe_float(pm.get("stop_loss_pct"), 0.0)
    reason = str(pm.get("reason") or result.get("note") or "")[:240]

    rec_id = f"{market}:{executed_at[:19]}:{symbol}:{decision}"
    if any(str(r.get("id") or "") == rec_id for r in logs):
        return logs[-max_items:]

    entry_price = _fetch_latest_price(symbol) if symbol else None

    entry = {
        "id": rec_id,
        "market": market,
        "executed_at_jst": executed_at,
        "symbol": symbol,
        "decision": decision,
        "confidence": confidence,
        "stop_loss_pct": stop_loss_pct,
        "entry_price": entry_price,
        "reason": reason,
        "reviewed": False,
        "reviewed_at_jst": "",
        "exit_price": None,
        "raw_return_pct": None,
        "strategy_return_pct": None,
        "outcome": "PENDING",
    }
    logs.append(entry)
    return logs[-max_items:]


def _judge_outcome(decision: str, raw_ret_pct: float, threshold_pct: float = 1.5) -> Tuple[str, float]:
    """
    raw_ret_pct: 対象銘柄の単純騰落率 (%)
    戻り値: (outcome, strategy_return_pct)
    """
    if decision == "BUY":
        strat_ret = raw_ret_pct
        if strat_ret >= threshold_pct:
            return "WIN", round(strat_ret, 2)
        if strat_ret <= -threshold_pct:
            return "LOSS", round(strat_ret, 2)
        return "FLAT", round(strat_ret, 2)

    if decision == "SHORT":
        strat_ret = -raw_ret_pct
        if strat_ret >= threshold_pct:
            return "WIN", round(strat_ret, 2)
        if strat_ret <= -threshold_pct:
            return "LOSS", round(strat_ret, 2)
        return "FLAT", round(strat_ret, 2)

    # WAIT は参考記録のみ
    return "SKIP", round(raw_ret_pct, 2)


def review_pending_decisions(
    history: Any,
    now_jst: Optional[datetime] = None,
    min_elapsed_days: int = 3,
    threshold_pct: float = 1.5,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    未採点の過去判断を最新終値で採点し、(更新済み履歴, 集計サマリー) を返す。
    """
    now_dt = now_jst or datetime.now(JST)
    logs: List[Dict[str, Any]] = [dict(r) for r in (history or []) if isinstance(r, dict)]
    price_cache: Dict[str, Optional[float]] = {}
    newly_reviewed = 0

    for row in logs:
        if row.get("reviewed"):
            continue
        sym = str(row.get("symbol") or "").strip().upper()
        entry_price = _safe_float(row.get("entry_price"), 0.0)
        ts_str = str(row.get("executed_at_jst") or "")[:19]
        if not sym or entry_price <= 0 or not ts_str:
            continue

        try:
            exec_dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=JST)
        except Exception:
            continue

        elapsed = (now_dt - exec_dt).total_seconds() / 86400.0
        if elapsed < float(min_elapsed_days):
            continue

        if sym not in price_cache:
            price_cache[sym] = _fetch_latest_price(sym)
        exit_price = price_cache[sym]
        if exit_price is None or exit_price <= 0:
            continue

        raw_ret_pct = (exit_price / entry_price - 1.0) * 100.0
        decision = str(row.get("decision") or "WAIT").strip().upper()
        outcome, strat_ret = _judge_outcome(decision, raw_ret_pct, threshold_pct=threshold_pct)

        row["reviewed"] = True
        row["reviewed_at_jst"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        row["exit_price"] = exit_price
        row["raw_return_pct"] = round(raw_ret_pct, 2)
        row["strategy_return_pct"] = strat_ret
        row["outcome"] = outcome
        newly_reviewed += 1

    # 集計サマリー（BUY / SHORT のみ勝敗カウント）
    wins = 0
    losses = 0
    flats = 0
    strat_returns: List[float] = []
    for row in logs:
        if not row.get("reviewed"):
            continue
        outcome = str(row.get("outcome") or "")
        if outcome in ("WIN", "LOSS", "FLAT"):
            if outcome == "WIN":
                wins += 1
            elif outcome == "LOSS":
                losses += 1
            else:
                flats += 1
            if row.get("strategy_return_pct") is not None:
                strat_returns.append(_safe_float(row.get("strategy_return_pct"), 0.0))

    decided = wins + losses
    win_rate = round((wins / decided) * 100.0, 1) if decided > 0 else 0.0
    avg_ret = round(sum(strat_returns) / len(strat_returns), 2) if strat_returns else 0.0

    summary = {
        "total_logs": len(logs),
        "newly_reviewed": newly_reviewed,
        "wins": wins,
        "losses": losses,
        "flats": flats,
        "win_rate_pct": win_rate,
        "avg_strategy_return_pct": avg_ret,
        "updated_at_jst": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
    }
    return logs, summary
