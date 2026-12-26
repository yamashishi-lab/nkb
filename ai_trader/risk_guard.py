from dataclasses import dataclass
from typing import Any, Dict, List, Tuple


@dataclass
class RiskConfig:
    # ステージ名（AGGRESSIVE / BALANCED / DEFENSIVE）
    stage: str = "BALANCED"
    # 1トレードあたりの最大リスク割合（資金比）
    max_risk_per_trade_pct: float = 0.015
    # ポートフォリオ全体の同時リスク合計上限（資金比）
    max_total_risk_pct: float = 0.075
    # 1日あたりの最大許容ドローダウン（資金比）
    max_daily_loss_pct: float = 0.04
    # 同時保有ポジション上限
    max_open_positions: int = 5
    # 連続損失での強制クールダウン（回）
    max_consecutive_losses: int = 4
    # エントリー許可に必要な最低確信度（0〜100）
    min_confidence: int = 62
    # 1銘柄あたりの最大ポジション比率（資金比）
    max_single_position_pct: float = 0.30
    # ポートフォリオ合計の最大エクスポージャー比率（資金比）
    max_total_exposure_pct: float = 0.90
    # 許容損切り幅上限（小数表記: 0.15 = 15%）
    max_stop_loss_pct: float = 0.15
    # 1回の実行でAIが提案する上限件数
    max_candidates_per_run: int = 4


def build_stage_risk_config(equity: float, market: str) -> Tuple[RiskConfig, Dict[str, Any]]:
    """
    仮想資産額に応じて攻守ギアを切り替える。
    ui_panel.py の _infer_capital_stage() と閾値を一致させている。
    """
    mkt = str(market or "us").lower()
    eq = float(equity or 0.0)
    agg_th = 3_000_000.0 if mkt == "jp" else 20_000.0
    bal_th = 10_000_000.0 if mkt == "jp" else 65_000.0

    if eq < agg_th:
        cfg = RiskConfig(
            stage="AGGRESSIVE",
            max_risk_per_trade_pct=0.025,
            max_total_risk_pct=0.10,
            max_daily_loss_pct=0.06,
            max_open_positions=6,
            max_consecutive_losses=5,
            min_confidence=55,
            max_single_position_pct=0.35,
            max_total_exposure_pct=1.00,
            max_stop_loss_pct=0.15,
            max_candidates_per_run=5,
        )
        policy = "少資金ブースト: 高ATR%・勢い重視。単日の薄商いだけでのWAITを緩和し、逆指値厳守で回転率と値幅を狙う。"
    elif eq < bal_th:
        cfg = RiskConfig(
            stage="BALANCED",
            max_risk_per_trade_pct=0.015,
            max_total_risk_pct=0.075,
            max_daily_loss_pct=0.04,
            max_open_positions=5,
            max_consecutive_losses=4,
            min_confidence=62,
            max_single_position_pct=0.30,
            max_total_exposure_pct=0.90,
            max_stop_loss_pct=0.12,
            max_candidates_per_run=4,
        )
        policy = "標準バランス: トレンド整合と出来高確認を重視し、期待値の高い複数銘柄へ分散エントリーする。"
    else:
        cfg = RiskConfig(
            stage="DEFENSIVE",
            max_risk_per_trade_pct=0.010,
            max_total_risk_pct=0.05,
            max_daily_loss_pct=0.03,
            max_open_positions=4,
            max_consecutive_losses=3,
            min_confidence=70,
            max_single_position_pct=0.25,
            max_total_exposure_pct=0.80,
            max_stop_loss_pct=0.10,
            max_candidates_per_run=3,
        )
        policy = "資金防衛重視: 高流動性・明確トレンドのみ厳選し、過熱銘柄や逆張り・低出来高を厳格に除外する。"

    meta = {
        "stage": cfg.stage,
        "policy": policy,
        "max_risk_per_trade_pct": cfg.max_risk_per_trade_pct,
        "max_total_risk_pct": cfg.max_total_risk_pct,
        "max_open_positions": cfg.max_open_positions,
        "min_confidence": cfg.min_confidence,
        "max_candidates_per_run": cfg.max_candidates_per_run,
    }
    return cfg, meta


def _normalize_stop_loss_pct(raw_val: Any) -> float:
    try:
        sl = float(raw_val or 0.0)
    except Exception:
        return 0.0
    # LLM が 6.0 (%表記) と返した場合を 0.06 に補正
    if 0.5 < sl <= 20.0:
        sl = sl / 100.0
    return round(sl, 4)


