import html
import json
from typing import Any, Dict, List, Tuple

import streamlit as st

try:
    from storage_kv import supabase_rest_get
except Exception:
    supabase_rest_get = None


_AIT_CSS = """
<style>
.ait-shell{font-family:'Plus Jakarta Sans',sans-serif;color:#e2e8f0;margin-top:2px;}
.ait-hero{
    background:radial-gradient(circle at top right,rgba(168,85,247,0.16),transparent 60%),linear-gradient(145deg,#0f172a 0%,#070b14 100%);
    border:1px solid rgba(56,189,248,0.28);
    border-left:3px solid #38bdf8;
    border-radius:10px;
    padding:8px 11px;
    margin-bottom:6px;
    box-shadow:0 6px 18px rgba(0,0,0,0.45);
}
.ait-hero-top{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;}
.ait-title{
    font-family:'Cinzel',serif;
    font-size:13.5px;
    font-weight:800;
    letter-spacing:1.1px;
    background:linear-gradient(90deg,#f8fafc 0%,#38bdf8 55%,#c084fc 100%);
    -webkit-background-clip:text;
    -webkit-text-fill-color:transparent;
    line-height:1.2;
}
.ait-sub{font-family:'JetBrains Mono',monospace;font-size:9.3px;color:#94a3b8;margin-top:3px;line-height:1.35;}
.ait-mode-pill{
    display:inline-flex;align-items:center;gap:4px;
    padding:2px 7px;border-radius:999px;
    font-family:'JetBrains Mono',monospace;font-size:9px;font-weight:800;letter-spacing:0.4px;
    border:1px solid rgba(56,189,248,0.45);background:rgba(14,165,233,0.14);color:#7dd3fc;
    white-space:nowrap;
}
.ait-mode-agg{border-color:rgba(249,115,22,0.55);background:rgba(249,115,22,0.16);color:#fdba74;}
.ait-mode-bal{border-color:rgba(56,189,248,0.55);background:rgba(14,165,233,0.16);color:#7dd3fc;}
.ait-mode-def{border-color:rgba(16,185,129,0.55);background:rgba(16,185,129,0.16);color:#6ee7b7;}
.ait-meta-strip{
    display:flex;align-items:center;gap:5px;flex-wrap:wrap;
    margin:3px 0 6px 0;font-family:'JetBrains Mono',monospace;font-size:9.2px;color:#94a3b8;
}
.ait-chip{
    background:rgba(15,23,42,0.9);border:1px solid rgba(148,163,184,0.22);
    border-radius:5px;padding:2px 6px;white-space:nowrap;font-variant-numeric:tabular-nums;
}
.ait-kpi-grid{
    display:grid;grid-template-columns:repeat(4,1fr);gap:5px;margin-bottom:6px;
}
@media (max-width:480px){.ait-kpi-grid{grid-template-columns:repeat(2,1fr);}}
.ait-kpi-card{
    background:linear-gradient(180deg,rgba(15,23,42,0.94) 0%,rgba(2,6,23,0.96) 100%);
    border:1px solid rgba(148,163,184,0.18);
    border-radius:8px;padding:6px 8px;min-width:0;
    box-shadow:0 3px 10px rgba(0,0,0,0.35);
}
.ait-kpi-lbl{font-size:8.8px;color:#94a3b8;font-weight:700;letter-spacing:0.3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.ait-kpi-val{
    font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;
    font-size:13.8px;font-weight:800;color:#f8fafc;margin-top:2px;line-height:1.15;
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
.ait-kpi-sub{font-family:'JetBrains Mono',monospace;font-size:8.5px;color:#64748b;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.ait-sec-lbl{
    font-family:'JetBrains Mono',monospace;font-size:9.8px;font-weight:800;color:#7dd3fc;
    letter-spacing:0.6px;margin:8px 0 4px 1px;display:flex;align-items:center;justify-content:space-between;
}
.ait-sig-card{
    background:linear-gradient(180deg,#0f172a 0%,#070b14 100%);
    border:1px solid rgba(148,163,184,0.2);
    border-left:3px solid #64748b;
    border-radius:9px;padding:8px 10px;margin-bottom:6px;
}
.ait-sig-buy{border-left-color:#10b981;}
.ait-sig-short{border-left-color:#f43f5e;}
.ait-sig-wait{border-left-color:#64748b;}
.ait-sig-top{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;}
.ait-sig-sym{font-family:'JetBrains Mono',monospace;font-size:13.5px;font-weight:800;color:#f8fafc;}
.ait-badge{
    display:inline-flex;align-items:center;gap:3px;
    padding:1.5px 6px;border-radius:4px;
    font-family:'JetBrains Mono',monospace;font-size:9px;font-weight:800;white-space:nowrap;
}
.ait-b-buy{background:rgba(16,185,129,0.2);border:1px solid rgba(16,185,129,0.55);color:#6ee7b7;}
.ait-b-short{background:rgba(244,63,94,0.2);border:1px solid rgba(244,63,94,0.55);color:#fda4af;}
.ait-b-wait{background:rgba(100,116,139,0.2);border:1px solid rgba(148,163,184,0.35);color:#cbd5e1;}
.ait-b-win{background:rgba(16,185,129,0.22);border:1px solid rgba(16,185,129,0.5);color:#6ee7b7;}
.ait-b-loss{background:rgba(239,68,68,0.22);border:1px solid rgba(239,68,68,0.5);color:#fca5a5;}
.ait-b-flat{background:rgba(250,204,21,0.16);border:1px solid rgba(250,204,21,0.45);color:#fde047;}
.ait-bar-bg{width:100%;height:4px;background:rgba(15,23,42,0.95);border-radius:3px;overflow:hidden;margin:5px 0 4px 0;border:1px solid rgba(148,163,184,0.14);}
.ait-bar-fill{height:100%;border-radius:3px;}
.ait-reason{font-size:10.3px;color:#cbd5e1;line-height:1.48;margin-top:3px;}
.ait-agent-grid{display:grid;grid-template-columns:1fr 1fr;gap:5px;margin-top:5px;}
@media (max-width:480px){.ait-agent-grid{grid-template-columns:1fr;}}
.ait-agent-box{
    background:rgba(2,6,23,0.78);border:1px solid rgba(148,163,184,0.16);
    border-radius:7px;padding:6px 8px;font-size:10px;line-height:1.45;
}
.ait-agent-hdr{font-family:'JetBrains Mono',monospace;font-size:9.8px;font-weight:800;margin-bottom:2px;}
.ait-spark-wrap{
    background:rgba(2,6,23,0.84);border:1px solid rgba(56,189,248,0.22);
    border-radius:8px;padding:7px 9px;margin-bottom:6px;
}
.ait-tbl-wrap{
    width:100%;overflow-x:auto;background:#070b14;
    border:1px solid rgba(56,189,248,0.22);border-radius:8px;margin-top:3px;
}
.ait-tbl{width:100%;border-collapse:collapse;font-size:10px;color:#e2e8f0;font-variant-numeric:tabular-nums;}
.ait-tbl th{
    background:#111a2e;color:#7dd3fc;font-family:'JetBrains Mono',monospace;
    font-size:9px;font-weight:800;padding:5px 7px;text-align:left;
    border-bottom:1px solid rgba(56,189,248,0.25);white-space:nowrap;
}
.ait-tbl td{
    padding:5px 7px;border-bottom:1px solid rgba(148,163,184,0.1);
    vertical-align:top;line-height:1.35;
}
.ait-tbl tr:hover td{background:rgba(56,189,248,0.05);}
.ait-mono{font-family:'JetBrains Mono',monospace;white-space:nowrap;}
.ait-reason-td{max-width:210px;min-width:120px;color:#cbd5e1;font-size:9.6px;}
.ait-empty{
    background:rgba(15,23,42,0.55);border:1px dashed rgba(148,163,184,0.28);
    border-radius:8px;padding:9px 11px;font-size:10.5px;color:#94a3b8;text-align:center;
}
.ait-pos-grid{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:5px;}
.ait-pos-pill{
    background:rgba(15,23,42,0.92);border:1px solid rgba(56,189,248,0.3);
    border-radius:7px;padding:4px 8px;font-family:'JetBrains Mono',monospace;
    font-size:9.5px;color:#e2e8f0;font-variant-numeric:tabular-nums;
}
</style>
"""


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except Exception:
        return default


