import json
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import yfinance as yf

from ai_trader.llm_client import LLMClient
from ai_trader.risk_guard import RiskConfig, evaluate_order_guard

# デフォルトの監視対象（日本株コア銘柄：必要に応じて差し替え可）
DEFAULT_JP_UNIVERSE = [
    "7203.T",  # トヨタ自動車
    "8035.T",  # 東京エレクトロン
    "6857.T",  # アドバンテスト
    "6146.T",  # ディスコ
    "7011.T",  # 三菱重工業
    "9984.T",  # ソフトバンクグループ
]


def _calc_rsi(series: pd.Series, period: int = 14) -> float:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(window=period).mean()
    loss = (-delta.clip(upper=0)).rolling(window=period).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    val = rsi.iloc[-1]
    return round(float(val), 2) if pd.notna(val) else 50.0


def fetch_jp_market_snapshot(symbols: List[str] = None) -> List[Dict[str, Any]]:
    """yfinance 日足ベースで日本株の定量スナップショットを作成する"""
    targets = symbols or DEFAULT_JP_UNIVERSE
    snapshots: List[Dict[str, Any]] = []

    for sym in targets:
        try:
            df = yf.download(sym, period="6mo", interval="1d", auto_adjust=True, progress=False)
            if df is None or df.empty or len(df) < 30:
                continue
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [c[0] for c in df.columns]

            close = df["Close"].astype(float)
            high = df["High"].astype(float)
            low = df["Low"].astype(float)
            vol = df["Volume"].astype(float)

            last_c = float(close.iloc[-1])
            ma20 = float(close.rolling(20).mean().iloc[-1])
            ma50 = float(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else ma20
            ret_5d = (last_c / float(close.iloc[-6]) - 1.0) if len(close) >= 6 else 0.0
            ret_20d = (last_c / float(close.iloc[-21]) - 1.0) if len(close) >= 21 else 0.0

            tr = pd.concat(
                [
                    high - low,
                    (high - close.shift(1)).abs(),
                    (low - close.shift(1)).abs(),
                ],
                axis=1,
            ).max(axis=1)
            atr14 = float(tr.rolling(14).mean().iloc[-1])
            atr_pct = (atr14 / last_c) if last_c > 0 else 0.02

            vol_avg20 = float(vol.rolling(20).mean().iloc[-1])
            vol_ratio = (float(vol.iloc[-1]) / vol_avg20) if vol_avg20 > 0 else 1.0

            snapshots.append(
                {
                    "symbol": sym,
                    "close": round(last_c, 1),
                    "ma20_gap_pct": round((last_c / ma20 - 1.0) * 100, 2) if ma20 > 0 else 0.0,
                    "ma50_gap_pct": round((last_c / ma50 - 1.0) * 100, 2) if ma50 > 0 else 0.0,
                    "ret_5d_pct": round(ret_5d * 100, 2),
                    "ret_20d_pct": round(ret_20d * 100, 2),
                    "rsi14": _calc_rsi(close, 14),
                    "atr_pct": round(atr_pct * 100, 2),
                    "vol_ratio": round(vol_ratio, 2),
                }
            )
        except Exception as e:
            print(f"[JP] {sym} 取得スキップ: {e}")

    return snapshots


def run_jp_agents(
    llm: LLMClient,
    account_state: Dict[str, Any],
    symbols: List[str] = None,
    risk_config: RiskConfig = RiskConfig(),
) -> Dict[str, Any]:
    """日本株の Long / Short / PM 合議を実行し、Risk Guard で最終審査する"""
    snapshots = fetch_jp_market_snapshot(symbols)
    if not snapshots:
        return {
            "market": "jp",
            "mode": "shadow",
            "data_source": "yfinance",
            "decision": "WAIT",
            "note": "日本株スナップショット取得失敗のため見送り",
        }

    market_json = json.dumps(snapshots, ensure_ascii=False, indent=2)

    # 1) Long（買い目線）エージェント
    long_res = llm.generate_json(
        system_prompt=(
            "あなたは日本株専任のロング（買い）戦略アナリストです。"
            "東証の値幅・トレンド継続性・出来高倍率を重視し、買い候補を1銘柄選ぶか見送ってください。"
            "必ずJSONのみで出力してください: "
            '{"action":"BUY"|"WAIT","symbol":"XXXX.T","confidence":0-100,"stop_loss_pct":0.01-0.10,"thesis":"簡潔な根拠"}'
        ),
        user_prompt=f"以下の日本株日足スナップショットを分析し、ロング提案を1つ出してください。\n{market_json}",
        temperature=0.2,
    )

    # 2) Short（売り・警戒目線）エージェント
    short_res = llm.generate_json(
        system_prompt=(
            "あなたは日本株専任のショート（空売り・過熱警戒）戦略アナリストです。"
            "買われすぎ・トレンド崩れ・下抜けリスクを重視し、売り候補を1銘柄選ぶか見送ってください。"
            "必ずJSONのみで出力してください: "
            '{"action":"SHORT"|"WAIT","symbol":"XXXX.T","confidence":0-100,"stop_loss_pct":0.01-0.10,"thesis":"簡潔な根拠"}'
        ),
        user_prompt=f"以下の日本株日足スナップショットを分析し、ショート提案を1つ出してください。\n{market_json}",
        temperature=0.2,
    )

    long_data = long_res.get("data") if long_res.get("ok") else {"action": "WAIT", "thesis": long_res.get("error")}
    short_data = short_res.get("data") if short_res.get("ok") else {"action": "WAIT", "thesis": short_res.get("error")}

    # 3) PM（統合・最終提案）エージェント
    pm_res = llm.generate_json(
        system_prompt=(
            "あなたは日本株ポートフォリオマネージャーです。"
            "ロング案とショート案を比較し、最も優位性が高い1アクションだけを選ぶか、確信度が低ければ WAIT にしてください。"
            "必ずJSONのみで出力してください: "
            '{"action":"BUY"|"SHORT"|"WAIT","symbol":"XXXX.T","confidence":0-100,"stop_loss_pct":0.01-0.10,"reason":"統合判断の理由"}'
        ),
        user_prompt=(
            f"【市場データ】\n{market_json}\n\n"
            f"【ロング案】\n{json.dumps(long_data, ensure_ascii=False)}\n\n"
            f"【ショート案】\n{json.dumps(short_data, ensure_ascii=False)}"
        ),
        temperature=0.1,
    )

    pm_proposal = (
        pm_res.get("data")
        if pm_res.get("ok")
        else {"action": "WAIT", "symbol": "", "confidence": 0, "stop_loss_pct": 0.0, "reason": pm_res.get("error")}
    )

    # 4) Python 固定ルールのリスク管理で最終審査
    guard_result = evaluate_order_guard(pm_proposal, account_state, risk_config)

    return {
        "market": "jp",
        "mode": "shadow",
        "data_source": "yfinance",
        "universe_count": len(snapshots),
        "long_proposal": long_data,
        "short_proposal": short_data,
        "pm_proposal": pm_proposal,
        "risk_guard": guard_result,
        "decision": guard_result.get("final_action", "WAIT"),
        "symbol": guard_result.get("symbol", ""),
        "position_value": guard_result.get("position_value", 0.0),
    }