def _normalize_confidence(raw_val: Any) -> int:
    try:
        c = int(round(float(raw_val or 0)))
    except Exception:
        return 0
    return max(0, min(100, c))


def evaluate_order_guard(
    proposal: Dict[str, Any],
    account_state: Dict[str, Any],
    config: RiskConfig = RiskConfig(),
) -> Dict[str, Any]:
    """単一注文の後方互換ラッパー"""
    res = evaluate_portfolio_guard([proposal], account_state, config)
    first = res["decisions"][0] if res["decisions"] else {}
    return {
        "approved": bool(first.get("approved", True)),
        "final_action": str(first.get("decision") or "WAIT"),
        "symbol": str(first.get("symbol") or ""),
        "position_value": float(first.get("position_value") or 0.0),
        "reasons": list(first.get("guard_reasons") or res.get("reasons") or []),
    }


def evaluate_portfolio_guard(
    proposals: List[Dict[str, Any]],
    account_state: Dict[str, Any],
    config: RiskConfig = RiskConfig(),
) -> Dict[str, Any]:
    """
    複数銘柄のAI提案を確信度順に審査し、口座全体のリスク予算・保有枠・重複排除の範囲内で
    条件を満たす全銘柄を承認する。
    """
    equity = float(account_state.get("equity") or 0.0)
    open_positions = account_state.get("open_positions") or []
    daily_pnl_pct = float(account_state.get("daily_pnl_pct") or 0.0)
    consecutive_losses = int(account_state.get("consecutive_losses") or 0)

    # 口座全体ハードストップ
    account_blocks: List[str] = []
    if equity <= 0:
        account_blocks.append("仮想資産額が0以下のため新規停止")
    if daily_pnl_pct <= -abs(config.max_daily_loss_pct):
        account_blocks.append(
            f"日次損失上限に到達 ({daily_pnl_pct:.2%} <= -{config.max_daily_loss_pct:.2%})"
        )
    if consecutive_losses >= config.max_consecutive_losses:
        account_blocks.append(
            f"連敗停止ルール発動 ({consecutive_losses}連敗 >= 上限{config.max_consecutive_losses})"
        )

    held_symbols = {
        str(p.get("symbol") or "").strip().upper()
        for p in open_positions
        if isinstance(p, dict) and p.get("symbol")
    }
    current_open_count = len([p for p in open_positions if isinstance(p, dict)])
    used_exposure = sum(
        float(p.get("position_value") or 0.0)
        for p in open_positions
        if isinstance(p, dict)
    )
    used_risk = sum(
        float(p.get("position_value") or 0.0) * _normalize_stop_loss_pct(p.get("stop_loss_pct") or 0.05)
        for p in open_positions
        if isinstance(p, dict)
    )

    # 確信度が高い順に枠を割り当て
    ordered = sorted(
        [p for p in (proposals or []) if isinstance(p, dict)],
        key=lambda x: _normalize_confidence(x.get("confidence")),
        reverse=True,
    )

    decisions: List[Dict[str, Any]] = []
    summary_reasons: List[str] = []
    seen_batch = set()
    approved_count = 0
    total_new_value = 0.0

    for prop in ordered:
        action = str(prop.get("action") or "WAIT").strip().upper()
        symbol = str(prop.get("symbol") or "").strip().upper()
        confidence = _normalize_confidence(prop.get("confidence"))
        stop_loss_pct = _normalize_stop_loss_pct(prop.get("stop_loss_pct"))
        reason_text = str(prop.get("reason") or prop.get("thesis") or "").strip()

        if action == "WAIT":
            decisions.append({
                "symbol": symbol,
                "action": "WAIT",
                "decision": "WAIT",
                "confidence": confidence,
                "stop_loss_pct": stop_loss_pct,
                "position_value": 0.0,
                "reason": reason_text or "AI判断が WAIT のため見送り",
                "approved": True,
                "guard_reasons": ["AI判断が WAIT のため見送り"],
            })
            continue

        if action not in ("BUY", "SHORT"):
            msg = f"{symbol or '-'}: 未対応アクション({action})"
            summary_reasons.append(msg)
            decisions.append({
                "symbol": symbol,
                "action": "WAIT",
                "decision": "WAIT",
                "confidence": confidence,
                "stop_loss_pct": stop_loss_pct,
                "position_value": 0.0,
                "reason": reason_text,
                "approved": False,
                "guard_reasons": [msg],
            })
            continue

        item_reasons: List[str] = list(account_blocks)
        if not symbol:
            item_reasons.append("銘柄コードが空")
        elif symbol in held_symbols:
            item_reasons.append(f"{symbol} は既に保有中のため重複除外")
        elif symbol in seen_batch:
            item_reasons.append(f"{symbol} は今回バッチ内で重複のため除外")

        if current_open_count >= config.max_open_positions:
            item_reasons.append(f"同時保有上限に到達 ({current_open_count} >= {config.max_open_positions})")
        if confidence < config.min_confidence:
            item_reasons.append(f"確信度不足 ({confidence} < 基準{config.min_confidence})")
        if stop_loss_pct <= 0.0 or stop_loss_pct > config.max_stop_loss_pct:
            item_reasons.append(f"損切り幅が範囲外 ({stop_loss_pct:.2%} / 上限{config.max_stop_loss_pct:.2%})")

        if item_reasons:
            summary_reasons.append(f"{symbol or '-'} 却下: {' / '.join(item_reasons)}")
            decisions.append({
                "symbol": symbol,
                "action": "WAIT",
                "decision": "WAIT",
                "confidence": confidence,
                "stop_loss_pct": stop_loss_pct,
                "position_value": 0.0,
                "reason": reason_text,
                "approved": False,
                "guard_reasons": item_reasons,
            })
            continue

        # 許容リスク予算と残り総枠の両方からポジション額を計算
        rem_risk = max(0.0, equity * config.max_total_risk_pct - used_risk)
        rem_exposure = max(0.0, equity * config.max_total_exposure_pct - used_exposure)
        trade_risk_budget = min(equity * config.max_risk_per_trade_pct, rem_risk)
        raw_pos_value = trade_risk_budget / stop_loss_pct if stop_loss_pct > 0 else 0.0
        max_single_val = equity * config.max_single_position_pct
        pos_value = round(min(raw_pos_value, max_single_val, rem_exposure), 2)

        min_meaningful_val = equity * 0.03
        if pos_value < min_meaningful_val:
            msg = f"総リスク/資金枠残量不足 (算出 {pos_value:,.0f} < 最低 {min_meaningful_val:,.0f})"
            summary_reasons.append(f"{symbol} 却下: {msg}")
            decisions.append({
                "symbol": symbol,
                "action": "WAIT",
                "decision": "WAIT",
                "confidence": confidence,
                "stop_loss_pct": stop_loss_pct,
                "position_value": 0.0,
                "reason": reason_text,
                "approved": False,
                "guard_reasons": [msg],
            })
            continue

        # 承認・枠消費反映
        seen_batch.add(symbol)
        held_symbols.add(symbol)
        current_open_count += 1
        used_exposure += pos_value
        used_risk += pos_value * stop_loss_pct
        approved_count += 1
        total_new_value += pos_value

        ok_msg = f"[{config.stage}] 承認 (確信度={confidence}, SL={stop_loss_pct:.2%}, 枠={pos_value:,.0f})"
        summary_reasons.append(f"{symbol} {action}: {ok_msg}")
        decisions.append({
            "symbol": symbol,
            "action": action,
            "decision": action,
            "confidence": confidence,
            "stop_loss_pct": stop_loss_pct,
            "position_value": pos_value,
            "reason": reason_text,
            "approved": True,
            "guard_reasons": [ok_msg],
        })

    if not summary_reasons:
        summary_reasons.append(f"[{config.stage}] 今回は有効な新規エントリー提案なし (WAIT)")

    actionable = [d for d in decisions if d["decision"] in ("BUY", "SHORT") and d["approved"]]
    if actionable:
        top = actionable[0]
        final_action = top["decision"] if len(actionable) == 1 else f"MULTI({len(actionable)})"
        primary_symbol = top["symbol"] if len(actionable) == 1 else ",".join(d["symbol"] for d in actionable[:4])
    else:
        final_action = "WAIT"
        primary_symbol = decisions[0]["symbol"] if decisions else ""

    return {
        "approved": bool(approved_count > 0 or not any(d.get("approved") is False for d in decisions)),
        "stage": config.stage,
        "approved_count": approved_count,
        "final_action": final_action,
        "symbol": primary_symbol,
        "position_value": round(total_new_value, 2),
        "remaining_risk_pct": round(max(0.0, config.max_total_risk_pct - used_risk / max(equity, 1.0)), 4),
        "reasons": summary_reasons,
        "decisions": decisions,
    }