def _safe_int(v: Any, default: int = 0) -> int:
    try:
        return int(float(v))
    except Exception:
        return default


def _fetch_kv(key: str, default: Any = None) -> Any:
    """storage_kv.py 経由で Supabase kv_store から最新値を取得する"""
    if supabase_rest_get is None:
        return default
    try:
        ok, val = supabase_rest_get(key)
        if ok and val is not None:
            if isinstance(val, str):
                try:
                    return json.loads(val)
                except Exception:
                    return default
            return val
    except Exception:
        pass
    return default


def _infer_capital_stage(equity: float, market: str) -> Tuple[str, str, str]:
    """仮想資産額から推奨の攻守ステージ（表示ガイド）を返す"""
    if market == "jp":
        if equity <= 0:
            return "STAGE 1 · AGGRESSIVE", "ait-mode-agg", "目安リスク 2.0–3.0%"
        if equity < 3_000_000:
            return "STAGE 1 · AGGRESSIVE", "ait-mode-agg", "ボラ重視・リスク 2.0–3.0%"
        if equity < 10_000_000:
            return "STAGE 2 · BALANCED", "ait-mode-bal", "標準選別・リスク 1.5–2.0%"
        return "STAGE 3 · DEFENSIVE", "ait-mode-def", "安全重視・リスク 0.75–1.25%"
    else:
        if equity <= 0:
            return "STAGE 1 · AGGRESSIVE", "ait-mode-agg", "目安リスク 2.0–3.0%"
        if equity < 20_000:
            return "STAGE 1 · AGGRESSIVE", "ait-mode-agg", "ボラ重視・リスク 2.0–3.0%"
        if equity < 65_000:
            return "STAGE 2 · BALANCED", "ait-mode-bal", "標準選別・リスク 1.5–2.0%"
        return "STAGE 3 · DEFENSIVE", "ait-mode-def", "安全重視・リスク 0.75–1.25%"


