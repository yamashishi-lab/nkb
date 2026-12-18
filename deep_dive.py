# === deep_dive.py PART 1/5 START ===
import streamlit as st
import streamlit.components.v1 as components
import yfinance as yf
import pandas as pd
import numpy as np
import math, os, re, ssl, html, json, time, copy, base64, hashlib, secrets, threading, sqlite3, datetime, email.utils, urllib.request, urllib.parse, urllib.error, sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

try:
    import requests
    from requests.adapters import HTTPAdapter
    _DD_HAS_REQUESTS = True
except Exception:
    requests = None
    HTTPAdapter = None
    _DD_HAS_REQUESTS = False


@st.cache_resource
def _dd_get_http_session():
    if not _DD_HAS_REQUESTS:
        return None
    sess = requests.Session()
    adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16, max_retries=0)
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    sess.headers.update({"Accept-Encoding": "gzip, deflate", "Connection": "keep-alive"})
    return sess


DB_PATH = "yamashishi_core.db"
WEIGHTS_EVOLUTION_PATH = "weights_evolution_v4.json"
WEIGHTS_KV_KEY = "dd_weights_evolution_v4"
VERIFY_INDEX_KV_KEY = "dd_ledger_verify_index"
CLUSTER_KEYS = ["JP_LOW", "JP_MID", "JP_HIGH", "US_LOW", "US_MID", "US_HIGH", "JP_ALL", "US_ALL"]

_BRAIN_PRESETS = {
    "TREND": ({"macro": 0.50, "fx": 0.35, "news": 0.95, "whale": 1.10, "lab_bias": 0.45},
              {"news": 0.006, "dow": 0.30, "wick": 0.65, "calib": 0.40, "lab_bias": 0.95}),
    "RANGE": ({"macro": 0.35, "fx": 0.30, "news": 0.70, "whale": 0.90, "lab_bias": 0.25},
              {"news": 0.004, "dow": 0.40, "wick": 0.95, "calib": 0.45, "lab_bias": 0.60}),
    "NEUTRAL": ({"macro": 0.45, "fx": 0.35, "news": 0.85, "whale": 1.00, "lab_bias": 0.35},
                {"news": 0.005, "dow": 0.35, "wick": 0.80, "calib": 0.40, "lab_bias": 0.80}),
}


def _make_default_brain(regime_code: str) -> dict:
    og, idr = _BRAIN_PRESETS.get(regime_code, _BRAIN_PRESETS["NEUTRAL"])
    return {"updates_count": 0, "open_gap": dict(og), "intraday_drift": dict(idr), "ensemble_w_lab": 0.45}


def _make_default_regime_set() -> dict:
    return {k: _make_default_brain(k) for k in ("TREND", "RANGE", "NEUTRAL")}


DEFAULT_WEIGHTS_EVOLUTION = {
    "version": 4, "lr": 0.035, "l2_decay": 0.015, "updates_count": 0, "last_updated": "", "learned_keys": [],
    "clusters": {ck: _make_default_regime_set() for ck in CLUSTER_KEYS},
    "regimes": _make_default_regime_set(),
    "last_decomp": {"date": "-", "code": "-", "cluster": "US_MID", "regime": "NEUTRAL", "open_err_pct": 0.0, "intraday_err_pct": 0.0, "culprit_open": "-", "culprit_intra": "-"},
}


# =========================================================================
# 1. DEEP DIVE v22.2 専用CSS（プロ端末カラーシステム・引き算デザイン）
# =========================================================================
def _inject_dd_css():
    font_links = '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;800&family=JetBrains+Mono:wght@500;700;800&display=swap" media="print" onload="this.media=\'all\'">'
    css = (
        'html,body,.stApp,[data-testid="stAppViewContainer"],[data-testid="stHeader"]{background-color:#050811!important;color:#e2e8f0!important;}'
        '[data-stale="true"],[data-stale="false"]{opacity:1!important;transition:none!important;}'
        '[data-testid="stStatusWidget"]{display:none!important;}'
        'iframe{background-color:#050811!important;}'
        '.block-container{padding-top:0.50rem!important;padding-bottom:1.1rem!important;padding-left:0.60rem!important;padding-right:0.60rem!important;max-width:1440px!important;}'
        '.element-container{margin-bottom:0.20rem!important;}'
        # 横並びカラム制御
        '[data-testid="stHorizontalBlock"]{display:flex!important;flex-direction:row!important;flex-wrap:nowrap!important;align-items:center!important;gap:5px!important;width:100%!important;}'
        '[data-testid="stHorizontalBlock"]>[data-testid="stColumn"]{min-width:0!important;flex-shrink:1!important;}'
        # タイトルヘッダー
        '.dd-cmd-header{background:linear-gradient(135deg,#0b1120 0%,#0f172a 100%);border:1px solid rgba(56,189,248,.22);border-left:3.5px solid #38bdf8;border-radius:8px;padding:6px 10px;display:flex;flex-direction:column;justify-content:center;min-height:40px;box-sizing:border-box;}'
        '.dd-cmd-title{font-family:"JetBrains Mono",monospace;font-size:13.5px;font-weight:900;letter-spacing:.05em;color:#f8fafc;line-height:1.15;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}'
        '.dd-cmd-title span{color:#38bdf8;font-weight:800;margin-left:4px;}'
        '.dd-cmd-sub{font-size:8.8px;color:#64748b;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}'
        # 上部ボタン
        'div[data-testid="stPopover"]>button{height:36px!important;min-height:36px!important;padding:0 8px!important;border-radius:8px!important;font-family:"JetBrains Mono",sans-serif!important;font-size:10.5px!important;font-weight:700!important;letter-spacing:.02em!important;background:#0b1120!important;color:#cbd5e1!important;border:1px solid rgba(148,163,184,.18)!important;box-shadow:none!important;transition:all .15s ease!important;white-space:nowrap!important;}'
        'div[data-testid="stPopover"]>button:hover{background:#111827!important;border-color:rgba(56,189,248,.48)!important;color:#f8fafc!important;}'
        'div[data-testid="stPopover"]>button svg{display:none!important;}'
        '.st-key-dd_back_to_lab_btn button[kind="secondary"]{height:36px!important;min-height:36px!important;padding:0 8px!important;border-radius:8px!important;font-family:"JetBrains Mono",sans-serif!important;font-size:10.5px!important;font-weight:800!important;letter-spacing:.02em!important;background:linear-gradient(135deg,rgba(14,165,233,.16),rgba(56,189,248,.08))!important;border:1px solid rgba(56,189,248,.48)!important;color:#38bdf8!important;box-shadow:none!important;transition:all .15s ease!important;white-space:nowrap!important;}'
        '.st-key-dd_back_to_lab_btn button[kind="secondary"]:hover{background:rgba(56,189,248,.24)!important;border-color:#38bdf8!important;color:#ffffff!important;}'
        # モダン・ピルトグルスイッチ
        '[data-testid="stToggle"]{background:#0b1120;border:1px solid rgba(148,163,184,.12);border-radius:7px;padding:0 6px!important;height:33px;display:flex;align-items:center;justify-content:center;box-sizing:border-box;}'
        '[data-testid="stToggle"] label{gap:4px!important;margin:0!important;align-items:center!important;}'
        '[data-testid="stToggle"] label p{font-family:"JetBrains Mono",sans-serif!important;font-size:9.6px!important;font-weight:700!important;color:#cbd5e1!important;white-space:nowrap!important;}'
        '[data-testid="stToggle"] input:checked + div{background-color:#0284c7!important;box-shadow:0 0 8px rgba(56,189,248,.45)!important;}'
        # メイン4タブバー（1行4均等グリッド・プロ端末スタイル）
        '.dd-main-tabs{background:#0b1120;border:1px solid rgba(148,163,184,.12);border-radius:8px;padding:3px;margin:4px 0 6px 0;}'
        '.dd-main-tabs [data-testid="stButtonGroup"],.dd-main-tabs [role="group"],.dd-main-tabs [data-testid="stRadio"]>div{display:grid!important;grid-template-columns:repeat(4,1fr)!important;gap:3px!important;width:100%!important;background:transparent!important;border:none!important;padding:0!important;}'
        '.dd-main-tabs button,.dd-main-tabs [data-testid="stRadio"] label{margin:0!important;height:31px!important;min-height:31px!important;padding:0 2px!important;border-radius:6px!important;font-family:"JetBrains Mono",sans-serif!important;font-size:10.5px!important;font-weight:700!important;white-space:nowrap!important;display:flex!important;align-items:center!important;justify-content:center!important;background:transparent!important;color:#94a3b8!important;border:1px solid transparent!important;cursor:pointer!important;transition:all .15s ease!important;width:100%!important;}'
        '.dd-main-tabs [data-testid="stRadio"] label>div:first-child{display:none!important;}'
        '.dd-main-tabs [data-testid="stRadio"] label p{font-family:"JetBrains Mono",sans-serif!important;font-size:10.5px!important;font-weight:700!important;color:inherit!important;white-space:nowrap!important;margin:0!important;line-height:1!important;}'
        '.dd-main-tabs button[aria-pressed="true"],.dd-main-tabs button[kind="primary"],.dd-main-tabs [data-testid="stRadio"] label:has(input:checked){background:linear-gradient(135deg,rgba(14,165,233,.22),rgba(56,189,248,.12))!important;border:1px solid rgba(56,189,248,.52)!important;color:#38bdf8!important;font-weight:800!important;box-shadow:0 0 10px rgba(56,189,248,.12)!important;}'
        '.dd-main-tabs [data-testid="stRadio"] label:has(input:checked) p{color:#38bdf8!important;font-weight:800!important;}'
        # 統一セクション見出しバー
        '.dd-sec-hdr{font-family:"JetBrains Mono",sans-serif;font-size:11px;font-weight:800;color:#e2e8f0;border-left:2px solid #38bdf8;padding-left:7px;margin:7px 0 4px 0;line-height:1.3;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:4px;}'
        # 入力欄＆セレクトボックス
        '[data-testid="stTextInput"] input,[data-testid="stSelectbox"]>div>div{background:#0b1120!important;border:1px solid rgba(148,163,184,.14)!important;border-radius:7px!important;min-height:33px!important;height:33px!important;font-family:"JetBrains Mono",monospace!important;font-size:11px!important;color:#f8fafc!important;padding-top:0!important;padding-bottom:0!important;}'
        # バッジ＆ストリップ（引き算トーン）
        '.pill-badge{display:inline-flex;align-items:center;gap:4px;font-family:"JetBrains Mono",monospace;font-size:8.8px;font-weight:700;padding:1px 5.5px;border-radius:4px;background:#111827;border:1px solid rgba(148,163,184,.10);color:#94a3b8;margin-right:4px;}'
        '.dd-led-dot{width:5px;height:5px;border-radius:50%;display:inline-block;flex-shrink:0;}'
        '.dd-macro-strip,.dd-status-strip,.dd-inst-ribbon,.dd-chip-ribbon{display:flex;flex-wrap:nowrap;overflow-x:auto;gap:4px;scrollbar-width:none;}'
        '.dd-macro-strip::-webkit-scrollbar,.dd-status-strip::-webkit-scrollbar,.dd-inst-ribbon::-webkit-scrollbar,.dd-chip-ribbon::-webkit-scrollbar,.dd-mtf-bar::-webkit-scrollbar{display:none;}'
        '.dd-macro-strip{padding:1px 0 1px 0;margin-bottom:2px;}'
        '.dd-macro-chip{flex-shrink:0;background:#0b1120;border:1px solid rgba(148,163,184,.09);border-radius:5px;padding:1.5px 6px;font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;font-size:9.2px;display:inline-flex;align-items:center;gap:4px;}'
        '.dd-status-strip{padding:1px 0 1px 0;}'
        '.dd-st-pill{flex-shrink:0;font-size:9.2px;font-weight:700;padding:1.5px 6.5px;border-radius:5px;background:#0b1120;border:1px solid rgba(148,163,184,.09);color:#cbd5e1;display:inline-flex;align-items:center;gap:4px;font-variant-numeric:tabular-nums;}'
        # スリム・ヒーローカード（フラット4列バー・縦仕切り線）
        '.dd-hero-card{background:#0b1120;border:1px solid rgba(148,163,184,.10);border-left:3px solid #38bdf8;border-radius:8px;padding:6px 9px;margin:2px 0 4px 0;}'
        '.dd-winrate-bar{display:grid;grid-template-columns:repeat(4,1fr);background:#111827;border:1px solid rgba(148,163,184,.08);border-radius:6px;padding:4px 0;margin-top:4px;text-align:center;}'
        '.dd-winrate-bar>div{padding:0 4px;border-right:1px solid rgba(148,163,184,.10);}'
        '.dd-winrate-bar>div:last-child{border-right:none;}'
        '.dd-metric-val{font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;font-size:11px;font-weight:800;color:#f8fafc;margin-top:1px;}'
        '.dd-metric-lbl{font-size:8.4px;color:#64748b;font-weight:700;letter-spacing:.02em;}'
        '.dd-range-track{width:100%;height:3px;background:rgba(148,163,184,.12);border-radius:99px;position:relative;margin:2px 0 1px 0;}'
        '.dd-range-dot{width:7px;height:7px;background:#38bdf8;border:1.5px solid #050811;border-radius:50%;position:absolute;top:-2px;transform:translateX(-50%);}'
        # コマンドドック
        '.dd-dock-wrap{background:#0b1120;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:6px 8px;margin:3px 0 5px 0;}'
        '.dd-dock-head{font-family:"JetBrains Mono",monospace;font-size:8.8px;font-weight:700;color:#64748b;letter-spacing:.05em;margin-bottom:4px;display:flex;justify-content:space-between;align-items:center;}'
        '.dd-dock-nav [data-testid="stRadio"]>div{display:grid!important;grid-template-columns:repeat(4,1fr)!important;gap:3px!important;background:#050811!important;padding:3px!important;border-radius:6px!important;border:1px solid rgba(148,163,184,.09)!important;width:100%!important;}'
        '.dd-dock-nav [data-testid="stRadio"] label{margin:0!important;padding:0!important;height:27px!important;min-height:27px!important;display:flex!important;align-items:center!important;justify-content:center!important;border-radius:5px!important;background:transparent!important;cursor:pointer!important;transition:all .15s ease!important;border:1px solid transparent!important;}'
        '.dd-dock-nav [data-testid="stRadio"] label>div:first-child{display:none!important;}'
        '.dd-dock-nav [data-testid="stRadio"] label p{font-family:"JetBrains Mono",sans-serif!important;font-size:10.8px!important;font-weight:700!important;color:#94a3b8!important;white-space:nowrap!important;margin:0!important;line-height:1!important;}'
        '.dd-dock-nav [data-testid="stRadio"] label:has(input:checked){background:rgba(56,189,248,.16)!important;border-color:rgba(56,189,248,.45)!important;}'
        '.dd-dock-nav [data-testid="stRadio"] label:has(input:checked) p{color:#38bdf8!important;font-weight:800!important;}'
        # 各種カード（枠線統一・左発光は即時判断カードのみ）
        '.dd-fusion-cmd-card{background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:7px 9px;margin-bottom:5px;font-variant-numeric:tabular-nums;}'
        '.dd-fusion-grid,.dd-pos-grid,.dd-ev-pulse-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;margin-top:5px;}'
        '.dd-fusion-cell,.dd-pos-cell,.dd-ev-cell{background:#0b1120;border:1px solid rgba(148,163,184,.08);border-radius:5px;padding:4px 5px;}'
        '.dd-pos-hud{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #10b981;border-radius:8px;padding:7px 9px;margin:4px 0 5px 0;font-variant-numeric:tabular-nums;}'
        '.dd-pos-hud.loss{border-left-color:#ef4444;}'
        '.dd-ev-pulse{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #38bdf8;border-radius:8px;padding:6px 8px;margin:4px 0 5px 0;font-variant-numeric:tabular-nums;}'
        '.dd-canary-banner{background:#111827;border:1px solid rgba(148,163,184,.09);border-left:2.5px solid #10b981;border-radius:8px;padding:5px 8px;margin-bottom:5px;font-size:10.3px;line-height:1.45;color:#d1fae5;}'
        '.dd-canary-banner.bear{border-left-color:#ef4444;color:#fecaca;}'
        '.dd-cockpit-right .dd-dark-box,.dd-cockpit-right .dd-memo-box{padding:7px 9px;margin-bottom:6px;font-size:10.8px;line-height:1.52;}'
        '.dd-mtf-bar{display:flex;align-items:center;justify-content:space-between;flex-wrap:nowrap;overflow-x:auto;gap:4px;background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:4px 7px;margin-bottom:5px;scrollbar-width:none;}'
        '.dd-mtf-pills{display:inline-flex;align-items:center;gap:4px;flex-shrink:0;}'
        '.dd-mtf-led{font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;font-size:9.2px;font-weight:800;padding:1.5px 5.5px;border-radius:4px;border:1px solid rgba(148,163,184,.10);background:#0b1120;display:inline-flex;align-items:center;gap:4px;flex-shrink:0;}'
        '.dd-mtf-sum{font-family:"JetBrains Mono",monospace;font-size:9.2px;font-weight:800;padding:1.5px 6px;border-radius:4px;background:#0b1120;border:1px solid rgba(148,163,184,.10);flex-shrink:0;}'
        '.dd-inst-ribbon{gap:4px;padding:2px 0 4px 0;margin-bottom:4px;}'
        '.dd-inst-pill-card{flex:1 0 116px;background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:4.5px 7px;text-align:left;}'
        '.dd-ladder-wrap{background:#0b1120;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:5px 7px;font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;}'
        '.dd-lad-row{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:2.5px 6px;border-radius:4px;font-size:10px;margin-bottom:2px;background:#111827;}'
        '.dd-lad-now{display:flex;align-items:center;justify-content:space-between;padding:4px 7px;margin:3px 0;border-radius:5px;background:#111827;border:1px solid rgba(56,189,248,.35);font-size:10.5px;font-weight:800;color:#fff;}'
        '.dd-lad-bar-bg{width:46px;height:3.5px;background:rgba(148,163,184,.14);border-radius:99px;overflow:hidden;flex-shrink:0;}'
        '.dd-breaking-ticker{display:flex;align-items:center;gap:6px;background:#111827;border:1px solid rgba(148,163,184,.10);border-left:2.5px solid #ef4444;border-radius:6px;padding:3px 8px;margin-bottom:4px;font-size:10.2px;color:#fecaca;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}'
        '.dd-breaking-ticker.bull{border-left-color:#10b981;color:#d1fae5;}'
        '.dd-sc-stack{display:grid;grid-template-columns:1fr;gap:6px;margin:5px 0 7px 0;}'
        '.dd-sc-card{background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:7px 9px;display:flex;flex-direction:column;justify-content:space-between;}'
        '.dd-sc-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;}'
        '.dd-sc-price{font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;font-size:14px;font-weight:800;color:#f8fafc;line-height:1.15;}'
        '.dd-sc-pct{font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;font-size:10.2px;font-weight:700;margin-top:2px;}'
        '.dd-sc-bar-bg{width:100%;height:3px;background:rgba(148,163,184,.12);border-radius:99px;margin-top:5px;overflow:hidden;}'
        '.dd-sc-bar-fill{height:100%;border-radius:99px;transition:width .3s ease;}'
        # チャート下部・統合インサイトカード（3分岐 + 500本MC配分 + 翻訳バナー + 凡例チップを1枚へ統合）
        '.dd-chart-footer-card{background:#0b1120;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:6px 9px;margin:4px 0 5px 0;}'
        '.dd-cf-sec{padding:4px 0;border-bottom:1px solid rgba(148,163,184,.08);}'
        '.dd-cf-sec:first-child{padding-top:0;}'
        '.dd-cf-sec:last-child{padding-bottom:0;border-bottom:none;}'
        '.dd-3way-row{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;font-size:10px;}'
        '.dd-trans-banner{font-size:10.2px;font-weight:700;line-height:1.4;padding:3px 6px;border-radius:4px;margin-bottom:4px;background:#111827;color:#e2e8f0;}'
        '.dd-trans-banner.exp-up{color:#d1fae5;}'
        '.dd-trans-banner.exp-down{color:#fecaca;}'
        '.dd-chip-ribbon{gap:4px;padding:1px 0;}'
        '.dd-leg-pill{flex-shrink:0;display:inline-flex;align-items:center;gap:4px;background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:4px;padding:1.5px 6px;font-size:9px;font-weight:700;color:#94a3b8;}'
        '.dd-legend-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;}'
        '.dd-leg-card{background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:6px;padding:5px 7px;display:flex;flex-direction:column;gap:2px;}'
        '.dd-leg-head{display:flex;align-items:center;gap:6px;font-size:9.8px;font-weight:800;color:#f8fafc;}'
        '.dd-leg-desc{font-size:9px;color:#64748b;line-height:1.3;}'
        '.dd-prob-stack{display:flex;width:100%;height:5px;border-radius:99px;overflow:hidden;background:#050811;margin:4px 0 4px 0;border:1px solid rgba(148,163,184,.09);}'
        '.dd-prob-legend{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;font-family:"JetBrains Mono",monospace;font-variant-numeric:tabular-nums;font-size:9.2px;text-align:center;}'
        '.dd-dow-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;margin-top:5px;}'
        '.dd-dow-cell{background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:6px;padding:5px 4px;text-align:center;font-variant-numeric:tabular-nums;}'
        '.dd-dark-box{background:#0b1120;border:1px solid rgba(148,163,184,.09);padding:8px 10px;border-radius:8px;margin-bottom:7px;font-size:11px;line-height:1.58;color:#cbd5e1;}'
        '.dd-warn-box{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #ef4444;padding:7px 10px;border-radius:8px;margin-bottom:6px;font-size:11px;line-height:1.55;color:#fecaca;}'
        '.dd-quant-box{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #10b981;padding:7px 10px;border-radius:8px;margin-bottom:6px;font-size:11px;line-height:1.55;color:#d1fae5;}'
        '.dd-sync-warn{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #f59e0b;padding:7px 10px;border-radius:8px;margin-bottom:6px;font-size:11px;line-height:1.55;color:#fef3c7;}'
        '.dd-guide-box{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #38bdf8;padding:8px 10px;border-radius:8px;font-size:10.8px;line-height:1.6;color:#e0f2fe;}'
        '.dd-memo-box{background:#0b1120;border:1px solid rgba(148,163,184,.09);padding:9px 11px;border-radius:8px;margin-bottom:8px;font-size:11.3px;line-height:1.68;color:#f1f5f9;}'
        '.dd-factor-row{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:4px 0;border-bottom:1px solid rgba(148,163,184,.08);font-size:10.8px;font-variant-numeric:tabular-nums;}'
        '.dd-factor-row:last-child{border-bottom:none;padding-top:5px;font-weight:800;}'
        '.dd-ev-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:6px;}'
        '.dd-val-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:5px;margin:6px 0;}'
        '.dd-val-card{background:#111827;border:1px solid rgba(148,163,184,.09);border-radius:8px;padding:6px 8px;font-variant-numeric:tabular-nums;}'
        '.dd-val-track{width:100%;height:4px;background:rgba(148,163,184,.14);border-radius:99px;position:relative;margin-top:4px;}'
        '.dd-val-fill{height:100%;border-radius:99px;}'
        'iframe[height="0"]{display:none!important;height:0!important;margin:0!important;padding:0!important;}'
        '@media (min-width:768px){.dd-sc-stack{grid-template-columns:repeat(3,1fr);}}'
        '@media (max-width:640px){'
        '[data-testid="stHorizontalBlock"]:has([data-testid="stNumberInput"]),[data-testid="stHorizontalBlock"]:has([data-testid="stSlider"]){flex-wrap:wrap!important;}'
        '[data-testid="stHorizontalBlock"]:has([data-testid="stNumberInput"])>[data-testid="stColumn"],[data-testid="stHorizontalBlock"]:has([data-testid="stSlider"])>[data-testid="stColumn"]{flex:1 1 calc(50% - 4px)!important;min-width:calc(50% - 4px)!important;}'
        '.dd-fusion-grid,.dd-pos-grid,.dd-ev-pulse-grid,.dd-winrate-bar,.dd-legend-grid,.dd-prob-legend{grid-template-columns:repeat(2,1fr);}.dd-val-grid{grid-template-columns:1fr;}'
        '}'
    )
    st.markdown(f"{font_links}<style>{css}</style>", unsafe_allow_html=True)


# =========================================================================
# 2. SQLite ＆ Supabase 予測スナップショット台帳 ＆ 市場現地時刻ヘルパー（高速化済）
# =========================================================================
_DD_DB_LOCK = threading.RLock()
_DD_MEM_CACHE = {}
_DD_MEM_HASH_CACHE = {}
_DD_CONN_LOCAL = threading.local()


def _get_app_kv_module():
    for m_name in ("app", "__main__"):
        m = sys.modules.get(m_name)
        if m is not None and hasattr(m, "_MEM_CACHE") and hasattr(m, "db_get") and hasattr(m, "db_set"):
            return m
    return None


def _dd_get_conn():
    conn = getattr(_DD_CONN_LOCAL, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=8.0)
        for q in ("PRAGMA journal_mode=WAL;", "PRAGMA synchronous=NORMAL;", "PRAGMA busy_timeout=8000;", "PRAGMA temp_store=MEMORY;"):
            conn.execute(q)
        _DD_CONN_LOCAL.conn = conn
    return conn


def _dd_safe_secret(k: str) -> str:
    for src in (os.environ, getattr(st, "secrets", {})):
        try:
            v = src.get(k, "")
            if v:
                return str(v).strip()
        except Exception:
            pass
    return ""


def _dd_get_sb_config() -> tuple:
    sb_url = _dd_safe_secret("SUPABASE_URL").rstrip("/")
    sb_key = (
        _dd_safe_secret("SUPABASE_KEY")
        or _dd_safe_secret("SUPABASE_ANON_KEY")
        or _dd_safe_secret("SUPABASE_SERVICE_ROLE_KEY")
    )
    return (sb_url, sb_key) if (sb_url and sb_key) else ("", "")


def _dd_sb_headers(sb_key: str) -> dict:
    return {"apikey": sb_key, "Authorization": f"Bearer {sb_key}", "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates"}


def _dd_sb_get(key: str):
    sb_url, sb_key = _dd_get_sb_config()
    if not sb_url or not sb_key:
        return None
    url = f"{sb_url}/rest/v1/kv_store?key=eq.{urllib.parse.quote(key)}&select=val"
    hdrs = _dd_sb_headers(sb_key)
    sess = _dd_get_http_session()
    if sess is not None:
        try:
            resp = sess.get(url, headers=hdrs, timeout=3.5)
            if resp.status_code < 400:
                rows = resp.json()
                if isinstance(rows, list) and rows and rows[0].get("val") is not None:
                    raw_val = rows[0]["val"]
                    return json.loads(raw_val) if isinstance(raw_val, str) else raw_val
        except Exception:
            pass
        return None
    try:
        req = urllib.request.Request(url, headers=hdrs, method="GET")
        with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=3.5) as r:
            rows = json.loads(r.read().decode("utf-8"))
            if isinstance(rows, list) and rows and rows[0].get("val") is not None:
                raw_val = rows[0]["val"]
                return json.loads(raw_val) if isinstance(raw_val, str) else raw_val
    except Exception:
        pass
    return None


def _dd_sb_set(key: str, val) -> None:
    sb_url, sb_key = _dd_get_sb_config()
    if not sb_url or not sb_key:
        return
    url = f"{sb_url}/rest/v1/kv_store?on_conflict=key"
    hdrs = _dd_sb_headers(sb_key)
    payload = json.dumps({"key": key, "val": json.dumps(val, ensure_ascii=False), "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}, ensure_ascii=False).encode("utf-8")
    sess = _dd_get_http_session()
    if sess is not None:
        try:
            sess.post(url, data=payload, headers=hdrs, timeout=3.5)
        except Exception:
            pass
        return
    try:
        req = urllib.request.Request(url, data=payload, headers=hdrs, method="POST")
        with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=3.5) as r:
            r.read()
    except Exception:
        pass


def _dd_db_get(key: str, default_val, deepcopy_result: bool = False):
    with _DD_DB_LOCK:
        if key in _DD_MEM_CACHE:
            v_c = _DD_MEM_CACHE[key]
            return copy.deepcopy(v_c) if deepcopy_result else v_c
        app_mod = _get_app_kv_module()
        if app_mod is not None:
            app_mc = getattr(app_mod, "_MEM_CACHE", None)
            if isinstance(app_mc, dict) and key in app_mc:
                v_a = app_mc[key]
                _DD_MEM_CACHE[key] = v_a
                return copy.deepcopy(v_a) if deepcopy_result else v_a
        try:
            conn = _dd_get_conn()
            cur = conn.cursor()
            cur.execute("CREATE TABLE IF NOT EXISTS kv_store (key TEXT PRIMARY KEY, val TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
            cur.execute("SELECT val FROM kv_store WHERE key = ?", (key,))
            row = cur.fetchone()
            if row:
                val = json.loads(row[0])
                _DD_MEM_CACHE[key] = val
                _DD_MEM_HASH_CACHE[key] = hashlib.md5(str(row[0]).encode("utf-8")).hexdigest()
                return copy.deepcopy(val) if deepcopy_result else val
        except Exception:
            try:
                _DD_CONN_LOCAL.conn = None
            except Exception:
                pass
    sb_val = _dd_sb_get(key)
    with _DD_DB_LOCK:
        if sb_val is not None:
            _DD_MEM_CACHE[key] = sb_val
            try:
                ser_sb = json.dumps(sb_val, ensure_ascii=False)
                _DD_MEM_HASH_CACHE[key] = hashlib.md5(ser_sb.encode("utf-8")).hexdigest()
                conn = _dd_get_conn()
                cur = conn.cursor()
                cur.execute("CREATE TABLE IF NOT EXISTS kv_store (key TEXT PRIMARY KEY, val TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
                cur.execute("INSERT INTO kv_store (key, val, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET val=excluded.val, updated_at=CURRENT_TIMESTAMP;", (key, ser_sb))
                conn.commit()
            except Exception:
                pass
            return copy.deepcopy(sb_val) if deepcopy_result else sb_val
        _DD_MEM_CACHE[key] = copy.deepcopy(default_val)
        return copy.deepcopy(default_val)


def _dd_db_get_fresh_sqlite(key: str, default_val):
    """TASK 3-1: _DD_MEM_CACHE をバイパスして SQLite（なければ Supabase）から最新値を直接取得する"""
    with _DD_DB_LOCK:
        try:
            conn = _dd_get_conn()
            cur = conn.cursor()
            cur.execute("CREATE TABLE IF NOT EXISTS kv_store (key TEXT PRIMARY KEY, val TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
            cur.execute("SELECT val FROM kv_store WHERE key = ?", (key,))
            row = cur.fetchone()
            if row:
                return json.loads(row[0])
        except Exception:
            try:
                _DD_CONN_LOCAL.conn = None
            except Exception:
                pass
    sb_val = _dd_sb_get(key)
    if sb_val is not None:
        return sb_val
    return copy.deepcopy(default_val)


def _dd_db_set(key: str, val):
    with _DD_DB_LOCK:
        try:
            ser = json.dumps(val, ensure_ascii=False)
            new_h = hashlib.md5(ser.encode("utf-8")).hexdigest()
        except Exception:
            ser = None
            new_h = ""
        if new_h and _DD_MEM_HASH_CACHE.get(key) == new_h:
            _DD_MEM_CACHE[key] = copy.deepcopy(val)
            return
        val_copy = copy.deepcopy(val)
        _DD_MEM_CACHE[key] = val_copy
        app_mod = _get_app_kv_module()
        if app_mod is not None:
            app_mc = getattr(app_mod, "_MEM_CACHE", None)
            if isinstance(app_mc, dict):
                app_mc[key] = val_copy
        if new_h:
            _DD_MEM_HASH_CACHE[key] = new_h
        try:
            payload_s = ser if ser is not None else json.dumps(val_copy, ensure_ascii=False)
            conn = _dd_get_conn()
            cur = conn.cursor()
            cur.execute("CREATE TABLE IF NOT EXISTS kv_store (key TEXT PRIMARY KEY, val TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
            cur.execute("INSERT INTO kv_store (key, val, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET val=excluded.val, updated_at=CURRENT_TIMESTAMP;", (key, payload_s))
            conn.commit()
        except Exception:
            try:
                _DD_CONN_LOCAL.conn = None
            except Exception:
                pass
        if all(_dd_get_sb_config()):
            threading.Thread(target=_dd_sb_set, args=(key, copy.deepcopy(val_copy)), daemon=True).start()


def _dd_load_single_ticker_intel(fc: str) -> dict:
    fc_u = str(fc or "").strip().upper()
    if not fc_u:
        return {}
    entry = _dd_db_get(f"dd_intel::{fc_u}", None)
    if isinstance(entry, dict) and entry:
        return copy.deepcopy(entry)
    hub = _dd_db_get("shared_ticker_intel", {})
    if isinstance(hub, dict) and isinstance(hub.get(fc_u), dict):
        return copy.deepcopy(hub[fc_u])
    return {}


def _dd_save_single_ticker_intel(fc: str, entry: dict):
    fc_u = str(fc or "").strip().upper()
    if not fc_u or not isinstance(entry, dict):
        return
    _dd_db_set(f"dd_intel::{fc_u}", entry)
    hub = st.session_state.get("shared_ticker_intel")
    if not isinstance(hub, dict):
        hub = {}
    hub[fc_u] = entry
    st.session_state["shared_ticker_intel"] = hub


def _dd_load_ticker_ledger(fc: str) -> dict:
    fc_u = str(fc or "").strip().upper()
    if not fc_u:
        return {}
    entry = _dd_db_get(f"dd_ledger::{fc_u}", None, deepcopy_result=True)
    if isinstance(entry, dict) and entry:
        return entry
    legacy = _dd_db_get("dd_forecast_ledger_v9", {}, deepcopy_result=False)
    if isinstance(legacy, dict) and isinstance(legacy.get(fc_u), dict) and legacy.get(fc_u):
        migrated = copy.deepcopy(legacy[fc_u])
        _dd_db_set(f"dd_ledger::{fc_u}", migrated)
        return migrated
    return {}


def _dd_save_ticker_ledger(fc: str, stock_hist: dict):
    fc_u = str(fc or "").strip().upper()
    if not fc_u or not isinstance(stock_hist, dict):
        return
    cleaned = {}
    for k in sorted(stock_hist.keys())[-15:]:
        cleaned[k] = stock_hist[k]
    _dd_db_set(f"dd_ledger::{fc_u}", cleaned)


def _dd_load_verify_index() -> list:
    idx_list = _dd_db_get(VERIFY_INDEX_KV_KEY, [], deepcopy_result=True)
    return idx_list if isinstance(idx_list, list) else []


def _dd_upsert_verify_index_entry(fc_code: str, date_str: str, snap: dict, vs: dict):
    if not isinstance(snap, dict) or not isinstance(vs, dict) or not vs.get("finalized"):
        return
    fc_u = str(fc_code or "").strip().upper()
    dt_s = str(date_str or "")[:10]
    if not fc_u or not dt_s:
        return
    idx_list = _dd_load_verify_index()
    rec_id = f"{fc_u}:{dt_s}"
    new_rec = {
        "id": rec_id,
        "date": dt_s,
        "code": fc_u,
        "is_jp": bool(fc_u.endswith(".T")),
        "regime_code": str(snap.get("regime_code") or "NEUTRAL"),
        "gap_big": bool(abs(float(snap.get("pred_open_gap_pct") or 0.0)) >= 0.8),
        "in_cone_pct": round(float(vs.get("in_cone_pct", 0.0)), 1),
        "err_pct": round(float(vs.get("err_pct", 0.0)), 2),
        "err_unified": round(float(vs.get("err_unified", vs.get("err_pct", 0.0))), 2),
        "err_lab": round(float(vs["err_lab"]), 2) if vs.get("err_lab") is not None else None,
        "err_dd": round(float(vs["err_dd"]), 2) if vs.get("err_dd") is not None else None,
        "winner": str(vs.get("winner") or "UNIFIED"),
    }
    filtered = [r for r in idx_list if isinstance(r, dict) and str(r.get("id") or f"{r.get('code','')}:{r.get('date','')}") != rec_id]
    filtered.append(new_rec)
    filtered.sort(key=lambda x: str(x.get("date") or ""))
    _dd_db_set(VERIFY_INDEX_KV_KEY, filtered[-120:])


def _get_market_now(is_jp: bool) -> datetime.datetime:
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    if ZoneInfo is not None:
        try:
            return utc_now.astimezone(ZoneInfo("Asia/Tokyo" if is_jp else "America/New_York")).replace(tzinfo=None)
        except Exception:
            pass
    return (utc_now + datetime.timedelta(hours=9 if is_jp else -5)).replace(tzinfo=None)


def _get_target_session_date(is_jp: bool) -> str:
    m_now = _get_market_now(is_jp)
    close_h, close_m = (15, 30) if is_jp else (16, 0)
    d = m_now + datetime.timedelta(days=1) if (m_now.hour > close_h or (m_now.hour == close_h and m_now.minute >= close_m)) else m_now
    while d.weekday() >= 5:
        d += datetime.timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def _get_market_phase(is_jp: bool) -> dict:
    m_now = _get_market_now(is_jp)
    wd = m_now.weekday()
    mins = m_now.hour * 60 + m_now.minute
    today_str = m_now.strftime("%Y-%m-%d")
    target_date = _get_target_session_date(is_jp)
    is_lunch = False
    if wd >= 5:
        phase = "PRE_MARKET"
        clock_slot_hm = "09:00" if is_jp else "09:30"
    elif is_jp:
        if mins < 540:
            phase = "PRE_MARKET"
            clock_slot_hm = "09:00"
        elif mins < 930:
            phase = "INTRADAY"
            if 690 <= mins < 750:
                is_lunch = True
                clock_slot_hm = "11:25"
            else:
                rm = (mins // 5) * 5
                clock_slot_hm = f"{rm // 60:02d}:{rm % 60:02d}"
        else:
            phase = "POST_CLOSE"
            clock_slot_hm = "15:25"
    else:
        if mins < 570:
            phase = "PRE_MARKET"
            clock_slot_hm = "09:30"
        elif mins < 960:
            phase = "INTRADAY"
            rm = (mins // 5) * 5
            clock_slot_hm = f"{rm // 60:02d}:{rm % 60:02d}"
        else:
            phase = "POST_CLOSE"
            clock_slot_hm = "15:55"
    return {
        "phase": phase,
        "market_today_str": today_str,
        "target_date": target_date,
        "clock_slot_hm": clock_slot_hm,
        "is_lunch": is_lunch,
    }


def _is_valid_premarket_lock_window(is_jp: bool, target_date_str: str) -> bool:
    m_now = _get_market_now(is_jp)
    if m_now.strftime("%Y-%m-%d") != target_date_str:
        return False
    mins = m_now.hour * 60 + m_now.minute
    return (420 <= mins < 540) if is_jp else (450 <= mins < 570)


def _convert_5m_index_to_market_tz(df_intraday: pd.DataFrame, is_jp: bool) -> pd.DatetimeIndex:
    idx = pd.to_datetime(df_intraday.index)
    if ZoneInfo is not None:
        tz_t = ZoneInfo("Asia/Tokyo" if is_jp else "America/New_York")
        idx = idx.tz_localize(tz_t, ambiguous="NaT", nonexistent="shift_forward") if idx.tz is None else idx.tz_convert(tz_t)
        return idx.tz_localize(None)
    if idx.tz is not None:
        idx = idx.tz_convert(datetime.timezone(datetime.timedelta(hours=9 if is_jp else -5))).tz_localize(None)
    return idx


# =========================================================================
# クラスタ別（市場JP/US × ボラティリティ帯LOW/MID/HIGH）3脳SGD・標準化リッジ回帰
# =========================================================================
def _classify_vol_cluster(df_1d: pd.DataFrame, is_jp: bool) -> dict:
    pfx = "JP" if is_jp else "US"
    if df_1d is None or len(df_1d) < 15:
        return {"cluster": f"{pfx}_MID", "fallback": f"{pfx}_ALL", "vol_band": "MID", "atr_pct": 2.0}
    hi, lo, cl = df_1d["High"].values[-15:], df_1d["Low"].values[-15:], df_1d["Close"].values[-15:]
    prev_c = np.roll(cl, 1); prev_c[0] = cl[0]
    tr = np.maximum(hi - lo, np.maximum(np.abs(hi - prev_c), np.abs(lo - prev_c)))
    atr_pct = float(np.mean(tr[-14:] / np.maximum(cl[-14:], 1e-4)) * 100.0)
    band = "LOW" if atr_pct < 1.6 else ("HIGH" if atr_pct > 3.2 else "MID")
    return {"cluster": f"{pfx}_{band}", "fallback": f"{pfx}_ALL", "vol_band": band, "atr_pct": round(atr_pct, 2)}


def _merge_regime_set(dst_set: dict, src_set: dict) -> None:
    if not isinstance(src_set, dict):
        return
    for rc in ("TREND", "RANGE", "NEUTRAL"):
        rb = src_set.get(rc)
        if not isinstance(rb, dict):
            continue
        if "updates_count" in rb:
            dst_set[rc]["updates_count"] = int(rb["updates_count"])
        if "ensemble_w_lab" in rb:
            try:
                dst_set[rc]["ensemble_w_lab"] = float(np.clip(float(rb["ensemble_w_lab"]), 0.15, 0.75))
            except Exception:
                pass
        for grp in ("open_gap", "intraday_drift"):
            if isinstance(rb.get(grp), dict):
                for k, v in rb[grp].items():
                    if k in dst_set[rc][grp]:
                        dst_set[rc][grp][k] = float(v)


def _merge_default_weights(raw: dict) -> dict:
    base = json.loads(json.dumps(DEFAULT_WEIGHTS_EVOLUTION))
    if not isinstance(raw, dict):
        return base
    for k in ("version", "lr", "l2_decay", "updates_count", "last_updated"):
        if k in raw:
            base[k] = raw[k]
    if isinstance(raw.get("learned_keys"), list):
        base["learned_keys"] = list(dict.fromkeys(str(x) for x in raw["learned_keys"]))[-400:]
    raw_clusters = raw.get("clusters") if isinstance(raw.get("clusters"), dict) else {}
    for ck in CLUSTER_KEYS:
        _merge_regime_set(base["clusters"][ck], raw_clusters.get(ck))
    _merge_regime_set(base["regimes"], raw.get("regimes"))
    if isinstance(raw.get("last_decomp"), dict):
        base["last_decomp"].update(raw["last_decomp"])
    return base


def _load_weights_evolution() -> dict:
    if WEIGHTS_KV_KEY in _DD_MEM_CACHE and isinstance(_DD_MEM_CACHE[WEIGHTS_KV_KEY], dict):
        return _merge_default_weights(_DD_MEM_CACHE[WEIGHTS_KV_KEY])
    sb_val = _dd_sb_get(WEIGHTS_KV_KEY)
    if isinstance(sb_val, dict) and sb_val:
        merged = _merge_default_weights(sb_val)
        _DD_MEM_CACHE[WEIGHTS_KV_KEY] = merged
        try:
            with open(WEIGHTS_EVOLUTION_PATH, "w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        return merged
    if os.path.exists(WEIGHTS_EVOLUTION_PATH):
        try:
            with open(WEIGHTS_EVOLUTION_PATH, "r", encoding="utf-8") as f:
                disk_val = json.load(f)
            if isinstance(disk_val, dict) and disk_val:
                merged_d = _merge_default_weights(disk_val)
                _DD_MEM_CACHE[WEIGHTS_KV_KEY] = merged_d
                return merged_d
        except Exception:
            pass
    db_val = _dd_db_get(WEIGHTS_KV_KEY, None)
    return _merge_default_weights(db_val) if (isinstance(db_val, dict) and db_val) else json.loads(json.dumps(DEFAULT_WEIGHTS_EVOLUTION))


def _save_weights_evolution(w_evo: dict) -> None:
    clean_w = _merge_default_weights(w_evo)
    clean_w["last_updated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(WEIGHTS_EVOLUTION_PATH, "w", encoding="utf-8") as f:
            json.dump(clean_w, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    _dd_db_set(WEIGHTS_KV_KEY, clean_w)


def _get_shrunk_cluster_brain(w_evo: dict, cluster_key: str, fallback_key: str, regime_code: str) -> tuple:
    c_br = w_evo["clusters"].get(cluster_key, _make_default_regime_set()).get(regime_code, _make_default_brain(regime_code))
    f_br = w_evo["clusters"].get(fallback_key, _make_default_regime_set()).get(regime_code, _make_default_brain(regime_code))
    n_c = int(c_br.get("updates_count", 0))
    alpha = float(np.clip(n_c / (n_c + 8.0), 0.0, 1.0))
    og = {k: round(alpha * float(c_br["open_gap"].get(k, fv)) + (1.0 - alpha) * float(fv), 4) for k, fv in f_br["open_gap"].items()}
    idr = {k: round(alpha * float(c_br["intraday_drift"].get(k, fv)) + (1.0 - alpha) * float(fv), 5 if k == "news" else 4) for k, fv in f_br["intraday_drift"].items()}
    return og, idr, n_c, round(alpha, 2)


def _get_shrunk_ensemble_w_lab(w_evo: dict, cluster_key: str, fallback_key: str, regime_code: str) -> float:
    c_br = w_evo["clusters"].get(cluster_key, _make_default_regime_set()).get(regime_code, _make_default_brain(regime_code))
    f_br = w_evo["clusters"].get(fallback_key, _make_default_regime_set()).get(regime_code, _make_default_brain(regime_code))
    n_c = int(c_br.get("updates_count", 0))
    alpha = float(np.clip(n_c / (n_c + 8.0), 0.0, 1.0))
    wc = float(c_br.get("ensemble_w_lab", 0.45))
    wf = float(f_br.get("ensemble_w_lab", 0.45))
    return round(float(np.clip(alpha * wc + (1.0 - alpha) * wf, 0.15, 0.75)), 3)


def _detect_market_regime(df_1d: pd.DataFrame) -> dict:
    if df_1d is None or len(df_1d) < 25:
        return {"code": "NEUTRAL", "label": "判定不能", "strategy": "標準", "color": "#94a3b8", "er": 0.0}
    c = df_1d["Close"].values
    er = abs(c[-1] - c[-15]) / max(float(np.sum(np.abs(np.diff(c[-15:])))), 1e-4)
    ma20, std20 = float(np.mean(c[-20:])), float(np.std(c[-20:]))
    bbw = (std20 * 4.0) / max(ma20, 1e-4) * 100.0
    if er >= 0.38 or bbw >= 14.0:
        return {"code": "TREND", "label": "トレンド相場", "strategy": "順張り優位", "color": "#10b981", "er": round(er, 2)}
    if er <= 0.18 and bbw <= 9.0:
        return {"code": "RANGE", "label": "レンジ相場", "strategy": "逆張り優位", "color": "#f59e0b", "er": round(er, 2)}
    return {"code": "NEUTRAL", "label": "移行・中立", "strategy": "押し目待ち", "color": "#38bdf8", "er": round(er, 2)}


def _update_weights_two_stage(w_evo: dict, fc_code: str, df_1d: pd.DataFrame, stock_hist: dict, market_today_str: str, cluster_key: str, fallback_key: str) -> tuple:
    updated = _merge_default_weights(w_evo)
    if not isinstance(stock_hist, dict) or df_1d is None or df_1d.empty or not {"Open", "Close"}.issubset(set(df_1d.columns)):
        return updated, False
    rows_1d = [(idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10], float(r["Open"]), float(r["Close"])) for idx, r in df_1d.iterrows() if float(r["Open"]) > 0 and float(r["Close"]) > 0]
    if len(rows_1d) < 2:
        return updated, False

    day_map = {d: (o, c) for d, o, c in rows_1d}
    prev_close_map = {rows_1d[i][0]: rows_1d[i - 1][2] for i in range(1, len(rows_1d))}
    idx_pos_map = {rows_1d[i][0]: i for i in range(len(rows_1d))}
    learned_set = set(updated.get("learned_keys", []))
    lr = float(np.clip(updated.get("lr", 0.035), 0.005, 0.15))
    l2_decay = float(np.clip(updated.get("l2_decay", 0.015), 0.001, 0.08))

    og_bounds = {"macro": (0.15, 1.20), "fx": (0.10, 0.90), "news": (0.20, 1.80), "whale": (0.20, 2.00), "lab_bias": (0.05, 1.00)}
    idr_bounds = {"news": (0.001, 0.015), "dow": (0.05, 0.90), "wick": (0.20, 1.60), "calib": (0.05, 1.00), "lab_bias": (0.10, 1.60)}
    og_scales = {"macro": 1.2, "fx": 0.8, "news": 0.5, "whale": 0.35, "lab_bias": 0.6}
    idr_scales = {"news": 0.5, "dow": 0.35, "wick": 0.30, "calib": 0.35, "lab_bias": 0.6}

    def _sgd_step(x_dict, err_pct, bounds, scales, grp_key, target_brains, def_brain):
        if not x_dict:
            return "-"
        std_x = {k: float(x_dict.get(k, 0.0)) / scales[k] for k in bounds}
        norm_v = sum(v ** 2 for v in std_x.values()) + 0.50
        max_abs, worst_d, worst_k = 0.0, 0.0, "-"
        for k, (b_lo, b_hi) in bounds.items():
            xv = std_x[k]
            if abs(xv) < 1e-5:
                continue
            sc = 0.004 if (grp_key == "intraday_drift" and k == "news") else 1.0
            g_step = lr * err_pct * (xv / norm_v) * sc
            for bi, br in enumerate(target_brains):
                cur_w = br[grp_key][k]
                delta = float(np.clip(g_step * (1.0 if bi == 0 else 0.5) - l2_decay * (cur_w - def_brain[grp_key][k]), -0.055 * sc, 0.055 * sc))
                br[grp_key][k] = round(float(np.clip(cur_w + delta, b_lo, b_hi)), 5 if sc < 1.0 else 4)
                nd = abs(delta) / sc
                if bi == 0 and nd > max_abs:
                    max_abs, worst_d, worst_k = nd, delta / sc, k
        return f"{worst_k}[{'過大' if worst_d < 0 else '過小'}]({worst_d:+.3f})" if worst_k != "-" else "-"

    changed = False
    for dt_k in sorted(stock_hist.keys()):
        learn_id = f"{fc_code}:{dt_k}"
        if dt_k >= market_today_str or learn_id in learned_set or dt_k not in day_map or dt_k not in prev_close_map:
            continue
        snap = stock_hist[dt_k]
        p50_arr = snap.get("p50") or []
        if snap.get("locked_premarket") is not True or not p50_arr:
            continue

        act_open, act_close = day_map[dt_k]
        prev_close = prev_close_map[dt_k]
        pred_open = float(snap.get("pred_open_px") or p50_arr[0] or act_open)
        pred_close = float(p50_arr[-1] or act_close)
        if pred_open <= 0 or pred_close <= 0:
            continue

        if abs(act_open - pred_open) / max(pred_open, 1e-4) > 0.25:
            learned_set.add(learn_id)
            changed = True
            continue

        r_code = str(snap.get("regime_code") or "").upper()
        if r_code not in ("TREND", "RANGE", "NEUTRAL"):
            pos = idx_pos_map.get(dt_k, 0)
            r_code = _detect_market_regime(df_1d.iloc[:pos])["code"] if pos >= 25 else "NEUTRAL"
        snap_cluster = str(snap.get("cluster_key") or cluster_key)
        if snap_cluster not in updated["clusters"]:
            snap_cluster = cluster_key

        def_brain = _make_default_brain(r_code)
        target_brains = [updated["clusters"][snap_cluster][r_code], updated["clusters"][fallback_key][r_code], updated["regimes"][r_code]]

        act_gap_pct = ((act_open - prev_close) / max(prev_close, 1e-4)) * 100.0
        if snap.get("model_open_gap_pct") is not None:
            pred_gap_pct = float(snap["model_open_gap_pct"])
        elif snap.get("pred_open_gap_pct") is not None:
            pred_gap_pct = float(snap["pred_open_gap_pct"])
        else:
            pred_gap_pct = ((pred_open - prev_close) / max(prev_close, 1e-4)) * 100.0
        open_err_pct = float(np.clip(act_gap_pct - pred_gap_pct, -6.0, 6.0))
        slot_mean_end = float(snap.get("slot_mean_end_pct") or 0.0)
        act_drift_pct = (((act_close - act_open) / max(act_open, 1e-4)) * 100.0) - slot_mean_end
        pred_drift_pct = (((pred_close - pred_open) / max(pred_open, 1e-4)) * 100.0) - slot_mean_end
        intraday_err_pct = float(np.clip(act_drift_pct - pred_drift_pct, -6.0, 6.0))

        fc_saved = snap.get("factor_contribs") if isinstance(snap.get("factor_contribs"), dict) else {}
        culprit_open = _sgd_step(fc_saved.get("open_gap") if isinstance(fc_saved.get("open_gap"), dict) else {}, open_err_pct, og_bounds, og_scales, "open_gap", target_brains, def_brain)
        culprit_intra = _sgd_step(fc_saved.get("intraday_drift") if isinstance(fc_saved.get("intraday_drift"), dict) else {}, intraday_err_pct, idr_bounds, idr_scales, "intraday_drift", target_brains, def_brain)

        # 3本並列検証（LAB単独 vs DD単独）に基づく ensemble_w_lab の Online Hedge / SGD 自動学習
        p50_lab = snap.get("p50_lab") or []
        p50_dd = snap.get("p50_dd") or []
        if p50_lab and p50_dd:
            try:
                lab_c = float(p50_lab[-1])
                dd_c = float(p50_dd[-1])
                if lab_c > 0 and dd_c > 0:
                    err_lab_c = abs(act_close - lab_c) / max(act_close, 1e-4) * 100.0
                    err_dd_c = abs(act_close - dd_c) / max(act_close, 1e-4) * 100.0
                    diff_err = float(np.clip(err_dd_c - err_lab_c, -4.0, 4.0))
                    step_w = 0.03 * math.tanh(diff_err)
                    for bi, br in enumerate(target_brains):
                        cur_wl = float(br.get("ensemble_w_lab", 0.45))
                        d_wl = float(np.clip(step_w * (1.0 if bi == 0 else 0.5) - l2_decay * (cur_wl - 0.45), -0.04, 0.04))
                        br["ensemble_w_lab"] = round(float(np.clip(cur_wl + d_wl, 0.15, 0.75)), 4)
            except Exception:
                pass

        for br in target_brains:
            br["updates_count"] = int(br.get("updates_count", 0)) + 1
        updated["last_decomp"] = {"date": dt_k, "code": fc_code, "cluster": snap_cluster, "regime": r_code, "open_err_pct": round(open_err_pct, 3), "intraday_err_pct": round(intraday_err_pct, 3), "culprit_open": culprit_open, "culprit_intra": culprit_intra}
        updated["updates_count"] = int(updated.get("updates_count", 0)) + 1
        learned_set.add(learn_id)
        changed = True

    if changed:
        updated["learned_keys"] = sorted(learned_set)[-400:]
        _save_weights_evolution(updated)
    return updated, changed


# =========================================================================
# 2B. 過去ロック検証の遡及自動確定バッチ（銘柄単位台帳・3本並列検証・軽量インデックス同期）
# =========================================================================
def _backfill_unverified_locks(stock_hist: dict, fc_code: str, df_5m: pd.DataFrame, is_jp: bool, market_today_str: str) -> tuple:
    if not isinstance(stock_hist, dict) or not stock_hist or df_5m is None or df_5m.empty:
        return stock_hist, False

    if is_jp:
        am = [f"{h:02d}:{m:02d}" for h in range(9, 12) for m in range(0, 60, 5) if not (h == 11 and m >= 30)]
        pm = [f"{h:02d}:{m:02d}" for h in range(12, 16) for m in range(0, 60, 5) if not (h == 12 and m < 30) and not (h == 15 and m >= 30)]
        slots = am + pm
    else:
        slots = [f"{h:02d}:{m:02d}" for h in range(9, 16) for m in range(0, 60, 5) if not (h == 9 and m < 30)]

    slot_to_idx = {sl: i for i, sl in enumerate(slots)}
    n_slots = len(slots)

    pending_dates = []
    for dt_k, sn in stock_hist.items():
        if str(dt_k) >= market_today_str or not isinstance(sn, dict):
            continue
        if sn.get("locked_premarket") is not True:
            continue
        vs = sn.get("verify_result")
        if isinstance(vs, dict) and vs.get("finalized") is True:
            continue
        if (sn.get("p50") and sn.get("p15") and sn.get("p85")):
            pending_dates.append(str(dt_k))

    if not pending_dates:
        return stock_hist, False

    tmp_5m = df_5m.copy()
    idx_dt = _convert_5m_index_to_market_tz(tmp_5m, is_jp)
    tmp_5m["_d"] = idx_dt.strftime("%Y-%m-%d")
    tmp_5m["_hm"] = idx_dt.strftime("%H:%M")

    has_vol_col = "Volume" in tmp_5m.columns
    day_groups = {str(d): g for d, g in tmp_5m.groupby("_d", sort=False)}
    changed = False
    for dt_k in sorted(pending_dates):
        sub_day = day_groups.get(dt_k)
        if sub_day is None or sub_day.empty:
            continue
        snap = stock_hist[dt_k]
        p50_arr = snap.get("p50") or []
        p15_arr = snap.get("p15") or []
        p85_arr = snap.get("p85") or []
        p50_lab = snap.get("p50_lab") or []
        p50_dd = snap.get("p50_dd") or []
        if len(p50_arr) != n_slots or len(p15_arr) != n_slots or len(p85_arr) != n_slots:
            continue

        avg_slot_vol_map = {}
        if has_vol_col:
            try:
                past_before_dt = tmp_5m[tmp_5m["_d"] < dt_k]
                if not past_before_dt.empty:
                    grp_v = past_before_dt.groupby("_hm")["Volume"].mean()
                    avg_slot_vol_map = {str(k): float(v) for k, v in grp_v.items() if float(v) > 0}
            except Exception:
                avg_slot_vol_map = {}

        errs, errs_lab, errs_dd = [], [], []
        in_cone = 0
        day_vol_sum = 0.0
        base_vol_sum = 0.0
        has_lab_arr = (len(p50_lab) == n_slots)
        has_dd_arr = (len(p50_dd) == n_slots)
        hm_arr = sub_day["_hm"].to_numpy()
        c_arr = sub_day["Close"].to_numpy(dtype=float)
        v_arr = sub_day["Volume"].to_numpy(dtype=float) if has_vol_col else np.zeros(len(sub_day), dtype=float)
        for hm, act_c, vv_raw in zip(hm_arr, c_arr, v_arr):
            if is_jp:
                if hm == "11:30":
                    hm = "11:25"
                elif hm == "15:30":
                    hm = "15:25"
            si = slot_to_idx.get(hm, -1)
            if si < 0:
                continue
            try:
                act_c = float(act_c)
                m_px = float(p50_arr[si])
                lo_px = float(p15_arr[si])
                hi_px = float(p85_arr[si])
                if act_c > 0 and m_px > 0 and math.isfinite(act_c) and math.isfinite(m_px):
                    errs.append(abs(act_c - m_px) / max(m_px, 1e-4) * 100.0)
                    if lo_px <= act_c <= hi_px:
                        in_cone += 1
                    if has_lab_arr and p50_lab[si] is not None and float(p50_lab[si]) > 0:
                        lp_px = float(p50_lab[si])
                        errs_lab.append(abs(act_c - lp_px) / max(lp_px, 1e-4) * 100.0)
                    if has_dd_arr and p50_dd[si] is not None and float(p50_dd[si]) > 0:
                        dp_px = float(p50_dd[si])
                        errs_dd.append(abs(act_c - dp_px) / max(dp_px, 1e-4) * 100.0)
                    if has_vol_col and hm in avg_slot_vol_map:
                        vv = max(float(vv_raw), 0.0)
                        day_vol_sum += vv
                        base_vol_sum += avg_slot_vol_map[hm]
            except Exception:
                continue

        if len(errs) >= max(10, int(n_slots * 0.40)):
            rvol_hi_calc = bool((day_vol_sum / base_vol_sum) >= 1.3) if base_vol_sum > 0 else False
            err_u = round(float(np.mean(errs)), 2)
            err_l = round(float(np.mean(errs_lab)), 2) if errs_lab else None
            err_d = round(float(np.mean(errs_dd)), 2) if errs_dd else None
            cands = [("UNIFIED", err_u)]
            if err_l is not None:
                cands.append(("LAB", err_l))
            if err_d is not None:
                cands.append(("DD", err_d))
            winner = min(cands, key=lambda x: x[1])[0]
            vs_obj = {
                "in_cone_pct": round(in_cone / len(errs) * 100.0, 1),
                "err_pct": err_u,
                "err_unified": err_u,
                "err_lab": err_l,
                "err_dd": err_d,
                "winner": winner,
                "n_pts": len(errs),
                "rvol_hi": rvol_hi_calc,
                "finalized": True,
                "backfilled": True,
            }
            snap["verify_result"] = vs_obj
            stock_hist[dt_k] = snap
            _dd_upsert_verify_index_entry(fc_code, dt_k, snap, vs_obj)
            changed = True

    if changed:
        _dd_save_ticker_ledger(fc_code, stock_hist)
    return stock_hist, changed
# === deep_dive.py PART 1/5 END ===
# === deep_dive.py PART 2/5 START ===
# =========================================================================
# 3. ヘルパー・1クリックコピー・保有ポジションHUD・非破壊パッチ＆0msオーバーレイECharts描画
# =========================================================================
def _fmt_cur(val, is_jp: bool) -> str:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return "-"
    return f"{val:,.0f}円" if is_jp else f"${val:,.2f}"


def _fmt_raw_num(val, is_jp: bool) -> str:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return "0"
    return f"{int(round(float(val)))}" if is_jp else f"{float(val):.2f}"


def _fmt_sh(n: int) -> str:
    if not n or n <= 0:
        return "-"
    if n >= 1e9:
        return f"{n/1e9:.2f}B株"
    if n >= 1e6:
        return f"{n/1e6:.1f}M株"
    return f"{n/1e4:.1f}万株" if n >= 1e4 else f"{n:,}株"


def _get_gemini_key(passed_key: str = "") -> str:
    return passed_key.strip() if passed_key else _dd_safe_secret("GEMINI_API_KEY")


def _get_finnhub_key() -> str:
    sess_k = str(st.session_state.get("dd_finnhub_key_input", "") or "").strip()
    return sess_k if sess_k else _dd_safe_secret("FINNHUB_API_KEY")


def _render_copy_toolbar(items: list, height: int = 34):
    if not items:
        return
    btns = []
    for idx, it in enumerate(items):
        lbl = html.escape(str(it.get("label", "")))
        disp = html.escape(str(it.get("disp", it.get("val", ""))))
        raw_v = json.dumps(str(it.get("val", "")))
        col = html.escape(str(it.get("color", "#38bdf8")))
        btns.append(
            f'<button class="cp-btn" id="cpb_{idx}" '
            f'onclick=\'doCopy("cpb_{idx}", {raw_v})\' '
            f'style="border-color:rgba(148,163,184,0.14);color:{col};">'
            f'<span style="display:inline-block;width:5px;height:5px;border-radius:50%;background:{col};margin-right:4px;"></span>'
            f'{lbl}: <b>{disp}</b></button>'
        )
    html_code = f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><style>
      html,body{{width:100%;margin:0;padding:0;background:#050811;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;}}
      .bar{{display:flex;align-items:center;gap:4px;overflow-x:auto;scrollbar-width:none;padding:1px 0;}}
      .bar::-webkit-scrollbar{{display:none;}}
      .cp-btn{{flex-shrink:0;background:#111827;border:1px solid;border-radius:5px;padding:3.5px 7px;font-size:9.8px;font-family:'JetBrains Mono',monospace;cursor:pointer;line-height:1.2;transition:all .15s ease;white-space:nowrap;display:inline-flex;align-items:center;}}
      .cp-btn b{{color:#f8fafc;margin-left:2px;}}
      .cp-btn:hover{{background:#1e293b;}}
      .cp-btn.copied{{background:rgba(16,185,129,.20)!important;border-color:#10b981!important;color:#6ee7b7!important;font-weight:800;}}
    </style></head><body><div class="bar">{"".join(btns)}</div><script>
      function doCopy(btnId, textVal) {{
        var btn = document.getElementById(btnId);
        function markDone() {{
          if (!btn) return;
          var origHtml = btn.innerHTML;
          btn.classList.add('copied');
          btn.textContent = '✓ ' + textVal;
          setTimeout(function() {{
            btn.classList.remove('copied');
            btn.innerHTML = origHtml;
          }}, 1100);
        }}
        if (navigator.clipboard && navigator.clipboard.writeText) {{
          navigator.clipboard.writeText(textVal).then(markDone).catch(function() {{ fallbackCopy(textVal, markDone); }});
        }} else {{
          fallbackCopy(textVal, markDone);
        }}
      }}
      function fallbackCopy(txt, cb) {{
        try {{
          var ta = document.createElement('textarea');
          ta.value = txt;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.focus();
          ta.select();
          document.execCommand('copy');
          document.body.removeChild(ta);
          cb();
        }} catch (e) {{}}
      }}
    </script></body></html>"""
    components.html(html_code, height=height)


def _compute_position_metrics(curr_px: float, entry_px: float, shares: int, init_sl: float, side: str, cur_vwap=None, last_ema9=None) -> dict:
    is_long = (str(side).upper() != "SHORT")
    dir_sgn = 1.0 if is_long else -1.0
    ep = max(float(entry_px), 1e-4)
    sh = max(int(shares), 1)
    sl_val = float(init_sl) if (init_sl and float(init_sl) > 0) else (ep * 0.985 if is_long else ep * 1.015)
    pnl = (float(curr_px) - ep) * sh * dir_sgn
    pnl_pct = ((float(curr_px) - ep) / ep) * 100.0 * dir_sgn
    risk_unit = max(abs(ep - sl_val), float(curr_px) * 0.002)
    r_mult = ((float(curr_px) - ep) * dir_sgn) / risk_unit

    sl_breached = bool((float(curr_px) - sl_val) * dir_sgn <= 0)
    sl_dist_pct = ((float(curr_px) - sl_val) / max(float(curr_px), 1e-4)) * 100.0 * dir_sgn
    rem_loss = max(0.0, (float(curr_px) - sl_val) * sh * dir_sgn)

    if r_mult >= 1.0:
        cands = [ep]
        if cur_vwap is not None and float(cur_vwap) > 0:
            if (is_long and float(cur_vwap) < float(curr_px)) or (not is_long and float(cur_vwap) > float(curr_px)):
                cands.append(float(cur_vwap))
        if last_ema9 is not None and float(last_ema9) > 0:
            if (is_long and float(last_ema9) < float(curr_px)) or (not is_long and float(last_ema9) > float(curr_px)):
                cands.append(float(last_ema9))
        trail_sl = round(max(cands) if is_long else min(cands), 2)
        trail_note = "建値〜VWAP/9EMAへ引上げ"
    else:
        trail_sl = round(sl_val, 2)
        trail_note = "初期SL維持（+1.0R待ち）"

    if sl_breached:
        status_badge, badge_col = "SL超過済・即撤退警告", "#ef4444"
    elif r_mult >= 1.0:
        status_badge, badge_col = "+1.0R到達（半分利確＆建値撤退）", "#fde047"
    elif r_mult <= -0.8:
        status_badge, badge_col = "SL接近・撤退厳守", "#ef4444"
    elif pnl >= 0:
        status_badge, badge_col = "含み益ホールド中", "#10b981"
    else:
        status_badge, badge_col = "含み損耐え圏内", "#f59e0b"

    return {
        "is_long": is_long, "side": "LONG" if is_long else "SHORT", "entry": ep, "shares": sh, "init_sl": sl_val,
        "pnl": pnl, "pnl_pct": round(pnl_pct, 2), "r_mult": round(r_mult, 2), "sl_dist_pct": round(sl_dist_pct, 2),
        "sl_breached": sl_breached, "rem_loss": rem_loss, "trail_sl": trail_sl, "trail_note": trail_note,
        "status_badge": status_badge, "badge_col": badge_col,
    }


def _render_position_hud(fc: str, curr_px: float, is_jp: bool, default_side: str, default_sl: float, cur_vwap=None, last_ema9=None, key_suffix: str = "main", trigger_rerun_on_change: bool = False) -> dict:
    active_key = f"dd_pos_active_{fc}"
    side_key = f"dd_pos_side_{fc}"
    entry_key = f"dd_pos_entry_{fc}"
    shares_key = f"dd_pos_shares_{fc}"
    sl_key = f"dd_pos_sl_{fc}"

    if side_key not in st.session_state:
        st.session_state[side_key] = "LONG" if str(default_side).upper() != "SHORT" else "SHORT"
    if entry_key not in st.session_state or float(st.session_state[entry_key] or 0) <= 0:
        st.session_state[entry_key] = float(round(curr_px)) if is_jp else float(round(curr_px, 2))
    if shares_key not in st.session_state or int(st.session_state[shares_key] or 0) <= 0:
        st.session_state[shares_key] = 100 if is_jp else 10
    if sl_key not in st.session_state or float(st.session_state[sl_key] or 0) <= 0:
        st.session_state[sl_key] = float(round(default_sl)) if (is_jp and default_sl > 0) else (float(round(default_sl, 2)) if default_sl > 0 else float(round(curr_px * 0.985, 2)))

    prev_active = bool(st.session_state.get(active_key, False))
    is_active = st.toggle("保有ポジション管理HUD", key=f"{active_key}_{key_suffix}", value=prev_active)
    if is_active != prev_active:
        st.session_state[active_key] = is_active
        if trigger_rerun_on_change:
            st.rerun()

    if not is_active:
        return {"active": False}

    ic1, ic2, ic3, ic4 = st.columns([1.0, 1.2, 1.0, 1.2])
    pos_side = ic1.selectbox("売買", ["LONG", "SHORT"], index=0 if st.session_state[side_key] == "LONG" else 1, key=f"{side_key}_{key_suffix}", label_visibility="collapsed")
    pos_entry = ic2.number_input("取得単価", min_value=0.01, value=float(st.session_state[entry_key]), step=1.0 if is_jp else 0.1, key=f"{entry_key}_{key_suffix}", label_visibility="collapsed")
    pos_shares = ic3.number_input("株数", min_value=1, value=int(st.session_state[shares_key]), step=100 if is_jp else 1, key=f"{shares_key}_{key_suffix}", label_visibility="collapsed")
    pos_sl = ic4.number_input("初期SL", min_value=0.01, value=float(st.session_state[sl_key]), step=1.0 if is_jp else 0.1, key=f"{sl_key}_{key_suffix}", label_visibility="collapsed")

    changed_vals = (
        str(st.session_state.get(side_key)) != str(pos_side)
        or abs(float(st.session_state.get(entry_key, 0.0)) - float(pos_entry)) > 1e-6
        or int(st.session_state.get(shares_key, 0)) != int(pos_shares)
        or abs(float(st.session_state.get(sl_key, 0.0)) - float(pos_sl)) > 1e-6
    )
    st.session_state[side_key] = pos_side
    st.session_state[entry_key] = float(pos_entry)
    st.session_state[shares_key] = int(pos_shares)
    st.session_state[sl_key] = float(pos_sl)

    if changed_vals and trigger_rerun_on_change:
        st.rerun()

    pm = _compute_position_metrics(curr_px, pos_entry, int(pos_shares), pos_sl, pos_side, cur_vwap, last_ema9)
    pnl_col = "#10b981" if pm["pnl"] >= 0 else "#ef4444"
    pnl_sign = "+" if pm["pnl"] >= 0 else ""
    loss_cls = " loss" if pm["pnl"] < 0 else ""
    r_col = "#fde047" if pm["r_mult"] >= 1.0 else ("#10b981" if pm["r_mult"] >= 0 else "#ef4444")
    rem_loss_txt = "SL超過済（要撤退）" if pm["sl_breached"] else _fmt_cur(pm["rem_loss"], is_jp)
    rem_loss_col = "#ef4444" if pm["sl_breached"] else "#cbd5e1"

    st.markdown(
        f'<div id="dd-pos-card" class="dd-pos-hud{loss_cls}">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">'
        f'<span style="font-size:10.5px;font-weight:900;color:#f8fafc;">POS // {pm["side"]} {pm["shares"]:,}株 @ {_fmt_cur(pm["entry"], is_jp)}</span>'
        f'<span id="dd-pos-badge" style="font-family:JetBrains Mono,monospace;font-size:9.8px;font-weight:800;color:{pm["badge_col"]};">{html.escape(pm["status_badge"])}</span>'
        f'</div>'
        f'<div class="dd-pos-grid">'
        f'<div class="dd-pos-cell"><div class="dd-metric-lbl">含み損益</div><div id="dd-pos-pnl" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:{pnl_col};">{pnl_sign}{_fmt_cur(pm["pnl"], is_jp)} ({pm["pnl_pct"]:+.2f}%)</div></div>'
        f'<div class="dd-pos-cell"><div class="dd-metric-lbl">現在 R倍数</div><div id="dd-pos-rmult" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:{r_col};">{pm["r_mult"]:+.2f}R</div></div>'
        f'<div class="dd-pos-cell"><div class="dd-metric-lbl">初期SL距離</div><div id="dd-pos-sldist" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#cbd5e1;">{pm["sl_dist_pct"]:+.2f}%</div></div>'
        f'<div class="dd-pos-cell"><div class="dd-metric-lbl">推奨トレーリングSL</div><div id="dd-pos-trailsl" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#38bdf8;">{_fmt_cur(pm["trail_sl"], is_jp)}</div></div>'
        f'</div>'
        f'<div style="font-size:9.2px;color:#94a3b8;margin-top:4px;">SL到達時リスク残: <b id="dd-pos-remloss" style="color:{rem_loss_col};">{rem_loss_txt}</b> ｜ 追従方針: <b>{html.escape(pm["trail_note"])}</b></div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    _render_copy_toolbar([
        {"label": "推奨SL", "val": _fmt_raw_num(pm["trail_sl"], is_jp), "disp": _fmt_cur(pm["trail_sl"], is_jp), "color": "#38bdf8"},
        {"label": "建値", "val": _fmt_raw_num(pm["entry"], is_jp), "disp": _fmt_cur(pm["entry"], is_jp), "color": "#fde047"},
        {"label": "保有株数", "val": str(pm["shares"]), "disp": f"{pm['shares']:,}株", "color": "#10b981"},
    ], height=32)

    return {
        "active": True, "side": pm["side"], "entry": pm["entry"], "shares": pm["shares"],
        "sl": pm["init_sl"], "trail_sl": pm["trail_sl"],
    }


def _norm_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def _calc_first_passage_prob(curr_px: float, target_px: float, rem_sigma_pct: float, rem_drift_pct: float = 0.0) -> float:
    if curr_px <= 0 or target_px <= 0:
        return 0.0
    raw_dist = (target_px - curr_px) / curr_px
    if abs(raw_dist) <= 1e-6:
        return 99.0
    b, mu_t = (raw_dist, rem_drift_pct) if raw_dist > 0 else (-raw_dist, -rem_drift_pct)
    sig_t = max(rem_sigma_pct, 1e-4)
    prob = (_norm_cdf((-b + mu_t) / sig_t) + math.exp(min((2.0 * mu_t * b) / (sig_t ** 2), 50.0)) * _norm_cdf((-b - mu_t) / sig_t)) * 100.0
    return round(float(np.clip(prob, 1.0, 99.0)), 1)


def _calc_two_barrier_tp_prob(curr_px: float, tp_px: float, sl_px: float, is_long: bool, rem_sigma_pct: float, rem_drift_pct: float = 0.0) -> float:
    if curr_px <= 0 or tp_px <= 0 or sl_px <= 0:
        return 0.0
    if is_long:
        if curr_px <= sl_px: return 0.0
        if curr_px >= tp_px: return 99.0
        d_tp, d_sl, mu = math.log(tp_px / curr_px), math.log(curr_px / sl_px), rem_drift_pct
    else:
        if curr_px >= sl_px: return 0.0
        if curr_px <= tp_px: return 99.0
        d_tp, d_sl, mu = math.log(curr_px / tp_px), math.log(sl_px / curr_px), -rem_drift_pct
    sig2 = max(rem_sigma_pct ** 2, 1e-6)
    if abs(mu) < 1e-5:
        p_hit = d_sl / max(d_tp + d_sl, 1e-6)
    else:
        kd = (2.0 * mu) / sig2
        den = math.exp(np.clip(kd * (d_tp + d_sl), -40.0, 40.0)) - 1.0
        p_hit = (math.exp(np.clip(kd * d_sl, -40.0, 40.0)) - 1.0) / den if abs(den) > 1e-9 else (d_sl / max(d_tp + d_sl, 1e-6))
    p_tp = _calc_first_passage_prob(curr_px, tp_px, rem_sigma_pct, rem_drift_pct) / 100.0
    p_sl = _calc_first_passage_prob(curr_px, sl_px, rem_sigma_pct, rem_drift_pct) / 100.0
    return round(float(np.clip(min(p_hit * min(1.0, p_tp + p_sl * (1.0 - p_tp)), p_tp) * 100.0, 1.0, 99.0)), 1)


def _run_vectorized_mc_sim(
    curr_px: float,
    tp_px: float,
    sl_px: float,
    bull_trig: float,
    bear_trig: float,
    is_long: bool,
    slot_inc_stds_rem,
    step_drifts_rem,
    vboost: float,
    hvn_wall_px: float,
    ob_sup_px: float,
    vp: dict,
    exp_dir: str = "NONE",
    n_paths: int = 500,
    seed: int = 42,
) -> dict:
    if curr_px <= 0:
        return {"valid": False, "tb_tp_prob": 50.0, "tp_touch_prob": 50.0, "sl_touch_prob": 50.0, "p_bull": 25.0, "p_range": 45.0, "p_fade": 10.0, "p_bear": 20.0}
    try:
        stds_arr = np.asarray(slot_inc_stds_rem, dtype=float)
        drifts_arr = np.asarray(step_drifts_rem, dtype=float)
        n_rem = min(len(stds_arr), len(drifts_arr))
        if n_rem <= 0:
            tp_hit = bool((is_long and tp_px > 0 and curr_px >= tp_px) or ((not is_long) and tp_px > 0 and curr_px <= tp_px))
            sl_hit = bool((is_long and sl_px > 0 and curr_px <= sl_px) or ((not is_long) and sl_px > 0 and curr_px >= sl_px))
            tb_p = 0.0 if sl_hit else (99.0 if tp_hit else 1.0)
            b_hit = bool(bull_trig > 0 and curr_px >= bull_trig)
            br_hit = bool(bear_trig > 0 and curr_px <= bear_trig)
            if b_hit and not br_hit:
                pb, pr, pf, pbr = 78.0, 14.0, 5.0, 3.0
            elif br_hit and not b_hit:
                pb, pr, pf, pbr = 3.0, 14.0, 5.0, 78.0
            else:
                pb, pr, pf, pbr = 15.0, 65.0, 5.0, 15.0
            return {"valid": True, "tb_tp_prob": tb_p, "tp_touch_prob": 99.0 if tp_hit else 1.0, "sl_touch_prob": 99.0 if sl_hit else 1.0, "p_bull": pb, "p_range": pr, "p_fade": pf, "p_bear": pbr, "bull_touch_prob": 99.0 if b_hit else 1.0, "bear_touch_prob": 99.0 if br_hit else 1.0}

        stds_rem = np.maximum(stds_arr[:n_rem] * float(vboost), 1e-4)
        drifts_rem = drifts_arr[:n_rem]
        rng = np.random.default_rng(seed)
        # Intraday Seasonality: 寄り直後・引け直前は厚尾(df=4)、それ以外はdf=7
        z_t_tail = rng.standard_t(4, size=(n_paths, n_rem)) / math.sqrt(4.0 / 2.0)
        z_t_mid = rng.standard_t(7, size=(n_paths, n_rem)) / math.sqrt(7.0 / 5.0)
        z_t = z_t_mid.copy()
        edge_bars = min(6, n_rem)
        z_t[:, :edge_bars] = z_t_tail[:, :edge_bars]
        z_t[:, -edge_bars:] = z_t_tail[:, -edge_bars:]

        paths = np.empty((n_paths, n_rem), dtype=float)
        cur_p = np.full(n_paths, float(curr_px), dtype=float)

        is_hvn = hvn_wall_px > curr_px * 1.002
        res_w = hvn_wall_px if is_hvn else (float(vp.get("res_px", 0.0)) if (isinstance(vp, dict) and float(vp.get("res_px", 0.0)) > curr_px * 1.002) else 0.0)
        is_ob = 0 < ob_sup_px < curr_px * 0.998
        sup_f = ob_sup_px if is_ob else (float(vp.get("sup_px", 0.0)) if (isinstance(vp, dict) and 0 < float(vp.get("sup_px", 0.0)) < curr_px * 0.998) else 0.0)
        ovh_pct = float(vp.get("overhead_pct", 0.0)) if isinstance(vp, dict) else 0.0

        for t in range(n_rem):
            ret_t = drifts_rem[t] + stds_rem[t] * z_t[:, t]
            nxt_p = cur_p * (1.0 + np.clip(ret_t, -0.15, 0.15))
            if exp_dir == "NONE":
                if res_w > 0:
                    damp = 0.35 if is_hvn else (0.45 if ovh_pct >= 35.0 else 1.0)
                    if damp < 1.0:
                        m_res = nxt_p > res_w * 0.995
                        nxt_p[m_res] = res_w * 0.995 + (nxt_p[m_res] - res_w * 0.995) * damp
                if sup_f > 0:
                    m_sup = nxt_p < sup_f * 1.005
                    nxt_p[m_sup] = sup_f * 1.005 - (sup_f * 1.005 - nxt_p[m_sup]) * (0.38 if is_ob else 0.65)
            nxt_p = np.maximum(nxt_p, curr_px * 0.35)
            paths[:, t] = nxt_p
            cur_p = nxt_p

        if tp_px > 0 and sl_px > 0:
            if is_long:
                if curr_px <= sl_px:
                    tb_tp_prob, tp_touch_prob, sl_touch_prob = 0.0, 1.0, 99.0
                elif curr_px >= tp_px:
                    tb_tp_prob, tp_touch_prob, sl_touch_prob = 99.0, 99.0, 1.0
                else:
                    hit_tp = paths >= tp_px
                    hit_sl = paths <= sl_px
                    any_tp = np.any(hit_tp, axis=1)
                    any_sl = np.any(hit_sl, axis=1)
                    first_tp = np.where(any_tp, np.argmax(hit_tp, axis=1), n_rem + 1)
                    first_sl = np.where(any_sl, np.argmax(hit_sl, axis=1), n_rem + 1)
                    tb_wins = any_tp & (first_tp < first_sl)
                    tb_tp_prob = round(float(np.clip(np.mean(tb_wins) * 100.0, 1.0, 99.0)), 1)
                    tp_touch_prob = round(float(np.clip(np.mean(any_tp) * 100.0, 1.0, 99.0)), 1)
                    sl_touch_prob = round(float(np.clip(np.mean(any_sl) * 100.0, 1.0, 99.0)), 1)
            else:
                if curr_px >= sl_px:
                    tb_tp_prob, tp_touch_prob, sl_touch_prob = 0.0, 1.0, 99.0
                elif curr_px <= tp_px:
                    tb_tp_prob, tp_touch_prob, sl_touch_prob = 99.0, 99.0, 1.0
                else:
                    hit_tp = paths <= tp_px
                    hit_sl = paths >= sl_px
                    any_tp = np.any(hit_tp, axis=1)
                    any_sl = np.any(hit_sl, axis=1)
                    first_tp = np.where(any_tp, np.argmax(hit_tp, axis=1), n_rem + 1)
                    first_sl = np.where(any_sl, np.argmax(hit_sl, axis=1), n_rem + 1)
                    tb_wins = any_tp & (first_tp < first_sl)
                    tb_tp_prob = round(float(np.clip(np.mean(tb_wins) * 100.0, 1.0, 99.0)), 1)
                    tp_touch_prob = round(float(np.clip(np.mean(any_tp) * 100.0, 1.0, 99.0)), 1)
                    sl_touch_prob = round(float(np.clip(np.mean(any_sl) * 100.0, 1.0, 99.0)), 1)
        else:
            tb_tp_prob, tp_touch_prob, sl_touch_prob = 50.0, 50.0, 50.0

        end_px = paths[:, -1]
        hit_bull = np.any(paths >= bull_trig, axis=1) if bull_trig > 0 else np.zeros(n_paths, dtype=bool)
        hit_bear = np.any(paths <= bear_trig, axis=1) if bear_trig > 0 else np.zeros(n_paths, dtype=bool)
        first_b = np.where(hit_bull, np.argmax(paths >= bull_trig, axis=1), n_rem + 1) if bull_trig > 0 else np.full(n_paths, n_rem + 1)
        first_br = np.where(hit_bear, np.argmax(paths <= bear_trig, axis=1), n_rem + 1) if bear_trig > 0 else np.full(n_paths, n_rem + 1)

        is_bull_path = hit_bull & (first_b <= first_br) & (end_px >= curr_px * 0.998)
        is_bear_path = hit_bear & (first_br < first_b) & (end_px <= curr_px * 1.002)
        is_fade_path = (~(is_bull_path | is_bear_path)) & ((hit_bull & (end_px < curr_px * 0.997)) | (hit_bear & (end_px > curr_px * 1.003)))
        is_range_path = ~(is_bull_path | is_bear_path | is_fade_path)

        pb = round(float(np.clip(np.mean(is_bull_path) * 100.0, 1.0, 96.0)), 1)
        pbr = round(float(np.clip(np.mean(is_bear_path) * 100.0, 1.0, 96.0)), 1)
        pf = round(float(np.clip(np.mean(is_fade_path) * 100.0, 1.0, 96.0)), 1)
        pr = round(max(1.0, 100.0 - pb - pbr - pf), 1)
        tot_p = pb + pbr + pf + pr
        if abs(tot_p - 100.0) > 0.05:
            pr = round(max(1.0, 100.0 - pb - pbr - pf), 1)

        return {
            "valid": True,
            "tb_tp_prob": tb_tp_prob,
            "tp_touch_prob": tp_touch_prob,
            "sl_touch_prob": sl_touch_prob,
            "bull_touch_prob": round(float(np.clip(np.mean(hit_bull) * 100.0, 1.0, 99.0)), 1),
            "bear_touch_prob": round(float(np.clip(np.mean(hit_bear) * 100.0, 1.0, 99.0)), 1),
            "p_bull": pb,
            "p_range": pr,
            "p_fade": pf,
            "p_bear": pbr,
        }
    except Exception:
        return {"valid": False, "tb_tp_prob": 50.0, "tp_touch_prob": 50.0, "sl_touch_prob": 50.0, "p_bull": 25.0, "p_range": 45.0, "p_fade": 10.0, "p_bear": 20.0}


def _declutter_marklines(ml_list: list, curr_px: float, min_gap_pct: float = 0.85, avoid_left: bool = False) -> list:
    if not ml_list:
        return []
    horiz, others = [], []
    def _prio(t: str) -> int:
        if t.startswith("NOW "): return 120
        if t.startswith(("MY ENTRY", "MY SL")): return 110
        if t.startswith(("TP ", "SL ")): return 100
        if "+1.0R" in t: return 95
        if "OB支持" in t or "窓埋目標" in t: return 90
        if "節目" in t: return 85
        if any(k in t for k in ("PDH", "PDL", "HOD", "LOD")): return 80
        return 70 if "ORB" in t else 60
    for item in ml_list:
        if isinstance(item, dict) and item.get("yAxis") is not None:
            try:
                yv = float(item["yAxis"])
                if math.isfinite(yv) and yv > 0:
                    cp = json.loads(json.dumps(item))
                    lbl = cp.get("label") if isinstance(cp.get("label"), dict) else {}
                    t_str = str(lbl.get("formatter", "")).strip()
                    if not t_str.startswith("NOW "):
                        ls = cp.get("lineStyle") if isinstance(cp.get("lineStyle"), dict) else {}
                        ls["width"] = min(float(ls.get("width", 1.0)), 1.0)
                        ls["opacity"] = min(float(ls.get("opacity", 0.50)), 0.50)
                        cp["lineStyle"] = ls
                    horiz.append((yv, _prio(t_str), cp))
                    continue
            except Exception:
                pass
        others.append(item)
    if not horiz:
        return others
    horiz.sort(key=lambda x: x[0])
    ref_base = max(curr_px if (curr_px and curr_px > 0) else float(np.mean([h[0] for h in horiz])), 1e-4)
    merged = []
    for yv, pr, obj in horiz:
        if merged and abs(yv - merged[-1][0]) / ref_base * 100.0 < 0.75:
            py, ppr, pobj = merged[-1]
            lp = pobj.get("label", {}) if isinstance(pobj.get("label"), dict) else {}
            lc = obj.get("label", {}) if isinstance(obj.get("label"), dict) else {}
            tp, tc = str(lp.get("formatter", "")).strip(), str(lc.get("formatter", "")).strip()
            if tc.startswith("NOW "):
                merged[-1] = (yv, pr, obj)
                continue
            if tc and tc not in tp and not tp.startswith("NOW "):
                lp["formatter"] = f"{tp} / {tc.split(' ')[0]}" if tp else tc
                pobj["label"] = lp
            if pr > ppr:
                merged[-1] = (py, pr, pobj)
            continue
        merged.append((yv, pr, obj))
    cl_gap = max(min_gap_pct * 2.0, 1.65)
    clusters = []
    for ent in merged:
        if not clusters or abs(ent[0] - clusters[-1][-1][0]) / ref_base * 100.0 >= cl_gap:
            clusters.append([ent])
        else:
            clusters[-1].append(ent)
    pos_cycle = ["insideEndTop", "insideEndBottom"]
    out_h = []
    for cl in clusters:
        top2 = {i for i, _ in sorted(enumerate(cl), key=lambda x: (-x[1][1], x[0]))[:2]} if len(cl) >= 3 else set(range(len(cl)))
        vc = 0
        for i, (_, _, obj) in enumerate(cl):
            lbl = obj.get("label") if isinstance(obj.get("label"), dict) else {}
            t_s = str(lbl.get("formatter", "")).strip()
            lbl["show"] = i in top2
            if i in top2:
                lbl["position"] = "insideStartTop" if t_s.startswith("NOW ") else pos_cycle[vc % 2]
                if not t_s.startswith("NOW "):
                    vc += 1
            obj["label"] = lbl
            out_h.append(obj)
    return others + out_h


def _declutter_pulse_points(pulse_pts: list, slots: list) -> list:
    if not pulse_pts or not slots:
        return pulse_pts
    smap, n_tot = {sl: i for i, sl in enumerate(slots)}, len(slots)
    def _sidx(pt):
        v = pt.get("value")
        return smap.get(str(v[0]), n_tot // 2) if (isinstance(v, (list, tuple)) and len(v) >= 1) else n_tot // 2
    non_now = [_sidx(pt) for pt in pulse_pts if str(pt.get("name", "")) != "NOW"]
    indexed = sorted([(i, _sidx(pt), json.loads(json.dumps(pt))) for i, pt in enumerate(pulse_pts)], key=lambda x: (x[1], 0 if str(x[2].get("name", "")) != "NOW" else 1))
    last_s, last_top, cmap = None, True, {}
    for orig_i, si, pt in indexed:
        nm = str(pt.get("name", ""))
        lbl = pt.get("label") if isinstance(pt.get("label"), dict) else {}
        lbl.update({"align": "left" if si <= 4 else ("right" if si >= n_tot - 5 else "center"), "distance": 5, "backgroundColor": "rgba(5,8,17,0.88)", "padding": [1, 4], "borderRadius": 3})
        if nm == "NOW":
            pt["symbolSize"] = 8
            if any(abs(si - oi) <= 2 for oi in non_now):
                lbl["show"] = False
                pt["label"] = lbl; cmap[orig_i] = pt; continue
        else:
            pt["symbolSize"] = 6
        lbl["show"] = True
        if nm == "押目":
            lbl["position"], last_top = "bottom", False
        elif nm == "高値":
            lbl["position"], last_top = "top", True
        elif last_s is not None and abs(si - last_s) <= 8:
            last_top = not last_top
            lbl["position"] = "top" if last_top else "bottom"
        else:
            lbl["position"], last_top = "top", True
        pt["label"] = lbl; last_s = si; cmap[orig_i] = pt
    return [cmap[i] for i in range(len(pulse_pts))]


def _dispatch_live_patch(chart_key: str, patch_payload: dict):
    """既存チャートiframeと親画面DOM（ヒーローカード・EV脈拍・3分岐%・マクロ帯・HUD・速報）を破棄せず非破壊更新する不可視ブリッジ"""
    msg_obj = {
        "type": "DD_LIVE_PATCH",
        "chartKey": re.sub(r"[^A-Za-z0-9_\-]", "_", str(chart_key or "dd_chart_default")),
        "payload": patch_payload,
    }
    msg_json = json.dumps(msg_obj, ensure_ascii=False)
    html_bridge = f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><style>html,body{{margin:0;padding:0;background:#050811;overflow:hidden;}}</style></head><body><script>
      (function() {{
        var msg = {msg_json};
        var clkResetMsg = {{ type: 'DD_CLOCK_RESET', interval: 15 }};
        try {{
          var pDoc = window.parent.document;
          var frames = pDoc.querySelectorAll('iframe');
          for (var i = 0; i < frames.length; i++) {{
            if (frames[i].contentWindow && frames[i].contentWindow !== window) {{
              frames[i].contentWindow.postMessage(msg, '*');
              frames[i].contentWindow.postMessage(clkResetMsg, '*');
            }}
          }}
          var domUpd = (msg.payload && msg.payload.dom_updates) ? msg.payload.dom_updates : null;
          if (domUpd) {{
            Object.keys(domUpd).forEach(function(elId) {{
              var el = pDoc.getElementById(elId);
              if (!el) return;
              var spec = domUpd[elId];
              if (spec && typeof spec === 'object') {{
                if (spec.text !== undefined) {{
                  if (el.firstChild && el.firstChild.nodeType === 3) {{
                    el.firstChild.nodeValue = String(spec.text);
                  }} else {{
                    el.textContent = String(spec.text);
                  }}
                }}
                if (spec.color) el.style.color = spec.color;
                if (spec.borderColor) el.style.borderLeftColor = spec.borderColor;
                if (spec.width !== undefined) el.style.width = spec.width;
                if (spec.display !== undefined) el.style.display = spec.display;
                if (spec.className !== undefined) el.className = spec.className;
                if (spec.href !== undefined) {{
                  if (spec.href) {{
                    el.setAttribute('href', spec.href);
                    el.style.pointerEvents = 'auto';
                  }} else {{
                    el.removeAttribute('href');
                    el.style.pointerEvents = 'none';
                  }}
                }}
              }}
            }});
          }}
        }} catch (e) {{}}
      }})();
    </script></body></html>"""
    components.html(html_bridge, height=0)


def _render_echarts(
    option_dict: dict,
    height: int = 300,
    use_hud_tooltip: bool = False,
    is_jp: bool = False,
    enable_fullscreen: bool = False,
    is_dual_grid: bool = False,
    chart_key: str = "dd_chart_default",
    finnhub_key: str = "",
    live_symbol: str = "",
    is_1m_mode: bool = False,
    pos_ctx: dict = None,
    alert_ctx: dict = None,
    overlay_catalog: dict = None,
):
    opt_json = json.dumps(option_dict, ensure_ascii=False)
    safe_ck = re.sub(r"[^A-Za-z0-9_\-]", "_", str(chart_key or "dd_chart_default"))
    is_jp_js = "true" if is_jp else "false"
    fh_key_js = json.dumps(str(finnhub_key or "").strip())
    fh_sym_js = json.dumps(str(live_symbol or "").strip().upper())
    is_1m_js = "true" if is_1m_mode else "false"
    pos_ctx_js = json.dumps(pos_ctx if isinstance(pos_ctx, dict) else {"active": False}, ensure_ascii=False)
    alert_ctx_js = json.dumps(alert_ctx if isinstance(alert_ctx, dict) else {}, ensure_ascii=False)
    has_ovl_cat = isinstance(overlay_catalog, dict) and bool(overlay_catalog.get("chips"))
    ovl_cat_js = json.dumps(overlay_catalog if has_ovl_cat else {}, ensure_ascii=False)
    has_ovl_js = "true" if has_ovl_cat else "false"

    hud_js = f"""
    function applyHudTooltip(targetOpt) {{
      if (!{'true' if use_hud_tooltip else 'false'}) return;
      targetOpt.tooltip = {{
        trigger:'axis',confine:true,backgroundColor:'transparent',borderWidth:0,padding:0,extraCssText:'display:none !important;pointer-events:none !important;',
        axisPointer:{{type:'cross',lineStyle:{{color:'rgba(56,189,248,0.5)',type:'dashed',width:1}},crossStyle:{{color:'rgba(56,189,248,0.32)'}},label:{{backgroundColor:'#0b1120',borderColor:'#38bdf8',borderWidth:1,fontSize:9}}}},
        formatter:function(params){{
          var hudEl=document.getElementById('hud-line');if(!params||!params.length)return '';
          var parts=['<span style="color:#7dd3fc;font-weight:800;">'+params[0].axisValue+'</span>'];
          var sm={{'当日実測':'実測','約定待機(補完)':'補完','ライブ修正':'統合','LAB単独線':'LAB','DD単独線':'DD','朝ロック':'ロック','朝ロック(始値補正)':'ロック補正','朝ロック(無効化済)':'旧想定','VWAP':'VWAP','類似実測(Top-1)':'類似1位','上昇分岐':'▲上','横ばい分岐':'▶横','下落分岐':'▼下','9EMA':'9EMA','20EMA':'20EMA'}};
          for(var i=0;i<params.length;i++){{
            var p=params[i];
            if(p.seriesName==='1分足'&&Array.isArray(p.value)&&p.value.length>=5){{
              var o=Number(p.value[1]),c=Number(p.value[2]),l=Number(p.value[3]),h=Number(p.value[4]);
              if(!isNaN(o)){{var f=function(x){{return {is_jp_js}?Math.round(x).toLocaleString():x.toFixed(2);}};parts.push('始:<b>'+f(o)+'</b> 高:<b>'+f(h)+'</b> 安:<b>'+f(l)+'</b> 終:<b>'+f(c)+'</b>');}}
            }}else if(sm[p.seriesName]&&p.value!=null){{
              var v=Number(p.value),vs={is_jp_js}?Math.round(v).toLocaleString()+'円':'$'+v.toFixed(2);
              parts.push('<span style="color:'+p.color+';">●</span>'+sm[p.seriesName]+':<b>'+vs+'</b>');
            }}else if(p.seriesName==='疑似CVD'&&p.value!=null){{
              var cv=Number(p.value),ac=Math.abs(cv),cs=ac>=1e8?(cv/1e8).toFixed(2)+'億':(ac>=1e4?(cv/1e4).toFixed(1)+'万':Math.round(cv).toLocaleString());
              parts.push('<span style="color:#22d3ee;">●</span>CVD:<b>'+(cv>=0?'+':'')+cs+'</b>');
            }}
          }}
          if(hudEl)hudEl.innerHTML=parts.join(' ');return '';
        }}
      }};
    }}
    """

    sound_and_ws_js = f"""
    var CHART_KEY = {json.dumps(safe_ck)};
    var FH_KEY = {fh_key_js};
    var FH_SYM = {fh_sym_js};
    var IS_1M_MODE = {is_1m_js};
    var IS_JP_CHART = {is_jp_js};
    var POS_CTX = {pos_ctx_js};
    var ALERT_CTX = {alert_ctx_js};
    var HAS_WS_CONN = Boolean(FH_KEY && FH_SYM && !IS_JP_CHART);
    var SOUND_KEY = 'dd_sound_enabled';
    var latestPx = null;
    var latestTradeTs = null;
    var lastWsMinuteBucket = null;

    var soundEnabled = false;
    try {{
      soundEnabled = (sessionStorage.getItem(SOUND_KEY) === '1');
    }} catch (e) {{}}
    var audioCtx = null;
    var prevAlertPx = null;
    var prevExpDir = String((ALERT_CTX && ALERT_CTX.exp_dir) ? ALERT_CTX.exp_dir : 'NONE');
    var prevCvdState = String((ALERT_CTX && ALERT_CTX.cvd_state) ? ALERT_CTX.cvd_state : 'NEUTRAL');
    var lastAlertNewsId = '';

    function getFiredStorageKey() {{
      var mDate = String((ALERT_CTX && ALERT_CTX.market_date) ? ALERT_CTX.market_date : 'today');
      return 'dd_fired_' + CHART_KEY + '_' + mDate;
    }}
    var firedMap = {{}};
    try {{
      firedMap = JSON.parse(sessionStorage.getItem(getFiredStorageKey()) || '{{}}');
    }} catch (e) {{ firedMap = {{}}; }}

    function saveFired(id) {{
      if (!id) return;
      firedMap[id] = true;
      try {{
        sessionStorage.setItem(getFiredStorageKey(), JSON.stringify(firedMap));
      }} catch (e) {{}}
    }}

    function ensureAudioCtx() {{
      try {{
        if (!audioCtx) {{
          var AC = window.AudioContext || window.webkitAudioContext;
          if (AC) audioCtx = new AC();
        }}
        if (audioCtx && audioCtx.state === 'suspended') {{
          audioCtx.resume();
        }}
      }} catch (e) {{}}
    }}

    document.addEventListener('pointerdown', function() {{
      if (soundEnabled) ensureAudioCtx();
    }}, {{ passive: true }});

    function playBeep(freq, durMs, oscType) {{
      if (!soundEnabled) return;
      try {{
        ensureAudioCtx();
        if (!audioCtx) return;
        var osc = audioCtx.createOscillator();
        var gain = audioCtx.createGain();
        osc.type = oscType || 'sine';
        osc.frequency.setValueAtTime(freq || 880, audioCtx.currentTime);
        gain.gain.setValueAtTime(0.14, audioCtx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + (durMs || 140) / 1000.0);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start();
        osc.stop(audioCtx.currentTime + (durMs || 140) / 1000.0);
      }} catch (e) {{}}
    }}

    function speakAlert(txt, isHighPriority) {{
      if (!soundEnabled || !txt) return;
      try {{
        if ('speechSynthesis' in window) {{
          if (isHighPriority) {{
            window.speechSynthesis.cancel();
          }} else if (window.speechSynthesis.speaking || window.speechSynthesis.pending) {{
            return;
          }}
          var u = new SpeechSynthesisUtterance(txt);
          u.lang = 'ja-JP';
          u.rate = 1.15;
          window.speechSynthesis.speak(u);
        }}
      }} catch (e) {{}}
    }}

    function checkPriceAlerts(px, isInit) {{
      if (!ALERT_CTX || !px || px <= 0) return;
      var hasPos = Boolean(POS_CTX && POS_CTX.active);
      var isLong = hasPos ? (String(POS_CTX.side || 'LONG').toUpperCase() !== 'SHORT') : (ALERT_CTX.is_long !== false);

      var hr = 0, tp = 0, sl = 0;
      if (hasPos) {{
        var ep = Number(POS_CTX.entry || 0);
        sl = Number(POS_CTX.sl || 0);
        var ru = Math.max(Math.abs(ep - sl), px * 0.002);
        hr = (ep > 0) ? (ep + (isLong ? ru : -ru)) : 0;
        tp = Number(ALERT_CTX.tp || 0);
      }} else {{
        hr = 0;
        tp = 0;
        sl = 0;
      }}

      var elo = Number(ALERT_CTX.entry_lo || 0);
      var ehi = Number(ALERT_CTX.entry_hi || 0);

      // 初回ロード・音声ON直後は「通過済み水準」をサイレントで記録して鳴らさない
      if (isInit || prevAlertPx === null) {{
        if (hasPos) {{
          if (hr > 0 && ((isLong && px >= hr) || (!isLong && px <= hr))) saveFired('HALFR_' + hr.toFixed(2));
          if (tp > 0 && ((isLong && px >= tp) || (!isLong && px <= tp))) saveFired('TP_' + tp.toFixed(2));
          if (sl > 0 && ((isLong && px <= sl) || (!isLong && px >= sl))) saveFired('SL_' + sl.toFixed(2));
        }} else if (elo > 0 && ehi >= elo && px >= elo && px <= ehi) {{
          saveFired('ENTRY_' + elo.toFixed(2) + '_' + ehi.toFixed(2));
        }}
        prevAlertPx = px;
        return;
      }}

      if (!soundEnabled) {{
        prevAlertPx = px;
        return;
      }}

      if (hasPos) {{
        var hrId = 'HALFR_' + hr.toFixed(2);
        var crossedHr = isLong ? (prevAlertPx < hr && px >= hr) : (prevAlertPx > hr && px <= hr);
        if (hr > 0 && crossedHr && !firedMap[hrId]) {{
          saveFired(hrId);
          playBeep(980, 140, 'triangle');
          speakAlert('プラス1R到達、半分利確ラインです', false);
        }}

        var tpId = 'TP_' + tp.toFixed(2);
        var crossedTp = isLong ? (prevAlertPx < tp && px >= tp) : (prevAlertPx > tp && px <= tp);
        if (tp > 0 && crossedTp && !firedMap[tpId]) {{
          saveFired(tpId);
          playBeep(1175, 180, 'sine');
          speakAlert('利確目標到達', false);
        }}

        var slId = 'SL_' + sl.toFixed(2);
        var crossedSl = isLong ? (prevAlertPx > sl && px <= sl) : (prevAlertPx < sl && px >= sl);
        if (sl > 0 && crossedSl && !firedMap[slId]) {{
          saveFired(slId);
          playBeep(320, 240, 'sawtooth');
          speakAlert('損切りライン到達、撤退警戒', true);
        }}
      }} else {{
        var wasIn = (elo > 0 && ehi >= elo && prevAlertPx >= elo && prevAlertPx <= ehi);
        var isIn = (elo > 0 && ehi >= elo && px >= elo && px <= ehi);
        var entId = 'ENTRY_' + elo.toFixed(2) + '_' + ehi.toFixed(2);
        if (isIn && !wasIn && !firedMap[entId]) {{
          saveFired(entId);
          playBeep(660, 120, 'sine');
        }}
      }}

      prevAlertPx = px;
    }}

    function checkStateTransitions(nextAlertCtx) {{
      if (!nextAlertCtx) return;
      var nextExp = String(nextAlertCtx.exp_dir || 'NONE');
      var nextCvd = String(nextAlertCtx.cvd_state || 'NEUTRAL');

      if (soundEnabled && prevExpDir === 'NONE' && (nextExp === 'UP' || nextExp === 'DOWN')) {{
        var ek = 'EXP_' + nextExp;
        if (!firedMap[ek]) {{
          saveFired(ek);
          playBeep(740, 140, 'triangle');
        }}
      }}
      if (soundEnabled && prevCvdState !== nextCvd && (nextCvd === 'DISTRIBUTION' || nextCvd === 'ABSORPTION')) {{
        var ck = 'CVD_' + nextCvd;
        if (!firedMap[ck]) {{
          saveFired(ck);
          playBeep(620, 130, 'triangle');
        }}
      }}
      prevExpDir = nextExp;
      prevCvdState = nextCvd;
    }}

    function applySoundBtnVisual() {{
      var sb = document.getElementById('snd-btn');
      if (!sb) return;
      if (soundEnabled) {{
        sb.textContent = HAS_WS_CONN ? '🔊 音声ON(WS)' : '🔊 音声ON';
        sb.style.borderColor = '#10b981';
        sb.style.color = '#6ee7b7';
        sb.style.background = 'rgba(16,185,129,0.20)';
      }} else {{
        sb.textContent = '🔇 音声OFF';
        sb.style.borderColor = 'rgba(148,163,184,0.28)';
        sb.style.color = '#94a3b8';
        sb.style.background = '#111827';
      }}
    }}

    function syncInitialAlertState() {{
      var initPx = (typeof latestPx !== 'undefined' && latestPx !== null) ? latestPx : Number(ALERT_CTX && ALERT_CTX.curr_px ? ALERT_CTX.curr_px : 0);
      if (initPx > 0) {{
        checkPriceAlerts(initPx, true);
      }}
    }}

    function toggleSound() {{
      soundEnabled = !soundEnabled;
      try {{
        sessionStorage.setItem(SOUND_KEY, soundEnabled ? '1' : '0');
      }} catch (e) {{}}
      applySoundBtnVisual();
      if (soundEnabled) {{
        playBeep(880, 90, 'sine');
        syncInitialAlertState();
      }}
    }}

    (function initSoundState() {{
      if (ALERT_CTX && ALERT_CTX.news_id) {{
        lastAlertNewsId = String(ALERT_CTX.news_id);
      }}
      applySoundBtnVisual();
      syncInitialAlertState();
    }})();

    function buildPosHudSnippet(pxVal) {{
      if (!POS_CTX || !POS_CTX.active || !pxVal || pxVal <= 0) return '';
      var ep = Number(POS_CTX.entry || 0);
      var sh = Number(POS_CTX.shares || 0);
      var sl = Number(POS_CTX.sl || 0);
      var sgn = (String(POS_CTX.side || 'LONG').toUpperCase() === 'SHORT') ? -1 : 1;
      if (ep <= 0 || sh <= 0) return '';
      var pnl = (pxVal - ep) * sh * sgn;
      var ru = Math.max(Math.abs(ep - sl), pxVal * 0.002);
      var rm = ((pxVal - ep) * sgn) / ru;
      var pCol = pnl >= 0 ? '#10b981' : '#ef4444';
      var pSgn = pnl >= 0 ? '+' : '-';
      var rSgn = rm >= 0 ? '+' : '';
      var pnlTxt = IS_JP_CHART ? (Math.round(Math.abs(pnl)).toLocaleString() + '円') : ('$' + Math.abs(pnl).toFixed(2));
      return ' &nbsp;|&nbsp; <span style="color:#fde047;font-weight:800;">POS:</span> <b style="color:' + pCol + ';">' +
             pSgn + pnlTxt + ' (' + rSgn + rm.toFixed(2) + 'R)</b>';
    }}

    function fmtNowPill(pxVal) {{
      return IS_JP_CHART ? ('NOW ' + Math.round(pxVal).toLocaleString() + '円') : ('NOW $' + Number(pxVal).toFixed(2));
    }}

    function updateNowMarkLineInSeries(seriesArr, pxVal) {{
      if (!Array.isArray(seriesArr) || !pxVal || pxVal <= 0) return null;
      var out = [];
      for (var i = 0; i < seriesArr.length; i++) {{
        var s = seriesArr[i];
        if (s && s.markLine && Array.isArray(s.markLine.data)) {{
          var changed = false;
          var nextMlData = s.markLine.data.map(function(item) {{
            if (item && item.name === 'NOW_LINE') {{
              changed = true;
              var cp = Object.assign({{}}, item);
              cp.yAxis = pxVal;
              if (cp.label) {{
                cp.label = Object.assign({{}}, cp.label, {{ formatter: fmtNowPill(pxVal), position: 'insideStartTop' }});
              }}
              return cp;
            }}
            return item;
          }});
          if (changed) {{
            out.push({{ id: s.id || s.name, name: s.name, type: s.type, markLine: {{ data: nextMlData }} }});
          }}
        }}
      }}
      return out;
    }}

    function syncCatalogWithPatch(seriesMap, endLabelMap, lineStyleMap, pxNow) {{
      if (!HAS_OVL || !OVL_CAT) return;
      OVL_CAT.curr_px = pxNow > 0 ? pxNow : OVL_CAT.curr_px;
      function patchSeriesList(arr) {{
        if (!Array.isArray(arr)) return;
        for (var i = 0; i < arr.length; i++) {{
          var s = arr[i];
          if (!s) continue;
          var sn = s.name;
          if (seriesMap && Object.prototype.hasOwnProperty.call(seriesMap, sn)) {{
            var nd = seriesMap[sn];
            if (HAS_WS_CONN && latestPx !== null && latestPx > 0 && Array.isArray(nd)) {{
              var wsPxSafe = Number(latestPx.toFixed(2));
              if (!IS_1M_MODE && sn === '当日実測') {{
                nd = nd.slice();
                for (var j = nd.length - 1; j >= 0; j--) {{
                  if (nd[j] !== null && nd[j] !== undefined) {{ nd[j] = wsPxSafe; break; }}
                }}
              }} else if (IS_1M_MODE && sn === '1分足') {{
                var k1m = nd.length - 11;
                if (k1m >= 0 && Array.isArray(nd[k1m]) && nd[k1m][0] !== '-') {{
                  nd = nd.slice();
                  var b1m = nd[k1m].slice();
                  b1m[1] = wsPxSafe;
                  var lo1m = Number(b1m[2]), hi1m = Number(b1m[3]);
                  if (!isNaN(lo1m)) b1m[2] = Number(Math.min(lo1m, wsPxSafe).toFixed(2));
                  if (!isNaN(hi1m)) b1m[3] = Number(Math.max(hi1m, wsPxSafe).toFixed(2));
                  nd[k1m] = b1m;
                }}
              }}
            }}
            s.data = nd;
          }}
          if (endLabelMap && Object.prototype.hasOwnProperty.call(endLabelMap, sn)) {{
            var elSpec = endLabelMap[sn];
            s.endLabel = (typeof elSpec === 'object' && elSpec !== null) ? Object.assign({{}}, s.endLabel || {{}}, elSpec) : Object.assign({{}}, s.endLabel || {{}}, {{ formatter: elSpec }});
          }}
          if (lineStyleMap && Object.prototype.hasOwnProperty.call(lineStyleMap, sn) && typeof lineStyleMap[sn] === 'object') {{
            s.lineStyle = Object.assign({{}}, s.lineStyle || {{}}, lineStyleMap[sn]);
          }}
        }}
      }}
      if (OVL_CAT.base) {{
        patchSeriesList(OVL_CAT.base.series);
        if (pxNow > 0 && Array.isArray(OVL_CAT.base.markLines)) {{
          for (var m = 0; m < OVL_CAT.base.markLines.length; m++) {{
            var ml = OVL_CAT.base.markLines[m];
            if (ml && ml.name === 'NOW_LINE') {{
              ml.yAxis = pxNow;
              if (ml.label) {{
                ml.label.formatter = fmtNowPill(pxNow);
                ml.label.position = 'insideStartTop';
              }}
            }}
          }}
        }}
      }}
      if (OVL_CAT.layers) {{
        Object.keys(OVL_CAT.layers).forEach(function(lid) {{
          if (OVL_CAT.layers[lid] && Array.isArray(OVL_CAT.layers[lid].series)) {{
            patchSeriesList(OVL_CAT.layers[lid].series);
          }}
        }});
      }}
    }}

    window.addEventListener('message', function(ev) {{
      try {{
        var d = ev.data;
        if (!d || d.type !== 'DD_LIVE_PATCH' || d.chartKey !== CHART_KEY) return;
        lastWsMinuteBucket = null;
        var p = d.payload || {{}};
        if (p.pos_ctx) POS_CTX = p.pos_ctx;
        if (p.alert_ctx) {{
          checkStateTransitions(p.alert_ctx);
          ALERT_CTX = p.alert_ctx;
          var nid = String(ALERT_CTX.news_id || '');
          if (nid && nid !== lastAlertNewsId) {{
            lastAlertNewsId = nid;
            if (soundEnabled) {{
              var ndir = String(ALERT_CTX.news_dir || '');
              var nkw = String(ALERT_CTX.news_kw || '重要ニュース');
              playBeep(ndir === 'NEG' ? 380 : 1040, 180, 'triangle');
              speakAlert('速報材料、' + nkw, false);
            }}
          }}
        }}

        var pxNow = (HAS_WS_CONN && latestPx !== null && latestPx > 0) ? Number(latestPx.toFixed(2)) : Number(p.curr_px || 0);
        if (pxNow > 0) {{
          checkPriceAlerts(pxNow, false);
          var hudEl = document.getElementById('hud-line');
          if (hudEl && !isUserHovering) {{
            var pxStr = IS_JP_CHART ? (Math.round(pxNow).toLocaleString() + '円') : ('$' + pxNow.toFixed(2));
            var chgStr = (typeof p.chg_pct === 'number') ? (' (' + (p.chg_pct >= 0 ? '+' : '') + p.chg_pct.toFixed(2) + '%)') : '';
            var cCol = (typeof p.chg_pct === 'number' && p.chg_pct >= 0) ? '#10b981' : '#ef4444';
            hudEl.innerHTML = '<span style="color:#38bdf8;font-weight:800;">● SYNC</span> ' +
                              '<b style="color:' + cCol + ';font-size:10.5px;">' + pxStr + chgStr + '</b>' +
                              buildPosHudSnippet(pxNow);
          }}
        }}

        var seriesMap = p.series_map || {{}};
        var endLabelMap = p.end_labels || {{}};
        var lineStyleMap = p.line_styles || {{}};
        syncCatalogWithPatch(seriesMap, endLabelMap, lineStyleMap, pxNow);

        if (!chart) return;
        var curOpt = chart.getOption();
        if (!curOpt || !Array.isArray(curOpt.series)) return;

        var patchMap = {{}};
        function mergePatchObj(sObj, extra) {{
          var key = String(sObj.id || sObj.name);
          if (!patchMap[key]) {{
            patchMap[key] = {{ id: key, name: sObj.name, type: sObj.type }};
          }}
          Object.assign(patchMap[key], extra);
        }}

        for (var i = 0; i < curOpt.series.length; i++) {{
          var s = curOpt.series[i];
          var sName = s.name;
          var hasDataUpd = Object.prototype.hasOwnProperty.call(seriesMap, sName);
          var hasElUpd = Object.prototype.hasOwnProperty.call(endLabelMap, sName);
          var hasLsUpd = Object.prototype.hasOwnProperty.call(lineStyleMap, sName);
          if (hasDataUpd || hasElUpd || hasLsUpd) {{
            var extraObj = {{}};
            if (hasDataUpd) {{
              var nextData = seriesMap[sName];
              if (HAS_WS_CONN && latestPx !== null && latestPx > 0 && Array.isArray(nextData)) {{
                var wsPxSafe = Number(latestPx.toFixed(2));
                if (!IS_1M_MODE && sName === '当日実測') {{
                  nextData = nextData.slice();
                  for (var j = nextData.length - 1; j >= 0; j--) {{
                    if (nextData[j] !== null && nextData[j] !== undefined) {{
                      nextData[j] = wsPxSafe;
                      break;
                    }}
                  }}
                }} else if (IS_1M_MODE && sName === '1分足') {{
                  var k1m = nextData.length - 11;
                  if (k1m >= 0 && Array.isArray(nextData[k1m]) && nextData[k1m][0] !== '-') {{
                    nextData = nextData.slice();
                    var b1m = nextData[k1m].slice();
                    b1m[1] = wsPxSafe;
                    var lo1m = Number(b1m[2]);
                    var hi1m = Number(b1m[3]);
                    if (!isNaN(lo1m)) b1m[2] = Number(Math.min(lo1m, wsPxSafe).toFixed(2));
                    if (!isNaN(hi1m)) b1m[3] = Number(Math.max(hi1m, wsPxSafe).toFixed(2));
                    nextData[k1m] = b1m;
                  }}
                }}
              }}
              extraObj.data = nextData;
            }}
            if (hasElUpd) {{
              var elSpec = endLabelMap[sName];
              extraObj.endLabel = (typeof elSpec === 'object' && elSpec !== null) ? elSpec : {{ formatter: elSpec }};
            }}
            if (hasLsUpd && typeof lineStyleMap[sName] === 'object') {{
              extraObj.lineStyle = lineStyleMap[sName];
            }}
            mergePatchObj(s, extraObj);
          }}
        }}

        if (pxNow > 0) {{
          var mlPatches = updateNowMarkLineInSeries(curOpt.series, pxNow);
          if (mlPatches && mlPatches.length > 0) {{
            for (var mIdx = 0; mIdx < mlPatches.length; mIdx++) {{
              var mp = mlPatches[mIdx];
              var mpKey = String(mp.id || mp.name);
              if (patchMap[mpKey]) {{
                patchMap[mpKey].markLine = mp.markLine;
              }} else {{
                patchMap[mpKey] = mp;
              }}
            }}
          }}
        }}

        var patchSeries = Object.keys(patchMap).map(function(k) {{ return patchMap[k]; }});
        var optPatch = {{}};
        if (patchSeries.length > 0) optPatch.series = patchSeries;
        if (Array.isArray(p.x_times) && p.x_times.length > 0 && Array.isArray(curOpt.xAxis)) {{
          optPatch.xAxis = [{{ data: p.x_times }}, {{ data: p.x_times }}];
          if (Array.isArray(baseOpt.xAxis)) {{
            baseOpt.xAxis[0].data = p.x_times;
            if (baseOpt.xAxis[1]) baseOpt.xAxis[1].data = p.x_times;
          }}
        }}
        if (Object.keys(optPatch).length > 0) {{
          chart.setOption(optPatch, {{ notMerge: false, lazyUpdate: true }});
        }}
      }} catch (err) {{}}
    }});

    var ws = null;
    var connectFinnhubWS = null;
    if (HAS_WS_CONN) {{
      var prevTickPx = null;
      var dirty = false;
      var wsHadError = false;

      function setWsStatusBadge(htmlStr, borderCol) {{
        var wsEl = document.getElementById('ws-live-badge');
        if (wsEl) {{
          wsEl.style.display = 'inline-flex';
          if (borderCol) wsEl.style.borderColor = borderCol;
          wsEl.innerHTML = htmlStr;
        }}
      }}

      setWsStatusBadge('<span style="color:#38bdf8;font-weight:800;">WS接続中</span>', 'rgba(56,189,248,0.35)');

      connectFinnhubWS = function() {{
        wsHadError = false;
        try {{
          if (ws) {{
            ws.onclose = null;
            try {{ ws.close(); }} catch (e) {{}}
          }}
          ws = new WebSocket('wss://ws.finnhub.io?token=' + encodeURIComponent(FH_KEY));
        }} catch (err) {{
          setWsStatusBadge('<span style="color:#ef4444;font-weight:800;">WSエラー</span>', 'rgba(239,68,68,0.40)');
          setTimeout(connectFinnhubWS, 4000);
          return;
        }}

        ws.onopen = function() {{
          setWsStatusBadge('<span style="color:#10b981;font-weight:800;">● WS</span>&nbsp;<span style="color:#94a3b8;">' + FH_SYM + '</span>', 'rgba(16,185,129,0.35)');
          try {{
            ws.send(JSON.stringify({{ type: 'subscribe', symbol: FH_SYM }}));
          }} catch (e) {{}}
        }};

        ws.onmessage = function(evt) {{
          try {{
            var msg = JSON.parse(evt.data);
            if (msg && msg.type === 'error') {{
              wsHadError = true;
              setWsStatusBadge('<span style="color:#ef4444;font-weight:800;">WS制限</span>', 'rgba(239,68,68,0.40)');
              return;
            }}
            if (msg && msg.type === 'trade' && Array.isArray(msg.data) && msg.data.length > 0) {{
              var lastTr = msg.data[msg.data.length - 1];
              var px = Number(lastTr.p);
              if (!isNaN(px) && px > 0) {{
                if (latestPx !== null) prevTickPx = latestPx;
                latestPx = px;
                latestTradeTs = Number(lastTr.t || Date.now());
                dirty = true;
              }}
            }}
          }} catch (e) {{}}
        }};

        ws.onerror = function() {{
          wsHadError = true;
          setWsStatusBadge('<span style="color:#ef4444;font-weight:800;">WSエラー</span>', 'rgba(239,68,68,0.40)');
        }};

        ws.onclose = function() {{
          if (!wsHadError) {{
            setWsStatusBadge('<span style="color:#f59e0b;font-weight:800;">再接続中</span>', 'rgba(245,158,11,0.40)');
          }}
          setTimeout(connectFinnhubWS, 3000);
        }};
      }};

      setInterval(function() {{
        if (!dirty || latestPx === null) return;
        dirty = false;

        var pxRounded = Number(latestPx.toFixed(2));
        checkPriceAlerts(pxRounded, false);

        var tickCol = '#38bdf8';
        var tickArrow = '';
        if (prevTickPx !== null) {{
          if (pxRounded > prevTickPx) {{
            tickCol = '#10b981';
            tickArrow = '▲';
          }} else if (pxRounded < prevTickPx) {{
            tickCol = '#ef4444';
            tickArrow = '▼';
          }}
        }}

        setWsStatusBadge(
          '<span style="color:#10b981;font-weight:800;">● WS</span>&nbsp;' +
          '<b style="color:' + tickCol + ';font-size:10px;">$' + pxRounded.toFixed(2) + tickArrow + '</b>',
          'rgba(16,185,129,0.35)'
        );

        var hudEl = document.getElementById('hud-line');
        if (hudEl && !isUserHovering) {{
          hudEl.innerHTML = '<span style="color:#10b981;font-weight:800;">● LIVE</span> ' +
                            '<span style="color:#7dd3fc;font-weight:800;">' + FH_SYM + '</span>: ' +
                            '<b style="color:' + tickCol + ';font-size:10.5px;">$' + pxRounded.toFixed(2) + ' ' + tickArrow + '</b>' +
                            buildPosHudSnippet(pxRounded);
        }}

        if (!chart) return;
        var curOpt = chart.getOption();
        if (!curOpt || !Array.isArray(curOpt.series)) return;

        var curMinBucket = Math.floor(Number(latestTradeTs || Date.now()) / 60000);
        var skip1mBarOverwrite = false;
        if (IS_1M_MODE) {{
          if (lastWsMinuteBucket !== null && curMinBucket > lastWsMinuteBucket) {{
            skip1mBarOverwrite = true;
          }} else if (lastWsMinuteBucket === null) {{
            lastWsMinuteBucket = curMinBucket;
          }}
        }}

        var wsPatchMap = {{}};
        function mergeWsPatch(sObj, extra) {{
          var key = String(sObj.id || sObj.name);
          if (!wsPatchMap[key]) {{
            wsPatchMap[key] = {{ id: key, name: sObj.name, type: sObj.type }};
          }}
          Object.assign(wsPatchMap[key], extra);
        }}

        for (var i = 0; i < curOpt.series.length; i++) {{
          var s = curOpt.series[i];
          if (!IS_1M_MODE && s.name === '当日実測' && Array.isArray(s.data)) {{
            var idx = -1;
            for (var j = s.data.length - 1; j >= 0; j--) {{
              if (s.data[j] !== null && s.data[j] !== undefined) {{
                idx = j;
                break;
              }}
            }}
            if (idx >= 0) {{
              s.data[idx] = pxRounded;
              mergeWsPatch(s, {{ data: s.data }});
            }}
          }} else if (!IS_1M_MODE && s.name === '重要点' && Array.isArray(s.data)) {{
            var changedPt = false;
            for (var pIdx = 0; pIdx < s.data.length; pIdx++) {{
              var pt = s.data[pIdx];
              if (pt && pt.name === 'NOW' && Array.isArray(pt.value) && pt.value.length >= 2) {{
                pt.value[1] = pxRounded;
                changedPt = true;
              }}
            }}
            if (changedPt) {{
              mergeWsPatch(s, {{ data: s.data }});
            }}
          }} else if (IS_1M_MODE && !skip1mBarOverwrite && s.name === '1分足' && Array.isArray(s.data)) {{
            var k = s.data.length - 11;
            if (k >= 0 && Array.isArray(s.data[k]) && s.data[k][0] !== '-') {{
              var bar = s.data[k];
              bar[1] = pxRounded;
              var curLo = Number(bar[2]);
              var curHi = Number(bar[3]);
              if (!isNaN(curLo)) bar[2] = Number(Math.min(curLo, pxRounded).toFixed(2));
              if (!isNaN(curHi)) bar[3] = Number(Math.max(curHi, pxRounded).toFixed(2));
              mergeWsPatch(s, {{ data: s.data }});
            }}
          }}
        }}

        var mlWsPatches = updateNowMarkLineInSeries(curOpt.series, pxRounded);
        if (mlWsPatches && mlWsPatches.length > 0) {{
          for (var mw = 0; mw < mlWsPatches.length; mw++) {{
            var mpw = mlWsPatches[mw];
            var mpwKey = String(mpw.id || mpw.name);
            if (wsPatchMap[mpwKey]) {{
              wsPatchMap[mpwKey].markLine = mpw.markLine;
            }} else {{
              wsPatchMap[mpwKey] = mpw;
            }}
          }}
        }}

        var updatedSeries = Object.keys(wsPatchMap).map(function(k) {{ return wsPatchMap[k]; }});
        if (updatedSeries.length > 0) {{
          chart.setOption({{ series: updatedSeries }}, {{ notMerge: false, lazyUpdate: true }});
        }}
      }}, 250);

      connectFinnhubWS();
      window.addEventListener('beforeunload', function() {{
        if (ws) {{
          ws.onclose = null;
          try {{ ws.close(); }} catch (e) {{}}
        }}
      }});
    }}
    """

    top_bar = (
        '<div id="top-bar">'
        '<div id="ws-live-badge" style="display:none;align-items:center;background:#111827;border:1px solid rgba(56,189,248,.35);border-radius:4px;padding:1px 5px;font-family:\'JetBrains Mono\',monospace;font-variant-numeric:tabular-nums;font-size:9px;flex-shrink:0;"></div>'
        '<div id="hud-line">👆 タップ / ホバーで精密数値表示</div>'
        '<div id="ctrl-bar">'
        '<button id="snd-btn" onclick="toggleSound()" title="価格到達・ブレイク音声アラート切替">🔇 音声OFF</button>'
        '<button id="rst-btn" onclick="resetZoom()" title="拡大ズームを初期状態へリセット">↺</button>'
        '<button id="fs-btn" onclick="toggleFS()" title="スマホ横向きフル大画面">⛶ 横拡大</button></div></div>'
    ) if (enable_fullscreen or use_hud_tooltip) else ""

    ovl_bar = '<div id="ovl-chip-bar"></div>' if has_ovl_cat else ""
    extra_h = (30 if has_ovl_cat else 0) + 2

    html_code = f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
    <script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>
    <style>html,body{{width:100%;height:100%;margin:0;padding:0;background:#050811;overflow:hidden;}}#wrap{{display:flex;flex-direction:column;width:100%;height:100%;background:#050811;overflow:hidden;}}#wrap.force-landscape{{position:fixed!important;top:0!important;left:100vw!important;transform:rotate(90deg)!important;transform-origin:top left!important;z-index:999999!important;}}#top-bar{{height:26px;min-height:26px;max-height:26px;background:#0b1120;border-bottom:1px solid rgba(148,163,184,.10);display:flex;align-items:center;justify-content:space-between;gap:5px;padding:0 6px;box-sizing:border-box;flex-shrink:0;}}#hud-line{{flex:1;min-width:0;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;font-size:9.5px;color:#94a3b8;white-space:nowrap;overflow-x:auto;scrollbar-width:none;}}#hud-line::-webkit-scrollbar{{display:none;}}#hud-line b{{color:#f8fafc;}}#ctrl-bar{{display:inline-flex;align-items:center;gap:4px;flex-shrink:0;}}#snd-btn,#rst-btn,#fs-btn{{background:#111827;color:#7dd3fc;border:1px solid rgba(56,189,248,.32);border-radius:4px;padding:1.5px 6px;font-size:9px;font-weight:700;cursor:pointer;font-family:'JetBrains Mono',sans-serif;line-height:1.2;}}#snd-btn{{border-color:rgba(148,163,184,.28);color:#94a3b8;}}#rst-btn{{padding:1.5px 5px;color:#cbd5e1;}}#rst-btn:active,#fs-btn:active{{background:rgba(56,189,248,.22);}}#ovl-chip-bar{{height:28px;min-height:28px;max-height:28px;background:#050811;border-bottom:1px solid rgba(148,163,184,.08);display:flex;align-items:center;gap:4px;padding:2px 4px;box-sizing:border-box;overflow-x:auto;scrollbar-width:none;flex-shrink:0;}}#ovl-chip-bar::-webkit-scrollbar{{display:none;}}.ovl-chip{{flex-shrink:0;height:22px;padding:0 7px;border-radius:5px;font-family:'JetBrains Mono',sans-serif;font-size:9px;font-weight:700;background:#0b1120;color:#94a3b8;border:1px solid rgba(148,163,184,.16);cursor:pointer;white-space:nowrap;line-height:1;display:inline-flex;align-items:center;user-select:none;-webkit-tap-highlight-color:transparent;}}.ovl-chip.on{{background:rgba(56,189,248,.18);border-color:rgba(56,189,248,.55);color:#7dd3fc;font-weight:800;}}.ovl-chip.empty{{opacity:0.55;}}.ovl-chip:active{{transform:scale(0.97);}}#c{{flex:1;min-height:0;width:100%;background:#050811;}}</style>
    </head><body><div id="wrap">{top_bar}{ovl_bar}<div id="c"></div></div><script>
      var STORAGE_KEY='dd_dz_'+{json.dumps(safe_ck)},IS_DUAL={'true' if is_dual_grid else 'false'},ENABLE_FS={'true' if enable_fullscreen else 'false'},USE_HUD={'true' if use_hud_tooltip else 'false'};
      var HAS_OVL={has_ovl_js},OVL_CAT={ovl_cat_js};
      var isUserHovering=false;
      var osOrientationLocked=false;
      var wakeLockSentinel=null;
      var fsVerifyTimer=null;
      var el=document.getElementById('c'),wrap=document.getElementById('wrap'),btn=document.getElementById('fs-btn'),ovlBarEl=document.getElementById('ovl-chip-bar');
      var baseOpt={opt_json};
      if(baseOpt.legend && baseOpt.legend.show !== false){{Object.assign(baseOpt.legend,{{type:'scroll',top:2,left:6,right:8,pageIconColor:'#7dd3fc',pageIconInactiveColor:'#475569',pageTextStyle:{{color:'#94a3b8',fontSize:9}}}});}}
      if(IS_DUAL&&Array.isArray(baseOpt.yAxis)&&baseOpt.yAxis.length>=3){{baseOpt.yAxis[2].axisLabel=Object.assign({{}},baseOpt.yAxis[2].axisLabel||{{}},{{formatter:function(v){{var n=Number(v);if(isNaN(n))return v;var a=Math.abs(n),s=n<0?'-':'';return a>=1e8?s+(a/1e8).toFixed(1)+'億':(a>=1e4?s+Math.round(a/1e4)+'万':Math.round(n).toString());}}}});}}
      {hud_js}
      applyHudTooltip(baseOpt);
      var origGridNormal=baseOpt.grid?JSON.parse(JSON.stringify(baseOpt.grid)):null;

      var activeLayers={{}};
      var OVL_STATE_KEY='dd_ovl_'+{json.dumps(safe_ck)};
      if(HAS_OVL && Array.isArray(OVL_CAT.chips)){{
        var savedOvl=null;
        try{{
          var rawOvl=sessionStorage.getItem(OVL_STATE_KEY);
          if(rawOvl){{
            var pOvl=JSON.parse(rawOvl);
            if(pOvl && pOvl.sig===OVL_CAT.cfg_sig && pOvl.state) savedOvl=pOvl.state;
          }}
        }}catch(e){{}}
        for(var ci=0;ci<OVL_CAT.chips.length;ci++){{
          var ch=OVL_CAT.chips[ci];
          activeLayers[ch.id]=(savedOvl && Object.prototype.hasOwnProperty.call(savedOvl,ch.id)) ? Boolean(savedOvl[ch.id]) : Boolean(ch.default_on);
        }}
      }}

      function saveOvlState(){{
        if(!HAS_OVL)return;
        try{{
          sessionStorage.setItem(OVL_STATE_KEY,JSON.stringify({{sig:OVL_CAT.cfg_sig||'',state:activeLayers}}));
        }}catch(e){{}}
      }}

      function declutterMarkLinesJS(mlList, currPx){{
        if(!Array.isArray(mlList) || mlList.length===0) return [];
        var horiz=[], others=[];
        function getPrio(t){{
          if(t.indexOf('NOW ')===0) return 120;
          if(t.indexOf('MY ENTRY')===0 || t.indexOf('MY SL')===0) return 110;
          if(t.indexOf('TP ')===0 || t.indexOf('SL ')===0) return 100;
          if(t.indexOf('+1.0R')>=0) return 95;
          if(t.indexOf('OB支持')>=0 || t.indexOf('窓埋目標')>=0) return 90;
          if(t.indexOf('節目')>=0) return 85;
          if(t.indexOf('PDH')>=0 || t.indexOf('PDL')>=0 || t.indexOf('HOD')>=0 || t.indexOf('LOD')>=0) return 80;
          return t.indexOf('ORB')>=0 ? 70 : 60;
        }}
        for(var i=0;i<mlList.length;i++){{
          var it=mlList[i];
          if(it && typeof it==='object' && it.yAxis!==undefined && it.yAxis!==null){{
            var yv=Number(it.yAxis);
            if(!isNaN(yv) && isFinite(yv) && yv>0){{
              var cp=JSON.parse(JSON.stringify(it));
              var lbl=cp.label || {{}};
              var ts=String(lbl.formatter||'').trim();
              horiz.push({{y:yv, pr:getPrio(ts), obj:cp}});
              continue;
            }}
          }}
          others.push(it);
        }}
        if(horiz.length===0) return others;
        horiz.sort(function(a,b){{return a.y - b.y;}});
        var sumY=0;
        for(var k=0;k<horiz.length;k++) sumY+=horiz[k].y;
        var refBase=Math.max((currPx && currPx>0) ? currPx : (sumY/horiz.length), 1e-4);
        var merged=[];
        for(var m=0;m<horiz.length;m++){{
          var cur=horiz[m];
          if(merged.length>0 && Math.abs(cur.y - merged[merged.length-1].y)/refBase*100.0 < 0.75){{
            var prev=merged[merged.length-1];
            var lp=prev.obj.label || {{}};
            var lc=cur.obj.label || {{}};
            var tp=String(lp.formatter||'').trim();
            var tc=String(lc.formatter||'').trim();
            if(tc.indexOf('NOW ')===0){{
              merged[merged.length-1]=cur;
              continue;
            }}
            if(tc && tp.indexOf(tc)<0 && tp.indexOf('NOW ')!==0){{
              lp.formatter = tp ? (tp + ' / ' + tc.split(' ')[0]) : tc;
              prev.obj.label = lp;
            }}
            if(cur.pr > prev.pr){{
              merged[merged.length-1]={{y:prev.y, pr:cur.pr, obj:prev.obj}};
            }}
            continue;
          }}
          merged.push(cur);
        }}
        var clusters=[];
        for(var c=0;c<merged.length;c++){{
          if(clusters.length===0 || Math.abs(merged[c].y - clusters[clusters.length-1][clusters[clusters.length-1].length-1].y)/refBase*100.0 >= 1.65){{
            clusters.push([merged[c]]);
          }}else{{
            clusters[clusters.length-1].push(merged[c]);
          }}
        }}
        var posCycle=['insideEndTop','insideEndBottom'];
        var outH=[];
        for(var g=0;g<clusters.length;g++){{
          var cl=clusters[g];
          var keep={{}};
          if(cl.length>=3){{
            var idxs=cl.map(function(_,idx){{return idx;}}).sort(function(a,b){{return (cl[b].pr - cl[a].pr) || (a - b);}});
            keep[idxs[0]]=true; keep[idxs[1]]=true;
          }}else{{
            for(var q=0;q<cl.length;q++) keep[q]=true;
          }}
          var vc=0;
          for(var q2=0;q2<cl.length;q2++){{
            var obj=cl[q2].obj;
            var lbl2=obj.label || {{}};
            var ts2=String(lbl2.formatter||'').trim();
            lbl2.show=Boolean(keep[q2]);
            if(keep[q2]){{
              if(ts2.indexOf('NOW ')===0){{
                lbl2.position='insideStartTop';
              }}else{{
                lbl2.position=posCycle[vc % 2];
                vc++;
              }}
            }}
            obj.label=lbl2;
            outH.push(obj);
          }}
        }}
        return others.concat(outH);
      }}

      function getCurZoomRange(){{try{{if(chart){{var d0=chart.getOption().dataZoom[0];return {{start:d0.start||0,end:d0.end||100}};}}}}catch(e){{}}return {{start:0,end:100}};}}

      function composeChartOption(isFS, forceFullRange){{
        var zr = forceFullRange ? {{start:0, end:100}} : getCurZoomRange();
        var xt = IS_DUAL ? [0,1] : 0;
        var gridCfg = origGridNormal ? JSON.parse(JSON.stringify(origGridNormal)) : null;
        if(isFS){{
          if(IS_DUAL && Array.isArray(origGridNormal) && origGridNormal.length>=2){{
            gridCfg=[{{top:14,height:'58%',left:6,right:origGridNormal[0].right,containLabel:false}},{{top:'75%',height:'14%',left:6,right:origGridNormal[1].right,containLabel:false}}];
          }}else if(origGridNormal && !Array.isArray(origGridNormal)){{
            gridCfg=Object.assign({{}},origGridNormal,{{bottom:44,top:24}});
          }}
        }}
        var dzCfg = baseOpt.dataZoom ? [
          {{type:'inside',xAxisIndex:xt,filterMode:'none',throttle:16,start:zr.start,end:zr.end}},
          {{type:'slider',show:Boolean(isFS),xAxisIndex:xt,filterMode:'none',throttle:16,height:IS_DUAL?16:18,bottom:isFS?4:(IS_DUAL?5:6),borderColor:'rgba(56,189,248,0.35)',fillerColor:'rgba(56,189,248,0.18)',textStyle:{{color:'#94a3b8',fontSize:9}},start:zr.start,end:zr.end}}
        ] : undefined;

        if(!HAS_OVL || !OVL_CAT || !OVL_CAT.base){{
          var fallbackOpt=JSON.parse(JSON.stringify(baseOpt));
          fallbackOpt.animation=false;
          fallbackOpt.animationDuration=0;
          fallbackOpt.animationDurationUpdate=0;
          applyHudTooltip(fallbackOpt);
          if(gridCfg) fallbackOpt.grid=gridCfg;
          if(dzCfg) fallbackOpt.dataZoom=dzCfg;
          return fallbackOpt;
        }}

        var sList = JSON.parse(JSON.stringify(OVL_CAT.base.series || []));
        var mlAll = JSON.parse(JSON.stringify(OVL_CAT.base.markLines || []));
        var maAll = JSON.parse(JSON.stringify(OVL_CAT.base.markAreas || []));
        var heatAll = [];
        var occSlots = {{}};

        if(activeLayers['dip_peak'] && Array.isArray(OVL_CAT.dip_peak_slots)){{
          for(var os=0;os<OVL_CAT.dip_peak_slots.length;os++){{
            occSlots[OVL_CAT.dip_peak_slots[os]]=true;
          }}
        }}

        if(Array.isArray(OVL_CAT.chips) && OVL_CAT.layers){{
          for(var i=0;i<OVL_CAT.chips.length;i++){{
            var cid=OVL_CAT.chips[i].id;
            if(!activeLayers[cid]) continue;
            var lay=OVL_CAT.layers[cid];
            if(!lay) continue;
            if(Array.isArray(lay.series) && lay.series.length>0){{
              sList = sList.concat(JSON.parse(JSON.stringify(lay.series)));
            }}
            if(Array.isArray(lay.markLines) && lay.markLines.length>0){{
              mlAll = mlAll.concat(JSON.parse(JSON.stringify(lay.markLines)));
            }}
            if(Array.isArray(lay.markAreas) && lay.markAreas.length>0){{
              maAll = maAll.concat(JSON.parse(JSON.stringify(lay.markAreas)));
            }}
            if(Array.isArray(lay.heatAreas) && lay.heatAreas.length>0){{
              var hCopy=JSON.parse(JSON.stringify(lay.heatAreas));
              if(cid==='hvol'){{
                for(var hi=0;hi<hCopy.length;hi++){{
                  var pair=hCopy[hi];
                  if(Array.isArray(pair) && pair.length>=2 && pair[0] && pair[1]){{
                    var sSlot=String(pair[0].xAxis||'');
                    var eSlot=String(pair[1].xAxis||'');
                    if((occSlots[sSlot] || occSlots[eSlot]) && pair[0].label){{
                      pair[0].label.show=false;
                    }}
                  }}
                }}
              }}
              heatAll = heatAll.concat(hCopy);
            }}
          }}
        }}

        var cleanMl = declutterMarkLinesJS(mlAll, Number(OVL_CAT.curr_px || 0));
        var markHostName = OVL_CAT.mark_host_series || 'ライブ修正';
        var attached = false;
        for(var sIdx=0;sIdx<sList.length;sIdx++){{
          if(sList[sIdx] && sList[sIdx].name===markHostName){{
            sList[sIdx].markLine = cleanMl.length>0 ? {{symbol:['none','none'],data:cleanMl}} : {{}};
            sList[sIdx].markArea = maAll.length>0 ? {{silent:true,data:maAll}} : {{}};
            attached = true;
            break;
          }}
        }}
        if(!attached && sList.length>0){{
          sList[0].markLine = cleanMl.length>0 ? {{symbol:['none','none'],data:cleanMl}} : {{}};
          sList[0].markArea = maAll.length>0 ? {{silent:true,data:maAll}} : {{}};
        }}

        var volHostName = OVL_CAT.vol_host_series || '平均出来高';
        for(var vIdx=0;vIdx<sList.length;vIdx++){{
          if(sList[vIdx] && sList[vIdx].name===volHostName){{
            sList[vIdx].markArea = heatAll.length>0 ? {{silent:true,data:heatAll}} : {{}};
            break;
          }}
        }}

        var outOpt = {{
          backgroundColor: baseOpt.backgroundColor || '#050811',
          animation: false,
          animationDuration: 0,
          animationDurationUpdate: 0,
          legend: baseOpt.legend ? JSON.parse(JSON.stringify(baseOpt.legend)) : {{show:false}},
          axisPointer: baseOpt.axisPointer ? JSON.parse(JSON.stringify(baseOpt.axisPointer)) : undefined,
          grid: gridCfg,
          dataZoom: dzCfg,
          xAxis: JSON.parse(JSON.stringify(baseOpt.xAxis)),
          yAxis: JSON.parse(JSON.stringify(baseOpt.yAxis)),
          series: sList
        }};
        applyHudTooltip(outOpt);
        return outOpt;
      }}

      function renderOvlChipBar(){{
        if(!HAS_OVL || !ovlBarEl || !Array.isArray(OVL_CAT.chips)) return;
        ovlBarEl.innerHTML='';
        for(var i=0;i<OVL_CAT.chips.length;i++){{
          (function(chip){{
            var b=document.createElement('button');
            b.type='button';
            var isOn=Boolean(activeLayers[chip.id]);
            b.className='ovl-chip' + (isOn ? ' on' : '') + (chip.has_data ? '' : ' empty');
            b.textContent=(isOn ? '✓ ' : '') + chip.label;
            if(!chip.has_data){{
              b.title='場中データ確定後または該当条件成立時に描画されます';
            }}
            b.onclick=function(){{
              activeLayers[chip.id]=!activeLayers[chip.id];
              saveOvlState();
              renderOvlChipBar();
              if(chart){{
                var isFS=isNativeFullscreen()||(wrap&&wrap.classList.contains('is-fs'));
                var nextOpt=composeChartOption(isFS, false);
                chart.setOption(nextOpt, {{notMerge:true, lazyUpdate:false}});
              }}
            }};
            ovlBarEl.appendChild(b);
          }})(OVL_CAT.chips[i]);
        }}
      }}

      function attachChartEvents(inst){{
        if(!inst)return;
        if(USE_HUD){{
          inst.getZr().on('mousemove',function(){{isUserHovering=true;}});
          inst.getZr().on('globalout',function(){{isUserHovering=false;var h=document.getElementById('hud-line');if(h)h.innerHTML='👆 タップ / ホバーで精密数値表示';}});
        }}
        inst.on('datazoom',function(){{
          try{{
            var d0=inst.getOption().dataZoom[0];
            if(typeof d0.start==='number'&&typeof d0.end==='number')sessionStorage.setItem(STORAGE_KEY,JSON.stringify({{start:d0.start,end:d0.end}}));
          }}catch(e){{}}
        }});
      }}

      var chart=null;
      var savedZoom=null;try{{var rz=sessionStorage.getItem(STORAGE_KEY);if(rz){{var pz=JSON.parse(rz);if(pz&&typeof pz.start==='number'&&typeof pz.end==='number')savedZoom=pz;}}}}catch(e){{}}

      renderOvlChipBar();
      chart=echarts.init(el,'dark',{{renderer:'canvas',devicePixelRatio:Math.min(window.devicePixelRatio||2,3)}});
      attachChartEvents(chart);
      var initOpt=composeChartOption(false, false);
      if(savedZoom && Array.isArray(initOpt.dataZoom) && initOpt.dataZoom.length>=2){{
        initOpt.dataZoom[0].start=savedZoom.start; initOpt.dataZoom[0].end=savedZoom.end;
        initOpt.dataZoom[1].start=savedZoom.start; initOpt.dataZoom[1].end=savedZoom.end;
      }}
      chart.setOption(initOpt, {{notMerge:true, lazyUpdate:false}});

      function resetZoom(){{try{{sessionStorage.removeItem(STORAGE_KEY);}}catch(e){{}}if(chart)chart.dispatchAction({{type:'dataZoom',start:0,end:100}});}}

      async function requestScreenWakeLock(){{
        try{{
          if('wakeLock' in navigator && !wakeLockSentinel){{
            wakeLockSentinel = await navigator.wakeLock.request('screen');
            wakeLockSentinel.addEventListener('release', function(){{ wakeLockSentinel = null; }});
          }}
        }}catch(e){{}}
      }}
      function releaseScreenWakeLock(){{
        try{{
          if(wakeLockSentinel){{
            wakeLockSentinel.release();
            wakeLockSentinel = null;
          }}
        }}catch(e){{}}
      }}
      function isNativeFullscreen(){{
        return !!(document.fullscreenElement || document.webkitFullscreenElement);
      }}
      function getFullscreenBox(){{
        var w = window.innerWidth || document.documentElement.clientWidth || 0;
        var h = window.innerHeight || document.documentElement.clientHeight || 0;
        if(w <= 0 || h <= 0){{
          w = (window.screen && window.screen.width) ? window.screen.width : 360;
          h = (window.screen && window.screen.height) ? window.screen.height : 640;
        }}
        return {{w: Math.round(w), h: Math.round(h)}};
      }}
      function computeFsTargetDims(topH){{
        var sb=getFullscreenBox(),w=sb.w,h=sb.h;
        var longSide=Math.max(w,h),shortSide=Math.min(w,h);
        var scrLong=Math.max(window.screen.width||0,window.screen.height||0);
        var scrShort=Math.min(window.screen.width||sb.w,window.screen.height||sb.h);
        if(scrLong>0 && longSide < scrLong*0.72){{
          longSide=Math.max(longSide,scrLong);
          shortSide=scrShort>0?scrShort:shortSide;
        }}
        return {{
          w:w,
          h:h,
          longSide:longSide,
          shortSide:shortSide,
          targetW:Math.round(longSide),
          targetH:Math.round(Math.max(shortSide-topH,120))
        }};
      }}
      function setParentIframeFS(enable){{
        try{{
          if(enable && isNativeFullscreen()) return;
          var fe=window.frameElement;
          if(!fe)return;
          if(enable){{
            if(fe.dataset.origStyle===undefined)fe.dataset.origStyle=fe.getAttribute('style')||'';
            var sb=getFullscreenBox();
            fe.style.cssText='position:fixed!important;top:0!important;left:0!important;width:'+sb.w+'px!important;height:'+sb.h+'px!important;max-width:none!important;max-height:none!important;z-index:2147483647!important;margin:0!important;padding:0!important;border:none!important;background:#050811!important;';
          }}else{{
            if(fe.dataset.origStyle!==undefined){{
              fe.setAttribute('style',fe.dataset.origStyle);
            }}
          }}
        }}catch(e){{}}
      }}

      function rebuildChartAtSize(targetW, targetH, isFS, forceFullRange){{
        if(!el || targetW<=0 || targetH<=0) return;
        var prevZoom = forceFullRange ? {{start:0, end:100}} : getCurZoomRange();
        el.style.flex='none';
        el.style.width=targetW+'px';
        el.style.height=targetH+'px';
        el.style.minWidth=targetW+'px';
        el.style.maxWidth=targetW+'px';
        el.style.minHeight=targetH+'px';
        el.style.maxHeight=targetH+'px';

        if(chart){{
          try{{ chart.dispose(); }}catch(e){{}}
          chart=null;
        }}
        var dpr = Math.min(window.devicePixelRatio || 2, 3);
        chart = echarts.init(el, 'dark', {{
          renderer: 'canvas',
          width: targetW,
          height: targetH,
          devicePixelRatio: dpr
        }});
        attachChartEvents(chart);
        var fullOpt = composeChartOption(isFS, Boolean(forceFullRange));
        if(Array.isArray(fullOpt.dataZoom) && fullOpt.dataZoom.length>=2){{
          fullOpt.dataZoom[0].start=prevZoom.start; fullOpt.dataZoom[0].end=prevZoom.end;
          fullOpt.dataZoom[1].start=prevZoom.start; fullOpt.dataZoom[1].end=prevZoom.end;
        }}
        chart.setOption(fullOpt, {{ notMerge: true, lazyUpdate: false }});
      }}

      function stopFsVerifyLoop(){{
        if(fsVerifyTimer){{
          clearInterval(fsVerifyTimer);
          fsVerifyTimer = null;
        }}
      }}
      function startFsVerifyLoop(){{
        stopFsVerifyLoop();
        var attempts = 0;
        fsVerifyTimer = setInterval(function(){{
          attempts++;
          if(!isNativeFullscreen() && !(wrap && wrap.classList.contains('is-fs'))){{
            stopFsVerifyLoop();
            return;
          }}
          var topH=document.getElementById('top-bar')?26:0;
          var dims=computeFsTargetDims(topH);
          var targetW=dims.targetW;
          var targetH=dims.targetH;
          var dpr=Math.min(window.devicePixelRatio||2,3);
          var cvs=el?el.querySelector('canvas'):null;
          var cw=chart?chart.getWidth():0;
          var ch=chart?chart.getHeight():0;
          var sizeMismatch=(Math.abs(cw - targetW) > 6 || Math.abs(ch - targetH) > 6);
          var bufMismatch=(!cvs || Math.abs(cvs.width - Math.round(targetW * dpr)) > 16 || Math.abs(cvs.height - Math.round(targetH * dpr)) > 16);
          if(sizeMismatch || bufMismatch){{
            applyLayout(true, true);
          }}else if(attempts >= 6){{
            stopFsVerifyLoop();
            return;
          }}
          if(attempts >= 10){{
            stopFsVerifyLoop();
          }}
        }}, 120);
      }}

      function applyLayout(isFS, forceRebuild){{
        var topH=document.getElementById('top-bar')?26:0;
        var chipH=(!isFS && HAS_OVL && ovlBarEl)?28:0;
        if(!isFS){{
          stopFsVerifyLoop();
          setParentIframeFS(false);
          if(ovlBarEl) ovlBarEl.style.display='flex';
          if(wrap){{
            wrap.classList.remove('is-fs','force-landscape');
            wrap.style.cssText='display:flex;flex-direction:column;width:100%;height:100%;background:#050811;overflow:hidden;';
          }}
          if(el){{
            el.style.flex='1';
            el.style.width='100%';
            el.style.height='';
            el.style.minWidth='';
            el.style.maxWidth='';
            el.style.minHeight='';
            el.style.maxHeight='';
          }}
          var wN=wrap?wrap.clientWidth:el.clientWidth;
          var hN=wrap?Math.max(wrap.clientHeight-topH-chipH,80):el.clientHeight;
          if(wN>0 && hN>0){{
            if(forceRebuild){{
              rebuildChartAtSize(wN, hN, false, true);
            }}else if(chart){{
              chart.resize({{width:wN,height:hN,silent:false}});
            }}
          }}else if(chart){{
            chart.resize();
          }}
          return;
        }}
        if(!isNativeFullscreen()){{
          setParentIframeFS(true);
        }}
        if(ovlBarEl) ovlBarEl.style.display='none';
        if(wrap)wrap.classList.add('is-fs');
        var dims=computeFsTargetDims(topH);
        var w=dims.w,h=dims.h,longSide=dims.longSide,shortSide=dims.shortSide;
        var targetW=dims.targetW;
        var targetH=dims.targetH;
        if(!osOrientationLocked && h>w){{
          if(wrap){{
            wrap.classList.add('force-landscape');
            wrap.style.left=w+'px';
            wrap.style.top='0px';
            wrap.style.width=longSide+'px';
            wrap.style.height=shortSide+'px';
          }}
        }}else{{
          if(wrap){{
            wrap.classList.remove('force-landscape');
            wrap.style.left='0px';
            wrap.style.top='0px';
            wrap.style.width='100vw';
            wrap.style.height='100vh';
          }}
        }}
        rebuildChartAtSize(targetW, targetH, true, false);
      }}

      function forceResetNormalView(){{
        try{{sessionStorage.removeItem(STORAGE_KEY);}}catch(e){{}}
        applyLayout(false, true);
      }}

      function triggerDoubleRafFsLayout(){{
        requestAnimationFrame(function(){{
          requestAnimationFrame(function(){{
            applyLayout(true, true);
            startFsVerifyLoop();
          }});
        }});
      }}

      function toggleFS(){{
        if(!ENABLE_FS)return;
        var d=document,isFS=isNativeFullscreen()||(wrap&&wrap.classList.contains('is-fs'));
        if(!isFS){{
          var t=d.documentElement,rq=t.requestFullscreen||t.webkitRequestFullscreen;
          if(rq){{
            Promise.resolve(rq.call(t)).then(function(){{
              requestScreenWakeLock();
              if(screen.orientation&&screen.orientation.lock){{
                screen.orientation.lock('landscape').then(function(){{
                  osOrientationLocked=true;
                  triggerDoubleRafFsLayout();
                }}).catch(function(){{
                  osOrientationLocked=false;
                  triggerDoubleRafFsLayout();
                }});
              }}else{{
                osOrientationLocked=false;
                triggerDoubleRafFsLayout();
              }}
            }}).catch(function(){{
              osOrientationLocked=false;
              setParentIframeFS(true);
              triggerDoubleRafFsLayout();
            }});
          }}else{{
            osOrientationLocked=false;
            setParentIframeFS(true);
            triggerDoubleRafFsLayout();
          }}
        }}else{{
          osOrientationLocked=false;
          stopFsVerifyLoop();
          releaseScreenWakeLock();
          if(screen.orientation&&screen.orientation.unlock)try{{screen.orientation.unlock();}}catch(e){{}}
          if(isNativeFullscreen()){{
            var ex=d.exitFullscreen||d.webkitExitFullscreen;
            if(ex)ex.call(d);
          }}else{{
            setParentIframeFS(false);
            if(btn)btn.textContent='⛶ 横拡大';
            forceResetNormalView();
            setTimeout(forceResetNormalView,120);
            setTimeout(forceResetNormalView,350);
          }}
        }}
      }}

      function onFSChange(){{
        var isFS=isNativeFullscreen();
        if(!isFS){{
          osOrientationLocked=false;
          stopFsVerifyLoop();
          releaseScreenWakeLock();
          setParentIframeFS(false);
          if(btn)btn.textContent='⛶ 横拡大';
          forceResetNormalView();
          setTimeout(forceResetNormalView,120);
          setTimeout(forceResetNormalView,350);
        }}else{{
          requestScreenWakeLock();
          if(btn)btn.textContent='✕ 戻す';
          triggerDoubleRafFsLayout();
        }}
      }}

      var rt=null;
      function scheduleResize(fromObserver){{
        var isFS=isNativeFullscreen()||(wrap&&wrap.classList.contains('is-fs'));
        if(fromObserver && isFS) return;
        if(rt)clearTimeout(rt);
        rt=setTimeout(function(){{
          var curFs=isNativeFullscreen()||(wrap&&wrap.classList.contains('is-fs'));
          applyLayout(curFs, curFs);
          if(curFs) startFsVerifyLoop();
        }},60);
      }}
      window.addEventListener('resize',function(){{scheduleResize(false);}});
      if(window.visualViewport){{
        window.visualViewport.addEventListener('resize',function(){{scheduleResize(false);}});
      }}
      if(typeof ResizeObserver!=='undefined'){{
        new ResizeObserver(function(){{scheduleResize(true);}}).observe(wrap||el);
      }}
      if(ENABLE_FS){{
        document.addEventListener('fullscreenchange',onFSChange);
        document.addEventListener('webkitfullscreenchange',onFSChange);
        window.addEventListener('orientationchange',function(){{
          var isFS=isNativeFullscreen()||(wrap&&wrap.classList.contains('is-fs'));
          if(isFS){{
            setTimeout(function(){{triggerDoubleRafFsLayout();}},180);
          }}else{{
            scheduleResize(false);
          }}
        }});
      }}
      document.addEventListener('visibilitychange',function(){{
        if(document.visibilityState==='visible'){{
          var isFS=isNativeFullscreen()||(wrap&&wrap.classList.contains('is-fs'));
          requestAnimationFrame(function(){{
            applyLayout(isFS, isFS);
            if(isFS) startFsVerifyLoop();
            if(chart){{try{{chart.setOption({{}},{{notMerge:false,lazyUpdate:false}});}}catch(e){{}}}}
          }});
          if(isFS){{
            requestScreenWakeLock();
          }}
          if(HAS_WS_CONN && typeof connectFinnhubWS==='function' && (!ws || ws.readyState===WebSocket.CLOSED || ws.readyState===WebSocket.CLOSING)){{
            connectFinnhubWS();
          }}
        }}
      }});
      setTimeout(function(){{scheduleResize(false);}},70);
      setTimeout(function(){{scheduleResize(false);}},280);
      {sound_and_ws_js}
    </script></body></html>"""
    components.html(html_code, height=height + extra_h)


def _render_live_clock(sync_interval: int = 15, active: bool = True, ws_badge_html: str = ""):
    dot_col, st_lbl, b_col, l_col = ("#10b981", "LIVE SYNC", "rgba(16,185,129,.22)", "#6ee7b7") if active else ("#64748b", "STATIC HOLD", "rgba(148,163,184,.10)", "#94a3b8")
    r_html = f'PATCH <span id="cd" class="cnt">{sync_interval}s</span>' if active else '<span>手動同期モード</span>'
    mid_html = f'<div class="mid">{ws_badge_html}</div>' if ws_badge_html else ''
    components.html(f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><style>html,body{{width:100%;margin:0;padding:0;background:#050811;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;}}.bar{{height:22px;box-sizing:border-box;display:flex;justify-content:space-between;align-items:center;gap:6px;background:#0b1120;border:1px solid {b_col};border-radius:6px;padding:0 8px;font-size:9.2px;color:#e2e8f0;}}.dot{{width:5px;height:5px;background:{dot_col};border-radius:50%;display:inline-block;margin-right:5px;}}.left{{display:flex;align-items:center;color:{l_col};font-weight:700;white-space:nowrap;}}.mid{{display:flex;align-items:center;color:#7dd3fc;font-size:8.8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}.right{{color:#64748b;font-size:8.8px;white-space:nowrap;}}.cnt{{color:#38bdf8;font-weight:700;}}</style></head><body><div class="bar"><div class="left"><span class="dot"></span>{st_lbl} <span id="clk" style="margin-left:6px;color:#f8fafc;">--:--:--</span> JST</div>{mid_html}<div class="right">{r_html}</div></div><script>var rem={sync_interval},act={'true' if active else 'false'};window.addEventListener('message',function(ev){{try{{if(ev&&ev.data&&ev.data.type==='DD_CLOCK_RESET'){{rem=Number(ev.data.interval)||15;var cd=document.getElementById('cd');if(cd&&act)cd.textContent=rem+'s';}}}}catch(e){{}}}});function tick(){{var n=new Date(),j=new Date(n.getTime()+(n.getTimezoneOffset()+540)*60000);document.getElementById('clk').textContent=String(j.getHours()).padStart(2,'0')+':'+String(j.getMinutes()).padStart(2,'0')+':'+String(j.getSeconds()).padStart(2,'0');if(act){{var cd=document.getElementById('cd');if(cd)cd.textContent=rem+'s';rem=rem>1?rem-1:{sync_interval};}}}}tick();setInterval(tick,1000);</script></body></html>""", height=22)


def _build_spark_svg(prices: np.ndarray) -> str:
    if len(prices) < 2:
        return ""
    p_min, span = float(np.min(prices)), max(float(np.max(prices)) - float(np.min(prices)), 1e-4)
    pts = [f"{round((i/max(len(prices)-1,1))*82.0,1)},{round(20.0-((float(p)-p_min)/span)*18.0,1)}" for i, p in enumerate(prices)]
    return f'<svg width="82" height="20" viewBox="0 0 82 22" style="display:block;margin-left:auto;"><polyline fill="none" stroke="{"#10b981" if prices[-1]>=prices[0] else "#ef4444"}" stroke-width="1.5" points="{" ".join(pts)}"/></svg>'


def _build_trans_banner_info(traj: dict, exp_reg: dict, active_dip_time: str, active_peak_time: str, cur_vwap_now, curr_px: float, is_jp: bool, is_1m_zoom: bool = False, zoom_1m_data: dict = None, open_anchor_info: dict = None, disp_locked_p15: list = None, disp_locked_p85: list = None) -> tuple:
    exp_active, exp_dir = bool(exp_reg.get("active")), exp_reg.get("dir", "NONE")
    oa_badge = ""
    if isinstance(open_anchor_info, dict) and open_anchor_info.get("applied"):
        ge = float(open_anchor_info.get("gap_err_pct", 0.0))
        oa_badge = f"（紫線始値補正ON / 寄付Gap誤差: {ge:+.2f}%）"

    u_meta = traj.get("unified_meta") if isinstance(traj.get("unified_meta"), dict) else {}
    u_tag = ""
    if u_meta.get("active"):
        w_l_pct = int(round(float(u_meta.get("w_lab", 0.0)) * 100))
        u_tag = f" [統合 wLAB={w_l_pct}%]"

    if traj.get("is_review_closed"):
        return "dd-trans-banner", f"大引け確定（本日の振り返り表示中）— 朝ロック検証と当日実測の確定結果を表示しています{oa_badge}"

    if traj.get("stale_trading"):
        lhm = str(traj.get("last_act_hm") or "-")
        smin = int(traj.get("stale_minutes", 0))
        return "dd-trans-banner exp-down", f"⚠️ 約定停滞・値付かず（最終約定 {lhm} / 約{smin}分間更新なし — ストップ高・安貼り付きまたは薄商いの可能性）"

    if is_1m_zoom and isinstance(zoom_1m_data, dict) and zoom_1m_data.get("valid"):
        e9, e20 = zoom_1m_data.get("last_ema9", curr_px), zoom_1m_data.get("last_ema20", curr_px)
        if curr_px >= e9 >= e20:
            return "dd-trans-banner exp-up", "1分足ズーム(直近90分)：パーフェクトオーダー上昇中（現在値 > 9EMA > 20EMA）→ 9EMA押し目買い優位"
        elif curr_px <= e9 <= e20:
            return "dd-trans-banner exp-down", "1分足ズーム(直近90分)：パーフェクトオーダー下落中（現在値 < 9EMA < 20EMA）→ 9EMA戻り売り・撤退優位"
        else:
            return "dd-trans-banner", "1分足ズーム(直近90分)：9EMAと20EMAが交錯する揉み合い局面 → 下段CVDとVWAPの方向確定待ち"

    if exp_active and exp_dir == "UP":
        return "dd-trans-banner exp-up", f"実測(白)が朝想定(紫)を大幅突破 → 急騰ブレイクモード中。VWAP(黄点線)や突破ライン付近の押し目追従を優先{oa_badge}{u_tag}"
    elif exp_active and exp_dir == "DOWN":
        return "dd-trans-banner exp-down", f"実測(白)が朝想定(紫)を下抜け → 急落ブレイクモード中。VWAP(黄点線)での戻り売り・損切り徹底を優先{oa_badge}{u_tag}"
    elif traj.get("has_actual"):
        vw_note = ("VWAP(黄点線)上で買い優勢" if curr_px >= cur_vwap_now else "VWAP(黄点線)下で戻り待ち") if (cur_vwap_now and cur_vwap_now > 0) else "VWAP(黄点線)の攻防に注目"
        slots_l = traj.get("slots") or []
        la_idx = int(traj.get("anchor_idx", traj.get("last_act_idx", -1)))
        rem_slots = len(slots_l) - 1 - la_idx
        if la_idx >= 0 and rem_slots < 6:
            return "dd-trans-banner", f"大引け間際（残30分未満）→ 新規エントリー非推奨・手仕舞い優先時間帯（{vw_note}）{oa_badge}{u_tag}"
        if u_meta.get("state") == "PULLBACK_J":
            return "dd-trans-banner", f"押し目形成中（J字前半）→ 後半切り返し想定（LAB×DD統合 / {vw_note} / 押し目候補 {active_dip_time} 前後）{oa_badge}{u_tag}"
        if u_meta.get("state") == "LAB_BREAKDOWN":
            return "dd-trans-banner exp-down", f"⚠️ LAB前提崩壊・DD優先モード中 → 想定外逆行のためLAB重みを自動減衰済（{vw_note}）{oa_badge}{u_tag}"
        if not traj.get("is_locked"):
            return "dd-trans-banner", f"朝ロック未保存のためライブ修正軌道ベースで推移中 → 押し目候補 {active_dip_time} 前後の反発と {vw_note}{oa_badge}{u_tag}"
        in_locked_range = True
        if isinstance(disp_locked_p15, list) and isinstance(disp_locked_p85, list) and 0 <= la_idx < len(disp_locked_p15) and 0 <= la_idx < len(disp_locked_p85):
            lo_b, hi_b = disp_locked_p15[la_idx], disp_locked_p85[la_idx]
            if lo_b is not None and hi_b is not None and curr_px > 0:
                in_locked_range = bool(float(lo_b) <= float(curr_px) <= float(hi_b))
        if in_locked_range:
            return "dd-trans-banner", f"実測(白)は朝想定レンジ内で推移中 → 押し目候補 {active_dip_time} 前後の反発と {vw_note}{oa_badge}{u_tag}"
        return "dd-trans-banner", f"実測(白)は朝想定レンジ外へ逸脱中（ライブ修正軌道・VWAP基準へ切替推奨）→ 押し目候補 {active_dip_time} 前後の反発と {vw_note}{oa_badge}{u_tag}"
    else:
        return "dd-trans-banner", f"翌営業日・寄り前待機モード（対象: {traj.get('target_date','-')}）→ 想定始値 {_fmt_cur(traj['est_open_px'], is_jp)} からの押し目候補 {active_dip_time}・高値想定 {active_peak_time} を事前チェック{u_tag}"


def _render_chart_footer_and_legend(
    traj: dict,
    chart_mode: str,
    opt_lines: list,
    short_3way: dict,
    exp_reg: dict,
    active_dip_time: str,
    active_peak_time: str,
    cur_vwap_now,
    curr_px: float,
    is_jp: bool,
    active_lab,
    scen_probs: dict,
    use_live_basis: bool,
    shock_ext_pct: float,
    is_1m_zoom: bool = False,
    zoom_1m_data: dict = None,
    lvn_zones: list = None,
    open_anchor_info: dict = None,
    disp_locked_p15: list = None,
    disp_locked_p85: list = None,
    mode_desc_note: str = "",
):
    exp_active = bool(exp_reg.get("active"))
    sw_l = lambda c, st="solid", w=2: f'<span style="display:inline-block;width:12px;height:0;border-top:{w}px {st} {c};flex-shrink:0;"></span>'
    sw_b = lambda bg, bd: f'<span style="display:inline-block;width:12px;height:7px;background:{bg};border:1px solid {bd};border-radius:2px;flex-shrink:0;"></span>'
    tri_sw = '<span style="display:inline-flex;flex-direction:column;gap:1.5px;width:12px;flex-shrink:0;"><span style="border-top:1.5px dashed #10b981;"></span><span style="border-top:1.5px dotted #94a3b8;"></span><span style="border-top:1.5px dashed #ef4444;"></span></span>'

    b_cls, b_txt = _build_trans_banner_info(traj, exp_reg, active_dip_time, active_peak_time, cur_vwap_now, curr_px, is_jp, is_1m_zoom, zoom_1m_data, open_anchor_info, disp_locked_p15, disp_locked_p85)

    if is_1m_zoom and isinstance(zoom_1m_data, dict) and zoom_1m_data.get("valid"):
        c_sw = '<span style="display:inline-flex;align-items:center;gap:2px;width:12px;flex-shrink:0;"><span style="display:inline-block;width:4px;height:7px;background:#10b981;border-radius:1px;"></span><span style="display:inline-block;width:4px;height:7px;background:#ef4444;border-radius:1px;"></span></span>'
        cards = [(c_sw, "1分足ローソク", "緑=陽線 / 赤=陰線（ヒゲ先端で反発・失速判定）"), (sw_l("#38bdf8"), "9EMA", "スキャルピングの勢い基準線（割れたら一旦利確）"), (sw_l("#c084fc"), "20EMA", "押し目買い・戻り売りの防波堤ライン"), (sw_l("#fbbf24", "dotted"), "当日VWAP", "機関の平均約定値（上なら買い優勢）"), (tri_sw, "10分先3分岐", "直近1分足ボラから算出した10分後ルート"), (sw_l("#22d3ee"), "下段 出来高&CVD", "陽線/陰線出来高バーと買い売り累積デルタ")]
        if "前日/当日高安（PDH/PDL/HOD/LOD）" in opt_lines:
            cards.append((sw_l("#34d399", "dashed", 1), "PDH/PDL/HOD/LOD", "前日・当日の高値安値（ブレイク基準）"))
    else:
        cards = []
        if traj.get("has_actual"): cards.append((sw_l("#ffffff"), "当日実測", "実際の株価の動き（主役）"))
        if chart_mode in ("🔴 ライブ修正", "⚡ 両方重ね") and not traj.get("is_review_closed"):
            cards.append((sw_l("#38bdf8"), "ライブ修正(統合)" if active_lab else "ライブ修正", "LAB×DD統合または今の勢い＋固有波動を反映した最新着地予測"))
        if chart_mode in ("🔒 朝ロック検証", "⚡ 両方重ね") and (traj.get("is_locked") or not traj.get("has_actual")):
            is_anc = bool(isinstance(open_anchor_info, dict) and open_anchor_info.get("applied") and traj.get("is_locked"))
            lk_disp = "朝ロック(始値補正)" if is_anc else "朝ロック"
            cards.append((sw_l("rgba(148,163,184,0.55)", "dotted"), "朝ロック(無効化)", "想定外ブレイクで参考線へ降格") if exp_active else (sw_l("#c084fc" if chart_mode == "⚡ 両方重ね" else "#38bdf8", "dashed" if chart_mode == "⚡ 両方重ね" else "solid"), lk_disp, "寄り前固定の当初想定（設定で始値補正可）"))
        if "場中30分・3分岐点線（スコア比%）" in opt_lines and short_3way.get("active") and not traj.get("is_review_closed"): cards.append((tri_sw, "短期30分3分岐", "30分後に上/横/下へ進む確率と軌道（最有力線を強調）"))
        if active_lab and "LAB×DD 統合エントリー帯/+1.0R" in opt_lines: cards.append((sw_l("#fde047", "dashed"), "統合Entry/+1.0R", "LABとDDを融合した押し目帯と半分利確ライン"))
        if "流動性真空帯（LVN加速ゾーン）" in opt_lines and lvn_zones: cards.append((sw_b("rgba(34,211,238,0.18)", "rgba(34,211,238,0.55)"), "LVN真空帯", "出来高が極端に薄く値動きが加速しやすい価格帯"))
        if "VWAP" in opt_lines and traj.get("has_actual"): cards.append((sw_l("#fbbf24", "dotted"), "VWAP", "機関の平均買値（上なら買い優勢）"))
        if "VWAP±σ" in opt_lines and traj.get("has_actual"): cards.append((sw_l("rgba(251,191,36,0.7)", "dashed", 1), "VWAP±1σ/2σ", "買われすぎ・売られすぎの標準偏差帯"))
        if "類似実測波形（Top-1）" in opt_lines and isinstance(traj.get("medoid_analog"), dict) and traj["medoid_analog"].get("data"): cards.append((sw_l("#f59e0b"), "類似実測Top-1", "過去に最も似た日のリアル波形"))
        if "予測レンジ帯（ファン）" in opt_lines: cards.append((sw_b("rgba(56,189,248,0.22)", "rgba(99,102,241,0.48)"), "予測レンジ帯", "値動きが収まりやすい確率ゾーン"))
        if "高ボラ狩り場帯" in opt_lines and traj.get("high_vol_zones"): cards.append((sw_b("rgba(245,158,11,0.16)", "rgba(251,191,36,0.45)"), "高ボラヒートバー", "下端ヒートバー表示：値幅が出やすく仕掛けが入りやすい時間帯"))
        if "前日/当日高安（PDH/PDL/HOD/LOD）" in opt_lines: cards.append((sw_l("#34d399", "dashed", 1), "PDH/PDL/HOD/LOD", "前日・当日の高値安値（注文集中帯）"))
        if "心理的キリ番節目" in opt_lines: cards.append((sw_l("#fde047", "dotted"), "キリ番節目", "注文が集中しやすいキリの良い価格"))
        if "寄り30分高安（ORB）" in opt_lines and traj.get("orb_high") and traj.get("orb_low"): cards.append((sw_l("#7dd3fc", "dashed", 1), "寄り30分ORB", "寄り30分の高安レンジ（ブレイク基準）"))
        if "出来高急増（◆ 2.5x+）" in opt_lines and traj.get("vol_spikes"): cards.append(('<span style="display:inline-block;width:12px;text-align:center;color:#10b981;font-size:9.5px;line-height:1;flex-shrink:0;">◆</span>', "出来高急増◆", "同時間帯平均の2.5倍以上の出来高スパイク発生点"))
        if active_lab and "LAB TP/SL" in opt_lines: cards.append((sw_l("#10b981", "dashed"), "LAB TP/SL", "LAB上位足が算出した利確・損切り線"))
        cards.append((sw_l("#22d3ee"), "下段 出来高&CVD", "陽線/陰線出来高と買い売り累積差"))

    sec1_html = ""
    if is_1m_zoom and isinstance(zoom_1m_data, dict) and zoom_1m_data.get("valid"):
        sec1_html = (
            f'<div class="dd-cf-sec"><div class="dd-3way-row">'
            f'<span style="color:#7dd3fc;font-weight:800;">1分足・直近10分3分岐:</span>'
            f'<span><span id="dd-3w-up" style="color:#6ee7b7;font-weight:800;">▲上昇 {zoom_1m_data["p_up"]}%</span> / '
            f'<span id="dd-3w-fl" style="color:#cbd5e1;font-weight:800;">▶横ばい {zoom_1m_data["p_flat"]}%</span> / '
            f'<span id="dd-3w-dn" style="color:#fca5a5;font-weight:800;">▼下落 {zoom_1m_data["p_down"]}%</span></span>'
            f'</div></div>'
        )
    elif "場中30分・3分岐点線（スコア比%）" in opt_lines and short_3way.get("active") and not traj.get("is_review_closed"):
        mlb = f' <span style="background:#111827;border:1px solid rgba(168,85,247,.38);color:#cbd5e1;padding:1px 5px;border-radius:4px;font-size:8.6px;">ML学習(N={short_3way["ml_samples"]})</span>' if short_3way.get("ml_used") else ""
        sec1_html = (
            f'<div class="dd-cf-sec"><div class="dd-3way-row">'
            f'<span style="color:#7dd3fc;font-weight:800;">短期{short_3way["horizon"]*5}分3分岐:{mlb}</span>'
            f'<span><span id="dd-3w-up" style="color:#6ee7b7;font-weight:800;">▲上昇 {short_3way["p_up"]}%</span> / '
            f'<span id="dd-3w-fl" style="color:#cbd5e1;font-weight:800;">▶横ばい {short_3way["p_flat"]}%</span> / '
            f'<span id="dd-3w-dn" style="color:#fca5a5;font-weight:800;">▼下落 {short_3way["p_down"]}%</span></span>'
            f'</div></div>'
        )

    basis_txt = "ライブ連動" if use_live_basis else "朝ロック基準"
    shk_txt = f" / 衝撃波{shock_ext_pct:+.2f}%" if abs(shock_ext_pct) > 0.01 else ""
    sec2_html = (
        f'<div class="dd-cf-sec">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;font-size:9px;">'
        f'<span style="font-weight:800;color:#64748b;">SCENARIO ALLOCATION // 500本MC配分</span>'
        f'<span style="font-family:JetBrains Mono,monospace;color:#64748b;font-size:8.6px;">{basis_txt}{shk_txt}</span>'
        f'</div>'
        f'<div class="dd-prob-stack">'
        f'<div id="dd-prob-bar-bull" style="width:{scen_probs["bull"]}%;background:#10b981;"></div>'
        f'<div id="dd-prob-bar-range" style="width:{scen_probs["range"]}%;background:#38bdf8;"></div>'
        f'<div id="dd-prob-bar-fade" style="width:{scen_probs["fade"]}%;background:#f59e0b;"></div>'
        f'<div id="dd-prob-bar-bear" style="width:{scen_probs["bear"]}%;background:#ef4444;"></div>'
        f'</div>'
        f'<div class="dd-prob-legend">'
        f'<div style="color:#6ee7b7;">● 上振れ突破 <b id="dd-prob-txt-bull">{scen_probs["bull"]:.1f}%</b></div>'
        f'<div style="color:#7dd3fc;">● 標準レンジ <b id="dd-prob-txt-range">{scen_probs["range"]:.1f}%</b></div>'
        f'<div style="color:#fde047;">● 窓埋め反転 <b id="dd-prob-txt-fade">{scen_probs["fade"]:.1f}%</b></div>'
        f'<div style="color:#fca5a5;">● 下振れ崩壊 <b id="dd-prob-txt-bear">{scen_probs["bear"]:.1f}%</b></div>'
        f'</div>'
        f'</div>'
    )

    pills_html = "".join(f'<span class="dd-leg-pill">{sw}<span>{html.escape(nm)}</span></span>' for sw, nm, _ in cards)
    sec3_html = (
        f'<div class="dd-cf-sec">'
        f'<div id="dd-trans-banner" class="{b_cls}">{html.escape(b_txt)}</div>'
        f'<div class="dd-chip-ribbon">{pills_html}</div>'
        f'</div>'
    )

    st.markdown(f'<div class="dd-chart-footer-card">{sec1_html}{sec2_html}{sec3_html}</div>', unsafe_allow_html=True)

    cards_html = "".join(f'<div class="dd-leg-card"><div class="dd-leg-head">{sw}<span>{html.escape(nm)}</span></div><div class="dd-leg-desc">{html.escape(d)}</div></div>' for sw, nm, d in cards)
    with st.expander("アクティブ凡例の詳細 ＆ 専門指標クイック辞典", expanded=False):
        if mode_desc_note:
            st.markdown(f'<div style="font-size:10px;color:#7dd3fc;margin-bottom:6px;padding:4px 7px;background:#111827;border-radius:5px;border:1px solid rgba(148,163,184,.09);">{html.escape(mode_desc_note)}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="dd-legend-grid" style="margin-bottom:8px;">{cards_html}</div>', unsafe_allow_html=True)
        st.markdown('<div style="font-size:10.5px;line-height:1.6;color:#cbd5e1;">・<b>非破壊リアルタイム同期：</b> 15s自動ON時はチャートフレームを破棄せず最新データのみを注入するため、横向き大画面でも画面戻りや点滅が起きません。<br>・<b>音声＆電子音トリガー監視官：</b> チャート右上「🔇 音声OFF」をONにすると、突破（クロス）判定＋当日1回ラッチで、保有中は実建値・SL基準の+1.0R/TP/SL到達、ノーポジ時はEntry突入・状態変化・速報重要ニュースを通知します。<br>・<b>LVN真空帯（流動性真空地帯）：</b> 28分割出来高プロファイルで商いが極端に薄い価格帯。レジスタンス抜けやサポート割れ時に価格が一気に走りやすいエアポケットです。<br>・<b>二壁FPT到達確率：</b> 大引けまでに「損切りライン(SL)へ先に触れずに利確目標(TP)へ到達する」500本モンテカルロ確率モデルに基づく物理確率です。</div>', unsafe_allow_html=True)


# =========================================================================
# 追加1: moomoo 板情報OBIバー・資金フローバー・オプションサマリーCSS
# =========================================================================
def _inject_dd_moomoo_extra_css():
    st.markdown(
        '<style>'
        '.dd-ob-bar{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #38bdf8;border-radius:8px;padding:7px 9px;margin:4px 0 6px 0;font-variant-numeric:tabular-nums;}'
        '.dd-ob-meter{display:flex;width:100%;height:7px;border-radius:99px;overflow:hidden;background:#050811;border:1px solid rgba(148,163,184,.12);margin:5px 0;}'
        '.dd-cf-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;margin-top:5px;}'
        '.dd-cf-box{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #10b981;border-radius:8px;padding:7px 9px;margin:4px 0 6px 0;font-variant-numeric:tabular-nums;}'
        '.dd-cf-cell{background:#0b1120;border:1px solid rgba(148,163,184,.08);border-radius:5px;padding:4px 5px;}'
        '.dd-opt-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:5px;}'
        '.dd-opt-box{background:#111827;border:1px solid rgba(148,163,184,.10);border-left:3px solid #c084fc;border-radius:8px;padding:7px 9px;margin:4px 0 6px 0;font-variant-numeric:tabular-nums;}'
        '.dd-opt-cell{background:#0b1120;border:1px solid rgba(148,163,184,.08);border-radius:5px;padding:4px 5px;}'
        '@media (max-width:640px){.dd-cf-grid,.dd-opt-grid{grid-template-columns:repeat(2,1fr);}}'
        '</style>',
        unsafe_allow_html=True,
    )
# === deep_dive.py PART 2/5 END ===
# === deep_dive.py PART 3/5 START ===
# =========================================================================
# 4. マーケット・ニュース・株主・1分足データ取得（サーキットブレーカー・U-1〜U-4・moomoo参照系完全統合）
# =========================================================================
MACRO_TICKERS = {
    "SOX": ("^SOX", "米SOX"), "SP500": ("^GSPC", "S&P500"), "NQ_FUT": ("NQ=F", "NASDAQ先物"),
    "ES_FUT": ("ES=F", "S&P先物"), "NK_FUT": ("NIY=F", "日経先物"), "USDJPY": ("JPY=X", "ドル円"),
    "US10Y": ("^TNX", "米10年債"), "OIL": ("CL=F", "WTI原油"), "VIX": ("^VIX", "VIX"),
}
INTRADAY_RT_MACRO_KEYS = {"NK_FUT", "ES_FUT", "NQ_FUT", "USDJPY"}
TIER1_SOURCES = ["REUTERS", "ロイター", "BLOOMBERG", "ブルームバーグ", "WSJ", "WALL STREET JOURNAL", "FINANCIAL TIMES", "NIKKEI", "日経", "日本経済新聞", "KABUTAN", "株探", "PR TIMES", "CNBC", "SEC", "YAHOO FINANCE", "MOOMOO"]
TIER2_SOURCES = ["YAHOO", "MINKABU", "みんかぶ", "MARKETWATCH", "BARRON", "FORBES", "東洋経済", "ダイヤモンド", "JIJI", "時事", "共同通信", "GLOBENEWSWIRE", "ACCESSWIRE"]
NOISE_SOURCES = ["まとめ", "ブログ", "2ch", "5ch", "note.com"]
NEG_GUARD_PATTERNS = [
    "赤字縮小", "赤字脱却", "赤字解消", "下落せず", "懸念後退", "懸念払拭", "リスク軽減", "リスク後退", "不祥事.*他社", "訴訟.*和解", "訴訟.*勝訴",
    "NOT EXPECT", "AVOIDS", "DISMISSES", "SETTLES LAWSUIT", "RECOVERS FROM", "NARROWED LOSS", "NO LONGER", "WITHOUT IMPACT", "BEATS LOWERED",
]
GENERIC_CORP_TOKENS = {"THE", "A", "AN", "GLOBAL", "JAPAN", "NIPPON", "INTERNATIONAL", "HOLDINGS", "GROUP", "CORP", "CORPORATION", "INC", "LTD", "CO", "FIRST", "NEW", "AMERICAN"}
CATALYST_POS_JP = ["上方修正", "増配", "自社株買い", "TOB", "業務提携", "資本提携", "ストップ高", "S高", "黒字転換", "最高益", "材料視"]
CATALYST_NEG_JP = ["下方修正", "無配", "増資", "希薄化", "ストップ安", "S安"]
CATALYST_POS_EN = ["GUIDANCE RAISE", "RAISES GUIDANCE", "FDA", "APPROVAL", "BUYBACK", "CONTRACT", "SHORT SQUEEZE", "PRICE TARGET RAISED", "BEAT"]
CATALYST_NEG_EN = ["OFFERING", "DILUTION", "GUIDANCE CUT", "SEC PROBE"]

_DD_MM_DIAG_LOCK = threading.RLock()
_DD_MOOMOO_DIAG = {}
_DD_MM_CB_LOCK = threading.RLock()
_DD_MM_CB_UNTIL = {}

_DD_SECRET_CACHE_LOCK = threading.RLock()
_DD_DECRYPT_CACHE = {}
_DD_PRIV_KEY_CACHE = {}

_DD_MM_CFG_LOCK = threading.RLock()
_DD_MM_CFG_CACHE = {"ts": 0.0, "cfg": None}


def _dd_normalize_cb_key(path: str) -> str:
    p_raw = str(path or "").strip()
    if not p_raw:
        return ""
    return re.sub(r"/api/v1\.0/quote/(?:US|JP|HK)\.[^/]+/", "/api/v1.0/quote/{sym}/", p_raw)


def _dd_cb_is_open(path: str) -> bool:
    p_key = _dd_normalize_cb_key(path)
    if not p_key:
        return False
    now_t = time.time()
    with _DD_MM_CB_LOCK:
        until_t = float(_DD_MM_CB_UNTIL.get(p_key, 0.0))
        if until_t > now_t:
            return True
        if p_key in _DD_MM_CB_UNTIL:
            del _DD_MM_CB_UNTIL[p_key]
    return False


def _dd_cb_trip(path: str, seconds: float):
    p_key = _dd_normalize_cb_key(path)
    if not p_key:
        return
    with _DD_MM_CB_LOCK:
        _DD_MM_CB_UNTIL[p_key] = time.time() + float(seconds)


def _dd_cb_clear():
    with _DD_MM_CB_LOCK:
        _DD_MM_CB_UNTIL.clear()


def _dd_record_mm_diag(key: str, ok: bool, detail: str):
    with _DD_MM_DIAG_LOCK:
        _DD_MOOMOO_DIAG[str(key)] = {
            "ok": bool(ok),
            "detail": str(detail or "")[:180],
            "time": _get_market_now(True).strftime("%H:%M:%S"),
        }


def _dd_decrypt_generic(c: str) -> str:
    if not c or not (c.startswith("enc:") or c.startswith("xor:")):
        return str(c or "").strip()
    with _DD_SECRET_CACHE_LOCK:
        if c in _DD_DECRYPT_CACHE:
            return _DD_DECRYPT_CACHE[c]
    try:
        sec_k = _dd_safe_secret("SECRET_KEY")
        if not sec_k and os.path.exists(".yamashishi_sys_seed.key"):
            with open(".yamashishi_sys_seed.key", "r", encoding="utf-8") as f:
                sec_k = f.read().strip()
        if not sec_k:
            return ""
        sch, hd = c.split(":", 1)
        raw = bytes.fromhex(hd)
        k = hashlib.pbkdf2_hmac("sha256", sec_k.encode(), raw[:16], 60000, 32)
        res_str = ""
        if sch == "enc":
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            res_str = AESGCM(k).decrypt(raw[16:28], raw[28:], None).decode("utf-8").strip()
        elif sch == "xor":
            import hmac
            salt, mac, xb = raw[:16], raw[16:32], raw[32:]
            if not hmac.compare_digest(mac, hmac.new(k, xb, hashlib.sha256).digest()[:16]):
                return ""
            s = hashlib.sha256(k + salt).digest()
            while len(s) < len(xb):
                s += hashlib.sha256(s + k).digest()
            res_str = bytes([b ^ s[i] for i, b in enumerate(xb)]).decode("utf-8").strip()
        if res_str:
            with _DD_SECRET_CACHE_LOCK:
                if len(_DD_DECRYPT_CACHE) >= 64:
                    _DD_DECRYPT_CACHE.pop(next(iter(_DD_DECRYPT_CACHE)), None)
                _DD_DECRYPT_CACHE[c] = res_str
        return res_str
    except Exception:
        pass
    return ""


def _dd_load_moomoo_cfg() -> dict:
    now_t = time.time()
    with _DD_MM_CFG_LOCK:
        cached = _DD_MM_CFG_CACHE.get("cfg")
        if isinstance(cached, dict) and (now_t - float(_DD_MM_CFG_CACHE.get("ts", 0.0))) < 10.0:
            return cached
    raw = _dd_db_get_fresh_sqlite("moomoo_cfg", {})
    if not isinstance(raw, dict):
        raw = {}
    ak = _dd_decrypt_generic(raw.get("enc_app_key", ""))
    if not ak:
        ak = _dd_safe_secret("MOOMOO_APP_KEY")
    pk = _dd_decrypt_generic(raw.get("enc_private_key", ""))
    if not pk:
        pk = _dd_safe_secret("MOOMOO_PRIVATE_KEY")
    pk = str(pk or "").replace("\\n", "\n").strip()
    jp_rt = bool(raw.get("jp_realtime_enabled", False))
    if not jp_rt:
        jp_rt = _dd_safe_secret("MOOMOO_JP_REALTIME").lower() in ("1", "true", "yes", "on")
    base_url = str(raw.get("base_url") or _dd_safe_secret("MOOMOO_BASE_URL") or "https://webapi.moomoo.com").strip().rstrip("/")
    cfg_out = {"app_key": str(ak or "").strip(), "private_key": pk, "jp_realtime_enabled": jp_rt, "base_url": base_url}
    with _DD_MM_CFG_LOCK:
        _DD_MM_CFG_CACHE["ts"] = now_t
        _DD_MM_CFG_CACHE["cfg"] = cfg_out
    return cfg_out


def _dd_normalize_query(query_str: str) -> str:
    q_raw = str(query_str or "").strip().lstrip("?")
    if not q_raw:
        return ""
    pairs = urllib.parse.parse_qsl(q_raw, keep_blank_values=True)
    if not pairs:
        return q_raw
    pairs.sort(key=lambda kv: (kv[0], kv[1]))
    return urllib.parse.urlencode(pairs, quote_via=urllib.parse.quote)


def _dd_build_moomoo_headers(ak: str, pk: str, method: str, path: str, query_str: str = "", body_bytes: bytes = b"") -> dict:
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives import hashes

    ts_ms = str(int(time.time() * 1000))
    nonce = secrets.token_hex(16)
    method_u = str(method or "GET").upper()
    norm_q = _dd_normalize_query(query_str)
    body_part = hashlib.sha256(body_bytes).hexdigest().lower() if body_bytes else ""
    signing_str = f"{ts_ms}\n{method_u}\n{path}\n{norm_q}\n{body_part}"

    pem_norm = str(pk or "").replace("\\n", "\n").strip()
    pem_hash = hashlib.sha256(pem_norm.encode("utf-8")).hexdigest()
    with _DD_SECRET_CACHE_LOCK:
        priv = _DD_PRIV_KEY_CACHE.get(pem_hash)
    if priv is None:
        priv = load_pem_private_key(pem_norm.encode("utf-8"), password=None)
        with _DD_SECRET_CACHE_LOCK:
            _DD_PRIV_KEY_CACHE[pem_hash] = priv
    if isinstance(priv, Ed25519PrivateKey):
        sig_bytes = priv.sign(signing_str.encode("utf-8"))
    else:
        sig_bytes = priv.sign(signing_str.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())

    return {
        "X-Api-Key": str(ak).strip(),
        "X-Timestamp": ts_ms,
        "X-Nonce": nonce,
        "Authorization": base64.b64encode(sig_bytes).decode("ascii"),
        "Accept": "application/json",
        "User-Agent": "YamashishiDeepDive/22.2",
    }


def _dd_check_moomoo_payload_error(data: dict) -> tuple:
    if not isinstance(data, dict):
        return False, ""
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
    ret_t = data.get("retType")
    c_val = data.get("code")
    rc_top = data.get("ret_code", data.get("retCode"))
    rc_sub = d_obj.get("ret_code", d_obj.get("retCode"))
    err_top = data.get("error")
    err_sub = d_obj.get("error")
    msg_str = str(d_obj.get("ret_msg") or d_obj.get("retMsg") or data.get("ret_msg") or data.get("retMsg") or data.get("message") or err_sub or err_top or "").strip()

    if ret_t is not None and str(ret_t) not in ("0",):
        return True, f"retType={ret_t}: {msg_str or str(data)[:120]}"
    if c_val not in (0, "0", 200, "200", None):
        return True, f"code={c_val}: {msg_str or str(data)[:120]}"
    if rc_top not in (0, "0", None):
        return True, f"ret_code={rc_top}: {msg_str or str(data)[:120]}"
    if rc_sub not in (0, "0", None):
        return True, f"ret_code={rc_sub}: {msg_str or str(d_obj)[:120]}"
    if (err_top not in (None, "", 0, False)) or (err_sub not in (None, "", 0, False)):
        return True, f"error: {msg_str or str(err_sub or err_top)[:120]}"
    return False, ""


def _dd_moomoo_get(path: str, query_str: str = "", timeout: float = 4.0, diag_key: str = "") -> dict:
    d_key = diag_key or path
    if _dd_cb_is_open(path):
        return {"_mm_error": True, "detail": "サーキットブレーカー一時遮断中"}
    cfg = _dd_load_moomoo_cfg()
    ak, pk = cfg.get("app_key", ""), cfg.get("private_key", "")
    if not ak or not pk:
        _dd_record_mm_diag(d_key, False, "APIキー未設定")
        return {"_mm_error": True, "detail": "APIキー未設定"}
    try:
        norm_q = _dd_normalize_query(query_str)
        hdrs = _dd_build_moomoo_headers(ak, pk, "GET", path, query_str=norm_q)
        full_url = f"{cfg['base_url']}{path}?{norm_q}" if norm_q else f"{cfg['base_url']}{path}"
        sess = _dd_get_http_session()
        if sess is not None:
            resp = sess.get(full_url, headers=hdrs, timeout=timeout)
            if resp.status_code >= 400:
                eb = (resp.text or "")[:120]
                if resp.status_code in (401, 403, 404):
                    _dd_cb_trip(path, 600.0)
                elif resp.status_code == 429:
                    _dd_cb_trip(path, 60.0)
                _dd_record_mm_diag(d_key, False, f"HTTP {resp.status_code}: {eb or resp.reason}")
                return {"_mm_error": True, "detail": f"HTTP {resp.status_code}: {eb or resp.reason}"}
            data = json.loads(resp.content.decode("utf-8", errors="ignore"))
        else:
            req = urllib.request.Request(full_url, headers=hdrs, method="GET")
            try:
                with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
                    data = json.loads(r.read().decode("utf-8", errors="ignore"))
            except urllib.error.HTTPError as he:
                eb = ""
                try:
                    eb = he.read().decode("utf-8", errors="ignore")[:120]
                except Exception:
                    pass
                if he.code in (401, 403, 404):
                    _dd_cb_trip(path, 600.0)
                elif he.code == 429:
                    _dd_cb_trip(path, 60.0)
                _dd_record_mm_diag(d_key, False, f"HTTP {he.code}: {eb or he.reason}")
                return {"_mm_error": True, "detail": f"HTTP {he.code}: {eb or he.reason}"}
        is_err, err_det = _dd_check_moomoo_payload_error(data)
        if is_err:
            _dd_record_mm_diag(d_key, False, f"APIエラー応答: {err_det[:120]}")
            out_err = dict(data) if isinstance(data, dict) else {}
            out_err["_mm_error"] = True
            out_err["detail"] = err_det
            return out_err
        return data if isinstance(data, dict) else {}
    except Exception as e:
        _dd_record_mm_diag(d_key, False, f"{type(e).__name__}: {str(e)[:120]}")
        return {"_mm_error": True, "detail": f"{type(e).__name__}: {str(e)[:120]}"}


def _dd_moomoo_post(path: str, payload: dict, timeout: float = 4.0, diag_key: str = "") -> dict:
    d_key = diag_key or path
    if _dd_cb_is_open(path):
        return {"_mm_error": True, "detail": "サーキットブレーカー一時遮断中"}
    cfg = _dd_load_moomoo_cfg()
    ak, pk = cfg.get("app_key", ""), cfg.get("private_key", "")
    if not ak or not pk:
        _dd_record_mm_diag(d_key, False, "APIキー未設定")
        return {"_mm_error": True, "detail": "APIキー未設定"}
    try:
        body_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        hdrs = _dd_build_moomoo_headers(ak, pk, "POST", path, query_str="", body_bytes=body_bytes)
        hdrs["Content-Type"] = "application/json"
        full_url = f"{cfg['base_url']}{path}"
        sess = _dd_get_http_session()
        if sess is not None:
            resp = sess.post(full_url, data=body_bytes, headers=hdrs, timeout=timeout)
            if resp.status_code >= 400:
                eb = (resp.text or "")[:120]
                if resp.status_code in (401, 403, 404):
                    _dd_cb_trip(path, 600.0)
                elif resp.status_code == 429:
                    _dd_cb_trip(path, 60.0)
                _dd_record_mm_diag(d_key, False, f"HTTP {resp.status_code}: {eb or resp.reason}")
                return {"_mm_error": True, "detail": f"HTTP {resp.status_code}: {eb or resp.reason}"}
            data = json.loads(resp.content.decode("utf-8", errors="ignore"))
        else:
            req = urllib.request.Request(full_url, data=body_bytes, headers=hdrs, method="POST")
            try:
                with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
                    data = json.loads(r.read().decode("utf-8", errors="ignore"))
            except urllib.error.HTTPError as he:
                eb = ""
                try:
                    eb = he.read().decode("utf-8", errors="ignore")[:120]
                except Exception:
                    pass
                if he.code in (401, 403, 404):
                    _dd_cb_trip(path, 600.0)
                elif he.code == 429:
                    _dd_cb_trip(path, 60.0)
                _dd_record_mm_diag(d_key, False, f"HTTP {he.code}: {eb or he.reason}")
                return {"_mm_error": True, "detail": f"HTTP {he.code}: {eb or he.reason}"}
        is_err, err_det = _dd_check_moomoo_payload_error(data)
        if is_err:
            _dd_record_mm_diag(d_key, False, f"APIエラー応答: {err_det[:120]}")
            out_err = dict(data) if isinstance(data, dict) else {}
            out_err["_mm_error"] = True
            out_err["detail"] = err_det
            return out_err
        return data if isinstance(data, dict) else {}
    except Exception as e:
        _dd_record_mm_diag(d_key, False, f"{type(e).__name__}: {str(e)[:120]}")
        return {"_mm_error": True, "detail": f"{type(e).__name__}: {str(e)[:120]}"}


def _dd_to_sym(code: str) -> str:
    fc_u = str(code or "").strip().upper()
    return f"JP.{fc_u.replace('.T', '')}" if fc_u.endswith(".T") else f"US.{fc_u}"


def _dd_can_use_rt(code: str) -> bool:
    cfg = _dd_load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return False
    fc_u = str(code or "").strip().upper()
    return (not fc_u.endswith(".T")) or bool(cfg.get("jp_realtime_enabled", False))


def _dd_parse_moomoo_ts(ts_raw, is_jp: bool):
    if ts_raw is None or ts_raw == "":
        return None
    tz_t = ZoneInfo("Asia/Tokyo" if is_jp else "America/New_York") if ZoneInfo is not None else datetime.timezone(datetime.timedelta(hours=9 if is_jp else -5))
    dt_obj = None
    if isinstance(ts_raw, (int, float)):
        nv = float(ts_raw)
        if nv <= 0:
            return None
        unit_s = "ms" if nv > 1e12 else "s"
        dt_obj = pd.to_datetime(int(nv), unit=unit_s, utc=True, errors="coerce")
    else:
        s_val = str(ts_raw).strip()
        if not s_val:
            return None
        if re.fullmatch(r"\d+(\.\d+)?", s_val):
            nv = float(s_val)
            if nv <= 0:
                return None
            unit_s = "ms" if nv > 1e12 else "s"
            dt_obj = pd.to_datetime(int(nv), unit=unit_s, utc=True, errors="coerce")
        else:
            dt_obj = pd.to_datetime(s_val, errors="coerce")
    if dt_obj is None or pd.isna(dt_obj):
        return None
    if getattr(dt_obj, "tzinfo", None) is None:
        return dt_obj.tz_localize(tz_t)
    return dt_obj.tz_convert(tz_t)


def _dd_fetch_moomoo_klines(code: str, interval: str = "5m", count: int = 370) -> pd.DataFrame:
    cfg = _dd_load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        _dd_record_mm_diag(f"kline_{interval}", False, "APIキー未設定")
        return pd.DataFrame()
    is_jp = code.endswith(".T")
    if is_jp and not cfg.get("jp_realtime_enabled", False):
        _dd_record_mm_diag(f"kline_{interval}", False, "日本株RT設定OFFのためスキップ")
        return pd.DataFrame()
    sym = _dd_to_sym(code)
    ktype = 1 if interval == "1m" else (2 if interval == "1d" else 6)
    num_clamped = min(max(int(count), 10), 370)
    end_s = (_get_market_now(is_jp) + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    data = _dd_moomoo_get(f"/api/v1.0/quote/{sym}/history-kline", query_str=f"end={end_s}&ktype={ktype}&num={num_clamped}", timeout=4.5, diag_key=f"kline_{interval}")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return pd.DataFrame()
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
    klist = d_obj.get("kline_list") or d_obj.get("klineList") or d_obj.get("list") or data.get("kline_list") or data.get("klineList") or []
    if not isinstance(klist, list) or len(klist) < 5:
        _dd_record_mm_diag(f"kline_{interval}", False, f"データ不足 ({sym}: {len(klist) if isinstance(klist, list) else 0}本)")
        return pd.DataFrame()
    vol_prec = int(d_obj.get("volume_precision") or d_obj.get("volumePrecision") or 0)
    vol_div = float(10 ** vol_prec) if vol_prec > 0 else 1.0
    rows, idx_list = [], []
    for item in klist:
        if not isinstance(item, dict):
            continue
        ts_raw = item.get("time") if item.get("time") is not None else (item.get("time_key") if item.get("time_key") is not None else (item.get("timeKey") if item.get("timeKey") is not None else item.get("timestamp")))
        dt_obj = _dd_parse_moomoo_ts(ts_raw, is_jp)
        if dt_obj is None or pd.isna(dt_obj):
            continue
        c_v = float(item.get("close") or 0.0)
        if c_v <= 0:
            continue
        o_v = float(item.get("open") or c_v)
        h_v = float(item.get("high") or c_v)
        l_v = float(item.get("low") or c_v)
        v_v = max(float(item.get("volume") or 0.0) / vol_div, 0.0)
        idx_list.append(dt_obj)
        rows.append({"Open": o_v, "High": h_v, "Low": l_v, "Close": c_v, "Volume": v_v})
    if len(rows) < 5:
        _dd_record_mm_diag(f"kline_{interval}", False, f"有効足不足 ({sym}: {len(rows)}本)")
        return pd.DataFrame()
    df_mm = pd.DataFrame(rows, index=pd.DatetimeIndex(idx_list))
    df_mm = df_mm[~df_mm.index.duplicated(keep="last")].sort_index()
    _dd_record_mm_diag(f"kline_{interval}", True, f"{len(df_mm)}本取得 ({sym})")
    return df_mm


def _dd_parse_moomoo_news_pub(pub_s) -> tuple:
    if pub_s is None or pub_s == "":
        return "", ""
    try:
        dp = None
        if isinstance(pub_s, (int, float)):
            nv = float(pub_s)
            if nv > 1e9:
                unit_s = "ms" if nv > 1e12 else "s"
                dp = pd.to_datetime(int(nv), unit=unit_s, utc=True, errors="coerce")
        else:
            s_val = str(pub_s).strip()
            if re.fullmatch(r"\d+(\.\d+)?", s_val):
                nv = float(s_val)
                if nv > 1e9:
                    unit_s = "ms" if nv > 1e12 else "s"
                    dp = pd.to_datetime(int(nv), unit=unit_s, utc=True, errors="coerce")
            else:
                dp = pd.to_datetime(s_val, errors="coerce")
        if dp is not None and not pd.isna(dp):
            dp_utc = dp.tz_localize(datetime.timezone.utc) if getattr(dp, "tzinfo", None) is None else dp.tz_convert(datetime.timezone.utc)
            return email.utils.format_datetime(dp_utc.to_pydatetime()), dp_utc.strftime("%m/%d %H:%M")
    except Exception:
        pass
    return "", str(pub_s)[:16]


def _dd_query_moomoo_news_once(kw_str: str, max_items: int) -> tuple:
    q_str = f"keyword={urllib.parse.quote(str(kw_str))}&limit={int(max_items)}"
    data = _dd_moomoo_get("/api/v1.0/news/search", query_str=q_str, timeout=3.8, diag_key=f"news_{str(kw_str)[:16]}")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return [], True
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
    raw_l = d_obj.get("items") or d_obj.get("list") or d_obj.get("news_list") or d_obj.get("newsList") or data.get("items") or data.get("list") or []
    if not isinstance(raw_l, list):
        return [], False
    out = []
    pub_keys = ("pub_time", "pubTime", "publish_time", "published_at", "timestamp", "time", "created_at")
    for it in raw_l[:int(max_items)]:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or it.get("headline") or "").strip()
        if not title:
            continue
        pub_s = None
        for pk in pub_keys:
            if it.get(pk) is not None and str(it.get(pk)).strip() != "":
                pub_s = it.get(pk)
                break
        pub_raw, pub_disp = _dd_parse_moomoo_news_pub(pub_s)
        out.append({
            "title": title,
            "link": str(it.get("url") or it.get("link") or "https://www.moomoo.com/").strip(),
            "source": f"moomoo({it.get('source') or 'Wire'})",
            "pub": pub_disp or "時刻不明",
            "pub_raw": pub_raw,
            "lang": "EN" if re.search(r"[A-Za-z]{4,}", title) else "JP",
        })
    return out, False


def _dd_fetch_moomoo_news_items(short_code: str, fallback_kw: str = "", max_items: int = 8) -> list:
    cfg = _dd_load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        _dd_record_mm_diag("news_search", False, "APIキー未設定")
        return []
    kw1 = str(short_code or "").strip()
    kw2 = str(fallback_kw or "").strip()
    if not kw1 and not kw2:
        return []
    try:
        used_kw = kw1 or kw2
        out, had_err = _dd_query_moomoo_news_once(used_kw, max_items)
        if had_err:
            return []
        if not out and kw1 and kw2 and kw2 != kw1:
            used_kw = kw2
            out, had_err2 = _dd_query_moomoo_news_once(used_kw, max_items)
            if had_err2:
                return []
        _dd_record_mm_diag(f"news_{used_kw[:16] or 'search'}", True, f"{len(out)}件取得 (kw={used_kw[:24]})")
        return out
    except Exception as e:
        _dd_record_mm_diag("news_search", False, f"{type(e).__name__} (kw={kw1[:18]}): {str(e)[:120]}")
        return []


@st.cache_data(ttl=3600)
def _dd_fetch_moomoo_market_earnings_map(mkt: str) -> dict:
    cfg = _dd_load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return {}
    mkt_u = str(mkt or "US").strip().upper()
    today_d = datetime.date.today()
    start_s = today_d.strftime("%Y-%m-%d")
    end_s = (today_d + datetime.timedelta(days=90)).strftime("%Y-%m-%d")
    cal = _dd_moomoo_get("/api/v1.0/quote/earnings-calendar", query_str=f"market={mkt_u}&start={start_s}&end={end_s}", timeout=3.8, diag_key=f"earnings_cal_{mkt_u}")
    if not isinstance(cal, dict) or cal.get("_mm_error"):
        return {}
    c_obj = cal.get("data") if isinstance(cal.get("data"), dict) else {}
    ev_list = c_obj.get("items") or c_obj.get("list") or c_obj.get("earnings_list") or c_obj.get("earningsList") or cal.get("items") or cal.get("list") or []
    if not isinstance(ev_list, list):
        return {}
    out_map = {}
    for ev in ev_list:
        if not isinstance(ev, dict):
            continue
        ev_sym = str(ev.get("symbol") or ev.get("code") or "").strip().upper()
        if not ev_sym:
            continue
        ds = str(ev.get("date") or ev.get("earnings_date") or ev.get("earningsDate") or "")[:10]
        if not ds:
            continue
        ts = pd.to_datetime(ds, errors="coerce")
        if ts is None or pd.isna(ts) or ts.date() < today_d:
            continue
        days_diff = int((ts.date() - today_d).days)
        for k_s in (ev_sym, ev_sym.replace("US.", "").replace("JP.", ""), f"{ev_sym.replace('JP.', '')}.T" if ev_sym.startswith("JP.") else ev_sym):
            if k_s not in out_map or days_diff < out_map[k_s]:
                out_map[k_s] = days_diff
    return out_map


@st.cache_data(ttl=25)
def _dd_fetch_moomoo_snapshot(code: str) -> dict:
    if not _dd_can_use_rt(code):
        return {}
    sym = _dd_to_sym(code)
    data = _dd_moomoo_post("/api/v1.0/quote/snapshot", {"code_list": [sym]}, timeout=3.8, diag_key="snapshot")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
    s_list = d_obj.get("snapshot_list") or d_obj.get("snapshotList") or d_obj.get("list") or data.get("snapshot_list") or data.get("snapshotList") or []
    if not isinstance(s_list, list) or not s_list or not isinstance(s_list[0], dict):
        return {}
    s0 = s_list[0]

    def _f(keys):
        for k in keys:
            v = s0.get(k)
            if v is not None and str(v).strip() != "":
                try:
                    fv = float(v)
                    if math.isfinite(fv):
                        return fv
                except Exception:
                    pass
        return None

    out = {
        "symbol": sym,
        "last_price": _f(["last_price", "lastPrice", "cur_price", "curPrice", "price", "close"]),
        "volume": _f(["volume", "vol"]),
        "turnover": _f(["turnover", "amount"]),
        "turnover_rate": _f(["turnover_rate", "turnoverRate"]),
        "pre_price": _f(["pre_price", "preMarketPrice", "pre_market_price"]),
        "pre_volume": _f(["pre_volume", "preMarketVolume", "pre_market_volume"]),
        "after_price": _f(["after_price", "afterMarketPrice", "after_market_price"]),
        "after_volume": _f(["after_volume", "afterMarketVolume", "after_market_volume"]),
        "pe_ratio": _f(["pe_ratio", "peRatio", "pe_ttm", "trailingPE"]),
        "pb_ratio": _f(["pb_ratio", "pbRatio", "pb", "priceToBook"]),
        "roe": _f(["roe", "returnOnEquity"]),
        "market_cap": _f(["market_cap", "marketCap", "total_market_val"]),
        "short_ratio": _f(["short_ratio", "shortRatio", "shortPercentOfFloat"]),
    }
    clean = {k: v for k, v in out.items() if v is not None}
    if clean:
        _dd_record_mm_diag("snapshot", True, f"取得成功 ({sym}: px={clean.get('last_price') or '-'}, turnRate={clean.get('turnover_rate') or '-'})")
    return clean


@st.cache_data(ttl=45)
def _dd_fetch_moomoo_capital_dist(code: str) -> dict:
    if not _dd_can_use_rt(code):
        return {}
    sym = _dd_to_sym(code)
    data = _dd_moomoo_get(f"/api/v1.0/quote/{sym}/capital-distribution", query_str="", timeout=3.8, diag_key="capital_dist")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
    if not isinstance(d_obj, dict):
        return {}

    def _fv(keys):
        for k in keys:
            if d_obj.get(k) is not None and str(d_obj.get(k)).strip() != "":
                try:
                    return float(d_obj[k])
                except Exception:
                    pass
        return 0.0

    sup_in = _fv(["capital_in_super", "capitalInSuper", "super_in", "superIn"])
    sup_out = _fv(["capital_out_super", "capitalOutSuper", "super_out", "superOut"])
    big_in = _fv(["capital_in_big", "capitalInBig", "big_in", "bigIn"])
    big_out = _fv(["capital_out_big", "capitalOutBig", "big_out", "bigOut"])
    mid_in = _fv(["capital_in_mid", "capitalInMid", "mid_in", "midIn"])
    mid_out = _fv(["capital_out_mid", "capitalOutMid", "mid_out", "midOut"])
    sml_in = _fv(["capital_in_small", "capitalInSmall", "small_in", "smallIn"])
    sml_out = _fv(["capital_out_small", "capitalOutSmall", "small_out", "smallOut"])
    tot_v = (sup_in + sup_out) + (big_in + big_out) + (mid_in + mid_out) + (sml_in + sml_out)
    if tot_v <= 0:
        return {}
    sup_net = sup_in - sup_out
    big_net = big_in - big_out
    mid_net = mid_in - mid_out
    sml_net = sml_in - sml_out
    inst_net = sup_net + big_net
    big_net_ratio = float(np.clip(inst_net / max(tot_v, 1.0), -1.0, 1.0))
    _dd_record_mm_diag("capital_dist", True, f"取得成功 ({sym}: 特大+大口純流入={inst_net:+,.0f}, 比率={big_net_ratio*100:+.1f}%)")
    return {
        "symbol": sym,
        "super_net": sup_net,
        "big_net": big_net,
        "mid_net": mid_net,
        "small_net": sml_net,
        "inst_net": inst_net,
        "big_net_ratio": round(big_net_ratio, 4),
        "total_turnover": tot_v,
    }


@st.cache_data(ttl=10)
def _dd_fetch_moomoo_orderbook(code: str) -> dict:
    # TASK 6-1: 実測応答キー `list`（気配ペア / side付き / 価格比較）を完全パース
    if not _dd_can_use_rt(code):
        return {}
    sym = _dd_to_sym(code)
    data = _dd_moomoo_post("/api/v1.0/quote/order-book", {"code": sym, "num": 10}, timeout=3.5, diag_key="orderbook")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
    if not isinstance(d_obj, dict):
        return {}
    asks_raw = d_obj.get("ask_list") or d_obj.get("askList") or d_obj.get("ask") or []
    bids_raw = d_obj.get("bid_list") or d_obj.get("bidList") or d_obj.get("bid") or []

    asks, bids = [], []
    if not asks_raw and not bids_raw and isinstance(d_obj.get("list"), list):
        raw_list = d_obj["list"]
        unclassified = []
        for it in raw_list[:20]:
            if not isinstance(it, dict):
                continue
            ap = it.get("ask_price", it.get("askPrice"))
            bp = it.get("bid_price", it.get("bidPrice"))
            if ap is not None or bp is not None:
                if ap is not None and float(ap or 0.0) > 0:
                    asks.append({"price": float(ap), "volume": max(float(it.get("ask_volume") or it.get("askVolume") or it.get("ask_vol") or 0.0), 0.0), "count": int(it.get("ask_order_count") or it.get("ask_num") or 0)})
                if bp is not None and float(bp or 0.0) > 0:
                    bids.append({"price": float(bp), "volume": max(float(it.get("bid_volume") or it.get("bidVolume") or it.get("bid_vol") or 0.0), 0.0), "count": int(it.get("bid_order_count") or it.get("bid_num") or 0)})
                continue
            px = float(it.get("price") or 0.0)
            vol = max(float(it.get("volume") or it.get("vol") or 0.0), 0.0)
            cnt = int(it.get("order_count") or it.get("orderCount") or it.get("num") or 0)
            if px <= 0:
                continue
            side_s = str(it.get("side") or it.get("direction") or it.get("type") or "").upper().strip()
            if side_s in ("ASK", "SELL", "1", "S"):
                asks.append({"price": px, "volume": vol, "count": cnt})
            elif side_s in ("BID", "BUY", "2", "B"):
                bids.append({"price": px, "volume": vol, "count": cnt})
            else:
                unclassified.append({"price": px, "volume": vol, "count": cnt})
        if not asks and not bids and unclassified:
            px_vals = sorted([x["price"] for x in unclassified])
            mid_px = (px_vals[0] + px_vals[-1]) * 0.5
            for uc in unclassified:
                if uc["price"] >= mid_px:
                    asks.append(uc)
                else:
                    bids.append(uc)
    else:
        for a in (asks_raw if isinstance(asks_raw, list) else [])[:10]:
            if not isinstance(a, dict):
                continue
            px = float(a.get("price") or 0.0)
            vol = max(float(a.get("volume") or a.get("vol") or 0.0), 0.0)
            cnt = int(a.get("order_count") or a.get("orderCount") or a.get("num") or 0)
            if px > 0:
                asks.append({"price": px, "volume": vol, "count": cnt})
        for b in (bids_raw if isinstance(bids_raw, list) else [])[:10]:
            if not isinstance(b, dict):
                continue
            px = float(b.get("price") or 0.0)
            vol = max(float(b.get("volume") or b.get("vol") or 0.0), 0.0)
            cnt = int(b.get("order_count") or b.get("orderCount") or b.get("num") or 0)
            if px > 0:
                bids.append({"price": px, "volume": vol, "count": cnt})

    if not asks and not bids:
        return {}

    asks.sort(key=lambda x: x["price"])
    bids.sort(key=lambda x: x["price"], reverse=True)
    asks, bids = asks[:10], bids[:10]

    ask_vol_sum = sum(x["volume"] for x in asks)
    bid_vol_sum = sum(x["volume"] for x in bids)
    max_ask_item = max(asks, key=lambda x: x["volume"]) if asks else None
    max_bid_item = max(bids, key=lambda x: x["volume"]) if bids else None
    wall_ask_px = float(max_ask_item["price"]) if max_ask_item else 0.0
    max_ask_v = float(max_ask_item["volume"]) if max_ask_item else 0.0
    wall_bid_px = float(max_bid_item["price"]) if max_bid_item else 0.0
    max_bid_v = float(max_bid_item["volume"]) if max_bid_item else 0.0

    tot_v = bid_vol_sum + ask_vol_sum
    obi = round(float(np.clip((bid_vol_sum - ask_vol_sum) / max(tot_v, 1.0), -1.0, 1.0)), 3)
    best_ask = asks[0]["price"] if asks else 0.0
    best_bid = bids[0]["price"] if bids else 0.0
    spread_abs = round(max(0.0, best_ask - best_bid), 4) if (best_ask > 0 and best_bid > 0) else 0.0
    spread_pct = round((spread_abs / max(best_ask, 1e-4)) * 100.0, 3) if (best_ask > 0 and spread_abs > 0) else 0.0
    bid_share_pct = round((bid_vol_sum / max(tot_v, 1.0)) * 100.0, 1)

    _dd_record_mm_diag("orderbook", True, f"取得成功 ({sym}: OBI={obi:+.2f}, 買厚={bid_share_pct:.0f}%, 売壁={wall_ask_px}, 買支={wall_bid_px})")
    return {
        "symbol": sym,
        "asks": asks,
        "bids": bids,
        "ask_vol_total": ask_vol_sum,
        "bid_vol_total": bid_vol_sum,
        "bid_share_pct": bid_share_pct,
        "obi": obi,
        "spread_abs": spread_abs,
        "spread_pct": spread_pct,
        "wall_ask_px": wall_ask_px,
        "wall_ask_vol": max_ask_v,
        "wall_bid_px": wall_bid_px,
        "wall_bid_vol": max_bid_v,
    }


@st.cache_data(ttl=10)
def _dd_fetch_moomoo_ticker_cvd(code: str) -> dict:
    # TASK 6-4: 閉場・ティック待機中（last_close等のみ返却）をエラー扱いにせず正常記録
    if not _dd_can_use_rt(code):
        return {}
    sym = _dd_to_sym(code)
    data = _dd_moomoo_get(f"/api/v1.0/quote/{sym}/rt-ticker", query_str="num=300", timeout=3.5, diag_key="ticker_cvd")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
    tlist = d_obj.get("ticker_list") or d_obj.get("tickerList") or d_obj.get("list") or d_obj.get("items") or []
    if not isinstance(tlist, list) or not tlist:
        if isinstance(d_obj, dict) and (d_obj.get("last_close") is not None or d_obj.get("code")):
            lc_val = d_obj.get("last_close", "-")
            _dd_record_mm_diag("ticker_cvd", True, f"閉場/ティック待機中 ({sym}: last_close={lc_val})")
        return {}

    buy_vol, sell_vol, real_cvd = 0.0, 0.0, 0.0
    vols_arr = []
    for it in tlist:
        if not isinstance(it, dict):
            continue
        vol = max(float(it.get("volume") or it.get("vol") or 0.0), 0.0)
        if vol <= 0:
            continue
        vols_arr.append(vol)
        d_tok = str(it.get("ticker_direction") or it.get("tickerDirection") or it.get("dir") or it.get("direction") or "").upper().strip()
        if d_tok in ("1", "B", "BUY", "ASK", "UP", "DIRECTION_BUY", "TICKER_DIRECTION_BUY") or d_tok.endswith(("_BUY", "_ASK")):
            buy_vol += vol
            real_cvd += vol
        elif d_tok in ("2", "S", "SELL", "BID", "DOWN", "DIRECTION_SELL", "TICKER_DIRECTION_SELL") or d_tok.endswith(("_SELL", "_BID")):
            sell_vol += vol
            real_cvd -= vol

    tot_v = buy_vol + sell_vol
    if tot_v <= 0:
        return {}
    buy_ratio_pct = round((buy_vol / tot_v) * 100.0, 1)
    avg_v = float(np.mean(vols_arr)) if vols_arr else 0.0
    whale_prints = sum(1 for vv in vols_arr if avg_v > 0 and vv >= avg_v * 5.0)
    _dd_record_mm_diag("ticker_cvd", True, f"取得成功 ({sym}: 買成行={buy_ratio_pct:.1f}%, CVD={real_cvd:+,.0f}, 大口成行={whale_prints}件)")
    return {
        "symbol": sym,
        "buy_vol": buy_vol,
        "sell_vol": sell_vol,
        "buy_ratio_pct": buy_ratio_pct,
        "real_cvd": round(real_cvd, 1),
        "whale_prints": int(whale_prints),
        "n_ticks": len(vols_arr),
    }


def _flatten_option_chain_obj(raw_oc) -> list:
    """TASK 6-2: option_chain が配列 / 日付キー辞書 / call・putネスト辞書のいずれでもフラットな契約リストへ展開する"""
    flat = []
    if isinstance(raw_oc, list):
        for item in raw_oc:
            if isinstance(item, dict):
                if "call" in item or "put" in item:
                    st_p = item.get("strike_price") or item.get("strike") or item.get("strikePrice")
                    exp_t = item.get("strike_time") or item.get("expire_time") or item.get("expiration")
                    for side_k, side_lbl in (("call", "CALL"), ("put", "PUT")):
                        sub_c = item.get(side_k)
                        if isinstance(sub_c, dict):
                            cp = dict(sub_c)
                            cp.setdefault("option_type", side_lbl)
                            if st_p is not None: cp.setdefault("strike_price", st_p)
                            if exp_t is not None: cp.setdefault("strike_time", exp_t)
                            flat.append(cp)
                else:
                    flat.append(item)
    elif isinstance(raw_oc, dict):
        for k, v in raw_oc.items():
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, dict):
                        cp = dict(item)
                        if re.match(r"^\d{4}-\d{2}-\d{2}", str(k)):
                            cp.setdefault("strike_time", str(k)[:10])
                        elif str(k).upper() in ("CALL", "CALLS", "PUT", "PUTS"):
                            cp.setdefault("option_type", "CALL" if "CALL" in str(k).upper() else "PUT")
                        flat.append(cp)
            elif isinstance(v, dict):
                nested = _flatten_option_chain_obj(v)
                for item in nested:
                    if re.match(r"^\d{4}-\d{2}-\d{2}", str(k)):
                        item.setdefault("strike_time", str(k)[:10])
                    flat.append(item)
    return flat


@st.cache_data(ttl=600)
def _dd_fetch_moomoo_option_summary(code: str, spot_px: float = 0.0) -> dict:
    # TASK 6-2: 最優先キーに `option_chain` を追加
    fc_u = str(code or "").strip().upper()
    if fc_u.endswith(".T") or not _dd_can_use_rt(fc_u):
        return {}
    sym = _dd_to_sym(fc_u)
    data = _dd_moomoo_get(f"/api/v1.0/quote/{sym}/option-chain", query_str="", timeout=4.2, diag_key="option_chain")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
    raw_oc = d_obj.get("option_chain")
    if raw_oc is None:
        raw_oc = d_obj.get("optionChain") or d_obj.get("option_list") or d_obj.get("optionList") or d_obj.get("list") or d_obj.get("items") or []
    olist = _flatten_option_chain_obj(raw_oc)
    if not olist:
        return {}

    exp_dates = sorted({str(o.get("strike_time") or o.get("expire_time") or o.get("expiration") or "")[:10] for o in olist if isinstance(o, dict) and (o.get("strike_time") or o.get("expire_time") or o.get("expiration"))})
    nearest_exp = exp_dates[0] if exp_dates else ""
    filtered_opts = [o for o in olist if isinstance(o, dict) and (not nearest_exp or str(o.get("strike_time") or o.get("expire_time") or o.get("expiration") or "").startswith(nearest_exp))]
    if not filtered_opts:
        return {}

    put_vol, call_vol, put_oi, call_oi = 0.0, 0.0, 0.0, 0.0
    atm_ivs, all_ivs, strike_ivs = [], [], []
    strikes_map = {}

    for o in filtered_opts:
        t_str = str(o.get("option_type") or o.get("optionType") or o.get("type") or o.get("side") or "").upper()
        is_put = ("PUT" in t_str or t_str == "P")
        v_o = max(float(o.get("volume") or o.get("vol") or 0.0), 0.0)
        oi_o = max(float(o.get("open_interest") or o.get("openInterest") or o.get("oi") or 0.0), 0.0)
        iv_o = float(o.get("implied_volatility") or o.get("impliedVolatility") or o.get("iv") or 0.0)
        st_o = float(o.get("strike_price") or o.get("strikePrice") or o.get("strike") or 0.0)
        if iv_o > 0:
            iv_pct = iv_o * 100.0 if iv_o <= 3.0 else iv_o
            all_ivs.append(iv_pct)
            if st_o > 0:
                strike_ivs.append((abs(st_o - spot_px), iv_pct))
                if spot_px > 0 and abs(st_o - spot_px) / spot_px <= 0.05:
                    atm_ivs.append(iv_pct)
        if is_put:
            put_vol += v_o; put_oi += oi_o
        else:
            call_vol += v_o; call_oi += oi_o
        if st_o > 0:
            strikes_map.setdefault(st_o, {"call_oi": 0.0, "put_oi": 0.0})
            if is_put: strikes_map[st_o]["put_oi"] += oi_o
            else: strikes_map[st_o]["call_oi"] += oi_o

    pcr_vol = round(put_vol / call_vol, 2) if call_vol > 0 else None
    pcr_oi = round(put_oi / call_oi, 2) if call_oi > 0 else None
    if atm_ivs:
        atm_iv = round(float(np.mean(atm_ivs)), 1)
        atm_iv_is_atm = True
    elif spot_px > 0 and strike_ivs:
        strike_ivs.sort(key=lambda x: x[0])
        nearest2 = [iv_v for _, iv_v in strike_ivs[:2]]
        atm_iv = round(float(np.mean(nearest2)), 1)
        atm_iv_is_atm = True
    elif all_ivs:
        atm_iv = round(float(np.mean(all_ivs)), 1)
        atm_iv_is_atm = False
    else:
        atm_iv = 0.0
        atm_iv_is_atm = False

    max_pain_px = 0.0
    if strikes_map:
        st_list = sorted(strikes_map.keys())
        min_pain = float("inf")
        for cand_s in st_list:
            pain = 0.0
            for k_s, oi_d in strikes_map.items():
                if cand_s > k_s:
                    pain += (cand_s - k_s) * oi_d["call_oi"]
                if cand_s < k_s:
                    pain += (k_s - cand_s) * oi_d["put_oi"]
            if pain < min_pain:
                min_pain, max_pain_px = pain, cand_s

    _dd_record_mm_diag("option_chain", True, f"取得成功 ({sym}: PCR_V={pcr_vol}, IV={atm_iv}%, MaxPain={max_pain_px})")
    return {
        "symbol": sym,
        "expiration": nearest_exp or "-",
        "pcr_vol": pcr_vol,
        "pcr_oi": pcr_oi,
        "atm_iv": atm_iv,
        "atm_iv_is_atm": bool(atm_iv_is_atm),
        "max_pain_px": round(max_pain_px, 2),
    }


@st.cache_data(ttl=60)
def _dd_fetch_moomoo_market_state() -> dict:
    cfg = _dd_load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return {}
    data = _dd_moomoo_post("/api/v1.0/quote/market-state", {"code_list": ["US.NVDA", "JP.7203"]}, timeout=3.5, diag_key="market_state")
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
    if not isinstance(d_obj, dict):
        return {}
    us_st = str(d_obj.get("market_us") or d_obj.get("US") or d_obj.get("us_state") or "").strip()
    jp_st = str(d_obj.get("market_jp") or d_obj.get("JP") or d_obj.get("jp_state") or "").strip()
    if not us_st and not jp_st:
        st_list = d_obj.get("market_state_list") or d_obj.get("marketStateList") or d_obj.get("state_list") or d_obj.get("list") or []
        if isinstance(st_list, list):
            for item in st_list:
                if not isinstance(item, dict):
                    continue
                mkt_k = str(item.get("code") or item.get("symbol") or item.get("market") or "").upper()
                st_v = str(item.get("market_state") or item.get("marketState") or item.get("state") or "").strip()
                if mkt_k.startswith("US.") or "US" in mkt_k:
                    us_st = st_v
                elif mkt_k.startswith("JP.") or "JP" in mkt_k:
                    jp_st = st_v
    if us_st or jp_st:
        _dd_record_mm_diag("market_state", True, f"US={us_st or '-'} / JP={jp_st or '-'}")
        return {"US": us_st, "JP": jp_st}
    return {}


def _dd_enrich_static_from_moomoo(code: str, info: dict, earnings_hist: list, next_earnings_days):
    info_cp = dict(info or {})
    snap = _dd_fetch_moomoo_snapshot(code)
    if isinstance(snap, dict) and snap:
        if snap.get("pe_ratio") is not None and float(snap["pe_ratio"]) > 0:
            info_cp["trailingPE"] = float(snap["pe_ratio"])
        if snap.get("pb_ratio") is not None and float(snap["pb_ratio"]) > 0:
            info_cp["priceToBook"] = float(snap["pb_ratio"])
        if snap.get("roe") is not None:
            rv = float(snap["roe"])
            info_cp["returnOnEquity"] = rv / 100.0 if abs(rv) > 1.5 else rv
        if snap.get("short_ratio") is not None and float(snap["short_ratio"]) >= 0:
            info_cp["shortRatio"] = float(snap["short_ratio"])
        if snap.get("market_cap") is not None and float(snap["market_cap"]) > 0:
            info_cp["marketCap"] = float(snap["market_cap"])

    cfg = _dd_load_moomoo_cfg()
    if cfg.get("app_key") and cfg.get("private_key") and next_earnings_days is None:
        try:
            fc_u = str(code or "").strip().upper()
            is_jp = fc_u.endswith(".T")
            sym = _dd_to_sym(fc_u)
            code4 = fc_u.replace(".T", "")
            mkt = "JP" if is_jp else "US"
            emap = _dd_fetch_moomoo_market_earnings_map(mkt)
            for k_c in (sym, code4, fc_u):
                if k_c in emap:
                    next_earnings_days = emap[k_c]
                    break
        except Exception:
            pass
    return info_cp, earnings_hist, next_earnings_days


def _extract_core_corp_token(corp_name: str, short_code: str) -> str:
    for tk in (re.sub(r"[^A-Za-z0-9\-]", "", t) for t in str(corp_name).split()):
        if len(tk) >= 3 and tk.upper() not in GENERIC_CORP_TOKENS:
            return tk
    return short_code


@st.cache_data(ttl=900)
def _load_macro_daily_base() -> dict:
    out = {}
    try:
        raw = yf.download([v[0] for v in MACRO_TICKERS.values()], period="6mo", interval="1d", group_by="ticker", threads=True, progress=False, timeout=8.0)
        for k, (tk, label) in MACRO_TICKERS.items():
            try:
                df_m = raw[tk].dropna(subset=["Close"]) if isinstance(raw.columns, pd.MultiIndex) else raw.dropna(subset=["Close"])
                if len(df_m) >= 2:
                    cl = df_m["Close"].copy()
                    cl.index = pd.to_datetime(cl.index).tz_localize(None).normalize()
                    cl = cl[~cl.index.duplicated(keep="last")]
                    lc, pc = float(cl.iloc[-1]), float(cl.iloc[-2])
                    out[k] = {"label": label, "last": lc, "prev_close": pc, "diff_pct": round((lc - pc) / max(abs(pc), 1e-4) * 100.0, 2), "series": cl, "is_rt": False}
            except Exception:
                pass
    except Exception:
        pass
    return out


@st.cache_data(ttl=13)
def _load_macro_rt_quotes(is_jp: bool = True) -> dict:
    rt_map = {}
    try:
        m_now = _get_market_now(is_jp)
        today_str = m_now.strftime("%Y-%m-%d")
        close_hm = "15:30" if is_jp else "16:00"
        raw_rt = yf.download([MACRO_TICKERS[k][0] for k in INTRADAY_RT_MACRO_KEYS if k in MACRO_TICKERS], period="5d", interval="5m", group_by="ticker", prepost=True, threads=True, progress=False, timeout=5.0)
        for k in INTRADAY_RT_MACRO_KEYS:
            tk = MACRO_TICKERS[k][0]
            try:
                df_rt = raw_rt[tk].dropna(subset=["Close"]) if isinstance(raw_rt.columns, pd.MultiIndex) else raw_rt.dropna(subset=["Close"])
                if df_rt.empty or float(df_rt["Close"].iloc[-1]) <= 0:
                    continue
                rl = float(df_rt["Close"].iloc[-1])
                ref_c = None
                try:
                    idx_dt = _convert_5m_index_to_market_tz(df_rt, is_jp)
                    d_arr = idx_dt.strftime("%Y-%m-%d")
                    hm_arr = idx_dt.strftime("%H:%M")
                    c_arr = df_rt["Close"].values.astype(float)
                    prev_days = sorted({d for d in d_arr if d < today_str})
                    if prev_days:
                        prev_d = prev_days[-1]
                        mask = (d_arr == prev_d) & (hm_arr <= close_hm)
                        if np.any(mask):
                            cand_c = float(c_arr[mask][-1])
                            if cand_c > 0 and math.isfinite(cand_c):
                                ref_c = cand_c
                except Exception:
                    ref_c = None
                rt_map[k] = {"last": rl, "ref_close": ref_c}
            except Exception:
                pass
    except Exception:
        pass
    return rt_map


def _load_macro_data(is_jp: bool = True) -> dict:
    base, rt_map, out = _load_macro_daily_base(), _load_macro_rt_quotes(is_jp), {}
    for k, item in base.items():
        cp = dict(item)
        if k in rt_map and isinstance(rt_map[k], dict):
            rl = float(rt_map[k].get("last") or 0.0)
            ref_c = rt_map[k].get("ref_close")
            base_ref = float(ref_c) if (ref_c is not None and float(ref_c) > 0) else float(cp.get("prev_close", 0.0))
            if rl > 0 and base_ref > 0:
                cp.update({"last": rl, "prev_close": base_ref, "diff_pct": round((rl - base_ref) / max(abs(base_ref), 1e-4) * 100.0, 2), "is_rt": True})
        out[k] = cp
    return out


def _load_us_premarket_quote(code: str) -> dict:
    if not code or code.endswith(".T"):
        return {"valid": False}
    try:
        snap = _dd_fetch_moomoo_snapshot(code)
        if isinstance(snap, dict) and snap.get("pre_price") is not None and float(snap["pre_price"]) > 0:
            return {
                "valid": True,
                "pm_px": round(float(snap["pre_price"]), 2),
                "pm_vol": float(snap.get("pre_volume") or 0.0),
                "source": "moomoo",
            }
    except Exception:
        pass
    try:
        df_pm = yf.Ticker(code).history(period="1d", interval="1m", prepost=True, auto_adjust=True)
        if df_pm is None or df_pm.empty or "Close" not in df_pm.columns:
            return {"valid": False}
        df_pm = df_pm.dropna(subset=["Close"])
        if df_pm.empty:
            return {"valid": False}
        idx_et = _convert_5m_index_to_market_tz(df_pm, is_jp=False)
        today_et = _get_market_now(is_jp=False).strftime("%Y-%m-%d")
        d_arr = idx_et.strftime("%Y-%m-%d")
        mins_arr = idx_et.hour * 60 + idx_et.minute
        mask = (d_arr == today_et) & (mins_arr >= 240) & (mins_arr < 570)
        if not np.any(mask):
            return {"valid": False}
        sub = df_pm.iloc[mask]
        pm_px = float(sub["Close"].iloc[-1])
        pm_vol = float(np.maximum(sub["Volume"].values.astype(float), 0.0).sum()) if "Volume" in sub.columns else 0.0
        if pm_px > 0 and math.isfinite(pm_px):
            return {"valid": True, "pm_px": round(pm_px, 2), "pm_vol": pm_vol, "source": "yfinance"}
    except Exception:
        pass
    return {"valid": False}


@st.cache_data(ttl=13)
def _load_benchmark_5m(is_jp: bool) -> pd.DataFrame:
    for b_tk in (["1306.T", "^N225"] if is_jp else ["QQQ", "SPY"]):
        try:
            df_b = yf.Ticker(b_tk).history(period="60d", interval="5m", auto_adjust=True)
            if df_b is not None and len(df_b) >= 40:
                return df_b.dropna(subset=["Close"]).copy()
        except Exception:
            continue
    return pd.DataFrame()


@st.cache_data(ttl=3600)
def _fetch_jp_holders(code4: str) -> list:
    holders = []
    try:
        req = urllib.request.Request(f"https://kabutan.jp/stock/holder?code={urllib.parse.quote(code4)}", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4.0, context=ssl.create_default_context()) as r:
            page = r.read().decode("utf-8", errors="ignore")
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.DOTALL):
            tds = [re.sub(r"<[^>]+>", "", td).strip() for td in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.DOTALL)]
            if len(tds) >= 3:
                mp, ms, nm = re.search(r"([0-9]+\.[0-9]+)", tds[1].replace("%", "")), re.search(r"([0-9,]+)", tds[2]), html.unescape(tds[0]).strip()
                if mp and nm and not any(x in nm for x in ("株主名", "合計", "順位")):
                    pv = float(mp.group(1))
                    if 0.1 <= pv <= 99.0:
                        holders.append({"holder": nm, "pct": pv, "shares": int(ms.group(1).replace(",", "")) * 1000 if ms else 0})
            if len(holders) >= 10:
                break
    except Exception:
        pass
    return holders


@st.cache_data(ttl=1800)
def _load_stock_static_fast(code: str) -> dict:
    try:
        d = yf.Ticker(code).history(period="1y", interval="1d", auto_adjust=True)
        if d is not None and not d.empty:
            d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
            d = d[~d.index.duplicated(keep="last")]
        return {"df_1d": d if d is not None else pd.DataFrame()}
    except Exception:
        return {"df_1d": pd.DataFrame()}


@st.cache_data(ttl=1800)
def _load_stock_static_heavy(code: str) -> dict:
    def _get_info():
        try:
            return yf.Ticker(code).info or {}
        except Exception:
            return {}

    def _get_earnings():
        eh, ned = [], None
        try:
            ed = yf.Ticker(code).earnings_dates
            if ed is not None and not ed.empty:
                today_d, future_days = datetime.date.today(), []
                for idx_dt, row in ed.head(12).iterrows():
                    dt_obj = idx_dt.date() if hasattr(idx_dt, "date") else None
                    if dt_obj and dt_obj >= today_d:
                        future_days.append((dt_obj - today_d).days)
                    if (pd.notna(row.get("EPS Estimate")) or pd.notna(row.get("Reported EPS"))) and len(eh) < 6:
                        eh.append({
                            "date": idx_dt.strftime("%Y-%m-%d") if hasattr(idx_dt, "strftime") else str(idx_dt)[:10],
                            "est": float(row["EPS Estimate"]) if pd.notna(row["EPS Estimate"]) else None,
                            "rep": float(row["Reported EPS"]) if pd.notna(row["Reported EPS"]) else None,
                            "surp": float(row["Surprise(%)"]) if pd.notna(row["Surprise(%)"]) else None,
                        })
                if future_days:
                    ned = min(future_days)
        except Exception:
            pass
        return eh, ned

    def _get_holders():
        ih_list = []
        try:
            ih = yf.Ticker(code).institutional_holders
            if ih is not None and not ih.empty:
                ih_list = [{"holder": str(r.get("Holder", "-")), "pct": float(r.get("pctHeld", 0.0)) * 100.0 if pd.notna(r.get("pctHeld")) else 0.0, "shares": int(r.get("Shares", 0)) if pd.notna(r.get("Shares")) else 0} for _, r in ih.head(10).iterrows()]
        except Exception:
            pass
        if not ih_list and code.endswith(".T"):
            ih_list = _fetch_jp_holders(code.replace(".T", ""))
        return ih_list

    def _get_insider():
        itx_list = []
        try:
            itx = yf.Ticker(code).insider_transactions
            if itx is not None and not itx.empty:
                for idx_itx, row in itx.head(15).iterrows():
                    tx_d = ""
                    try:
                        dt_p = pd.to_datetime(row.get("Start Date") or row.get("Date") or row.get("Transaction Date") or idx_itx)
                        if pd.notna(dt_p):
                            tx_d = dt_p.strftime("%Y-%m-%d")
                    except Exception:
                        pass
                    itx_list.append({"insider": str(row.get("Insider", "-")), "text": str(row.get("Text", row.get("Transaction", "-"))), "shares": int(row.get("Shares", 0)) if pd.notna(row.get("Shares")) else 0, "date": tx_d})
        except Exception:
            pass
        return itx_list

    with ThreadPoolExecutor(max_workers=4) as ex:
        f_inf = ex.submit(_get_info)
        f_earn = ex.submit(_get_earnings)
        f_hold = ex.submit(_get_holders)
        f_ins = ex.submit(_get_insider)
        info = f_inf.result()
        earnings_hist, next_earnings_days = f_earn.result()
        inst_holders = f_hold.result()
        insider_tx = f_ins.result()

    info, earnings_hist, next_earnings_days = _dd_enrich_static_from_moomoo(code, info, earnings_hist, next_earnings_days)
    return {"info": info, "earnings_hist": earnings_hist, "next_earnings_days": next_earnings_days, "inst_holders": inst_holders, "insider_tx": insider_tx}


@st.cache_data(ttl=1800)
def _load_stock_static(code: str) -> dict:
    fast = _load_stock_static_fast(code)
    heavy = _load_stock_static_heavy(code)
    return {**fast, **heavy}


@st.cache_data(ttl=3600)
def _load_stock_intraday_60d_base(code: str) -> pd.DataFrame:
    is_jp = str(code or "").strip().upper().endswith(".T")
    try:
        raw_yf = yf.Ticker(code).history(period="60d", interval="5m", auto_adjust=True)
        if raw_yf is not None and not raw_yf.empty:
            req_cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in raw_yf.columns]
            if len(req_cols) >= 5:
                d_sub = raw_yf[req_cols].dropna(subset=["Close"]).copy()
                d_sub.index = _convert_5m_index_to_market_tz(d_sub, is_jp).floor("5min")
                return d_sub[~d_sub.index.duplicated(keep="last")].sort_index()
    except Exception:
        pass
    return pd.DataFrame()


@st.cache_data(ttl=13)
def _load_stock_intraday_core(code: str, _prefetched_df: pd.DataFrame = None, pref_sig: str = "") -> pd.DataFrame:
    is_jp = str(code or "").strip().upper().endswith(".T")
    df_base_60d = _prefetched_df if (_prefetched_df is not None and isinstance(_prefetched_df, pd.DataFrame) and len(_prefetched_df) >= 25) else _load_stock_intraday_60d_base(code)

    df_yf_2d = pd.DataFrame()
    try:
        raw_2d = yf.Ticker(code).history(period="5d", interval="5m", auto_adjust=True)
        if raw_2d is not None and not raw_2d.empty:
            req_cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in raw_2d.columns]
            if len(req_cols) >= 5:
                df_yf_2d = raw_2d[req_cols].dropna(subset=["Close"]).copy()
                df_yf_2d.index = _convert_5m_index_to_market_tz(df_yf_2d, is_jp).floor("5min")
                df_yf_2d = df_yf_2d[~df_yf_2d.index.duplicated(keep="last")].sort_index()
    except Exception:
        df_yf_2d = pd.DataFrame()

    df_mm = _dd_fetch_moomoo_klines(code, interval="5m", count=160)
    df_mm_norm = pd.DataFrame()
    if df_mm is not None and not df_mm.empty:
        req_cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df_mm.columns]
        if len(req_cols) >= 5:
            df_mm_norm = df_mm[req_cols].dropna(subset=["Close"]).copy()
            idx_mm = _convert_5m_index_to_market_tz(df_mm_norm, is_jp)
            idx_fl = idx_mm.floor("5min")
            shift_min = None
            ref_df = df_yf_2d if (df_yf_2d is not None and not df_yf_2d.empty) else df_base_60d
            if ref_df is not None and not ref_df.empty and "Close" in ref_df.columns:
                maes = {}
                for cand_s in (0, -5):
                    idx_cand = idx_fl + pd.Timedelta(minutes=cand_s)
                    s_mm_c = pd.Series(df_mm_norm["Close"].values.astype(float), index=idx_cand)
                    s_mm_c = s_mm_c[~s_mm_c.index.duplicated(keep="last")]
                    common_idx = s_mm_c.index.intersection(ref_df.index)
                    if len(common_idx) >= 3:
                        maes[cand_s] = float(np.mean(np.abs(s_mm_c.loc[common_idx].values - ref_df.loc[common_idx, "Close"].values.astype(float))))
                if len(maes) == 2:
                    shift_min = -5 if maes[-5] < maes[0] else 0
            if shift_min is None:
                hm_set = set((idx_fl.hour * 60 + idx_fl.minute).tolist())
                if is_jp:
                    has_end = (690 in hm_set) or (930 in hm_set)
                    has_start = (540 in hm_set) or (750 in hm_set)
                else:
                    has_end = (960 in hm_set)
                    has_start = (570 in hm_set)
                if has_end and not has_start:
                    shift_min = -5
                elif has_start and not has_end:
                    shift_min = 0
                else:
                    shift_min = 0
            df_mm_norm.index = idx_fl + pd.Timedelta(minutes=shift_min)
            df_mm_norm = df_mm_norm[~df_mm_norm.index.duplicated(keep="last")].sort_index()

    parts = [d for d in (df_base_60d, df_yf_2d, df_mm_norm) if d is not None and not d.empty]
    if not parts:
        return pd.DataFrame()
    merged = pd.concat(parts)
    return merged[~merged.index.duplicated(keep="last")].sort_index()


def _load_stock_intraday(code: str) -> pd.DataFrame:
    pref_df, pref_sig = None, ""
    try:
        cache_p = st.session_state.get("dd_prefetched_5m_cache")
        if isinstance(cache_p, dict):
            ent_p = cache_p.get(str(code).strip().upper())
            if isinstance(ent_p, tuple) and len(ent_p) == 2:
                ts_p, df_p = ent_p
                if (time.time() - float(ts_p)) <= 180.0 and isinstance(df_p, pd.DataFrame) and len(df_p) >= 25:
                    pref_df = df_p
                    pref_sig = f"{len(df_p)}_{int(float(ts_p))}"
    except Exception:
        pref_df, pref_sig = None, ""
    return _load_stock_intraday_core(code, _prefetched_df=pref_df, pref_sig=pref_sig)


@st.cache_data(ttl=13)
def _load_stock_1m(code: str) -> pd.DataFrame:
    df_mm = _dd_fetch_moomoo_klines(code, interval="1m", count=180)
    if df_mm is not None and len(df_mm) >= 10:
        return df_mm.dropna(subset=["Close"]).copy()
    try:
        df = yf.Ticker(code).history(period="2d", interval="1m", auto_adjust=True)
        if df is not None and not df.empty:
            return df.dropna(subset=["Close"]).copy()
    except Exception:
        pass
    return pd.DataFrame()


@st.cache_data(ttl=45)
def _load_stock_1m_slow(code: str) -> pd.DataFrame:
    return _load_stock_1m(code)


def _load_stock_live_only(code: str, need_1m_fast: bool = False) -> tuple:
    with ThreadPoolExecutor(max_workers=2) as ex:
        f5 = ex.submit(_load_stock_intraday, code)
        f1 = ex.submit(_load_stock_1m if need_1m_fast else _load_stock_1m_slow, code)
        return f5.result(), f1.result()


def _fetch_rss(url: str, lang_tag: str) -> list:
    out = []
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=3.8) as r:
            for it in ET.fromstring(r.read()).findall("./channel/item")[:14]:
                t, pub_raw = (it.findtext("title") or "").strip(), (it.findtext("pubDate") or "").strip()
                if t:
                    out.append({"title": t, "link": (it.findtext("link") or "").strip(), "source": (it.findtext("source") or "").strip(), "pub": pub_raw[:16], "pub_raw": pub_raw, "lang": lang_tag})
    except Exception:
        pass
    return out


def _fetch_kabutan_news_fast(code4: str) -> list:
    items = []
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://kabutan.jp/stock/news?code={urllib.parse.quote(code4)}", headers={"User-Agent": "Mozilla/5.0"}), timeout=3.5, context=ssl.create_default_context()) as r:
            page = r.read().decode("utf-8", errors="ignore")
        tz_jst = ZoneInfo("Asia/Tokyo") if ZoneInfo is not None else datetime.timezone(datetime.timedelta(hours=9))
        now_jst = datetime.datetime.now(tz_jst)
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.DOTALL):
            mt, ml = re.search(r"<time[^>]*datetime=[\"']([^\"']+)[\"'][^>]*>([^<]*)</time>", tr), re.search(r"<a[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", tr, re.DOTALL)
            if not ml:
                continue
            href, title_txt = html.unescape(ml.group(1)).strip(), re.sub(r"<[^>]+>", "", html.unescape(ml.group(2))).strip()
            if len(title_txt) < 4:
                continue
            pub_raw, pub_disp = "", ""
            if mt:
                dt_iso, pub_disp = mt.group(1).strip(), mt.group(2).strip() or mt.group(1).strip()[:16]
                try:
                    dp = datetime.datetime.fromisoformat(dt_iso.replace("Z", "+00:00"))
                    pub_raw = email.utils.format_datetime((dp.replace(tzinfo=tz_jst) if dp.tzinfo is None else dp).astimezone(datetime.timezone.utc))
                except Exception:
                    pub_raw = email.utils.format_datetime(now_jst.astimezone(datetime.timezone.utc))
            items.append({"title": title_txt, "link": href if href.startswith("http") else f"https://kabutan.jp{href}", "source": "株探(Kabutan)", "pub": pub_disp or "速報", "pub_raw": pub_raw, "lang": "JP"})
            if len(items) >= 8:
                break
    except Exception:
        pass
    return items


def _fetch_yf_news_fast(code: str) -> list:
    items = []
    try:
        for it in (yf.Ticker(code).news or [])[:10]:
            if not isinstance(it, dict):
                continue
            ct = it.get("content") if isinstance(it.get("content"), dict) else it
            title = str(ct.get("title") or it.get("title") or "").strip()
            if not title:
                continue
            pub_raw, pub_disp = "", ""
            p_iso, ts_u = ct.get("pubDate") or ct.get("displayTime"), it.get("providerPublishTime")
            if p_iso:
                try:
                    dp = datetime.datetime.fromisoformat(str(p_iso).replace("Z", "+00:00"))
                    dp = dp.replace(tzinfo=datetime.timezone.utc) if dp.tzinfo is None else dp
                    pub_raw, pub_disp = email.utils.format_datetime(dp.astimezone(datetime.timezone.utc)), dp.strftime("%m/%d %H:%M")
                except Exception:
                    pass
            elif ts_u:
                try:
                    dp = datetime.datetime.fromtimestamp(float(ts_u), tz=datetime.timezone.utc)
                    pub_raw, pub_disp = email.utils.format_datetime(dp), dp.strftime("%m/%d %H:%M")
                except Exception:
                    pass
            prov = ct.get("provider") if isinstance(ct.get("provider"), dict) else {}
            cu = ct.get("clickThroughUrl") if isinstance(ct.get("clickThroughUrl"), dict) else {}
            ca = ct.get("canonicalUrl") if isinstance(ct.get("canonicalUrl"), dict) else {}
            items.append({"title": title, "link": str(cu.get("url") or ca.get("url") or it.get("link") or "").strip(), "source": str(prov.get("displayName") or it.get("publisher") or "Yahoo Finance").strip(), "pub": pub_disp or "Wire", "pub_raw": pub_raw, "lang": "EN"})
    except Exception:
        pass
    return items


def _calc_rss_time_decay(pub_raw: str, now_utc: datetime.datetime) -> tuple:
    if not pub_raw:
        return 0.0, 999.0
    try:
        dp = email.utils.parsedate_to_datetime(pub_raw)
        if dp is None:
            return 0.0, 999.0
        dp = dp.replace(tzinfo=datetime.timezone.utc) if dp.tzinfo is None else dp.astimezone(datetime.timezone.utc)
        ah = max(0.0, (now_utc - dp).total_seconds() / 3600.0)
        for thr, w, rnd in ((0.25, 3.0, 2), (1.0, 2.0, 2), (3.0, 1.2, 1), (24.0, 0.6, 1), (72.0, 0.2, 1)):
            if ah <= thr:
                return w, round(ah, rnd)
        return 0.0, round(ah, 1)
    except Exception:
        return 0.0, 999.0


def _strip_neg_guards(text: str) -> str:
    for pat in NEG_GUARD_PATTERNS:
        text = re.sub(pat, "", text, flags=re.IGNORECASE)
    return text


@st.cache_data(ttl=120)
def _fetch_global_intel(corp_name: str, short_code: str, full_code: str = "") -> dict:
    core_tok = _extract_core_corp_token(corp_name, short_code)
    is_jp_code = full_code.endswith(".T") or bool(re.match(r"^[0-9]{3}[0-9A-Z]$", short_code))
    q_jp = f"{corp_name} OR {short_code} 株価"
    q_en = f'{short_code} OR "{core_tok}" stock (Reuters OR Bloomberg OR CNBC OR WSJ)'
    u_jp = f"https://news.google.com/rss/search?q={urllib.parse.quote(q_jp)}&hl=ja&gl=JP&ceid=JP:ja"
    u_en = f"https://news.google.com/rss/search?q={urllib.parse.quote(q_en)}&hl=en-US&gl=US&ceid=US:en"
    with ThreadPoolExecutor(max_workers=4) as ex:
        f1, f2 = ex.submit(_fetch_rss, u_jp, "JP"), ex.submit(_fetch_rss, u_en, "EN")
        f3 = ex.submit(_fetch_kabutan_news_fast, short_code) if is_jp_code else ex.submit(_fetch_yf_news_fast, full_code or short_code)
        f4 = ex.submit(_dd_fetch_moomoo_news_items, short_code, core_tok, 6)
        raw_items = f4.result() + f3.result() + f1.result() + f2.result()

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    pos_w = ["上昇", "急騰", "最高益", "上方修正", "増配", "自社株買い", "好調", "提携", "買い", "黒字", "成長", "SURGE", "BEAT", "UPGRADE", "RECORD", "BUY", "GROWTH", "RALLY"]
    neg_w = ["下落", "急落", "下方修正", "赤字", "減益", "不祥事", "訴訟", "不正", "辞任", "懸念", "売り", "リスク", "DROP", "FALL", "MISS", "DOWNGRADE", "LAWSUIT", "PROBE", "CUT", "SLUMP"]
    filtered, seen_t, catalyst_hits, breaking_list = [], set(), [], []

    for it in raw_items:
        src_up = (it["source"] + " " + it["title"]).upper()
        nk = re.sub(r"\W+", "", it["title"].lower())[:26]
        if any(ns.upper() in src_up for ns in NOISE_SOURCES) or nk in seen_t:
            continue
        seen_t.add(nk)
        decay_w, age_h = _calc_rss_time_decay(it.get("pub_raw", ""), now_utc)
        trust, base_wt = ("S", 2.0) if any(t1 in src_up for t1 in TIER1_SOURCES) else (("A", 1.3) if any(t2 in src_up for t2 in TIER2_SOURCES) else ("B", 0.7))
        cleaned_raw = _strip_neg_guards(it["title"])
        t_up = cleaned_raw.upper()
        p_h, n_h = sum(w in t_up for w in pos_w), sum(w in t_up for w in neg_w)

        cat_dir, cat_kw = None, ""
        for d_tag, kws, tgt in (("POS", CATALYST_POS_JP, cleaned_raw), ("POS", CATALYST_POS_EN, t_up), ("NEG", CATALYST_NEG_JP, cleaned_raw), ("NEG", CATALYST_NEG_EN, t_up)):
            hit = next((kw for kw in kws if kw in tgt), "")
            if hit:
                cat_dir, cat_kw = d_tag, hit
                break

        is_brk = bool(age_h <= 1.0)
        eff_wt = round(base_wt * decay_w * (1.65 if (cat_dir and is_brk) else (1.25 if cat_dir else 1.0)), 3)
        sent = cat_dir or ("POS" if p_h > n_h else ("NEG" if n_h > p_h else "NEU"))
        if cat_dir and is_brk:
            catalyst_hits.append({"dir": cat_dir, "kw": cat_kw, "title": it["title"], "age_min": int(round(age_h * 60))})
        if is_brk and decay_w > 0:
            breaking_list.append({"title": it["title"], "source": it["source"], "sent": sent, "age_min": max(1, int(round(age_h * 60))), "link": it["link"]})
        filtered.append({**it, "trust": trust, "w_trust": eff_wt, "decay_w": decay_w, "age_h": age_h, "is_breaking": is_brk, "catalyst_kw": cat_kw, "sent": sent})

    filtered.sort(key=lambda x: (-x["decay_w"], {"S": 0, "A": 1, "B": 2}[x["trust"]], 0 if x["lang"] == "EN" else 1))
    fresh = [x for x in filtered if x["w_trust"] > 0.0]
    wp, wn, wtot = sum(x["w_trust"] for x in fresh if x["sent"] == "POS"), sum(x["w_trust"] for x in fresh if x["sent"] == "NEG"), max(sum(x["w_trust"] for x in fresh), 1.0)
    has_cat = bool(catalyst_hits)
    shock_sc = round(float(np.clip(((wp - wn) / wtot) * (1.35 if has_cat else 1.0) if fresh else 0.0, -(1.5 if has_cat else 1.0), 1.5 if has_cat else 1.0)), 2)
    cat_alert = {**catalyst_hits[0], "active": True, "boost_drift_pct": 0.85 if catalyst_hits[0]["dir"] == "POS" else -0.85} if has_cat else None
    return {"items": filtered[:12], "all_72h": fresh, "pos_pct": round(wp / wtot * 100) if fresh else 50, "shock_score": shock_sc, "tier1_cnt": sum(x["trust"] == "S" for x in fresh), "fresh_cnt": len(fresh), "catalyst_alert": cat_alert, "breaking_news": breaking_list[0] if breaking_list else None}


@st.cache_data(ttl=300)
def _fetch_gov_and_whales(corp_name: str, short_code: str, is_jp: bool = True) -> tuple:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if is_jp:
        u_g = f"https://news.google.com/rss/search?q={urllib.parse.quote(f'{corp_name} (不祥事 OR 不正 OR 訴訟 OR 行政処分 OR 辞任 OR リコール)')}&hl=ja&gl=JP&ceid=JP:ja"
        u_w = f"https://news.google.com/rss/search?q={urllib.parse.quote(f'({corp_name} OR {short_code}) (大量保有 OR 変更報告書 OR 空売り残高 OR 5%ルール OR 買い増し OR 保有割合低下)')}&hl=ja&gl=JP&ceid=JP:ja"
        g_kw, lang, up_chk = ["不祥事", "不正", "訴訟", "行政処分", "辞任", "リコール"], "JP", False
    else:
        ct = _extract_core_corp_token(corp_name, short_code)
        q_g = f'({short_code} OR "{ct}") (SEC investigation OR fraud OR lawsuit OR recall OR subpoena OR antitrust)'
        q_w = f'({short_code} OR "{ct}") (13D OR 13G OR insider buying OR insider selling OR Form 4 OR short interest)'
        u_g = f"https://news.google.com/rss/search?q={urllib.parse.quote(q_g)}&hl=en-US&gl=US&ceid=US:en"
        u_w = f"https://news.google.com/rss/search?q={urllib.parse.quote(q_w)}&hl=en-US&gl=US&ceid=US:en"
        g_kw, lang, up_chk = ["SEC", "INVESTIGATION", "FRAUD", "LAWSUIT", "RECALL", "SUBPOENA", "ANTITRUST", "PROBE"], "EN", True
    with ThreadPoolExecutor(max_workers=2) as ex:
        fg, fw = ex.submit(_fetch_rss, u_g, lang), ex.submit(_fetch_rss, u_w, lang)
        gov = [f"{x['title']} ({x['pub']})" for x in fg.result()[:10] if _calc_rss_time_decay(x.get("pub_raw", ""), now_utc)[0] > 0 and any(k in (_strip_neg_guards(x["title"]).upper() if up_chk else _strip_neg_guards(x["title"])) for k in g_kw)][:5]
        wh = [x for x in fw.result()[:8] if _calc_rss_time_decay(x.get("pub_raw", ""), now_utc)[0] > 0][:5]
    return gov, wh
# === deep_dive.py PART 3/5 END ===
# === deep_dive.py PART 4/5 START ===
# =========================================================================
# 5. プロ基準価格・MTF同調LED・価格帯ラダー・1分足ズームデータ構築
# =========================================================================
def _compute_round_number_level(curr_px: float, is_jp: bool) -> float:
    try:
        px = float(curr_px)
        if not math.isfinite(px) or px <= 0:
            return 0.0
    except Exception:
        return 0.0
    step = (5000 if px >= 20000 else (1000 if px >= 5000 else (500 if px >= 2000 else 100))) if is_jp else (50 if px >= 400 else (25 if px >= 150 else (10 if px >= 50 else 5)))
    return float(round(px / step) * step)


def _compute_pro_ref_levels(df_1d: pd.DataFrame, df_5m: pd.DataFrame, is_jp: bool, market_today_str: str) -> dict:
    out = {"pdh": None, "pdl": None, "pdc": None, "hod": None, "lod": None}
    if df_1d is not None and not df_1d.empty:
        l1d = df_1d.index[-1].strftime("%Y-%m-%d") if hasattr(df_1d.index[-1], "strftime") else str(df_1d.index[-1])[:10]
        pr = df_1d.iloc[-2] if (l1d == market_today_str and len(df_1d) >= 2) else df_1d.iloc[-1]
        out.update({"pdh": round(float(pr["High"]), 2), "pdl": round(float(pr["Low"]), 2), "pdc": round(float(pr["Close"]), 2)})
    if df_5m is not None and not df_5m.empty:
        tmp = df_5m.copy()
        tmp["_d"] = _convert_5m_index_to_market_tz(tmp, is_jp).strftime("%Y-%m-%d")
        sub = tmp[tmp["_d"] == market_today_str]
        if not sub.empty:
            out.update({"hod": round(float(sub["High"].max()), 2), "lod": round(float(sub["Low"].min()), 2)})
    return out


def _build_1m_zoom_payload(df_1m: pd.DataFrame, is_jp: bool, market_today_str: str, exp_dir: str = "NONE", hvn_wall_px: float = 0.0, ob_sup_px: float = 0.0, vp: dict = None) -> dict:
    if df_1m is None or df_1m.empty or len(df_1m) < 10:
        return {"valid": False}
    try:
        tmp = df_1m.copy()
        idx_dt = _convert_5m_index_to_market_tz(tmp, is_jp)
        tmp["_d"], tmp["_hm"] = idx_dt.strftime("%Y-%m-%d"), idx_dt.strftime("%H:%M")
        target_d = market_today_str if (market_today_str in tmp["_d"].values) else tmp["_d"].iloc[-1]
        sub_day = tmp[tmp["_d"] == target_d].copy()
        if len(sub_day) < 8:
            return {"valid": False}
        ca, oa, ha, la, va = (sub_day[k].values.astype(float) for k in ("Close", "Open", "High", "Low", "Volume"))
        va = np.maximum(va, 0.0)
        n_all = len(ca)
        vwap_all, cvd_all = np.zeros(n_all), np.zeros(n_all)
        cpv, cv, ccvd = 0.0, 0.0, 0.0
        for i in range(n_all):
            cpv += ((ha[i] + la[i] + ca[i]) / 3.0) * va[i]; cv += va[i]
            vwap_all[i] = (cpv / cv) if cv > 0 else ca[i]
            hls = ha[i] - la[i]
            clv = (((ca[i] - la[i]) - (ha[i] - ca[i])) / hls) if hls > 1e-6 else (1.0 if ca[i] > oa[i] else (-1.0 if ca[i] < oa[i] else 0.0))
            ccvd += clv * va[i]; cvd_all[i] = ccvd
        s_cl = pd.Series(ca)
        e9_all, e20_all = s_cl.ewm(span=9, adjust=False).mean().values, s_cl.ewm(span=20, adjust=False).mean().values

        sub_w = sub_day.tail(90); n_w = len(sub_w)
        c_w, o_w, h_w, l_w, v_w, vw_w, cvd_w, e9_w, e20_w = ca[-n_w:], oa[-n_w:], ha[-n_w:], la[-n_w:], va[-n_w:], vwap_all[-n_w:], cvd_all[-n_w:], e9_all[-n_w:], e20_all[-n_w:]
        last_ts = pd.Timestamp(idx_dt[tmp["_d"] == target_d][-1])
        all_times = sub_w["_hm"].tolist() + [(last_ts + datetime.timedelta(minutes=k)).strftime("%H:%M") for k in range(1, 11)]
        n_tot = len(all_times)
        ohlc = [[round(float(o_w[i]), 2), round(float(c_w[i]), 2), round(float(l_w[i]), 2), round(float(h_w[i]), 2)] for i in range(n_w)] + [["-", "-", "-", "-"]] * 10
        vbars = [{"value": round(float(v_w[i]), 1), "itemStyle": {"color": "rgba(16,185,129,.58)" if c_w[i] >= o_w[i] else "rgba(239,68,68,.58)"}} for i in range(n_w)] + [{"value": 0, "itemStyle": {"color": "transparent"}}] * 10

        anchor_px = float(c_w[-1])
        sig_1m = float(np.clip(np.std(np.diff(c_w[-25:]) / np.maximum(c_w[-25:-1], 1e-4)) if len(c_w) >= 5 else 0.001, 0.0005, 0.0065))
        vw_gap = (anchor_px - float(vw_w[-1])) / max(float(vw_w[-1]), 1e-4)
        e_gap = (float(e9_w[-1]) - float(e20_w[-1])) / max(float(e20_w[-1]), 1e-4)

        rvol_1m = float(np.mean(v_w[-10:])) / max(float(np.mean(v_w)), 1e-4) if len(v_w) >= 1 else 1.0
        cvd_delta_10 = float(cvd_w[-1] - cvd_w[max(0, len(cvd_w) - 11)]) if len(cvd_w) >= 2 else 0.0
        cvd_slope = float(np.clip(cvd_delta_10 / max(float(np.sum(v_w[-10:])) * 0.35, 1.0), -1.0, 1.0))

        vol_boost_u, vol_boost_d, flat_base = 0.0, 0.0, 0.25
        if rvol_1m >= 1.25:
            mag = float(np.clip((rvol_1m - 1.0) * 0.45 * abs(cvd_slope), 0.0, 0.45))
            if cvd_slope > 0:
                vol_boost_u = mag
            elif cvd_slope < 0:
                vol_boost_d = mag
        elif rvol_1m < 0.75:
            flat_base += 0.35

        sc_u = float(np.clip(vw_gap * 110.0 + e_gap * 140.0 + vol_boost_u + (0.45 if exp_dir == "UP" else 0.0), -0.8, 1.6))
        sc_d = float(np.clip(-vw_gap * 110.0 - e_gap * 140.0 + vol_boost_d + (0.45 if exp_dir == "DOWN" else 0.0), -0.8, 1.6))
        exps = np.exp(np.array([sc_u, flat_base, sc_d]) - max(sc_u, flat_base, sc_d))
        probs = (exps / np.sum(exps)) * 100.0
        p_up, p_dn = int(np.clip(round(float(probs[0])), 4, 92)), int(np.clip(round(float(probs[2])), 4, 92))
        p_fl = max(2, 100 - p_up - p_dn)

        up_p, fl_p, dn_p = [None] * n_tot, [None] * n_tot, [None] * n_tot
        li = n_w - 1; up_p[li] = fl_p[li] = dn_p[li] = round(anchor_px, 2); vw_l = float(vw_w[-1])
        for k in range(1, 11):
            ss = sig_1m * math.sqrt(k)
            ur, dr = anchor_px * (1.0 + ss * 1.15), anchor_px * (1.0 - ss * 1.15)
            fr = anchor_px + (0.5 * (anchor_px + vw_l) - anchor_px) * (k / 10.0) * 0.45
            if isinstance(vp, dict):
                ur = _apply_hvn_ob_bounce(ur, anchor_px, hvn_wall_px, ob_sup_px, vp, exp_dir=exp_dir)
                dr = _apply_hvn_ob_bounce(dr, anchor_px, hvn_wall_px, ob_sup_px, vp, exp_dir=exp_dir)
            up_p[li + k], fl_p[li + k], dn_p[li + k] = round(float(ur), 2), round(float(fr), 2), round(float(max(dr, anchor_px * 0.5)), 2)

        return {"valid": True, "is_today": bool(target_d == market_today_str), "target_date": target_d, "times": all_times, "ohlc": ohlc, "ema9": [round(float(x), 2) for x in e9_w] + [None] * 10, "ema20": [round(float(x), 2) for x in e20_w] + [None] * 10, "vwap": [round(float(x), 2) for x in vw_w] + [None] * 10, "vol_bars": vbars, "avg_vol_1m": round(float(np.mean(v_w)), 1) if len(v_w) else 0.0, "cvd": [round(float(x), 1) for x in cvd_w] + [None] * 10, "last_ema9": float(e9_w[-1]), "last_ema20": float(e20_w[-1]), "p_up": p_up, "p_flat": p_fl, "p_down": p_dn, "up_path": up_p, "flat_path": fl_p, "down_path": dn_p}
    except Exception:
        return {"valid": False}


def _compute_mtf_alignment(df_1m: pd.DataFrame, df_5m: pd.DataFrame, df_1d: pd.DataFrame, is_jp: bool) -> dict:
    def _ev(s):
        if s is None or len(s) < 12:
            return "NEU", "▶", "#38bdf8"
        e9, e20 = s.ewm(span=9, adjust=False).mean(), s.ewm(span=20, adjust=False).mean()
        cn, e9n, e9p, e20n = float(s.iloc[-1]), float(e9.iloc[-1]), float(e9.iloc[-2]), float(e20.iloc[-1])
        if cn > e9n >= e20n and e9n > e9p: return "BULL", "▲", "#10b981"
        if cn < e9n <= e20n and e9n < e9p: return "BEAR", "▼", "#ef4444"
        return "NEU", "▶", "#38bdf8"

    tfs = [("1m", *_ev(df_1m["Close"].dropna() if (df_1m is not None and not df_1m.empty) else None))]
    if df_5m is not None and not df_5m.empty:
        tmp = df_5m.copy(); tmp.index = _convert_5m_index_to_market_tz(tmp, is_jp); s5 = tmp["Close"].dropna()
        tfs.append(("5m", *_ev(s5)))
        for lbl, freq in (("15m", "15min"), ("60m", "60min")):
            try: tfs.append((lbl, *_ev(s5.resample(freq).last().dropna())))
            except Exception: tfs.append((lbl, "NEU", "▶", "#38bdf8"))
    else:
        tfs.extend([(lbl, "NEU", "▶", "#38bdf8") for lbl in ("5m", "15m", "60m")])
    tfs.append(("1D", *_ev(df_1d["Close"].dropna() if (df_1d is not None and not df_1d.empty) else None)))

    bc, brc = sum(x[1] == "BULL" for x in tfs), sum(x[1] == "BEAR" for x in tfs)
    if bc >= 4: stxt, scol = f"同調 {bc}/5 強気", "#10b981"
    elif brc >= 4: stxt, scol = f"同調 {brc}/5 弱気", "#ef4444"
    elif bc > brc: stxt, scol = f"やや強気 ({bc}/5)", "#6ee7b7"
    elif brc > bc: stxt, scol = f"やや弱気 ({brc}/5)", "#fca5a5"
    else: stxt, scol = "方向拮抗 (中立)", "#94a3b8"
    return {"items": tfs, "bull_cnt": bc, "bear_cnt": brc, "summary": stxt, "color": scol}


def _render_mtf_bar(mtf_res: dict):
    leds = "".join(f'<span class="dd-mtf-led" style="color:{c};"><span class="dd-led-dot" style="background:{c};"></span>{tf} {ar}</span>' for tf, _, ar, c in mtf_res["items"])
    st.markdown(f'<div class="dd-mtf-bar"><div class="dd-mtf-pills"><span style="font-size:9px;font-weight:800;color:#64748b;margin-right:2px;">MTF</span>{leds}</div><div class="dd-mtf-sum" style="color:{mtf_res["color"]};">{html.escape(mtf_res["summary"])}</div></div>', unsafe_allow_html=True)


def _render_price_ladder(curr_px: float, is_jp: bool, ref_lv: dict, traj: dict, vp: dict, round_level: float, active_lab, default_expanded: bool = False, mm_intel: dict = None):
    if curr_px <= 0:
        return
    cands = []
    la = traj.get("last_act_idx", -1)
    if traj.get("has_actual") and la >= 0:
        for lbl, key, col in (("当日VWAP", "vwap", "#fbbf24"), ("VWAP+1σ", "vwap_p1", "#f59e0b"), ("VWAP+2σ", "vwap_p2", "#ef4444"), ("VWAP-1σ", "vwap_m1", "#38bdf8"), ("VWAP-2σ", "vwap_m2", "#10b981")):
            if traj[key][la]: cands.append((lbl, float(traj[key][la]), col))
    for lbl, k, col in (("当日高値(HOD)", "hod", "#f43f5e"), ("当日安値(LOD)", "lod", "#10b981"), ("前日高値(PDH)", "pdh", "#fb7185"), ("前日安値(PDL)", "pdl", "#34d399"), ("前日終値(PDC)", "pdc", "#94a3b8")):
        if ref_lv.get(k): cands.append((lbl, float(ref_lv[k]), col))
    for lbl, v, col in (("ORB高値", traj.get("orb_high"), "#7dd3fc"), ("ORB安値", traj.get("orb_low"), "#fda4af"), ("キリ番節目", round_level if round_level > 0 else None, "#fde047"), ("しこり売り壁", vp.get("res_px"), "#c084fc"), ("買い支え帯", vp.get("sup_px"), "#38bdf8")):
        if v: cands.append((lbl, float(v), col))
    f_d = traj.get("factors", {})
    if f_d.get("hvn_wall_px", 0.0) > 0: cands.append(("2Y HVN壁", float(f_d["hvn_wall_px"]), "#d8b4fe"))
    if f_d.get("ob_sup_px", 0.0) > 0: cands.append(("機関OB支持", float(f_d["ob_sup_px"]), "#6ee7b7"))
    if isinstance(mm_intel, dict):
        ob_d = mm_intel.get("orderbook") if isinstance(mm_intel.get("orderbook"), dict) else {}
        if float(ob_d.get("wall_ask_px") or 0.0) > 0:
            cands.append(("最厚売り壁板", float(ob_d["wall_ask_px"]), "#fb7185"))
        if float(ob_d.get("wall_bid_px") or 0.0) > 0:
            cands.append(("最厚買い支え板", float(ob_d["wall_bid_px"]), "#34d399"))
        opt_d = mm_intel.get("option_summary") if isinstance(mm_intel.get("option_summary"), dict) else {}
        if (not is_jp) and float(opt_d.get("max_pain_px") or 0.0) > 0:
            cands.append(("オプション・マックスペイン", float(opt_d["max_pain_px"]), "#e879f9"))
    if isinstance(active_lab, dict):
        for lbl, ks, col in (("LAB TP目標", ("tp", "raw_tp"), "#10b981"), ("LAB SL撤退", ("sl", "raw_sl"), "#ef4444")):
            v = float(active_lab.get(ks[0], active_lab.get(ks[1], 0.0)) or 0.0)
            if v > 0: cands.append((lbl, v, col))

    res_l, sup_l, seen = [], [], set()
    for lbl, px, col in cands:
        kp = f"{lbl}:{round(px, 2)}"
        if px <= 0 or abs(px - curr_px) / curr_px < 0.0005 or kp in seen:
            continue
        seen.add(kp)
        dp = (px - curr_px) / curr_px * 100.0
        (res_l if dp > 0 else sup_l).append((dp, lbl, px, col))
    res5, sup5 = sorted(res_l, key=lambda x: x[0])[:5][::-1], sorted(sup_l, key=lambda x: abs(x[0]))[:5]
    if res5 or sup5:
        def _lrow(d_pct, lbl, px, col, is_up):
            wb = int(np.clip(abs(d_pct) * 18.0, 8, 100))
            return f'<div class="dd-lad-row"><span style="color:{col};font-weight:700;">{"▲" if is_up else "▼"} {html.escape(lbl)}</span><span style="display:inline-flex;align-items:center;gap:6px;"><span style="color:#f8fafc;font-weight:800;">{_fmt_cur(px, is_jp)}</span><span style="color:{"#fca5a5" if is_up else "#6ee7b7"};min-width:50px;text-align:right;">{d_pct:+.2f}%</span><span class="dd-lad-bar-bg"><span style="display:block;width:{wb}%;height:100%;background:{"#ef4444" if is_up else "#10b981"};"></span></span></span></div>'
        rows = [_lrow(*x, True) for x in res5] + [f'<div class="dd-lad-now"><span>● 現在値（基準）</span><span>{_fmt_cur(curr_px, is_jp)} (0.00%)</span></div>'] + [_lrow(*x, False) for x in sup5]
        with st.expander("価格帯ラダー：上下の壁・支持帯までの距離", expanded=default_expanded):
            st.markdown(f'<div class="dd-ladder-wrap">{"".join(rows)}</div>', unsafe_allow_html=True)


def _render_mtf_and_ladder(mtf_res: dict, curr_px: float, is_jp: bool, ref_lv: dict, traj: dict, vp: dict, round_level: float, active_lab, default_expanded: bool = False, mm_intel: dict = None):
    _render_mtf_bar(mtf_res)
    _render_price_ladder(curr_px, is_jp, ref_lv, traj, vp, round_level, active_lab, default_expanded=default_expanded, mm_intel=mm_intel)


# =========================================================================
# 5B. Phase 3 プロ仕様高度分析エンジン（完全版）
# =========================================================================
def _compute_dow_intraday_heatmap(df_5m: pd.DataFrame, is_jp: bool) -> dict:
    if df_5m is None or df_5m.empty or len(df_5m) < 40:
        return {"valid": False}
    try:
        tmp = df_5m.copy(); idx_dt = _convert_5m_index_to_market_tz(tmp, is_jp)
        tmp.index = idx_dt; tmp["_dow"] = idx_dt.dayofweek; tmp = tmp[tmp["_dow"] < 5].copy()
        if tmp.empty: return {"valid": False}
        tmp["_date"] = tmp.index.strftime("%Y-%m-%d")
        slots = ["09:00", "09:30", "10:00", "10:30", "11:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00"] if is_jp else ["09:30", "10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00", "15:30"]
        sset, dnames = set(slots), ["月", "火", "水", "木", "金"]
        bkt = {(d, sl): [] for d in range(5) for sl in slots}
        for (_, dv), sd in tmp.groupby(["_date", "_dow"]):
            for ts_b, rb in sd.resample("30min", origin="start_day").agg({"Open": "first", "Close": "last"}).dropna().iterrows():
                hm = ts_b.strftime("%H:%M")
                if hm in sset and float(rb["Open"]) > 0:
                    bkt[(int(dv), hm)].append((float(rb["Close"]) - float(rb["Open"])) / float(rb["Open"]) * 100.0)
        ymap, hm_data, abs_v, best_c, worst_c = {"月": 4, "火": 3, "水": 2, "木": 1, "金": 0}, [], [], None, None
        for di in range(5):
            dn, yp = dnames[di], ymap[dnames[di]]
            for xp, sl in enumerate(slots):
                vs = bkt[(di, sl)]
                if vs:
                    ar, wr, nc = round(float(np.mean(vs)), 3), int(round(float(np.mean([v > 0 for v in vs]) * 100.0))), len(vs)
                    abs_v.append(abs(ar)); hm_data.append([xp, yp, ar, wr, nc])
                    if nc >= 2:
                        if best_c is None or ar > best_c[0]: best_c = (ar, f"{dn}曜 {sl}", wr, nc)
                        if worst_c is None or ar < worst_c[0]: worst_c = (ar, f"{dn}曜 {sl}", wr, nc)
                else:
                    hm_data.append([xp, yp, "-", 50, 0])
        if not abs_v: return {"valid": False}
        return {"valid": True, "x_labels": slots, "y_labels": ["金", "木", "水", "火", "月"], "data": hm_data, "vmax": round(float(np.clip(np.percentile(abs_v, 90), 0.12, 0.80)), 2), "best": best_c, "worst": worst_c}
    except Exception:
        return {"valid": False}


def _compute_rolling_macro_corr(stock_close: pd.Series, macro_item: dict) -> dict:
    if stock_close is None or not isinstance(macro_item, dict) or "series" not in macro_item:
        return {"valid": False}
    try:
        df_j = pd.concat([stock_close.pct_change().dropna().rename("stk"), macro_item["series"].pct_change().dropna().rename("mac")], axis=1).dropna()
        if len(df_j) < 65: return {"valid": False}
        c20, c60 = df_j["stk"].rolling(20).corr(df_j["mac"]), df_j["stk"].rolling(60).corr(df_j["mac"])
        b20 = df_j["stk"].rolling(20).cov(df_j["mac"]) / df_j["mac"].rolling(20).var().replace(0, np.nan)
        sub = pd.DataFrame({"c20": c20, "c60": c60, "b20": b20}).dropna().tail(90)
        if len(sub) < 15: return {"valid": False}
        c20a, c60a, b20a = [round(float(np.clip(x, -1.0, 1.0)), 2) for x in sub["c20"]], [round(float(np.clip(x, -1.0, 1.0)), 2) for x in sub["c60"]], [round(float(np.clip(x, -3.5, 3.5)), 2) for x in sub["b20"]]
        return {"valid": True, "label": macro_item.get("label", "主連動指数"), "dates": [i.strftime("%m/%d") for i in sub.index], "c20": c20a, "c60": c60a, "b20": b20a, "decoupled": bool((c60a[-1] - c20a[-1]) >= 0.25 or (abs(c60a[-1]) - abs(c20a[-1])) >= 0.25), "last_c20": c20a[-1], "last_c60": c60a[-1], "last_b20": b20a[-1]}
    except Exception:
        return {"valid": False}


def _compute_earnings_pead(df_1d: pd.DataFrame, earnings_hist: list) -> dict:
    if df_1d is None or df_1d.empty or not earnings_hist:
        return {"valid": False}
    try:
        d2p = {idx.strftime("%Y-%m-%d"): i for i, idx in enumerate(df_1d.index)}
        ops, cls, rows = df_1d["Open"].values.astype(float), df_1d["Close"].values.astype(float), []
        for e in reversed(earnings_hist):
            eds = str(e.get("date", ""))[:10]
            if eds not in d2p:
                try:
                    nx = (datetime.datetime.strptime(eds, "%Y-%m-%d") + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
                    if nx in d2p: eds = nx
                except Exception:
                    pass
            pos = d2p.get(eds, -1)
            if pos < 1 or pos + 5 >= len(cls) or cls[pos - 1] <= 0 or ops[pos] <= 0:
                continue
            rows.append({"date": eds[2:7], "gap": round((ops[pos] - cls[pos - 1]) / cls[pos - 1] * 100.0, 2), "drift5": round((cls[pos + 5] - cls[pos - 1]) / cls[pos - 1] * 100.0, 2)})
        return {"valid": True, "dates": [r["date"] for r in rows], "gaps": [r["gap"] for r in rows], "drifts5": [r["drift5"] for r in rows]} if len(rows) >= 2 else {"valid": False}
    except Exception:
        return {"valid": False}


def _distribute_vp_hist(lows: np.ndarray, highs: np.ndarray, weights: np.ndarray, p_min: float, bins: np.ndarray, n_bins: int) -> np.ndarray:
    hist = np.zeros(n_bins, dtype=float)
    bw = max((bins[-1] - p_min) / n_bins, 1e-6)
    for lo, hi, wv in zip(lows, highs, weights):
        if wv <= 0: continue
        if hi <= lo + 1e-6:
            hist[int(np.clip((lo - p_min) / bw, 0, n_bins - 1))] += wv
        else:
            sp = hi - lo
            for b in range(n_bins):
                ov = min(hi, bins[b + 1]) - max(lo, bins[b])
                if ov > 0: hist[b] += wv * (ov / sp)
    return hist


def _compute_vp(df_1d: pd.DataFrame, curr_px: float, is_jp: bool) -> dict:
    sub = df_1d.tail(250)
    if len(sub) < 20:
        return {"overhead_pct": 0.0, "poc_px": curr_px, "labels": [], "vols": [], "res_px": curr_px, "sup_px": curr_px}
    lo, hi, vo = sub["Low"].values.astype(float), sub["High"].values.astype(float), sub["Volume"].values.astype(float)
    eff = vo * np.power(0.5, np.arange(len(sub) - 1, -1, -1, dtype=float) / 60.0)
    p_min, p_max = float(np.min(lo)), float(np.max(hi))
    if p_max <= p_min: p_max = p_min + 1e-3
    bins = np.linspace(p_min, p_max, 15)
    hist = _distribute_vp_hist(lo, hi, eff, p_min, bins, 14)
    centers = [(bins[i] + bins[i + 1]) * 0.5 for i in range(14)]
    a_idx = [i for i, c in enumerate(centers) if c > curr_px * 1.005]
    b_idx = [i for i, c in enumerate(centers) if c < curr_px * 0.995]
    return {"overhead_pct": round(sum(hist[i] for i in a_idx) / max(float(np.sum(hist)), 1.0) * 100.0, 1), "poc_px": float(centers[int(np.argmax(hist))]), "labels": [_fmt_cur(c, is_jp) for c in centers], "vols": [round(float(v) / 1e6, 2) for v in hist], "res_px": float(centers[max(a_idx, key=lambda i: hist[i])]) if a_idx else curr_px * 1.05, "sup_px": float(centers[max(b_idx, key=lambda i: hist[i])]) if b_idx else curr_px * 0.95}


def _compute_hires_vp_28(df_1d: pd.DataFrame, curr_px: float, is_jp: bool) -> dict:
    if df_1d is None or len(df_1d) < 25:
        return {"valid": False}
    try:
        sub = df_1d.tail(250); n = len(sub)
        lo, hi, vo = sub["Low"].values.astype(float), sub["High"].values.astype(float), sub["Volume"].values.astype(float)
        p_min, p_max = float(np.min(lo)), float(np.max(hi))
        if p_max <= p_min:
            p_max = p_min + 1e-3
        bins = np.linspace(p_min, p_max, 29)
        ages = np.arange(n - 1, -1, -1, dtype=float)
        h_s = _distribute_vp_hist(lo, hi, np.where(ages < 20, vo, 0.0), p_min, bins, 28)
        h_m = _distribute_vp_hist(lo, hi, np.where(ages >= 20, vo * np.power(0.5, ages / 60.0), 0.0), p_min, bins, 28)
        tot = h_s + h_m; tsum = max(float(np.sum(tot)), 1.0)
        centers = [(bins[i] + bins[i + 1]) * 0.5 for i in range(28)]
        poc_i = int(np.argmax(tot))
        va, acc, lp, hp = {poc_i}, float(tot[poc_i]), poc_i - 1, poc_i + 1
        while acc < tsum * 0.70 and (lp >= 0 or hp < 28):
            vl, vh = float(tot[lp]) if lp >= 0 else -1.0, float(tot[hp]) if hp < 28 else -1.0
            if vh >= vl and hp < 28:
                va.add(hp); acc += vh; hp += 1
            elif lp >= 0:
                va.add(lp); acc += vl; lp -= 1
            else:
                break

        lvn_zones = []
        pos_tot = tot[tot > 0]
        if len(pos_tot) >= 5 and curr_px > 0:
            lvn_th = float(np.percentile(pos_tot, 22))
            cur_span, raw_spans = None, []
            for i in range(28):
                if tot[i] <= lvn_th:
                    if cur_span is None: cur_span = [i, i]
                    else: cur_span[1] = i
                elif cur_span is not None:
                    raw_spans.append(cur_span); cur_span = None
            if cur_span is not None:
                raw_spans.append(cur_span)
            for s_i, e_i in raw_spans:
                lo_px, hi_px = float(bins[s_i]), float(bins[e_i + 1])
                mid_px = (lo_px + hi_px) * 0.5
                if abs(mid_px - curr_px) / curr_px <= 0.08:
                    lvn_zones.append({"lo": round(lo_px, 2), "hi": round(hi_px, 2), "dir": "UP" if mid_px > curr_px else "DOWN"})
            lvn_zones = lvn_zones[:3]

        max_bin_val = float(np.max(tot)) if len(tot) else 0.0
        if max_bin_val >= 1e7:
            divisor, unit_label, dec = 1e6, "M株", 2
        else:
            divisor, unit_label, dec = 1e4, "万株", 1

        sb, mb = [], []
        for i in range(28):
            cs, cm = ("#f59e0b", "rgba(245,158,11,.45)") if i == poc_i else (("#38bdf8", "rgba(56,189,248,.35)") if i in va else ("#94a3b8", "rgba(100,116,139,.32)"))
            sb.append({"value": round(float(h_s[i]) / divisor, dec), "itemStyle": {"color": cs}})
            mb.append({"value": round(float(h_m[i]) / divisor, dec), "itemStyle": {"color": cm}})
        return {
            "valid": True, "labels": [_fmt_cur(c, is_jp) for c in centers],
            "short_bars": sb, "mid_bars": mb, "unit_label": unit_label,
            "poc_px": float(centers[poc_i]), "vah_px": float(centers[max(va)]), "val_px": float(centers[min(va)]),
            "curr_bin_idx": int(np.clip((curr_px - p_min) / max((p_max - p_min) / 28.0, 1e-6), 0, 27)),
            "lvn_zones": lvn_zones,
        }
    except Exception:
        return {"valid": False}


def _compute_bbw_squeeze(df_1d: pd.DataFrame) -> dict:
    if df_1d is None or len(df_1d) < 40:
        return {"valid": False}
    try:
        c = df_1d.tail(145)["Close"]
        ma, sd = c.rolling(20).mean(), c.rolling(20).std()
        up, dn = ma + 2.0 * sd, ma - 2.0 * sd
        vdf = pd.DataFrame({"c": c, "ma": ma, "up": up, "dn": dn, "bbw": ((up - dn) / ma.replace(0, np.nan)) * 100.0}).dropna().tail(120)
        if len(vdf) < 20: return {"valid": False}
        bv = vdf["bbw"].values.astype(float)
        pr = int(round(float(np.mean(bv <= bv[-1]) * 100.0)))
        return {"valid": True, "dates": [i.strftime("%m/%d") for i in vdf.index], "closes": [round(float(x), 2) for x in vdf["c"]], "ma20": [round(float(x), 2) for x in vdf["ma"]], "upper": [round(float(x), 2) for x in vdf["up"]], "lower": [round(float(x), 2) for x in vdf["dn"]], "band_diff": [round(float(u - l), 2) for u, l in zip(vdf["up"], vdf["dn"])], "bbw_pct_series": [int(round(float(np.mean(bv <= v) * 100.0))) for v in bv], "cur_pct": pr, "cur_bbw": round(float(bv[-1]), 1), "is_squeeze": bool(pr <= 20)}
    except Exception:
        return {"valid": False}


def _build_news_72h_timeline(all_72h_items: list) -> dict:
    if not all_72h_items: return {"valid": False}
    counts, scores = [0] * 6, [0.0] * 6
    for it in all_72h_items:
        ah = float(it.get("age_h", 999.0))
        if 0 <= ah <= 72.0:
            bi = int(np.clip(5 - int(ah // 12.0), 0, 5))
            counts[bi] += 1
            scores[bi] += (1.0 if it.get("sent") == "POS" else (-1.0 if it.get("sent") == "NEG" else 0.0)) * float(it.get("w_trust", 1.0))
    return {"valid": True, "labels": ["72-60h前", "60-48h前", "48-36h前", "36-24h前", "24-12h前", "直近12h"], "counts": counts, "scores": [round(x, 2) for x in scores]} if sum(counts) else {"valid": False}


def _extract_ledger_verify_history(verify_idx: list, is_jp: bool) -> list:
    if not isinstance(verify_idx, list):
        return []
    recs = []
    for r in verify_idx:
        if not isinstance(r, dict):
            continue
        r_jp = bool(r.get("is_jp", str(r.get("code", "")).endswith(".T")))
        if is_jp != r_jp:
            continue
        recs.append({
            "date": str(r.get("date", "")),
            "code": str(r.get("code", "")).replace(".T", ""),
            "cone": round(float(r.get("in_cone_pct", 0.0)), 1),
            "err": round(float(r.get("err_pct", 0.0)), 2),
            "err_unified": round(float(r.get("err_unified", r.get("err_pct", 0.0))), 2),
            "err_lab": round(float(r["err_lab"]), 2) if r.get("err_lab") is not None else None,
            "err_dd": round(float(r["err_dd"]), 2) if r.get("err_dd") is not None else None,
            "winner": str(r.get("winner") or "UNIFIED"),
        })
    return sorted(recs, key=lambda x: x["date"])[-15:]


def _detect_whale_anomaly(insider_tx: list, whale_news: list, ref_today_str: str) -> dict:
    bull, bear = [], []
    try: ref_d = datetime.datetime.strptime(ref_today_str, "%Y-%m-%d").date()
    except Exception: ref_d = datetime.date.today()
    for tx in insider_tx:
        tds = str(tx.get("date") or "").strip()
        if not tds: continue
        try:
            age = (ref_d - datetime.datetime.strptime(tds[:10], "%Y-%m-%d").date()).days
            if not (0 <= age <= 30): continue
        except Exception:
            continue
        tu = tx["text"].upper()
        if "PURCHASE" in tu or "BUY" in tu: bull.append(f"役員買付({tds}): {tx['insider']} ({_fmt_sh(tx['shares'])})")
        elif "SALE" in tu or "SELL" in tu: bear.append(f"役員売却({tds}): {tx['insider']} ({_fmt_sh(tx['shares'])})")
    for wn in whale_news:
        t, tu = wn["title"], wn["title"].upper()
        if any(k in t for k in ("新規保有", "買い増し", "保有割合増加", "5%超")) or any(k in tu for k in ("13D", "INSIDER BUY", "STAKE INCREASE", "ACQUIRES STAKE")):
            bull.append(f"大口買付: {t[:34]}")
        elif any(k in t for k in ("保有割合低下", "売却", "空売り残高増加", "売り増し")) or any(k in tu for k in ("INSIDER SELL", "CUTS STAKE", "SHORT INTEREST SURGE")):
            bear.append(f"大口売/空売: {t[:34]}")
    if len(bull) > len(bear): return {"detected": True, "dir": "BULL", "adj_pct": round(min(0.65, 0.25 * (len(bull) - len(bear))), 2), "summary": " / ".join(bull[:2])}
    if len(bear) > len(bull): return {"detected": True, "dir": "BEAR", "adj_pct": round(-min(0.65, 0.25 * (len(bear) - len(bull))), 2), "summary": " / ".join(bear[:2])}
    return {"detected": False, "dir": "NEUTRAL", "adj_pct": 0.0, "summary": "直近30日以内の特異な大口異変なし"}


def _detect_expansion_regime(has_actual: bool, last_act_idx: int, slots: list, actual_arr: list, locked_p85: list, locked_p15: list, is_locked: bool, vwap_arr: list, vwap_p2_arr: list, vwap_m2_arr: list, vwap_p1_arr: list, vwap_m1_arr: list, act_vol_map: dict, act_dir_map: dict, slot_vols: np.ndarray, rvol: float, catalyst_alert: dict = None) -> dict:
    res = {"active": False, "dir": "NONE", "reasons": [], "unconfirmed_catalyst": False, "label": "通常レジーム"}
    if not has_actual or last_act_idx < 1: return res
    rup, rdn, unconf = [], [], False
    if is_locked:
        vp = [(actual_arr[i], locked_p85[i], locked_p15[i]) for i in range(max(0, last_act_idx - 2), last_act_idx + 1) if actual_arr[i] is not None and locked_p85[i] is not None and locked_p15[i] is not None]
        if len(vp) >= 2:
            if all(a > hi for a, hi, _ in vp[-2:]): rup.append("朝ロック上限バンド(85%帯)を2本連続上抜け")
            if all(a < lo for a, _, lo in vp[-2:]): rdn.append("朝ロック下限バンド(15%帯)を2本連続下抜け")
    ca = actual_arr[last_act_idx]
    if rvol is not None and rvol >= 2.2 and ca is not None:
        if vwap_p2_arr[last_act_idx] is not None and ca > vwap_p2_arr[last_act_idx]: rup.append(f"大商いRVOL({rvol:.2f}x)＋VWAP+2σ突破")
        if vwap_m2_arr[last_act_idx] is not None and ca < vwap_m2_arr[last_act_idx]: rdn.append(f"大商いRVOL({rvol:.2f}x)＋VWAP-2σ割れ")
    rec3 = [i for i in range(max(0, last_act_idx - 4), last_act_idx + 1) if actual_arr[i] is not None][-3:]
    if len(rec3) == 3:
        d3 = [act_dir_map.get(slots[i], 0) for i in rec3]
        av3, mv3 = sum(float(act_vol_map.get(slots[i], 0.0)) for i in rec3), sum(float(slot_vols[i]) for i in rec3)
        rv3 = (av3 / mv3) if mv3 > 0 else 0.0
        vw, p1, m1 = vwap_arr[last_act_idx], vwap_p1_arr[last_act_idx], vwap_m1_arr[last_act_idx]
        if rv3 >= 3.0 and vw and p1 and m1 and ca is not None:
            zv = (ca - vw) / max(p1 - vw, 1e-4)
            if all(d > 0 for d in d3) and zv >= 1.5: rup.append(f"直近15分3連続陽線＋出来高{rv3:.1f}倍＋VWAP+{zv:.1f}σ（未確認カタリスト・踏み上げ初動）"); unconf = True
            elif all(d < 0 for d in d3) and zv <= -1.5: rdn.append(f"直近15分3連続陰線＋出来高{rv3:.1f}倍＋VWAP{zv:.1f}σ（未確認悪材料・投げ売り初動）"); unconf = True
    if isinstance(catalyst_alert, dict) and catalyst_alert.get("active"):
        if catalyst_alert.get("dir") == "POS": rup.append(f"速報特大カタリスト検知「{catalyst_alert.get('kw','')}」({catalyst_alert.get('age_min',1)}分前)")
        elif catalyst_alert.get("dir") == "NEG": rdn.append(f"速報悪材料カタリスト検知「{catalyst_alert.get('kw','')}」({catalyst_alert.get('age_min',1)}分前)")
    if rup and len(rup) >= len(rdn): return {"active": True, "dir": "UP", "reasons": rup, "unconfirmed_catalyst": unconf, "label": "急騰ブレイクモード"}
    if rdn: return {"active": True, "dir": "DOWN", "reasons": rdn, "unconfirmed_catalyst": unconf, "label": "急落ブレイクモード"}
    return res


def _detect_cvd_divergence(slots: list, actual_arr: list, cvd_arr: list, act_vol_map: dict) -> dict:
    pts = [(i, slots[i], actual_arr[i], cvd_arr[i], float(act_vol_map.get(slots[i], 0.0))) for i in range(len(slots)) if actual_arr[i] is not None and cvd_arr[i] is not None]
    if len(pts) < 7: return {"state": "WAIT", "label": "計測中", "color": "#94a3b8", "detail": "場中スイングデータ蓄積待ち", "marker": None}
    avg_v = float(np.mean([p[4] for p in pts]))
    sh, sl = [], []
    for idx in range(2, len(pts) - 2):
        pc, vc = pts[idx][2], pts[idx][4]
        if avg_v > 0 and vc < avg_v: continue
        wp = [pts[j][2] for j in range(idx - 2, idx + 3)]
        if pc >= max(wp) and pc > pts[idx - 1][2] and pc >= pts[idx + 1][2]: sh.append(pts[idx])
        if pc <= min(wp) and pc < pts[idx - 1][2] and pc <= pts[idx + 1][2]: sl.append(pts[idx])
    if len(sh) >= 2 and sh[-1][2] > sh[-2][2] * 1.0012 and sh[-1][3] < sh[-2][3]:
        return {"state": "DISTRIBUTION", "label": "上ヒゲ売り圧力", "color": "#ef4444", "detail": f"スイング高値更新（{sh[-2][1]}→{sh[-1][1]}）に対し、OHLCV疑似CVDが切り下げ。高値圏での上ヒゲ売り圧力・失速（弱気ダイバージェンス）の兆候。", "marker": {"time": sh[-1][1], "price": sh[-1][2], "name": "売り圧力", "color": "#ef4444"}}
    if len(sl) >= 2 and sl[-1][2] < sl[-2][2] * 0.9988 and sl[-1][3] > sl[-2][3]:
        return {"state": "ABSORPTION", "label": "下ヒゲ買い支え", "color": "#10b981", "detail": f"スイング安値更新（{sl[-2][1]}→{sl[-1][1]}）に対し、OHLCV疑似CVDが切り上げ。安値圏での下ヒゲ買い支え（強気ダイバージェンス）の兆候。", "marker": {"time": sl[-1][1], "price": sl[-1][2], "name": "買い支え", "color": "#10b981"}}
    lc = pts[-1][3]
    if lc > 0: return {"state": "ALIGNED_BULL", "label": "陽線出来高優位", "color": "#38bdf8", "detail": "OHLCV疑似CVDプラス圏で買い主導の推移。", "marker": None}
    if lc < 0: return {"state": "ALIGNED_BEAR", "label": "陰線出来高優位", "color": "#f59e0b", "detail": "OHLCV疑似CVDマイナス圏で売り主導の推移。", "marker": None}
    return {"state": "NEUTRAL", "label": "均衡", "color": "#94a3b8", "detail": "売り買いのデルタは均衡。", "marker": None}


def _evaluate_gap_open15(has_actual: bool, slots: list, actual_arr: list, vwap_arr: list, act_low_map: dict, act_high_map: dict, act_vol_map: dict, slot_vols: np.ndarray, prev_px: float) -> dict:
    if not has_actual or prev_px <= 0:
        return {"status": "WAIT", "label": "待機中", "color": "#94a3b8", "bias": 0.0, "detail": "", "show_gap_target": False}
    fp = [(i, slots[i], actual_arr[i], vwap_arr[i]) for i in range(len(slots)) if actual_arr[i] is not None][:3]
    if len(fp) < 3:
        return {"status": "WAIT", "label": "待機中", "color": "#94a3b8", "bias": 0.0, "detail": "", "show_gap_target": False}
    gp = (fp[0][2] - prev_px) / max(prev_px, 1e-4) * 100.0
    if abs(gp) < 0.20:
        return {"status": "FLAT", "label": "フラット寄り", "color": "#94a3b8", "bias": 0.0, "detail": f"寄付きギャップ {gp:+.2f}%（通常スタート）", "show_gap_target": False}
    rv15 = (sum(act_vol_map.get(sl, 0.0) for _, sl, _, _ in fp) / sum(float(slot_vols[i]) for i, _, _, _ in fp)) if sum(float(slot_vols[i]) for i, _, _, _ in fp) > 0 else 1.0
    lows3, highs3 = [act_low_map.get(sl, px) for _, sl, px, _ in fp], [act_high_map.get(sl, px) for _, sl, px, _ in fp]
    abv, blw = all(px >= vw for _, _, px, vw in fp if vw is not None), all(px <= vw for _, _, px, vw in fp if vw is not None)
    lp, lvw = fp[-1][2], fp[-1][3] or fp[-1][2]
    if gp >= 0.20:
        if abv and rv15 >= 1.5 and min(lows3[1:]) >= lows3[0] * 0.999:
            return {"status": "GAP_AND_GO_UP", "label": "Gap&Go 上昇確定", "color": "#10b981", "bias": 0.0045, "detail": f"GU({gp:+.2f}%)後15分すべてVWAP上・RVOL {rv15:.2f}x・寄り安値割れなし。窓は埋まらず上昇加速しやすい本物初動。", "show_gap_target": False}
        if rv15 < 1.0 or lp < lvw:
            return {"status": "GAP_AND_FADE_DOWN", "label": "Gap&Fade 窓埋警戒", "color": "#ef4444", "bias": -0.0045, "detail": f"GU({gp:+.2f}%)後に勢い失速（RVOL {rv15:.2f}x / VWAP割れ）。飛びつき買い危険・前日終値までの窓埋め警戒。", "show_gap_target": True}
        return {"status": "GU_HOLD", "label": "GU 様子見", "color": "#38bdf8", "bias": 0.001, "detail": f"GU({gp:+.2f}%)・RVOL {rv15:.2f}x。", "show_gap_target": False}
    if blw and rv15 >= 1.5 and max(highs3[1:]) <= highs3[0] * 1.001:
        return {"status": "GAP_AND_GO_DOWN", "label": "Gap&Go 下落確定", "color": "#ef4444", "bias": -0.0045, "detail": f"GD({gp:+.2f}%)後15分すべてVWAP下・RVOL {rv15:.2f}x。投げ売り継続の本物下落初動。", "show_gap_target": False}
    if rv15 < 1.0 or lp > lvw:
        return {"status": "GAP_AND_FADE_UP", "label": "Gap&Fade 窓埋反発", "color": "#10b981", "bias": 0.0045, "detail": f"GD({gp:+.2f}%)後に売り一巡（RVOL {rv15:.2f}x / VWAP回復）。前日終値に向けた窓埋め反発に優位性。", "show_gap_target": True}
    return {"status": "GD_HOLD", "label": "GD 様子見", "color": "#f59e0b", "bias": -0.001, "detail": f"GD({gp:+.2f}%)・RVOL {rv15:.2f}x。", "show_gap_target": False}


# =========================================================================
# 6. マクロ感応度・EV脈拍・3分岐ML・デュアル5分足軌道エンジン（moomoo実弾・オプション需給連動）
# =========================================================================
def _compute_macro_sens(stock_close: pd.Series, macro_data: dict) -> list:
    sr, res = stock_close.pct_change().dropna().tail(90), []
    for k, m in macro_data.items():
        if k == "VIX": continue
        j = pd.concat([sr.rename("stk"), m["series"].pct_change().dropna().rename("mac")], axis=1).dropna()
        if len(j) >= 20:
            corr, vm = float(j["stk"].corr(j["mac"])), float(j["mac"].var())
            beta = float(j["stk"].cov(j["mac"]) / vm) if vm > 1e-9 else 0.0
            res.append({"key": k, "label": m["label"], "corr": round(0.0 if np.isnan(corr) else corr, 2), "beta": round(0.0 if np.isnan(beta) else beta, 2), "latest_diff": m["diff_pct"]})
    return sorted(res, key=lambda x: abs(x["corr"]), reverse=True)


def _compute_dow_edge(df_1d: pd.DataFrame, is_jp: bool) -> tuple:
    rets = df_1d["Close"].pct_change().dropna() * 100.0
    stats = [{"dow": d, "label": "月火水木金"[d], "wr": int(round(float((sub > 0).mean() * 100.0), 0)) if len(sub) >= 3 else 50, "avg": round(float(sub.mean()), 2) if len(sub) >= 3 else 0.0} for d in range(5) for sub in (rets[rets.index.dayofweek == d],)]
    try: wd = datetime.datetime.strptime(_get_target_session_date(is_jp), "%Y-%m-%d").weekday()
    except Exception: wd = _get_market_now(is_jp).weekday()
    return stats, min(max(wd, 0), 4)


def _compute_wick_bias(df_1d: pd.DataFrame) -> float:
    sub = df_1d.tail(5)
    if len(sub) < 3: return 0.0
    o, h, l, c = sub["Open"].values, sub["High"].values, sub["Low"].values, sub["Close"].values
    rng = np.maximum(h - l, 1e-4)
    return round(float(np.clip((float(np.mean((np.minimum(o, c) - l) / rng)) - float(np.mean((h - np.maximum(o, c)) / rng))) * 0.8, -0.45, 0.45)), 2)


def _compute_self_calibration(stock_hist: dict, df_1d: pd.DataFrame, market_today_str: str) -> tuple:
    if not stock_hist or df_1d is None or df_1d.empty: return 0.0, 0
    cmap = {idx.strftime("%Y-%m-%d"): float(val) for idx, val in df_1d["Close"].items()}
    diffs = [(cmap[dk] - float(sn["p50"][-1])) / float(sn["p50"][-1]) * 100.0 for dk in sorted(stock_hist.keys()) if dk < market_today_str and stock_hist[dk].get("locked_premarket") is True and dk in cmap and (sn := stock_hist[dk]).get("p50") and float(sn["p50"][-1]) > 0]
    return (round(float(np.clip(np.mean(diffs[-5:]) * 0.40, -0.50, 0.50)), 2), len(diffs[-5:])) if diffs else (0.0, 0)


def _compute_ev_pulse_metrics(curr_px: float, tp_px: float, sl_px: float, is_long: bool, rem_sigma_pct: float, rem_drift_pct: float, rem_frac_now: float, has_actual: bool, mc_res: dict = None) -> dict:
    if curr_px <= 0 or tp_px <= 0 or sl_px <= 0:
        return {"status": "計測待機中", "color": "#94a3b8", "rr": 0.0, "be_wr": 50.0, "tb_fpt": 50.0, "edge_pct": 0.0, "basis_note": "現在値・成行基準"}
    risk = (curr_px - sl_px) if is_long else (sl_px - curr_px)
    reward = (tp_px - curr_px) if is_long else (curr_px - tp_px)
    if risk <= 0 or reward <= 0:
        return {"status": "条件破綻（見送り）", "color": "#ef4444", "rr": 0.0, "be_wr": 99.9, "tb_fpt": 0.0, "edge_pct": -99.9, "basis_note": "現在値・成行基準"}
    rr = reward / max(risk, curr_px * 0.002)
    be_wr = (1.0 / (1.0 + rr)) * 100.0
    if isinstance(mc_res, dict) and mc_res.get("valid"):
        tb_fpt = float(mc_res["tb_tp_prob"])
    else:
        tb_fpt = _calc_two_barrier_tp_prob(curr_px, tp_px, sl_px, is_long, rem_sigma_pct, rem_drift_pct)
    edge_pct = round(tb_fpt - be_wr, 1)

    if rr < 0.8 or edge_pct <= -10.0 or (has_actual and tb_fpt < 18.0 and rem_frac_now < 0.40):
        st_txt, col = "飛びつき禁止（EV悪化・押し目待ち）", "#ef4444"
    elif rr >= 1.4 and edge_pct >= 0.0:
        st_txt, col = "絶好の期待値ゾーン（執行優位）", "#10b981"
    else:
        st_txt, col = "標準レンジ（引きつけ待機）", "#38bdf8"
    return {"status": st_txt, "color": col, "rr": round(rr, 2), "be_wr": round(be_wr, 1), "tb_fpt": round(tb_fpt, 1), "edge_pct": edge_pct, "basis_note": "現在値・成行基準"}


def _detect_lead_lag_canary(df_5m: pd.DataFrame, df_bench_5m: pd.DataFrame, is_jp: bool, market_today_str: str, bench_beta_5m: float) -> dict:
    off = {"active": False, "dir": "NONE", "label": "", "color": "#94a3b8", "lag_gap": 0.0, "detail": ""}
    if df_5m is None or df_5m.empty or df_bench_5m is None or df_bench_5m.empty:
        return off
    try:
        ts = df_5m.copy(); ts["_d"] = _convert_5m_index_to_market_tz(ts, is_jp).strftime("%Y-%m-%d")
        tb = df_bench_5m.copy(); tb["_d"] = _convert_5m_index_to_market_tz(tb, is_jp).strftime("%Y-%m-%d")
        ss, sb = ts[ts["_d"] == market_today_str], tb[tb["_d"] == market_today_str]
        if len(ss) < 4 or len(sb) < 4:
            return off
        cs, cb = ss["Close"].values.astype(float), sb["Close"].values.astype(float)
        if cs[-4] <= 0 or cb[-4] <= 0:
            return off
        stk_15m = (cs[-1] - cs[-4]) / cs[-4] * 100.0
        bnc_15m = (cb[-1] - cb[-4]) / cb[-4] * 100.0
        exp_15m = bnc_15m * float(np.clip(bench_beta_5m, 0.2, 2.5))
        lag_gap = round(exp_15m - stk_15m, 2)
        if abs(bnc_15m) >= 0.15 and abs(lag_gap) >= 0.18:
            if lag_gap > 0:
                return {"active": True, "dir": "BULL_LAG", "label": "買い出遅れ検知", "color": "#10b981", "lag_gap": lag_gap, "detail": f"先行指数が直近15分で {bnc_15m:+.2f}%（β換算 {exp_15m:+.2f}%）に対し、本銘柄は {stk_15m:+.2f}%（遅行差 {lag_gap:+.2f}%）→ 追従上昇の初動候補"}
            return {"active": True, "dir": "BEAR_LAG", "label": "売り出遅れ警戒", "color": "#ef4444", "lag_gap": lag_gap, "detail": f"先行指数が直近15分で {bnc_15m:+.2f}%（β換算 {exp_15m:+.2f}%）に対し、本銘柄は {stk_15m:+.2f}%（遅行差 {lag_gap:+.2f}%）→ 遅行連れ安リスクに警戒"}
    except Exception:
        pass
    return off


def _extract_lab_side(active_lab: dict) -> str:
    if not isinstance(active_lab, dict): return "LONG"
    side = active_lab.get("side") or (active_lab.get("strat", {}).get("side") if isinstance(active_lab.get("strat"), dict) else None)
    return str(side or "LONG").upper()


def _parse_float_safe(val, default_val=None):
    if val is None: return default_val
    if isinstance(val, (int, float)): return float(val) if not np.isnan(float(val)) else default_val
    m = re.search(r"[-+]?[0-9]*\.?[0-9]+", str(val).replace(",", ""))
    try: return float(m.group(0)) if m else default_val
    except Exception: return default_val


def _extract_council_summary_text(lab_council) -> str:
    if isinstance(lab_council, dict):
        return str(lab_council.get("verdict") or lab_council.get("conclusion") or lab_council.get("summary") or "").strip()
    if isinstance(lab_council, list):
        filtered = [t for t in lab_council if isinstance(t, dict) and not t.get("is_user") and "round" not in t]
        for t in reversed(filtered):
            if "NEXUS" in str(t.get("speaker", "")).upper():
                txt = str(t.get("text") or "").strip()
                if txt:
                    return txt
        tail_txts = [str(t.get("text") or "").strip() for t in filtered[-2:] if str(t.get("text") or "").strip()]
        return " / ".join(tail_txts)
    return ""


def _extract_lab_quant_modifiers(active_lab: dict, lab_council) -> dict:
    res = {"has_lab": False, "lab_trust_mult": 1.0, "vpin_vboost": 1.0, "kyle_vboost": 1.0, "kyle_warn": False, "vpin_val": None, "kyle_val": None, "rs_30m": None, "council_caution": False, "wf_pf": None, "wf_wr": None}
    if not isinstance(active_lab, dict) or not active_lab:
        return res
    res["has_lab"] = True
    trust = 1.0
    wf22 = next((active_lab[k] for k in ("wf_22d", "walk_forward_22d", "forward_test") if isinstance(active_lab.get(k), dict)), {})
    if wf22:
        pf_v, wr_v = _parse_float_safe(wf22.get("pf", wf22.get("profit_factor"))), _parse_float_safe(wf22.get("win_rate", wf22.get("actual_win_rate")))
        res["wf_pf"], res["wf_wr"] = pf_v, wr_v
        if (pf_v is not None and pf_v < 1.0) or (wr_v is not None and wr_v < 45.0): trust = 0.35
        elif (pf_v is not None and pf_v >= 1.5) and (wr_v is not None and wr_v >= 55.0): trust = 1.15
    ctxt = _extract_council_summary_text(lab_council).upper()
    if ctxt and any(kw in ctxt for kw in ("見送り", "回避", "様子見", "NO TRADE", "HOLD", "ENTRY不可", "GRADE-C")):
        trust *= 0.45; res["council_caution"] = True
    res["lab_trust_mult"] = round(float(np.clip(trust, 0.10, 1.30)), 3)

    qi = next((active_lab[k] for k in ("quant_metrics", "quants") if isinstance(active_lab.get(k), dict)), {})
    vpin_v = _parse_float_safe(qi.get("vpin", active_lab.get("vpin")))
    kyle_v = _parse_float_safe(qi.get("kyle_lambda", active_lab.get("kyle_lambda")))
    rs30_v = _parse_float_safe(qi.get("rs_30m", active_lab.get("intraday_rs_30m")))
    res.update({"vpin_val": vpin_v, "kyle_val": kyle_v, "rs_30m": rs30_v})
    if vpin_v is not None and vpin_v > 0.55:
        res["vpin_vboost"] = round(float(1.0 + min((vpin_v - 0.55) * 0.65, 0.25)), 3)
    kyle_norm_flag = bool(qi.get("kyle_normalized", active_lab.get("kyle_normalized", False)))
    if kyle_v is not None and (kyle_norm_flag or (0.0 < abs(kyle_v) <= 0.1)):
        if abs(kyle_v) > 0.006:
            res["kyle_vboost"] = round(float(1.0 + min((abs(kyle_v) - 0.006) * 18.0, 0.18)), 3)
        if abs(kyle_v) >= 0.012:
            res["kyle_warn"] = True
    return res


def _fit_short_3way_logreg(df_5m: pd.DataFrame, is_jp: bool, slots: list, slot_vols: np.ndarray, atr_pct: float, horizon_slots: int = 6) -> dict:
    empty = {"fitted": False, "n_samples": 0, "W": None, "b": None, "mu": None, "sd": None}
    if df_5m is None or df_5m.empty or len(df_5m) < 80: return empty
    try:
        mt_str = _get_market_now(is_jp).strftime("%Y-%m-%d")
        tmp = df_5m.copy(); idx_dt = _convert_5m_index_to_market_tz(tmp, is_jp)
        tmp["_d"], tmp["_hm"] = idx_dt.strftime("%Y-%m-%d"), idx_dt.strftime("%H:%M")
        smap = {sl: i for i, sl in enumerate(slots)}
        cum_avg_v = np.cumsum(slot_vols) if len(slot_vols) == len(slots) else np.zeros(len(slots))
        th = float(np.clip((atr_pct / 100.0) * 0.14, 0.0018, 0.0045))
        day_samples = []
        for ds, sub in sorted(tmp.groupby("_d"), key=lambda x: x[0]):
            if ds == mt_str or len(sub) < horizon_slots + 8: continue
            sv = sub[sub["_hm"].isin(smap)]
            if len(sv) < horizon_slots + 8: continue
            cl = sv["Close"].values.astype(float)
            op = sv["Open"].values.astype(float) if "Open" in sv.columns else cl
            hi = sv["High"].values.astype(float) if "High" in sv.columns else cl
            lo = sv["Low"].values.astype(float) if "Low" in sv.columns else cl
            vo = np.maximum(sv["Volume"].values.astype(float), 0.0) if "Volume" in sv.columns else np.zeros(len(cl))
            hms, nd = sv["_hm"].values, len(cl)
            vw_d, cvd_d, cv_d = np.zeros(nd), np.zeros(nd), np.zeros(nd)
            cpv, cv, ccvd = 0.0, 0.0, 0.0
            for k in range(nd):
                cpv += ((hi[k] + lo[k] + cl[k]) / 3.0) * vo[k]; cv += vo[k]
                vw_d[k] = (cpv / cv) if cv > 0 else cl[k]
                hls = hi[k] - lo[k]
                clv = (((cl[k] - lo[k]) - (hi[k] - cl[k])) / hls) if hls > 1e-6 else (1.0 if cl[k] > op[k] else (-1.0 if cl[k] < op[k] else 0.0))
                ccvd += clv * vo[k]; cvd_d[k], cv_d[k] = ccvd, cv
            dx, dy = [], []
            for k in range(3, nd - horizon_slots):
                cn, cf = cl[k], cl[k + horizon_slots]
                if cn <= 0 or cf <= 0: continue
                vwn, cb = vw_d[k] or cn, cl[max(0, k - 6)] or cn
                si = smap.get(hms[k], -1)
                acv = float(cum_avg_v[si]) if 0 <= si < len(cum_avg_v) else 0.0
                lrvol = math.log(max(cv_d[k] / acv, 0.1)) if (acv > 0 and cv_d[k] > 0) else 0.0
                fr = (cf - cn) / cn
                dx.append([(cn - vwn) / vwn, (cn - cb) / cb, lrvol, math.tanh(cvd_d[k] / max(cv_d[k] * 0.25, 1.0))])
                dy.append(0 if fr > th else (2 if fr < -th else 1))
            if dx:
                day_samples.append((ds, dx, dy))

        tot_ns = sum(len(d[1]) for d in day_samples)
        if len(day_samples) < 8 or tot_ns < 80:
            return {**empty, "n_samples": tot_ns}

        val_days = day_samples[-5:]
        trn_days = day_samples[:-5]
        Xr_tr = [r for _, dx, _ in trn_days for r in dx]
        yr_tr = [y_i for _, _, dy in trn_days for y_i in dy]
        Xr_va = [r for _, dx, _ in val_days for r in dx]
        yr_va = [y_i for _, _, dy in val_days for y_i in dy]
        if len(Xr_tr) < 50 or len(Xr_va) < 15:
            return {**empty, "n_samples": tot_ns}

        def _train_gd(X_arr, y_arr):
            ns_l = len(X_arr)
            mu_l = np.mean(X_arr, axis=0)
            sd_l = np.where(np.std(X_arr, axis=0) < 1e-6, 1.0, np.std(X_arr, axis=0))
            Xs_l = (X_arr - mu_l) / sd_l
            Yoh_l = np.zeros((ns_l, 3)); Yoh_l[np.arange(ns_l), y_arr] = 1.0
            W_l, b_l = np.zeros((4, 3)), np.zeros(3)
            for _ in range(120):
                lg = Xs_l @ W_l + b_l; lg -= np.max(lg, axis=1, keepdims=True)
                ex = np.exp(lg); pr = ex / np.sum(ex, axis=1, keepdims=True)
                df = (pr - Yoh_l) / ns_l
                W_l -= 0.15 * ((Xs_l.T @ df) + 0.05 * W_l); b_l -= 0.15 * np.sum(df, axis=0)
            return W_l, b_l, mu_l, sd_l, Yoh_l

        X_tr_np, y_tr_np = np.array(Xr_tr, dtype=float), np.array(yr_tr, dtype=int)
        X_va_np, y_va_np = np.array(Xr_va, dtype=float), np.array(yr_va, dtype=int)
        W_tr, b_tr, mu_tr, sd_tr, Yoh_tr = _train_gd(X_tr_np, y_tr_np)

        Xs_va = (X_va_np - mu_tr) / sd_tr
        lg_va = Xs_va @ W_tr + b_tr; lg_va -= np.max(lg_va, axis=1, keepdims=True)
        ex_va = np.exp(lg_va); pr_va = ex_va / np.sum(ex_va, axis=1, keepdims=True)
        Yoh_va = np.zeros((len(X_va_np), 3)); Yoh_va[np.arange(len(X_va_np)), y_va_np] = 1.0

        model_brier = float(np.mean(np.sum((pr_va - Yoh_va) ** 2, axis=1)))
        base_prior = np.mean(Yoh_tr, axis=0, keepdims=True)
        base_brier = float(np.mean(np.sum((base_prior - Yoh_va) ** 2, axis=1)))
        if not (model_brier < base_brier):
            return {**empty, "n_samples": tot_ns}

        X_all = np.vstack([X_tr_np, X_va_np])
        y_all = np.concatenate([y_tr_np, y_va_np])
        W, b, mu, sd, _ = _train_gd(X_all, y_all)
        return {"fitted": True, "n_samples": len(X_all), "W": W, "b": b, "mu": mu, "sd": sd}
    except Exception:
        return empty


@st.cache_data(ttl=3600)
def _fit_short_3way_logreg_cached(fc_code: str, market_today_str: str, n_rows: int, atr_pct_q: float, is_jp: bool, slots_tuple: tuple, horizon_slots: int, _df_5m: pd.DataFrame, _slot_vols: np.ndarray) -> dict:
    return _fit_short_3way_logreg(_df_5m, is_jp, list(slots_tuple), _slot_vols, atr_pct_q, horizon_slots=horizon_slots)


def _apply_hvn_ob_bounce(mid: float, ref_px: float, hvn_wall_px: float, ob_sup_px: float, vp: dict, exp_dir: str = "NONE") -> float:
    if ref_px <= 0: return mid
    is_hvn = hvn_wall_px > ref_px * 1.002
    res_w = hvn_wall_px if is_hvn else (float(vp.get("res_px", 0.0)) if float(vp.get("res_px", 0.0)) > ref_px * 1.002 else 0.0)
    is_ob = 0 < ob_sup_px < ref_px * 0.998
    sup_f = ob_sup_px if is_ob else (float(vp.get("sup_px", 0.0)) if 0 < float(vp.get("sup_px", 0.0)) < ref_px * 0.998 else 0.0)
    if exp_dir == "UP":
        fls = [p for p in (hvn_wall_px, float(vp.get("res_px", 0.0)), sup_f) if 0 < p < ref_px * 0.999]
        if fls and mid < max(fls) * 1.003:
            bf = max(fls) * 1.003; return bf - (bf - mid) * 0.30
        return mid
    if exp_dir == "DOWN":
        cls = [p for p in (ob_sup_px, float(vp.get("sup_px", 0.0)), res_w) if p > ref_px * 1.001]
        if cls and mid > min(cls) * 0.997:
            bc = min(cls) * 0.997; return bc + (mid - bc) * 0.30
        return mid
    if res_w > 0 and mid > res_w * 0.995:
        damp = 0.35 if is_hvn else (0.45 if vp.get("overhead_pct", 0.0) >= 35.0 else 1.0)
        if damp < 1.0: mid = res_w * 0.995 + (mid - res_w * 0.995) * damp
    if sup_f > 0 and mid < sup_f * 1.005:
        mid = sup_f * 1.005 - (sup_f * 1.005 - mid) * (0.38 if is_ob else 0.65)
    return mid


def _compute_short_horizon_3way(has_actual: bool, last_act_idx: int, n_slots: int, anchor_px: float, cur_vwap: float, mom_30m: float, rvol: float, cvd_div: dict, gap_open15: dict, bench_live_alpha_adj: float, knn_moves: dict, slot_means: np.ndarray, slot_inc_stds: np.ndarray, vboost: float, hvn_wall_px: float, ob_sup_px: float, vp: dict, shock_ext_pct: float = 0.0, horizon_slots: int = 6, ml_model: dict = None, cum_cvd_now: float = 0.0, cum_vol_now: float = 0.0, lab_dir_score: float = 0.0, lab_rs30: float = None, exp_dir: str = "NONE", unified_meta: dict = None, stale_trading: bool = False) -> dict:
    empty = {"active": False, "horizon": 0, "end_idx": -1, "p_up": 33, "p_flat": 34, "p_down": 33, "ml_used": False, "ml_samples": 0, "up_path": [None] * n_slots, "flat_path": [None] * n_slots, "down_path": [None] * n_slots}
    if (not has_actual) or stale_trading or last_act_idx < 0 or anchor_px <= 0: return empty
    horizon = min(int(horizon_slots), n_slots - 1 - last_act_idx)
    if horizon < 1: return empty
    end_idx = last_act_idx + horizon
    vw_ref = cur_vwap if (cur_vwap is not None and cur_vwap > 0) else anchor_px
    vw_gap = (anchor_px - vw_ref) / max(vw_ref, 1e-4)
    lu, lf, ld = 0.0, 0.18, 0.0

    if abs(vw_gap) <= 0.0015: lf += 0.42
    elif vw_gap > 0: lu += float(np.clip(vw_gap * 85.0, 0.15, 1.05)); ld -= float(np.clip(vw_gap * 45.0, 0.05, 0.55))
    else: ld += float(np.clip(-vw_gap * 85.0, 0.15, 1.05)); lu -= float(np.clip(-vw_gap * 45.0, 0.05, 0.55))

    if abs(mom_30m) <= 0.0012: lf += 0.30
    elif mom_30m > 0: lu += float(np.clip(mom_30m * 95.0, 0.10, 1.15))
    else: ld += float(np.clip(-mom_30m * 95.0, 0.10, 1.15))

    if rvol is not None:
        if rvol >= 1.4:
            rb = float(np.clip((rvol - 1.0) * 0.42, 0.15, 0.85))
            if mom_30m >= 0 and vw_gap >= -0.001: lu += rb
            elif mom_30m < 0 and vw_gap <= 0.001: ld += rb
            lf -= rb * 0.65
        elif rvol < 0.85:
            lf += 0.68; lu -= 0.25; ld -= 0.25

    cst = cvd_div.get("state", "NEUTRAL")
    if cst == "ABSORPTION": lu += 0.62; ld -= 0.45
    elif cst == "ALIGNED_BULL": lu += 0.34
    elif cst == "DISTRIBUTION": ld += 0.62; lu -= 0.45
    elif cst == "ALIGNED_BEAR": ld += 0.34

    for val, mul, lo_c, hi_c in ((float(gap_open15.get("bias", 0.0)), 90.0, 0.10, 0.50), (bench_live_alpha_adj, 55.0, 0.05, 0.55)):
        if val > 0: lu += float(np.clip(val * mul, lo_c, hi_c))
        elif val < 0: ld += float(np.clip(-val * mul, lo_c, hi_c))

    kr = float(knn_moves.get(end_idx, 0.0)) if isinstance(knn_moves, dict) else 0.0
    if abs(kr) <= 0.0015: lf += 0.25
    elif kr > 0: lu += float(np.clip(kr * 75.0, 0.08, 0.65))
    else: ld += float(np.clip(-kr * 75.0, 0.08, 0.65))

    if lab_dir_score > 0.01: lu += float(np.clip(lab_dir_score * 0.48, 0.0, 0.55))
    elif lab_dir_score < -0.01: ld += float(np.clip(-lab_dir_score * 0.48, 0.0, 0.55))

    if isinstance(unified_meta, dict) and unified_meta.get("active"):
        mu_u = float(unified_meta.get("mu_unified_pct", 0.0) or 0.0)
        u_st = str(unified_meta.get("state") or "")
        if u_st == "ALIGNED":
            if mu_u > 0.05: lu += float(np.clip(mu_u * 0.28, 0.08, 0.45))
            elif mu_u < -0.05: ld += float(np.clip(-mu_u * 0.28, 0.08, 0.45))
        elif u_st == "PULLBACK_J":
            lf += 0.18

    if lab_rs30 is not None:
        if lab_rs30 > 0.15: lu += float(np.clip(lab_rs30 * 0.22, 0.05, 0.40))
        elif lab_rs30 < -0.15: ld += float(np.clip(-lab_rs30 * 0.22, 0.05, 0.40))
    if exp_dir == "UP": lu += 0.55; ld -= 0.35
    elif exp_dir == "DOWN": ld += 0.55; lu -= 0.35
    if shock_ext_pct > 0.01: lu += float(np.clip(shock_ext_pct * 0.70, 0.0, 1.40)); ld -= float(np.clip(shock_ext_pct * 0.35, 0.0, 0.70))
    elif shock_ext_pct < -0.01: ld += float(np.clip(-shock_ext_pct * 0.70, 0.0, 1.40)); lu -= float(np.clip(-shock_ext_pct * 0.35, 0.0, 0.70))

    lg_r = np.array([lu, lf, ld]); lg_r -= np.max(lg_r); pr_f = np.exp(lg_r) / np.sum(np.exp(lg_r))
    ml_used, ml_n = False, int(ml_model.get("n_samples", 0)) if isinstance(ml_model, dict) else 0
    if isinstance(ml_model, dict) and ml_model.get("fitted") and ml_n >= 60:
        try:
            xn = np.array([vw_gap, mom_30m, math.log(max(float(rvol), 0.1)) if (rvol and rvol > 0) else 0.0, math.tanh(float(cum_cvd_now) / max(float(cum_vol_now) * 0.25, 1.0))])
            lm = ((xn - ml_model["mu"]) / ml_model["sd"]) @ ml_model["W"] + ml_model["b"]; lm -= np.max(lm)
            pm = np.exp(lm) / np.sum(np.exp(lm))
            wm = float(np.clip(ml_n / (ml_n + 120.0), 0.25, 0.70)) * (0.65 if exp_dir in ("UP", "DOWN") else 1.0)
            pr_f = wm * pm + (1.0 - wm) * pr_f; pr_f /= np.sum(pr_f); ml_used = True
        except Exception:
            pass

    pp = pr_f * 100.0
    p_up, p_dn = int(np.clip(round(float(pp[0])), 2, 96)), int(np.clip(round(float(pp[2])), 2, 96))
    p_fl = 100 - p_up - p_dn
    if p_fl < 2:
        p_fl = 2
        if p_up >= p_dn: p_up = 98 - p_dn
        else: p_dn = 98 - p_up

    up_p, fl_p, dn_p = [None] * n_slots, [None] * n_slots, [None] * n_slots
    up_p[last_act_idx] = fl_p[last_act_idx] = dn_p[last_act_idx] = round(float(anchor_px), 2)
    am, vmid, sr = float(slot_means[last_act_idx]), 0.5 * (anchor_px + vw_ref), shock_ext_pct / 100.0
    for k in range(1, horizon + 1):
        idx, sf = last_act_idx + k, k / max(horizon, 1)
        cs = max(float(np.sqrt(np.sum(slot_inc_stds[last_act_idx + 1:idx + 1] ** 2))) * vboost, 0.0014 * math.sqrt(k))
        md = float(slot_means[idx]) - am
        ls = 0.45 * md + 0.55 * (float(knn_moves[idx]) if (isinstance(knn_moves, dict) and idx in knn_moves) else md)
        ur = max(_apply_hvn_ob_bounce(anchor_px * (1.0 + ls * 0.72 + cs * 1.05 + max(0.0, sr) * 0.45 * sf), anchor_px, hvn_wall_px, ob_sup_px, vp, exp_dir), anchor_px * (1.0 + 0.0005 * k))
        fr = _apply_hvn_ob_bounce(anchor_px + (vmid - anchor_px) * (0.45 * sf) + anchor_px * (ls * 0.40 + sr * 0.15 * sf), anchor_px, hvn_wall_px, ob_sup_px, vp, exp_dir)
        dr = max(min(_apply_hvn_ob_bounce(anchor_px * (1.0 + ls * 0.72 - cs * 1.05 - max(0.0, -sr) * 0.45 * sf), anchor_px, hvn_wall_px, ob_sup_px, vp, exp_dir), anchor_px * (1.0 - 0.0005 * k)), anchor_px * 0.5)
        up_p[idx], fl_p[idx], dn_p[idx] = round(float(ur), 2), round(float(fr), 2), round(float(dr), 2)
    return {"active": True, "horizon": horizon, "end_idx": end_idx, "p_up": p_up, "p_flat": p_fl, "p_down": p_dn, "ml_used": ml_used, "ml_samples": ml_n, "up_path": up_p, "flat_path": fl_p, "down_path": dn_p}


def _compute_bayesian_scenario_probs(has_actual: bool, curr_px: float, anchor_base_close: float, est_open_gap_pct: float, est_close_chg: float, bull_trig: float, bull_target: float, bear_trig: float, bear_target: float, rem_sigma_pct: float, rem_drift_pct: float, rvol: float, cvd_div: dict, gap_open15: dict, cur_vwap: float, shock_ext_pct: float = 0.0, exp_dir: str = "NONE", mc_res: dict = None) -> dict:
    fb, fbr = _calc_first_passage_prob(curr_px, bull_trig, rem_sigma_pct, rem_drift_pct) / 100.0, _calc_first_passage_prob(curr_px, bear_trig, rem_sigma_pct, rem_drift_pct) / 100.0
    if isinstance(mc_res, dict) and mc_res.get("valid"):
        fpt_b = float(mc_res["bull_touch_prob"]) if "bull_touch_prob" in mc_res else round(fb * 100.0, 1)
        fpt_br = float(mc_res["bear_touch_prob"]) if "bear_touch_prob" in mc_res else round(fbr * 100.0, 1)
        return {
            "bull": float(mc_res["p_bull"]),
            "range": float(mc_res["p_range"]),
            "fade": float(mc_res["p_fade"]),
            "bear": float(mc_res["p_bear"]),
            "fpt_bull_pct": fpt_b,
            "fpt_bear_pct": fpt_br,
        }
    lb = math.log(max(fb, 0.05)) + est_close_chg * 0.35 + shock_ext_pct * 0.60
    lbr = math.log(max(fbr, 0.05)) - est_close_chg * 0.35 - shock_ext_pct * 0.60
    lr = math.log(max(1.0 - max(fb, fbr), 0.15)) + 0.55 - abs(est_close_chg) * 0.20
    lf = math.log(max(min(abs(est_open_gap_pct) / 2.5, 0.75), 0.08)) + 0.35
    if exp_dir == "UP": lb += 0.90; lr -= 0.35; lf -= 0.45
    elif exp_dir == "DOWN": lbr += 0.90; lr -= 0.35; lf -= 0.45
    if rvol is not None:
        if rvol >= 1.5:
            bs = min((rvol - 1.0) * 0.45, 0.90)
            if est_close_chg >= 0: lb += bs
            else: lbr += bs
            lr -= bs * 0.5
        elif rvol < 0.85: lr += 0.45; lf += 0.35; lb -= 0.30; lbr -= 0.30
    if has_actual and cur_vwap and cur_vwap > 0:
        vd = (curr_px - cur_vwap) / cur_vwap * 100.0
        lb += float(np.clip(vd * 0.55, -0.8, 0.8)); lbr -= float(np.clip(vd * 0.55, -0.8, 0.8))
        if (est_open_gap_pct > 0.25 and vd < -0.15) or (est_open_gap_pct < -0.25 and vd > 0.15): lf += 0.65
    gs = gap_open15.get("status", "WAIT")
    if gs == "GAP_AND_GO_UP": lb += 0.75; lf -= 0.60
    elif gs == "GAP_AND_GO_DOWN": lbr += 0.75; lf -= 0.60
    elif gs in ("GAP_AND_FADE_DOWN", "GAP_AND_FADE_UP"): lf += 0.85; lr += 0.20
    cs = cvd_div.get("state", "NEUTRAL")
    if cs == "DISTRIBUTION": lbr += 0.45; lf += 0.40; lb -= 0.45
    elif cs == "ABSORPTION": lb += 0.45; lf += 0.40; lbr -= 0.45
    lg = np.array([lb, lr, lf, lbr]); lg -= np.max(lg); ps = (np.exp(lg) / np.sum(np.exp(lg))) * 100.0
    pb, pr, pf = round(float(ps[0]), 1), round(float(ps[1]), 1), round(float(ps[2]), 1)
    return {"bull": pb, "range": pr, "fade": pf, "bear": round(max(0.5, 100.0 - pb - pr - pf), 1), "fpt_bull_pct": round(fb * 100.0, 1), "fpt_bear_pct": round(fbr * 100.0, 1)}


def _audit_meta_labeling_accuracy(verify_idx: list, fc_code: str, is_jp: bool, cur_regime: str, cur_rvol: float, cur_gap_pct: float) -> dict:
    if not isinstance(verify_idx, list) or not verify_idx:
        return {"rank": "計測中", "color": "#94a3b8", "n": 0, "hit_rate": 0.0, "mean_err": 0.0, "detail": "事前ロック検証データ蓄積中"}
    c_gb = abs(cur_gap_pct) >= 0.8
    matched, all_m = [], []
    for r in verify_idx:
        if not isinstance(r, dict): continue
        r_jp = bool(r.get("is_jp", str(r.get("code", "")).endswith(".T")))
        if is_jp != r_jp: continue
        ic, ep = float(r.get("in_cone_pct", -1.0)), float(r.get("err_pct", -1.0))
        if ic < 0 or ep < 0: continue
        rec = {"regime": str(r.get("regime_code") or "NEUTRAL"), "gap_big": bool(r.get("gap_big", False)), "in_cone": ic, "err_pct": ep}
        all_m.append(rec)
        if rec["regime"] == cur_regime and rec["gap_big"] == c_gb: matched.append(rec)
    tgt = matched if len(matched) >= 3 else all_m
    if len(tgt) < 3:
        return {"rank": "計測中", "color": "#94a3b8", "n": len(tgt), "hit_rate": 0.0, "mean_err": 0.0, "detail": f"大引け確定済みの事前ロック検証が {len(tgt)}件（3件以上でランク判定）"}
    ac, ae = float(np.mean([r["in_cone"] for r in tgt])), float(np.mean([r["err_pct"] for r in tgt]))
    scope = f"{cur_regime}・{'大Gap' if c_gb else '通常Gap'}" if len(matched) >= 3 else ("日本株全体" if is_jp else "米国株全体")
    rank, col = ("A", "#10b981") if (ac >= 72.0 and ae <= 0.85) else (("B", "#38bdf8") if (ac >= 58.0 and ae <= 1.35) else (("C", "#f59e0b") if ac >= 45.0 else ("D", "#ef4444")))
    return {"rank": rank, "color": col, "n": len(tgt), "hit_rate": round(ac, 1), "mean_err": round(ae, 2), "detail": f"{scope} (大引け確定 N={len(tgt)}): 予測帯収束率 {ac:.1f}% / 平均誤差 {ae:.2f}%"}


def _compute_lab_dd_fusion(active_lab: dict, traj: dict, short_3way: dict, scen_probs: dict, curr_px: float, is_jp: bool, active_dip_px: float, active_dip_time: str, active_peak_px: float, active_peak_time: str, active_bull_tgt: float, active_bear_tgt: float, active_bull_trig: float, active_bear_trig: float, active_close_chg: float, exp_reg: dict, cvd_div: dict) -> dict:
    if not isinstance(active_lab, dict) or not active_lab or curr_px <= 0:
        return {"has_lab": False}
    l_side = _extract_lab_side(active_lab)
    is_long = (l_side != "SHORT")
    sgn = 1.0 if is_long else -1.0
    l_exp = float(active_lab.get("expect_pct", 55.0) or 55.0)
    l_tp, l_sl = float(active_lab.get("tp", active_lab.get("raw_tp", 0.0)) or 0.0), float(active_lab.get("sl", active_lab.get("raw_sl", 0.0)) or 0.0)
    l_vwap, l_ob = float(active_lab.get("vwap", active_lab.get("raw_vwap", 0.0)) or 0.0), float(active_lab.get("ob_support_px", 0.0) or 0.0)
    l_grade = str(active_lab.get("exec_grade", "Grade-B")).split("（")[0]
    def_sh = 100 if is_jp else 10
    raw_sh = (active_lab.get("lot_info") or {}).get("shares") if isinstance(active_lab.get("lot_info"), dict) else None
    l_shares = int(raw_sh) if (raw_sh is not None and int(raw_sh) > 0) else def_sh
    l_emode = str((active_lab.get("strat") or {}).get("entry_mode", "押し目・ブレイク確認") if isinstance(active_lab.get("strat"), dict) else "押し目・ブレイク確認")

    ds = 50.0 + float(np.clip(sgn * active_close_chg * 6.5, -18.0, 18.0)) + sgn * (float(scen_probs["bull"]) - float(scen_probs["bear"])) * 0.20
    if short_3way.get("active"): ds += sgn * (float(short_3way["p_up"]) - float(short_3way["p_down"])) * 0.25
    if exp_reg.get("active"): ds += 10.0 if ((is_long and exp_reg.get("dir") == "UP") or (not is_long and exp_reg.get("dir") == "DOWN")) else -14.0
    cst = cvd_div.get("state")
    if cst == ("ABSORPTION" if is_long else "DISTRIBUTION"): ds += 6.0
    elif cst == ("DISTRIBUTION" if is_long else "ABSORPTION"): ds -= 8.0
    ds = float(np.clip(ds, 10.0, 98.0))
    f_sc = round(l_exp * 0.50 + ds * 0.50, 1)
    supp = (active_close_chg >= -0.15) if is_long else (active_close_chg <= 0.15)
    s_st, s_col = ("完全同期（高確度執行）", "#10b981") if (supp and f_sc >= 68.0) else (("概ね一致（押し目引きつけ）", "#38bdf8") if (supp or f_sc >= 55.0) else ("乖離警戒（時間・反転待ち）", "#f59e0b"))

    we_d = traj.get("weights_evolution") if isinstance(traj, dict) else {}
    atr_pct_f = float(we_d.get("atr_pct", 2.0) or 2.0) / 100.0
    min_ru = max(curr_px * 0.002, curr_px * atr_pct_f * 0.20)

    if is_long:
        ec = [p for p in (l_vwap, l_ob, active_dip_px) if 0 < p <= curr_px * 1.005]
        fe = round(float(np.mean(ec)), 2) if ec else round(min(curr_px, active_dip_px), 2)
        sc = [p for p in (l_sl, active_bear_trig) if 0 < p < fe * 0.998]
        fsl = round(max(sc), 2) if sc else round(fe * 0.985, 2)
        ru = max(fe - fsl, min_ru); fhr = round(fe + ru, 2)
        tc = [p for p in (l_tp, active_bull_tgt) if p > fhr]
        ftp, thint = (round(min(tc), 2) if tc else round(fe + ru * 2.0, 2)), f"{active_dip_time}前後 押目"
    else:
        ec = [p for p in (l_vwap, active_peak_px) if p >= curr_px * 0.995]
        fe = round(float(np.mean(ec)), 2) if ec else round(max(curr_px, active_peak_px), 2)
        sc = [p for p in (l_sl, active_bull_trig) if p > fe * 1.002]
        fsl = round(min(sc), 2) if sc else round(fe * 1.015, 2)
        ru = max(fsl - fe, min_ru); fhr = round(max(fe - ru, curr_px * 0.5), 2)
        tc = [p for p in (l_tp, active_bear_tgt) if 0 < p < fhr]
        ftp, thint = (round(max(tc), 2) if tc else round(max(fe - ru * 2.0, curr_px * 0.5), 2)), f"{active_peak_time}前後 戻り"
    bh = max(curr_px * 0.0022, ru * 0.28)
    return {"has_lab": True, "side": l_side, "is_long": is_long, "lab_expect": l_exp, "dd_dir_score": round(ds, 1), "fusion_score": f_sc, "sync_state": s_st, "sync_col": s_col, "exec_grade": l_grade, "entry_mode": l_emode, "shares": l_shares, "fusion_entry_px": fe, "entry_zone_lo": round(max(fe - bh, curr_px * 0.5), 2), "entry_zone_hi": round(fe + bh, 2), "fusion_half_r_px": fhr, "fusion_tp_px": ftp, "fusion_sl_px": fsl, "target_time_hint": thint}


def _weighted_median_1d(vals: list, wts: list) -> float:
    if not vals:
        return 0.0
    pairs = sorted(zip(vals, wts), key=lambda x: x[0])
    tot_w = sum(w for _, w in pairs)
    if tot_w <= 0:
        return float(np.median(vals))
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= 0.5 * tot_w:
            return float(v)
    return float(pairs[-1][0])


# =========================================================================
# 7. デュアル5分足軌道エンジン（市場フェーズ3状態・値付かず補完・LAB×DD統合J字合成・3本並列検証）
# =========================================================================
def _build_dual_5m_trajectory(fc_code: str, curr_px: float, prev_px: float, df_1d: pd.DataFrame, df_5m: pd.DataFrame, macro_sens: list, macro_data: dict, news_res: dict, whale_anom: dict, dow_next_avg: float, vp: dict, is_jp: bool, mkt_regime: dict, active_lab: dict = None, df_bench_5m: pd.DataFrame = None, lab_mods: dict = None, is_patch_tick: bool = False, cached_stock_hist: dict = None, cached_verify_idx: list = None, cached_weights: dict = None, cached_hist_base: dict = None, mm_intel: dict = None, session_view_mode: str = "AUTO") -> dict:
    if is_jp:
        am = [f"{h:02d}:{m:02d}" for h in range(9, 12) for m in range(0, 60, 5) if not (h == 11 and m >= 30)]
        pm = [f"{h:02d}:{m:02d}" for h in range(12, 16) for m in range(0, 60, 5) if not (h == 12 and m < 30) and not (h == 15 and m >= 30)]
        slots, lunch_idx = am + pm, len(am) - 1
    else:
        slots = [f"{h:02d}:{m:02d}" for h in range(9, 16) for m in range(0, 60, 5) if not (h == 9 and m < 30)]
        lunch_idx = None

    n_slots = len(slots)
    slot_set = set(slots)
    slot_to_idx = {sl: i for i, sl in enumerate(slots)}
    m_now_dt = _get_market_now(is_jp)
    mkt_phase_info = _get_market_phase(is_jp)
    market_phase = mkt_phase_info["phase"]
    market_today_str = mkt_phase_info["market_today_str"]
    target_date = mkt_phase_info["target_date"]
    clock_slot_hm = mkt_phase_info["clock_slot_hm"]
    is_lunch_now = bool(mkt_phase_info["is_lunch"])

    is_review_closed = bool(market_phase == "POST_CLOSE" and session_view_mode == "TODAY_REVIEW")
    skip_today_actual = bool(market_phase == "POST_CLOSE" and session_view_mode != "TODAY_REVIEW")

    df_1d_closed = df_1d[df_1d.index.strftime("%Y-%m-%d") < market_today_str] if (df_1d is not None and not df_1d.empty) else df_1d
    if df_1d_closed is None or df_1d_closed.empty:
        df_1d_closed = df_1d

    regime_code = mkt_regime.get("code", "NEUTRAL")
    vol_cls = _classify_vol_cluster(df_1d_closed, is_jp)
    cluster_key, fallback_key = vol_cls["cluster"], vol_cls["fallback"]

    actual_map, vwap_map, vwap_p1_map, vwap_m1_map, vwap_p2_map, vwap_m2_map = {}, {}, {}, {}, {}, {}
    act_vol_map, act_dir_map, act_low_map, act_high_map, cvd_map = {}, {}, {}, {}, {}
    orb_high, orb_low, cum_cvd_latest, cum_vol_latest = None, None, 0.0, 0.0
    actual_session_date = market_today_str

    if (not skip_today_actual) and df_5m is not None and not df_5m.empty:
        tmp_a = df_5m.copy(); idx_a = _convert_5m_index_to_market_tz(tmp_a, is_jp)
        tmp_a["_d"], tmp_a["_hm"] = idx_a.strftime("%Y-%m-%d"), idx_a.strftime("%H:%M")
        a_dates = tmp_a["_d"].unique().tolist()
        if market_today_str in a_dates:
            actual_session_date = market_today_str
        elif is_review_closed and a_dates:
            actual_session_date = sorted(a_dates)[-1]
        if actual_session_date in a_dates:
            sub_td = tmp_a[tmp_a["_d"] == actual_session_date]
            cpv, cpv2, cv, ccvd = 0.0, 0.0, 0.0, 0.0
            if len(sub_td.head(6)) >= 2:
                orb_high, orb_low = round(float(sub_td.head(6)["High"].max()), 2), round(float(sub_td.head(6)["Low"].min()), 2)
            td_hms = sub_td["_hm"].to_numpy()
            td_o = sub_td["Open"].to_numpy(dtype=float) if "Open" in sub_td.columns else sub_td["Close"].to_numpy(dtype=float)
            td_h = sub_td["High"].to_numpy(dtype=float)
            td_l = sub_td["Low"].to_numpy(dtype=float)
            td_c = sub_td["Close"].to_numpy(dtype=float)
            td_v = np.maximum(sub_td["Volume"].to_numpy(dtype=float), 0.0) if "Volume" in sub_td.columns else np.zeros(len(sub_td), dtype=float)
            for hm, ov, hv, lv, cv_px, vv in zip(td_hms, td_o, td_h, td_l, td_c, td_v):
                if is_jp:
                    if hm == "11:30":
                        hm = "11:25"
                    elif hm == "15:30":
                        hm = "15:25"
                if hm not in slot_set: continue
                tp = (hv + lv + cv_px) / 3.0
                cpv += tp * vv; cpv2 += (tp ** 2) * vv; cv += vv
                vw = (cpv / cv) if cv > 0 else cv_px
                sd_v = math.sqrt(max((cpv2 / cv) - (vw ** 2), 0.0)) if cv > 0 else 0.0
                hls = hv - lv
                clv = (((cv_px - lv) - (hv - cv_px)) / hls) if hls > 1e-6 else (1.0 if cv_px > ov else (-1.0 if cv_px < ov else 0.0))
                ccvd += clv * vv; cvd_map[hm] = round(ccvd, 1)
                actual_map[hm], vwap_map[hm] = round(cv_px, 2), round(vw, 2)
                vwap_p1_map[hm], vwap_m1_map[hm], vwap_p2_map[hm], vwap_m2_map[hm] = round(vw + sd_v, 2), round(vw - sd_v, 2), round(vw + 2.0 * sd_v, 2), round(vw - 2.0 * sd_v, 2)
                act_vol_map[hm], act_dir_map[hm], act_low_map[hm], act_high_map[hm] = vv, (1 if cv_px >= ov else -1), lv, hv
                cum_cvd_latest, cum_vol_latest = ccvd, cv

    actual_arr = [actual_map.get(sl) for sl in slots]
    actual_vols_arr = [round(float(act_vol_map[sl]), 1) if sl in act_vol_map else None for sl in slots]
    actual_dirs_arr = [act_dir_map.get(sl, 1) for sl in slots]
    vwap_arr, vwap_p1_arr, vwap_m1_arr, vwap_p2_arr, vwap_m2_arr, cvd_arr = ([m.get(sl) for sl in slots] for m in (vwap_map, vwap_p1_map, vwap_m1_map, vwap_p2_map, vwap_m2_map, cvd_map))
    has_actual = bool(actual_map) and (not skip_today_actual)
    last_act_idx = max([i for i, v in enumerate(actual_arr) if v is not None], default=-1)
    last_act_hm = slots[last_act_idx] if (has_actual and last_act_idx >= 0) else ""

    # ザラ場中の時計基準スロット & 値付かず Carry-Forward
    clock_slot_idx = slot_to_idx.get(clock_slot_hm, last_act_idx if last_act_idx >= 0 else 0)
    carry_forward_arr = [None] * n_slots
    stale_trading = False
    stale_minutes = 0
    anchor_idx = last_act_idx

    mm_d_obj = mm_intel if isinstance(mm_intel, dict) else {}
    mm_snap_d = mm_d_obj.get("snapshot") if isinstance(mm_d_obj.get("snapshot"), dict) else {}
    mm_last_px = float(mm_snap_d.get("last_price") or 0.0)

    if has_actual and last_act_idx >= 0 and market_phase == "INTRADAY" and (not is_review_closed):
        if clock_slot_idx > last_act_idx:
            cf_px = round(mm_last_px, 2) if (mm_last_px > 0 and math.isfinite(mm_last_px)) else float(actual_arr[last_act_idx])
            for k_cf in range(last_act_idx, min(clock_slot_idx + 1, n_slots)):
                carry_forward_arr[k_cf] = cf_px
            anchor_idx = min(clock_slot_idx, n_slots - 1)
            gap_slots = anchor_idx - last_act_idx
            lunch_cross = bool(is_jp and lunch_idx is not None and last_act_idx <= lunch_idx and anchor_idx >= lunch_idx + 1)
            if gap_slots >= 3 and (not is_lunch_now) and (not lunch_cross):
                stale_trading = True
                stale_minutes = gap_slots * 5

    if has_actual and anchor_idx >= 0:
        for arr in (vwap_arr, vwap_p1_arr, vwap_m1_arr, vwap_p2_arr, vwap_m2_arr, cvd_arr):
            last_v = None
            for idx_f in range(anchor_idx + 1):
                if arr[idx_f] is not None:
                    last_v = arr[idx_f]
                elif last_v is not None:
                    arr[idx_f] = last_v
    anchor_base_close = prev_px if has_actual else curr_px

    if is_patch_tick and isinstance(cached_stock_hist, dict):
        stock_hist = cached_stock_hist
    else:
        stock_hist = _dd_load_ticker_ledger(fc_code)
        stock_hist, _ = _backfill_unverified_locks(stock_hist, fc_code, df_5m, is_jp, market_today_str)

    if is_patch_tick and isinstance(cached_verify_idx, list):
        verify_idx = cached_verify_idx
    else:
        verify_idx = _dd_load_verify_index()

    if is_patch_tick and isinstance(cached_weights, dict):
        w_evo, weights_updated = _merge_default_weights(cached_weights), False
    else:
        w_evo, weights_updated = _update_weights_two_stage(_load_weights_evolution(), fc_code, df_1d_closed, stock_hist, market_today_str, cluster_key, fallback_key)
    og_w, idr_w, cluster_n, shrink_alpha = _get_shrunk_cluster_brain(w_evo, cluster_key, fallback_key, regime_code)
    base_ens_w_lab = _get_shrunk_ensemble_w_lab(w_evo, cluster_key, fallback_key, regime_code)

    smap = {x["key"]: x for x in macro_sens}
    mk = "SOX" if ("SOX" in smap and abs(smap["SOX"]["corr"]) > 0.35) else ("NK_FUT" if (is_jp and "NK_FUT" in smap) else "SP500")
    mi = smap.get(mk, {"label": "日経先物" if is_jp else "S&P500", "beta": 0.5, "latest_diff": 0.0})
    fi = smap.get("USDJPY", {"label": "ドル円", "beta": 0.0, "latest_diff": 0.0})
    vix_d = macro_data.get("VIX", {}).get("diff_pct", 0.0)

    raw_macro_x, raw_fx_x, raw_news_x, raw_whale_x, raw_dow_x, raw_wick_x = float(mi["latest_diff"] * mi["beta"]), float(fi["latest_diff"] * fi["beta"]), float(news_res["shock_score"]), float(whale_anom["adj_pct"]), float(dow_next_avg), float(_compute_wick_bias(df_1d_closed))
    mods = lab_mods if isinstance(lab_mods, dict) else {}
    lab_trust_mult, vpin_vboost, kyle_vboost, lab_rs30 = float(mods.get("lab_trust_mult", 1.0)), float(mods.get("vpin_vboost", 1.0)), float(mods.get("kyle_vboost", 1.0)), mods.get("rs_30m")

    has_active_lab = isinstance(active_lab, dict) and bool(active_lab)
    lab_strength_dir = 0.0
    if has_active_lab:
        lab_strength_dir = (1.0 if _extract_lab_side(active_lab) == "LONG" else -1.0) * float(np.clip((float(active_lab.get("expect_pct", 50.0)) - 50.0) / 40.0, 0.0, 1.0)) * lab_trust_mult

    mg, fg, ng, wg, lg_open = raw_macro_x * og_w["macro"], raw_fx_x * og_w["fx"], raw_news_x * og_w["news"], raw_whale_x * og_w["whale"], lab_strength_dir * og_w["lab_bias"]
    lab_bias_pct = round(lab_strength_dir * idr_w["lab_bias"], 2)
    dow_adj = float(np.clip(raw_dow_x * idr_w["dow"], -0.4, 0.4))
    wick_adj = round(float(np.clip(raw_wick_x * (idr_w["wick"] / 0.80), -0.55, 0.55)), 2)
    tot_gap = float(np.clip(mg + fg + ng + wg + lg_open, -5.0, 5.0))
    model_open_gap_pct = tot_gap
    pm_applied = False
    raw_calib_pct, calib_n = _compute_self_calibration(stock_hist, df_1d_closed, market_today_str)
    calib_pct = round(float(np.clip(raw_calib_pct * (idr_w["calib"] / 0.40), -0.65, 0.65)), 2)

    est_open = anchor_base_close * (1.0 + tot_gap / 100.0)
    if (not is_jp) and (not has_actual) and anchor_base_close > 0:
        pm_q = _load_us_premarket_quote(fc_code)
        if isinstance(pm_q, dict) and pm_q.get("valid") and float(pm_q.get("pm_px", 0.0)) > 0:
            pm_px = float(pm_q["pm_px"])
            pm_vol = float(pm_q.get("pm_vol", 0.0))
            w_pm = 0.85 if pm_vol >= 50000 else (0.60 if pm_vol >= 5000 else 0.35)
            est_open = w_pm * pm_px + (1.0 - w_pm) * est_open
            tot_gap = float(np.clip((est_open - anchor_base_close) / max(anchor_base_close, 1e-4) * 100.0, -12.0, 12.0))
            pm_applied = True

    target_atr = max(float(vol_cls["atr_pct"]), 0.8)
    pm_open_idx = (lunch_idx + 1) if (is_jp and lunch_idx is not None and (lunch_idx + 1) < n_slots) else None

    bench_today_rmap = {}
    if df_bench_5m is not None and not df_bench_5m.empty:
        tmp_b = df_bench_5m.copy(); idx_b = _convert_5m_index_to_market_tz(tmp_b, is_jp)
        tmp_b["_d"], tmp_b["_hm"] = idx_b.strftime("%Y-%m-%d"), idx_b.strftime("%H:%M")
        sb_td = tmp_b[tmp_b["_d"] == actual_session_date]
        if len(sb_td) >= 5 and float(sb_td["Open"].iloc[0]) > 0:
            opb_td = float(sb_td["Open"].iloc[0])
            sb_hms = sb_td["_hm"].to_numpy()
            sb_c = sb_td["Close"].to_numpy(dtype=float)
            bench_today_rmap = {hm: (float(c_v) - opb_td) / opb_td for hm, c_v in zip(sb_hms, sb_c) if hm in slot_set}

    use_cached_hist = bool(is_patch_tick and isinstance(cached_hist_base, dict) and cached_hist_base.get("n_slots") == n_slots)
    if use_cached_hist:
        hb = cached_hist_base
        bench_day_rmaps = hb["bench_day_rmaps"]
        bench_beta_5m = hb["bench_beta_5m"]
        has_bench_5m = hb["has_bench_5m"]
        regime_tag = hb["regime_tag"]
        rmaps = hb["rmaps"]
        alpha_rmaps = hb["alpha_rmaps"]
        rdates = hb["rdates"]
        day_gaps_hist = hb["day_gaps_hist"]
        day_ranges_hist = hb["day_ranges_hist"]
        vmaps = hb["vmaps"]
        use_maps = hb["use_maps"]
        weights = hb["weights"]
        gap_fill_stats = hb["gap_fill_stats"]
        slot_means = hb["slot_means"]
        bench_slot_means = hb["bench_slot_means"]
        slot_means_for_open = hb["slot_means_for_open"]
        slot_stds = hb["slot_stds"]
        slot_vols = hb["slot_vols"]
        slot_inc_stds = hb["slot_inc_stds"]
        slot_q10 = hb["slot_q10"]
        slot_q25 = hb["slot_q25"]
        slot_q75 = hb["slot_q75"]
        slot_q90 = hb["slot_q90"]
        vol_clock_active = hb["vol_clock_active"]
        vol_frac = hb["vol_frac"]
        lunch_jump_std_pct = hb["lunch_jump_std_pct"]
        ml_3way_model = hb["ml_3way_model"]
        high_vol_zones = hb["high_vol_zones"]
        vol_profile_meta = hb["vol_profile_meta"]
        avg_5m_vol = hb["avg_5m_vol"]
        premarket_medoid = hb["premarket_medoid"]
        pre_consensus_rel = hb["pre_consensus_rel"]
        wrel_scaled = hb["wrel_scaled"]
        hist_base_out = hb
    else:
        bench_day_rmaps, bench_beta_5m, has_bench_5m = {}, float(np.clip(mi.get("beta", 0.8), -2.5, 2.5)), False
        if df_bench_5m is not None and not df_bench_5m.empty:
            tmp_b = df_bench_5m.copy(); idx_b = _convert_5m_index_to_market_tz(tmp_b, is_jp)
            tmp_b["_d"], tmp_b["_hm"] = idx_b.strftime("%Y-%m-%d"), idx_b.strftime("%H:%M")
            for dsb, sb in tmp_b.groupby("_d", sort=False):
                if dsb == market_today_str:
                    continue
                if len(sb) >= 5 and float(sb["Open"].iloc[0]) > 0:
                    opb = float(sb["Open"].iloc[0])
                    sb_hms = sb["_hm"].to_numpy()
                    sb_c = sb["Close"].to_numpy(dtype=float)
                    rmb = {hm: (float(c_v) - opb) / opb for hm, c_v in zip(sb_hms, sb_c) if hm in slot_set}
                    if rmb:
                        bench_day_rmaps[dsb] = rmb
            has_bench_5m = len(bench_day_rmaps) >= 5

        prev_day_clv_map, prev_day_ret_map = {}, {}
        today_prev_clv, today_prev_ret = 0.5, 0.0
        if df_1d_closed is not None and len(df_1d_closed) >= 2:
            d1_dates = [idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10] for idx in df_1d_closed.index]
            d1_h = df_1d_closed["High"].values.astype(float)
            d1_l = df_1d_closed["Low"].values.astype(float)
            d1_c = df_1d_closed["Close"].values.astype(float)
            for k1 in range(1, len(d1_dates)):
                sp1 = d1_h[k1 - 1] - d1_l[k1 - 1]
                clv1 = float(np.clip((d1_c[k1 - 1] - d1_l[k1 - 1]) / sp1, 0.0, 1.0)) if sp1 > 1e-6 else 0.5
                ret1 = ((d1_c[k1 - 1] - d1_c[k1 - 2]) / max(d1_c[k1 - 2], 1e-4) * 100.0) if (k1 >= 2 and d1_c[k1 - 2] > 0) else 0.0
                prev_day_clv_map[d1_dates[k1]] = clv1
                prev_day_ret_map[d1_dates[k1]] = ret1
            ref_idx_1d = len(d1_dates) - 1
            if ref_idx_1d >= 0:
                sp_t = d1_h[ref_idx_1d] - d1_l[ref_idx_1d]
                today_prev_clv = float(np.clip((d1_c[ref_idx_1d] - d1_l[ref_idx_1d]) / sp_t, 0.0, 1.0)) if sp_t > 1e-6 else 0.5
                if ref_idx_1d >= 1 and d1_c[ref_idx_1d - 1] > 0:
                    today_prev_ret = (d1_c[ref_idx_1d] - d1_c[ref_idx_1d - 1]) / d1_c[ref_idx_1d - 1] * 100.0

        slot_means, bench_slot_means, slot_means_for_open = np.zeros(n_slots), np.zeros(n_slots), np.zeros(n_slots)
        slot_stds, slot_vols, slot_inc_stds = np.full(n_slots, 0.003), np.zeros(n_slots), np.full(n_slots, 0.0022)
        slot_q10, slot_q25, slot_q75, slot_q90 = np.zeros(n_slots), np.zeros(n_slots), np.zeros(n_slots), np.zeros(n_slots)
        regime_tag, rmaps, alpha_rmaps, bench_hist_rmaps, rdates = "標準", [], [], [], []
        day_gaps_hist, day_ranges_hist, vmaps, use_maps, weights, clean_flags = [], [], [], [], [], []
        gap_fill_stats = {"prob": None, "avg_min": None, "n_samples": 0, "dir": "FLAT"}

        if df_5m is not None and not df_5m.empty:
            tmp = df_5m.copy(); idx_dt = _convert_5m_index_to_market_tz(tmp, is_jp)
            tmp["_d"], tmp["_hm"] = idx_dt.strftime("%Y-%m-%d"), idx_dt.strftime("%H:%M")
            day_groups = {str(d): g for d, g in tmp.groupby("_d", sort=False)}
            pdays = [d for d in sorted(day_groups.keys()) if d != market_today_str]
            want_gu, want_gd = tot_gap >= 0.25, tot_gap <= -0.25
            regime_tag = "GU専用プロファイル" if want_gu else ("GD専用プロファイル" if want_gd else "Flat専用プロファイル")
            gf_total, gf_filled, gf_mins, target_gap_dir, prev_dc = 0, 0, [], (1 if want_gu else (-1 if want_gd else 0)), None

            if has_bench_5m:
                sr_l, br_l = [], []
                for ds in pdays:
                    if ds in bench_day_rmaps:
                        ss = day_groups[ds]
                        if len(ss) >= 10 and float(ss["Open"].iloc[0]) > 0 and bench_day_rmaps[ds]:
                            sr_l.append((float(ss["Close"].iloc[-1]) - float(ss["Open"].iloc[0])) / float(ss["Open"].iloc[0]))
                            br_l.append(list(bench_day_rmaps[ds].values())[-1])
                if len(sr_l) >= 6 and float(np.var(br_l)) > 1e-8:
                    bench_beta_5m = float(np.clip(float(np.cov(sr_l, br_l)[0, 1]) / float(np.var(br_l)), -2.5, 2.5))

            max_clean_rng = max(target_atr * 2.2, 5.5)
            for di, ds in enumerate(pdays):
                sub = day_groups[ds]
                if len(sub) < 10 or float(sub["Open"].iloc[0]) <= 0: continue
                op, cl_end = float(sub["Open"].iloc[0]), float(sub["Close"].iloc[-1])
                dgap = ((op - prev_dc) / prev_dc * 100.0) if (prev_dc and prev_dc > 0) else 0.0
                drng = ((float(sub["High"].max()) if "High" in sub.columns else float(sub["Close"].max())) - (float(sub["Low"].min()) if "Low" in sub.columns else float(sub["Close"].min()))) / op * 100.0
                if prev_dc and prev_dc > 0 and abs(dgap) >= 0.20 and (target_gap_dir == 0 or dgap * target_gap_dir > 0):
                    gf_total += 1
                    hits = np.where(sub["Low"].values <= prev_dc)[0] if dgap > 0 else np.where(sub["High"].values >= prev_dc)[0]
                    if len(hits) > 0: gf_filled += 1; gf_mins.append((int(hits[0]) + 1) * 5)
                prev_dc = cl_end
                rm, arm, vm, brm = {}, {}, {}, (bench_day_rmaps.get(ds, {}) if has_bench_5m else {})
                sub_hms = sub["_hm"].to_numpy()
                sub_c = sub["Close"].to_numpy(dtype=float)
                sub_v = sub["Volume"].to_numpy(dtype=float) if "Volume" in sub.columns else np.zeros(len(sub), dtype=float)
                last_brm_val = 0.0
                for hmk, c_v, v_v in zip(sub_hms, sub_c, sub_v):
                    if is_jp:
                        if hmk == "11:30":
                            hmk = "11:25"
                        elif hmk == "15:30":
                            hmk = "15:25"
                    if hmk in slot_set:
                        rr = (float(c_v) - op) / op
                        rm[hmk] = rr
                        if has_bench_5m:
                            if hmk in brm:
                                last_brm_val = float(brm[hmk])
                            arm[hmk] = rr - bench_beta_5m * last_brm_val
                        else:
                            arm[hmk] = rr
                        vm[hmk] = float(v_v)
                if rm:
                    is_clean = bool(abs(dgap) <= 4.0 and drng <= max_clean_rng)
                    bw = float(np.exp(1.2 * (di / max(len(pdays) - 1, 1)))) * (2.5 if ((want_gu and dgap > 0.1) or (want_gd and dgap < -0.1)) else 1.0)
                    rmaps.append(rm); alpha_rmaps.append(arm); bench_hist_rmaps.append(brm); rdates.append(ds)
                    day_gaps_hist.append(dgap); day_ranges_hist.append(drng); vmaps.append(vm); weights.append(bw); clean_flags.append(is_clean)

            if gf_total >= 2:
                gap_fill_stats = {"prob": round(gf_filled / gf_total * 100.0, 0), "avg_min": int(round(float(np.mean(gf_mins)), 0)) if gf_mins else None, "n_samples": gf_total, "dir": "GU" if target_gap_dir > 0 else ("GD" if target_gap_dir < 0 else "BOTH")}

            use_maps = alpha_rmaps if has_bench_5m else rmaps
            n_hist_days = len(use_maps)
            clean_indices = [k for k in range(n_hist_days) if clean_flags[k]]
            base_pool = clean_indices if len(clean_indices) >= 5 else list(range(n_hist_days))

            if want_gu:
                cond_pool = [k for k in base_pool if day_gaps_hist[k] >= 0.15]
            elif want_gd:
                cond_pool = [k for k in base_pool if day_gaps_hist[k] <= -0.15]
            else:
                cond_pool = [k for k in base_pool if abs(day_gaps_hist[k]) < 0.35]

            n_sub = len(cond_pool)
            w_sub = float(n_sub / (n_sub + 4.0)) if n_sub > 0 else 0.0
            cond_set = set(cond_pool)
            base_set = set(base_pool)

            slot_counts_all = [sum(1 for idx_d in range(n_hist_days) if (idx_d in base_set and sl in use_maps[idx_d])) for sl in slots]
            base_cnt = int(np.median(slot_counts_all)) if slot_counts_all else 0
            min_tail_cnt = max(3, int(base_cnt * 0.5))

            for i, sl in enumerate(slots):
                rvm_all, rvv_all, wv_all, vv_all, bvm_all = [], [], [], [], []
                rvm_sub, wv_sub, bvm_sub = [], [], []
                for idx_d in range(n_hist_days):
                    rmu, rmr, brm_d, vm, w = use_maps[idx_d], rmaps[idx_d], bench_hist_rmaps[idx_d], vmaps[idx_d], weights[idx_d]
                    if sl not in rmu:
                        continue
                    bv_val = float(brm_d[sl]) if (has_bench_5m and sl in brm_d) else 0.0
                    if idx_d in base_set:
                        rvm_all.append(rmu[sl]); rvv_all.append(rmr[sl]); wv_all.append(w); vv_all.append(vm[sl]); bvm_all.append(bv_val)
                    if idx_d in cond_set:
                        rvm_sub.append(rmu[sl]); wv_sub.append(w); bvm_sub.append(bv_val)

                if len(rvm_all) >= min_tail_cnt:
                    wa = np.array(wv_all) / np.sum(wv_all); ram, rav, bam = np.array(rvm_all), np.array(rvv_all), np.array(bvm_all)
                    wm_base, wmr, bwm_base = float(np.sum(wa * ram)), float(np.sum(wa * rav)), float(np.sum(wa * bam))
                    if len(rvm_sub) >= 2 and w_sub > 0.0:
                        ws_a = np.array(wv_sub) / np.sum(wv_sub)
                        wm_cond = float(np.sum(ws_a * np.array(rvm_sub)))
                        bwm_cond = float(np.sum(ws_a * np.array(bvm_sub)))
                        wm = w_sub * wm_cond + (1.0 - w_sub) * wm_base
                        bwm = w_sub * bwm_cond + (1.0 - w_sub) * bwm_base
                    else:
                        wm, bwm = wm_base, bwm_base

                    slot_means[i] = wm
                    bench_slot_means[i] = bwm
                    slot_means_for_open[i] = wm + (bench_beta_5m * bwm if has_bench_5m else 0.0)
                    slot_stds[i] = max(float(np.sqrt(np.sum(wa * ((rav - wmr) ** 2)))), 0.0025)
                    slot_vols[i] = float(np.median(vv_all)) if vv_all else 0.0
                    oi = np.argsort(rav); ras, was = rav[oi] - wmr, wa[oi]; cdfs = np.cumsum(was) - 0.5 * was
                    slot_q10[i], slot_q25[i], slot_q75[i], slot_q90[i] = (wm + float(np.interp(q, cdfs, ras)) for q in (0.10, 0.25, 0.75, 0.90))
                else:
                    if i > 0:
                        slot_means[i] = slot_means[i - 1]
                        bench_slot_means[i] = bench_slot_means[i - 1]
                        slot_means_for_open[i] = slot_means_for_open[i - 1]
                        slot_stds[i] = slot_stds[i - 1]
                        slot_q10[i] = slot_q10[i - 1]
                        slot_q25[i] = slot_q25[i - 1]
                        slot_q75[i] = slot_q75[i - 1]
                        slot_q90[i] = slot_q90[i - 1]
                    else:
                        sf = 0.003 + 0.009 * np.sqrt(1.0 / max(n_slots, 1))
                        slot_stds[i] = sf
                        slot_q10[i], slot_q25[i], slot_q75[i], slot_q90[i] = (
                            slot_means[i] - 1.28 * sf,
                            slot_means[i] - 0.67 * sf,
                            slot_means[i] + 0.67 * sf,
                            slot_means[i] + 1.28 * sf,
                        )

            for i in range(n_slots):
                slc, slp = slots[i], (slots[i - 1] if i > 0 else None)
                iv, iw = [], []
                for rmr, w in zip(rmaps, weights):
                    if slp is None and slc in rmr: iv.append(rmr[slc]); iw.append(w)
                    elif slp is not None and slc in rmr and slp in rmr: iv.append(rmr[slc] - rmr[slp]); iw.append(w)
                if len(iv) >= 3:
                    wai, ia = np.array(iw) / np.sum(iw), np.array(iv)
                    slot_inc_stds[i] = max(float(np.sqrt(np.sum(wai * ((ia - float(np.sum(wai * ia))) ** 2)))), 0.0012)
                else:
                    slot_inc_stds[i] = 0.0022 * (1.35 if (i < 6 or i >= n_slots - 6) else 0.85)

        vol_clock_active = bool(float(np.sum(slot_vols)) > 0 and n_slots > 1)
        time_frac = np.linspace(0.0, 1.0, max(n_slots, 1))
        if vol_clock_active:
            cva = np.cumsum(slot_vols)
            vol_frac_raw = np.clip((cva - float(cva[0])) / max(float(cva[-1]) - float(cva[0]), 1e-6), 0.0, 1.0)
            vol_frac = np.clip(0.60 * vol_frac_raw + 0.40 * time_frac, 0.0, 1.0)
        else:
            vol_frac = time_frac

        lunch_jump_std_pct = 0.0
        if pm_open_idx is not None:
            ljv = [(rmr[slots[pm_open_idx]] - rmr[slots[lunch_idx]], w) for rmr, w in zip(rmaps, weights) if slots[lunch_idx] in rmr and slots[pm_open_idx] in rmr]
            if len(ljv) >= 3:
                wal = np.array([x[1] for x in ljv]); wal /= np.sum(wal); lja = np.array([x[0] for x in ljv])
                ljs = max(float(np.sqrt(np.sum(wal * ((lja - float(np.sum(wal * lja))) ** 2)))), float(np.mean(slot_inc_stds)) * 1.4)
            else:
                ljs = float(np.mean(slot_inc_stds)) * 1.8
            slot_inc_stds[pm_open_idx], lunch_jump_std_pct = ljs, round(ljs * 100.0, 2)

        ml_3way_model = _fit_short_3way_logreg_cached(
            fc_code, market_today_str, len(df_5m) if df_5m is not None else 0,
            round(float(vol_cls["atr_pct"]), 2), is_jp, tuple(slots), 6, df_5m, slot_vols
        )
        mean_inc_std = float(np.mean(slot_inc_stds)) if len(slot_inc_stds) else 0.0022
        hv_th = max(mean_inc_std * 1.18, float(np.percentile(slot_inc_stds, 75)) if len(slot_inc_stds) else mean_inc_std * 1.18)
        raw_hv, zs = [], None
        for i in range(n_slots):
            if slot_inc_stds[i] >= hv_th:
                if zs is None: zs = i
            elif zs is not None:
                raw_hv.append([zs, i - 1]); zs = None
        if zs is not None: raw_hv.append([zs, n_slots - 1])
        merged_hv = []
        for sp in raw_hv:
            if merged_hv and sp[0] - merged_hv[-1][1] <= 2: merged_hv[-1][1] = sp[1]
            else: merged_hv.append(list(sp))
        high_vol_zones = [{"start_slot": slots[s], "end_slot": slots[e], "width_slots": e - s + 1, "show_label": bool(e - s + 1 >= 3), "avg_move_pct": round(float(np.mean(slot_inc_stds[s:e + 1])) * 100.0, 2)} for s, e in merged_hv]
        vol_profile_meta = {"mean_move_pct": round(mean_inc_std * 100.0, 2), "max_move_pct": round(float(np.max(slot_inc_stds)) * 100.0, 2) if len(slot_inc_stds) else 0.22, "zone_cnt": len(high_vol_zones)}

        pos_vols = [v for v in slot_vols if v > 0]
        avg_5m_vol = float(np.mean(pos_vols)) if pos_vols else (float(df_1d_closed["Volume"].tail(20).mean()) / max(n_slots, 1))

        max_r_cap_pre = (target_atr * 1.45) / 100.0
        premarket_medoid = None
        pre_consensus_rel = np.zeros(n_slots)
        has_pre_consensus = False

        if rmaps and rdates:
            nr = len(rmaps)
            clean_idx_list = [i for i in range(nr) if clean_flags[i]]
            cand_indices = clean_idx_list if len(clean_idx_list) >= 3 else list(range(nr))
            scored = []
            for i in cand_indices:
                ds_i = rdates[i]
                dg_i = day_gaps_hist[i] if i < len(day_gaps_hist) else 0.0
                dr_i = day_ranges_hist[i] if i < len(day_ranges_hist) else target_atr
                pclv_i = prev_day_clv_map.get(ds_i, 0.5)
                pret_i = prev_day_ret_map.get(ds_i, 0.0)
                recency_pen = 1.0 - (i / max(nr - 1, 1))
                dist_i = (
                    abs(dg_i - tot_gap) * 1.0
                    + abs(dr_i - target_atr) * 0.50
                    + abs(pclv_i - today_prev_clv) * 0.80
                    + abs(pret_i - today_prev_ret) * 0.25
                    + 0.20 * recency_pen
                )
                scored.append((dist_i, i))
            scored.sort(key=lambda x: x[0])

            bi = scored[0][1]
            brm1, bds, bgap, brng = rmaps[bi], rdates[bi], (round(float(day_gaps_hist[bi]), 2) if bi < len(day_gaps_hist) else 0.0), (float(day_ranges_hist[bi]) if bi < len(day_ranges_hist) else target_atr)
            amp_s1 = float(np.clip(target_atr / max(brng, 0.5), 0.45, 1.35))
            med_path, lvr1 = [], 0.0
            for i, sl in enumerate(slots):
                if sl in brm1: lvr1 = float(brm1[sl])
                rs1 = float(np.clip(lvr1 * amp_s1, -max_r_cap_pre, max_r_cap_pre))
                med_path.append(round(float(est_open * (1.0 + rs1)), 2) if (sl in brm1 or med_path) else None)
            premarket_medoid = {"date": bds, "gap_pct": bgap, "amp_scale": round(amp_s1, 2), "data": med_path, "mode": "PREMARKET"}

            top_k_pre = scored[:min(5, len(scored))]
            topk_paths, topk_wts = [], []
            for d_k, idx_k in top_k_pre:
                rm_k = rmaps[idx_k]
                dr_k = float(day_ranges_hist[idx_k]) if idx_k < len(day_ranges_hist) else target_atr
                amp_k = float(np.clip(target_atr / max(dr_k, 0.5), 0.50, 1.35))
                arr_k = np.zeros(n_slots)
                last_vk = 0.0
                for s_i, sl in enumerate(slots):
                    if sl in rm_k:
                        last_vk = float(rm_k[sl])
                    arr_k[s_i] = float(np.clip(last_vk * amp_k, -max_r_cap_pre, max_r_cap_pre))
                topk_paths.append(arr_k)
                topk_wts.append(1.0 / (d_k + 0.15))

            if topk_paths:
                for s_i in range(n_slots):
                    pre_consensus_rel[s_i] = _weighted_median_1d([p[s_i] for p in topk_paths], topk_wts)
                has_pre_consensus = True

        wrel_raw = (0.65 * slot_means_for_open + 0.35 * pre_consensus_rel) if has_pre_consensus else slot_means_for_open.copy()
        raw_ptp = float(np.ptp(wrel_raw)) if len(wrel_raw) > 1 else 0.0
        target_wave_ptp = (target_atr / 100.0) * 0.42
        if raw_ptp > 1e-5 and raw_ptp < target_wave_ptp:
            wave_scale = float(np.clip(target_wave_ptp / raw_ptp, 1.0, 1.25))
            wrel_mean = float(np.mean(wrel_raw))
            wrel_scaled = wrel_mean + (wrel_raw - wrel_mean) * wave_scale
        else:
            wrel_scaled = wrel_raw

        hist_base_out = {
            "n_slots": n_slots,
            "bench_day_rmaps": bench_day_rmaps, "bench_beta_5m": bench_beta_5m, "has_bench_5m": has_bench_5m,
            "regime_tag": regime_tag, "rmaps": rmaps, "alpha_rmaps": alpha_rmaps, "rdates": rdates,
            "day_gaps_hist": day_gaps_hist, "day_ranges_hist": day_ranges_hist, "vmaps": vmaps,
            "use_maps": use_maps, "weights": weights, "gap_fill_stats": gap_fill_stats,
            "slot_means": slot_means, "bench_slot_means": bench_slot_means, "slot_means_for_open": slot_means_for_open,
            "slot_stds": slot_stds, "slot_vols": slot_vols, "slot_inc_stds": slot_inc_stds,
            "slot_q10": slot_q10, "slot_q25": slot_q25, "slot_q75": slot_q75, "slot_q90": slot_q90,
            "vol_clock_active": vol_clock_active, "vol_frac": vol_frac, "lunch_jump_std_pct": lunch_jump_std_pct,
            "ml_3way_model": ml_3way_model, "high_vol_zones": high_vol_zones, "vol_profile_meta": vol_profile_meta,
            "avg_5m_vol": avg_5m_vol, "premarket_medoid": premarket_medoid,
            "pre_consensus_rel": pre_consensus_rel, "wrel_scaled": wrel_scaled,
        }

    rvol, vol_spikes = None, []
    if has_actual:
        cav, cavg = 0.0, 0.0
        for i, sl in enumerate(slots):
            if sl in act_vol_map:
                av, avgv = act_vol_map[sl], float(slot_vols[i])
                if i == last_act_idx:
                    try:
                        sh_i, sm_i = map(int, sl.split(":"))
                        slot_start_dt = m_now_dt.replace(hour=sh_i, minute=sm_i, second=0, microsecond=0)
                        elapsed_sec = (m_now_dt - slot_start_dt).total_seconds()
                        if 0.0 <= elapsed_sec < 300.0:
                            if elapsed_sec < 45.0:
                                continue
                            av = av / float(np.clip(elapsed_sec / 300.0, 0.25, 1.0))
                    except Exception:
                        pass
                cav += av; cavg += avgv
                if avgv > 0 and av >= avgv * 2.5 and actual_arr[i] is not None:
                    vol_spikes.append({"time": sl, "price": actual_arr[i], "dir": act_dir_map.get(sl, 1), "ratio": round(av / avgv, 1)})
        if cavg > 0: rvol = round(cav / cavg, 2)

    cvd_div = _detect_cvd_divergence(slots, actual_arr, cvd_arr, act_vol_map)
    gap_open15 = _evaluate_gap_open15(has_actual, slots, actual_arr, vwap_arr, act_low_map, act_high_map, act_vol_map, slot_vols, prev_px)

    mm_cap_d = mm_d_obj.get("capital_dist") if isinstance(mm_d_obj.get("capital_dist"), dict) else {}
    mm_ob_d = mm_d_obj.get("orderbook") if isinstance(mm_d_obj.get("orderbook"), dict) else {}
    mm_opt_d = mm_d_obj.get("option_summary") if isinstance(mm_d_obj.get("option_summary"), dict) else {}

    mm_flow_bias = 0.0
    if mm_cap_d:
        mm_flow_bias += float(mm_cap_d.get("big_net_ratio", 0.0) or 0.0) * 0.004
    if mm_ob_d:
        mm_flow_bias += float(mm_ob_d.get("obi", 0.0) or 0.0) * 0.003

    opt_vboost = 1.0
    if (not is_jp) and mm_opt_d:
        pcr_v = float(mm_opt_d.get("pcr_vol") or 0.0)
        mp_px = float(mm_opt_d.get("max_pain_px") or 0.0)
        atm_iv = float(mm_opt_d.get("atm_iv") or 0.0)
        if pcr_v > 0:
            if pcr_v < 0.70:
                mm_flow_bias += 0.0018
            elif pcr_v > 1.25:
                mm_flow_bias -= 0.0018
        if mp_px > 0 and curr_px > 0:
            mp_pull = (mp_px - curr_px) / curr_px
            if abs(mp_pull) <= 0.05:
                mm_flow_bias += float(np.clip(mp_pull * 0.06, -0.0022, 0.0022))
        if atm_iv >= 45.0:
            opt_vboost = float(np.clip(1.0 + (atm_iv - 45.0) * 0.0035, 1.0, 1.18))

    mm_flow_bias = float(np.clip(mm_flow_bias, -0.0065, 0.0065))

    cat_al = news_res.get("catalyst_alert")
    cat_drift_boost = (float(cat_al.get("boost_drift_pct", 0.0)) / 100.0) if (isinstance(cat_al, dict) and cat_al.get("active")) else 0.0
    drift_dd_only = float(np.clip((raw_news_x * idr_w["news"]) + ((dow_adj + wick_adj + calib_pct) / 100.0) + cat_drift_boost, -0.045, 0.045))
    drift = float(np.clip(drift_dd_only + (lab_bias_pct / 100.0), -0.045, 0.045))
    vboost = (1.0 + abs(raw_news_x) * 0.25) * (1.0 + max(0.0, vix_d / 100.0) * 1.2) * vpin_vboost * kyle_vboost * opt_vboost

    start_rem_idx = (anchor_idx + 1) if (has_actual and anchor_idx >= 0) else 0
    rem_frac_now = max(float(1.0 - vol_frac[anchor_idx]), 0.04) if (has_actual and anchor_idx >= 0) else 1.0
    rem_sigma_pct = max(float(np.sqrt(np.sum(slot_inc_stds[start_rem_idx:] ** 2))) if start_rem_idx < n_slots else float(slot_inc_stds[-1]) * 0.5, 0.002) * vboost

    hvn_wall_px, ob_sup_px = 0.0, 0.0
    if has_active_lab:
        d2c = active_lab.get("daily_2y") if isinstance(active_lab.get("daily_2y"), dict) else {}
        hvn_wall_px, ob_sup_px = float(d2c.get("hvn_wall_price", 0.0) or 0.0), float(active_lab.get("ob_support_px", 0.0) or 0.0)
    if mm_ob_d:
        w_ask_ob = float(mm_ob_d.get("wall_ask_px") or 0.0)
        w_bid_ob = float(mm_ob_d.get("wall_bid_px") or 0.0)
        if hvn_wall_px <= 0 and w_ask_ob > curr_px * 1.002:
            hvn_wall_px = w_ask_ob
        if ob_sup_px <= 0 and 0 < w_bid_ob < curr_px * 0.998:
            ob_sup_px = w_bid_ob

    # LAB正規化目標ドリフト μ_LAB 事前計算
    mu_lab_pre = 0.0
    if has_active_lab:
        l_side_u = _extract_lab_side(active_lab)
        l_sgn = 1.0 if l_side_u == "LONG" else -1.0
        l_tp_u = float(active_lab.get("tp", active_lab.get("raw_tp", 0.0)) or 0.0)
        l_exp_u = float(active_lab.get("expect_pct", 55.0) or 55.0)
        exp_fac = float(np.clip((l_exp_u - 45.0) / 45.0, 0.25, 1.0))
        if l_tp_u > 0 and anchor_base_close > 0:
            tp_dist = (l_tp_u - anchor_base_close) / max(anchor_base_close, 1e-4)
            mu_lab_pre = float(np.clip(tp_dist * 0.45 * exp_fac * lab_trust_mult, -0.035, 0.035))
        else:
            mu_lab_pre = float(np.clip(l_sgn * (target_atr / 100.0) * 0.55 * exp_fac * lab_trust_mult, -0.035, 0.035))

    p50, p50_dd_pre, p50_lab_pre = [], [], []
    p85, p15, bdiff, p68, p32, bdiff_inner = [], [], [], [], [], []
    w_lab_pre = float(np.clip(base_ens_w_lab * lab_trust_mult, 0.15, 0.75)) if has_active_lab else 0.0
    drift_pre_unified = (w_lab_pre * mu_lab_pre + (1.0 - w_lab_pre) * drift_dd_only) if has_active_lab else drift_dd_only
    for i, sl in enumerate(slots):
        mid_dd = _apply_hvn_ob_bounce(est_open * (1.0 + float(wrel_scaled[i]) + drift_dd_only * float(vol_frac[i])), est_open, hvn_wall_px, ob_sup_px, vp, "NONE")
        mid_u = _apply_hvn_ob_bounce(est_open * (1.0 + float(wrel_scaled[i]) + drift_pre_unified * float(vol_frac[i])), est_open, hvn_wall_px, ob_sup_px, vp, "NONE")
        p50_dd_pre.append(round(float(mid_dd), 2))
        if has_active_lab:
            mid_lab = _apply_hvn_ob_bounce(est_open * (1.0 + float(wrel_scaled[i]) * 0.45 + mu_lab_pre * float(vol_frac[i])), est_open, hvn_wall_px, ob_sup_px, vp, "NONE")
            p50_lab_pre.append(round(float(mid_lab), 2))
        else:
            p50_lab_pre.append(None)
        uo, do = max((slot_q90[i] - slot_means[i]) * vboost, slot_stds[i] * vboost * 0.65), max((slot_means[i] - slot_q10[i]) * vboost, slot_stds[i] * vboost * 0.65)
        ui, di_s = max((slot_q75[i] - slot_means[i]) * vboost, uo * 0.42), max((slot_means[i] - slot_q25[i]) * vboost, do * 0.42)
        hi, lo, hi_i, lo_i = mid_u + est_open * uo, max(mid_u - est_open * do, anchor_base_close * 0.5), mid_u + est_open * ui, max(mid_u - est_open * di_s, anchor_base_close * 0.5)
        p50.append(round(float(mid_u), 2)); p85.append(round(float(hi), 2)); p15.append(round(float(lo), 2)); bdiff.append(round(float(hi - lo), 2)); p68.append(round(float(hi_i), 2)); p32.append(round(float(lo_i), 2)); bdiff_inner.append(round(float(hi_i - lo_i), 2))

    saved_today = stock_hist.get(actual_session_date) if isinstance(stock_hist.get(actual_session_date), dict) else None
    if has_actual and bool(
        saved_today
        and saved_today.get("locked_premarket") is True
        and len(saved_today.get("p50") or []) == n_slots
        and len(saved_today.get("p85") or []) == n_slots
        and len(saved_today.get("p15") or []) == n_slots
    ):
        locked_p50, locked_p85, locked_p15, locked_bdiff = saved_today["p50"], saved_today["p85"], saved_today["p15"], saved_today["band_diff"]
        locked_p32 = saved_today.get("p32", [round(m - (m - l) * 0.52, 2) for m, l in zip(locked_p50, locked_p15)])
        locked_bdiff_in = saved_today.get("band_diff_in", [round(d * 0.52, 2) for d in locked_bdiff])
        is_locked = True
    else:
        locked_p50, locked_p85, locked_p15, locked_bdiff, locked_p32, locked_bdiff_in, is_locked = p50, p85, p15, bdiff, p32, bdiff_inner, False
        lock_done_key = f"dd_locked_{fc_code}_{target_date}"
        if (not has_actual) and _is_valid_premarket_lock_window(is_jp, target_date) and (not st.session_state.get(lock_done_key)):
            stock_hist[target_date] = {
                "p50": p50, "p50_lab": p50_lab_pre if has_active_lab else [], "p50_dd": p50_dd_pre, "w_lab_used": round(w_lab_pre, 3),
                "p85": p85, "p15": p15, "band_diff": bdiff, "p32": p32, "band_diff_in": bdiff_inner,
                "locked_premarket": True, "locked_at": m_now_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "regime_code": regime_code, "cluster_key": cluster_key, "pred_open_px": round(float(est_open), 4),
                "pred_open_gap_pct": round(float(tot_gap), 4), "model_open_gap_pct": round(float(model_open_gap_pct), 4),
                "pm_applied": bool(pm_applied), "slot_mean_end_pct": round(float(slot_means[-1]) * 100.0, 4),
                "factor_contribs": {"open_gap": {"macro": round(raw_macro_x, 4), "fx": round(raw_fx_x, 4), "news": round(raw_news_x, 4), "whale": round(raw_whale_x, 4), "lab_bias": round(lab_strength_dir, 4)}, "intraday_drift": {"news": round(raw_news_x, 4), "dow": round(raw_dow_x, 4), "wick": round(raw_wick_x, 4), "calib": round(raw_calib_pct, 4), "lab_bias": round(lab_strength_dir, 4)}},
            }
            _dd_save_ticker_ledger(fc_code, stock_hist)
            st.session_state[lock_done_key] = True

    expansion_reg = _detect_expansion_regime(has_actual, last_act_idx, slots, actual_arr, locked_p85, locked_p15, is_locked, vwap_arr, vwap_p2_arr, vwap_m2_arr, vwap_p1_arr, vwap_m1_arr, act_vol_map, act_dir_map, slot_vols, rvol, cat_al)
    exp_dir = expansion_reg["dir"] if expansion_reg["active"] else "NONE"
    eff_slot_inc_stds = slot_inc_stds.copy()
    if has_actual and last_act_idx >= 2 and expansion_reg["active"]:
        rr30 = [(actual_arr[i] - actual_arr[i - 1]) / actual_arr[i - 1] for i in range(max(1, last_act_idx - 5), last_act_idx + 1) if actual_arr[i] is not None and actual_arr[i - 1] is not None and actual_arr[i - 1] > 0]
        if len(rr30) >= 2:
            eff_slot_inc_stds = np.maximum(eff_slot_inc_stds, float(np.std(rr30)))
            if start_rem_idx < n_slots: rem_sigma_pct = max(float(np.sqrt(np.sum(eff_slot_inc_stds[start_rem_idx:] ** 2))), 0.002) * vboost

    max_r_cap = ((target_atr * 2.8) if expansion_reg["active"] else (target_atr * 1.45)) / 100.0
    knn_match = {"matched_dates": [], "mean_dist": None, "knn_rel_moves": {}, "knn_top1_moves": {}, "knn_q10": {}, "knn_q90": {}, "analog_paths": [], "n_valid_knn": 0}
    atr_norm = max(vol_cls["atr_pct"] / 100.0, 0.005)
    if has_actual and last_act_idx >= 2 and use_maps:
        vslots = [slots[i] for i in range(last_act_idx + 1) if actual_arr[i] is not None]
        if len(vslots) >= 3:
            fpx = actual_map[vslots[0]]; tgap = (fpx - prev_px) / max(prev_px, 1e-4) * 100.0
            trets = [((actual_map[sl] - fpx) / max(fpx, 1e-4)) - (bench_beta_5m * bench_today_rmap[sl] if (has_bench_5m and sl in bench_today_rmap) else 0.0) for sl in vslots]
            nv_s = len(vslots)
            w_time = np.exp(np.linspace(-1.2, 0.0, nv_s))
            if nv_s >= 6:
                w_time[-6:] *= 1.5
            else:
                w_time *= 1.5
            tvec = (np.array(trets) / atr_norm) * w_time; tnorm = float(np.linalg.norm(tvec))
            cands = []
            for ds, rm, vm, dg, dr in zip(rdates, use_maps, vmaps, day_gaps_hist, day_ranges_hist):
                if all(sl in rm for sl in vslots):
                    hvec = (np.array([rm[sl] for sl in vslots]) / atr_norm) * w_time; hnorm = float(np.linalg.norm(hvec))
                    csim = float(np.dot(tvec, hvec) / (tnorm * hnorm)) if (tnorm > 1e-6 and hnorm > 1e-6) else (1.0 - min(float(np.linalg.norm(tvec - hvec)), 1.0))
                    rpen = 0.0
                    if rvol and rvol > 0:
                        avs = sum(float(slot_vols[slots.index(sl)]) for sl in vslots)
                        if avs > 0: rpen = min(abs(math.log(max(rvol, 0.1) / max(sum(vm.get(sl, 0.0) for sl in vslots) / avs, 0.1))) * 0.18, 0.35)
                    gpen = (0.22 if tgap * dg < 0 else (-0.06 if abs(tgap - dg) <= 0.6 else 0.0)) if abs(tgap) >= 0.25 else 0.0
                    dist_c = max(0.001, (1.0 - csim) * 0.5 + rpen + gpen)
                    if dist_c <= 0.55:
                        cands.append((dist_c, ds, rm, dg, dr))
            if cands:
                top_k = sorted(cands, key=lambda x: x[0])[:5]
                dists = np.array([c[0] for c in top_k]); wknn = (1.0 / (dists + 0.015)); wknn /= wknn.sum()
                asl, apx = slots[last_act_idx], actual_arr[last_act_idx]
                lvr_now = float(np.clip(float(np.ptp(trets)) / max(float(np.sqrt(np.sum(slot_inc_stds[:last_act_idx + 1] ** 2))) * 1.4, 0.003), 0.70, 1.55))
                kr, kt1, kq10, kq90 = {}, {}, {}, {}
                for i in range(last_act_idx, n_slots):
                    sl, vi, wi = slots[i], [], []
                    for rk, (_, _, rmk, _, drk) in enumerate(top_k):
                        if sl in rmk and asl in rmk:
                            rs = float(np.clip((rmk[sl] - rmk[asl]) * float(np.clip((target_atr / max(float(drk), 0.5)) * lvr_now, 0.45, 1.55)), -max_r_cap, max_r_cap))
                            vi.append(rs); wi.append(wknn[rk])
                            if rk == 0: kt1[i] = rs
                    if vi:
                        wa_k = np.array(wi) / np.sum(wi); va_k = np.array(vi)
                        kr[i], kq10[i], kq90[i] = float(np.sum(wa_k * va_k)), float(np.min(va_k)), float(np.max(va_k))
                    elif i > last_act_idx and (i - 1) in kr:
                        kr[i] = kr[i - 1]
                        if (i - 1) in kt1:
                            kt1[i] = kt1[i - 1]
                        if (i - 1) in kq10:
                            kq10[i] = kq10[i - 1]
                        if (i - 1) in kq90:
                            kq90[i] = kq90[i - 1]
                apaths = []
                for _, dsk, rmk, dgk, drk in top_k:
                    if asl not in rmk: continue
                    ask = float(np.clip((target_atr / max(float(drk), 0.5)) * lvr_now, 0.45, 1.55))
                    pa = [round(float(apx * (1.0 + float(np.clip((rmk[slots[i]] - rmk[asl]) * ask, -max_r_cap, max_r_cap)))), 2) if (i >= last_act_idx and slots[i] in rmk) else None for i in range(n_slots)]
                    apaths.append({"date": dsk, "gap_pct": round(float(dgk), 2), "amp_scale": round(ask, 2), "data": pa})
                knn_match = {"matched_dates": [c[1] for c in top_k], "mean_dist": round(float(np.mean(dists)), 4), "knn_rel_moves": kr, "knn_top1_moves": kt1, "knn_q10": kq10, "knn_q90": kq90, "analog_paths": apaths, "n_valid_knn": len(top_k)}

    medoid_analog = {**knn_match["analog_paths"][0], "mode": "INTRADAY_KNN"} if (has_actual and knn_match["analog_paths"]) else premarket_medoid
    live_vwap_bias, bench_live_alpha_adj, mom_30m, cur_vwap_last, lunch_gap_adj_pct = 0.0, 0.0, 0.0, None, 0.0
    step_drifts_rem = []
    dd_only_p50 = list(p50_dd_pre)
    lab_only_p50 = list(p50_lab_pre)
    unified_meta = {
        "active": bool(has_active_lab),
        "state": "DD_ONLY",
        "w_lab": round(w_lab_pre, 3),
        "w_dd": round(1.0 - w_lab_pre, 3),
        "mu_lab_pct": round(mu_lab_pre * 100.0, 2),
        "mu_dd_pct": round(drift_dd_only * 100.0, 2),
        "mu_unified_pct": round(drift_pre_unified * 100.0, 2),
        "label": "DD単独予測" if not has_active_lab else "LAB×DD統合(事前)",
        "color": "#38bdf8",
    }

    if has_actual and anchor_idx >= 0 and (not is_review_closed):
        live_p50, live_p85, live_p15, live_bdiff, live_p32, live_bdiff_in = ([None] * n_slots for _ in range(6))
        dd_only_p50 = [None] * n_slots
        lab_only_p50 = [None] * n_slots
        apx = float(carry_forward_arr[anchor_idx]) if (carry_forward_arr[anchor_idx] is not None) else float(actual_arr[last_act_idx])
        amean_open = slot_means_for_open[anchor_idx]
        cur_vwap = cur_vwap_last = vwap_arr[anchor_idx] or apx
        rv6 = [v for v in actual_arr[max(0, last_act_idx - 6):last_act_idx + 1] if v is not None]
        mom_30m = ((rv6[-1] - rv6[0]) / max(rv6[0], 1e-4)) if len(rv6) >= 2 else 0.0
        if has_bench_5m and bench_today_rmap:
            btv = [bench_today_rmap[slots[k]] for k in range(anchor_idx + 1) if slots[k] in bench_today_rmap]
            if len(btv) >= 2: bench_live_alpha_adj = float(np.clip(bench_beta_5m * (btv[-1] - btv[max(0, len(btv) - 6)]) * 0.45, -0.012, 0.012))
        lgr = 0.0
        if is_jp and lunch_idx is not None and anchor_idx == lunch_idx:
            lgp = float(np.clip(float(macro_data.get("NK_FUT", {}).get("diff_pct", 0.0)) * float(smap.get("NK_FUT", {}).get("beta", mi.get("beta", 0.5))) * 0.35 + float(macro_data.get("USDJPY", {}).get("diff_pct", 0.0)) * float(fi.get("beta", 0.0)) * 0.35, -0.8, 0.8))
            lunch_gap_adj_pct, lgr = round(lgp, 2), lgp / 100.0
        drift_eff_dd = float(np.clip(drift_dd_only, -0.055 if expansion_reg["active"] else -0.032, 0.055 if expansion_reg["active"] else 0.032))
        unc_b = (0.008 if exp_dir == "UP" else (-0.008 if exp_dir == "DOWN" else 0.0)) if expansion_reg.get("unconfirmed_catalyst") else 0.0

        vw_std_now = max(float((vwap_p1_arr[anchor_idx] or cur_vwap) - cur_vwap), cur_vwap * 0.002)
        z_vwap = (apx - cur_vwap) / vw_std_now
        is_trend_ctx = bool(expansion_reg["active"] or (rvol is not None and rvol >= 1.4) or regime_code == "TREND")
        vw_gap_rel = (apx - cur_vwap) / max(cur_vwap, 1e-4)
        if is_trend_ctx:
            vw_term = vw_gap_rel * 0.35
        elif abs(z_vwap) >= 1.0:
            vw_term = -vw_gap_rel * 0.45
        else:
            vw_term = vw_gap_rel * 0.15

        live_vwap_bias = float(np.clip(vw_term + mom_30m * 0.38 + float(gap_open15.get("bias", 0.0)) + bench_live_alpha_adj + unc_b + mm_flow_bias, -0.045 if expansion_reg["active"] else -0.022, 0.045 if expansion_reg["active"] else 0.022))
        rem_scale = float(np.clip(math.sqrt(max(rem_frac_now, 0.04)), 0.20, 1.0))
        eff_dd_drift = (drift_eff_dd * 0.55 + live_vwap_bias) * rem_scale

        # === LAB × DD 動的ベイズ統合 & J字押し目合成 ===
        vboost_u = vboost
        if has_active_lab:
            l_side_u = _extract_lab_side(active_lab)
            l_is_long = (l_side_u == "LONG")
            l_tp_u = float(active_lab.get("tp", active_lab.get("raw_tp", 0.0)) or 0.0)
            if l_tp_u > 0 and apx > 0:
                mu_lab_eff = float(np.clip(((l_tp_u - apx) / max(apx, 1e-4)) * 0.45 * lab_trust_mult * rem_scale, -0.035, 0.035))
            else:
                mu_lab_eff = mu_lab_pre * rem_scale

            # 構造崩壊チェック
            opp_exp = bool(expansion_reg["active"] and ((l_is_long and exp_dir == "DOWN") or ((not l_is_long) and exp_dir == "UP")))
            opp_cat = bool(isinstance(cat_al, dict) and cat_al.get("active") and ((l_is_long and cat_al.get("dir") == "NEG") or ((not l_is_long) and cat_al.get("dir") == "POS")))
            opp_vwap2 = bool(rvol is not None and rvol >= 1.8 and ((l_is_long and vwap_m2_arr[anchor_idx] is not None and apx < vwap_m2_arr[anchor_idx]) or ((not l_is_long) and vwap_p2_arr[anchor_idx] is not None and apx > vwap_p2_arr[anchor_idx])))
            if opp_exp or opp_cat or opp_vwap2:
                u_state, u_lbl, u_col = "LAB_BREAKDOWN", "LAB前提崩壊・DD優先", "#ef4444"
                w_lab_eff = 0.10
            else:
                w_lab_eff = float(np.clip(base_ens_w_lab * lab_trust_mult * (0.55 + 0.45 * rem_frac_now), 0.12, 0.75))
                if (mu_lab_eff * eff_dd_drift >= 0) or abs(eff_dd_drift) < 0.0015:
                    u_state, u_lbl, u_col = "ALIGNED", "LAB×DD完全一致", "#10b981"
                    vboost_u = vboost * 0.92
                else:
                    u_state, u_lbl, u_col = "PULLBACK_J", "J字押し目合成", "#38bdf8"

            eff_rem_drift = w_lab_eff * mu_lab_eff + (1.0 - w_lab_eff) * eff_dd_drift
            unified_meta = {
                "active": True,
                "state": u_state,
                "w_lab": round(w_lab_eff, 3),
                "w_dd": round(1.0 - w_lab_eff, 3),
                "mu_lab_pct": round(mu_lab_eff * 100.0, 2),
                "mu_dd_pct": round(eff_dd_drift * 100.0, 2),
                "mu_unified_pct": round(eff_rem_drift * 100.0, 2),
                "label": u_lbl,
                "color": u_col,
            }
        else:
            eff_rem_drift = eff_dd_drift
            w_lab_eff = 0.0
            mu_lab_eff = 0.0
            u_state = "DD_ONLY"

        km, kt1, kq10, kq90 = knn_match["knn_rel_moves"], knn_match["knn_top1_moves"], knn_match["knn_q10"], knn_match["knn_q90"]
        n_v_knn = int(knn_match.get("n_valid_knn", 0))
        kw_eff = 0.0 if n_v_knn == 0 else (0.25 if n_v_knn <= 2 else (0.35 if expansion_reg["active"] else 0.62))
        va0 = float(vol_frac[anchor_idx]); vrd = max(1.0 - va0, 1e-4)
        prev_rrel = 0.0
        for i in range(anchor_idx, n_slots):
            rvf = float(np.clip((vol_frac[i] - va0) / vrd, 0.0, 1.0)) if i > anchor_idx else 0.0
            pms = lgr if (pm_open_idx is not None and i >= pm_open_idx) else 0.0
            brel_dd = (slot_means_for_open[i] - amean_open) + eff_dd_drift * rvf + pms
            if i in km and kw_eff > 0.0:
                rrel_dd = (1.0 - kw_eff) * brel_dd + kw_eff * ((0.75 * km[i] + 0.25 * kt1[i] if i in kt1 else km[i]) + pms)
            else:
                rrel_dd = brel_dd + (wrel_scaled[i] - wrel_scaled[anchor_idx]) * 0.45

            dd_only_p50[i] = round(float(_apply_hvn_ob_bounce(apx * (1.0 + rrel_dd), apx, hvn_wall_px, ob_sup_px, vp, exp_dir)), 2)

            if has_active_lab:
                rrel_lab = (slot_means_for_open[i] - amean_open) * 0.45 + mu_lab_eff * rvf + pms
                lab_only_p50[i] = round(float(_apply_hvn_ob_bounce(apx * (1.0 + rrel_lab), apx, hvn_wall_px, ob_sup_px, vp, exp_dir)), 2)
                if u_state == "PULLBACK_J":
                    # 前半(0〜30%)はDD押し目波形、後半はLAB目標方向へ滑らかに切り返すJ字合成
                    w_l_t = 0.15 + (w_lab_eff - 0.15) * (rvf ** 0.75) if w_lab_eff > 0.15 else w_lab_eff
                    rrel = (1.0 - w_l_t) * rrel_dd + w_l_t * rrel_lab
                else:
                    rrel = (1.0 - w_lab_eff) * rrel_dd + w_lab_eff * rrel_lab
            else:
                rrel = rrel_dd

            if i > anchor_idx:
                step_drifts_rem.append(float(rrel - prev_rrel))
            prev_rrel = rrel
            mid = _apply_hvn_ob_bounce(apx * (1.0 + rrel), apx, hvn_wall_px, ob_sup_px, vp, exp_dir)
            uss = 0.0012 if i == anchor_idx else float(np.sqrt(np.sum(eff_slot_inc_stds[anchor_idx + 1:i + 1] ** 2)))
            ub = apx * max(uss * max((slot_q90[i] - slot_means[i]) / max(slot_stds[i], 1e-4), 0.75) * vboost_u, 0.0015)
            db = apx * max(uss * max((slot_means[i] - slot_q10[i]) / max(slot_stds[i], 1e-4), 0.75) * vboost_u, 0.0015)
            if i in kq90 and i in kq10:
                ub = 0.75 * ub + 0.25 * max(apx * (1.0 + kq90[i] + pms) - mid, ub * 0.5)
                db = 0.75 * db + 0.25 * max(mid - apx * (1.0 + kq10[i] + pms), db * 0.5)
            hi, lo, hi_i, lo_i = mid + ub, max(mid - db, apx * 0.5), mid + ub * 0.52, max(mid - db * 0.52, apx * 0.5)
            live_p50[i], live_p85[i], live_p15[i], live_bdiff[i], live_p32[i], live_bdiff_in[i] = round(float(mid), 2), round(float(hi), 2), round(float(lo), 2), round(float(hi - lo), 2), round(float(lo_i), 2), round(float(hi_i - lo_i), 2)
    else:
        drift_eff = drift_pre_unified
        eff_rem_drift = drift_eff
        live_p50, live_p85, live_p15, live_bdiff, live_p32, live_bdiff_in = p50, p85, p15, bdiff, p32, bdiff_inner
        if not is_review_closed:
            for i in range(n_slots):
                prev_w = float(wrel_scaled[i - 1] + drift_eff * float(vol_frac[i - 1])) if i > 0 else 0.0
                cur_w = float(wrel_scaled[i] + drift_eff * float(vol_frac[i]))
                step_drifts_rem.append(float(cur_w - prev_w))

    rem_drift_pct = (eff_rem_drift + (lunch_gap_adj_pct / 100.0)) if has_actual else drift_pre_unified
    verify_stats = {"has_verify": False, "in_cone_pct": 0.0, "err_pct": 0.0, "n_pts": 0, "finalized": False}
    if has_actual and is_locked:
        errs = [abs(a - m) / max(m, 1e-4) * 100.0 for a, m in zip(actual_arr, locked_p50) if a is not None]
        if errs:
            in_c = sum(1 for a, lo, hi in zip(actual_arr, locked_p15, locked_p85) if a is not None and lo <= a <= hi)
            m_mins_now = m_now_dt.hour * 60 + m_now_dt.minute
            past_close_buf = (m_mins_now >= (16 * 60)) if is_jp else (m_mins_now >= (16 * 60 + 30))
            isf = bool(len(errs) >= int(n_slots * 0.90) and last_act_idx >= n_slots - 2 and past_close_buf)
            verify_stats = {"has_verify": True, "in_cone_pct": round(in_c / len(errs) * 100.0, 1), "err_pct": round(float(np.mean(errs)), 2), "n_pts": len(errs), "finalized": isf}
            fin_done_key = f"dd_finalized_{fc_code}_{actual_session_date}"
            if isf and isinstance(saved_today, dict) and (not st.session_state.get(fin_done_key)):
                p50_l_sv = saved_today.get("p50_lab") or []
                p50_d_sv = saved_today.get("p50_dd") or []
                el_sv = [abs(a - m) / max(m, 1e-4) * 100.0 for a, m in zip(actual_arr, p50_l_sv) if a is not None and m is not None and m > 0] if len(p50_l_sv) == n_slots else []
                ed_sv = [abs(a - m) / max(m, 1e-4) * 100.0 for a, m in zip(actual_arr, p50_d_sv) if a is not None and m is not None and m > 0] if len(p50_d_sv) == n_slots else []
                err_l_f = round(float(np.mean(el_sv)), 2) if el_sv else None
                err_d_f = round(float(np.mean(ed_sv)), 2) if ed_sv else None
                cands_f = [("UNIFIED", verify_stats["err_pct"])]
                if err_l_f is not None: cands_f.append(("LAB", err_l_f))
                if err_d_f is not None: cands_f.append(("DD", err_d_f))
                win_f = min(cands_f, key=lambda x: x[1])[0]
                vs_obj = {
                    "in_cone_pct": verify_stats["in_cone_pct"], "err_pct": verify_stats["err_pct"],
                    "err_unified": verify_stats["err_pct"], "err_lab": err_l_f, "err_dd": err_d_f, "winner": win_f,
                    "rvol_hi": bool(rvol is not None and rvol >= 1.3), "finalized": True,
                }
                saved_today["verify_result"] = vs_obj
                stock_hist[actual_session_date] = saved_today
                _dd_save_ticker_ledger(fc_code, stock_hist)
                _dd_upsert_verify_index_entry(fc_code, actual_session_date, saved_today, vs_obj)
                st.session_state[fin_done_key] = True

    inv_reasons = []
    if has_actual and last_act_idx >= 0 and (not is_review_closed):
        ca = actual_arr[last_act_idx]
        if is_locked:
            lol, hil = locked_p15[last_act_idx], locked_p85[last_act_idx]; bwl = max(hil - lol, ca * 0.005)
            if ca > hil + bwl * 0.5: inv_reasons.append("上方向へ予測バンド大幅ブレイク（想定超え急騰）")
            elif ca < lol - bwl * 0.5: inv_reasons.append("下方向へ予測バンド大幅割れ（想定超え急落）")
            if verify_stats["n_pts"] >= 6 and verify_stats["in_cone_pct"] < 45.0: inv_reasons.append(f"朝ロック予測の収束率が低下（{verify_stats['in_cone_pct']}%）")
        if has_active_lab and float(active_lab.get("expect_pct", 0.0)) >= 70.0:
            ls, dc = _extract_lab_side(active_lab), (ca - anchor_base_close) / max(anchor_base_close, 1e-4) * 100.0
            if (ls == "LONG" and dc <= -1.5) or (ls == "SHORT" and dc >= 1.5): inv_reasons.append(f"LAB強シグナル({ls})に対し実測が大きく逆行({dc:+.2f}%)")
        if knn_match["mean_dist"] is not None and knn_match["mean_dist"] > 0.65: inv_reasons.append(f"k-NN過去類似日と大きく乖離（未知レジーム: dist={knn_match['mean_dist']}）")

    imin_lk, imax_lk, lk_ti = int(np.argmin(locked_p50)), int(np.argmax(locked_p50)), min(3, n_slots - 1)
    vli = [i for i, v in enumerate(live_p50) if v is not None]
    if vli:
        imin_lv, imax_lv, lv_ti = min(vli, key=lambda i: live_p50[i]), max(vli, key=lambda i: live_p50[i]), vli[min(2, len(vli) - 1)]
        lv_c, lv_bt, lv_brt, lv_btr, lv_brtr = live_p50[vli[-1]], round(max(live_p85[i] for i in vli), 2), round(min(live_p15[i] for i in vli), 2), round(live_p85[lv_ti], 2), round(live_p15[lv_ti], 2)
    else:
        imin_lv, imax_lv, lv_c, lv_bt, lv_brt, lv_btr, lv_brtr = imin_lk, imax_lk, locked_p50[-1], round(max(locked_p85), 2), round(min(locked_p15), 2), round(locked_p85[lk_ti], 2), round(locked_p15[lk_ti], 2)

    return {
        "target_date": target_date, "market_phase": market_phase, "is_review_closed": is_review_closed,
        "actual_session_date": actual_session_date, "anchor_idx": anchor_idx, "last_act_hm": last_act_hm,
        "carry_forward": carry_forward_arr, "stale_trading": stale_trading, "stale_minutes": stale_minutes,
        "is_locked": is_locked, "has_actual": has_actual, "last_act_idx": last_act_idx, "anchor_base_close": anchor_base_close,
        "_raw_stock_hist": stock_hist, "_raw_verify_idx": verify_idx, "_raw_weights": w_evo, "_hist_base": hist_base_out,
        "slots": slots, "lunch_idx": lunch_idx, "vols": [round(float(v), 1) for v in slot_vols], "actual_vols": actual_vols_arr, "actual_dirs": actual_dirs_arr, "cvd_arr": cvd_arr,
        "actual": actual_arr, "vwap": vwap_arr, "vwap_p1": vwap_p1_arr, "vwap_m1": vwap_m1_arr, "vwap_p2": vwap_p2_arr, "vwap_m2": vwap_m2_arr,
        "rvol": rvol, "orb_high": orb_high, "orb_low": orb_low, "vol_spikes": vol_spikes, "avg_5m_vol": avg_5m_vol, "cvd_div": cvd_div, "gap_open15": gap_open15,
        "expansion_regime": expansion_reg, "gap_fill": gap_fill_stats, "rem_sigma_pct": rem_sigma_pct, "rem_drift_pct": rem_drift_pct, "rem_frac_now": rem_frac_now,
        "mc_ctx": {
            "slot_inc_stds_rem": eff_slot_inc_stds[start_rem_idx:].tolist() if start_rem_idx < n_slots else [],
            "step_drifts_rem": step_drifts_rem,
            "vboost": float(vboost),
            "hvn_wall_px": float(hvn_wall_px),
            "ob_sup_px": float(ob_sup_px),
            "exp_dir": exp_dir,
        },
        "locked_p50": locked_p50, "locked_p85": locked_p85, "locked_p15": locked_p15, "locked_bdiff": locked_bdiff, "locked_p32": locked_p32, "locked_bdiff_in": locked_bdiff_in,
        "live_p50": live_p50, "live_p85": live_p85, "live_p15": live_p15, "live_bdiff": live_bdiff, "live_p32": live_p32, "live_bdiff_in": live_bdiff_in,
        "dd_only_p50": dd_only_p50, "lab_only_p50": lab_only_p50, "unified_meta": unified_meta,
        "est_open_px": round(est_open, 2), "est_open_gap_pct": round(tot_gap, 2),
        "locked_close_px": locked_p50[-1], "locked_close_chg": round((locked_p50[-1] - anchor_base_close) / max(anchor_base_close, 1e-4) * 100.0, 2),
        "locked_dip_idx": imin_lk, "locked_dip_time": slots[imin_lk], "locked_dip_px": locked_p50[imin_lk], "locked_peak_idx": imax_lk, "locked_peak_time": slots[imax_lk], "locked_peak_px": locked_p50[imax_lk],
        "locked_bull_trig": round(locked_p85[lk_ti], 2), "locked_bull_target": round(max(locked_p85), 2), "locked_bear_trig": round(locked_p15[lk_ti], 2), "locked_bear_target": round(min(locked_p15), 2),
        "live_close_px": lv_c, "live_close_chg": round((lv_c - anchor_base_close) / max(anchor_base_close, 1e-4) * 100.0, 2),
        "live_dip_idx": imin_lv, "live_dip_time": slots[imin_lv], "live_dip_px": live_p50[imin_lv], "live_peak_idx": imax_lv, "live_peak_time": slots[imax_lv], "live_peak_px": live_p50[imax_lv],
        "live_bull_trig": lv_btr, "live_bull_target": lv_bt, "live_bear_trig": lv_brtr, "live_bear_target": lv_brt,
        "est_close_px": lv_c if has_actual else locked_p50[-1], "est_close_chg": round(((lv_c if has_actual else locked_p50[-1]) - anchor_base_close) / max(anchor_base_close, 1e-4) * 100.0, 2),
        "dip_idx": imin_lv if has_actual else imin_lk, "dip_time": slots[imin_lv] if has_actual else slots[imin_lk], "dip_px": live_p50[imin_lv] if has_actual else locked_p50[imin_lk],
        "peak_idx": imax_lv if has_actual else imax_lk, "peak_time": slots[imax_lv] if has_actual else slots[imax_lk], "peak_px": live_p50[imax_lv] if has_actual else locked_p50[imax_lk],
        "bull_trig": lv_btr if has_actual else round(locked_p85[lk_ti], 2), "bull_target": lv_bt if has_actual else round(max(locked_p85), 2),
        "bear_trig": lv_brtr if has_actual else round(locked_p15[lk_ti], 2), "bear_target": lv_brt if has_actual else round(min(locked_p15), 2),
        "verify": verify_stats, "verify_hist_15": _extract_ledger_verify_history(verify_idx, is_jp), "meta_audit": _audit_meta_labeling_accuracy(verify_idx, fc_code, is_jp, regime_code, rvol, tot_gap),
        "regime_tag": regime_tag, "has_bench_5m": has_bench_5m, "bench_beta_5m": round(bench_beta_5m, 2), "vol_clock_active": vol_clock_active,
        "lunch_jump_std_pct": lunch_jump_std_pct, "lunch_gap_adj_pct": lunch_gap_adj_pct, "ml_3way_model": ml_3way_model,
        "lab_mods": {"has_lab": bool(mods.get("has_lab", False)), "lab_trust_mult": lab_trust_mult, "vpin_vboost": vpin_vboost, "kyle_vboost": kyle_vboost, "kyle_warn": bool(mods.get("kyle_warn", False)), "vpin_val": mods.get("vpin_val"), "kyle_val": mods.get("kyle_val"), "rs_30m": lab_rs30, "council_caution": bool(mods.get("council_caution", False))},
        "medoid_analog": medoid_analog, "high_vol_zones": high_vol_zones, "vol_profile_meta": vol_profile_meta,
        "short_3way_ctx": {"anchor_px": (float(carry_forward_arr[anchor_idx]) if (has_actual and anchor_idx >= 0 and carry_forward_arr[anchor_idx] is not None) else (actual_arr[last_act_idx] if (has_actual and last_act_idx >= 0) else 0.0)), "cur_vwap": cur_vwap_last, "mom_30m": mom_30m, "bench_live_alpha_adj": bench_live_alpha_adj, "knn_rel_moves": knn_match["knn_rel_moves"], "slot_means": slot_means, "slot_inc_stds": eff_slot_inc_stds, "vboost": vboost, "hvn_wall_px": hvn_wall_px, "ob_sup_px": ob_sup_px, "cum_cvd_now": cum_cvd_latest, "cum_vol_now": cum_vol_latest, "lab_dir_score": lab_strength_dir, "lab_rs30": lab_rs30, "exp_dir": exp_dir},
        "knn_match": {"matched_dates": knn_match["matched_dates"], "mean_dist": knn_match["mean_dist"], "analog_paths": knn_match["analog_paths"]},
        "invalidation_alert": {"triggered": bool(inv_reasons), "severity": "HIGH" if len(inv_reasons) >= 2 else ("MEDIUM" if inv_reasons else "NONE"), "reasons": inv_reasons},
        "weights_evolution": {"active_cluster": cluster_key, "fallback_cluster": fallback_key, "cluster_n": cluster_n, "shrink_alpha": shrink_alpha, "ensemble_w_lab": base_ens_w_lab, "vol_band": vol_cls["vol_band"], "atr_pct": vol_cls["atr_pct"], "active_regime": regime_code, "updates_count": w_evo.get("updates_count", 0), "regime_updates_count": cluster_n, "weights_updated": weights_updated, "open_gap": og_w, "intraday_drift": idr_w, "all_regimes": w_evo.get("clusters", {}).get(cluster_key, w_evo.get("regimes", {})), "last_decomp": w_evo.get("last_decomp", {})},
        "factors": {"mkt_label": mi["label"], "mkt_diff": mi["latest_diff"], "mkt_beta": mi["beta"], "macro_gap_pct": round(mg, 2), "fx_diff": fi["latest_diff"], "fx_beta": fi["beta"], "fx_gap_pct": round(fg, 2), "news_gap_pct": round(ng, 2), "whale_gap_pct": round(wg, 2), "lab_bias_pct": lab_bias_pct, "hvn_wall_px": hvn_wall_px, "ob_sup_px": ob_sup_px, "dow_wick_pct": round(dow_adj + wick_adj, 2), "calib_pct": calib_pct, "calib_n": calib_n, "live_vwap_pct": round(live_vwap_bias * 100.0, 2), "bench_alpha_pct": round(bench_live_alpha_adj * 100.0, 2)},
    }
# === deep_dive.py PART 4/5 END ===
# === deep_dive.py PART 5/5 START ===
# =========================================================================
# 8. 実測5軸レーダー・高速Playbook・AIメモ生成・LAB共有・メイン関数（v22.2 × 改修A/B/C完全統合版）
# =========================================================================
def _compute_real_5axis(info: dict, ovh_pct: float, gov_cnt: int) -> tuple:
    axes, vals, miss = [], [], []
    for k, nm, fn, m_lbl in (("trailingPE", "割安性", lambda v: 100 - (v - 10) * 1.5 if v > 0 else None, "割安性(PER欠損)"), ("revenueGrowth", "成長性", lambda v: 55 + v * 120, "成長性(売上成長率欠損)"), ("returnOnEquity", "収益性", lambda v: 45 + v * 160, "収益性(ROE欠損)")):
        raw = info.get(k)
        sc = fn(raw) if raw is not None else None
        if sc is not None: axes.append({"name": nm, "max": 100}); vals.append(int(np.clip(sc, 15, 98)))
        else: miss.append(m_lbl)
    axes.extend([{"name": "需給軽さ", "max": 100}, {"name": "72h報道リスク", "max": 100}])
    vals.extend([int(np.clip(95 - ovh_pct * 0.85, 15, 95)), int(np.clip(95 - gov_cnt * 18, 20, 98))])
    return axes, vals, miss


def _render_valuation_gauges(info: dict, is_jp: bool):
    gs = []
    if (pe := info.get("trailingPE")) is not None and float(pe) > 0:
        v = float(pe); gs.append(("PER (実績)", f"{v:.1f}倍", float(np.clip(v / 60.0 * 100.0, 4.0, 100.0)), "#10b981" if v <= 18 else ("#38bdf8" if v <= 32 else "#f59e0b"), "低PERほど割安目安"))
    if (pb := info.get("priceToBook")) is not None and float(pb) > 0:
        v = float(pb); gs.append(("PBR", f"{v:.2f}倍", float(np.clip(v / 10.0 * 100.0, 4.0, 100.0)), "#10b981" if v <= 1.5 else ("#38bdf8" if v <= 4.0 else "#f59e0b"), "1.0倍近辺が解散価値目安"))
    if (dy := info.get("dividendYield")) is not None and float(dy) > 0:
        v = float(dy) * 100.0 if float(dy) <= 0.25 else float(dy); gs.append(("配当利回り", f"{v:.2f}%", float(np.clip(v / 6.0 * 100.0, 5.0, 100.0)), "#10b981", "インカム下支え水準"))
    if (sf := info.get("shortPercentOfFloat")) is not None and float(sf) > 0:
        v = float(sf) * 100.0 if float(sf) <= 1.0 else float(sf); gs.append(("空売り比率 (Float)", f"{v:.1f}%", float(np.clip(v / 25.0 * 100.0, 5.0, 100.0)), "#ef4444" if v >= 12.0 else ("#f59e0b" if v >= 5.0 else "#38bdf8"), "高水準は踏み上げ燃料候補"))
    if (sr := info.get("shortRatio")) is not None and float(sr) > 0:
        v = float(sr); gs.append(("空売りカバー日数 (DTC)", f"{v:.1f}日", float(np.clip(v / 10.0 * 100.0, 5.0, 100.0)), "#ef4444" if v >= 5.0 else ("#f59e0b" if v >= 3.0 else "#38bdf8"), "Days to Cover（10日上限目安）"))
    if (hi := info.get("heldPercentInstitutions")) is not None and float(hi) > 0:
        v = float(hi) * 100.0 if float(hi) <= 1.0 else float(hi); gs.append(("機関投資家保有率", f"{v:.1f}%", float(np.clip(v, 5.0, 100.0)), "#c084fc", "大口フロー影響度"))
    if not gs: return
    cards = "".join(f'<div class="dd-val-card"><div style="display:flex;justify-content:space-between;align-items:baseline;"><span style="font-size:10px;font-weight:700;color:#cbd5e1;">{html.escape(l)}</span><span style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:{c};">{html.escape(v)}</span></div><div class="dd-val-track"><div class="dd-val-fill" style="width:{p:.1f}%;background:{c};"></div></div><div style="font-size:8.8px;color:#64748b;margin-top:2px;">{html.escape(s)}</div></div>' for l, v, p, c, s in gs)
    st.markdown(f'<div class="dd-val-grid">{cards}</div>', unsafe_allow_html=True)


def _extract_ifthen_block(memo_txt: str) -> str:
    if not memo_txt:
        return ""
    lines = str(memo_txt).splitlines()
    out = []
    for ln in lines:
        s = ln.strip()
        if any(s.startswith(prefix) for prefix in ("🟢 Bull Case", "🔴 Bear Case", "⚡ Next Catalyst")):
            break
        if s:
            out.append(s)
    return "\n".join(out[:6]) if out else "\n".join([x.strip() for x in lines if x.strip()][:4])


def _build_quick_playbook_fast(trade_style: str, bull_trig: str, bull_tgt: str, bear_trig: str, bear_tgt: str, dip_t: str, sup_s: str, res_s: str, ml: str, mc: float, mb: float, gov_cnt: int) -> str:
    pb_map = {
        "スキャルピング": (
            f"・【攻め】IF {bull_trig} 超えまたはVWAP上での9EMA反発＋出来高急増 → THEN 短期回転でエントリーし {bull_tgt} 手前で分割利確",
            f"・【守り】IF 直近安値割れまたは {bear_trig} 割れ・5分以上ヨコヨコ失速 → THEN 建値〜浅い逆指値で即撤退",
            f"・【警戒】IF 想定外急騰・{ml} 急変や速報材料発生 → THEN 朝想定を破棄しトレンド追従・ロット半減へ切替",
        ),
        "スイングトレード": (
            f"・【攻め】IF 押し目帯({dip_t}前後)や支持帯({sup_s})反発・{bull_trig} 上抜け定着 → THEN 数日〜数週ホールドで {bull_tgt} 目標",
            f"・【守り】IF 日足終値ベースで {bear_trig} 割れまたはしこり壁({res_s})手前での上ヒゲ連発 → THEN ルール損切り・ポジション縮小",
            f"・【警戒】IF 決算接近・{ml}({mc})のレジーム転換 → THEN 保有比率を調整しイベントリスクを回避",
        ),
        "バイ＆ホールド": (
            f"・【攻め】IF 調整局面({dip_t}前後・{sup_s}付近)や業績拡大確認 → THEN 段階的な買い増しで中長期成長を取り込む",
            f"・【守り】IF ガバナンス悪化({gov_cnt}件)やファンダメンタルズ毀損・{bear_trig} 大幅割れ → THEN 保有方針を再点検し一部撤退",
            f"・【警戒】IF {ml}(β={mb})のトレンド反転や金利・為替急変 → THEN 過熱銘柄の利確リバランスを実施",
        ),
    }
    atk, dfn, alt = pb_map.get(trade_style, (
        f"・【攻め】IF {bull_trig} 突破または {dip_t} 付近でのVWAP反発 → THEN 当日トレンドに乗せて {bull_tgt} を目指す",
        f"・【守り】IF {bear_trig} 割れまたは大引け接近時の停滞 → THEN 翌日持ち越しを避け {bear_tgt} 警戒で即損切り・手仕舞い",
        f"・【警戒】IF 想定外ブレイクや {ml}({mc})急変 → THEN 逆張り停止・ブレイク追従モードへ切替",
    ))
    return f"🎯 If-Then 執行プレイブック（{trade_style}）\n{atk}\n{dfn}\n{alt}"


def _bucket_memo_price(val: float, is_jp: bool) -> str:
    if val is None or (isinstance(val, float) and np.isnan(val)) or float(val) <= 0:
        return "-"
    v = float(val)
    step = max(v * 0.005, 1.0 if is_jp else 0.05)
    b_val = round(v / step) * step
    return _fmt_cur(b_val, is_jp)


@st.cache_data(ttl=900, show_spinner=False)
def _generate_detailed_memo_cached(fc: str, corp_name: str, px_s: str, traj_open: str, traj_close: str, bull_trig: str, bull_tgt: str, bear_trig: str, bear_tgt: str, dip_t: str, peak_t: str, ovh: float, res_s: str, sup_s: str, ml: str, mc: float, mb: float, pos_pct: int, t1: int, gov_cnt: int, whale_sum: str, up: str, lab_note: str, api_key: str, lab_deep_ctx: str = "", trade_style: str = "デイトレード", memo_nonce: int = 0, news_headlines_txt: str = "", preferred_model: str = "gemini-3-flash-preview", allow_api: bool = True) -> tuple:
    lab_block = f"\n・LAB本体統合データ: {lab_deep_ctx}" if lab_deep_ctx else ""
    lab_extra = f"\n・LAB連携情報: {lab_deep_ctx}" if lab_deep_ctx else ""
    news_block = f"\n・直近の速報・重要ニュース上位5件:\n{news_headlines_txt}" if news_headlines_txt else "\n・直近の速報・重要ニュース上位5件: （特記ニュースなし）"
    prompt = f"""あなたはヘッジファンドのシニア・エクイティアナリストです。以下の実測データに基づき「超詳細インベストメントメモ」を日本語で作成してください。
・銘柄: {corp_name} ({fc}) / 現在値: {px_s} / 取引スタイル: {trade_style} / アナリスト目標乖離: {up}
・LAB本体判定: {lab_note}{lab_block}
・予測軌道: 想定始値 {traj_open} → 大引け予測 {traj_close}（押し目候補 {dip_t} / ピーク想定 {peak_t}）
・分岐トリガー: 強気突破 {bull_trig}→上値メド {bull_tgt} / 急落警戒 {bear_trig}→下値メド {bear_tgt}
・需給構造: 上値しこり玉 {ovh}% / 過去出来高壁（しこり帯） {res_s} / 過去出来高支持帯 {sup_s} / 大口異変: {whale_sum}
・マクロ連動: {ml} (相関 {mc}, β={mb}) / 高信頼ニュース強気度 {pos_pct}% (一次報道{t1}件) / ガバナンスリスク検知 {gov_cnt}件{news_block}

最初に必ず「{trade_style}」に最適化した3行プレイブックを出力し、続けて3セクション構成で具体価格・時間帯・撤退基準まで踏み込んで出力してください。
特に直近の速報材料が需給や業績予想にどう影響するか（一過性か構造変化か）を具体的に深掘りし、全セクション（If-Then / Bull / Bear / Next Catalyst）を途中で途切れさせず最後まで完結させて出力してください：
🎯 If-Then 執行プレイブック（{trade_style}）
・【攻め】IF (具体的価格・VWAP・RVOL条件) → THEN (エントリー＆利確メド)
・【守り】IF (撤退ライン・時間切れ条件) → THEN (即損切り・見送り基準)
・【警戒】IF (想定外ブレイク・マクロ急変条件) → THEN (シナリオ切替ルール)

🟢 Bull Case（強気シナリオ）
🔴 Bear Case（弱気・死角リスク）
⚡ Next Catalyst（注目トリガー）"""

    if api_key and allow_api:
        pref = re.sub(r"[^A-Za-z0-9_\-\.]", "", str(preferred_model or "").strip()) or "gemini-3-flash-preview"
        model_cands = list(dict.fromkeys([pref, "gemini-3-flash-preview", "gemini-2.5-flash"]))
        for mod in model_cands:
            try:
                gen_cfg = {"maxOutputTokens": 4096, "temperature": 0.5}
                if "2.5" in mod:
                    gen_cfg["thinkingConfig"] = {"thinkingBudget": 1024}
                body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": gen_cfg}).encode("utf-8")
                sess = _dd_get_http_session()
                hdrs_g = {"Content-Type": "application/json", "x-goog-api-key": api_key}
                if sess is not None:
                    resp = sess.post(f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent", data=body, headers=hdrs_g, timeout=28.0)
                    if resp.status_code >= 400:
                        continue
                    resp_obj = json.loads(resp.content.decode("utf-8"))
                else:
                    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent", data=body, headers=hdrs_g, method="POST")
                    with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=28.0) as r:
                        resp_obj = json.loads(r.read().decode("utf-8"))
                cands = resp_obj.get("candidates") or []
                if cands and isinstance(cands[0], dict) and "content" in cands[0]:
                    parts = cands[0]["content"].get("parts", [])
                    non_thought = [p.get("text", "") for p in parts if "text" in p and not p.get("thought")]
                    txt = ("".join(non_thought) if non_thought else "".join(p.get("text", "") for p in parts if "text" in p)).strip()
                else:
                    txt = ""
                if txt:
                    fin_r = str(cands[0].get("finishReason", "")) if (cands and isinstance(cands[0], dict)) else ""
                    if fin_r == "MAX_TOKENS":
                        txt = txt.rstrip() + "\n\n（※文字数上限のため一部省略されました）"
                    return txt, f"AUTO GLOBAL AI ANALYST ({mod} / {trade_style} / 一次報道{t1}件)"
            except Exception:
                continue

    pb_txt = _build_quick_playbook_fast(trade_style, bull_trig, bull_tgt, bear_trig, bear_tgt, dip_t, sup_s, res_s, ml, mc, mb, gov_cnt)
    news_cit = f"\n・直近速報の需給・業績影響評価（一過性vs構造変化）: {news_headlines_txt.replace(chr(10), ' / ')[:240]}" if news_headlines_txt else ""
    full = f"{pb_txt}\n\n🟢 Bull Case（強気シナリオ）\n・LAB本体判定: {lab_note}{lab_extra}。現在値 {px_s} に対しアナリスト目標乖離は {up}、高信頼ニュース強気度 {pos_pct}%（一次報道{t1}件）。\n・{bull_trig} を明確に上抜ければ強気突破が発動し、上値メド {bull_tgt} を目指す展開。\n・下値は過去出来高支持帯 {sup_s} をサポートとして機能しやすい構造。\n\n🔴 Bear Case（弱気・死角リスク）\n・{ml} との相関係数が {mc}（β={mb}）で、夜間先物や米市場の急変時に連れ安リスクあり。\n・上値しこり玉は {ovh}%、直上の過去出来高壁（しこり帯） {res_s} 付近では戻り売りに要注意。\n・{bear_trig} 割れで下値メド {bear_tgt} までの下振れを警戒し早期撤退。ガバナンス報道は {gov_cnt}件検知。\n\n⚡ Next Catalyst（注目トリガー）\n・大口・インサイダー動向: {whale_sum}。\n・勝負時間帯は押し目候補の {dip_t} 前後での反発確認と、ピーク想定の {peak_t} 前後での分割利確。\n・寄付直後に想定始値 {traj_open} を維持できるかが最初の分岐点。{news_cit}"
    return full, f"AUTO QUANT MEMO（{trade_style} / 一次報道{t1}件・実測詳細生成）"


def _resolve_shared_lab_entry(fc: str, lab_ctx: dict = None) -> dict:
    merged = _dd_load_single_ticker_intel(fc)
    ss_shared = st.session_state.get("shared_ticker_intel")
    if isinstance(ss_shared, dict) and isinstance(ss_shared.get(fc), dict):
        for k, v in ss_shared[fc].items():
            if v is not None:
                merged[k] = v
    if isinstance(lab_ctx, dict) and lab_ctx and (lab_ctx.get("full_code") == fc or not lab_ctx.get("full_code")):
        merged.update(lab_ctx)
        if any(k in lab_ctx for k in ("side", "expect_pct", "tp", "sl", "exec_grade")):
            merged["lab_full"] = lab_ctx
    return merged


def _format_lab_deep_context(lab_full: dict, lab_council) -> str:
    parts = []
    if isinstance(lab_full, dict) and lab_full:
        side_s = _extract_lab_side(lab_full)
        if side_s or lab_full.get("expect_pct"): parts.append(f"方向={side_s}/期待度={lab_full.get('expect_pct','-')}%/グレード={lab_full.get('exec_grade','-')}")
        if isinstance(m10 := lab_full.get("macro_10y"), dict) and m10: parts.append(f"週足10Y(POC={m10.get('poc_10y_price','-')},CAGR={m10.get('cagr_pct', m10.get('cagr_10y','-'))},Score={m10.get('score', m10.get('long_10y_score','-'))})")
        if isinstance(d2 := lab_full.get("daily_2y"), dict) and d2: parts.append(f"日足2Y(MA={d2.get('ma_align', d2.get('ma_align_label','-'))},HVN={d2.get('hvn_wall_price','-')},ATR14={d2.get('atr14', d2.get('daily_atr14','-'))})")
        if isinstance(wf := (lab_full.get("wf_22d") or lab_full.get("walk_forward_22d") or lab_full.get("forward_test")), dict) and wf: parts.append(f"22日検証(勝率={wf.get('win_rate', wf.get('actual_win_rate','-'))},PF={wf.get('pf', wf.get('profit_factor','-'))},SQN={wf.get('sqn','-')},DD={wf.get('max_dd', wf.get('max_dd_pct','-'))})")
        qi = (lab_full.get("quant_metrics") or lab_full.get("quants")) if isinstance((lab_full.get("quant_metrics") or lab_full.get("quants")), dict) else {}
        wkb = qi.get("wkb", lab_full.get("q_tunnel", "-"))
        kyle = qi.get("kyle_lambda", lab_full.get("kyle_lambda", "-"))
        vpin = qi.get("vpin", lab_full.get("vpin", "-"))
        clv = qi.get("clv", lab_full.get("ofi_z", "-"))
        rs30 = qi.get("rs_30m", lab_full.get("intraday_rs_30m", "-"))
        if any(v != "-" for v in (wkb, kyle, vpin, clv, rs30)):
            parts.append(f"独自クオンツ(WKB={wkb},Kyle={kyle},VPIN={vpin},CLV={clv},RS30={rs30},OB={lab_full.get('ob_support_px','-')})")
    if (vc := _extract_council_summary_text(lab_council)):
        parts.append(f"5名監査官結論={vc}")
    return " | ".join(parts)


def _render_unified_guide():
    st.markdown('<div class="dd-guide-box"><b>v22.2 クオンツ＆プロ端末 操作ガイド</b><br>1. <b>非破壊15秒完全同期:</b> 「15s自動」ON時は重い過去計算とDB通信を完全分離・キャッシュ化し、場中のみ15秒ごとに点滅ゼロで同期します（閉場時は通信自動停止）。<br>2. <b>0ms クイックレイヤー即時反映:</b> チャート直上のオーバーレイチップ（予測ファン・LAB単独線・DD単独線・LVN・節目等）はブラウザ内で0ms即時合成描画されます。<br>3. <b>LAB×DD 統合予測エンジン:</b> LABの期待度・TP/SLとDDの日中波形・k-NN・VWAPを動的ベイズ統合し、押し目乖離時はJ字（押し目→切り返し）軌道としてチャート・3分岐・500本MCへ単一ソース反映します。<br>4. <b>横拡大フルスクリーン物理再生成エンジン:</b> 「⛶ 横拡大」押下時にキャンバスを明示寸法で物理再生成＆ピクセルバッファ監視ループで検証し、スマホ横持ちでも確実に画面いっぱいに描画します。<br>5. <b>音声＆電子音トリガー監視官:</b> チャート右上「🔇 音声OFF」をONにすると、クロス判定＋当日1回ラッチで、保有中は実建値・SL基準の+1.0R/TP/SL到達、ノーポジ時はEntry突入・状態変化・速報重要ニュース検知を通知します。</div>', unsafe_allow_html=True)


# =========================================================================
# 9. メインエントリ関数（YAMASHISHI DEEP DIVE v22.2 完全版）
# =========================================================================
def render_deep_dive_page(init_code: str = "NVDA", init_style: str = "デイトレード", gemini_api_key: str = "", lab_ctx: dict = None):
    _inject_dd_css()
    _inject_dd_moomoo_extra_css()
    STYLES = ["デイトレード", "スキャルピング", "スイングトレード", "バイ＆ホールド"]

    qp_code = str(st.query_params.get("code") or "").strip().upper()
    qp_style = str(st.query_params.get("style") or "").strip()
    eff_init_code = qp_code if qp_code else init_code
    eff_init_style = qp_style if qp_style in STYLES else (init_style if init_style in STYLES else STYLES[0])

    h1, h2, h3 = st.columns([2.25, 0.85, 0.90])
    h1.markdown('<div class="dd-cmd-header"><div class="dd-cmd-title">YAMASHISHI DEEP DIVE<span>v22.2</span></div><div class="dd-cmd-sub">非破壊15s同期・0msレイヤー・LAB×DD統合J字合成・3本並列検証</div></div>', unsafe_allow_html=True)
    with h2:
        with (st.popover("操作ガイド", use_container_width=True) if hasattr(st, "popover") else st.expander("操作ガイド")):
            _render_unified_guide()
    if h3.button("LABへ戻る", key="dd_back_to_lab_btn", use_container_width=True, type="secondary"):
        try:
            st.query_params["page"] = "TOP"
            st.query_params.pop("code", None)
            st.query_params.pop("style", None)
        except Exception:
            pass
        st.session_state["navigation_page"] = "TOP"
        st.session_state["scroll_top_trig"] = int(time.time() * 1000)
        st.rerun()

    c1, c2, c3, c4 = st.columns([1.25, 1.35, 0.70, 0.70])
    in_code = c1.text_input("銘柄コード", value=eff_init_code, placeholder="NVDA / 6920", label_visibility="collapsed", key="dd_code_in")
    in_style = c2.selectbox("スタイル", STYLES, index=STYLES.index(eff_init_style), label_visibility="collapsed", key="dd_style_in")
    auto_sync = c3.toggle("15s自動", value=True, key="dd_auto_sync", help="ONで場中15秒ごとに非破壊パッチ同期（閉場時は自動停止）")
    pc_cockpit = c4.toggle("PC表示", value=False, key="dd_pc_cockpit", help="PC横画面専用の2カラム・コックピット表示")

    fc = in_code.strip().upper()
    if not fc:
        return
    if re.match(r"^[0-9]{3}[0-9A-Z]$", fc):
        fc = f"{fc}.T"

    try:
        if st.query_params.get("page") != "dd":
            st.query_params["page"] = "dd"
        if st.query_params.get("code") != fc:
            st.query_params["code"] = fc
        if st.query_params.get("style") != in_style:
            st.query_params["style"] = in_style
    except Exception:
        pass

    is_jp, api_k = fc.endswith(".T"), _get_gemini_key(gemini_api_key)
    finnhub_k = _get_finnhub_key()
    ws_active_us = bool((not is_jp) and finnhub_k)
    mkt_phase = _get_market_phase(is_jp)
    market_today_str = mkt_phase["market_today_str"]

    shared_entry = _resolve_shared_lab_entry(fc, lab_ctx)
    lab_full = shared_entry.get("lab_full") if isinstance(shared_entry.get("lab_full"), dict) else {}
    lab_council = shared_entry.get("lab_council") if isinstance(shared_entry.get("lab_council"), (dict, list)) else None
    active_lab = lab_full if lab_full else (lab_ctx if (isinstance(lab_ctx, dict) and lab_ctx.get("full_code") == fc) else None)
    lab_deep_ctx, lab_mods = _format_lab_deep_context(lab_full, lab_council), _extract_lab_quant_modifiers(active_lab, lab_council)

    # 2段階ロード（Progressive Fetch）: 初回はdf_1dのみで即チャート描画、重いメタデータはバックグラウンド/タブ選択時に取得
    static_cache_key = f"dd_static_cache_{fc}_{market_today_str}"
    heavy_cache_key = f"dd_heavy_cache_{fc}_{market_today_str}"
    news_ts_key = f"dd_news_poll_ts_{fc}"
    now_ts = time.time()
    cached_st = st.session_state.get(static_cache_key)
    if not isinstance(cached_st, dict) or (now_ts - float(cached_st.get("ts", 0))) > 600:
        df_1d_s = pd.DataFrame()
        # LAB側引き継ぎキャッシュがあれば再利用
        lab_1d_cache = st.session_state.get("dd_prefetched_1d_cache")
        if isinstance(lab_1d_cache, dict) and isinstance(lab_1d_cache.get(fc), tuple) and len(lab_1d_cache[fc]) == 2:
            ts_1d, df_1d_p = lab_1d_cache[fc]
            if (now_ts - float(ts_1d)) <= 600.0 and isinstance(df_1d_p, pd.DataFrame) and not df_1d_p.empty:
                df_1d_s = df_1d_p
        if df_1d_s.empty:
            df_1d_s = _load_stock_static_fast(fc)["df_1d"]
        if df_1d_s is not None and not df_1d_s.empty and "Close" in df_1d_s.columns:
            df_1d_s = df_1d_s.dropna(subset=["Close"])
        if df_1d_s is None or df_1d_s.empty:
            st.error(f"❌ 銘柄コード `{fc}` の市場データを取得できませんでした。")
            return
        df_1d_closed_s = df_1d_s[df_1d_s.index.strftime("%Y-%m-%d") < market_today_str]
        if df_1d_closed_s is None or df_1d_closed_s.empty:
            df_1d_closed_s = df_1d_s
        heavy_c = st.session_state.get(heavy_cache_key)
        if not isinstance(heavy_c, dict):
            heavy_c = {"info": {}, "earnings_hist": [], "next_earnings_days": None, "inst_holders": [], "insider_tx": [], "loaded": False}
            def _bg_load_heavy(code_bg: str):
                try:
                    _load_stock_static_heavy(code_bg)
                except Exception:
                    pass
            threading.Thread(target=_bg_load_heavy, args=(fc,), daemon=True).start()
        info_s = heavy_c.get("info") or {}
        corp_n = info_s.get("longName") or info_s.get("shortName") or str(shared_entry.get("name") or (active_lab.get("name") if isinstance(active_lab, dict) else "") or fc)
        short_c = fc.replace(".T", "")
        with ThreadPoolExecutor(max_workers=3) as exi:
            f_news = exi.submit(_fetch_global_intel, corp_n, short_c, fc)
            f_gw = exi.submit(_fetch_gov_and_whales, corp_n, short_c, is_jp)
            f_mac_b = exi.submit(_load_macro_data, is_jp)
            news_r = f_news.result()
            gov_r, whale_n = f_gw.result()
            mac_init = f_mac_b.result()
        base_px_s = float(df_1d_closed_s["Close"].iloc[-1])
        vp_s = _compute_vp(df_1d_closed_s, base_px_s, is_jp)
        vp28_s = _compute_hires_vp_28(df_1d_closed_s, base_px_s, is_jp)
        lvn_s = vp28_s.get("lvn_zones", []) if isinstance(vp28_s, dict) and vp28_s.get("valid") else []
        macro_sens_s = _compute_macro_sens(df_1d_closed_s["Close"], mac_init)
        cached_st = {
            "ts": now_ts,
            "st_data": {**heavy_c, "df_1d": df_1d_s, "df_1d_closed": df_1d_closed_s},
            "corp_name": corp_n,
            "short_code": short_c,
            "sector": info_s.get("sector") or "セクター未分類",
            "industry": info_s.get("industry") or "-",
            "mkt_regime": _detect_market_regime(df_1d_closed_s),
            "dow_edge": _compute_dow_edge(df_1d_closed_s, is_jp),
            "news_res": news_r,
            "gov_risks": gov_r,
            "whale_news": whale_n,
            "vp": vp_s,
            "vp28": vp28_s,
            "lvn_zones": lvn_s,
            "macro_sens": macro_sens_s,
        }
        st.session_state[static_cache_key] = cached_st
        st.session_state[news_ts_key] = now_ts

    def _ensure_heavy_static_loaded():
        hc = st.session_state.get(heavy_cache_key)
        if isinstance(hc, dict) and hc.get("loaded"):
            return hc
        h_new = _load_stock_static_heavy(fc)
        h_new["loaded"] = True
        st.session_state[heavy_cache_key] = h_new
        cached_st["st_data"].update(h_new)
        info_u = h_new.get("info") or {}
        if info_u.get("longName") or info_u.get("shortName"):
            cached_st["corp_name"] = info_u.get("longName") or info_u.get("shortName")
        if info_u.get("sector"):
            cached_st["sector"] = info_u["sector"]
        if info_u.get("industry"):
            cached_st["industry"] = info_u["industry"]
        st.session_state[static_cache_key] = cached_st
        return h_new

    data_st = cached_st["st_data"]
    df_1d = data_st["df_1d"]
    df_1d_closed = data_st.get("df_1d_closed")
    if df_1d_closed is None or df_1d_closed.empty:
        df_1d_closed = df_1d[df_1d.index.strftime("%Y-%m-%d") < market_today_str]
        if df_1d_closed is None or df_1d_closed.empty:
            df_1d_closed = df_1d
    info = data_st.get("info") or {}
    corp_name, short_code = cached_st["corp_name"], cached_st["short_code"]
    sector, industry = cached_st["sector"], cached_st["industry"]
    mkt_regime = cached_st["mkt_regime"]
    dow_stats, next_wd = cached_st["dow_edge"]
    gov_risks, whale_news = cached_st["gov_risks"], cached_st["whale_news"]
    whale_anom = _detect_whale_anomaly(data_st.get("insider_tx") or [], whale_news, market_today_str)

    frag_run_key = f"dd_frag_runs_{fc}"
    st.session_state[frag_run_key] = 0
    db_cache_key = f"dd_db_cache_{fc}"
    hist_base_cache_key = f"dd_hist_base_{fc}_{market_today_str}"
    snap_cache_key = f"dd_snap_cache_{fc}_{in_style}"
    live_feed_cache_key = f"dd_live_feeds_{fc}_{market_today_str}"
    last_poll_ts_key = f"dd_last_poll_ts_{fc}"

    def _build_news_alert_meta(nr_dict: dict) -> tuple:
        if not isinstance(nr_dict, dict):
            return "", "", ""
        ca = nr_dict.get("catalyst_alert")
        if isinstance(ca, dict) and ca.get("active") and ca.get("title"):
            nid = f"{str(ca.get('title'))[:40]}_{ca.get('age_min', '')}_{ca.get('kw', '')}"
            return nid, str(ca.get("kw") or "重要材料"), str(ca.get("dir") or "")
        brk = nr_dict.get("breaking_news")
        if isinstance(brk, dict) and brk.get("title"):
            nid = f"{str(brk.get('title'))[:40]}_{brk.get('age_min', '')}"
            return nid, str(brk.get("title"))[:24], str(brk.get("sent") or "")
        return "", "", ""

    def _fetch_mm_intel_parallel(code_s: str) -> dict:
        mm_cfg_l = _dd_load_moomoo_cfg()
        has_creds = bool(mm_cfg_l.get("app_key") and mm_cfg_l.get("private_key"))
        if not has_creds:
            return {"active": False, "reason": "APIキー未設定"}
        if not _dd_can_use_rt(code_s):
            return {"active": False, "reason": "日本株RT設定OFF"}
        is_jp_s = str(code_s).strip().upper().endswith(".T")
        spot_est = float(df_1d["Close"].iloc[-1]) if (df_1d is not None and not df_1d.empty) else 0.0
        snap_d, ob_d, cvd_d, cap_d, opt_d = {}, {}, {}, {}, {}
        with ThreadPoolExecutor(max_workers=5 if (not is_jp_s) else 4) as ex_mm:
            fs = ex_mm.submit(_dd_fetch_moomoo_snapshot, code_s)
            fo = ex_mm.submit(_dd_fetch_moomoo_orderbook, code_s)
            ft = ex_mm.submit(_dd_fetch_moomoo_ticker_cvd, code_s)
            fc_f = ex_mm.submit(_dd_fetch_moomoo_capital_dist, code_s)
            fop = ex_mm.submit(_dd_fetch_moomoo_option_summary, code_s, spot_est) if (not is_jp_s) else None
            try: snap_d = fs.result()
            except Exception: snap_d = {}
            try: ob_d = fo.result()
            except Exception: ob_d = {}
            try: cvd_d = ft.result()
            except Exception: cvd_d = {}
            try: cap_d = fc_f.result()
            except Exception: cap_d = {}
            if fop is not None:
                try: opt_d = fop.result()
                except Exception: opt_d = {}
        any_ok = bool(snap_d or ob_d or cvd_d or cap_d or opt_d)
        fail_reason = ""
        if not any_ok:
            with _DD_MM_DIAG_LOCK:
                for dk in ("snapshot", "orderbook", "capital_dist", "option_chain", "ticker_cvd"):
                    if dk in _DD_MOOMOO_DIAG and not _DD_MOOMOO_DIAG[dk].get("ok"):
                        fail_reason = str(_DD_MOOMOO_DIAG[dk].get("detail") or "")[:60]
                        break
            if not fail_reason:
                fail_reason = "応答データ空"
        return {
            "active": any_ok,
            "reason": fail_reason,
            "snapshot": snap_d,
            "orderbook": ob_d,
            "ticker_cvd": cvd_d,
            "capital_dist": cap_d,
            "option_summary": opt_d,
        }

    def _fetch_live_feeds_cached(force_refresh: bool = False) -> tuple:
        now_f = time.time()
        c_lf = st.session_state.get(live_feed_cache_key)
        if (not force_refresh) and isinstance(c_lf, dict) and (now_f - float(c_lf.get("ts", 0.0))) < 15.0:
            return c_lf["df_5m"], c_lf["df_1m"], c_lf["macro_data"], c_lf["df_bench_5m"], c_lf.get("mm_intel", {"active": False})
        need_1m_fast = (st.session_state.get("dd_tf_mode", "5分足(1日全体)") == "1分足(直近90分ズーム)")
        with ThreadPoolExecutor(max_workers=4) as ex:
            f_live = ex.submit(_load_stock_live_only, fc, need_1m_fast)
            f_mac = ex.submit(_load_macro_data, is_jp)
            f_bnc = ex.submit(_load_benchmark_5m, is_jp)
            f_mm_fut = ex.submit(_fetch_mm_intel_parallel, fc)
            df_5m_r, df_1m_r = f_live.result()
            macro_r = f_mac.result()
            bench_r = f_bnc.result()
            mm_i = f_mm_fut.result()
        st.session_state[live_feed_cache_key] = {
            "ts": now_f,
            "df_5m": df_5m_r,
            "df_1m": df_1m_r,
            "macro_data": macro_r,
            "df_bench_5m": bench_r,
            "mm_intel": mm_i,
        }
        return df_5m_r, df_1m_r, macro_r, bench_r, mm_i

    def _compute_live_snapshot(is_patch_tick: bool = False) -> dict:
        wi_idx_k, wi_fx_k = f"dd_whatif_idx_{fc}", f"dd_whatif_fx_{fc}"
        wi_sig = f"{round(float(st.session_state.get(wi_idx_k, 0.0) or 0.0), 3)}:{round(float(st.session_state.get(wi_fx_k, 0.0) or 0.0), 3)}"
        anc_sig = str(bool(st.session_state.get("dd_anchor_locked_open", False)))
        ps_sig = str(st.session_state.get("dd_preset_sel", "📈 今の予測"))
        cm_sig = str(st.session_state.get("dd_chart_mode", "⚡ 両方重ね"))
        rev_sig = str(bool(st.session_state.get(f"dd_post_close_review_{fc}", False)))
        full_sig = f"{wi_sig}|{anc_sig}|{ps_sig}|{cm_sig}|{rev_sig}"
        now_snap_ts = time.time()

        if not is_patch_tick:
            c_sn = st.session_state.get(snap_cache_key)
            if isinstance(c_sn, dict) and (now_snap_ts - float(c_sn.get("ts", 0.0))) < 45.0 and c_sn.get("sig") == full_sig and isinstance(c_sn.get("snap"), dict):
                return c_sn["snap"]

        if is_patch_tick and (time.time() - float(st.session_state.get(news_ts_key, 0) or 0) >= 120):
            try:
                fresh_news = _fetch_global_intel(corp_name, short_code, fc)
                if isinstance(fresh_news, dict):
                    cached_st["news_res"] = fresh_news
                    st.session_state[static_cache_key] = cached_st
            except Exception:
                pass
            st.session_state[news_ts_key] = time.time()

        news_res_cur = cached_st["news_res"]
        df_5m, df_1m, macro_data, df_bench_5m, mm_intel_cur = _fetch_live_feeds_cached(force_refresh=is_patch_tick)

        last_1d_str = df_1d.index[-1].strftime("%Y-%m-%d") if hasattr(df_1d.index[-1], "strftime") else str(df_1d.index[-1])[:10]
        curr_px_1d = float(df_1d["Close"].iloc[-1])
        prev_px = float(df_1d["Close"].iloc[-2]) if (last_1d_str == market_today_str and len(df_1d) >= 2) else curr_px_1d

        curr_px_rt = curr_px_1d
        if df_5m is not None and not df_5m.empty:
            t5 = df_5m.copy(); t5["_d"] = _convert_5m_index_to_market_tz(t5, is_jp).strftime("%Y-%m-%d")
            s5 = t5[t5["_d"] == market_today_str]
            if not s5.empty and math.isfinite(float(s5["Close"].iloc[-1])) and float(s5["Close"].iloc[-1]) > 0:
                curr_px_rt = round(float(s5["Close"].iloc[-1]), 2)

        mm_snap_live = (mm_intel_cur.get("snapshot") or {}) if isinstance(mm_intel_cur, dict) else {}
        rt_mm_px = float(mm_snap_live.get("last_price") or 0.0)
        is_mkt_open_chk = (mkt_phase["phase"] == "INTRADAY")
        if rt_mm_px > 0 and math.isfinite(rt_mm_px) and is_mkt_open_chk:
            curr_px_rt = round(rt_mm_px, 2)
            if df_5m is not None and not df_5m.empty:
                t5_m = df_5m.copy()
                t5_m["_d"] = _convert_5m_index_to_market_tz(t5_m, is_jp).strftime("%Y-%m-%d")
                if market_today_str in t5_m["_d"].values:
                    last_row_idx = t5_m.index[t5_m["_d"] == market_today_str][-1]
                    df_5m = df_5m.copy()
                    df_5m.loc[last_row_idx, "Close"] = rt_mm_px
                    if "High" in df_5m.columns:
                        df_5m.loc[last_row_idx, "High"] = max(float(df_5m.loc[last_row_idx, "High"]), rt_mm_px)
                    if "Low" in df_5m.columns:
                        df_5m.loc[last_row_idx, "Low"] = min(float(df_5m.loc[last_row_idx, "Low"]), rt_mm_px)

        macro_sens = cached_st.get("macro_sens") if (is_patch_tick and isinstance(cached_st.get("macro_sens"), list)) else _compute_macro_sens(df_1d_closed["Close"], macro_data)
        vp = cached_st.get("vp") if (is_patch_tick and isinstance(cached_st.get("vp"), dict)) else _compute_vp(df_1d_closed, curr_px_rt, is_jp)
        if not is_patch_tick:
            cached_st["macro_sens"] = macro_sens
            cached_st["vp"] = vp

        db_c = st.session_state.get(db_cache_key) if is_patch_tick else None
        c_stock_hist = db_c.get("stock_hist") if isinstance(db_c, dict) else None
        c_verify_idx = db_c.get("verify_idx") if isinstance(db_c, dict) else None
        c_weights = db_c.get("weights") if isinstance(db_c, dict) else None
        c_hist_base = st.session_state.get(hist_base_cache_key) if is_patch_tick else None
        sess_view_mode = "TODAY_REVIEW" if (mkt_phase["phase"] == "POST_CLOSE" and bool(st.session_state.get(f"dd_post_close_review_{fc}", False))) else "AUTO"

        traj = _build_dual_5m_trajectory(
            fc, curr_px_rt, prev_px, df_1d_closed, df_5m, macro_sens, macro_data, news_res_cur, whale_anom,
            dow_stats[next_wd]["avg"], vp, is_jp, mkt_regime, active_lab, df_bench_5m, lab_mods,
            is_patch_tick=is_patch_tick, cached_stock_hist=c_stock_hist, cached_verify_idx=c_verify_idx,
            cached_weights=c_weights, cached_hist_base=c_hist_base, mm_intel=mm_intel_cur, session_view_mode=sess_view_mode,
        )
        if not is_patch_tick:
            st.session_state[db_cache_key] = {"stock_hist": traj.get("_raw_stock_hist"), "verify_idx": traj.get("_raw_verify_idx"), "weights": traj.get("_raw_weights")}
            if isinstance(traj.get("_hist_base"), dict):
                st.session_state[hist_base_cache_key] = traj.get("_hist_base")

        curr_px = rt_mm_px if (rt_mm_px > 0 and math.isfinite(rt_mm_px) and is_mkt_open_chk) else (float(traj["actual"][traj["last_act_idx"]]) if (traj["has_actual"] and traj["last_act_idx"] >= 0 and traj["actual"][traj["last_act_idx"]] and math.isfinite(float(traj["actual"][traj["last_act_idx"]]))) else curr_px_rt)
        round_level = _compute_round_number_level(curr_px, is_jp)
        ref_levels = _compute_pro_ref_levels(df_1d, df_5m, is_jp, market_today_str)
        mtf_res = _compute_mtf_alignment(df_1m, df_5m, df_1d_closed, is_jp)
        vp28 = cached_st.get("vp28") if (is_patch_tick and isinstance(cached_st.get("vp28"), dict)) else _compute_hires_vp_28(df_1d_closed, curr_px, is_jp)
        lvn_zones = cached_st.get("lvn_zones") if (is_patch_tick and isinstance(cached_st.get("lvn_zones"), list)) else (vp28.get("lvn_zones", []) if isinstance(vp28, dict) and vp28.get("valid") else [])
        if not is_patch_tick:
            cached_st["vp28"] = vp28
            cached_st["lvn_zones"] = lvn_zones
        canary_res = _detect_lead_lag_canary(df_5m, df_bench_5m, is_jp, market_today_str, traj.get("bench_beta_5m", 1.0))

        chg_pct = ((curr_px - prev_px) / max(prev_px, 1e-4)) * 100.0
        exp_reg = traj.get("expansion_regime") or {"active": False, "dir": "NONE", "reasons": [], "label": "通常レジーム"}
        exp_active, exp_dir = bool(exp_reg.get("active")), exp_reg.get("dir", "NONE")

        presets, modes = ["📈 今の予測", "🔍 朝の答え合わせ", "🏦 大口・節目"], ["🔴 ライブ修正", "🔒 朝ロック検証", "⚡ 両方重ね"]
        sel_p_now = st.session_state.get("dd_preset_sel", "📈 今の予測")
        cur_cm = modes[2 if sel_p_now == "📈 今の予測" else (1 if sel_p_now == "🔍 朝の答え合わせ" else 0)] if st.session_state.get("dd_last_preset") != sel_p_now else st.session_state.get("dd_chart_mode", "⚡ 両方重ね")
        use_live_basis = bool(traj["has_actual"] and (not traj.get("is_review_closed")) and cur_cm in ("🔴 ライブ修正", "⚡ 両方重ね"))

        wi_idx_key, wi_fx_key = wi_idx_k, wi_fx_k
        f_map = traj["factors"]
        mkt_beta_eff, fx_beta_eff = float(f_map.get("mkt_beta", 0.5)), float(f_map.get("fx_beta", 0.0))
        shock_ext_pct = round(float(st.session_state.get(wi_idx_key, 0.0)) * mkt_beta_eff + (float(st.session_state.get(wi_fx_key, 0.0)) / max(float(macro_data.get("USDJPY", {}).get("last", 150.0) or 150.0), 1.0) * 100.0) * fx_beta_eff, 3)
        shock_mult = 1.0 + (shock_ext_pct / 100.0)
        n_sl_tot = len(traj["slots"])
        la_idx = int(traj.get("anchor_idx", traj["last_act_idx"]))

        def _scale_live(arr):
            if not traj["has_actual"] or la_idx < 0: return [round(v * shock_mult, 2) if v is not None else None for v in arr]
            den = max(n_sl_tot - 1 - la_idx, 1)
            return [None if v is None else (round(float(v), 2) if i <= la_idx else round(float(v) * (1.0 + (shock_ext_pct / 100.0) * ((i - la_idx) / den)), 2)) for i, v in enumerate(arr)]

        anchor_toggle_on = bool(st.session_state.get("dd_anchor_locked_open", False))
        open_anchor_info = {"applied": False, "gap_err_pct": 0.0, "scale": 1.0}
        disp_locked_p50, disp_locked_p85, disp_locked_p15, disp_locked_bdiff, disp_locked_p32, disp_locked_bdiff_in = (list(traj[k]) for k in ("locked_p50", "locked_p85", "locked_p15", "locked_bdiff", "locked_p32", "locked_bdiff_in"))

        if traj["has_actual"] and traj["is_locked"]:
            act_indices = [i for i, v in enumerate(traj["actual"]) if v is not None]
            if act_indices:
                first_act_idx = act_indices[0]
                base_lk = float(traj["locked_p50"][first_act_idx] or 0.0)
                base_act = float(traj["actual"][first_act_idx] or 0.0)
                if base_lk > 0 and base_act > 0:
                    open_gap_err_pct = round((base_act - base_lk) / base_lk * 100.0, 2)
                    anchor_scale = base_act / base_lk
                    if anchor_toggle_on:
                        open_anchor_info = {"applied": True, "gap_err_pct": open_gap_err_pct, "scale": anchor_scale}
                        disp_locked_p50 = [round(float(v) * anchor_scale, 2) if v is not None else None for v in disp_locked_p50]
                        disp_locked_p85 = [round(float(v) * anchor_scale, 2) if v is not None else None for v in disp_locked_p85]
                        disp_locked_p15 = [round(float(v) * anchor_scale, 2) if v is not None else None for v in disp_locked_p15]
                        disp_locked_p32 = [round(float(v) * anchor_scale, 2) if v is not None else None for v in disp_locked_p32]
                        disp_locked_bdiff = [round(float(hi) - float(lo), 2) if (hi is not None and lo is not None) else None for hi, lo in zip(disp_locked_p85, disp_locked_p15)]
                        disp_locked_bdiff_in = [round(float(d) * anchor_scale, 2) if d is not None else None for d in disp_locked_bdiff_in]

        disp_live_p50, disp_live_p85, disp_live_p15, disp_live_bdiff, disp_live_p32, disp_live_bdiff_in = (_scale_live(traj[k]) for k in ("live_p50", "live_p85", "live_p15", "live_bdiff", "live_p32", "live_bdiff_in"))

        pfx_b = "live_" if use_live_basis else "locked_"
        sm_eff = shock_mult if (use_live_basis or not traj["has_actual"]) else 1.0
        active_close_px = round(traj[f"{pfx_b}close_px"] * sm_eff, 2)
        active_close_chg = round((active_close_px - traj["anchor_base_close"]) / max(traj["anchor_base_close"], 1e-4) * 100.0, 2)
        active_bull_trig, active_bull_tgt, active_bear_trig, active_bear_tgt = (round(traj[f"{pfx_b}{k}"] * sm_eff, 2) for k in ("bull_trig", "bull_target", "bear_trig", "bear_target"))
        active_dip_time, active_dip_px, active_peak_time, active_peak_px = traj[f"{pfx_b}dip_time"], round(traj[f"{pfx_b}dip_px"] * sm_eff, 2), traj[f"{pfx_b}peak_time"], round(traj[f"{pfx_b}peak_px"] * sm_eff, 2)
        active_open_gap_pct = round(traj["est_open_gap_pct"] + (shock_ext_pct if not traj["has_actual"] else 0.0), 2)
        active_open_px = round(traj["anchor_base_close"] * (1.0 + active_open_gap_pct / 100.0), 2)
        active_rem_drift = traj["rem_drift_pct"] + (shock_ext_pct / 100.0) * 0.65

        s3c = traj["short_3way_ctx"]
        short_3way = _compute_short_horizon_3way(
            traj["has_actual"] and (not traj.get("is_review_closed")), la_idx, n_sl_tot, s3c["anchor_px"], s3c["cur_vwap"],
            s3c["mom_30m"], traj["rvol"], traj["cvd_div"], traj["gap_open15"], s3c["bench_live_alpha_adj"],
            s3c["knn_rel_moves"], s3c["slot_means"], s3c["slot_inc_stds"], s3c["vboost"], s3c["hvn_wall_px"],
            s3c["ob_sup_px"], vp, shock_ext_pct, 6, traj.get("ml_3way_model"), s3c.get("cum_cvd_now", 0.0),
            s3c.get("cum_vol_now", 0.0), s3c.get("lab_dir_score", 0.0), s3c.get("lab_rs30"), exp_dir,
            unified_meta=traj.get("unified_meta"), stale_trading=bool(traj.get("stale_trading", False)),
        )
        cur_vwap_now = traj["vwap"][la_idx] if (traj["has_actual"] and 0 <= la_idx < len(traj["vwap"])) else None

        # _run_vectorized_mc_sim は fusion の TP/SL を先に確定させてから 1回だけ実行（重複削減）
        pre_scen = _compute_bayesian_scenario_probs(traj["has_actual"], curr_px, traj["anchor_base_close"], active_open_gap_pct, active_close_chg, active_bull_trig, active_bull_tgt, active_bear_trig, active_bear_tgt, traj["rem_sigma_pct"], active_rem_drift, traj["rvol"], traj["cvd_div"], traj["gap_open15"], cur_vwap_now, shock_ext_pct, exp_dir, mc_res=None)
        fusion = _compute_lab_dd_fusion(active_lab, traj, short_3way, pre_scen, curr_px, is_jp, active_dip_px, active_dip_time, active_peak_px, active_peak_time, active_bull_tgt, active_bear_tgt, active_bull_trig, active_bear_trig, active_close_chg, exp_reg, traj["cvd_div"])

        if fusion.get("has_lab"):
            ev_is_long = fusion["is_long"]
            ev_tp_ref = fusion["fusion_tp_px"]
            ev_sl_ref = fusion["fusion_sl_px"]
        else:
            ev_is_long = ((_extract_lab_side(active_lab) != "SHORT") if active_lab else True)
            ev_tp_ref = (float(active_lab.get("tp", active_lab.get("raw_tp", 0.0)) or 0.0) if active_lab else 0.0)
            ev_sl_ref = (float(active_lab.get("sl", active_lab.get("raw_sl", 0.0)) or 0.0) if active_lab else 0.0)
            if ev_tp_ref <= 0: ev_tp_ref = active_bull_tgt if ev_is_long else active_bear_tgt
            if ev_sl_ref <= 0: ev_sl_ref = active_bear_trig if ev_is_long else active_bull_trig

        mc_ctx = traj.get("mc_ctx") or {}
        raw_sd_rem = mc_ctx.get("step_drifts_rem") or []
        n_rem_mc = len(raw_sd_rem)
        shock_step = ((shock_ext_pct / 100.0) * 0.65 / max(n_rem_mc, 1)) if n_rem_mc > 0 else 0.0
        adj_sd_rem = [float(d) + shock_step for d in raw_sd_rem]
        mc_res = _run_vectorized_mc_sim(
            curr_px, ev_tp_ref, ev_sl_ref, active_bull_trig, active_bear_trig, ev_is_long,
            mc_ctx.get("slot_inc_stds_rem") or [], adj_sd_rem,
            float(mc_ctx.get("vboost", 1.0)), float(mc_ctx.get("hvn_wall_px", 0.0)), float(mc_ctx.get("ob_sup_px", 0.0)),
            vp, exp_dir, n_paths=500, seed=42,
        )
        scen_probs = _compute_bayesian_scenario_probs(traj["has_actual"], curr_px, traj["anchor_base_close"], active_open_gap_pct, active_close_chg, active_bull_trig, active_bull_tgt, active_bear_trig, active_bear_tgt, traj["rem_sigma_pct"], active_rem_drift, traj["rvol"], traj["cvd_div"], traj["gap_open15"], cur_vwap_now, shock_ext_pct, exp_dir, mc_res=mc_res)
        ev_pulse = _compute_ev_pulse_metrics(curr_px, ev_tp_ref, ev_sl_ref, ev_is_long, traj["rem_sigma_pct"], active_rem_drift, traj["rem_frac_now"], traj["has_actual"], mc_res=mc_res)
        z1_pay = _build_1m_zoom_payload(df_1m, is_jp, market_today_str, exp_dir, f_map.get("hvn_wall_px", 0.0), f_map.get("ob_sup_px", 0.0), vp)

        snap_built = {
            "df_5m": df_5m, "df_1m": df_1m, "macro_data": macro_data, "macro_sens": macro_sens, "vp": vp, "vp28": vp28, "lvn_zones": lvn_zones,
            "news_res": news_res_cur, "mm_intel": mm_intel_cur,
            "traj": traj, "curr_px": curr_px, "prev_px": prev_px, "chg_pct": chg_pct, "round_level": round_level, "ref_levels": ref_levels,
            "mtf_res": mtf_res, "canary_res": canary_res, "exp_reg": exp_reg, "exp_active": exp_active, "exp_dir": exp_dir,
            "presets": presets, "modes": modes, "cur_cm": cur_cm, "use_live_basis": use_live_basis, "open_anchor_info": open_anchor_info,
            "wi_idx_key": wi_idx_key, "wi_fx_key": wi_fx_key, "f_map": f_map, "mkt_beta_eff": mkt_beta_eff, "fx_beta_eff": fx_beta_eff,
            "shock_ext_pct": shock_ext_pct, "shock_mult": shock_mult, "n_sl_tot": n_sl_tot, "la_idx": la_idx,
            "active_close_px": active_close_px, "active_close_chg": active_close_chg,
            "active_bull_trig": active_bull_trig, "active_bull_tgt": active_bull_tgt, "active_bear_trig": active_bear_trig, "active_bear_tgt": active_bear_tgt,
            "active_dip_time": active_dip_time, "active_dip_px": active_dip_px, "active_peak_time": active_peak_time, "active_peak_px": active_peak_px,
            "active_open_gap_pct": active_open_gap_pct, "active_open_px": active_open_px, "active_rem_drift": active_rem_drift,
            "disp_locked_p50": disp_locked_p50, "disp_locked_p85": disp_locked_p85, "disp_locked_p15": disp_locked_p15, "disp_locked_bdiff": disp_locked_bdiff, "disp_locked_p32": disp_locked_p32, "disp_locked_bdiff_in": disp_locked_bdiff_in,
            "disp_live_p50": disp_live_p50, "disp_live_p85": disp_live_p85, "disp_live_p15": disp_live_p15, "disp_live_bdiff": disp_live_bdiff, "disp_live_p32": disp_live_p32, "disp_live_bdiff_in": disp_live_bdiff_in,
            "short_3way": short_3way, "cur_vwap_now": cur_vwap_now, "scen_probs": scen_probs, "fusion": fusion,
            "ev_is_long": ev_is_long, "ev_tp_ref": ev_tp_ref, "ev_sl_ref": ev_sl_ref, "ev_pulse": ev_pulse, "z1_pay": z1_pay,
        }
        st.session_state[snap_cache_key] = {"ts": now_snap_ts, "sig": full_sig, "snap": snap_built}
        return snap_built

    def _build_3way_branch_styles(p_up: int, p_fl: int, p_dn: int) -> tuple:
        probs_3 = [int(p_up), int(p_fl), int(p_dn)]
        top_i = int(np.argmax(probs_3))
        specs = [
            ("上昇分岐", "#10b981", "#6ee7b7", "dashed", f"▲ {p_up}%", 0),
            ("横ばい分岐", "#94a3b8", "#cbd5e1", "dotted", f"▶ {p_fl}%", 1),
            ("下落分岐", "#ef4444", "#fca5a5", "dashed", f"▼ {p_dn}%", 2),
        ]
        out = []
        for nm, col, lcol, ltype, fmt, idx in specs:
            is_top = (idx == top_i)
            ls = {"color": col, "width": 2.0 if is_top else 1.2, "type": ltype, "opacity": 1.0 if is_top else 0.35}
            el = {
                "show": True,
                "distance": 4,
                "formatter": fmt,
                "color": lcol if is_top else "rgba(148,163,184,0.68)",
                "fontSize": 9.8 if is_top else 8.4,
                "fontWeight": "bold" if is_top else "normal",
                "fontFamily": "JetBrains Mono",
                "backgroundColor": "rgba(5,8,17,0.86)" if is_top else "transparent",
                "padding": [1, 4] if is_top else [0, 1],
                "borderRadius": 3,
            }
            out.append((nm, col, ls, el, 11 if is_top else 9))
        return tuple(out)

    def _render_moomoo_compact_exec_bar(mm_i: dict):
        if not isinstance(mm_i, dict) or not mm_i.get("active"):
            return
        ob_d = mm_i.get("orderbook") if isinstance(mm_i.get("orderbook"), dict) else {}
        cap_d = mm_i.get("capital_dist") if isinstance(mm_i.get("capital_dist"), dict) else {}
        if not ob_d and not cap_d:
            return
        parts = ['<span style="color:#fde047;font-weight:900;">🐂 moomoo実弾</span>']
        if ob_d:
            obi_v = float(ob_d.get("obi", 0.0))
            b_sh = float(np.clip(ob_d.get("bid_share_pct", 50.0), 0.0, 100.0))
            obi_c = "#10b981" if obi_v >= 0.1 else ("#ef4444" if obi_v <= -0.1 else "#38bdf8")
            parts.append(f'<span>板OBI: <b style="color:{obi_c};">{obi_v:+.2f}</b> (買{b_sh:.0f}%)</span>')
        if cap_d:
            inst_n = float(cap_d.get("inst_net", 0.0))
            av = abs(inst_n)
            sgn_s = "+" if inst_n >= 0 else "-"
            if is_jp:
                f_s = f"{sgn_s}{av/1e8:.2f}億" if av >= 1e8 else (f"{sgn_s}{av/1e4:.1f}万" if av >= 1e4 else f"{sgn_s}{int(round(av))}")
            else:
                f_s = f"{sgn_s}${av/1e6:.2f}M" if av >= 1e6 else (f"{sgn_s}${av/1e3:.1f}K" if av >= 1e3 else f"{sgn_s}${av:,.0f}")
            ic = "#10b981" if inst_n >= 0 else "#ef4444"
            parts.append(f'<span>大口純流: <b style="color:{ic};">{f_s}</b></span>')
        st.markdown(
            f'<div style="background:#0b1120;border:1px solid rgba(245,158,11,0.32);border-radius:6px;padding:4px 8px;margin-bottom:5px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;font-family:\'JetBrains Mono\',monospace;font-size:9.6px;color:#cbd5e1;">'
            f'{" ｜ ".join(parts)}</div>',
            unsafe_allow_html=True,
        )

    def _render_moomoo_radar_panels(mm_i: dict, cur_p: float):
        if not isinstance(mm_i, dict) or not mm_i.get("active"):
            return
        ob_d = mm_i.get("orderbook") if isinstance(mm_i.get("orderbook"), dict) else {}
        cap_d = mm_i.get("capital_dist") if isinstance(mm_i.get("capital_dist"), dict) else {}
        cvd_d = mm_i.get("ticker_cvd") if isinstance(mm_i.get("ticker_cvd"), dict) else {}
        opt_d = mm_i.get("option_summary") if isinstance(mm_i.get("option_summary"), dict) else {}

        if ob_d:
            obi_v = float(ob_d.get("obi", 0.0))
            b_sh = float(np.clip(ob_d.get("bid_share_pct", 50.0), 0.0, 100.0))
            a_sh = round(100.0 - b_sh, 1)
            sp_abs = float(ob_d.get("spread_abs", 0.0))
            sp_pct = float(ob_d.get("spread_pct", 0.0))
            w_ask = float(ob_d.get("wall_ask_px") or 0.0)
            w_bid = float(ob_d.get("wall_bid_px") or 0.0)
            obi_col = "#10b981" if obi_v >= 0.1 else ("#ef4444" if obi_v <= -0.1 else "#38bdf8")
            st.markdown(
                f'<div class="dd-ob-bar">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;">'
                f'<span style="font-size:10px;font-weight:900;color:#7dd3fc;">🐂 moomoo リアルタイム板 (Lv2 OBI＆最厚壁)</span>'
                f'<span style="font-family:JetBrains Mono,monospace;font-size:9.8px;font-weight:800;color:{obi_col};">OBI {obi_v:+.3f} (買{b_sh:.0f}% / 売{a_sh:.0f}%)</span>'
                f'</div>'
                f'<div class="dd-ob-meter"><div style="width:{b_sh:.1f}%;background:#10b981;"></div><div style="width:{a_sh:.1f}%;background:#ef4444;"></div></div>'
                f'<div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;font-family:JetBrains Mono,monospace;font-size:9.3px;color:#cbd5e1;">'
                f'<span>スプレッド: <b>{_fmt_cur(sp_abs, is_jp)} ({sp_pct:.3f}%)</b></span>'
                f'<span>最厚売り壁: <b style="color:#fca5a5;">{_fmt_cur(w_ask, is_jp) if w_ask > 0 else "-"}</b></span>'
                f'<span>最厚買い支: <b style="color:#6ee7b7;">{_fmt_cur(w_bid, is_jp) if w_bid > 0 else "-"}</b></span>'
                f'</div></div>',
                unsafe_allow_html=True,
            )

        if cap_d or cvd_d:
            def _fmt_flow(v_f):
                av = abs(float(v_f or 0.0))
                sgn_s = "+" if float(v_f or 0.0) >= 0 else "-"
                if is_jp:
                    if av >= 1e8: return f"{sgn_s}{av/1e8:.2f}億円"
                    if av >= 1e4: return f"{sgn_s}{av/1e4:.1f}万円"
                    return f"{sgn_s}{int(round(av)):,}円"
                else:
                    if av >= 1e6: return f"{sgn_s}${av/1e6:.2f}M"
                    if av >= 1e3: return f"{sgn_s}${av/1e3:.1f}K"
                    return f"{sgn_s}${av:,.0f}"
            def _fmt_shares_signed(v_s):
                av = abs(float(v_s or 0.0))
                sgn_s = "+" if float(v_s or 0.0) >= 0 else "-"
                if is_jp:
                    if av >= 1e4: return f"{sgn_s}{av/1e4:.1f}万株"
                    return f"{sgn_s}{int(round(av)):,}株"
                else:
                    if av >= 1e6: return f"{sgn_s}{av/1e6:.2f}M株"
                    if av >= 1e4: return f"{sgn_s}{av/1e4:.1f}万株"
                    return f"{sgn_s}{int(round(av)):,}株"
            sup_n = float(cap_d.get("super_net", 0.0)) if cap_d else 0.0
            big_n = float(cap_d.get("big_net", 0.0)) if cap_d else 0.0
            mid_n = float(cap_d.get("mid_net", 0.0)) if cap_d else 0.0
            sml_n = float(cap_d.get("small_net", 0.0)) if cap_d else 0.0
            cvd_txt = f"{_fmt_shares_signed(cvd_d.get('real_cvd', 0.0))}" if cvd_d else "-"
            buy_r_txt = f"{float(cvd_d.get('buy_ratio_pct', 50.0)):.1f}%" if cvd_d else "-"
            w_pr_cnt = int(cvd_d.get("whale_prints", 0)) if cvd_d else 0
            st.markdown(
                f'<div class="dd-cf-box">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;">'
                f'<span style="font-size:10px;font-weight:900;color:#6ee7b7;">💰 moomoo 特大口・大口資金フロー＆リアルCVD</span>'
                f'<span style="font-family:JetBrains Mono,monospace;font-size:9.5px;color:#38bdf8;">買成行比 <b>{buy_r_txt}</b> ｜ リアルCVD <b>{cvd_txt}</b> ｜ 大口成行 <b>{w_pr_cnt}件</b></span>'
                f'</div>'
                f'<div class="dd-cf-grid">'
                f'<div class="dd-cf-cell"><div class="dd-metric-lbl">特大口純流入</div><div style="font-family:JetBrains Mono,monospace;font-size:10.5px;font-weight:800;color:{"#10b981" if sup_n>=0 else "#ef4444"};">{_fmt_flow(sup_n)}</div></div>'
                f'<div class="dd-cf-cell"><div class="dd-metric-lbl">大口純流入</div><div style="font-family:JetBrains Mono,monospace;font-size:10.5px;font-weight:800;color:{"#10b981" if big_n>=0 else "#ef4444"};">{_fmt_flow(big_n)}</div></div>'
                f'<div class="dd-cf-cell"><div class="dd-metric-lbl">中口純流入</div><div style="font-family:JetBrains Mono,monospace;font-size:10.5px;font-weight:800;color:{"#10b981" if mid_n>=0 else "#ef4444"};">{_fmt_flow(mid_n)}</div></div>'
                f'<div class="dd-cf-cell"><div class="dd-metric-lbl">小口純流入</div><div style="font-family:JetBrains Mono,monospace;font-size:10.5px;font-weight:800;color:{"#10b981" if sml_n>=0 else "#ef4444"};">{_fmt_flow(sml_n)}</div></div>'
                f'</div></div>',
                unsafe_allow_html=True,
            )

        if (not is_jp) and opt_d:
            mp_px = float(opt_d.get("max_pain_px") or 0.0)
            mp_diff = f"{((mp_px - cur_p) / max(cur_p, 1e-4) * 100.0):+.2f}%" if (mp_px > 0 and cur_p > 0) else "-"
            pcr_v_s = f"{float(opt_d['pcr_vol']):.2f}" if opt_d.get("pcr_vol") is not None else "-"
            pcr_oi_s = f"{float(opt_d['pcr_oi']):.2f}" if opt_d.get("pcr_oi") is not None else "-"
            iv_lbl = "ATM 平均 IV" if opt_d.get("atm_iv_is_atm", False) else "IV平均(参考)"
            st.markdown(
                f'<div class="dd-opt-box">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;">'
                f'<span style="font-size:10px;font-weight:900;color:#e879f9;">🎯 米国株オプション需給 (満期: {html.escape(str(opt_d.get("expiration","-")))})</span>'
                f'<span style="font-family:JetBrains Mono,monospace;font-size:9.3px;color:#cbd5e1;">{iv_lbl} <b>{float(opt_d.get("atm_iv",0.0)):.1f}%</b></span>'
                f'</div>'
                f'<div class="dd-opt-grid">'
                f'<div class="dd-opt-cell"><div class="dd-metric-lbl">PCR (出来高 / 建玉)</div><div style="font-family:JetBrains Mono,monospace;font-size:10.8px;font-weight:800;color:#fde047;">{pcr_v_s} / {pcr_oi_s}</div></div>'
                f'<div class="dd-opt-cell"><div class="dd-metric-lbl">{iv_lbl}</div><div style="font-family:JetBrains Mono,monospace;font-size:10.8px;font-weight:800;color:#c084fc;">{float(opt_d.get("atm_iv",0.0)):.1f}%</div></div>'
                f'<div class="dd-opt-cell"><div class="dd-metric-lbl">マックスペイン</div><div style="font-family:JetBrains Mono,monospace;font-size:10.8px;font-weight:800;color:#38bdf8;">{_fmt_cur(mp_px, False) if mp_px > 0 else "-"} ({mp_diff})</div></div>'
                f'</div></div>',
                unsafe_allow_html=True,
            )

    def _render_full_ui(snap: dict):
        macro_data, macro_sens, vp, vp28, lvn_zones = snap["macro_data"], snap["macro_sens"], snap["vp"], snap["vp28"], snap["lvn_zones"]
        news_res = snap.get("news_res") or cached_st["news_res"]
        mm_intel_s = snap.get("mm_intel") if isinstance(snap.get("mm_intel"), dict) else {}
        traj, curr_px, prev_px, chg_pct = snap["traj"], snap["curr_px"], snap["prev_px"], snap["chg_pct"]
        round_level, ref_levels, mtf_res, canary_res = snap["round_level"], snap["ref_levels"], snap["mtf_res"], snap["canary_res"]
        exp_reg, exp_active, exp_dir = snap["exp_reg"], snap["exp_active"], snap["exp_dir"]
        presets, modes, cur_cm, use_live_basis = snap["presets"], snap["modes"], snap["cur_cm"], snap["use_live_basis"]
        open_anchor_info = snap["open_anchor_info"]
        wi_idx_key, wi_fx_key, f_map = snap["wi_idx_key"], snap["wi_fx_key"], snap["f_map"]
        mkt_beta_eff, fx_beta_eff, shock_ext_pct, shock_mult = snap["mkt_beta_eff"], snap["fx_beta_eff"], snap["shock_ext_pct"], snap["shock_mult"]
        n_sl_tot, la_idx = snap["n_sl_tot"], snap["la_idx"]
        active_close_px, active_close_chg = snap["active_close_px"], snap["active_close_chg"]
        active_bull_trig, active_bull_tgt, active_bear_trig, active_bear_tgt = snap["active_bull_trig"], snap["active_bull_tgt"], snap["active_bear_trig"], snap["active_bear_tgt"]
        active_dip_time, active_dip_px, active_peak_time, active_peak_px = snap["active_dip_time"], snap["active_dip_px"], snap["active_peak_time"], snap["active_peak_px"]
        active_open_gap_pct, active_open_px, active_rem_drift = snap["active_open_gap_pct"], snap["active_open_px"], snap["active_rem_drift"]
        disp_locked_p50, disp_locked_p85, disp_locked_p15, disp_locked_bdiff, disp_locked_p32, disp_locked_bdiff_in = snap["disp_locked_p50"], snap["disp_locked_p85"], snap["disp_locked_p15"], snap["disp_locked_bdiff"], snap["disp_locked_p32"], snap["disp_locked_bdiff_in"]
        disp_live_p50, disp_live_p85, disp_live_p15, disp_live_bdiff, disp_live_p32, disp_live_bdiff_in = snap["disp_live_p50"], snap["disp_live_p85"], snap["disp_live_p15"], snap["disp_live_bdiff"], snap["disp_live_p32"], snap["disp_live_bdiff_in"]
        short_3way, cur_vwap_now, scen_probs, fusion = snap["short_3way"], snap["cur_vwap_now"], snap["scen_probs"], snap["fusion"]
        ev_is_long, ev_tp_ref, ev_sl_ref, ev_pulse, z1_pay = snap["ev_is_long"], snap["ev_tp_ref"], snap["ev_sl_ref"], snap["ev_pulse"], snap["z1_pay"]

        mm_mkt_st = _dd_fetch_moomoo_market_state()
        if mm_mkt_st:
            ws_inline_badge = f'<span style="color:#fde047;font-weight:800;">🐂 US:{html.escape(mm_mkt_st.get("US","-"))} / JP:{html.escape(mm_mkt_st.get("JP","-"))}</span>'
        else:
            ws_inline_badge = f'<span style="color:#38bdf8;font-weight:800;">● WS READY</span>&nbsp;<span style="color:#64748b;">({html.escape(fc)})</span>' if ws_active_us else ""
        _render_live_clock(sync_interval=15, active=(auto_sync and mkt_phase["phase"] == "INTRADAY"), ws_badge_html=ws_inline_badge)

        if macro_data:
            chips = "".join(f'<div class="dd-macro-chip"><span style="color:#64748b;">{macro_data[k]["label"]}{"⚡" if macro_data[k].get("is_rt") else ""}</span><span id="dd-mac-{k}" style="color:{"#10b981" if macro_data[k]["diff_pct"]>=0 else "#ef4444"};font-weight:700;">{macro_data[k]["diff_pct"]:+.2f}%</span></div>' for k in ["SOX", "SP500", "NQ_FUT", "ES_FUT", "NK_FUT", "USDJPY", "US10Y", "OIL", "VIX"] if k in macro_data)
            st.markdown(f'<div class="dd-macro-strip">{chips}</div>', unsafe_allow_html=True)

        chg_col = "#10b981" if chg_pct >= 0 else "#ef4444"
        def _led_pill(col: str, txt: str) -> str:
            return f'<span class="dd-st-pill"><span class="dd-led-dot" style="background:{col};"></span>{txt}</span>'

        status_pills, alert_blocks = [], []

        if mkt_phase["phase"] == "POST_CLOSE":
            status_pills.append(_led_pill("#38bdf8", "振り返り表示" if traj.get("is_review_closed") else f"翌営業日予測 ({traj['target_date']})"))
        if traj.get("stale_trading"):
            status_pills.append(_led_pill("#ef4444", f"値付かず・約定停滞({traj.get('last_act_hm','-')})"))
        u_meta_s = traj.get("unified_meta") if isinstance(traj.get("unified_meta"), dict) else {}
        if u_meta_s.get("active"):
            status_pills.append(_led_pill(u_meta_s.get("color", "#38bdf8"), f"⚡ {u_meta_s.get('label','統合')} (wLAB {int(round(float(u_meta_s.get('w_lab',0.0))*100))}%)"))

        if mm_intel_s.get("active"):
            mod_tags = []
            if mm_intel_s.get("snapshot"): mod_tags.append("Snap")
            if mm_intel_s.get("orderbook"): mod_tags.append("板")
            if mm_intel_s.get("capital_dist") or mm_intel_s.get("ticker_cvd"): mod_tags.append("大口")
            if mm_intel_s.get("option_summary"): mod_tags.append("Opt")
            status_pills.append(_led_pill("#10b981", f'🐂 moomoo LIVE ({"/".join(mod_tags) or "OK"})'))
        elif mm_intel_s.get("reason"):
            status_pills.append(_led_pill("#94a3b8", f'🐂 moomoo未取得: {html.escape(str(mm_intel_s["reason"])[:36])}'))

        if fusion.get("has_lab"):
            status_pills.append(_led_pill(fusion["sync_col"], f'統合期待度 {fusion["fusion_score"]:.1f}% ({fusion["side"]})'))
        if canary_res.get("active"):
            status_pills.append(_led_pill(canary_res["color"], f'{html.escape(canary_res["label"])} ({canary_res["lag_gap"]:+.2f}%)'))
            alert_blocks.append(f'<div class="{"dd-quant-box" if canary_res["dir"]=="BULL_LAG" else "dd-warn-box"}"><b>{html.escape(canary_res["label"])}</b><br>{html.escape(canary_res["detail"])}</div>')
        if exp_active:
            is_u = exp_dir == "UP"
            status_pills.append(_led_pill("#10b981" if is_u else "#ef4444", f'{"急騰" if is_u else "急落"}ブレイク稼働中'))
            alert_blocks.append(f'<div class="{"dd-quant-box" if is_u else "dd-warn-box"}"><b>{"急騰" if is_u else "急落"}ブレイクモード稼働中（朝想定を自動解除・トレンド追従へ切替）</b><br>{"<br>".join(f"・{html.escape(r)}" for r in exp_reg["reasons"])}</div>')
        if isinstance(cat_al := news_res.get("catalyst_alert"), dict) and cat_al.get("active"):
            cc = "#10b981" if cat_al["dir"] == "POS" else "#ef4444"
            status_pills.append(_led_pill(cc, f'速報材料: {html.escape(cat_al["kw"])}'))
            alert_blocks.append(f'<div class="{"dd-quant-box" if cat_al["dir"]=="POS" else "dd-warn-box"}"><b>60分以内・特大カタリスト速報検知（{cat_al["age_min"]}分前 / キーワード: {html.escape(cat_al["kw"])}）</b><br>{html.escape(cat_al["title"])}（ライブ軌道へ {cat_al["boost_drift_pct"]:+.2f}% 即時反映済）</div>')

        meta_a = traj["meta_audit"]
        meta_hit_s = f" ({meta_a['hit_rate']:.0f}%)" if meta_a["n"] >= 3 else ""
        status_pills.append(_led_pill(meta_a["color"], f'モデル信頼度: {html.escape(meta_a["rank"])}{meta_hit_s}'))
        alert_blocks.append(f'<div class="dd-quant-box"><b>Meta-Labeling モデル信頼度監査（ランク: {html.escape(meta_a["rank"])}）</b><br>{html.escape(meta_a["detail"])}</div>')

        ne_days, earn_badge = data_st.get("next_earnings_days"), ""
        if ne_days is not None:
            ec_b = "#ef4444" if ne_days <= 5 else "#f59e0b"
            earn_badge = f'<span class="pill-badge"><span class="dd-led-dot" style="background:{ec_b};"></span>決算あと{ne_days}日</span>'
            if ne_days <= 5:
                status_pills.append(_led_pill("#ef4444", f'決算あと{ne_days}日'))
                alert_blocks.append(f'<div class="dd-warn-box"><b>決算イベント接近（あと {ne_days}日）</b><br>決算またぎは通常の5分足軌道モデルが機能しないボラティリティ急変リスクがあります。ポジション縮小を推奨します。</div>')

        cvd_div, g15, inv_al = traj["cvd_div"], traj["gap_open15"], traj.get("invalidation_alert", {})
        if cvd_div["state"] in ("DISTRIBUTION", "ABSORPTION"):
            is_ab = cvd_div["state"] == "ABSORPTION"
            status_pills.append(_led_pill("#10b981" if is_ab else "#ef4444", "下ヒゲ買い支え乖離" if is_ab else "上ヒゲ売り圧力乖離"))
            alert_blocks.append(f'<div class="{"dd-quant-box" if is_ab else "dd-warn-box"}"><b>OHLCV疑似CVD {"強気" if is_ab else "弱気"}ダイバージェンス検知</b><br>{html.escape(cvd_div["detail"])}</div>')
        if g15["status"] in ("GAP_AND_GO_UP", "GAP_AND_FADE_UP", "GAP_AND_GO_DOWN", "GAP_AND_FADE_DOWN"):
            is_gp = g15["status"] in ("GAP_AND_GO_UP", "GAP_AND_FADE_UP")
            status_pills.append(_led_pill("#10b981" if is_gp else "#ef4444", html.escape(g15["label"])))
            alert_blocks.append(f'<div class="{"dd-quant-box" if is_gp else "dd-warn-box"}"><b>寄り後15分判定: {html.escape(g15["label"])}</b><br>{html.escape(g15["detail"])}</div>')
        if inv_al.get("triggered"):
            status_pills.append(_led_pill("#ef4444", f'破棄アラート({inv_al["severity"]})'))
            alert_blocks.append(f'<div class="dd-warn-box"><b>予測軌道・破棄アラート発火（重要度: {inv_al["severity"]}）</b><br>{"<br>".join(f"・{html.escape(r)}" for r in inv_al["reasons"])}</div>')

        lab_note = "単体検索モード（LAB未経由）"
        if active_lab:
            ls = _extract_lab_side(active_lab)
            ltp, lsl, tm = float(active_lab.get("tp", active_lab.get("raw_tp", 0.0)) or 0.0), float(active_lab.get("sl", active_lab.get("raw_sl", 0.0)) or 0.0), traj["lab_mods"]["lab_trust_mult"]
            aligned = (ls == "LONG" and active_close_chg >= 0) or (ls == "SHORT" and active_close_chg < 0)
            lab_note = f"LAB判定={ls} (期待度{active_lab.get('expect_pct',0)}% / 信頼度係数×{tm:.2f} / TP:{_fmt_cur(ltp, is_jp)} / SL:{_fmt_cur(lsl, is_jp)})"
            if aligned:
                status_pills.append(_led_pill("#10b981", f'LAB一致({ls} ×{tm:.2f})'))
                alert_blocks.append(f'<div class="dd-quant-box"><b>LAB × DEEP DIVE 方向性一致（{ls} 同期 / 信頼度係数 ×{tm:.2f}）</b><br>LAB上位足判定（期待度 {active_lab.get("expect_pct",0)}% / {html.escape(str(active_lab.get("exec_grade","")).split("（")[0])}）と5分足予測軌道（{active_close_chg:+.2f}%）が一致。TP: <b>{_fmt_cur(ltp, is_jp)}</b> / SL: <b>{_fmt_cur(lsl, is_jp)}</b></div>')
            else:
                status_pills.append(_led_pill("#f59e0b", f'LAB乖離({ls})'))
                alert_blocks.append(f'<div class="dd-sync-warn"><b>LAB × DEEP DIVE 方向性に乖離あり（慎重待機推奨）</b><br>LAB上位足判定は <b>{ls}</b>（期待度 {active_lab.get("expect_pct",0)}%）ですが、5分足短期軌道は <b>{active_close_chg:+.2f}%</b> と逆方向を示唆。</div>')

        if whale_anom["detected"]:
            wc = "#10b981" if whale_anom["dir"] == "BULL" else "#ef4444"
            status_pills.append(_led_pill(wc, f'大口{whale_anom["dir"]}({whale_anom["adj_pct"]:+.2f}%)'))
            alert_blocks.append(f'<div class="{"dd-quant-box" if whale_anom["dir"]=="BULL" else "dd-warn-box"}"><b>大口・インサイダー異変検知（予測軌道へ {whale_anom["adj_pct"]:+.2f}% 自動反映済）</b><br>{html.escape(whale_anom["summary"])}</div>')

        if status_pills: st.markdown(f'<div class="dd-status-strip">{"".join(status_pills)}</div>', unsafe_allow_html=True)
        if alert_blocks or lab_full or lab_council:
            with st.expander(f"アラート・信頼度監査・LAB 3階層MTF詳細 ({len(alert_blocks) + (1 if (lab_full or lab_council) else 0)}件)", expanded=False):
                for blk in alert_blocks: st.markdown(blk, unsafe_allow_html=True)
                if lab_full or lab_council:
                    m10 = lab_full.get("macro_10y") if isinstance(lab_full.get("macro_10y"), dict) else {}
                    d2 = lab_full.get("daily_2y") if isinstance(lab_full.get("daily_2y"), dict) else {}
                    wf22 = next((lab_full[k] for k in ("wf_22d", "walk_forward_22d", "forward_test") if isinstance(lab_full.get(k), dict)), {})
                    qi = next((lab_full[k] for k in ("quant_metrics", "quants") if isinstance(lab_full.get(k), dict)), {})
                    cv = _extract_council_summary_text(lab_council) or "-"
                    st.markdown(f'<div class="dd-dark-box" style="margin-bottom:0;"><div><b>■ 週足10Y大局:</b> 10年POC={html.escape(str(m10.get("poc_10y_price","-")))} / CAGR={html.escape(str(m10.get("cagr_pct", m10.get("cagr_10y","-"))))} / スコア={html.escape(str(m10.get("score", m10.get("long_10y_score","-"))))}</div><div><b>■ 日足2Y中期:</b> MA並び={html.escape(str(d2.get("ma_align", d2.get("ma_align_label","-"))))} / HVN/LVN={html.escape(str(d2.get("hvn_wall_price","-")))} / 日足ATR14={html.escape(str(d2.get("atr14", d2.get("daily_atr14","-"))))}</div><div><b>■ 22営業日リークフリー検証:</b> 勝率={html.escape(str(wf22.get("win_rate", wf22.get("actual_win_rate","-"))))} / PF={html.escape(str(wf22.get("pf", wf22.get("profit_factor","-"))))} / SQN={html.escape(str(wf22.get("sqn","-")))} / 平均R={html.escape(str(wf22.get("avg_r","-")))} / 最大DD={html.escape(str(wf22.get("max_dd", wf22.get("max_dd_pct","-"))))} / 累計損益={html.escape(str(wf22.get("total_pnl", wf22.get("total_profit_yen","-"))))}</div><div><b>■ 独自クオンツ指標:</b> WKB={html.escape(str(qi.get("wkb", lab_full.get("q_tunnel","-"))))} / Kyle-λ={html.escape(str(qi.get("kyle_lambda", lab_full.get("kyle_lambda","-"))))} / VPIN={html.escape(str(qi.get("vpin", lab_full.get("vpin","-"))))} / CLV={html.escape(str(qi.get("clv", lab_full.get("ofi_z","-"))))} / 30分RS={html.escape(str(qi.get("rs_30m", lab_full.get("intraday_rs_30m","-"))))} / 機関OB支持帯={html.escape(str(lab_full.get("ob_support_px","-")))}</div><div><b>■ 5名監査官の最新結論:</b> {html.escape(str(cv))}</div></div>', unsafe_allow_html=True)

        hi_52, lo_52 = float(df_1d_closed["High"].max()), float(df_1d_closed["Low"].min())
        pos_52 = float(np.clip((curr_px - lo_52) / max(hi_52 - lo_52, 1e-4) * 100.0, 2.0, 98.0))
        vwap_score_adj = ((4.5 if curr_px >= cur_vwap_now else -4.5) if (cur_vwap_now and cur_vwap_now > 0) else 0.0)
        ovh_score_adj = (50.0 - float(vp.get("overhead_pct", 50.0))) * 0.14
        pos52_score_adj = (pos_52 - 50.0) * 0.18
        px_mom_adj = float(np.clip(chg_pct * 2.2 + active_close_chg * 1.8, -14.0, 14.0))
        comp_score = int(np.clip(round(
            50.0
            + news_res["shock_score"] * 24.0
            - len(gov_risks) * 8.0
            + whale_anom["adj_pct"] * 10.0
            + pos52_score_adj
            + px_mom_adj
            + ovh_score_adj
            + vwap_score_adj
        ), 5, 98))
        meter_lbl = "EXTREME GREED // 極度の強気" if comp_score >= 75 else ("BULLISH // 強気優勢" if comp_score >= 58 else ("NEUTRAL // 均衡・様子見" if comp_score >= 42 else ("FEAR // 警戒・弱気" if comp_score >= 25 else "EXTREME FEAR // リスク警戒")))
        aura_col = "#10b981" if active_close_chg >= 0 else "#ef4444"
        tmean = info.get("targetMeanPrice")
        upside_str = f"{((tmean - curr_px)/curr_px*100):+.1f}%" if (tmean and curr_px > 0) else "-"
        r_stat, r_col = (f"{len(gov_risks)}件検知", "#f87171") if gov_risks else ("クリーン", "#10b981")
        top_close_lbl = "大引け予測(統合)" if (use_live_basis and active_lab) else ("大引け予測(ライブ)" if use_live_basis else "大引け予測(ロック)")

        ext_line_html = ""
        mm_snap_d = mm_intel_s.get("snapshot") if isinstance(mm_intel_s.get("snapshot"), dict) else {}
        if not is_jp and mm_snap_d:
            ref_base_ext = prev_px if prev_px > 0 else curr_px
            if mm_snap_d.get("pre_price") is not None and float(mm_snap_d["pre_price"]) > 0:
                pp_v = float(mm_snap_d["pre_price"])
                pd_p = ((pp_v - ref_base_ext) / max(ref_base_ext, 1e-4)) * 100.0
                ext_line_html = f'<div style="font-family:\'JetBrains Mono\',monospace;font-size:9.5px;color:#38bdf8;font-weight:700;">時間外(Pre): {_fmt_cur(pp_v, False)} ({pd_p:+.2f}%)</div>'
            elif mm_snap_d.get("after_price") is not None and float(mm_snap_d["after_price"]) > 0:
                ap_v = float(mm_snap_d["after_price"])
                ad_p = ((ap_v - ref_base_ext) / max(ref_base_ext, 1e-4)) * 100.0
                ext_line_html = f'<div style="font-family:\'JetBrains Mono\',monospace;font-size:9.5px;color:#c084fc;font-weight:700;">時間外(After): {_fmt_cur(ap_v, False)} ({ad_p:+.2f}%)</div>'

        top_m = macro_sens[0] if macro_sens else {"label": "市場指数", "corr": 0.0, "beta": 1.0}
        # 初期描画ブロック撤廃: Tab 1 用は 0ms のルールベース Playbook のみ生成
        quick_pb_txt = _build_quick_playbook_fast(
            in_style, _fmt_cur(active_bull_trig, is_jp), _fmt_cur(active_bull_tgt, is_jp),
            _fmt_cur(active_bear_trig, is_jp), _fmt_cur(active_bear_tgt, is_jp),
            active_dip_time, _fmt_cur(vp["sup_px"], is_jp), _fmt_cur(vp["res_px"], is_jp),
            top_m["label"], top_m["corr"], top_m["beta"], len(gov_risks),
        )

        st.markdown(f"""<div class="dd-hero-card" id="dd-hero-card" style="border-left-color:{aura_col};"><div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap;"><div style="min-width:0;flex:1;"><div><span class="pill-badge">{html.escape(fc)}</span><span class="pill-badge"><span class="dd-led-dot" style="background:#38bdf8;"></span>{html.escape(in_style)}</span><span class="pill-badge"><span class="dd-led-dot" style="background:{mkt_regime['color']};"></span>{mkt_regime['label']}・{traj['weights_evolution']['active_cluster']}</span>{earn_badge}</div><div style="font-size:14.5px;font-weight:800;color:#f8fafc;margin-top:2px;word-break:break-word;">{html.escape(corp_name)}</div><div style="font-size:9.3px;color:#64748b;">{html.escape(sector)} / {html.escape(industry)}</div></div><div style="text-align:right;flex-shrink:0;"><div id="dd-live-px" style="font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;font-size:17px;font-weight:800;color:#fff;line-height:1.15;">{_fmt_cur(curr_px, is_jp)}</div><div id="dd-live-chg" style="font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;font-size:10.5px;font-weight:700;color:{chg_col};margin-bottom:2px;">{chg_pct:+.2f}%</div>{ext_line_html}{_build_spark_svg(df_1d_closed["Close"].tail(20).values)}</div></div><div style="margin-top:3px;"><div style="display:flex;justify-content:space-between;font-size:8.6px;color:#64748b;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;"><span>52W安 {_fmt_cur(lo_52, is_jp)}</span><span style="color:#94a3b8;">52W位置 {pos_52:.0f}%</span><span>52W高 {_fmt_cur(hi_52, is_jp)}</span></div><div class="dd-range-track"><div class="dd-range-dot" style="left:{pos_52:.1f}%;"></div></div></div><div class="dd-winrate-bar"><div><div class="dd-metric-lbl">{top_close_lbl}</div><div class="dd-metric-val" id="dd-live-close" style="color:{aura_col};">{_fmt_cur(active_close_px, is_jp)} ({active_close_chg:+.2f}%)</div></div><div><div class="dd-metric-lbl">アナリスト乖離</div><div class="dd-metric-val" style="color:#fde047;">{upside_str}</div></div><div><div class="dd-metric-lbl">上値しこり玉</div><div class="dd-metric-val" style="color:#cbd5e1;">{vp['overhead_pct']}%</div></div><div><div class="dd-metric-lbl">72h報道リスク</div><div class="dd-metric-val" style="color:{r_col};">{r_stat}</div></div></div></div>""", unsafe_allow_html=True)

        def _render_tabs_body(cur_snap: dict):
            cur_news_r = cur_snap.get("news_res") or news_res
            cur_mm_i = cur_snap.get("mm_intel") if isinstance(cur_snap.get("mm_intel"), dict) else mm_intel_s
            tab_opts = ["1日軌道", "マクロ・曜日", "財務・株主", "リスク・AI"]
            st.markdown('<div class="dd-main-tabs">', unsafe_allow_html=True)
            if hasattr(st, "segmented_control"):
                active_tab = st.segmented_control(
                    "表示セクション",
                    tab_opts,
                    default=tab_opts[0],
                    label_visibility="collapsed",
                    key=f"dd_main_sec_{fc}",
                ) or tab_opts[0]
            else:
                active_tab = st.radio(
                    "表示セクション",
                    tab_opts,
                    index=0,
                    horizontal=True,
                    label_visibility="collapsed",
                    key=f"dd_main_sec_{fc}",
                )
            st.markdown('</div>', unsafe_allow_html=True)

            if active_tab == "1日軌道":
                if st.session_state.get("dd_last_style_tf") != in_style:
                    st.session_state["dd_last_style_tf"] = in_style
                    st.session_state["dd_tf_mode"] = "1分足(直近90分ズーム)" if (in_style == "スキャルピング" and cur_snap["z1_pay"].get("valid")) else "5分足(1日全体)"

                nid_init, nkw_init, ndir_init = _build_news_alert_meta(cur_news_r)
                alert_payload = {
                    "symbol": short_code, "market_date": market_today_str, "curr_px": float(cur_snap["curr_px"]), "is_long": cur_snap["ev_is_long"],
                    "entry_lo": cur_snap["fusion"]["entry_zone_lo"] if cur_snap["fusion"].get("has_lab") else round(cur_snap["active_dip_px"] * 0.998, 2),
                    "entry_hi": cur_snap["fusion"]["entry_zone_hi"] if cur_snap["fusion"].get("has_lab") else round(cur_snap["active_dip_px"] * 1.002, 2),
                    "half_r": cur_snap["fusion"]["fusion_half_r_px"] if cur_snap["fusion"].get("has_lab") else 0.0,
                    "tp": cur_snap["ev_tp_ref"], "sl": cur_snap["ev_sl_ref"], "cvd_state": cur_snap["traj"]["cvd_div"].get("state", "NEUTRAL"), "exp_dir": cur_snap["exp_dir"],
                    "news_id": nid_init, "news_kw": nkw_init, "news_dir": ndir_init,
                }

                def_pos_side = cur_snap["fusion"]["side"] if cur_snap["fusion"].get("has_lab") else (_extract_lab_side(active_lab) if active_lab else "LONG")
                def_pos_sl = cur_snap["fusion"]["fusion_sl_px"] if cur_snap["fusion"].get("has_lab") else cur_snap["active_bear_trig"]
                z1_ema9_now = cur_snap["z1_pay"].get("last_ema9") if cur_snap["z1_pay"].get("valid") else None

                def _get_current_pos_ctx() -> dict:
                    if not st.session_state.get(f"dd_pos_active_{fc}", False):
                        return {"active": False}
                    ep = float(st.session_state.get(f"dd_pos_entry_{fc}", cur_snap["curr_px"]) or cur_snap["curr_px"])
                    sh = int(st.session_state.get(f"dd_pos_shares_{fc}", 100 if is_jp else 10) or (100 if is_jp else 10))
                    sl = float(st.session_state.get(f"dd_pos_sl_{fc}", def_pos_sl) or def_pos_sl)
                    sd = str(st.session_state.get(f"dd_pos_side_{fc}", def_pos_side) or def_pos_side)
                    pm_now = _compute_position_metrics(cur_snap["curr_px"], ep, sh, sl, sd, cur_snap["cur_vwap_now"], z1_ema9_now)
                    return {"active": True, "side": pm_now["side"], "entry": pm_now["entry"], "shares": pm_now["shares"], "sl": pm_now["init_sl"], "trail_sl": pm_now["trail_sl"]}

                def _render_canary_banner():
                    if cur_snap["canary_res"].get("active"):
                        b_cls = "dd-canary-banner bear" if cur_snap["canary_res"]["dir"] == "BEAR_LAG" else "dd-canary-banner"
                        st.markdown(f'<div class="{b_cls}"><b>{html.escape(cur_snap["canary_res"]["label"])}：</b>{html.escape(cur_snap["canary_res"]["detail"])}</div>', unsafe_allow_html=True)

                def _render_ev_pulse_bar():
                    e_col = cur_snap["ev_pulse"]["color"]
                    ed_sgn = "+" if cur_snap["ev_pulse"]["edge_pct"] >= 0 else ""
                    b_note = html.escape(cur_snap["ev_pulse"].get("basis_note", "現在値・成行基準"))
                    st.markdown(
                        f'<div class="dd-ev-pulse" id="dd-ev-card" style="border-left-color:{e_col};">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">'
                        f'<span style="font-size:9.8px;font-weight:900;color:#cbd5e1;">EV PULSE // {b_note}（{"LONG" if cur_snap["ev_is_long"] else "SHORT"}）</span>'
                        f'<span id="dd-ev-st" style="font-family:JetBrains Mono,monospace;font-size:9.8px;font-weight:800;color:{e_col};">{html.escape(cur_snap["ev_pulse"]["status"])}</span>'
                        f'</div>'
                        f'<div class="dd-ev-pulse-grid">'
                        f'<div class="dd-ev-cell"><div class="dd-metric-lbl">二壁FPT勝率</div><div id="dd-ev-fpt" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:{e_col};">{cur_snap["ev_pulse"]["tb_fpt"]:.1f}%</div></div>'
                        f'<div class="dd-ev-cell"><div class="dd-metric-lbl">損益分岐勝率</div><div id="dd-ev-bewr" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#cbd5e1;">{cur_snap["ev_pulse"]["be_wr"]:.1f}%</div></div>'
                        f'<div class="dd-ev-cell"><div class="dd-metric-lbl">成行 RR比</div><div id="dd-ev-rr" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#fde047;">1:{cur_snap["ev_pulse"]["rr"]:.2f}</div></div>'
                        f'<div class="dd-ev-cell"><div class="dd-metric-lbl">物理期待値エッジ</div><div id="dd-ev-edge" style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:{e_col};">{ed_sgn}{cur_snap["ev_pulse"]["edge_pct"]:.1f}%</div></div>'
                        f'</div></div>',
                        unsafe_allow_html=True,
                    )

                def _render_fusion_and_copy_block():
                    _render_moomoo_compact_exec_bar(cur_mm_i)
                    if cur_snap["fusion"].get("has_lab"):
                        st.markdown(f'<div class="dd-fusion-cmd-card"><div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;"><span style="font-size:10.5px;font-weight:900;color:#7dd3fc;">LAB × DEEP DIVE 統合執行コマンド（{html.escape(cur_snap["fusion"]["exec_grade"])}）</span><span style="font-family:JetBrains Mono,monospace;font-size:10px;font-weight:800;color:{cur_snap["fusion"]["sync_col"]};">統合期待度 {cur_snap["fusion"]["fusion_score"]:.1f}% ｜ {html.escape(cur_snap["fusion"]["sync_state"])}</span></div><div style="font-size:9.8px;color:#cbd5e1;margin-top:2px;">推奨売買: <b style="color:{"#10b981" if cur_snap["fusion"]["is_long"] else "#ef4444"};">{"買い(LONG)" if cur_snap["fusion"]["is_long"] else "空売り(SHORT)"} {cur_snap["fusion"]["shares"]:,}株</b> ｜ 戦術: <b>{html.escape(cur_snap["fusion"]["entry_mode"])}</b> ｜ 狙い時: <b style="color:#fde047;">{html.escape(cur_snap["fusion"]["target_time_hint"])}</b></div><div class="dd-fusion-grid"><div class="dd-fusion-cell"><div class="dd-metric-lbl">① 統合エントリー目安</div><div style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#38bdf8;">{_fmt_cur(cur_snap["fusion"]["fusion_entry_px"], is_jp)}</div></div><div class="dd-fusion-cell"><div class="dd-metric-lbl">② +1.0R 半分利確</div><div style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#fde047;">{_fmt_cur(cur_snap["fusion"]["fusion_half_r_px"], is_jp)}</div></div><div class="dd-fusion-cell"><div class="dd-metric-lbl">③ 統合最終TP目標</div><div style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#10b981;">{_fmt_cur(cur_snap["fusion"]["fusion_tp_px"], is_jp)}</div></div><div class="dd-fusion-cell"><div class="dd-metric-lbl">④ 厳格逆指値SL</div><div style="font-family:JetBrains Mono,monospace;font-size:11.2px;font-weight:800;color:#ef4444;">{_fmt_cur(cur_snap["fusion"]["fusion_sl_px"], is_jp)}</div></div></div></div>', unsafe_allow_html=True)
                        _render_copy_toolbar([
                            {"label": "Entry", "val": _fmt_raw_num(cur_snap["fusion"]["fusion_entry_px"], is_jp), "disp": _fmt_cur(cur_snap["fusion"]["fusion_entry_px"], is_jp), "color": "#38bdf8"},
                            {"label": "+1.0R", "val": _fmt_raw_num(cur_snap["fusion"]["fusion_half_r_px"], is_jp), "disp": _fmt_cur(cur_snap["fusion"]["fusion_half_r_px"], is_jp), "color": "#fde047"},
                            {"label": "TP", "val": _fmt_raw_num(cur_snap["fusion"]["fusion_tp_px"], is_jp), "disp": _fmt_cur(cur_snap["fusion"]["fusion_tp_px"], is_jp), "color": "#10b981"},
                            {"label": "SL", "val": _fmt_raw_num(cur_snap["fusion"]["fusion_sl_px"], is_jp), "disp": _fmt_cur(cur_snap["fusion"]["fusion_sl_px"], is_jp), "color": "#ef4444"},
                            {"label": "推奨株数", "val": str(cur_snap["fusion"]["shares"]), "disp": f"{cur_snap['fusion']['shares']:,}株", "color": "#c084fc"},
                        ], height=32)
                    else:
                        _render_copy_toolbar([
                            {"label": "押目Entry", "val": _fmt_raw_num(cur_snap["active_dip_px"], is_jp), "disp": _fmt_cur(cur_snap["active_dip_px"], is_jp), "color": "#38bdf8"},
                            {"label": "上振れTP", "val": _fmt_raw_num(cur_snap["active_bull_tgt"], is_jp), "disp": _fmt_cur(cur_snap["active_bull_tgt"], is_jp), "color": "#10b981"},
                            {"label": "下振れSL", "val": _fmt_raw_num(cur_snap["active_bear_trig"], is_jp), "disp": _fmt_cur(cur_snap["active_bear_trig"], is_jp), "color": "#ef4444"},
                        ], height=32)

                def _render_inst_ribbon():
                    rv = cur_snap["traj"]["rvol"]
                    rv_t, rv_c = (f"{rv:.2f}x (機関)", "#10b981") if (rv and rv >= 1.8) else ((f"{rv:.2f}x (閑散)", "#f59e0b") if (rv and rv < 0.75) else ((f"{rv:.2f}x (通常)", "#38bdf8") if rv else ("場前待機", "#94a3b8")))
                    gf = cur_snap["traj"]["gap_fill"]
                    if gf["prob"] is not None:
                        ngf = int(gf.get("n_samples", 0))
                        am_s = f"{gf['avg_min']}分/" if gf["avg_min"] else ""
                        gf_t = f"{'参考 ' if ngf<5 else ''}{int(gf['prob'])}% ({am_s}N={ngf})"
                        gf_c = "#94a3b8" if ngf < 5 else ("#10b981" if gf["prob"] >= 60 else ("#f59e0b" if gf["prob"] >= 35 else "#38bdf8"))
                    else:
                        gf_t, gf_c = "データ不足", "#94a3b8"
                    nsp = len(cur_snap["traj"]["vol_spikes"])
                    rib = "".join(f'<div class="dd-inst-pill-card"><div class="dd-metric-lbl">{l}</div><div style="font-family:JetBrains Mono,monospace;font-variant-numeric:tabular-nums;font-size:10.5px;font-weight:800;color:{c};margin-top:1px;">{v}</div></div>' for l, v, c in (("RVOL 相対出来高", rv_t, rv_c), ("窓埋め率 (60D標本)", gf_t, gf_c), ("心理的キリ番節目", _fmt_cur(cur_snap["round_level"], is_jp), "#fde047"), ("出来高急増 (2.5x+)", f"{nsp}回検知 ◆" if nsp else "なし", "#c084fc" if nsp else "#94a3b8"), ("OHLCV疑似CVD", html.escape(cur_snap["traj"]["cvd_div"]["label"]), cur_snap["traj"]["cvd_div"]["color"]), ("寄り15分 Gap判定", html.escape(cur_snap["traj"]["gap_open15"]["label"]), cur_snap["traj"]["gap_open15"]["color"])))
                    st.markdown(f'<div class="dd-inst-ribbon">{rib}</div>', unsafe_allow_html=True)

                def _render_scenario_and_drivers_block():
                    bp, sp, mp = (cur_snap["active_bull_tgt"] - cur_snap["curr_px"]) / max(cur_snap["curr_px"], 1e-4) * 100.0, (cur_snap["active_bear_tgt"] - cur_snap["curr_px"]) / max(cur_snap["curr_px"], 1e-4) * 100.0, round(cur_snap["scen_probs"]["range"] + cur_snap["scen_probs"]["fade"], 1)
                    st.markdown(f'<div class="dd-sc-stack"><div class="dd-sc-card" style="border-left:2.5px solid #10b981;"><div class="dd-sc-top"><div><div style="font-weight:800;color:#6ee7b7;font-size:11px;">上振れ突破（配分 <span id="dd-sc-bull-pct">{cur_snap["scen_probs"]["bull"]:.1f}%</span>）</div><div style="font-size:9.8px;color:#cbd5e1;margin-top:2px;">トリガー: <b id="dd-sc-bull-trig">{_fmt_cur(cur_snap["active_bull_trig"], is_jp)}</b> 超え（FPT <span id="dd-sc-bull-fpt">{cur_snap["scen_probs"]["fpt_bull_pct"]:.1f}%</span>）</div></div><div style="text-align:right;flex-shrink:0;"><div id="dd-sc-bull-px" class="dd-sc-price" style="color:#10b981;">{_fmt_cur(cur_snap["active_bull_tgt"], is_jp)}</div><div id="dd-sc-bull-chg" class="dd-sc-pct" style="color:#10b981;">{bp:+.2f}%</div></div></div><div class="dd-sc-bar-bg"><div id="dd-sc-bull-bar" class="dd-sc-bar-fill" style="width:{cur_snap["scen_probs"]["bull"]:.1f}%;background:#10b981;"></div></div></div><div class="dd-sc-card" style="border-left:2.5px solid #38bdf8;"><div class="dd-sc-top"><div><div style="font-weight:800;color:#7dd3fc;font-size:11px;">標準レンジ・窓埋（配分 <span id="dd-sc-mid-pct">{mp:.1f}%</span>）</div><div style="font-size:9.8px;color:#cbd5e1;margin-top:2px;">押目 <b id="dd-sc-dip-t">{cur_snap["active_dip_time"]}</b> (<span id="dd-sc-dip-px">{_fmt_cur(cur_snap["active_dip_px"], is_jp)}</span>) → 高値 <b id="dd-sc-peak-t">{cur_snap["active_peak_time"]}</b></div></div><div style="text-align:right;flex-shrink:0;"><div id="dd-sc-mid-px" class="dd-sc-price" style="color:#7dd3fc;">{_fmt_cur(cur_snap["active_close_px"], is_jp)}</div><div id="dd-sc-mid-chg" class="dd-sc-pct" style="color:#38bdf8;">{cur_snap["active_close_chg"]:+.2f}%</div></div></div><div class="dd-sc-bar-bg"><div id="dd-sc-mid-bar" class="dd-sc-bar-fill" style="width:{mp:.1f}%;background:#38bdf8;"></div></div></div><div class="dd-sc-card" style="border-left:2.5px solid #ef4444;"><div class="dd-sc-top"><div><div style="font-weight:800;color:#fca5a5;font-size:11px;">下振れ崩壊（配分 <span id="dd-sc-bear-pct">{cur_snap["scen_probs"]["bear"]:.1f}%</span>）</div><div style="font-size:9.8px;color:#cbd5e1;margin-top:2px;">トリガー: <b id="dd-sc-bear-trig">{_fmt_cur(cur_snap["active_bear_trig"], is_jp)}</b> 割れ（FPT <span id="dd-sc-bear-fpt">{cur_snap["scen_probs"]["fpt_bear_pct"]:.1f}%</span>）</div></div><div style="text-align:right;flex-shrink:0;"><div id="dd-sc-bear-px" class="dd-sc-price" style="color:#ef4444;">{_fmt_cur(cur_snap["active_bear_tgt"], is_jp)}</div><div id="dd-sc-bear-chg" class="dd-sc-pct" style="color:#ef4444;">{sp:+.2f}%</div></div></div><div class="dd-sc-bar-bg"><div id="dd-sc-bear-bar" class="dd-sc-bar-fill" style="width:{cur_snap["scen_probs"]["bear"]:.1f}%;background:#ef4444;"></div></div></div></div>', unsafe_allow_html=True)

                    f, we = cur_snap["traj"]["factors"], cur_snap["traj"]["weights_evolution"]
                    og_n, idr_n, ld = we["open_gap"], we["intraday_drift"], we.get("last_decomp", {})
                    top3 = sorted([(f"主連動（{f['mkt_label']} β{f['mkt_beta']:+.2f}）", f["macro_gap_pct"]), (f"為替（ドル円 β{f['fx_beta']:+.2f}）", f["fx_gap_pct"]), (f"日英高信頼ニュース（一次{cur_news_r['tier1_cnt']}件）", f["news_gap_pct"]), ("大口・インサイダー異変（30日内）", f["whale_gap_pct"]), ("LAB上位足バイアス", f["lab_bias_pct"]), ("曜日エッジ＋ヒゲ圧力", f["dow_wick_pct"]), ("台帳キャリブレーション", f["calib_pct"]), ("場中VWAP・30分勢い・指数α追従", f["live_vwap_pct"])], key=lambda x: abs(x[1]), reverse=True)[:3]
                    _frow = lambda l, v, c: f'<div class="dd-factor-row"><span>{html.escape(l)}</span><span style="font-family:JetBrains Mono,monospace;color:{c};">{v}</span></div>'
                    st.markdown(f'<div class="dd-dark-box"><div style="font-size:9.5px;font-weight:800;color:#7dd3fc;margin-bottom:3px;">KEY DRIVERS // 主要寄与 Top3（{html.escape(we["active_cluster"])}・{we["active_regime"]}脳 N={we["cluster_n"]} / 累計{we["updates_count"]}回 / wLAB={we.get("ensemble_w_lab",0.45):.2f}）</div>{"".join(_frow(l, f"{v:+.2f}%", "#10b981" if v>=0 else "#ef4444") for l, v in top3)}{_frow("合成・寄付き予測 → 大引け予測", f"{cur_snap['active_open_gap_pct']:+.2f}% → {cur_snap['active_close_chg']:+.2f}%", "#10b981" if cur_snap['active_close_chg']>=0 else "#ef4444")}</div>', unsafe_allow_html=True)

                    lm = cur_snap["traj"].get("lab_mods", {})
                    lmod_s = f"信頼度×{lm.get('lab_trust_mult',1.0):.2f} / VPIN={lm.get('vpin_val','-')} / Kyle-λ={lm.get('kyle_val','-')}{' / 監査官警戒減衰' if lm.get('council_caution') else ''}" if lm.get("has_lab") else "単体検索（デフォルト×1.00）"
                    rows17 = [
                        ("EXPANSION レジーム解放ステータス", f"稼働中（{cur_snap['exp_reg']['label']} / 紫線降格・レジサポ反転済）" if cur_snap["exp_active"] else "通常レジーム（朝ロック基準維持）", "#10b981" if cur_snap["exp_active"] else "#94a3b8"),
                        (f"主連動（{f['mkt_label']} {f['mkt_diff']:+.2f}% × β{f['mkt_beta']:+.2f} × 重み{og_n['macro']:.2f}）", f"{f['macro_gap_pct']:+.2f}%", "#10b981" if f["macro_gap_pct"] >= 0 else "#ef4444"),
                        (f"為替（ドル円 {f['fx_diff']:+.2f}% × β{f['fx_beta']:+.2f} × 重み{og_n['fx']:.2f}）", f"{f['fx_gap_pct']:+.2f}%", "#10b981" if f["fx_gap_pct"] >= 0 else "#ef4444"),
                        (f"日英高信頼ニュース時間減衰スコア（一次 {cur_news_r['tier1_cnt']}件・重み{og_n['news']:.2f}）", f"{f['news_gap_pct']:+.2f}%", "#10b981" if f["news_gap_pct"] >= 0 else "#ef4444"),
                        (f"大口・インサイダー直近30日異変補正（重み{og_n['whale']:.2f}）", f"{f['whale_gap_pct']:+.2f}%", "#10b981" if f["whale_gap_pct"] >= 0 else "#ef4444"),
                        (f"LAB上位足 方向性・期待度バイアス（寄付重み{og_n['lab_bias']:.2f} / 日中重み{idr_n['lab_bias']:.2f}）", f"{f['lab_bias_pct']:+.2f}%", "#10b981" if f["lab_bias_pct"] >= 0 else "#ef4444"),
                        ("LAB高度連動ステータス（22日PF/勝率・VPIN・Kyle-λ・監査官）", lmod_s, "#cbd5e1"),
                        ("出来高時計（Volume Clock）進行エンジン", "有効（累積出来高比例）" if cur_snap["traj"].get("vol_clock_active") else "線形時間フォールバック", "#38bdf8"),
                        ("日本株 昼休みジャンプ分散 ＆ 後場ギャップ補正", f"σ={cur_snap['traj'].get('lunch_jump_std_pct',0.0):.2f}% / 後場Gap補正={cur_snap['traj'].get('lunch_gap_adj_pct',0.0):+.2f}%" if is_jp else "米国市場（昼休みなし）", "#fde047"),
                        ("短期30分3分岐 NumPy軽量ロジスティック回帰", f"稼働中（N={cur_snap['traj']['ml_3way_model'].get('n_samples',0)}本学習済・OOS検証合格）" if cur_snap["traj"]["ml_3way_model"].get("fitted") else f"安全待機中（N={cur_snap['traj']['ml_3way_model'].get('n_samples',0)}本 / OOS基準未達または蓄積中）", "#cbd5e1"),
                        (f"指数ベータ分離5分足モデル（5m β={cur_snap['traj']['bench_beta_5m']:+.2f} / ライブ指数追従 {f['bench_alpha_pct']:+.2f}%）", "有効" if cur_snap["traj"]["has_bench_5m"] else "フォールバック", "#38bdf8"),
                        ("HVNしこり壁 / 機関OB支持帯", f"HVN {_fmt_cur(f['hvn_wall_px'], is_jp) if f.get('hvn_wall_px',0)>0 else '-'} / OB {_fmt_cur(f['ob_sup_px'], is_jp) if f.get('ob_sup_px',0)>0 else '-'}", "#cbd5e1"),
                        ("対象日曜日エッジ ＋ 直近5日ヒゲ圧力補正", f"{f['dow_wick_pct']:+.2f}%", "#10b981" if f["dow_wick_pct"] >= 0 else "#ef4444"),
                        (f"台帳自己学習キャリブレーション（過去{f['calib_n']}日）", f"{f['calib_pct']:+.2f}%", "#10b981" if f["calib_pct"] >= 0 else "#ef4444"),
                        ("場中VWAP・30分勢い・初動15分Gap・指数α補正", f"{f['live_vwap_pct']:+.2f}%", "#10b981" if f["live_vwap_pct"] >= 0 else "#ef4444"),
                        ("k-NN複合類似日マッチ（指数分離ATR正規化＋コサイン＋RVOL）", ", ".join(cur_snap["traj"]["knn_match"]["matched_dates"][:3]) if cur_snap["traj"]["knn_match"]["matched_dates"] else "場前待機", "#7dd3fc"),
                        (f"クラスタSGD誤差（{ld.get('date','-')} / {ld.get('cluster','-')}・{ld.get('regime','NEUTRAL')}脳）", f"寄付 {float(ld.get('open_err_pct',0)):+.2f}% / 日中残差 {float(ld.get('intraday_err_pct',0)):+.2f}%", "#fde047"),
                        ("直近の最大誤差犯人ファクター（過大/過小特定）", f"寄付:{ld.get('culprit_open','-')} / 日中:{ld.get('culprit_intra','-')}", "#fca5a5"),
                    ]
                    with st.expander(f"全ファクター内訳（{len(rows17)}項目）＆ クラスタ別3脳SGD進化重み", expanded=False):
                        st.markdown(f'<div class="dd-dark-box" style="margin-bottom:8px;">{"".join(_frow(l, html.escape(v), c) for l, v, c in rows17)}</div>', unsafe_allow_html=True)
                        st.json({"active_cluster": we["active_cluster"], "shrinkage_alpha": we["shrink_alpha"], "ensemble_w_lab": we.get("ensemble_w_lab", 0.45), "active_regime_brain": we["active_regime"], "total_updates_count": we["updates_count"], "cluster_regime_brains": we["all_regimes"], "last_decomposition": ld})
                        if st.button("クラスタ別3脳SGD進化重みを初期値にリセット", key="dd_reset_weights_btn", use_container_width=True):
                            _save_weights_evolution(DEFAULT_WEIGHTS_EVOLUTION)
                            _DD_MEM_CACHE.pop(WEIGHTS_KV_KEY, None)
                            st.session_state.pop(db_cache_key, None)
                            st.session_state.pop(snap_cache_key, None)
                            try:
                                st.rerun(scope="app")
                            except TypeError:
                                st.rerun()

                def _render_simulator_block(key_pfx: str):
                    st.markdown('<div class="dd-sec-hdr">What-If 衝撃波シミュレーター（指数・為替 追加変動テスト）</div>', unsafe_allow_html=True)
                    st.session_state.setdefault(cur_snap["wi_idx_key"], 0.0)
                    st.session_state.setdefault(cur_snap["wi_fx_key"], 0.0)
                    w1, w2 = st.columns(2)
                    w1.slider(f"主連動（{cur_snap['f_map']['mkt_label']} β={cur_snap['mkt_beta_eff']:+.2f}）追加変動 (%)", -2.0, 2.0, step=0.1, key=cur_snap["wi_idx_key"])
                    w2.slider(f"ドル円（β={cur_snap['fx_beta_eff']:+.2f}）追加変動 (円)", -2.0, 2.0, step=0.1, key=cur_snap["wi_fx_key"])
                    st.caption(f"合成ショック影響: {cur_snap['shock_ext_pct']:+.2f}% ｜ 想定大引け: {_fmt_cur(cur_snap['active_close_px'], is_jp)} ({cur_snap['active_close_chg']:+.2f}%) ｜ 上振れ配分: {cur_snap['scen_probs']['bull']:.1f}% / 下振れ配分: {cur_snap['scen_probs']['bear']:.1f}%")

                    st.markdown('<div class="dd-sec-hdr">適正ロット・100株単元・流動性インパクト・二壁FPT電卓</div>', unsafe_allow_html=True)
                    l_tp_ev = cur_snap["fusion"]["fusion_tp_px"] if cur_snap["fusion"].get("has_lab") else (float(active_lab.get("tp", active_lab.get("raw_tp", 0.0)) or 0.0) if active_lab else 0.0)
                    l_sl_ev = cur_snap["fusion"]["fusion_sl_px"] if cur_snap["fusion"].get("has_lab") else (float(active_lab.get("sl", active_lab.get("raw_sl", 0.0)) or 0.0) if active_lab else 0.0)
                    l_side_ev = _extract_lab_side(active_lab) if active_lab else "LONG"; is_long_ev = l_side_ev != "SHORT"
                    def_tp, def_sl = (l_tp_ev if l_tp_ev > 0 else (cur_snap["active_bull_tgt"] if is_long_ev else cur_snap["active_bear_tgt"])), (l_sl_ev if l_sl_ev > 0 else (cur_snap["active_bear_trig"] if is_long_ev else cur_snap["active_bull_trig"]))
                    ec1, ec2 = st.columns([1.4, 1.0])
                    risk_amt = ec1.number_input(f"1回の許容損失額 ({'円' if is_jp else '$'})", min_value=10.0, value=10000.0 if is_jp else 100.0, step=1000.0 if is_jp else 25.0, key=f"dd_risk_amt_{key_pfx}_{'jp' if is_jp else 'us'}")
                    ft_sim = (active_lab.get("forward_test") if isinstance(active_lab, dict) and isinstance(active_lab.get("forward_test"), dict) else {})
                    init_wp = int(np.clip(round(float(ft_sim.get("actual_win_rate", 50.0))), 30, 80)) if int(ft_sim.get("total_days", 0)) >= 5 else 50
                    win_prob = ec2.slider("想定勝率 (%)", 30, 80, init_wp, key=f"dd_win_prob_{key_pfx}")
                    st.caption("※初期値はLAB検証勝率(約定5回以上)または50%です（非確率の総合期待度スコアは流用しません）。")
                    spx = round(cur_snap["curr_px"] * (1.0 + cur_snap["shock_ext_pct"] / 100.0 * 0.35), 2)
                    srisk, srew = ((spx - def_sl, def_tp - spx) if is_long_ev else (def_sl - spx, spx - def_tp))
                    sl_b, tp_p = bool(srisk <= 0), bool(srew <= 0)
                    rps, rwps = (max(srisk, spx * 0.005) if not sl_b else spx * 0.005), max(srew, 0.0)
                    rr = (rwps / rps) if (not sl_b and not tp_p) else 0.0
                    rsh = 0 if (sl_b or tp_p) else int(risk_amt // rps)
                    jp_ul = False
                    if sl_b or tp_p: csh, llbl, lcol = 0, "0株 (条件破綻)", "#ef4444"
                    elif is_jp:
                        osh = (rsh // 100) * 100; jp_ul = osh < 100; csh = osh if not jp_ul else 100
                        llbl, lcol = (f"{osh:,}株 ({osh//100}単元)", "#38bdf8") if not jp_ul else ("0株 (見送り推奨)", "#ef4444")
                    else:
                        csh = max(1, rsh); llbl, lcol = f"{csh:,}株", "#38bdf8"
                    bewr = (1.0 / (1.0 + rr)) * 100.0 if rr > 0 else 99.9
                    evv = (win_prob / 100.0) * (csh * rwps) - (1.0 - win_prob / 100.0) * (csh * rps)
                    imp = (csh / max(float(cur_snap["traj"].get("avg_5m_vol", 1.0)), 1.0)) * 100.0

                    mc_ctx_sim = cur_snap["traj"].get("mc_ctx") or {}
                    raw_sd_sim = mc_ctx_sim.get("step_drifts_rem") or []
                    n_rem_sim = len(raw_sd_sim)
                    shk_step_sim = ((cur_snap["shock_ext_pct"] / 100.0) * 0.65 / max(n_rem_sim, 1)) if n_rem_sim > 0 else 0.0
                    adj_sd_sim = [float(d) + shk_step_sim for d in raw_sd_sim]
                    mc_sim = _run_vectorized_mc_sim(
                        spx, def_tp, def_sl, cur_snap["active_bull_trig"], cur_snap["active_bear_trig"], is_long_ev,
                        mc_ctx_sim.get("slot_inc_stds_rem") or [], adj_sd_sim,
                        float(mc_ctx_sim.get("vboost", 1.0)), float(mc_ctx_sim.get("hvn_wall_px", 0.0)), float(mc_ctx_sim.get("ob_sup_px", 0.0)),
                        cur_snap["vp"], cur_snap["exp_dir"], n_paths=500, seed=42,
                    )
                    if isinstance(mc_sim, dict) and mc_sim.get("valid"):
                        tb_tp = float(mc_sim["tb_tp_prob"])
                        tp_fpt = float(mc_sim["tp_touch_prob"])
                        sl_fpt = float(mc_sim["sl_touch_prob"])
                    else:
                        tp_fpt = _calc_first_passage_prob(spx, def_tp, cur_snap["traj"]["rem_sigma_pct"], cur_snap["active_rem_drift"])
                        sl_fpt = _calc_first_passage_prob(spx, def_sl, cur_snap["traj"]["rem_sigma_pct"], cur_snap["active_rem_drift"])
                        tb_tp = _calc_two_barrier_tp_prob(spx, def_tp, def_sl, is_long_ev, cur_snap["traj"]["rem_sigma_pct"], cur_snap["active_rem_drift"])

                    st.markdown(f'<div style="font-size:10px;color:#94a3b8;">基準({l_side_ev}): Entry <b>{_fmt_cur(spx, is_jp)}</b> / TP <b>{_fmt_cur(def_tp, is_jp)}</b> / SL <b>{_fmt_cur(def_sl, is_jp)}</b>（残存σ {cur_snap["traj"]["rem_sigma_pct"]*100:.2f}% / 残出来高割合 {int(round(cur_snap["traj"]["rem_frac_now"]*100))}%）</div><div class="dd-ev-grid"><div class="dd-ev-cell"><div class="dd-metric-lbl">適正ロット</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:{lcol};">{llbl}</div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">RR比 (損益分岐)</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:#fde047;">1:{rr:.2f} ({bewr:.0f}%)</div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">1回あたり期待値</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:{"#10b981" if evv>0 else "#ef4444"};">{"+" if evv>=0 else ""}{_fmt_cur(evv, is_jp)}</div></div></div><div class="dd-ev-grid" style="margin-top:4px;"><div class="dd-ev-cell"><div class="dd-metric-lbl">SL前TP先達 (二壁FPT)</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:{"#10b981" if tb_tp>=35 else "#f59e0b"};">{tb_tp:.1f}% <span style="font-size:8.8px;color:#94a3b8;">(片壁{tp_fpt:.0f}%)</span></div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">大引け迄 SLタッチ</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:{"#ef4444" if sl_fpt>=45 else "#94a3b8"};">{sl_fpt:.1f}%</div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">流動性インパクト</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:{"#ef4444" if imp>=2.0 else ("#f59e0b" if imp>=0.8 else "#10b981")};">{imp:.2f}%</div></div></div>', unsafe_allow_html=True)
                    if csh > 0 and not sl_b and not tp_p and not jp_ul:
                        _render_copy_toolbar([{"label": "適正株数", "val": str(csh), "disp": f"{csh:,}株", "color": "#38bdf8"}], height=32)
                    if sl_b: st.markdown('<div class="dd-warn-box" style="margin-top:5px;margin-bottom:0;"><b>すでに損切りライン（SL）を割り込んでいます</b><br>現在値がSL水準を突破済みのため、新規エントリー不可（0株見送り）です。</div>', unsafe_allow_html=True)
                    elif tp_p: st.markdown('<div class="dd-sync-warn" style="margin-top:5px;margin-bottom:0;"><b>すでに利確目標（TP）に到達済みです</b><br>値幅を取り切った後の高値掴みリスクが高いため、新規エントリーは見送りを推奨します。</div>', unsafe_allow_html=True)
                    elif jp_ul: st.markdown(f'<div class="dd-warn-box" style="margin-top:5px;margin-bottom:0;"><b>1単元（100株）で許容損失オーバー</b><br>最小単元100株のSL到達時損失は <b>{_fmt_cur(100.0*rps, True)}</b> で許容損失（{_fmt_cur(risk_amt, True)}）を超過します。</div>', unsafe_allow_html=True)
                    if not sl_b and not tp_p and (win_prob - tb_tp) >= 20.0: st.markdown(f'<div class="dd-sync-warn" style="margin-top:5px;margin-bottom:0;"><b>想定勝率({win_prob}%)と大引け迄の二壁FPT到達確率({tb_tp:.1f}%)が乖離</b><br>デイトレ完結ならTPを近づけるか勝率設定を引き下げてください。</div>', unsafe_allow_html=True)
                    if imp >= 2.0 or cur_snap["traj"]["lab_mods"].get("kyle_warn"): st.markdown(f'<div class="dd-warn-box" style="margin-top:5px;margin-bottom:0;"><b>流動性インパクト警戒（出来高比 {imp:.2f}% / LAB Kyle-λ={cur_snap["traj"]["lab_mods"].get("kyle_val","-")}）</b><br>板が薄くスリッページでRR比が崩壊する恐れがあります。指値分割執行を推奨します。</div>', unsafe_allow_html=True)
                    if cur_snap["traj"]["has_actual"] and tb_tp < 20.0 and cur_snap["traj"]["rem_frac_now"] < 0.45 and not sl_b and not tp_p: st.markdown('<div class="dd-warn-box" style="margin-top:5px;margin-bottom:0;"><b>時間切れ警戒（手遅れエントリー注意）</b><br>残存ボラティリティに対しTPが遠すぎます（二壁到達確率 20%未満）。新規の追っかけエントリーは非推奨です。</div>', unsafe_allow_html=True)

                def _render_command_dock(key_pfx: str, rerun_on_pos: bool = False):
                    st.markdown('<div class="dd-dock-wrap"><div class="dd-dock-head"><span>COMMAND DOCK</span><span>4 MODES</span></div><div class="dd-dock-nav">', unsafe_allow_html=True)
                    dock_tabs = ["執行", "レーダー", "シナリオ", "計算"]
                    dock_key = f"dd_cmd_dock_{key_pfx}"
                    sel_dock = st.radio("コマンドドック", dock_tabs, index=0, horizontal=True, label_visibility="collapsed", key=dock_key)
                    st.markdown('</div>', unsafe_allow_html=True)

                    if sel_dock == "執行":
                        _render_fusion_and_copy_block()
                        _render_ev_pulse_bar()
                        _render_position_hud(fc, cur_snap["curr_px"], is_jp, def_pos_side, def_pos_sl, cur_snap["cur_vwap_now"], z1_ema9_now, key_suffix=key_pfx, trigger_rerun_on_change=rerun_on_pos)
                        ifthen_txt = _extract_ifthen_block(quick_pb_txt)
                        if ifthen_txt:
                            st.markdown(f'<div class="dd-memo-box" style="margin-top:5px;margin-bottom:0;"><div style="font-size:9.3px;color:#7dd3fc;font-weight:800;margin-bottom:3px;">QUICK PLAYBOOK（{html.escape(in_style)}）</div>{html.escape(ifthen_txt).replace(chr(10), "<br>")}</div>', unsafe_allow_html=True)
                    elif sel_dock == "レーダー":
                        _render_canary_banner()
                        _render_mtf_and_ladder(cur_snap["mtf_res"], cur_snap["curr_px"], is_jp, cur_snap["ref_levels"], cur_snap["traj"], cur_snap["vp"], cur_snap["round_level"], active_lab, default_expanded=True, mm_intel=cur_mm_i)
                        _render_inst_ribbon()
                        _render_moomoo_radar_panels(cur_mm_i, cur_snap["curr_px"])
                    elif sel_dock == "シナリオ":
                        _render_scenario_and_drivers_block()
                    else:
                        _render_simulator_block(key_pfx)
                    st.markdown('</div>', unsafe_allow_html=True)

                def _render_chart_column_core(chart_h: int):
                    pos_state = _get_current_pos_ctx()
                    brk = cur_news_r.get("breaking_news") if isinstance(cur_news_r, dict) else None
                    cat_tick = cur_news_r.get("catalyst_alert") if isinstance(cur_news_r, dict) else None
                    if isinstance(cat_tick, dict) and cat_tick.get("active") and cat_tick.get("title"):
                        t_cls = "dd-breaking-ticker bull" if cat_tick.get("dir") == "POS" else "dd-breaking-ticker"
                        t_tag = f"速報材料:{cat_tick.get('kw') or '重要'} [{cat_tick.get('age_min', 1)}分前]"
                        t_body = str(cat_tick.get("title"))
                        t_href, t_disp = "", "flex"
                    elif isinstance(brk, dict) and brk.get("title"):
                        t_cls = "dd-breaking-ticker bull" if brk.get("sent") == "POS" else "dd-breaking-ticker"
                        t_tag = f"{'速報(買い)' if brk.get('sent')=='POS' else ('速報(売り)' if brk.get('sent')=='NEG' else '速報')} [{brk.get('age_min',1)}分前]"
                        t_body = f"{brk['title']} ({brk.get('source') or '速報'})"
                        t_href, t_disp = str(brk.get("link") or ""), "flex"
                    else:
                        t_cls, t_tag, t_body, t_href, t_disp = "dd-breaking-ticker", "\u00A0", "\u00A0", "", "none"

                    href_attr = f' href="{html.escape(t_href)}"' if t_href else ""
                    pe_style = "auto" if t_href else "none"
                    st.markdown(
                        f'<div id="dd-breaking-ticker" class="{t_cls}" style="display:{t_disp};">'
                        f'<span id="dd-brk-tag" style="font-weight:800;flex-shrink:0;">{html.escape(t_tag)}</span>'
                        f'<a id="dd-brk-link"{href_attr} target="_blank" style="color:inherit;text-decoration:none;overflow:hidden;text-overflow:ellipsis;pointer-events:{pe_style};">{html.escape(t_body)}</a>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

                    if mkt_phase["phase"] == "POST_CLOSE":
                        st.toggle("本日の大引け振り返り表示（OFF=翌営業日予測）", value=False, key=f"dd_post_close_review_{fc}")

                    is_short = in_style in ("デイトレード", "スキャルピング")
                    line_opts = ["場中30分・3分岐点線（スコア比%）", "類似実測波形（Top-1）", "高ボラ狩り場帯", "流動性真空帯（LVN加速ゾーン）", "予測レンジ帯（ファン）", "類似日スパゲッティ軌道", "転換時間帯ガイド", "押目・利確ゾーン", "VWAP", "VWAP±σ", "前日/当日高安（PDH/PDL/HOD/LOD）", "心理的キリ番節目", "寄り30分高安（ORB）", "出来高急増（◆ 2.5x+）", "出来高", "DD単独予測線"] + (["LAB単独基準線", "LAB×DD 統合エントリー帯/+1.0R", "LAB TP/SL"] if active_lab else [])
                    p_col, tf_col, cfg_col = st.columns([2.2, 1.4, 0.9])
                    sel_preset = (p_col.pills("表示プリセット", cur_snap["presets"], default="📈 今の予測", selection_mode="single", label_visibility="collapsed", key="dd_preset_sel") or "📈 今の予測") if hasattr(p_col, "pills") else p_col.radio("表示プリセット", cur_snap["presets"], index=0, horizontal=True, label_visibility="collapsed", key="dd_preset_sel")
                    sel_tf = tf_col.selectbox("表示足", ["5分足(1日全体)", "1分足(直近90分ズーム)"], label_visibility="collapsed", key="dd_tf_mode")

                    if sel_preset == "📈 今の予測":
                        pmi, prl = 2, ["場中30分・3分岐点線（スコア比%）", "VWAP", "出来高"]
                    elif sel_preset == "🔍 朝の答え合わせ":
                        pmi, prl = 1, ["場中30分・3分岐点線（スコア比%）", "予測レンジ帯（ファン）", "寄り30分高安（ORB）", "出来高"]
                    else:
                        pmi, prl = 0, ["場中30分・3分岐点線（スコア比%）", "流動性真空帯（LVN加速ゾーン）", "VWAP", "VWAP±σ", "前日/当日高安（PDH/PDL/HOD/LOD）", "心理的キリ番節目", "出来高"] + (["LAB×DD 統合エントリー帯/+1.0R", "LAB TP/SL"] if active_lab else [])

                    spsig = f"{sel_preset}::{is_short}"
                    if st.session_state.get("dd_last_preset") != sel_preset or st.session_state.get("dd_last_style_sig") != spsig:
                        init_opts = [x for x in prl if x in line_opts]
                        st.session_state.update({
                            "dd_last_preset": sel_preset,
                            "dd_last_style_sig": spsig,
                            "dd_chart_mode": cur_snap["modes"][pmi],
                            "dd_opt_lines": init_opts,
                        })
                    else:
                        if "dd_opt_lines" not in st.session_state:
                            st.session_state["dd_opt_lines"] = [x for x in prl if x in line_opts]
                        else:
                            st.session_state["dd_opt_lines"] = [x for x in st.session_state["dd_opt_lines"] if x in line_opts]

                    med_info = cur_snap["traj"].get("medoid_analog")
                    med_cap = f" ｜ 最類似実測: {med_info['date']} (Gap {med_info['gap_pct']:+.2f}% / ATR補正×{med_info.get('amp_scale',1.0):.2f})" if ("類似実測波形（Top-1）" in (st.session_state.get("dd_opt_lines") or []) and isinstance(med_info, dict) and med_info.get("date")) else ""
                    pdesc = {"📈 今の予測": "ライブ修正軌道（LAB×DD統合）＋ 場中30分3分岐 ＋ VWAP ＋ 下段CVD同期", "🔍 朝の答え合わせ": "寄り前ロック予測 vs 当日実測 ＋ 分位点ファン ＋ 寄り30分高安 ＋ 下段CVD同期", "🏦 大口・節目": "VWAP±σ ＋ PDH/PDL/HOD/LOD ＋ キリ番 ＋ LVN真空帯 ＋ 下段CVD"}
                    mode_desc_full = f"表示中: {pdesc.get(sel_preset, '')}{med_cap}"

                    with cfg_col:
                        with (st.popover("設定", use_container_width=True) if hasattr(st, "popover") else st.expander("設定")):
                            chart_mode = st.radio("軌道モード", cur_snap["modes"], index=pmi, key="dd_chart_mode")
                            st.toggle("紫線を始値に合わせる", value=False, key="dd_anchor_locked_open", help="ONで朝ロック予測の紫線を当日最初の実測始値へ平行移動して波形比較しやすくします")
                            opt_lines = st.multiselect("表示レイヤー", line_opts, key="dd_opt_lines")
                            if not is_jp:
                                st.text_input("Finnhub APIキー (米国株WS用)", type="password", key="dd_finnhub_key_input", placeholder="secrets未設定時に一時入力")
                            st.caption(mode_desc_full)
                            with _DD_MM_DIAG_LOCK:
                                dd_mm_snap = dict(_DD_MOOMOO_DIAG)
                            with _DD_MM_CB_LOCK:
                                dd_cb_snap = {k: max(0, int(v - time.time())) for k, v in _DD_MM_CB_UNTIL.items() if v > time.time()}
                            st.markdown("<hr style='margin:8px 0;border-color:rgba(148,163,184,.18);'><b>moomoo API 診断ステータス</b>", unsafe_allow_html=True)
                            if dd_mm_snap:
                                for mk_d, mv_d in dd_mm_snap.items():
                                    st.caption(f"{'🟢' if mv_d.get('ok') else '🔴'} `{mk_d}` [{mv_d.get('time','')}]: {mv_d.get('detail','')}")
                            else:
                                st.caption("まだmoomoo API診断ログはありません。")
                            if dd_cb_snap:
                                st.caption(f"⏸️ CB遮断中: {', '.join(f'{k}({sec}s)' for k, sec in dd_cb_snap.items())}")

                    opt_set = set(opt_lines or [])
                    cfg_sig_str = f"{sel_preset}|{chart_mode}|{','.join(sorted(opt_set))}|{bool(active_lab)}|{bool(cur_snap['traj'].get('has_actual'))}"

                    finnhub_k_now = _get_finnhub_key()
                    ws_live_sym = fc if ((not is_jp) and finnhub_k_now) else ""

                    z1_c = cur_snap["z1_pay"]
                    tr_c = cur_snap["traj"]
                    cp_c = cur_snap["curr_px"]
                    use_1m_zoom = bool(sel_tf == "1分足(直近90分ズーム)" and z1_c.get("valid"))
                    if sel_tf == "1分足(直近90分ズーム)" and not z1_c.get("valid"):
                        st.caption("ℹ️ 1分足データが未取得・場外のため、自動で5分足(1日全体)へフォールバック表示しています。")

                    _hb = lambda t, c, p="insideEndTop": {"formatter": t, "color": c, "fontSize": 8.0, "fontWeight": "bold", "position": p, "backgroundColor": "rgba(5,8,17,.88)", "padding": [1, 4], "borderRadius": 3, "distance": 4}
                    _vb = lambda t, c: {"formatter": t, "color": c, "fontSize": 7.8, "rotate": 0, "position": "insideStartBottom", "backgroundColor": "rgba(5,8,17,.85)", "padding": [1, 3], "borderRadius": 3, "distance": 4}

                    def _build_pdh_lines(rd, cp):
                        return [{"yAxis": round(float(px), 2), "lineStyle": {"color": col, "type": "dashed", "width": 1.0, "opacity": 0.50}, "label": _hb(f"{lbl} {_fmt_cur(px, is_jp)}", col, pos)} for lbl, k, col, pos in (("HOD", "hod", "#f43f5e", "insideEndTop"), ("PDH", "pdh", "#fb7185", "insideEndTop"), ("PDC", "pdc", "#94a3b8", "insideEndBottom"), ("PDL", "pdl", "#34d399", "insideEndBottom"), ("LOD", "lod", "#10b981", "insideEndBottom")) if cp > 0 and (px := rd.get(k)) and px > 0 and abs(float(px) - cp) / cp <= 0.06]

                    def _build_now_and_pos_marklines(cp: float) -> list:
                        out_ml = []
                        if cp and cp > 0 and (not tr_c.get("is_review_closed")):
                            now_txt = f"NOW {int(round(cp)):,}円" if is_jp else f"NOW ${cp:.2f}"
                            out_ml.append({
                                "name": "NOW_LINE",
                                "yAxis": round(float(cp), 2),
                                "lineStyle": {"color": "rgba(255,255,255,0.45)", "type": "dotted", "width": 1.0},
                                "label": {
                                    "show": True,
                                    "formatter": now_txt,
                                    "position": "insideStartTop",
                                    "color": "#050811",
                                    "backgroundColor": "#38bdf8",
                                    "fontFamily": "JetBrains Mono",
                                    "fontSize": 8.4,
                                    "fontWeight": "bold",
                                    "padding": [1.5, 5],
                                    "borderRadius": 3,
                                    "distance": 3,
                                },
                            })
                        if isinstance(pos_state, dict) and pos_state.get("active") and cp > 0:
                            pep = float(pos_state.get("entry", 0.0) or 0.0)
                            psl = float(pos_state.get("trail_sl") or pos_state.get("sl") or 0.0)
                            if pep > 0 and abs(pep - cp) / cp <= 0.15:
                                out_ml.append({"yAxis": round(pep, 2), "lineStyle": {"color": "#fde047", "type": "solid", "width": 1.2, "opacity": 0.72}, "label": _hb(f"MY ENTRY {_fmt_cur(pep, is_jp)}", "#fde047", "insideEndTop")})
                            if psl > 0 and abs(psl - cp) / cp <= 0.15:
                                out_ml.append({"yAxis": round(psl, 2), "lineStyle": {"color": "#f43f5e", "type": "dashed", "width": 1.2, "opacity": 0.72}, "label": _hb(f"MY SL {_fmt_cur(psl, is_jp)}", "#fca5a5", "insideEndBottom")})
                        return out_ml

                    def _build_chip_defs(data_flags: dict) -> list:
                        raw_chips = [
                            ("fan", "予測ファン", "予測レンジ帯（ファン）"),
                            ("dd_line", "DD単独線", "DD単独予測線"),
                        ]
                        if active_lab:
                            raw_chips.extend([
                                ("lab_line", "LAB単独線", "LAB単独基準線"),
                                ("lab_tpsl", "LAB TP/SL", "LAB TP/SL"),
                                ("lab_entry", "統合Entry/+1R", "LAB×DD 統合エントリー帯/+1.0R"),
                            ])
                        raw_chips.extend([
                            ("top1", "類似Top-1", "類似実測波形（Top-1）"),
                            ("lvn", "LVN真空帯", "流動性真空帯（LVN加速ゾーン）"),
                            ("hvol", "高ボラ帯", "高ボラ狩り場帯"),
                            ("dip_peak", "押目・利確帯", "押目・利確ゾーン"),
                            ("pdh", "PDH/PDL", "前日/当日高安（PDH/PDL/HOD/LOD）"),
                            ("round", "キリ番", "心理的キリ番節目"),
                            ("spikes", "出来高急増◆", "出来高急増（◆ 2.5x+）"),
                            ("spaghetti", "類似スパゲッティ", "類似日スパゲッティ軌道"),
                            ("vwap_sd", "VWAP±σ", "VWAP±σ"),
                            ("orb", "ORB", "寄り30分高安（ORB）"),
                        ])
                        return [
                            {
                                "id": cid,
                                "label": clbl,
                                "has_data": bool(data_flags.get(cid, False)),
                                "default_on": bool(opt_nm in opt_set),
                            }
                            for cid, clbl, opt_nm in raw_chips
                        ]

                    if use_1m_zoom:
                        z1 = z1_c
                        base_ml_1m = _build_now_and_pos_marklines(cp_c)
                        ma1_data = []
                        if len(z1["times"]) >= 11:
                            fut_start_1m = z1["times"][-11]
                            fut_end_1m = z1["times"][-1]
                            ma1_data.append([
                                {"xAxis": fut_start_1m, "itemStyle": {"color": "rgba(56,189,248,0.035)"}},
                                {"xAxis": fut_end_1m},
                            ])
                            base_ml_1m.append({"xAxis": fut_start_1m, "lineStyle": {"color": "rgba(56,189,248,0.28)", "type": "solid", "width": 1.0}, "label": {"show": False}})

                        pdh_ml_1m = _build_pdh_lines(cur_snap["ref_levels"], cp_c)
                        round_ml_1m = [{"yAxis": cur_snap["round_level"], "lineStyle": {"color": "rgba(250,204,21,.45)", "type": "dotted", "width": 1.0}, "label": _hb(f"節目 {_fmt_cur(cur_snap['round_level'], is_jp)}", "#fde047")}] if (cur_snap["round_level"] > 0 and cp_c > 0 and abs(cur_snap["round_level"] - cp_c) / cp_c <= 0.05) else []
                        lab_entry_ml_1m = [{"yAxis": cur_snap["fusion"]["fusion_half_r_px"], "lineStyle": {"color": "#facc15", "type": "dashed", "width": 1.1, "opacity": 0.65}, "label": _hb(f"+1.0R半分 {_fmt_cur(cur_snap['fusion']['fusion_half_r_px'], is_jp)}", "#fde047")}] if (cur_snap["fusion"].get("has_lab") and cp_c > 0 and abs(cur_snap["fusion"]["fusion_half_r_px"] - cp_c) / cp_c <= 0.08) else []
                        lab_tpsl_ml_1m = []
                        if active_lab and cp_c > 0:
                            for lbl, ks, col, pos in (("TP", ("tp", "raw_tp"), "#10b981", "insideEndTop"), ("SL", ("sl", "raw_sl"), "#ef4444", "insideEndBottom")):
                                v = float(active_lab.get(ks[0], active_lab.get(ks[1], 0.0)) or 0.0)
                                if v > 0 and abs(v - cp_c) / cp_c <= 0.08:
                                    lab_tpsl_ml_1m.append({"yAxis": round(v, 2), "lineStyle": {"color": col, "type": "dashed", "width": 1.1, "opacity": 0.68}, "label": _hb(f"{lbl} {_fmt_cur(v, is_jp)}", "#6ee7b7" if lbl == "TP" else "#fca5a5", pos)})

                        (nm_u1, col_u1, ls_u1, el_u1, z_u1), (nm_f1, col_f1, ls_f1, el_f1, z_f1), (nm_d1, col_d1, ls_d1, el_d1, z_d1) = _build_3way_branch_styles(z1["p_up"], z1["p_flat"], z1["p_down"])

                        s_1m_base = [
                            {"id": "1分足", "name": "1分足", "type": "candlestick", "xAxisIndex": 0, "yAxisIndex": 0, "data": z1["ohlc"], "itemStyle": {"color": "#10b981", "color0": "#ef4444", "borderColor": "#10b981", "borderColor0": "#ef4444", "borderWidth": 1}, "z": 14},
                            {"id": "9EMA", "name": "9EMA", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": z1["ema9"], "itemStyle": {"color": "#38bdf8"}, "lineStyle": {"color": "#38bdf8", "width": 1.15, "opacity": 0.55}, "emphasis": {"lineStyle": {"width": 2.0, "opacity": 1.0}}, "smooth": 0.12, "showSymbol": False, "z": 7},
                            {"id": "20EMA", "name": "20EMA", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": z1["ema20"], "itemStyle": {"color": "#c084fc"}, "lineStyle": {"color": "#c084fc", "width": 1.15, "opacity": 0.50}, "emphasis": {"lineStyle": {"width": 2.0, "opacity": 1.0}}, "smooth": 0.12, "showSymbol": False, "z": 6},
                            {"id": "VWAP", "name": "VWAP", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": z1["vwap"], "itemStyle": {"color": "#fbbf24"}, "lineStyle": {"color": "#fbbf24", "width": 1.15, "type": "dotted", "opacity": 0.55}, "emphasis": {"lineStyle": {"width": 2.0, "opacity": 1.0}}, "showSymbol": False, "z": 6},
                            {"id": nm_u1, "name": nm_u1, "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": z1["up_path"], "itemStyle": {"color": col_u1}, "lineStyle": ls_u1, "smooth": 0.15, "showSymbol": False, "endLabel": el_u1, "z": z_u1},
                            {"id": nm_f1, "name": nm_f1, "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": z1["flat_path"], "itemStyle": {"color": col_f1}, "lineStyle": ls_f1, "smooth": 0.15, "showSymbol": False, "endLabel": el_f1, "z": z_f1},
                            {"id": nm_d1, "name": nm_d1, "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": z1["down_path"], "itemStyle": {"color": col_d1}, "lineStyle": ls_d1, "smooth": 0.15, "showSymbol": False, "endLabel": el_d1, "z": z_d1},
                            {"id": "1分出来高", "name": "1分出来高", "type": "bar", "xAxisIndex": 1, "yAxisIndex": 1, "data": z1["vol_bars"], "barMaxWidth": 5, "markLine": {"symbol": ["none", "none"], "silent": True, "data": [{"yAxis": z1["avg_vol_1m"], "lineStyle": {"color": "rgba(148,163,184,.30)", "type": "dashed", "width": 1}, "label": {"show": False}}]} if z1["avg_vol_1m"] > 0 else {}},
                            {"id": "疑似CVD", "name": "疑似CVD", "type": "line", "xAxisIndex": 1, "yAxisIndex": 2, "data": z1["cvd"], "itemStyle": {"color": "#22d3ee"}, "lineStyle": {"color": "#22d3ee", "width": 1.5}, "areaStyle": {"color": {"type": "linear", "x": 0, "y": 0, "x2": 0, "y2": 1, "colorStops": [{"offset": 0, "color": "rgba(34,211,238,0.14)"}, {"offset": 1, "color": "rgba(34,211,238,0.0)"}]}}, "showSymbol": False},
                        ]

                        ovl_layers_1m = {
                            "fan": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "dd_line": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "lab_line": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "lab_tpsl": {"series": [], "markLines": lab_tpsl_ml_1m, "markAreas": [], "heatAreas": []},
                            "lab_entry": {"series": [], "markLines": lab_entry_ml_1m, "markAreas": [], "heatAreas": []},
                            "top1": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "lvn": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "hvol": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "dip_peak": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "pdh": {"series": [], "markLines": pdh_ml_1m, "markAreas": [], "heatAreas": []},
                            "round": {"series": [], "markLines": round_ml_1m, "markAreas": [], "heatAreas": []},
                            "spikes": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "spaghetti": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "vwap_sd": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                            "orb": {"series": [], "markLines": [], "markAreas": [], "heatAreas": []},
                        }
                        chips_1m = _build_chip_defs({
                            "lab_tpsl": bool(lab_tpsl_ml_1m),
                            "lab_entry": bool(lab_entry_ml_1m),
                            "pdh": bool(pdh_ml_1m),
                            "round": bool(round_ml_1m),
                        })
                        ovl_cat_1m = {
                            "cfg_sig": f"1m|{cfg_sig_str}",
                            "curr_px": float(cp_c),
                            "is_jp": bool(is_jp),
                            "mark_host_series": "VWAP",
                            "vol_host_series": "1分出来高",
                            "dip_peak_slots": [],
                            "chips": chips_1m,
                            "base": {"series": s_1m_base, "markLines": base_ml_1m, "markAreas": ma1_data},
                            "layers": ovl_layers_1m,
                        }

                        rp1 = 58 if is_jp else 52
                        _render_echarts(
                            {"backgroundColor": "#050811", "legend": {"show": False}, "axisPointer": {"link": [{"xAxisIndex": "all"}]}, "grid": [{"top": 12, "height": "65%", "left": 6, "right": rp1, "containLabel": False}, {"top": "77%", "height": "17%", "left": 6, "right": rp1, "containLabel": False}], "dataZoom": [{"type": "inside", "xAxisIndex": [0, 1], "filterMode": "none"}], "xAxis": [{"type": "category", "gridIndex": 0, "boundaryGap": True, "data": z1["times"], "axisLine": {"lineStyle": {"color": "rgba(148,163,184,.16)"}}, "axisLabel": {"show": False}}, {"type": "category", "gridIndex": 1, "boundaryGap": True, "data": z1["times"], "axisLine": {"lineStyle": {"color": "rgba(148,163,184,.16)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9, "interval": "auto", "hideOverlap": True}}], "yAxis": [{"type": "value", "gridIndex": 0, "position": "right", "scale": True, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.04)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9}}, {"type": "value", "gridIndex": 1, "show": False, "axisPointer": {"show": False}}, {"type": "value", "gridIndex": 1, "position": "right", "scale": True, "splitLine": {"show": False}, "axisLabel": {"color": "#22d3ee", "fontSize": 8}}], "series": s_1m_base},
                            height=chart_h, use_hud_tooltip=True, is_jp=is_jp, enable_fullscreen=True, is_dual_grid=True, chart_key=f"dd_1m_{fc}",
                            finnhub_key=finnhub_k_now, live_symbol=ws_live_sym, is_1m_mode=True, pos_ctx=pos_state, alert_ctx=alert_payload,
                            overlay_catalog=ovl_cat_1m,
                        )
                        _render_chart_footer_and_legend(
                            tr_c, chart_mode, opt_lines, cur_snap["short_3way"], cur_snap["exp_reg"],
                            cur_snap["active_dip_time"], cur_snap["active_peak_time"], cur_snap["cur_vwap_now"], cp_c,
                            is_jp, active_lab, cur_snap["scen_probs"], cur_snap["use_live_basis"], cur_snap["shock_ext_pct"],
                            True, z1, cur_snap["lvn_zones"], cur_snap["open_anchor_info"],
                            cur_snap["disp_locked_p15"], cur_snap["disp_locked_p85"],
                            mode_desc_note=f"1分足マイクロ・ズーム（{z1['target_date']} 直近90本 ＋ 9/20EMA ＋ VWAP ＋ 10分3分岐 ＋ 下段CVD）",
                        )
                    else:
                        oa_cap = f" ｜ 紫線始値補正ON (寄付Gap誤差 {cur_snap['open_anchor_info']['gap_err_pct']:+.2f}%)" if (cur_snap["open_anchor_info"].get("applied") and chart_mode in ("🔒 朝ロック検証", "⚡ 両方重ね")) else ""

                        base_ml_5m = _build_now_and_pos_marklines(cp_c)
                        if tr_c["lunch_idx"] is not None:
                            base_ml_5m.append({"xAxis": tr_c["slots"][tr_c["lunch_idx"]], "lineStyle": {"color": "rgba(148,163,184,.28)", "type": "dashed", "width": 1.0}, "label": _vb("昼休", "#94a3b8")})
                        if "転換時間帯ガイド" in opt_set:
                            for mts, mtl in ([("09:15", "一巡"), ("14:30", "機関"), ("15:25", "引け")] if is_jp else [("10:00", "指標"), ("11:30", "欧州引"), ("15:50", "MOC")]):
                                if mts in tr_c["slots"]:
                                    base_ml_5m.append({"xAxis": mts, "lineStyle": {"color": "rgba(125,211,252,.18)", "type": "dotted", "width": 1.0}, "label": _vb(mtl, "rgba(148,163,184,.80)")})
                        if tr_c["gap_open15"].get("show_gap_target") and cur_snap["prev_px"] > 0:
                            base_ml_5m.append({"yAxis": round(cur_snap["prev_px"], 2), "lineStyle": {"color": "#f97316", "type": "dashed", "width": 1.1, "opacity": 0.65}, "label": _hb(f"窓埋目標 {_fmt_cur(cur_snap['prev_px'], is_jp)}", "#fdba74")})

                        base_ma_5m = []
                        if tr_c["has_actual"] and (not tr_c.get("is_review_closed")) and 0 <= cur_snap["la_idx"] < cur_snap["n_sl_tot"] - 1:
                            now_slot_str = tr_c["slots"][cur_snap["la_idx"]]
                            base_ml_5m.append({"xAxis": now_slot_str, "lineStyle": {"color": "rgba(56,189,248,0.32)", "type": "solid", "width": 1.0}, "label": {"show": False}})
                            base_ma_5m.append([
                                {"xAxis": now_slot_str, "itemStyle": {"color": "rgba(56,189,248,0.032)"}},
                                {"xAxis": tr_c["slots"][-1]},
                            ])

                        s_base_5m = []
                        show_locked_series = bool(chart_mode in ("🔒 朝ロック検証", "⚡ 両方重ね") and (tr_c.get("is_locked") or not tr_c.get("has_actual")))
                        if "VWAP" in opt_set and tr_c["has_actual"]:
                            s_base_5m.append({"id": "VWAP", "name": "VWAP", "type": "line", "connectNulls": True, "xAxisIndex": 0, "yAxisIndex": 0, "data": tr_c["vwap"], "itemStyle": {"color": "#fbbf24"}, "lineStyle": {"color": "#fbbf24", "width": 1.15, "type": "dotted", "opacity": 0.55}, "emphasis": {"lineStyle": {"width": 2.0, "opacity": 1.0}}, "showSymbol": False, "z": 6})
                        if show_locked_series:
                            ib = chart_mode == "⚡ 両方重ね"
                            is_anc_lk = bool(cur_snap["open_anchor_info"].get("applied") and tr_c.get("is_locked"))
                            base_lk_name = "朝ロック(始値補正)" if is_anc_lk else "朝ロック"
                            lkn, lkc, lks = ("朝ロック(無効化済)", "rgba(148,163,184,.28)", {"color": "rgba(148,163,184,.28)", "width": 1.0, "type": "dotted"}) if cur_snap["exp_active"] else (base_lk_name, "#c084fc" if ib else "#38bdf8", {"color": "#c084fc" if ib else "#38bdf8", "width": 1.2 if ib else 1.8, "type": "dashed" if ib else "solid", "opacity": 0.52 if ib else 0.90})
                            s_base_5m.append({"id": lkn, "name": lkn, "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": cur_snap["disp_locked_p50"], "itemStyle": {"color": lkc}, "lineStyle": lks, "emphasis": {"lineStyle": {"width": 2.2, "opacity": 1.0}}, "smooth": 0.12, "showSymbol": False, "z": 8})
                        if chart_mode in ("🔴 ライブ修正", "⚡ 両方重ね") and (not tr_c.get("is_review_closed")):
                            s_base_5m.append({"id": "ライブ修正", "name": "ライブ修正", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": cur_snap["disp_live_p50"], "itemStyle": {"color": "#38bdf8"}, "lineStyle": {"color": "#38bdf8", "width": 2.0, "shadowBlur": 8, "shadowColor": "rgba(56,189,248,.42)"}, "smooth": 0.12, "showSymbol": False, "z": 10})
                        if tr_c["has_actual"]:
                            cf_arr = tr_c.get("carry_forward") or []
                            if any(v is not None for v in cf_arr):
                                s_base_5m.append({"id": "約定待機(補完)", "name": "約定待機(補完)", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": cf_arr, "itemStyle": {"color": "rgba(255,255,255,0.45)"}, "lineStyle": {"color": "rgba(255,255,255,0.45)", "width": 1.4, "type": "dashed"}, "showSymbol": False, "z": 13})
                            s_base_5m.append({
                                "id": "当日実測",
                                "name": "当日実測",
                                "type": "line",
                                "connectNulls": True,
                                "xAxisIndex": 0,
                                "yAxisIndex": 0,
                                "data": tr_c["actual"],
                                "itemStyle": {"color": "#ffffff"},
                                "lineStyle": {"color": "#ffffff", "width": 2.5, "shadowBlur": 8, "shadowColor": "rgba(255,255,255,.45)"},
                                "areaStyle": {"color": {"type": "linear", "x": 0, "y": 0, "x2": 0, "y2": 1, "colorStops": [{"offset": 0, "color": "rgba(255,255,255,0.14)"}, {"offset": 1, "color": "rgba(255,255,255,0.0)"}]}},
                                "smooth": False,
                                "showSymbol": False,
                                "z": 14,
                            })

                        s3w_c = cur_snap["short_3way"]
                        show_3w = bool("場中30分・3分岐点線（スコア比%）" in opt_set and s3w_c.get("active") and (not tr_c.get("is_review_closed")))
                        if show_3w:
                            for nm, pk, col, ls_3w, el_3w, z_3w in zip(
                                ("上昇分岐", "横ばい分岐", "下落分岐"),
                                ("up_path", "flat_path", "down_path"),
                                *zip(*[(c, ls, el, z) for _, c, ls, el, z in _build_3way_branch_styles(s3w_c["p_up"], s3w_c["p_flat"], s3w_c["p_down"])]),
                            ):
                                s_base_5m.append({"id": nm, "name": nm, "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": s3w_c[pk], "itemStyle": {"color": col}, "lineStyle": ls_3w, "smooth": 0.15, "showSymbol": False, "endLabel": el_3w, "z": z_3w})

                        is_near_close = bool(tr_c["has_actual"] and cur_snap["la_idx"] >= 0 and (cur_snap["n_sl_tot"] - 1 - cur_snap["la_idx"]) < 6)
                        skip_dip_peak_marks = bool(tr_c.get("is_review_closed") or (is_near_close and cur_snap["use_live_basis"]))

                        rpts_all = []
                        if not skip_dip_peak_marks:
                            rpts_all.extend([
                                {"name": "押目", "value": [cur_snap["active_dip_time"], cur_snap["active_dip_px"]], "itemStyle": {"color": "#10b981", "borderColor": "#050811", "borderWidth": 1}},
                                {"name": "高値", "value": [cur_snap["active_peak_time"], cur_snap["active_peak_px"]], "itemStyle": {"color": "#f43f5e", "borderColor": "#050811", "borderWidth": 1}},
                            ])
                        if tr_c["has_actual"] and (not tr_c.get("is_review_closed")) and cur_snap["la_idx"] >= 0:
                            cf_a = tr_c.get("carry_forward") or []
                            now_y = cf_a[cur_snap["la_idx"]] if (cur_snap["la_idx"] < len(cf_a) and cf_a[cur_snap["la_idx"]] is not None) else tr_c["actual"][tr_c["last_act_idx"]]
                            rpts_all.append({"name": "NOW", "value": [tr_c["slots"][cur_snap["la_idx"]], now_y], "itemStyle": {"color": "#ffffff"}})
                        if tr_c["cvd_div"].get("marker"):
                            rpts_all.append({"name": tr_c["cvd_div"]["marker"]["name"], "value": [tr_c["cvd_div"]["marker"]["time"], tr_c["cvd_div"]["marker"]["price"]], "itemStyle": {"color": tr_c["cvd_div"]["marker"]["color"], "borderColor": "#050811", "borderWidth": 1}})

                        decluttered_pts = _declutter_pulse_points(rpts_all, tr_c["slots"])
                        now_pts = [pt for pt in decluttered_pts if str(pt.get("name", "")) == "NOW"]
                        pin_pts = [pt for pt in decluttered_pts if str(pt.get("name", "")) != "NOW"]
                        if pin_pts:
                            s_base_5m.append({"id": "重要ピン", "name": "重要ピン", "type": "scatter", "xAxisIndex": 0, "yAxisIndex": 0, "data": pin_pts, "symbolSize": 6, "label": {"show": True, "position": "top", "formatter": "{b}", "color": "#e2e8f0", "fontSize": 8.4, "fontWeight": "bold"}, "z": 14})
                        s_base_5m.append({"id": "重要点", "name": "重要点", "type": "effectScatter", "xAxisIndex": 0, "yAxisIndex": 0, "data": now_pts, "symbolSize": 8, "rippleEffect": {"brushType": "stroke", "scale": 2.8}, "label": {"show": True, "position": "top", "formatter": "{b}", "color": "#ffffff", "fontSize": 8.8, "fontWeight": "bold"}, "z": 15})

                        s_base_5m.append({"id": "平均出来高", "name": "平均出来高", "type": "line", "xAxisIndex": 1, "yAxisIndex": 1, "data": tr_c["vols"], "lineStyle": {"color": "rgba(148,163,184,.30)", "width": 1.0, "type": "dashed"}, "showSymbol": False, "silent": True})
                        if tr_c["has_actual"] and any(v is not None for v in tr_c["actual_vols"]):
                            s_base_5m.append({"id": "当日出来高", "name": "当日出来高", "type": "bar", "xAxisIndex": 1, "yAxisIndex": 1, "data": [{"value": 0, "itemStyle": {"color": "transparent"}} if vi is None else {"value": vi, "itemStyle": {"color": "rgba(16,185,129,.48)" if di > 0 else "rgba(239,68,68,.48)"}} for vi, di in zip(tr_c["actual_vols"], tr_c["actual_dirs"])], "barMaxWidth": 4})
                            s_base_5m.append({"id": "疑似CVD", "name": "疑似CVD", "type": "line", "connectNulls": True, "xAxisIndex": 1, "yAxisIndex": 2, "data": tr_c["cvd_arr"], "itemStyle": {"color": "#22d3ee"}, "lineStyle": {"color": "#22d3ee", "width": 1.5}, "areaStyle": {"color": {"type": "linear", "x": 0, "y": 0, "x2": 0, "y2": 1, "colorStops": [{"offset": 0, "color": "rgba(34,211,238,0.14)"}, {"offset": 1, "color": "rgba(34,211,238,0.0)"}]}}, "showSymbol": False, "markLine": {"symbol": ["none", "none"], "silent": True, "data": [{"yAxis": 0, "lineStyle": {"color": "rgba(148,163,184,.25)", "type": "dotted", "width": 1}, "label": {"show": False}}]}})

                        ilv = chart_mode in ("🔴 ライブ修正", "⚡ 両方重ね") and tr_c["has_actual"] and (not tr_c.get("is_review_closed"))
                        c15, cbd, c32, cbdi = (cur_snap["disp_live_p15"], cur_snap["disp_live_bdiff"], cur_snap["disp_live_p32"], cur_snap["disp_live_bdiff_in"]) if ilv else (cur_snap["disp_locked_p15"], cur_snap["disp_locked_bdiff"], cur_snap["disp_locked_p32"], cur_snap["disp_locked_bdiff_in"])
                        fan_series = [
                            {"id": "outer_base", "name": "outer_base", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": c15, "stack": "fan_out", "lineStyle": {"opacity": 0}, "smooth": 0.15, "showSymbol": False, "silent": True, "z": 1},
                            {"id": "10-90%分位帯", "name": "10-90%分位帯", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": cbd, "stack": "fan_out", "lineStyle": {"opacity": 0}, "areaStyle": {"color": "rgba(99,102,241,.05)"}, "smooth": 0.15, "showSymbol": False, "silent": True, "z": 1},
                            {"id": "inner_base", "name": "inner_base", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": c32, "stack": "fan_in", "lineStyle": {"opacity": 0}, "smooth": 0.15, "showSymbol": False, "silent": True, "z": 2},
                            {"id": "コア帯", "name": "コア帯", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": cbdi, "stack": "fan_in", "itemStyle": {"color": "#38bdf8"}, "lineStyle": {"opacity": 0}, "areaStyle": {"color": "rgba(56,189,248,.11)"}, "smooth": 0.15, "showSymbol": False, "silent": True, "z": 2},
                        ]

                        dd_line_data = tr_c.get("dd_only_p50") or []
                        dd_line_series = [{"id": "DD単独線", "name": "DD単独線", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": dd_line_data, "itemStyle": {"color": "#f59e0b"}, "lineStyle": {"color": "#f59e0b", "width": 1.3, "type": "dotted", "opacity": 0.85}, "smooth": 0.12, "showSymbol": False, "z": 9}] if any(v is not None for v in dd_line_data) else []

                        lab_line_data = tr_c.get("lab_only_p50") or []
                        lab_line_series = [{"id": "LAB単独線", "name": "LAB単独線", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": lab_line_data, "itemStyle": {"color": "#10b981"}, "lineStyle": {"color": "#10b981", "width": 1.3, "type": "dotted", "opacity": 0.85}, "smooth": 0.12, "showSymbol": False, "z": 9}] if any(v is not None for v in lab_line_data) else []

                        top1_series = []
                        if isinstance(med_info, dict) and med_info.get("data"):
                            sc_m = cur_snap["shock_mult"]
                            d_m = [round(v * sc_m, 2) if v is not None else None for v in med_info["data"]]
                            top1_series.append({"id": "類似実測(Top-1)", "name": "類似実測(Top-1)", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": d_m, "itemStyle": {"color": "#f59e0b"}, "lineStyle": {"color": "#f59e0b", "width": 1.15, "opacity": 0.48}, "emphasis": {"lineStyle": {"width": 2.0, "opacity": 1.0}}, "smooth": 0.12, "showSymbol": False, "z": 6})

                        spag_series = []
                        for ap in tr_c["knn_match"].get("analog_paths", []):
                            sc_a = cur_snap["shock_mult"]
                            d_a = [round(v * sc_a, 2) if v is not None else None for v in ap["data"]]
                            spag_series.append({"id": f"類似_{ap['date']}", "name": f"類似_{ap['date']}", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": d_a, "lineStyle": {"color": "#94a3b8", "width": 0.85, "opacity": 0.12}, "emphasis": {"lineStyle": {"width": 1.6, "opacity": 0.75}}, "smooth": 0.15, "showSymbol": False, "z": 2})

                        vwap_sd_series = [
                            {"id": nm, "name": nm, "type": "line", "connectNulls": True, "xAxisIndex": 0, "yAxisIndex": 0, "data": tr_c[k], "lineStyle": {"color": c, "width": 0.85, "type": tp, "opacity": 0.45}, "emphasis": {"lineStyle": {"width": 1.5, "opacity": 0.95}}, "showSymbol": False, "z": 5}
                            for nm, k, c, tp in (("VWAP+1σ", "vwap_p1", "rgba(251,191,36,.55)", "dashed"), ("VWAP-1σ", "vwap_m1", "rgba(251,191,36,.55)", "dashed"), ("VWAP+2σ", "vwap_p2", "rgba(239,68,68,.48)", "dotted"), ("VWAP-2σ", "vwap_m2", "rgba(16,185,129,.48)", "dotted"))
                        ] if tr_c["has_actual"] else []

                        spikes_series = [
                            {"id": "出来高急増", "name": "出来高急増", "type": "scatter", "xAxisIndex": 0, "yAxisIndex": 0, "symbol": "diamond", "symbolSize": 7, "data": [{"value": [sp["time"], sp["price"]], "itemStyle": {"color": "#10b981" if sp["dir"] > 0 else "#ef4444", "borderColor": "#ffffff", "borderWidth": 1}} for sp in tr_c["vol_spikes"]], "z": 12}
                        ] if tr_c["vol_spikes"] else []

                        lvn_ma = []
                        if cur_snap["lvn_zones"]:
                            for lz in cur_snap["lvn_zones"]:
                                l_bg = "rgba(34,211,238,.045)" if lz.get("dir") == "UP" else "rgba(244,114,182,.045)"
                                l_bd = "rgba(34,211,238,.25)" if lz.get("dir") == "UP" else "rgba(244,114,182,.25)"
                                l_tc = "#67e8f9" if lz.get("dir") == "UP" else "#f9a8d4"
                                lvn_ma.append([{"name": "LVN真空帯", "yAxis": lz["lo"], "itemStyle": {"color": l_bg, "borderColor": l_bd, "borderWidth": 0.5}, "label": {"position": "insideMiddleTop", "color": l_tc, "fontSize": 7.6, "backgroundColor": "rgba(5,8,17,.88)", "padding": [1, 3], "borderRadius": 2}}, {"yAxis": lz["hi"]}])

                        dip_peak_ma, dip_peak_heat, dip_peak_slots = [], [], []
                        if cur_snap["vp"]["overhead_pct"] >= 25.0 and not cur_snap["exp_active"]:
                            dip_peak_ma.append([{"name": "売り壁", "yAxis": round(cur_snap["vp"]["res_px"] * 0.996, 2), "itemStyle": {"color": "rgba(168,85,247,.055)", "borderColor": "rgba(168,85,247,.25)", "borderWidth": 0.5}, "label": {"position": "insideMiddleTop", "color": "#d8b4fe", "fontSize": 7.8, "backgroundColor": "rgba(5,8,17,.88)", "padding": [1, 3], "borderRadius": 2}}, {"yAxis": round(cur_snap["vp"]["res_px"] * 1.004, 2)}])

                        cdi, cpi = (tr_c["live_dip_idx"], tr_c["live_peak_idx"]) if cur_snap["use_live_basis"] else (tr_c["locked_dip_idx"], tr_c["locked_peak_idx"])
                        if not skip_dip_peak_marks:
                            for idx_center in (cdi, cpi):
                                for k_off in range(-4, 5):
                                    s_i = idx_center + k_off
                                    if 0 <= s_i < cur_snap["n_sl_tot"]:
                                        dip_peak_slots.append(tr_c["slots"][s_i])
                            dip_peak_heat.append([
                                {"name": "押目帯", "xAxis": tr_c["slots"][max(0, cdi - 2)], "y": "73.5%", "itemStyle": {"color": "rgba(16,185,129,.55)"}, "label": {"show": True, "position": "top", "distance": 1, "color": "#6ee7b7", "fontSize": 7.6, "backgroundColor": "rgba(5,8,17,.90)", "padding": [0, 3], "borderRadius": 2}},
                                {"xAxis": tr_c["slots"][min(cur_snap["n_sl_tot"] - 1, cdi + 2)], "y": "75.2%"},
                            ])
                            dip_peak_heat.append([
                                {"name": "利確帯", "xAxis": tr_c["slots"][max(0, cpi - 2)], "y": "73.5%", "itemStyle": {"color": "rgba(239,68,68,.55)"}, "label": {"show": True, "position": "top", "distance": 1, "color": "#fca5a5", "fontSize": 7.6, "backgroundColor": "rgba(5,8,17,.90)", "padding": [0, 3], "borderRadius": 2}},
                                {"xAxis": tr_c["slots"][min(cur_snap["n_sl_tot"] - 1, cpi + 2)], "y": "75.2%"},
                            ])

                        hvol_heat = []
                        for hz in tr_c.get("high_vol_zones", []):
                            show_hz_lbl = bool(hz.get("show_label", hz.get("width_slots", 3) >= 3))
                            hvol_heat.append([
                                {"name": f"±{hz['avg_move_pct']:.1f}%", "xAxis": hz["start_slot"], "y": "73.5%", "itemStyle": {"color": "rgba(245,158,11,.38)"}, "label": {"show": show_hz_lbl, "position": "top", "distance": 1, "color": "#fbbf24", "fontSize": 7.4, "backgroundColor": "rgba(5,8,17,.88)", "padding": [0, 3], "borderRadius": 2}},
                                {"xAxis": hz["end_slot"], "y": "75.2%"},
                            ])

                        pdh_ml_5m = _build_pdh_lines(cur_snap["ref_levels"], cp_c)
                        round_ml_5m = [{"yAxis": cur_snap["round_level"], "lineStyle": {"color": "rgba(250,204,21,.45)", "type": "dotted", "width": 1.0}, "label": _hb(f"節目 {_fmt_cur(cur_snap['round_level'], is_jp)}", "#fde047")}] if cur_snap["round_level"] > 0 else []
                        orb_ml_5m = []
                        if tr_c["orb_high"] and tr_c["orb_low"]:
                            orb_ml_5m.extend([{"yAxis": tr_c["orb_high"], "lineStyle": {"color": "rgba(56,189,248,.38)", "type": "dashed", "width": 1.0}, "label": _hb("ORB高", "#7dd3fc")}, {"yAxis": tr_c["orb_low"], "lineStyle": {"color": "rgba(244,63,94,.38)", "type": "dashed", "width": 1.0}, "label": _hb("ORB安", "#fda4af", "insideEndBottom")}])
                            if cur_snap["exp_active"] and (orng := max(float(tr_c["orb_high"]) - float(tr_c["orb_low"]), 0.0)) > 0 and cp_c > 0:
                                oext = round(float(tr_c["orb_low"]) + orng * 1.618, 2) if cur_snap["exp_dir"] == "UP" else round(max(float(tr_c["orb_high"]) - orng * 1.618, cp_c * 0.5), 2)
                                if abs(oext - cp_c) / cp_c <= 0.14:
                                    orb_ml_5m.append({"yAxis": oext, "lineStyle": {"color": "rgba(34,211,238,.55)" if cur_snap["exp_dir"] == "UP" else "rgba(251,113,133,.55)", "type": "dotted", "width": 1.1}, "label": _hb(f"ORB拡張1.618 {_fmt_cur(oext, is_jp)}", "#67e8f9" if cur_snap["exp_dir"] == "UP" else "#fda4af", "insideEndTop" if cur_snap["exp_dir"] == "UP" else "insideEndBottom")})

                        lab_entry_ml_5m, lab_entry_ma_5m = [], []
                        if cur_snap["fusion"].get("has_lab") and cp_c > 0:
                            if abs(cur_snap["fusion"]["fusion_half_r_px"] - cp_c) / cp_c <= 0.12:
                                lab_entry_ml_5m.append({"yAxis": cur_snap["fusion"]["fusion_half_r_px"], "lineStyle": {"color": "#facc15", "type": "dashed", "width": 1.1, "opacity": 0.65}, "label": _hb(f"+1.0R半分 {_fmt_cur(cur_snap['fusion']['fusion_half_r_px'], is_jp)}", "#fde047")})
                            if cur_snap["fusion"]["entry_zone_hi"] > cur_snap["fusion"]["entry_zone_lo"] > 0 and abs(cur_snap["fusion"]["entry_zone_lo"] - cp_c) / cp_c <= 0.12:
                                lab_entry_ma_5m.append([{"name": "統合Entry帯", "yAxis": cur_snap["fusion"]["entry_zone_lo"], "itemStyle": {"color": "rgba(16,185,129,.05)", "borderColor": "rgba(16,185,129,.28)", "borderWidth": 0.6}, "label": {"position": "insideMiddleTop", "color": "#6ee7b7", "fontSize": 7.8, "backgroundColor": "rgba(5,8,17,.88)", "padding": [1, 4], "borderRadius": 2}}, {"yAxis": cur_snap["fusion"]["entry_zone_hi"]}])

                        lab_tpsl_ml_5m = []
                        lab_tpsl_hidden = False
                        if active_lab and cp_c > 0:
                            for lbl, ks, col, pos in (("TP", ("tp", "raw_tp"), "#10b981", "insideEndTop"), ("SL", ("sl", "raw_sl"), "#ef4444", "insideEndBottom")):
                                v = float(active_lab.get(ks[0], active_lab.get(ks[1], 0.0)) or 0.0)
                                if v > 0:
                                    if abs(v - cp_c) / cp_c <= 0.12:
                                        lab_tpsl_ml_5m.append({"yAxis": round(v, 2), "lineStyle": {"color": col, "type": "dashed", "width": 1.1, "opacity": 0.68}, "label": _hb(f"{lbl} {_fmt_cur(v, is_jp)}", "#6ee7b7" if lbl == "TP" else "#fca5a5", pos)})
                                    else:
                                        lab_tpsl_hidden = True
                            d2a = active_lab.get("daily_2y") if isinstance(active_lab.get("daily_2y"), dict) else {}
                            m10a = active_lab.get("macro_10y") if isinstance(active_lab.get("macro_10y"), dict) else {}
                            for la, rp, ca in (("OB支持", active_lab.get("ob_support_px"), "#34d399"), ("HVN壁", d2a.get("hvn_wall_price"), "#c084fc"), ("10Y POC", m10a.get("poc_10y_price"), "#fbbf24")):
                                try:
                                    if rp is not None and float(rp) > 0 and abs(float(rp) - cp_c) / cp_c <= 0.12:
                                        lab_tpsl_ml_5m.append({"yAxis": round(float(rp), 2), "lineStyle": {"color": ca, "type": "dotted", "width": 1.0, "opacity": 0.55}, "label": _hb(f"{la} {_fmt_cur(float(rp), is_jp)}", ca)})
                                except Exception:
                                    pass

                        ovl_layers_5m = {
                            "fan": {"series": fan_series, "markLines": [], "markAreas": [], "heatAreas": []},
                            "dd_line": {"series": dd_line_series, "markLines": [], "markAreas": [], "heatAreas": []},
                            "lab_line": {"series": lab_line_series, "markLines": [], "markAreas": [], "heatAreas": []},
                            "lab_tpsl": {"series": [], "markLines": lab_tpsl_ml_5m, "markAreas": [], "heatAreas": []},
                            "lab_entry": {"series": [], "markLines": lab_entry_ml_5m, "markAreas": lab_entry_ma_5m, "heatAreas": []},
                            "top1": {"series": top1_series, "markLines": [], "markAreas": [], "heatAreas": []},
                            "lvn": {"series": [], "markLines": [], "markAreas": lvn_ma, "heatAreas": []},
                            "hvol": {"series": [], "markLines": [], "markAreas": [], "heatAreas": hvol_heat},
                            "dip_peak": {"series": [], "markLines": [], "markAreas": dip_peak_ma, "heatAreas": dip_peak_heat},
                            "pdh": {"series": [], "markLines": pdh_ml_5m, "markAreas": [], "heatAreas": []},
                            "round": {"series": [], "markLines": round_ml_5m, "markAreas": [], "heatAreas": []},
                            "spikes": {"series": spikes_series, "markLines": [], "markAreas": [], "heatAreas": []},
                            "spaghetti": {"series": spag_series, "markLines": [], "markAreas": [], "heatAreas": []},
                            "vwap_sd": {"series": vwap_sd_series, "markLines": [], "markAreas": [], "heatAreas": []},
                            "orb": {"series": [], "markLines": orb_ml_5m, "markAreas": [], "heatAreas": []},
                        }

                        chips_5m = _build_chip_defs({
                            "fan": bool(fan_series),
                            "dd_line": bool(dd_line_series),
                            "lab_line": bool(lab_line_series),
                            "lab_tpsl": bool(lab_tpsl_ml_5m),
                            "lab_entry": bool(lab_entry_ml_5m or lab_entry_ma_5m),
                            "top1": bool(top1_series),
                            "lvn": bool(lvn_ma),
                            "hvol": bool(hvol_heat),
                            "dip_peak": bool(dip_peak_ma or dip_peak_heat),
                            "pdh": bool(pdh_ml_5m),
                            "round": bool(round_ml_5m),
                            "spikes": bool(spikes_series),
                            "spaghetti": bool(spag_series),
                            "vwap_sd": bool(vwap_sd_series),
                            "orb": bool(orb_ml_5m),
                        })

                        mark_host_5m = "ライブ修正" if (chart_mode in ("🔴 ライブ修正", "⚡ 両方重ね") and (not tr_c.get("is_review_closed"))) else (s_base_5m[0]["name"] if s_base_5m else "当日実測")
                        ovl_cat_5m = {
                            "cfg_sig": f"5m|{cfg_sig_str}",
                            "curr_px": float(cp_c),
                            "is_jp": bool(is_jp),
                            "mark_host_series": mark_host_5m,
                            "vol_host_series": "平均出来高",
                            "dip_peak_slots": dip_peak_slots,
                            "chips": chips_5m,
                            "base": {"series": s_base_5m, "markLines": base_ml_5m, "markAreas": base_ma_5m},
                            "layers": ovl_layers_5m,
                        }

                        full_mode_note = f"{mode_desc_full}{oa_cap}{' ※LAB TP/SLの一部は現在値±12%外のため非表示' if (lab_tpsl_hidden and 'LAB TP/SL' in opt_set) else ''}"

                        if chart_mode in ("🔒 朝ロック検証", "⚡ 両方重ね"):
                            if tr_c["verify"]["has_verify"]:
                                v = tr_c["verify"]
                                anc_extra = ""
                                if cur_snap["open_anchor_info"].get("applied"):
                                    anc_errs = [abs(a - m) / max(m, 1e-4) * 100.0 for a, m in zip(tr_c["actual"], cur_snap["disp_locked_p50"]) if a is not None and m is not None]
                                    if anc_errs:
                                        anc_in = sum(1 for a, lo, hi in zip(tr_c["actual"], cur_snap["disp_locked_p15"], cur_snap["disp_locked_p85"]) if a is not None and lo is not None and hi is not None and lo <= a <= hi)
                                        anc_cone_pct = round(anc_in / len(anc_errs) * 100.0, 1)
                                        anc_err_pct = round(float(np.mean(anc_errs)), 2)
                                        anc_extra = f' ｜ 始値補正後(日中波形のみ): 収束率 <b style="color:#7dd3fc;">{anc_cone_pct}%</b> / 平均誤差 <b>{anc_err_pct}%</b>'
                                st.markdown(f'<div class="dd-quant-box"><b>寄り前ロック予測 vs 当日実測 検証（実測 {v["n_pts"]}本）</b><br>・<b>生ロック(Gap込) 収束率:</b> <b style="color:#fde047;">{v["in_cone_pct"]}%</b> ｜ <b>平均誤差:</b> <b>{v["err_pct"]}%</b>{anc_extra}</div>', unsafe_allow_html=True)
                            elif tr_c["has_actual"] and not tr_c["is_locked"]:
                                st.markdown('<div class="dd-sync-warn"><b>本日は寄り前2時間以内の事前ロックがないため「朝ロック検証」対象外</b><br>リーク防止のため、寄り前2時間以内に保存された予測のみを答え合わせ対象としています（現在はライブ修正軌道を基準に表示中）。</div>', unsafe_allow_html=True)

                        rp5 = (60 if is_jp else 54) if show_3w else (52 if is_jp else 46)
                        _render_echarts(
                            {"backgroundColor": "#050811", "legend": {"show": False}, "axisPointer": {"link": [{"xAxisIndex": "all"}]}, "grid": [{"top": 12, "height": "65%", "left": 6, "right": rp5, "containLabel": False}, {"top": "77%", "height": "17%", "left": 6, "right": rp5, "containLabel": False}], "dataZoom": [{"type": "inside", "xAxisIndex": [0, 1], "filterMode": "none"}], "xAxis": [{"type": "category", "gridIndex": 0, "boundaryGap": False, "data": tr_c["slots"], "axisLine": {"lineStyle": {"color": "rgba(148,163,184,.16)"}}, "axisLabel": {"show": False}}, {"type": "category", "gridIndex": 1, "boundaryGap": False, "data": tr_c["slots"], "axisLine": {"lineStyle": {"color": "rgba(148,163,184,.16)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9, "interval": "auto", "hideOverlap": True}}], "yAxis": [{"type": "value", "gridIndex": 0, "position": "right", "scale": True, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.04)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9}}, {"type": "value", "gridIndex": 1, "show": False, "axisPointer": {"show": False}}, {"type": "value", "gridIndex": 1, "position": "right", "scale": True, "splitLine": {"show": False}, "axisLabel": {"color": "#22d3ee", "fontSize": 8}}], "series": s_base_5m},
                            height=chart_h, use_hud_tooltip=True, is_jp=is_jp, enable_fullscreen=True, is_dual_grid=True, chart_key=f"dd_5m_{fc}",
                            finnhub_key=finnhub_k_now, live_symbol=ws_live_sym, is_1m_mode=False, pos_ctx=pos_state, alert_ctx=alert_payload,
                            overlay_catalog=ovl_cat_5m,
                        )

                        _render_chart_footer_and_legend(
                            tr_c, chart_mode, opt_lines, s3w_c, cur_snap["exp_reg"],
                            cur_snap["active_dip_time"], cur_snap["active_peak_time"], cur_snap["cur_vwap_now"], cp_c,
                            is_jp, active_lab, cur_snap["scen_probs"], cur_snap["use_live_basis"], cur_snap["shock_ext_pct"],
                            False, None, cur_snap["lvn_zones"], cur_snap["open_anchor_info"],
                            cur_snap["disp_locked_p15"], cur_snap["disp_locked_p85"],
                            mode_desc_note=full_mode_note,
                        )

                if pc_cockpit:
                    left_col, right_col = st.columns([1.85, 1.0], gap="medium")
                    with right_col:
                        st.markdown('<div class="dd-cockpit-right">', unsafe_allow_html=True)
                        _render_command_dock("pc", rerun_on_pos=False)
                        st.markdown('</div>', unsafe_allow_html=True)
                    with left_col:
                        _render_chart_column_core(480)
                else:
                    _render_chart_column_core(420)
                    _render_command_dock("mob", rerun_on_pos=True)

            elif active_tab == "マクロ・曜日":
                hc_m = _ensure_heavy_static_loaded()
                eh_m = hc_m.get("earnings_hist") or data_st.get("earnings_hist") or []
                d_cells = "".join(f'<div class="dd-dow-cell" style="{"border:1.5px solid #fde047;background:rgba(250,204,21,.10);" if d["dow"]==next_wd else ""}"><div style="font-size:9.8px;color:{"#fde047" if d["dow"]==next_wd else "#94a3b8"};font-weight:800;">{d["label"]}曜 {"★対象" if d["dow"]==next_wd else ""}</div><div style="font-family:JetBrains Mono,monospace;font-size:12px;font-weight:800;color:{"#10b981" if d["avg"]>=0 else "#ef4444"};margin-top:2px;">{d["avg"]:+.2f}%</div><div style="font-size:9.2px;color:#cbd5e1;">勝率 {d["wr"]}%</div></div>' for d in dow_stats)
                st.markdown(f'<div class="dd-dark-box"><b>DAY-OF-WEEK EDGE // 曜日別アノマリー（過去1年実測・対象日={cur_snap["traj"]["target_date"]}）</b><div class="dd-dow-grid">{d_cells}</div></div>', unsafe_allow_html=True)
                if (hm := _compute_dow_intraday_heatmap(cur_snap["df_5m"], is_jp)).get("valid"):
                    st.markdown('<div class="dd-sec-hdr">曜日 × 30分時間帯 期待値ヒートマップ（過去60日5分足集計）</div>', unsafe_allow_html=True)
                    bb, wb = hm.get("best"), hm.get("worst")
                    if bb or wb:
                        b_txt = f"ベスト: <b>{html.escape(bb[1])}</b> ({bb[0]:+.2f}% / 勝率{bb[2]}% / N={bb[3]})" if bb else ""
                        w_txt = f"ワースト: <b>{html.escape(wb[1])}</b> ({wb[0]:+.2f}% / 勝率{wb[2]}% / N={wb[3]})" if wb else ""
                        st.markdown(f'<div class="dd-dark-box" style="padding:6px 9px;margin-bottom:5px;font-size:10.8px;">{b_txt}　｜　{w_txt}</div>', unsafe_allow_html=True)
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"position": "top", "backgroundColor": "rgba(5,8,17,.94)", "borderColor": "#38bdf8", "textStyle": {"color": "#f8fafc", "fontSize": 10.5, "fontFamily": "JetBrains Mono, monospace"}}, "grid": {"top": 10, "bottom": 52, "left": 8, "right": 14, "containLabel": True}, "xAxis": {"type": "category", "data": hm["x_labels"], "axisLabel": {"color": "#94a3b8", "fontSize": 9, "interval": 0, "rotate": 35, "hideOverlap": True}, "splitArea": {"show": True}}, "yAxis": {"type": "category", "data": hm["y_labels"], "axisLabel": {"color": "#e2e8f0", "fontSize": 10, "fontWeight": "bold"}, "splitArea": {"show": True}}, "visualMap": {"min": -hm["vmax"], "max": hm["vmax"], "calculable": False, "orient": "horizontal", "left": "center", "bottom": 0, "itemWidth": 10, "itemHeight": 90, "textStyle": {"color": "#94a3b8", "fontSize": 9}, "inRange": {"color": ["#dc2626", "#1e293b", "#10b981"]}}, "series": [{"name": "30分期待値", "type": "heatmap", "data": hm["data"], "label": {"show": False}, "emphasis": {"itemStyle": {"borderColor": "#ffffff", "borderWidth": 1}}}]}, 230, chart_key=f"dd_hm_{fc}")
                if cur_snap["macro_sens"]:
                    if (rc := _compute_rolling_macro_corr(df_1d_closed["Close"], cur_snap["macro_data"].get(cur_snap["macro_sens"][0]["key"], {}))).get("valid"):
                        dec = '<span style="background:#111827;border:1px solid #f59e0b;color:#fde047;padding:1px 6px;border-radius:4px;font-size:9.4px;font-weight:800;">デカップリング検知（個別材料主導相場）</span>' if rc.get("decoupled") else ""
                        st.markdown(f'<div class="dd-sec-hdr"><span>ローリング相関（20日 vs 60日）＆ 20日β推移 — {html.escape(rc["label"])}</span>{dec}</div>', unsafe_allow_html=True)
                        _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "backgroundColor": "rgba(5,8,17,.94)", "borderColor": "rgba(56,189,248,.45)", "textStyle": {"color": "#f8fafc", "fontSize": 10}}, "legend": {"type": "scroll", "data": ["20日相関", "60日相関", "20日β"], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "grid": {"top": 30, "bottom": 22, "left": 8, "right": 34, "containLabel": True}, "xAxis": {"type": "category", "boundaryGap": False, "data": rc["dates"], "axisLabel": {"color": "#94a3b8", "fontSize": 9, "interval": "auto", "hideOverlap": True}}, "yAxis": [{"type": "value", "min": -1, "max": 1, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.05)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9}}, {"type": "value", "position": "right", "scale": True, "splitLine": {"show": False}, "axisLabel": {"color": "#fbbf24", "fontSize": 8.5}}], "series": [{"name": "20日相関", "type": "line", "yAxisIndex": 0, "data": rc["c20"], "itemStyle": {"color": "#38bdf8"}, "lineStyle": {"color": "#38bdf8", "width": 2.0}, "showSymbol": False}, {"name": "60日相関", "type": "line", "yAxisIndex": 0, "data": rc["c60"], "itemStyle": {"color": "#c084fc"}, "lineStyle": {"color": "#c084fc", "width": 1.6, "type": "dashed"}, "showSymbol": False}, {"name": "20日β", "type": "line", "yAxisIndex": 1, "data": rc["b20"], "itemStyle": {"color": "#fbbf24"}, "lineStyle": {"color": "rgba(251,191,36,.55)", "width": 1.2}, "areaStyle": {"color": "rgba(251,191,36,.10)"}, "showSymbol": False}]}, 225, chart_key=f"dd_rc_{fc}")
                    st.markdown('<div class="dd-sec-hdr">マクロ感応度マトリクス（過去90営業日の相関係数）</div>', unsafe_allow_html=True)
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis"}, "grid": {"top": 12, "bottom": 20, "left": 6, "right": 14, "containLabel": True}, "xAxis": {"type": "value", "min": -1, "max": 1, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.06)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9.5}}, "yAxis": {"type": "category", "data": [x["label"] for x in cur_snap["macro_sens"]][::-1], "axisLabel": {"color": "#e2e8f0", "fontSize": 10.5}}, "series": [{"type": "bar", "data": [{"value": x["corr"], "itemStyle": {"color": "#10b981" if x["corr"] >= 0 else "#ef4444"}} for x in cur_snap["macro_sens"][::-1]]}]}, 215, chart_key=f"dd_ms_{fc}")
                if eh := [e for e in eh_m if e["est"] is not None or e["rep"] is not None]:
                    st.markdown('<div class="dd-sec-hdr">決算サプライズ（予想EPS vs 実績EPS）</div>', unsafe_allow_html=True); ehr = eh[::-1]
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis"}, "legend": {"type": "scroll", "data": ["予想EPS", "実績EPS"], "textStyle": {"color": "#cbd5e1", "fontSize": 10}, "top": 2}, "grid": {"top": 30, "bottom": 20, "left": 6, "right": 10, "containLabel": True}, "xAxis": {"type": "category", "data": [e["date"][2:7] for e in ehr], "axisLabel": {"color": "#94a3b8", "fontSize": 9.5}}, "yAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.06)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9.5}}, "series": [{"name": "予想EPS", "type": "bar", "data": [e["est"] for e in ehr], "itemStyle": {"color": "#64748b"}}, {"name": "実績EPS", "type": "bar", "data": [{"value": e["rep"], "itemStyle": {"color": "#10b981" if (e["surp"] or 0) >= 0 else "#ef4444"}} for e in ehr]}]}, 205, chart_key=f"dd_eh_{fc}")
                    if (pead := _compute_earnings_pead(df_1d_closed, eh_m)).get("valid"):
                        st.markdown('<div class="dd-sec-hdr">決算PEAD（翌日ギャップ％ vs 決算後5日累計リターン％）</div>', unsafe_allow_html=True)
                        _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "backgroundColor": "rgba(5,8,17,.94)", "borderColor": "rgba(56,189,248,.45)", "textStyle": {"color": "#f8fafc", "fontSize": 10}}, "legend": {"type": "scroll", "data": ["翌日ギャップ%", "5日累計%"], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "grid": {"top": 30, "bottom": 20, "left": 6, "right": 14, "containLabel": True}, "xAxis": {"type": "category", "data": pead["dates"], "axisLabel": {"color": "#94a3b8", "fontSize": 9.5, "hideOverlap": True}}, "yAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.06)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9, "formatter": "{value}%"}}, "series": [{"name": "翌日ギャップ%", "type": "bar", "data": [{"value": g, "itemStyle": {"color": "rgba(16,185,129,.75)" if g >= 0 else "rgba(239,68,68,.75)"}} for g in pead["gaps"]], "barMaxWidth": 20}, {"name": "5日累計%", "type": "line", "data": pead["drifts5"], "itemStyle": {"color": "#38bdf8"}, "lineStyle": {"color": "#38bdf8", "width": 2.2}, "symbol": "circle", "symbolSize": 7}]}, 205, chart_key=f"dd_pead_{fc}")

            elif active_tab == "財務・株主":
                hc_f = _ensure_heavy_static_loaded()
                info_f = hc_f.get("info") or info
                inst_h = hc_f.get("inst_holders") or []
                itx = hc_f.get("insider_tx") or []
                st.markdown('<div class="dd-sec-hdr">大口投資家・大株主 Top 10 ランキング</div>', unsafe_allow_html=True)
                if inst_h:
                    revh = sorted(inst_h, key=lambda x: x["pct"], reverse=True)[:10][::-1]
                    rcols = ["#f59e0b", "#38bdf8", "#10b981"]
                    bd = [{"value": round(x["pct"], 2), "itemStyle": {"color": rcols[len(revh) - 1 - i] if len(revh) - 1 - i < 3 else "#6366f1", "borderRadius": [0, 4, 4, 0]}, "label": {"show": True, "position": "right", "color": "#e2e8f0", "fontSize": 9.5, "formatter": f"{x['pct']:.1f}% ({_fmt_sh(x['shares'])})" if _fmt_sh(x["shares"]) != "-" else f"{x['pct']:.1f}%"}} for i, x in enumerate(revh)]
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}}, "grid": {"top": 10, "bottom": 18, "left": 4, "right": 96, "containLabel": True}, "xAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.06)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9, "formatter": "{value}%"}}, "yAxis": {"type": "category", "data": [f"#{len(revh)-i} {x['holder'][:14]}" for i, x in enumerate(revh)], "axisLabel": {"color": "#f8fafc", "fontSize": 9.5}}, "series": [{"name": "保有比率", "type": "bar", "data": bd, "barMaxWidth": 15}]}, max(210, len(revh) * 28), chart_key=f"dd_inst_{fc}")
                elif is_jp:
                    st.link_button(f"株探で {short_code} の大株主一覧を見る", f"https://kabutan.jp/stock/holder?code={short_code}", use_container_width=True)

                axes_r, vals_r, miss_r = _compute_real_5axis(info_f, cur_snap["vp"]["overhead_pct"], len(gov_risks))
                if len(axes_r) >= 3:
                    _render_echarts({"backgroundColor": "#050811", "radar": {"radius": "62%", "indicator": axes_r, "axisName": {"color": "#cbd5e1", "fontSize": 10.5}}, "series": [{"type": "radar", "data": [{"value": vals_r, "name": "実測体力", "itemStyle": {"color": "#38bdf8"}, "areaStyle": {"color": "rgba(56,189,248,.28)"}}]}]}, 215, chart_key=f"dd_rad_{fc}")
                else:
                    st.caption("ℹ️ 財務指標のAPI提供項目が3軸未満のためレーダーチャートを非表示にしています（嘘なし評価）。")
                if miss_r: st.caption(f"※ APIデータ未提供のため除外した項目（嘘なし評価）: {', '.join(miss_r)}")
                _render_valuation_gauges(info_f, is_jp)

                vp28_c = cur_snap["vp28"]
                if isinstance(vp28_c, dict) and vp28_c.get("valid"):
                    u_lbl = vp28_c.get("unit_label", "M株")
                    st.markdown(f'<div class="dd-sec-hdr">高解像度 Volume Profile（28分割・VA70% / POC / 短期20日vs中期60日減衰 [{html.escape(u_lbl)}]）</div>', unsafe_allow_html=True)
                    st.markdown(f'<div class="dd-ev-grid" style="margin-top:4px;margin-bottom:5px;"><div class="dd-ev-cell"><div class="dd-metric-lbl">VAH (VA上限)</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:#38bdf8;">{_fmt_cur(vp28_c["vah_px"], is_jp)}</div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">POC (最大出来高)</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:#fbbf24;">{_fmt_cur(vp28_c["poc_px"], is_jp)}</div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">VAL (VA下限)</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:#6ee7b7;">{_fmt_cur(vp28_c["val_px"], is_jp)}</div></div></div>', unsafe_allow_html=True)
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}, "backgroundColor": "rgba(5,8,17,.94)", "borderColor": "rgba(56,189,248,.45)", "textStyle": {"color": "#f8fafc", "fontSize": 10}, "formatter": "{b}<br/>{a0}: {c0}" + u_lbl + "<br/>{a1}: {c1}" + u_lbl}, "legend": {"type": "scroll", "data": ["直近20日出来高", "中期60日減衰"], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "grid": {"top": 28, "bottom": 20, "left": 6, "right": 14, "containLabel": True}, "xAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.06)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9, "formatter": "{value}" + u_lbl}}, "yAxis": {"type": "category", "data": vp28_c["labels"], "axisLabel": {"color": "#cbd5e1", "fontSize": 8.5, "interval": 1, "hideOverlap": True}}, "series": [{"name": "直近20日出来高", "type": "bar", "stack": "vp28_stack", "data": vp28_c["short_bars"], "barMaxWidth": 9, "markLine": {"symbol": ["none", "none"], "silent": True, "data": [{"yAxis": vp28_c["curr_bin_idx"], "lineStyle": {"color": "#ffffff", "type": "dashed", "width": 1.6}, "label": {"formatter": "現在値", "color": "#ffffff", "fontSize": 9, "fontWeight": "bold", "position": "insideEndTop"}}]}}, {"name": "中期60日減衰", "type": "bar", "stack": "vp28_stack", "data": vp28_c["mid_bars"], "barMaxWidth": 9}]}, 310, chart_key=f"dd_vp28_{fc}")

                if (sq := _compute_bbw_squeeze(df_1d_closed)).get("valid"):
                    sqb = f'<span style="background:#111827;border:1px solid #ef4444;color:#fecaca;padding:1px 6px;border-radius:4px;font-size:9.4px;font-weight:800;">スクイーズ警戒（BBW下位{sq["cur_pct"]}% / ブレイク前兆）</span>' if sq.get("is_squeeze") else f'<span style="color:#94a3b8;font-size:9.4px;font-weight:600;">BBWパーセンタイル {sq["cur_pct"]}% / 幅 {sq["cur_bbw"]}%</span>'
                    st.markdown(f'<div class="dd-sec-hdr"><span>ボラティリティ・スクイーズ ＆ BBW推移（日足6ヶ月）</span>{sqb}</div>', unsafe_allow_html=True)
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "backgroundColor": "rgba(5,8,17,.94)", "borderColor": "rgba(56,189,248,.45)", "textStyle": {"color": "#f8fafc", "fontSize": 10}}, "legend": {"type": "scroll", "data": ["日足終値", "20MA", "BBW順位%"], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "axisPointer": {"link": [{"xAxisIndex": "all"}]}, "grid": [{"top": 28, "height": "52%", "left": 6, "right": 14, "containLabel": True}, {"top": "70%", "height": "20%", "left": 6, "right": 14, "containLabel": True}], "xAxis": [{"type": "category", "gridIndex": 0, "boundaryGap": False, "data": sq["dates"], "axisLabel": {"show": False}}, {"type": "category", "gridIndex": 1, "boundaryGap": False, "data": sq["dates"], "axisLabel": {"color": "#94a3b8", "fontSize": 9, "interval": "auto", "hideOverlap": True}}], "yAxis": [{"type": "value", "gridIndex": 0, "position": "right", "scale": True, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.05)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9}}, {"type": "value", "gridIndex": 1, "position": "right", "min": 0, "max": 100, "splitLine": {"show": False}, "axisLabel": {"color": "#f59e0b", "fontSize": 8, "formatter": "{value}%"}}], "series": [{"name": "bb_lo", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": sq["lower"], "stack": "bb_fan", "lineStyle": {"opacity": 0}, "showSymbol": False, "silent": True}, {"name": "BB±2σ帯", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": sq["band_diff"], "stack": "bb_fan", "lineStyle": {"opacity": 0}, "areaStyle": {"color": "rgba(99,102,241,.12)"}, "showSymbol": False, "silent": True}, {"name": "20MA", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": sq["ma20"], "itemStyle": {"color": "#c084fc"}, "lineStyle": {"color": "#c084fc", "width": 1.2, "type": "dashed"}, "showSymbol": False}, {"name": "日足終値", "type": "line", "xAxisIndex": 0, "yAxisIndex": 0, "data": sq["closes"], "itemStyle": {"color": "#38bdf8"}, "lineStyle": {"color": "#38bdf8", "width": 2.0}, "showSymbol": False}, {"name": "BBW順位%", "type": "bar", "xAxisIndex": 1, "yAxisIndex": 1, "data": [{"value": v, "itemStyle": {"color": "#ef4444" if v <= 20 else ("#f59e0b" if v <= 45 else "rgba(56,189,248,.5)")}} for v in sq["bbw_pct_series"]], "barMaxWidth": 4}]}, 280, is_dual_grid=True, chart_key=f"dd_sq_{fc}")

                if itx and not df_1d_closed.empty:
                    d1d, d1c = [idx.strftime("%Y-%m-%d") for idx in df_1d_closed.index], [round(float(x), 2) for x in df_1d_closed["Close"].values]
                    pbd = dict(zip(d1d, d1c))
                    bpts = [[s[5:], pbd[s]] for tx in itx if (s := str(tx.get("date") or "")[:10]) in pbd and ("PURCHASE" in str(tx.get("text") or "").upper() or "BUY" in str(tx.get("text") or "").upper())]
                    spts = [[s[5:], pbd[s]] for tx in itx if (s := str(tx.get("date") or "")[:10]) in pbd and ("SALE" in str(tx.get("text") or "").upper() or "SELL" in str(tx.get("text") or "").upper())]
                    if bpts or spts:
                        st.markdown('<div class="dd-sec-hdr">インサイダー売買プロット（日足終値上マーカー）</div>', unsafe_allow_html=True)
                        iser = [{"name": "日足終値", "type": "line", "data": d1c, "itemStyle": {"color": "#94a3b8"}, "lineStyle": {"color": "#94a3b8", "width": 1.6}, "showSymbol": False}] + ([{"name": "役員買付▲", "type": "scatter", "symbol": "triangle", "symbolSize": 10, "itemStyle": {"color": "#10b981"}, "data": bpts}] if bpts else []) + ([{"name": "役員売却▼", "type": "scatter", "symbol": "diamond", "symbolSize": 9, "itemStyle": {"color": "#ef4444"}, "data": spts}] if spts else [])
                        _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "item", "backgroundColor": "rgba(5,8,17,.94)", "textStyle": {"color": "#f8fafc", "fontSize": 10}}, "legend": {"type": "scroll", "data": [s["name"] for s in iser], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "grid": {"top": 28, "bottom": 20, "left": 6, "right": 14, "containLabel": True}, "xAxis": {"type": "category", "data": [d[5:] for d in d1d], "axisLabel": {"color": "#94a3b8", "fontSize": 9, "interval": "auto", "hideOverlap": True}}, "yAxis": {"type": "value", "position": "right", "scale": True, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.05)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9}}, "series": iser}, 205, chart_key=f"dd_ins_{fc}")

            else:
                _ensure_heavy_static_loaded()
                _render_echarts({"backgroundColor": "#050811", "series": [{"type": "gauge", "startAngle": 180, "endAngle": 0, "min": 0, "max": 100, "splitNumber": 5, "center": ["50%", "74%"], "radius": "112%", "axisLine": {"lineStyle": {"width": 16, "color": [[0.2, "#dc2626"], [0.4, "#f97316"], [0.6, "#38bdf8"], [0.8, "#10b981"], [1.0, "#059669"]]}}, "pointer": {"icon": "path://M12.8,0.7l12,40.1H0.7L12.8,0.7z", "length": "52%", "width": 10, "offsetCenter": [0, "-12%"], "itemStyle": {"color": "#f8fafc", "shadowBlur": 8, "shadowColor": "rgba(56,189,248,.8)"}}, "anchor": {"show": True, "showAbove": True, "size": 14, "itemStyle": {"color": "#38bdf8", "borderWidth": 2, "borderColor": "#fff"}}, "axisTick": {"length": 6, "lineStyle": {"color": "auto", "width": 1.5}}, "splitLine": {"length": 12, "lineStyle": {"color": "auto", "width": 2.5}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9.5, "distance": -36}, "title": {"offsetCenter": [0, "18%"], "fontSize": 10.5, "color": "#7dd3fc", "fontWeight": "bold"}, "detail": {"fontSize": 26, "fontWeight": "bold", "offsetCenter": [0, "-3%"], "valueAnimation": True, "color": "#ffffff", "formatter": "{value}"}, "data": [{"value": comp_score, "name": meter_lbl}]}]}, 225, chart_key=f"dd_gg_{fc}")

                news_items_top5 = (cur_news_r.get("items") or [])[:5]
                news_headlines_txt = "\n".join([
                    f"- [{html.unescape(str(ni.get('pub') or ''))} / {html.unescape(str(ni.get('source') or 'Wire'))} / {html.unescape(str(ni.get('sent') or 'NEU'))}{(' / ' + html.unescape(str(ni.get('catalyst_kw')))) if ni.get('catalyst_kw') else ''}] {html.unescape(str(ni.get('title') or ''))}"
                    for ni in news_items_top5 if str(ni.get("title") or "").strip()
                ])
                llm_cfg = _dd_db_get_fresh_sqlite("llm", {})
                pref_mod = str((llm_cfg or {}).get("gemini_model") or "gemini-3-flash-preview")
                saver_on = bool(st.session_state.get("chk_api_saver_mode", True))
                ai_ok_key = f"dd_memo_ai_allowed_{fc}"
                allow_api = (not saver_on) or bool(st.session_state.get(ai_ok_key, False))
                memo_nonce = st.session_state.get("dd_memo_nonce", 0)
                m_txt, m_src = _generate_detailed_memo_cached(
                    fc, corp_name,
                    _bucket_memo_price(curr_px, is_jp),
                    _bucket_memo_price(active_open_px, is_jp),
                    _bucket_memo_price(active_close_px, is_jp),
                    _bucket_memo_price(active_bull_trig, is_jp),
                    _bucket_memo_price(active_bull_tgt, is_jp),
                    _bucket_memo_price(active_bear_trig, is_jp),
                    _bucket_memo_price(active_bear_tgt, is_jp),
                    active_dip_time, active_peak_time, vp["overhead_pct"],
                    _fmt_cur(vp["res_px"], is_jp), _fmt_cur(vp["sup_px"], is_jp),
                    top_m["label"], top_m["corr"], top_m["beta"],
                    cur_news_r["pos_pct"], cur_news_r["tier1_cnt"], len(gov_risks),
                    whale_anom["summary"], upside_str, lab_note, api_k, lab_deep_ctx, in_style, memo_nonce, news_headlines_txt,
                    preferred_model=pref_mod, allow_api=allow_api,
                )

                st.markdown(f'<div class="dd-memo-box"><div style="font-size:9.5px;color:#7dd3fc;font-weight:800;margin-bottom:5px;">{html.escape(m_src)}</div>{html.escape(m_txt).replace(chr(10), "<br>")}</div>', unsafe_allow_html=True)
                regen_lbl = "🧠 Gemini AIで詳細メモを生成（API 1回消費）" if (saver_on and not allow_api) else "AIインベストメントメモを再生成"
                if st.button(regen_lbl, key="dd_regen_memo_btn", use_container_width=True):
                    st.session_state[ai_ok_key] = True
                    st.session_state["dd_memo_nonce"] = memo_nonce + 1
                    try:
                        st.rerun(scope="app")
                    except TypeError:
                        st.rerun()

                if (tl72 := _build_news_72h_timeline(cur_news_r.get("all_72h") or cur_news_r.get("items") or [])).get("valid"):
                    st.markdown('<div class="dd-sec-hdr">72時間ニュース密度＆センチメント推移（12時間刻み）</div>', unsafe_allow_html=True)
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "backgroundColor": "rgba(5,8,17,.94)", "borderColor": "rgba(56,189,248,.45)", "textStyle": {"color": "#f8fafc", "fontSize": 10}}, "legend": {"type": "scroll", "data": ["報道本数", "ネット強弱スコア"], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "grid": {"top": 28, "bottom": 20, "left": 6, "right": 28, "containLabel": True}, "xAxis": {"type": "category", "data": tl72["labels"], "axisLabel": {"color": "#94a3b8", "fontSize": 9, "hideOverlap": True}}, "yAxis": [{"type": "value", "minInterval": 1, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.05)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9}}, {"type": "value", "position": "right", "splitLine": {"show": False}, "axisLabel": {"color": "#38bdf8", "fontSize": 8.5}}], "series": [{"name": "報道本数", "type": "bar", "yAxisIndex": 0, "data": tl72["counts"], "itemStyle": {"color": "rgba(168,85,247,.55)", "borderRadius": [3, 3, 0, 0]}, "barMaxWidth": 22}, {"name": "ネット強弱スコア", "type": "line", "yAxisIndex": 1, "data": tl72["scores"], "itemStyle": {"color": "#10b981"}, "lineStyle": {"color": "#10b981", "width": 2.0}, "symbol": "circle", "symbolSize": 6}]}, 195, chart_key=f"dd_tl72_{fc}")

                if gov_risks: st.markdown(f'<div class="dd-warn-box"><b>ガバナンス・不祥事・訴訟関連ヒット ({len(gov_risks)}件)</b><br>{"<br>".join(f"・{html.escape(x)}" for x in gov_risks)}</div>', unsafe_allow_html=True)
                else: st.markdown(f'<div class="dd-quant-box"><b>ガバナンス・不祥事監査: クリーン（{"日英" if not is_jp else "国内"}72h報道）</b><br>直近72時間以内のニュースにおいて不祥事・不正・訴訟などの特異リスクシグナルは検知されていません。</div>', unsafe_allow_html=True)

                if cur_news_r["items"]:
                    n_parts = []
                    for it in cur_news_r["items"]:
                        b_tag = '<span style="background:rgba(239,68,68,.25);color:#fecaca;font-weight:800;font-size:8.8px;padding:0 4px;border-radius:3px;margin-right:4px;">速報</span>' if it.get("is_breaking") else ""
                        c_tag = f'<span style="background:rgba(250,204,21,.2);color:#fde047;font-weight:800;font-size:8.8px;padding:0 4px;border-radius:3px;margin-right:4px;">材料:{html.escape(it["catalyst_kw"])}</span>' if it.get("catalyst_kw") else ""
                        tc = "#fde047" if it["trust"] == "S" else ("#38bdf8" if it["trust"] == "A" else "#64748b")
                        sc = "#10b981" if it["sent"] == "POS" else ("#ef4444" if it["sent"] == "NEG" else "#94a3b8")
                        n_parts.append(f'<div style="margin-bottom:7px;padding-bottom:5px;border-bottom:1px solid rgba(148,163,184,.08);">{b_tag}{c_tag}<span style="color:{tc};font-weight:800;font-size:9.5px;border:1px solid;padding:0 4px;border-radius:3px;margin-right:4px;">信頼度{it["trust"]}/{it["lang"]}</span><span style="color:{sc};font-weight:800;font-size:9.5px;margin-right:4px;">[{it["sent"]}]</span><span style="color:#64748b;font-size:9px;margin-right:4px;">(鮮度重み {it["decay_w"]:.1f})</span><a href="{html.escape(it["link"])}" target="_blank" style="color:#e2e8f0;text-decoration:none;font-weight:600;">{html.escape(it["title"])}</a> <span style="color:#64748b;font-size:9.5px;">({html.escape(it["source"] or "Wire")} / {html.escape(it["pub"])})</span></div>')
                    st.markdown(f'<div class="dd-dark-box"><b>GLOBAL INTELLIGENCE FEED // 日英高信頼ニュース（有効報道 {cur_news_r["fresh_cnt"]}件 / 一次 {cur_news_r["tier1_cnt"]}件）</b><br><br>{"".join(n_parts)}</div>', unsafe_allow_html=True)

                wed = cur_snap["traj"]["weights_evolution"]; dbr = _make_default_brain(wed["active_regime"])
                og_k, idr_k = ["macro", "fx", "news", "whale", "lab_bias"], ["news", "dow", "wick", "calib", "lab_bias"]
                st.markdown(f'<div class="dd-sec-hdr">クオンツ自己進化監査（{html.escape(wed["active_cluster"])}・{wed["active_regime"]}脳 / 累計更新 {wed["updates_count"]}回 / wLAB={wed.get("ensemble_w_lab",0.45):.2f}）</div>', unsafe_allow_html=True)
                _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}, "backgroundColor": "rgba(5,8,17,.94)", "textStyle": {"color": "#f8fafc", "fontSize": 10}}, "legend": {"type": "scroll", "data": ["初期事前重み", "現在学習重み"], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "grid": {"top": 28, "bottom": 22, "left": 6, "right": 14, "containLabel": True}, "xAxis": {"type": "category", "data": ["始値:マクロ", "始値:為替", "始値:ニュース", "始値:大口", "始値:LAB", "日中:ニュース×100", "日中:曜日", "日中:ヒゲ", "日中:校正", "日中:LAB"], "axisLabel": {"color": "#94a3b8", "fontSize": 8.5, "interval": 0, "rotate": 30, "hideOverlap": True}}, "yAxis": {"type": "value", "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.05)"}}, "axisLabel": {"color": "#94a3b8", "fontSize": 9}}, "series": [{"name": "初期事前重み", "type": "bar", "data": [round(float(dbr["open_gap"][k]), 3) for k in og_k] + [round(float(dbr["intraday_drift"][k]) * (100.0 if k == "news" else 1.0), 3) for k in idr_k], "itemStyle": {"color": "rgba(148,163,184,.45)"}, "barMaxWidth": 12}, {"name": "現在学習重み", "type": "bar", "data": [round(float(wed["open_gap"].get(k, dbr["open_gap"][k])), 3) for k in og_k] + [round(float(wed["intraday_drift"].get(k, dbr["intraday_drift"][k])) * (100.0 if k == "news" else 1.0), 3) for k in idr_k], "itemStyle": {"color": "#38bdf8"}, "barMaxWidth": 12}]}, 225, chart_key=f"dd_sgd_{fc}")

                vh = cur_snap["traj"].get("verify_hist_15") or []
                vh_3way = [r for r in vh if r.get("err_lab") is not None and r.get("err_dd") is not None]
                if vh_3way:
                    mae_u = float(np.mean([r["err_unified"] for r in vh_3way]))
                    mae_l = float(np.mean([r["err_lab"] for r in vh_3way]))
                    mae_d = float(np.mean([r["err_dd"] for r in vh_3way]))
                    st.markdown(f'<div class="dd-dark-box" style="margin-bottom:6px;"><div style="font-size:9.5px;font-weight:800;color:#7dd3fc;margin-bottom:4px;">3本並列検証監査（統合 vs LAB単独 vs DD単独 / N={len(vh_3way)}）</div><div class="dd-ev-grid" style="margin-top:0;"><div class="dd-ev-cell"><div class="dd-metric-lbl">⚡ 統合MAE</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:#38bdf8;">{mae_u:.2f}%</div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">LAB単独MAE</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:#10b981;">{mae_l:.2f}%</div></div><div class="dd-ev-cell"><div class="dd-metric-lbl">DD単独MAE</div><div style="font-family:JetBrains Mono,monospace;font-size:11.5px;font-weight:800;color:#f59e0b;">{mae_d:.2f}%</div></div></div></div>', unsafe_allow_html=True)

                if len(vh) >= 3:
                    st.markdown('<div class="dd-sec-hdr">直近15日・大引け確定ロック検証推移（収束率% vs 平均誤差%）</div>', unsafe_allow_html=True)
                    _render_echarts({"backgroundColor": "#050811", "tooltip": {"trigger": "axis", "backgroundColor": "rgba(5,8,17,.94)", "textStyle": {"color": "#f8fafc", "fontSize": 10}}, "legend": {"type": "scroll", "data": ["帯内収束率%", "平均誤差%"], "textStyle": {"color": "#cbd5e1", "fontSize": 9.5}, "top": 2}, "grid": {"top": 28, "bottom": 20, "left": 6, "right": 28, "containLabel": True}, "xAxis": {"type": "category", "data": [f"{r['date'][5:]}({r['code']})" for r in vh], "axisLabel": {"color": "#94a3b8", "fontSize": 8.5, "interval": "auto", "hideOverlap": True}}, "yAxis": [{"type": "value", "min": 0, "max": 100, "splitLine": {"lineStyle": {"color": "rgba(255,255,255,.05)"}}, "axisLabel": {"color": "#10b981", "fontSize": 9, "formatter": "{value}%"}}, {"type": "value", "position": "right", "splitLine": {"show": False}, "axisLabel": {"color": "#f59e0b", "fontSize": 8.5, "formatter": "{value}%"}}], "series": [{"name": "帯内収束率%", "type": "bar", "yAxisIndex": 0, "data": [r["cone"] for r in vh], "itemStyle": {"color": "rgba(16,185,129,.55)", "borderRadius": [3, 3, 0, 0]}, "barMaxWidth": 16}, {"name": "平均誤差%", "type": "line", "yAxisIndex": 1, "data": [r["err"] for r in vh], "itemStyle": {"color": "#f59e0b"}, "lineStyle": {"color": "#f59e0b", "width": 2.0}, "symbol": "circle", "symbolSize": 6}]}, 205, chart_key=f"dd_vh_{fc}")
                else:
                    st.markdown(f'<div class="dd-dark-box" style="padding:7px 9px;font-size:10.5px;"><b>日次検証推移:</b> 大引け確定済みロック検証データ蓄積中（現在 {len(vh)}件 / 3件以上で推移グラフを表示）</div>', unsafe_allow_html=True)

        if hasattr(st, "fragment"):
            @st.fragment
            def _interactive_tabs_frag():
                s_cur = _compute_live_snapshot(is_patch_tick=False)
                _render_tabs_body(s_cur)
            _interactive_tabs_frag()
        else:
            _render_tabs_body(snap)

        ma_d = traj.get("medoid_analog") if isinstance(traj.get("medoid_analog"), dict) else {}
        we_out = traj["weights_evolution"]
        nid_save, _, _ = _build_news_alert_meta(news_res)
        dd_result = {
            "full_code": fc, "style": in_style, "comp_score": int(comp_score), "meter_lbl": str(meter_lbl), "mkt_regime": mkt_regime, "expansion_regime": exp_reg, "mtf_alignment": mtf_res, "pro_ref_levels": ref_levels,
            "ev_pulse": ev_pulse, "lead_lag_canary": canary_res, "lvn_zones": lvn_zones, "open_anchor_info": open_anchor_info,
            "fusion_score": float(fusion["fusion_score"]) if fusion.get("has_lab") else float(comp_score), "sync_state": str(fusion["sync_state"]) if fusion.get("has_lab") else "単体解析",
            "dd_dir_score": float(fusion["dd_dir_score"]) if fusion.get("has_lab") else None,
            "has_lab_fusion": bool(fusion.get("has_lab", False)),
            "unified_meta": traj.get("unified_meta", {}),
            "fusion_entry_px": float(fusion["fusion_entry_px"]) if fusion.get("has_lab") else float(active_dip_px), "fusion_half_r_px": float(fusion["fusion_half_r_px"]) if fusion.get("has_lab") else 0.0,
            "fusion_tp_px": float(fusion["fusion_tp_px"]) if fusion.get("has_lab") else float(active_bull_tgt), "fusion_sl_px": float(fusion["fusion_sl_px"]) if fusion.get("has_lab") else float(active_bear_trig),
            "est_open_px": float(active_open_px), "est_open_gap_pct": float(active_open_gap_pct), "est_close_px": float(active_close_px), "est_close_chg": float(active_close_chg),
            "bull_trig": float(active_bull_trig), "bull_target": float(active_bull_tgt), "bear_trig": float(active_bear_trig), "bear_target": float(active_bear_tgt),
            "dip_time": str(active_dip_time), "dip_px": float(active_dip_px), "peak_time": str(active_peak_time), "peak_px": float(active_peak_px), "scenario_probs": scen_probs,
            "short_horizon_3way": {"active": short_3way["active"], "horizon_min": short_3way["horizon"] * 5, "p_up": short_3way["p_up"], "p_flat": short_3way["p_flat"], "p_down": short_3way["p_down"], "ml_used": short_3way.get("ml_used", False), "ml_samples": short_3way.get("ml_samples", 0)},
            "meta_audit": meta_a, "rvol": traj["rvol"], "gap_fill": traj["gap_fill"], "gap_open15": traj["gap_open15"], "cvd_div": traj["cvd_div"], "round_level": float(round_level),
            "orb_high": traj["orb_high"], "orb_low": traj["orb_low"], "vol_spikes_cnt": len(traj["vol_spikes"]), "whale_anom": whale_anom, "gov_risks_cnt": len(gov_risks),
            "overhead_pct": float(vp["overhead_pct"]), "res_px": float(vp["res_px"]), "sup_px": float(vp["sup_px"]), "verify": traj["verify"], "vol_clock_active": traj.get("vol_clock_active", False),
            "lunch_jump_std_pct": traj.get("lunch_jump_std_pct", 0.0), "lunch_gap_adj_pct": traj.get("lunch_gap_adj_pct", 0.0), "lab_mods": traj.get("lab_mods", {}),
            "medoid_analog": {"date": ma_d.get("date"), "gap_pct": ma_d.get("gap_pct"), "amp_scale": ma_d.get("amp_scale", 1.0) if ma_d else None, "mode": ma_d.get("mode")},
            "vol_profile_meta": traj["vol_profile_meta"], "knn_match": {"matched_dates": traj["knn_match"]["matched_dates"], "mean_dist": traj["knn_match"]["mean_dist"]}, "invalidation_alert": inv_al,
            "weights_evolution": {"active_cluster": we_out["active_cluster"], "active_regime": we_out["active_regime"], "ensemble_w_lab": we_out.get("ensemble_w_lab", 0.45), "updates_count": we_out["updates_count"], "regime_updates_count": we_out["regime_updates_count"], "last_decomp": we_out["last_decomp"]},
            "verdict": f"{meter_lbl} (スコア{comp_score} / 想定大引け{active_close_chg:+.2f}% / {mkt_regime['label']} / 信頼度{meta_a['rank']})",
            "summary": quick_pb_txt[:1200], "dd_score": int(comp_score), "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        st.session_state["dd_latest_result"] = dd_result
        entry_obj = _dd_load_single_ticker_intel(fc)
        ss_shared = st.session_state.get("shared_ticker_intel")
        if isinstance(ss_shared, dict) and isinstance(ss_shared.get(fc), dict):
            for k_s, v_s in ss_shared[fc].items():
                if v_s is not None:
                    entry_obj[k_s] = v_s
        entry_obj["dd_result"] = dd_result
        entry_obj["dd_updated_at"] = dd_result["updated_at"]
        _dd_save_single_ticker_intel(fc, entry_obj)
        st.session_state[f"dd_shared_sync_meta_{fc}"] = {"px": float(curr_px), "ts": time.time(), "news_id": nid_save}

    def _send_non_destructive_patch(snap: dict):
        traj = snap["traj"]
        curr_px = float(snap["curr_px"])
        chg_pct = float(snap["chg_pct"])
        short_3way = snap["short_3way"]
        z1 = snap["z1_pay"]
        evp = snap["ev_pulse"]
        scen_p = snap["scen_probs"]
        macro_d = snap.get("macro_data") or {}
        news_r_now = snap.get("news_res") or cached_st["news_res"]
        sel_tf = st.session_state.get("dd_tf_mode", "5分足(1日全体)")
        use_1m = bool(sel_tf == "1分足(直近90分ズーム)" and z1.get("valid"))
        chart_mode_now = st.session_state.get("dd_chart_mode", "⚡ 両方重ね")
        use_live_now = bool(traj["has_actual"] and (not traj.get("is_review_closed")) and chart_mode_now in ("🔴 ライブ修正", "⚡ 両方重ね"))

        aura_c = "#10b981" if snap["active_close_chg"] >= 0 else "#ef4444"
        chg_c = "#10b981" if chg_pct >= 0 else "#ef4444"
        ev_c = evp["color"]
        ed_sgn = "+" if evp["edge_pct"] >= 0 else ""

        bp_sc = (snap["active_bull_tgt"] - curr_px) / max(curr_px, 1e-4) * 100.0
        sp_sc = (snap["active_bear_tgt"] - curr_px) / max(curr_px, 1e-4) * 100.0
        mp_sc = round(scen_p["range"] + scen_p["fade"], 1)

        b_cls_now, b_txt_now = _build_trans_banner_info(
            traj, snap["exp_reg"], snap["active_dip_time"], snap["active_peak_time"],
            snap["cur_vwap_now"], curr_px, is_jp, use_1m, z1, snap["open_anchor_info"],
            snap["disp_locked_p15"], snap["disp_locked_p85"],
        )

        dom_updates = {
            "dd-live-px": {"text": _fmt_cur(curr_px, is_jp)},
            "dd-live-chg": {"text": f"{chg_pct:+.2f}%", "color": chg_c},
            "dd-live-close": {"text": f"{_fmt_cur(snap['active_close_px'], is_jp)} ({snap['active_close_chg']:+.2f}%)", "color": aura_c},
            "dd-hero-card": {"borderColor": aura_c},
            "dd-ev-card": {"borderColor": ev_c},
            "dd-ev-st": {"text": evp["status"], "color": ev_c},
            "dd-ev-fpt": {"text": f"{evp['tb_fpt']:.1f}%", "color": ev_c},
            "dd-ev-bewr": {"text": f"{evp['be_wr']:.1f}%"},
            "dd-ev-rr": {"text": f"1:{evp['rr']:.2f}"},
            "dd-ev-edge": {"text": f"{ed_sgn}{evp['edge_pct']:.1f}%", "color": ev_c},
            "dd-3w-up": {"text": f"▲上昇 {z1['p_up'] if use_1m else short_3way['p_up']}%"},
            "dd-3w-fl": {"text": f"▶横ばい {z1['p_flat'] if use_1m else short_3way['p_flat']}%"},
            "dd-3w-dn": {"text": f"▼下落 {z1['p_down'] if use_1m else short_3way['p_down']}%"},
            "dd-trans-banner": {"text": b_txt_now, "className": b_cls_now},
            "dd-prob-bar-bull": {"width": f"{scen_p['bull']}%"},
            "dd-prob-bar-range": {"width": f"{scen_p['range']}%"},
            "dd-prob-bar-fade": {"width": f"{scen_p['fade']}%"},
            "dd-prob-bar-bear": {"width": f"{scen_p['bear']}%"},
            "dd-prob-txt-bull": {"text": f"{scen_p['bull']:.1f}%"},
            "dd-prob-txt-range": {"text": f"{scen_p['range']:.1f}%"},
            "dd-prob-txt-fade": {"text": f"{scen_p['fade']:.1f}%"},
            "dd-prob-txt-bear": {"text": f"{scen_p['bear']:.1f}%"},
            "dd-sc-bull-pct": {"text": f"{scen_p['bull']:.1f}%"},
            "dd-sc-bull-trig": {"text": _fmt_cur(snap["active_bull_trig"], is_jp)},
            "dd-sc-bull-fpt": {"text": f"{scen_p['fpt_bull_pct']:.1f}%"},
            "dd-sc-bull-px": {"text": _fmt_cur(snap["active_bull_tgt"], is_jp)},
            "dd-sc-bull-chg": {"text": f"{bp_sc:+.2f}%"},
            "dd-sc-bull-bar": {"width": f"{scen_p['bull']:.1f}%"},
            "dd-sc-mid-pct": {"text": f"{mp_sc:.1f}%"},
            "dd-sc-dip-t": {"text": snap["active_dip_time"]},
            "dd-sc-dip-px": {"text": _fmt_cur(snap["active_dip_px"], is_jp)},
            "dd-sc-peak-t": {"text": snap["active_peak_time"]},
            "dd-sc-mid-px": {"text": _fmt_cur(snap["active_close_px"], is_jp)},
            "dd-sc-mid-chg": {"text": f"{snap['active_close_chg']:+.2f}%"},
            "dd-sc-mid-bar": {"width": f"{mp_sc:.1f}%"},
            "dd-sc-bear-pct": {"text": f"{scen_p['bear']:.1f}%"},
            "dd-sc-bear-trig": {"text": _fmt_cur(snap["active_bear_trig"], is_jp)},
            "dd-sc-bear-fpt": {"text": f"{scen_p['fpt_bear_pct']:.1f}%"},
            "dd-sc-bear-px": {"text": _fmt_cur(snap["active_bear_tgt"], is_jp)},
            "dd-sc-bear-chg": {"text": f"{sp_sc:+.2f}%"},
            "dd-sc-bear-bar": {"width": f"{scen_p['bear']:.1f}%"},
        }

        for mk_k in ("SOX", "SP500", "NQ_FUT", "ES_FUT", "NK_FUT", "USDJPY", "US10Y", "OIL", "VIX"):
            if mk_k in macro_d:
                md_v = float(macro_d[mk_k].get("diff_pct", 0.0))
                dom_updates[f"dd-mac-{mk_k}"] = {"text": f"{md_v:+.2f}%", "color": "#10b981" if md_v >= 0 else "#ef4444"}

        cat_tick = news_r_now.get("catalyst_alert") if isinstance(news_r_now, dict) else None
        brk_tick = news_r_now.get("breaking_news") if isinstance(news_r_now, dict) else None
        if isinstance(cat_tick, dict) and cat_tick.get("active") and cat_tick.get("title"):
            t_cls = "dd-breaking-ticker bull" if cat_tick.get("dir") == "POS" else "dd-breaking-ticker"
            dom_updates["dd-breaking-ticker"] = {"display": "flex", "className": t_cls}
            dom_updates["dd-brk-tag"] = {"text": f"速報材料:{cat_tick.get('kw') or '重要'} [{cat_tick.get('age_min', 1)}分前]"}
            dom_updates["dd-brk-link"] = {"text": str(cat_tick.get("title")), "href": ""}
        elif isinstance(brk_tick, dict) and brk_tick.get("title"):
            t_cls = "dd-breaking-ticker bull" if brk_tick.get("sent") == "POS" else "dd-breaking-ticker"
            t_tag = f"{'速報(買い)' if brk_tick.get('sent')=='POS' else ('速報(売り)' if brk_tick.get('sent')=='NEG' else '速報')} [{brk_tick.get('age_min',1)}分前]"
            dom_updates["dd-breaking-ticker"] = {"display": "flex", "className": t_cls}
            dom_updates["dd-brk-tag"] = {"text": t_tag}
            dom_updates["dd-brk-link"] = {"text": f"{brk_tick['title']} ({brk_tick.get('source') or '速報'})", "href": str(brk_tick.get("link") or "")}
        else:
            dom_updates["dd-breaking-ticker"] = {"display": "none"}

        nid_now, nkw_now, ndir_now = _build_news_alert_meta(news_r_now)
        alert_payload = {
            "symbol": short_code, "market_date": market_today_str, "curr_px": curr_px, "is_long": snap["ev_is_long"],
            "entry_lo": snap["fusion"]["entry_zone_lo"] if snap["fusion"].get("has_lab") else round(snap["active_dip_px"] * 0.998, 2),
            "entry_hi": snap["fusion"]["entry_zone_hi"] if snap["fusion"].get("has_lab") else round(snap["active_dip_px"] * 1.002, 2),
            "half_r": snap["fusion"]["fusion_half_r_px"] if snap["fusion"].get("has_lab") else 0.0,
            "tp": snap["ev_tp_ref"], "sl": snap["ev_sl_ref"], "cvd_state": traj["cvd_div"].get("state", "NEUTRAL"), "exp_dir": snap["exp_dir"],
            "news_id": nid_now, "news_kw": nkw_now, "news_dir": ndir_now,
        }

        pos_ctx = {"active": False}
        if st.session_state.get(f"dd_pos_active_{fc}", False):
            def_side = snap["fusion"]["side"] if snap["fusion"].get("has_lab") else (_extract_lab_side(active_lab) if active_lab else "LONG")
            def_sl = snap["fusion"]["fusion_sl_px"] if snap["fusion"].get("has_lab") else snap["active_bear_trig"]
            ep = float(st.session_state.get(f"dd_pos_entry_{fc}", curr_px) or curr_px)
            sh = int(st.session_state.get(f"dd_pos_shares_{fc}", 100 if is_jp else 10) or (100 if is_jp else 10))
            sl = float(st.session_state.get(f"dd_pos_sl_{fc}", def_sl) or def_sl)
            sd = str(st.session_state.get(f"dd_pos_side_{fc}", def_side) or def_side)
            pm = _compute_position_metrics(curr_px, ep, sh, sl, sd, snap["cur_vwap_now"], z1.get("last_ema9") if z1.get("valid") else None)
            pos_ctx = {"active": True, "side": pm["side"], "entry": pm["entry"], "shares": pm["shares"], "sl": pm["init_sl"], "trail_sl": pm["trail_sl"]}
            pnl_c = "#10b981" if pm["pnl"] >= 0 else "#ef4444"
            pnl_s = "+" if pm["pnl"] >= 0 else ""
            r_c = "#fde047" if pm["r_mult"] >= 1.0 else ("#10b981" if pm["r_mult"] >= 0 else "#ef4444")
            rem_loss_patch_txt = "SL超過済（要撤退）" if pm["sl_breached"] else _fmt_cur(pm["rem_loss"], is_jp)
            rem_loss_patch_col = "#ef4444" if pm["sl_breached"] else "#cbd5e1"
            dom_updates["dd-pos-card"] = {"className": f"dd-pos-hud{' loss' if pm['pnl'] < 0 else ''}"}
            dom_updates["dd-pos-badge"] = {"text": pm["status_badge"], "color": pm["badge_col"]}
            dom_updates["dd-pos-pnl"] = {"text": f"{pnl_s}{_fmt_cur(pm['pnl'], is_jp)} ({pm['pnl_pct']:+.2f}%)", "color": pnl_c}
            dom_updates["dd-pos-rmult"] = {"text": f"{pm['r_mult']:+.2f}R", "color": r_c}
            dom_updates["dd-pos-sldist"] = {"text": f"{pm['sl_dist_pct']:+.2f}%"}
            dom_updates["dd-pos-trailsl"] = {"text": _fmt_cur(pm["trail_sl"], is_jp)}
            dom_updates["dd-pos-remloss"] = {"text": rem_loss_patch_txt, "color": rem_loss_patch_col}

        sync_meta_key = f"dd_shared_sync_meta_{fc}"
        prev_sync = st.session_state.get(sync_meta_key) or {"px": curr_px, "ts": 0.0, "news_id": ""}
        now_s_ts = time.time()
        px_moved = abs(curr_px - float(prev_sync.get("px", curr_px))) / max(float(prev_sync.get("px", curr_px)), 1e-4) >= 0.003
        news_changed = bool(nid_now and nid_now != str(prev_sync.get("news_id", "")))
        if (px_moved or news_changed) and (now_s_ts - float(prev_sync.get("ts", 0.0)) >= 60.0):
            upd_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ent_upd = _dd_load_single_ticker_intel(fc)
            if isinstance(ent_upd.get("dd_result"), dict):
                dd_u = dict(ent_upd["dd_result"])
                dd_u.update({
                    "est_close_px": float(snap["active_close_px"]),
                    "est_close_chg": float(snap["active_close_chg"]),
                    "scenario_probs": scen_p,
                    "ev_pulse": evp,
                    "updated_at": upd_str,
                })
                ent_upd["dd_result"] = dd_u
                ent_upd["dd_updated_at"] = upd_str
                _dd_save_single_ticker_intel(fc, ent_upd)
            st.session_state[sync_meta_key] = {"px": curr_px, "ts": now_s_ts, "news_id": nid_now}

        if use_1m:
            s_map = {
                "1分足": z1["ohlc"],
                "9EMA": z1["ema9"],
                "20EMA": z1["ema20"],
                "VWAP": z1["vwap"],
                "上昇分岐": z1["up_path"],
                "横ばい分岐": z1["flat_path"],
                "下落分岐": z1["down_path"],
                "1分出来高": z1["vol_bars"],
                "疑似CVD": z1["cvd"],
            }
            b_styles_1m = _build_3way_branch_styles(z1["p_up"], z1["p_flat"], z1["p_down"])
            el_map = {nm: el for nm, _, _, el, _ in b_styles_1m}
            ls_map = {nm: ls for nm, _, ls, _, _ in b_styles_1m}
            _dispatch_live_patch(f"dd_1m_{fc}", {"curr_px": curr_px, "chg_pct": chg_pct, "x_times": z1["times"], "series_map": s_map, "end_labels": el_map, "line_styles": ls_map, "pos_ctx": pos_ctx, "alert_ctx": alert_payload, "dom_updates": dom_updates})
        else:
            la_i = snap["la_idx"]
            n_sl_p = snap["n_sl_tot"]
            is_near_close_p = bool(traj["has_actual"] and la_i >= 0 and (n_sl_p - 1 - la_i) < 6)
            skip_dp_p = bool(traj.get("is_review_closed") or (is_near_close_p and use_live_now))
            rpts_all = []
            if not skip_dp_p:
                rpts_all.extend([
                    {"name": "押目", "value": [snap["active_dip_time"], snap["active_dip_px"]], "itemStyle": {"color": "#10b981", "borderColor": "#050811", "borderWidth": 1}},
                    {"name": "高値", "value": [snap["active_peak_time"], snap["active_peak_px"]], "itemStyle": {"color": "#f43f5e", "borderColor": "#050811", "borderWidth": 1}},
                ])
            if traj["has_actual"] and (not traj.get("is_review_closed")) and la_i >= 0:
                cf_p = traj.get("carry_forward") or []
                now_yp = cf_p[la_i] if (la_i < len(cf_p) and cf_p[la_i] is not None) else traj["actual"][traj["last_act_idx"]]
                rpts_all.append({"name": "NOW", "value": [traj["slots"][la_i], now_yp], "itemStyle": {"color": "#ffffff"}})
            if traj["cvd_div"].get("marker"):
                rpts_all.append({"name": traj["cvd_div"]["marker"]["name"], "value": [traj["cvd_div"]["marker"]["time"], traj["cvd_div"]["marker"]["price"]], "itemStyle": {"color": traj["cvd_div"]["marker"]["color"], "borderColor": "#050811", "borderWidth": 1}})
            decl_p = _declutter_pulse_points(rpts_all, traj["slots"])
            now_pts_p = [pt for pt in decl_p if str(pt.get("name", "")) == "NOW"]
            pin_pts_p = [pt for pt in decl_p if str(pt.get("name", "")) != "NOW"]

            vbars = [{"value": 0, "itemStyle": {"color": "transparent"}} if vi is None else {"value": vi, "itemStyle": {"color": "rgba(16,185,129,.48)" if di > 0 else "rgba(239,68,68,.48)"}} for vi, di in zip(traj["actual_vols"], traj["actual_dirs"])]

            ilv_fan = chart_mode_now in ("🔴 ライブ修正", "⚡ 両方重ね") and traj["has_actual"] and (not traj.get("is_review_closed"))
            f_c15, f_cbd, f_c32, f_cbdi = (snap["disp_live_p15"], snap["disp_live_bdiff"], snap["disp_live_p32"], snap["disp_live_bdiff_in"]) if ilv_fan else (snap["disp_locked_p15"], snap["disp_locked_bdiff"], snap["disp_locked_p32"], snap["disp_locked_bdiff_in"])

            s_map = {
                "当日実測": traj["actual"],
                "約定待機(補完)": traj.get("carry_forward") or [],
                "ライブ修正": snap["disp_live_p50"],
                "DD単独線": traj.get("dd_only_p50") or [],
                "LAB単独線": traj.get("lab_only_p50") or [],
                "朝ロック": snap["disp_locked_p50"],
                "朝ロック(始値補正)": snap["disp_locked_p50"],
                "朝ロック(無効化済)": snap["disp_locked_p50"],
                "outer_base": f_c15,
                "10-90%分位帯": f_cbd,
                "inner_base": f_c32,
                "コア帯": f_cbdi,
                "VWAP": traj["vwap"],
                "VWAP+1σ": traj["vwap_p1"],
                "VWAP-1σ": traj["vwap_m1"],
                "VWAP+2σ": traj["vwap_p2"],
                "VWAP-2σ": traj["vwap_m2"],
                "上昇分岐": short_3way["up_path"],
                "横ばい分岐": short_3way["flat_path"],
                "下落分岐": short_3way["down_path"],
                "重要ピン": pin_pts_p,
                "重要点": now_pts_p,
                "当日出来高": vbars,
                "疑似CVD": traj["cvd_arr"],
            }
            b_styles_5m = _build_3way_branch_styles(short_3way["p_up"], short_3way["p_flat"], short_3way["p_down"])
            el_map = {nm: el for nm, _, _, el, _ in b_styles_5m}
            ls_map = {nm: ls for nm, _, ls, _, _ in b_styles_5m}
            _dispatch_live_patch(f"dd_5m_{fc}", {"curr_px": curr_px, "chg_pct": chg_pct, "series_map": s_map, "end_labels": el_map, "line_styles": ls_map, "pos_ctx": pos_ctx, "alert_ctx": alert_payload, "dom_updates": dom_updates})

    snap_init = _compute_live_snapshot(is_patch_tick=False)
    _render_full_ui(snap_init)

    if hasattr(st, "fragment") and auto_sync and mkt_phase["phase"] == "INTRADAY":
        @st.fragment(run_every="15s")
        def _live_patch_runner():
            runs = int(st.session_state.get(frag_run_key, 0)) + 1
            st.session_state[frag_run_key] = runs
            if runs <= 1:
                return
            st.session_state[last_poll_ts_key] = time.time()
            snap_tick = _compute_live_snapshot(is_patch_tick=True)
            _send_non_destructive_patch(snap_tick)
        _live_patch_runner()
# === deep_dive.py PART 5/5 END ===
