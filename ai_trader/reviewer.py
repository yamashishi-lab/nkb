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
    price_map: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """
    今回の実行結果を履歴リストへ追記して返す（複数銘柄 decisions 対応・重複防止付き）。
    BUY / SHORT が1件以上あれば全件記録し、すべて WAIT なら代表1件だけ記録する。
    """
    logs: List[Dict[str, Any]] = [r for r in (history or []) if isinstance(r, dict)]
    executed_at = str(result.get("executed_at_jst") or datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S"))
    market = str(result.get("market") or "us").lower()
    pmap = price_map if isinstance(price_map, dict) else (result.get("price_map") if isinstance(result.get("price_map"), dict) else {})

    raw_decisions = result.get("decisions") if isinstance(result.get("decisions"), list) else []
    if raw_decisions:
        actionable = [
            d for d in raw_decisions
            if isinstance(d, dict) and str(d.get("decision") or "").upper() in ("BUY", "SHORT") and d.get("approved")
        ]
        targets = actionable if actionable else [raw_decisions[0]]
    else:
        pm = result.get("pm_proposal") if isinstance(result.get("pm_proposal"), dict) else {}
        targets = [{
            "symbol": result.get("symbol") or pm.get("symbol") or "",
            "decision": result.get("decision") or "WAIT",
            "confidence": pm.get("confidence") or 0,
            "stop_loss_pct": pm.get("stop_loss_pct") or 0.0,
            "position_value": result.get("position_value") or 0.0,
            "reason": pm.get("reason") or result.get("note") or "",
            "approved": True,
        }]

    existing_ids = {str(r.get("id") or "") for r in logs}
    for row in targets:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip().upper()
        decision = str(row.get("decision") or "WAIT").strip().upper()
        rec_id = f"{market}:{executed_at[:19]}:{symbol}:{decision}"
        if rec_id in existing_ids:
            continue

        entry_price = _safe_float(pmap.get(symbol), 0.0) if symbol else 0.0
        if entry_price <= 0 and symbol:
            fetched = _fetch_latest_price(symbol)
            entry_price = float(fetched) if fetched is not None else 0.0

        logs.append({
            "id": rec_id,
            "market": market,
            "executed_at_jst": executed_at,
            "symbol": symbol,
            "decision": decision,
            "confidence": int(row.get("confidence") or 0),
            "stop_loss_pct": _safe_float(row.get("stop_loss_pct"), 0.0),
            "position_value": _safe_float(row.get("position_value"), 0.0),
            "entry_price": round(entry_price, 2) if entry_price > 0 else None,
            "reason": str(row.get("reason") or "")[:240],
            "reviewed": False,
            "settled": False,
            "reviewed_at_jst": "",
            "exit_price": None,
            "raw_return_pct": None,
            "strategy_return_pct": None,
            "outcome": "PENDING",
        })
        existing_ids.add(rec_id)

    return logs[-max_items:]


def _judge_outcome(decision: str, raw_ret_pct: float, threshold_pct: float = 1.5) -> Tuple[str, float]:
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

    return "SKIP", round(raw_ret_pct, 2)


def review_pending_decisions(
    history: Any,
    now_jst: Optional[datetime] = None,
    min_elapsed_days: int = 3,
    threshold_pct: float = 1.5,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    未採点の過去判断を最新終値で採点する。
    3日経過したものに加え、BUY/SHORT で損切り幅に到達したものも早期採点する。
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

        elapsed_days = (now_dt - exec_dt).total_seconds() / 86400.0
        decision = str(row.get("decision") or "WAIT").strip().upper()
        sl_pct = _safe_float(row.get("stop_loss_pct"), 0.0)

        # 3日未満でも BUY/SHORT は損切り到達確認を行う
        if elapsed_days < float(min_elapsed_days):
            if decision not in ("BUY", "SHORT") or sl_pct <= 0:
                continue
            if elapsed_days < 0.25:
                continue

        if sym not in price_cache:
            price_cache[sym] = _fetch_latest_price(sym)
        exit_price = price_cache[sym]
        if exit_price is None or exit_price <= 0:
            continue

        raw_ret_pct = (exit_price / entry_price - 1.0) * 100.0
        strat_preview = -raw_ret_pct if decision == "SHORT" else raw_ret_pct
        hit_sl = (decision in ("BUY", "SHORT") and sl_pct > 0 and strat_preview <= -(sl_pct * 100.0))

        if elapsed_days < float(min_elapsed_days) and not hit_sl:
            continue

        outcome, strat_ret = _judge_outcome(decision, raw_ret_pct, threshold_pct=threshold_pct)
        if hit_sl:
            outcome = "LOSS"

        row["reviewed"] = True
        row["reviewed_at_jst"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        row["exit_price"] = exit_price
        row["raw_return_pct"] = round(raw_ret_pct, 2)
        row["strategy_return_pct"] = strat_ret
        row["outcome"] = outcome
        newly_reviewed += 1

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


def settle_account_from_reviews(
    logs: List[Dict[str, Any]],
    account_state: Dict[str, Any],
    now_jst: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    採点済み・未決済(settled=False)のトレードを仮想口座に反映し、
    equity / open_positions / daily_pnl_pct / consecutive_losses を更新する。
    """
    now_dt = now_jst or datetime.now(JST)
    today_str = now_dt.strftime("%Y-%m-%d")
    market = str(account_state.get("market") or "us").lower()
    equity = _safe_float(account_state.get("equity"), 1_000_000.0 if market == "jp" else 10_000.0)
    open_positions = [p for p in (account_state.get("open_positions") or []) if isinstance(p, dict)]

    # 日付が変わったら当日損益率をリセット
    if str(account_state.get("last_pnl_date") or "") != today_str:
        daily_pnl_amount = 0.0
        account_state["last_pnl_date"] = today_str
    else:
        daily_pnl_amount = _safe_float(account_state.get("daily_pnl_pct"), 0.0) * max(equity, 1.0)

    consec_losses = int(account_state.get("consecutive_losses") or 0)
    last_loss_at = str(account_state.get("last_loss_at_jst") or "")
    # 連敗クールダウン後3日経過したら自動リセット
    if consec_losses > 0 and last_loss_at:
        try:
            ll_dt = datetime.strptime(last_loss_at[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=JST)
            if (now_dt - ll_dt).total_seconds() / 86400.0 >= 3.0:
                consec_losses = 0
                account_state["last_loss_at_jst"] = ""
        except Exception:
            pass

    for row in logs:
        if not isinstance(row, dict) or not row.get("reviewed") or row.get("settled"):
            continue
        decision = str(row.get("decision") or "WAIT").upper()
        outcome = str(row.get("outcome") or "").upper()
        if decision not in ("BUY", "SHORT") or outcome not in ("WIN", "LOSS", "FLAT"):
            row["settled"] = True
            continue

        rec_id = str(row.get("id") or "")
        sym = str(row.get("symbol") or "").upper()
        pos_val = _safe_float(row.get("position_value"), 0.0)
        strat_ret_pct = _safe_float(row.get("strategy_return_pct"), 0.0)

        # 保有リストからクローズ
        kept: List[Dict[str, Any]] = []
        removed_one = False
        for pos in open_positions:
            match_id = rec_id and str(pos.get("entry_id") or "") == rec_id
            match_sym = (not pos.get("entry_id")) and str(pos.get("symbol") or "").upper() == sym
            if (not removed_one) and (match_id or match_sym):
                if pos_val <= 0:
                    pos_val = _safe_float(pos.get("position_value"), 0.0)
                removed_one = True
                continue
            kept.append(pos)
        open_positions = kept

        if pos_val > 0:
            pnl_amt = pos_val * (strat_ret_pct / 100.0)
            equity = max(0.0, equity + pnl_amt)
            daily_pnl_amount += pnl_amt

        if outcome == "WIN":
            consec_losses = 0
            account_state["last_loss_at_jst"] = ""
        elif outcome == "LOSS":
            consec_losses += 1
            account_state["last_loss_at_jst"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")

        row["settled"] = True

    account_state["equity"] = round(equity, 0 if market == "jp" else 2)
    account_state["open_positions"] = open_positions
    account_state["consecutive_losses"] = consec_losses
    account_state["daily_pnl_pct"] = round(daily_pnl_amount / max(equity, 1.0), 4)
    return account_state