def _badge_for_action(action: str) -> Tuple[str, str, str]:
    """(card_cls, badge_cls, label)"""
    a = str(action or "WAIT").strip().upper()
    if a == "BUY":
        return "ait-sig-buy", "ait-b-buy", "BUY"
    if a == "SHORT":
        return "ait-sig-short", "ait-b-short", "SHORT"
    return "ait-sig-wait", "ait-b-wait", "WAIT"


def _badge_for_outcome(outcome: str) -> str:
    o = str(outcome or "PENDING").strip().upper()
    if o == "WIN":
        return '<span class="ait-badge ait-b-win">WIN</span>'
    if o == "LOSS":
        return '<span class="ait-badge ait-b-loss">LOSS</span>'
    if o == "FLAT":
        return '<span class="ait-badge ait-b-flat">FLAT</span>'
    if o == "SKIP":
        return '<span class="ait-badge ait-b-wait">SKIP</span>'
    return '<span class="ait-badge ait-b-wait">WAIT</span>'


def _fmt_money(val: float, currency: str) -> str:
    c = str(currency or "").upper()
    if c == "USD":
        return f"${val:,.0f}" if abs(val) >= 100 else f"${val:,.2f}"
    if c == "JPY":
        return f"¥{val:,.0f}"
    return f"{val:,.0f}"


