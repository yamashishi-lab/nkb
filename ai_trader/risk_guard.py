from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class RiskConfig:
    # 1トレードあたりの最大リスク割合（資金比 1.0%）
    max_risk_per_trade_pct: float = 0.01
    # 1日あたりの最大許容ドローダウン（資金比 3.0%）
    max_daily_loss_pct: float = 0.03
    # 同時保有ポジション上限
    max_open_positions: int = 3
    # 連続損失での強制クールダウン（回）
    max_consecutive_losses: int = 3
    # エントリー許可に必要な最低確信度（0〜100）
    min_confidence: int = 65


def evaluate_order_guard(
    proposal: Dict[str, Any],
    account_state: Dict[str, Any],
    config: RiskConfig = RiskConfig(),
) -> Dict[str, Any]:
    """
    AIの提案 (proposal) を固定ルールで審査し、許可 / 却下と理由を返す。

    proposal 想定キー:
      - action: "BUY" | "SHORT" | "WAIT"
      - symbol: str
      - confidence: int (0..100)
      - stop_loss_pct: float (例: 0.03 = 3%逆行で損切り)
    account_state 想定キー:
      - equity: float (評価総額)
      - open_positions: List[dict]
      - daily_pnl_pct: float (当日損益率。例: -0.02 = -2%)
      - consecutive_losses: int
    """
    reasons: List[str] = []
    action = str(proposal.get("action") or "WAIT").strip().upper()
    symbol = str(proposal.get("symbol") or "").strip().upper()
    confidence = int(proposal.get("confidence") or 0)
    stop_loss_pct = float(proposal.get("stop_loss_pct") or 0.0)

    if action == "WAIT":
        return {
            "approved": True,
            "final_action": "WAIT",
            "symbol": symbol,
            "position_value": 0.0,
            "reasons": ["AI判断が WAIT のため見送り"],
        }

    if action not in ("BUY", "SHORT"):
        return {
            "approved": False,
            "final_action": "WAIT",
            "symbol": symbol,
            "position_value": 0.0,
            "reasons": [f"未対応のアクション: {action}"],
        }

    equity = float(account_state.get("equity") or 0.0)
    open_positions = account_state.get("open_positions") or []
    daily_pnl_pct = float(account_state.get("daily_pnl_pct") or 0.0)
    consecutive_losses = int(account_state.get("consecutive_losses") or 0)

    # 1. 日次ドローダウン停止
    if daily_pnl_pct <= -abs(config.max_daily_loss_pct):
        reasons.append(
            f"日次損失上限に到達 ({daily_pnl_pct:.2%} <= -{config.max_daily_loss_pct:.2%})"
        )

    # 2. 連敗停止
    if consecutive_losses >= config.max_consecutive_losses:
        reasons.append(
            f"連敗停止ルール発動 ({consecutive_losses}連敗 >= 上限{config.max_consecutive_losses})"
        )

    # 3. 同時保有上限
    if len(open_positions) >= config.max_open_positions:
        reasons.append(
            f"同時保有上限に到達 ({len(open_positions)} >= {config.max_open_positions})"
        )

    # 4. 最低確信度チェック
    if confidence < config.min_confidence:
        reasons.append(
            f"確信度不足 ({confidence} < {config.min_confidence})"
        )

    # 5. 損切り幅チェック
    if stop_loss_pct <= 0.0 or stop_loss_pct > 0.15:
        reasons.append(
            f"損切り幅が範囲外 ({stop_loss_pct:.2%}。0%超〜15%以下が必要)"
        )

    if reasons:
        return {
            "approved": False,
            "final_action": "WAIT",
            "symbol": symbol,
            "position_value": 0.0,
            "reasons": reasons,
        }

    # リスク予算から許容ポジション金額を算出（例: 資金の1% ÷ 損切り3% = 資金の33.3%）
    risk_budget = equity * config.max_risk_per_trade_pct
    raw_pos_value = risk_budget / stop_loss_pct if stop_loss_pct > 0 else 0.0
    # 1銘柄の上限を資金の30%までにクリップ
    max_single_value = equity * 0.30
    position_value = round(min(raw_pos_value, max_single_value), 2)

    return {
        "approved": True,
        "final_action": action,
        "symbol": symbol,
        "position_value": position_value,
        "reasons": [
            f"全リスク条件をクリア (確信度={confidence}, 損切り={stop_loss_pct:.2%})"
        ],
    }
