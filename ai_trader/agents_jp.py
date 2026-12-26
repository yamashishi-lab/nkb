import json
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import yfinance as yf

from ai_trader.llm_client import LLMClient
from ai_trader.risk_guard import (
    RiskConfig,
    build_stage_risk_config,
    evaluate_portfolio_guard,
)

# 日本株監視ユニバース（半導体・電線・防衛・宇宙・金融・高ボラ成長株）
DEFAULT_JP_UNIVERSE = [
    "7203.T",  # トヨタ自動車
    "8035.T",  # 東京エレクトロン
    "6857.T",  # アドバンテスト
    "6146.T",  # ディスコ
    "6920.T",  # レーザーテック
    "5803.T",  # フジクラ
    "7011.T",  # 三菱重工業
    "7012.T",  # 川崎重工業
    "9984.T",  # ソフトバンクグループ
    "8306.T",  # 三菱UFJフィナンシャルG
    "5595.T",  # QPS研究所
    "3350.T",  # メタプラネット
]


def _calc_rsi(series: pd.Series, period: int = 14) -> float:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(window=period).mean()
    loss = (-delta.clip(upper=0)).rolling(window=period).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    val = rsi.iloc[-1]
    return round(float(val), 2) if pd.notna(val) else 50.0


def _extract_proposal_list(data: Any, preferred_key: str) -> List[Dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    val = data.get(preferred_key)
    if isinstance(val, list):
        return [x for x in val if isinstance(x, dict)]
    for v in data.values():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            return v
    if data.get("action") and data.get("symbol") is not None:
        return [data]
    return []


def _format_review_feedback(
    review_summary: Optional[Dict[str, Any]],
    recent_history: Optional[List[Dict[str, Any]]],
) -> str:
    summary = review_summary if isinstance(review_summary, dict) else {}
    wins = int(summary.get("wins") or 0)
    losses = int(summary.get("losses") or 0)
    flats = int(summary.get("flats") or 0)
    wr = float(summary.get("win_rate_pct") or 0.0)
    avg_r = float(summary.get("avg_strategy_return_pct") or 0.0)

    lines = [f"通算採点: {wins}勝 {losses}敗 {flats}分 / 勝率 {wr:.1f}% / 平均戦略リターン {avg_r:+.2f}%"]
    reviewed = [
        r for r in (recent_history or [])
        if isinstance(r, dict) and r.get("reviewed") and str(r.get("outcome") or "") in ("WIN", "LOSS", "FLAT")
    ]
    reviewed.sort(key=lambda x: str(x.get("reviewed_at_jst") or x.get("executed_at_jst") or ""), reverse=True)
    if reviewed:
        lines.append("直近の採点結果（負けパターンは回避、勝ちパターンは優先）:")
        for r in reviewed[:6]:
            lines.append(
                f"- {r.get('symbol')} {r.get('decision')} -> {r.get('outcome')} "
                f"({float(r.get('strategy_return_pct') or 0.0):+.2f}%, 確信{r.get('confidence', 0)}%) "
                f"理由:{str(r.get('reason') or '')[:60]}"
            )
    else:
        lines.append("採点済みの過去トレードはまだ蓄積中です。")
    return "\n".join(lines)


def _summarize_proposals(items: List[Dict[str, Any]], fallback_error: str = "") -> Dict[str, Any]:
    if not items:
        return {"action": "WAIT", "symbol": "-", "confidence": 0, "thesis": fallback_error or "提案なし"}
    ordered = sorted(items, key=lambda x: float(x.get("confidence") or 0), reverse=True)
    top = ordered[0]
    parts = [
        f"[{x.get('symbol', '-')}:{x.get('action', 'WAIT')}({x.get('confidence', 0)}%)] {str(x.get('thesis') or x.get('reason') or '')[:90]}"
        for x in ordered[:4]
    ]
    return {
        "action": str(top.get("action") or "WAIT").upper(),
        "symbol": str(top.get("symbol") or "-").upper(),
        "confidence": int(round(float(top.get("confidence") or 0))),
        "thesis": " / ".join(parts),
    }


def fetch_jp_market_snapshot(symbols: Optional[List[str]] = None) -> List[Dict[str, Any]]:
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

            close = df["Close"].astype(float).dropna()
            high = df["High"].astype(float).reindex(close.index)
            low = df["Low"].astype(float).reindex(close.index)
            vol = df["Volume"].astype(float).reindex(close.index).fillna(0.0)
            if len(close) < 30:
                continue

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
            vol_avg5 = float(vol.rolling(5).mean().iloc[-1])
            vol_ratio = (float(vol.iloc[-1]) / vol_avg20) if vol_avg20 > 0 else 1.0
            vol_ratio_5d = (vol_avg5 / vol_avg20) if vol_avg20 > 0 else 1.0

            hi20 = float(high.rolling(20).max().iloc[-1])
            lo20 = float(low.rolling(20).min().iloc[-1])
            trend = "UP" if (last_c > ma20 and ma20 >= ma50) else ("DOWN" if (last_c < ma20 and ma20 <= ma50) else "RANGE")

            snapshots.append(
                {
                    "symbol": sym,
                    "close": round(last_c, 1),
                    "trend": trend,
                    "ma20_gap_pct": round((last_c / ma20 - 1.0) * 100, 2) if ma20 > 0 else 0.0,
                    "ma50_gap_pct": round((last_c / ma50 - 1.0) * 100, 2) if ma50 > 0 else 0.0,
                    "ret_5d_pct": round(ret_5d * 100, 2),
                    "ret_20d_pct": round(ret_20d * 100, 2),
                    "dist_high20_pct": round((last_c / hi20 - 1.0) * 100, 2) if hi20 > 0 else 0.0,
                    "dist_low20_pct": round((last_c / lo20 - 1.0) * 100, 2) if lo20 > 0 else 0.0,
                    "rsi14": _calc_rsi(close, 14),
                    "atr_pct": round(atr_pct * 100, 2),
                    "vol_ratio": round(vol_ratio, 2),
                    "vol_ratio_5d": round(vol_ratio_5d, 2),
                }
            )
        except Exception as e:
            print(f"[JP] {sym} 取得スキップ: {e}")

    return snapshots


def run_jp_agents(
    llm: LLMClient,
    account_state: Dict[str, Any],
    symbols: Optional[List[str]] = None,
    risk_config: Optional[RiskConfig] = None,
    review_summary: Optional[Dict[str, Any]] = None,
    recent_history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """日本株の複数銘柄 Long / Short / PM 合議を実行し、資金ステージ別Risk Guardで審査する"""
    equity = float(account_state.get("equity") or 0.0)
    auto_cfg, stage_meta = build_stage_risk_config(equity, "jp")
    cfg = risk_config or auto_cfg

    snapshots = fetch_jp_market_snapshot(symbols)
    if not snapshots:
        return {
            "market": "jp",
            "mode": "shadow",
            "stage": cfg.stage,
            "stage_meta": stage_meta,
            "data_source": "yfinance",
            "decision": "WAIT",
            "symbol": "",
            "position_value": 0.0,
            "decisions": [],
            "price_map": {},
            "note": "日本株スナップショット取得失敗のため見送り",
        }

    price_map = {s["symbol"]: float(s["close"]) for s in snapshots}
    market_json = json.dumps(snapshots, ensure_ascii=False, indent=2)
    feedback_txt = _format_review_feedback(review_summary, recent_history)
    held_list = [
        str(p.get("symbol") or "")
        for p in (account_state.get("open_positions") or [])
        if isinstance(p, dict) and p.get("symbol")
    ]
    max_cand = int(cfg.max_candidates_per_run)

    # 1) Long（買い目線）エージェント（複数候補）
    long_res = llm.generate_json(
        system_prompt=(
            f"あなたは日本株専任のロング（買い）戦略アナリストです。現在の運用ギアは {cfg.stage} です。\n"
            f"方針: {stage_meta['policy']}\n"
            f"・1銘柄に縛らず、東証の値幅・トレンド継続性・出来高倍率を踏まえて買い候補を最大{max_cand}銘柄まで提案してください。\n"
            "・年末年始等の単日薄商い(vol_ratio)だけで一律WAITにせず、vol_ratio_5d・trend・ATR%・MA乖離を総合評価してください。\n"
            "・AGGRESSIVE時はボラティリティの高い上昇初動・押し目を積極的に提案し、DEFENSIVE時は厳選してください。\n"
            "・stop_loss_pct は必ず小数（例: 0.05 = 5%）で指定してください。\n"
            "必ずJSONオブジェクトのみで出力: "
            '{"proposals":[{"action":"BUY","symbol":"XXXX.T","confidence":0-100,"stop_loss_pct":0.02-0.12,"thesis":"簡潔な根拠"}]}'
        ),
        user_prompt=(
            f"【保有中（新規重複不可）】{held_list}\n"
            f"【日本株日足スナップショット】\n{market_json}"
        ),
        temperature=0.25,
    )

    # 2) Short（売り・過熱警戒）エージェント（複数候補）
    short_res = llm.generate_json(
        system_prompt=(
            f"あなたは日本株専任のショート（空売り・反落狙い）戦略アナリストです。現在の運用ギアは {cfg.stage} です。\n"
            f"方針: {stage_meta['policy']}\n"
            f"・1銘柄に縛らず、過熱失速や下降トレンド転換の売り候補を最大{max_cand}銘柄まで提案してください。\n"
            "・単日の薄商い(vol_ratio)だけで一律WAITにせず、RSI過熱・dist_high20_pct・MA割れ・trend=DOWNを重視してください。\n"
            "・stop_loss_pct は必ず小数（例: 0.05 = 5%）で指定してください。\n"
            "必ずJSONオブジェクトのみで出力: "
            '{"proposals":[{"action":"SHORT","symbol":"XXXX.T","confidence":0-100,"stop_loss_pct":0.02-0.12,"thesis":"簡潔な根拠"}]}'
        ),
        user_prompt=(
            f"【保有中（新規重複不可）】{held_list}\n"
            f"【日本株日足スナップショット】\n{market_json}"
        ),
        temperature=0.25,
    )

    long_list = _extract_proposal_list(long_res.get("data"), "proposals") if long_res.get("ok") else []
    short_list = _extract_proposal_list(short_res.get("data"), "proposals") if short_res.get("ok") else []

    # 3) PM（統合・複数銘柄採用）エージェント
    pm_res = llm.generate_json(
        system_prompt=(
            f"あなたは日本株ポートフォリオマネージャーです。現在の運用ギアは {cfg.stage}（最低確信度目安 {cfg.min_confidence}% / 最大提案数 {max_cand}件）です。\n"
            f"方針: {stage_meta['policy']}\n"
            "・1銘柄に絞らず、ロング案・ショート案の両方から期待値がある銘柄を上限件数まで採用してください。\n"
            "・過去の採点結果（フィードバック）を参照し、連敗パターンを避け、勝ちやすい方向・指標を優先してください。\n"
            "・AGGRESSIVE時は機会損失を避けるため、根拠がある銘柄を単日vol_ratioの低さだけでWAITにしないでください。\n"
            "・保有中銘柄は重複採用せず、stop_loss_pct は小数（例: 0.05 = 5%）で出力してください。\n"
            "必ずJSONオブジェクトのみで出力: "
            '{"decisions":[{"action":"BUY"|"SHORT"|"WAIT","symbol":"XXXX.T","confidence":0-100,"stop_loss_pct":0.02-0.12,"reason":"統合判断の理由"}]}'
        ),
        user_prompt=(
            f"【過去の採点フィードバック】\n{feedback_txt}\n\n"
            f"【保有中銘柄】{held_list}\n\n"
            f"【市場データ】\n{market_json}\n\n"
            f"【ロング案】\n{json.dumps(long_list, ensure_ascii=False)}\n\n"
            f"【ショート案】\n{json.dumps(short_list, ensure_ascii=False)}"
        ),
        temperature=0.15,
    )

    pm_decisions = (
        _extract_proposal_list(pm_res.get("data"), "decisions")
        if pm_res.get("ok")
        else [{
            "action": "WAIT",
            "symbol": "",
            "confidence": 0,
            "stop_loss_pct": 0.0,
            "reason": str(pm_res.get("error") or "PM応答エラー"),
        }]
    )
    if not pm_decisions:
        pm_decisions = [{"action": "WAIT", "symbol": "", "confidence": 0, "stop_loss_pct": 0.0, "reason": "採用基準を満たす銘柄なし"}]

    # 4) 資金ステージ別・複数銘柄リスク審査
    guard_result = evaluate_portfolio_guard(pm_decisions, account_state, cfg)
    guarded_decisions = guard_result.get("decisions") or []

    # 既存 ui_panel.py 互換サマリー
    top_dec = next((d for d in guarded_decisions if d.get("decision") in ("BUY", "SHORT") and d.get("approved")), guarded_decisions[0] if guarded_decisions else {})
    pm_summary = {
        "action": str(top_dec.get("decision") or "WAIT"),
        "symbol": str(top_dec.get("symbol") or ""),
        "confidence": int(top_dec.get("confidence") or 0),
        "stop_loss_pct": float(top_dec.get("stop_loss_pct") or 0.0),
        "reason": str(top_dec.get("reason") or ""),
    }

    return {
        "market": "jp",
        "mode": "shadow",
        "stage": cfg.stage,
        "stage_meta": stage_meta,
        "data_source": "yfinance",
        "universe_count": len(snapshots),
        "long_proposals": long_list,
        "short_proposals": short_list,
        "long_proposal": _summarize_proposals(long_list, str(long_res.get("error") or "")),
        "short_proposal": _summarize_proposals(short_list, str(short_res.get("error") or "")),
        "pm_proposal": pm_summary,
        "risk_guard": {
            "approved": guard_result["approved"],
            "final_action": guard_result["final_action"],
            "symbol": guard_result["symbol"],
            "position_value": guard_result["position_value"],
            "approved_count": guard_result["approved_count"],
            "remaining_risk_pct": guard_result["remaining_risk_pct"],
            "reasons": guard_result["reasons"],
        },
        "decisions": guarded_decisions,
        "decision": guard_result["final_action"],
        "symbol": guard_result["symbol"],
        "position_value": guard_result["position_value"],
        "price_map": price_map,
    }