def _build_return_sparkline_html(history: List[Dict[str, Any]]) -> str:
    """採点済みトレードの累積戦略リターン推移（ミニSVG）"""
    scored = [
        r for r in history
        if isinstance(r, dict)
        and r.get("reviewed")
        and str(r.get("outcome") or "").upper() in ("WIN", "LOSS", "FLAT")
        and r.get("strategy_return_pct") is not None
    ]
    if len(scored) < 2:
        return (
            '<div class="ait-spark-wrap">'
            '<div style="display:flex;justify-content:space-between;align-items:center;">'
            '<span style="font-family:\'JetBrains Mono\',monospace;font-size:9.3px;color:#7dd3fc;font-weight:800;">CUMULATIVE RETURN</span>'
            f'<span style="font-family:\'JetBrains Mono\',monospace;font-size:9px;color:#64748b;">採点済 {len(scored)}件 / 2件以上で推移グラフ表示</span>'
            '</div></div>'
        )

    scored_sorted = sorted(scored, key=lambda x: str(x.get("executed_at_jst") or ""))
    cum = [0.0]
    acc = 0.0
    for r in scored_sorted:
        acc += _safe_float(r.get("strategy_return_pct"), 0.0)
        cum.append(round(acc, 2))

    mn, mx = min(cum), max(cum)
    span = max(mx - mn, 0.5)
    w, h = 340.0, 58.0
    pts = []
    for i, v in enumerate(cum):
        x = round(8.0 + (i / max(len(cum) - 1, 1)) * (w - 16.0), 1)
        y = round(48.0 - ((v - mn) / span) * 34.0, 1)
        pts.append((x, y))

    poly_pts = " ".join(f"{x},{y}" for x, y in pts)
    area_pts = f"{pts[0][0]},50 {poly_pts} {pts[-1][0]},50"
    y0 = round(48.0 - ((0.0 - mn) / span) * 34.0, 1)
    end_val = cum[-1]
    stroke = "#10b981" if end_val >= 0 else "#f43f5e"
    fill = "rgba(16,185,129,0.16)" if end_val >= 0 else "rgba(244,63,94,0.16)"

    return (
        '<div class="ait-spark-wrap">'
        '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:3px;">'
        f'<span style="font-family:\'JetBrains Mono\',monospace;font-size:9.3px;color:#7dd3fc;font-weight:800;">CUMULATIVE RETURN ({len(scored_sorted)} trades)</span>'
        f'<span style="font-family:\'JetBrains Mono\',monospace;font-size:10.5px;color:{stroke};font-weight:800;">{end_val:+.2f}%</span>'
        '</div>'
        f'<svg viewBox="0 0 {int(w)} {int(h)}" width="100%" style="max-height:60px;display:block;">'
        f'<line x1="8" y1="{y0}" x2="{int(w-8)}" y2="{y0}" stroke="rgba(148,163,184,0.3)" stroke-width="0.9" stroke-dasharray="3,2"/>'
        f'<polygon points="{area_pts}" fill="{fill}"/>'
        f'<polyline fill="none" stroke="{stroke}" stroke-width="2" points="{poly_pts}"/>'
        f'<circle cx="{pts[-1][0]}" cy="{pts[-1][1]}" r="3" fill="{stroke}" stroke="#070b14" stroke-width="1"/>'
        '</svg></div>'
    )


