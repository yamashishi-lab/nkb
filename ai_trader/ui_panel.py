import pandas as pd
import streamlit as st
from typing import Any, Dict, List

try:
    from storage_kv import supabase_rest_get
except Exception:
    supabase_rest_get = None


def _fetch_kv(key: str, default: Any = None) -> Any:
    """既存の storage_kv.py 経由で Supabase kv_store から最新値を取得する"""
    if supabase_rest_get is None:
        return default
    try:
        ok, val = supabase_rest_get(key)
        if ok and val is not None:
            return val
    except Exception:
        pass
    return default


def _render_decision_badge(decision: str) -> str:
    d = str(decision or "WAIT").strip().upper()
    if d == "BUY":
        return "🟢 BUY"
    if d == "SHORT":
        return "🔴 SHORT"
    return "⚪ WAIT"


def _render_market_tab(market: str, label: str) -> None:
    st.caption(f"対象市場: {label} / キー接尾辞: `_{market}`")

    last_run = _fetch_kv(f"ai_trader_last_run_{market}", {})
    if not isinstance(last_run, dict) or not last_run:
        # 市場別キーがまだない場合は共通の ai_trader_last_run を確認
        fallback = _fetch_kv("ai_trader_last_run", {})
        if isinstance(fallback, dict) and str(fallback.get("market") or "").lower() == market:
            last_run = fallback

    account = _fetch_kv(f"ai_trader_account_state_{market}", {})
    summary = _fetch_kv(f"ai_trader_review_summary_{market}", {})
    history = _fetch_kv(f"ai_trader_history_{market}", [])

    if not isinstance(last_run, dict) or not last_run:
        st.info(f"{label} の実行データがまだ Supabase にありません。")
        return

    # 1) 最新サマリー（スマホでも見やすい3列メトリクス）
    decision = str(last_run.get("decision") or "WAIT").upper()
    symbol = str(last_run.get("symbol") or "-")
    executed_at = str(last_run.get("executed_at_jst") or "-")
    pos_val = float(last_run.get("position_value") or 0.0)

    c1, c2, c3 = st.columns(3)
    c1.metric("最終判断", _render_decision_badge(decision))
    c2.metric("対象銘柄", symbol if symbol else "-")
    c3.metric("想定枠", f"{pos_val:,.0f}" if pos_val > 0 else "0")

    st.caption(f"最終実行 (JST): **{executed_at}** / モード: `{last_run.get('mode', 'shadow')}`")

    # 2) Long / Short / PM / Risk Guard の詳細（折りたたみ）
    with st.expander("合議プロセス（Long / Short / PM / Risk Guard）", expanded=False):
        long_p = last_run.get("long_proposal") if isinstance(last_run.get("long_proposal"), dict) else {}
        short_p = last_run.get("short_proposal") if isinstance(last_run.get("short_proposal"), dict) else {}
        pm_p = last_run.get("pm_proposal") if isinstance(last_run.get("pm_proposal"), dict) else {}
        guard = last_run.get("risk_guard") if isinstance(last_run.get("risk_guard"), dict) else {}

        st.markdown("**PM 統合判断**")
        st.write(
            f"- 判断: `{pm_p.get('action', 'WAIT')}` / 銘柄: `{pm_p.get('symbol', '-')}` "
            f"/ 確信度: `{pm_p.get('confidence', 0)}` / 損切り: `{float(pm_p.get('stop_loss_pct') or 0) * 100:.1f}%`"
        )
        if pm_p.get("reason"):
            st.info(str(pm_p.get("reason")))

        st.markdown("**ロング案 / ショート案**")
        col_l, col_s = st.columns(2)
        with col_l:
            st.markdown(f"**🟢 Long**: `{long_p.get('action', 'WAIT')}` `{long_p.get('symbol', '-')}` ({long_p.get('confidence', 0)})")
            if long_p.get("thesis"):
                st.caption(str(long_p.get("thesis")))
        with col_s:
            st.markdown(f"**🔴 Short**: `{short_p.get('action', 'WAIT')}` `{short_p.get('symbol', '-')}` ({short_p.get('confidence', 0)})")
            if short_p.get("thesis"):
                st.caption(str(short_p.get("thesis")))

        st.markdown("**Risk Guard 審査**")
        approved = "許可" if guard.get("approved") else "却下"
        st.write(f"- 結果: **{approved}** / 最終アクション: `{guard.get('final_action', 'WAIT')}`")
        for r in guard.get("reasons") or []:
            st.caption(f"• {r}")

    # 3) 仮想口座 & 採点サマリー
    st.markdown("#### 仮想口座・検証サマリー")
    currency = str(account.get("currency") or ("JPY" if market == "jp" else "USD")) if isinstance(account, dict) else ""
    equity = float(account.get("equity") or 0.0) if isinstance(account, dict) else 0.0
    consec_loss = int(account.get("consecutive_losses") or 0) if isinstance(account, dict) else 0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("仮想資産", f"{equity:,.0f} {currency}" if equity > 0 else "-")
    m2.metric("連敗数", f"{consec_loss}")
    m3.metric("勝率", f"{float(summary.get('win_rate_pct') or 0.0):.1f}%" if isinstance(summary, dict) else "0.0%")
    m4.metric("平均リターン", f"{float(summary.get('avg_strategy_return_pct') or 0.0):+.2f}%" if isinstance(summary, dict) else "0.00%")

    if isinstance(summary, dict) and summary:
        st.caption(
            f"記録件数: {summary.get('total_logs', 0)}件 / "
            f"勝: {summary.get('wins', 0)} / 負: {summary.get('losses', 0)} / 分: {summary.get('flats', 0)}"
        )

    # 4) 判断履歴テーブル（新しい順）
    if isinstance(history, list) and history:
        st.markdown("#### 判断履歴")
        df = pd.DataFrame(history)
        if "executed_at_jst" in df.columns:
            df = df.sort_values("executed_at_jst", ascending=False)

        show_cols = [
            c
            for c in [
                "executed_at_jst",
                "symbol",
                "decision",
                "confidence",
                "entry_price",
                "outcome",
                "strategy_return_pct",
                "reason",
            ]
            if c in df.columns
        ]
        st.dataframe(df[show_cols], use_container_width=True, hide_index=True)
    else:
        st.caption("履歴データはまだありません。")


def render_ai_trader_panel() -> None:
    """メインの Streamlit アプリから 1 行で呼び出す AI Trader 監視パネル"""
    st.subheader("AI Trader (Shadow Mode)")

    col_title, col_btn = st.columns([4, 1])
    with col_title:
        st.caption("GitHub Actions × Gemini 3.5 Flash-Lite × Supabase の稼働状況・判断履歴")
    with col_btn:
        if st.button("更新", use_container_width=True, key="ai_trader_refresh_btn"):
            st.rerun()

    tab_us, tab_jp = st.tabs(["米国株 (US)", "日本株 (JP)"])
    with tab_us:
        _render_market_tab("us", "米国株")
    with tab_jp:
        _render_market_tab("jp", "日本株")