def _extract_signal_items(last_run: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    現行の単一銘柄形式と、将来の複数銘柄形式（decisions / signals / candidates）の両方を
    統一リストとして抽出する。
    """
    for list_key in ("decisions", "signals", "candidates", "portfolio_actions"):
        raw_list = last_run.get(list_key)
        if isinstance(raw_list, list) and raw_list:
            items = []
            for row in raw_list:
                if not isinstance(row, dict):
                    continue
                items.append({
                    "symbol": str(row.get("symbol") or "-"),
                    "action": str(row.get("decision") or row.get("final_action") or row.get("action") or "WAIT").upper(),
                    "confidence": _safe_int(row.get("confidence"), 0),
                    "stop_loss_pct": _safe_float(row.get("stop_loss_pct"), 0.0),
                    "position_value": _safe_float(row.get("position_value"), 0.0),
                    "reason": str(row.get("reason") or row.get("thesis") or ""),
                    "approved": row.get("approved"),
                })
            if items:
                return items

    pm_p = last_run.get("pm_proposal") if isinstance(last_run.get("pm_proposal"), dict) else {}
    guard = last_run.get("risk_guard") if isinstance(last_run.get("risk_guard"), dict) else {}
    return [{
        "symbol": str(last_run.get("symbol") or pm_p.get("symbol") or "-"),
        "action": str(last_run.get("decision") or guard.get("final_action") or pm_p.get("action") or "WAIT").upper(),
        "confidence": _safe_int(pm_p.get("confidence"), 0),
        "stop_loss_pct": _safe_float(pm_p.get("stop_loss_pct"), 0.0),
        "position_value": _safe_float(last_run.get("position_value"), 0.0),
        "reason": str(pm_p.get("reason") or last_run.get("note") or ""),
        "approved": guard.get("approved"),
    }]


def _render_open_positions_html(open_positions: Any, currency: str) -> str:
    if not isinstance(open_positions, list) or not open_positions:
        return '<div class="ait-empty">現在保有中の仮想ポジションはありません（次のシグナル待機中）</div>'
    pills = []
    for pos in open_positions:
        if isinstance(pos, dict):
            sym = html.escape(str(pos.get("symbol") or "-"))
            side = html.escape(str(pos.get("side") or pos.get("action") or "LONG").upper())
            size = _safe_float(pos.get("position_value") or pos.get("notional") or 0.0)
            entry = _safe_float(pos.get("entry_price") or 0.0)
            side_col = "#fda4af" if side in ("SHORT", "SELL") else "#6ee7b7"
            extra = f" · @{entry:,.2f}" if entry > 0 else ""
            sz_txt = f" · {_fmt_money(size, currency)}" if size > 0 else ""
            pills.append(f'<div class="ait-pos-pill"><b style="color:{side_col};">{side}</b> <b>{sym}</b>{extra}{sz_txt}</div>')
        else:
            pills.append(f'<div class="ait-pos-pill">{html.escape(str(pos))}</div>')
    return f'<div class="ait-pos-grid">{"".join(pills)}</div>'


def _render_history_table_html(history: List[Dict[str, Any]]) -> str:
    if not history:
        return '<div class="ait-empty">履歴データはまだありません。</div>'
    sorted_hist = sorted(
        [r for r in history if isinstance(r, dict)],
        key=lambda x: str(x.get("executed_at_jst") or ""),
        reverse=True,
    )[:50]
    rows_html = []
    for r in sorted_hist:
        ts = str(r.get("executed_at_jst") or "-")
        ts_short = ts[5:16] if len(ts) >= 16 else ts
        sym = html.escape(str(r.get("symbol") or "-"))
        dec = str(r.get("decision") or "WAIT").upper()
        _, dec_cls, dec_lbl = _badge_for_action(dec)
        conf = _safe_int(r.get("confidence"), 0)
        ep = r.get("entry_price")
        ep_txt = f"{_safe_float(ep):,.2f}" if ep is not None and _safe_float(ep) > 0 else "-"
        out_badge = _badge_for_outcome(str(r.get("outcome") or "PENDING"))
        ret_v = r.get("strategy_return_pct")
        if ret_v is None:
            ret_html = '<span style="color:#64748b;">-</span>'
        else:
            rf = _safe_float(ret_v, 0.0)
            rc = "#6ee7b7" if rf > 0 else ("#fca5a5" if rf < 0 else "#cbd5e1")
            ret_html = f'<span style="color:{rc};font-weight:700;">{rf:+.2f}%</span>'
        reason = html.escape(str(r.get("reason") or "")[:95])
        rows_html.append(
            f'<tr>'
            f'<td class="ait-mono" style="color:#94a3b8;">{html.escape(ts_short)}</td>'
            f'<td class="ait-mono"><b>{sym}</b></td>'
            f'<td><span class="ait-badge {dec_cls}">{dec_lbl}</span></td>'
            f'<td class="ait-mono">{conf}%</td>'
            f'<td class="ait-mono">{ep_txt}</td>'
            f'<td>{out_badge}</td>'
            f'<td class="ait-mono">{ret_html}</td>'
            f'<td class="ait-reason-td">{reason}</td>'
            f'</tr>'
        )
    return (
        '<div class="ait-tbl-wrap"><table class="ait-tbl">'
        '<thead><tr><th>時刻</th><th>銘柄</th><th>判断</th><th>確信</th><th>価格</th><th>採点</th><th>損益率</th><th>根拠</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table></div>'
    )


def _render_market_tab(market: str, label: str) -> None:
    last_run = _fetch_kv(f"ai_trader_last_run_{market}", {})
    if not isinstance(last_run, dict) or not last_run:
        fallback = _fetch_kv("ai_trader_last_run", {})
        if isinstance(fallback, dict) and str(fallback.get("market") or "").lower() == market:
            last_run = fallback

    account = _fetch_kv(f"ai_trader_account_state_{market}", {})
    summary = _fetch_kv(f"ai_trader_review_summary_{market}", {})
    history = _fetch_kv(f"ai_trader_history_{market}", [])
    if not isinstance(account, dict):
        account = {}
    if not isinstance(summary, dict):
        summary = {}
    if not isinstance(history, list):
        history = []

    if not isinstance(last_run, dict) or not last_run:
        st.markdown(f'<div class="ait-empty">{html.escape(label)}の実行データがまだ Supabase にありません。</div>', unsafe_allow_html=True)
        return

    currency = str(account.get("currency") or ("JPY" if market == "jp" else "USD"))
    equity = _safe_float(account.get("equity"), 0.0)
    consec_loss = _safe_int(account.get("consecutive_losses"), 0)
    open_positions = account.get("open_positions") if isinstance(account.get("open_positions"), list) else []
    stage_lbl, stage_cls, stage_hint = _infer_capital_stage(equity, market)

    executed_at = str(last_run.get("executed_at_jst") or "-")
    mode_str = str(last_run.get("mode") or "shadow")
    win_rate = _safe_float(summary.get("win_rate_pct"), 0.0)
    avg_ret = _safe_float(summary.get("avg_strategy_return_pct"), 0.0)
    total_logs = _safe_int(summary.get("total_logs"), len(history))
    wins = _safe_int(summary.get("wins"), 0)
    losses = _safe_int(summary.get("losses"), 0)
    flats = _safe_int(summary.get("flats"), 0)
    avg_col = "#6ee7b7" if avg_ret > 0 else ("#fca5a5" if avg_ret < 0 else "#f8fafc")
    wr_col = "#6ee7b7" if win_rate >= 55 else ("#fde047" if win_rate >= 45 else "#cbd5e1")
    loss_col = "#fca5a5" if consec_loss >= 3 else "#f8fafc"

    # 1) ステータス・資金ステージストリップ
    st.markdown(
        '<div class="ait-meta-strip">'
        f'<span class="ait-mode-pill {stage_cls}">{html.escape(stage_lbl)}</span>'
        f'<span class="ait-chip">{html.escape(stage_hint)}</span>'
        f'<span class="ait-chip">更新 {html.escape(executed_at[5:16] if len(executed_at) >= 16 else executed_at)}</span>'
        f'<span class="ait-chip">MODE: {html.escape(mode_str.upper())}</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    # 2) コンパクト4列KPIグリッド（st.metricを廃止）
    st.markdown(
        '<div class="ait-kpi-grid">'
        f'<div class="ait-kpi-card"><div class="ait-kpi-lbl">仮想資産</div><div class="ait-kpi-val">{_fmt_money(equity, currency) if equity > 0 else "-"}</div><div class="ait-kpi-sub">保有 {len(open_positions)}銘柄</div></div>'
        f'<div class="ait-kpi-card"><div class="ait-kpi-lbl">検証勝率</div><div class="ait-kpi-val" style="color:{wr_col};">{win_rate:.1f}%</div><div class="ait-kpi-sub">{wins}勝 {losses}敗 {flats}分</div></div>'
        f'<div class="ait-kpi-card"><div class="ait-kpi-lbl">平均リターン</div><div class="ait-kpi-val" style="color:{avg_col};">{avg_ret:+.2f}%</div><div class="ait-kpi-sub">記録 {total_logs}件</div></div>'
        f'<div class="ait-kpi-card"><div class="ait-kpi-lbl">連敗数</div><div class="ait-kpi-val" style="color:{loss_col};">{consec_loss}</div><div class="ait-kpi-sub">日次損益 {_safe_float(account.get("daily_pnl_pct"), 0.0):+.2f}%</div></div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # 3) 最新シグナルカード（単一・複数銘柄の両対応）
    signal_items = _extract_signal_items(last_run)
    st.markdown(
        f'<div class="ait-sec-lbl"><span>LATEST SIGNALS ({len(signal_items)})</span><span style="color:#64748b;font-weight:600;">{html.escape(label)}</span></div>',
        unsafe_allow_html=True,
    )
    for sig in signal_items:
        card_cls, badge_cls, act_lbl = _badge_for_action(sig["action"])
        conf = max(0, min(100, _safe_int(sig.get("confidence"), 0)))
        bar_grad = (
            "linear-gradient(90deg,#059669,#34d399)" if act_lbl == "BUY"
            else ("linear-gradient(90deg,#be123c,#fb7185)" if act_lbl == "SHORT" else "linear-gradient(90deg,#475569,#94a3b8)")
        )
        sl_pct = _safe_float(sig.get("stop_loss_pct"), 0.0) * 100.0
        pv = _safe_float(sig.get("position_value"), 0.0)
        pv_txt = _fmt_money(pv, currency) if pv > 0 else "枠 0"
        sl_txt = f"SL -{sl_pct:.1f}%" if sl_pct > 0 else "SL -"
        reason_txt = html.escape(str(sig.get("reason") or "根拠データなし"))
        sym_txt = html.escape(str(sig.get("symbol") or "-"))
        st.markdown(
            f'<div class="ait-sig-card {card_cls}">'
            f'<div class="ait-sig-top">'
            f'<div style="display:flex;align-items:center;gap:6px;"><span class="ait-badge {badge_cls}">{act_lbl}</span><span class="ait-sig-sym">{sym_txt}</span></div>'
            f'<div class="ait-mono" style="font-size:9.3px;color:#94a3b8;">確信 <b style="color:#f8fafc;">{conf}%</b> · {sl_txt} · {pv_txt}</div>'
            f'</div>'
            f'<div class="ait-bar-bg"><div class="ait-bar-fill" style="width:{conf}%;background:{bar_grad};"></div></div>'
            f'<div class="ait-reason">{reason_txt}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    # 4) 合議詳細（折りたたみ）
    with st.expander("合議プロセス詳細（Long / Short / Risk Guard）", expanded=False):
        long_p = last_run.get("long_proposal") if isinstance(last_run.get("long_proposal"), dict) else {}
        short_p = last_run.get("short_proposal") if isinstance(last_run.get("short_proposal"), dict) else {}
        guard = last_run.get("risk_guard") if isinstance(last_run.get("risk_guard"), dict) else {}

        l_sym = html.escape(str(long_p.get("symbol") or "-"))
        l_act = html.escape(str(long_p.get("action") or "WAIT").upper())
        l_conf = _safe_int(long_p.get("confidence"), 0)
        l_th = html.escape(str(long_p.get("thesis") or "提案なし"))

        s_sym = html.escape(str(short_p.get("symbol") or "-"))
        s_act = html.escape(str(short_p.get("action") or "WAIT").upper())
        s_conf = _safe_int(short_p.get("confidence"), 0)
        s_th = html.escape(str(short_p.get("thesis") or "提案なし"))

        approved_ok = bool(guard.get("approved"))
        g_col = "#6ee7b7" if approved_ok else "#fca5a5"
        g_lbl = "APPROVED" if approved_ok else "BLOCKED"
        g_reasons = "".join(
            f'<div style="font-size:9.6px;color:#cbd5e1;margin-top:2px;">• {html.escape(str(r))}</div>'
            for r in (guard.get("reasons") or [])
        ) or '<div style="font-size:9.6px;color:#64748b;">理由記録なし</div>'

        st.markdown(
            '<div class="ait-agent-grid">'
            f'<div class="ait-agent-box" style="border-left:2px solid #10b981;"><div class="ait-agent-hdr" style="color:#6ee7b7;">LONG · {l_act} {l_sym} ({l_conf}%)</div><div style="color:#cbd5e1;font-size:9.6px;">{l_th}</div></div>'
            f'<div class="ait-agent-box" style="border-left:2px solid #f43f5e;"><div class="ait-agent-hdr" style="color:#fda4af;">SHORT · {s_act} {s_sym} ({s_conf}%)</div><div style="color:#cbd5e1;font-size:9.6px;">{s_th}</div></div>'
            '</div>'
            f'<div class="ait-agent-box" style="margin-top:5px;border-left:2px solid {g_col};"><div class="ait-agent-hdr" style="color:{g_col};">RISK GUARD · {g_lbl} → {html.escape(str(guard.get("final_action") or "WAIT"))}</div>{g_reasons}</div>',
            unsafe_allow_html=True,
        )

    # 5) 累積リターン推移（ミニSVG）
    st.markdown(_build_return_sparkline_html(history), unsafe_allow_html=True)

    # 6) 保有ポジション（複数銘柄対応）
    st.markdown(
        f'<div class="ait-sec-lbl"><span>OPEN POSITIONS ({len(open_positions)})</span><span style="color:#64748b;font-weight:600;">複数銘柄対応</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(_render_open_positions_html(open_positions, currency), unsafe_allow_html=True)

    # 7) 履歴テーブル（コンパクトHTML）
    st.markdown(
        f'<div class="ait-sec-lbl"><span>DECISION HISTORY</span><span style="color:#64748b;font-weight:600;">最新50件</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(_render_history_table_html(history), unsafe_allow_html=True)


def render_ai_trader_panel() -> None:
    """メインの Streamlit アプリから 1 行で呼び出す AI Trader 監視パネル"""
    st.markdown(_AIT_CSS, unsafe_allow_html=True)

    col_title, col_btn = st.columns([4.2, 1.0])
    with col_title:
        st.markdown(
            '<div class="ait-hero">'
            '<div class="ait-hero-top">'
            '<span class="ait-title">AI TRADER · SHADOW</span>'
            '<span class="ait-mode-pill">LIVE SYNC</span>'
            '</div>'
            '<div class="ait-sub">GitHub Actions × Gemini 3.5 Flash-Lite × Supabase kv_store</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with col_btn:
        if st.button("更新", use_container_width=True, key="ai_trader_refresh_btn"):
            st.rerun()

    tab_us, tab_jp = st.tabs(["US Market", "JP Market"])
    with tab_us:
        _render_market_tab("us", "米国株 (US)")
    with tab_jp:
        _render_market_tab("jp", "日本株 (JP)")
