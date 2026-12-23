# === app.py PART 1/5 START ===
import streamlit as st
import streamlit.components.v1 as components
import yfinance as yf
import pandas as pd
import numpy as np
import unicodedata, hashlib, hmac, json, os, re, ssl, smtplib, time, threading, sqlite3, uuid, traceback, secrets, html, random, math, copy, base64, sys
import urllib.parse, urllib.request, urllib.error, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from email.mime.text import MIMEText
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

import storage_kv
import moomoo_client

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

JST = moomoo_client.JST
now_jst = moomoo_client.now_jst
now_market = moomoo_client.now_market

_ERROR_LOCK, _IN_ERROR_LOGGING, _FALLBACK_ERROR_LOGS, MAX_ERROR_LOGS = threading.RLock(), threading.local(), [], 300

def record_system_error(mod: str, err: Exception, ctx: str = ""):
    if getattr(_IN_ERROR_LOGGING, "active", False): return
    _IN_ERROR_LOGGING.active = True
    try:
        now_dt = now_jst()
        now = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        err_type = type(err).__name__
        e = {"id": hashlib.md5(f"{now}_{mod}_{err}_{time.time_ns()}".encode()).hexdigest()[:8], "time": now, "module": mod, "error_type": err_type, "message": str(err), "context": ctx, "traceback": traceback.format_exc(), "count": 1}

        def _dedup_or_insert(target_list: list):
            for idx_e, prev_e in enumerate(target_list[:10]):
                if not isinstance(prev_e, dict):
                    continue
                if prev_e.get("module") == mod and prev_e.get("error_type") == err_type:
                    prev_t_str = str(prev_e.get("time") or "")
                    try:
                        prev_dt = datetime.strptime(prev_t_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=JST)
                        if abs((now_dt - prev_dt).total_seconds()) <= 300.0:
                            prev_e["count"] = int(prev_e.get("count", 1)) + 1
                            prev_e["time"] = now
                            prev_e["message"] = str(err)
                            return True
                    except Exception:
                        pass
            target_list.insert(0, e)
            return False

        with _ERROR_LOCK:
            _dedup_or_insert(_FALLBACK_ERROR_LOGS)
            del _FALLBACK_ERROR_LOGS[MAX_ERROR_LOGS:]
            try:
                cur = db_get("system_error_logs", [], deepcopy_result=True); cur = cur if isinstance(cur, list) else []
                _dedup_or_insert(cur)
                db_set("system_error_logs", cur[:MAX_ERROR_LOGS], persist_supabase=False)
            except Exception: pass
    finally: _IN_ERROR_LOGGING.active = False

storage_kv.set_error_logger(record_system_error)

def get_system_error_logs() -> list:
    try:
        l = db_get("system_error_logs", None)
        if isinstance(l, list): return l
    except Exception: pass
    with _ERROR_LOCK: return list(_FALLBACK_ERROR_LOGS)

def clear_system_error_logs():
    with _ERROR_LOCK: _FALLBACK_ERROR_LOGS.clear()
    try: db_set("system_error_logs", [], persist_supabase=False)
    except Exception: pass

st.set_page_config(page_title="YAMASHISHI LAB", page_icon="⚡", layout="centered", initial_sidebar_state="collapsed")

# --- storage_kv 互換エイリアス ---
HttpResponseError = storage_kv.HttpResponseError
_get_http_session = storage_kv.get_http_session
http_get_bytes = storage_kv.http_get_bytes
http_post_json = storage_kv.http_post_json
_get_sec_val = storage_kv.get_sec_val
_safe_get_env_or_secret = storage_kv.safe_get_env_or_secret
SECRET_KEY = storage_kv.get_secret_key()
ADMIN_EMAIL = _safe_get_env_or_secret("ADMIN_EMAIL").strip().lower()
ADMIN_PASS = _safe_get_env_or_secret("ADMIN_PASS").strip()
DB_SQLITE_PATH = storage_kv.DB_SQLITE_PATH
_SB_STATUS_LOCK = storage_kv.SB_STATUS_LOCK
_SB_STATUS = storage_kv.SB_STATUS
_SB_ERR_LAST_LOG = storage_kv.SB_ERR_LAST_LOG
_get_supabase_config = storage_kv.get_supabase_config
_supabase_rest_get = storage_kv.supabase_rest_get
_supabase_rest_upsert = storage_kv.supabase_rest_upsert
_supabase_rest_list_prefix = storage_kv.supabase_rest_list_prefix

GEMINI_MODELS = ["gemini-3-flash-preview", "gemini-3.1-pro-preview", "gemini-3.1-flash-lite-preview", "gemini-2.5-flash", "gemini-2.5-pro"]
GEMINI_MODEL_DISPLAY_NAMES = {"gemini-3-flash-preview": "Gemini 3 Flash Preview (推奨・最新高速マルチモーダル)", "gemini-3.1-pro-preview": "Gemini 3.1 Pro Preview (最新フラッグシップ高推論モデル)", "gemini-3.1-flash-lite-preview": "Gemini 3.1 Flash-Lite Preview (超軽量・高速モデル)", "gemini-2.5-flash": "Gemini 2.5 Flash (従来標準モデル)", "gemini-2.5-pro": "Gemini 2.5 Pro (従来高推論モデル)"}
DYNAMIC_GENRES = [
    "半導体・前工程・検査",
    "AI・ソフトウェア・SaaS",
    "防衛・重工・造船",
    "AI電力・原発・電線",
    "宇宙・量子・ロボット",
    "金融・銀行・フィンテック",
    "総合商社・資源・エネルギー",
    "バイオ・創薬・ヘルスケア",
    "エンタメ・IP・消費グロース",
    "小型急騰・仕手・モメンタム",
]

STYLE_SPEC = {
    "スキャルピング": {"pfx": "スキャルピング", "tf": "5m", "max_hold_days": 1, "allow_short": True, "atr_sl_mult": 0.45, "sl_min_pct": 0.004, "sl_max_pct": 0.015, "rr_mult": 1.8, "tp_min_pct": 0.007, "tp_max_pct": 0.027, "lot_mul": 1.5, "w": (1.3, 1.2, 2.5, 0.6, 0.25), "dur": "9:05〜11:00 前場集中・次バー始値約定 → 当日大引け完結", "beg_title": "スキャルピング実戦講座"},
    "デイトレード": {"pfx": "デイトレード", "tf": "5m", "max_hold_days": 1, "allow_short": True, "atr_sl_mult": 0.65, "sl_min_pct": 0.006, "sl_max_pct": 0.022, "rr_mult": 2.0, "tp_min_pct": 0.012, "tp_max_pct": 0.044, "lot_mul": 1.65, "w": (1.45, 1.55, 1.25, 1.1, 0.6), "dur": "9:05〜13:30 確定後次バー始値約定 → 14:30手仕舞い", "beg_title": "デイトレード実戦講座"},
    "スイングトレード": {"pfx": "スイングトレード", "tf": "1d", "max_hold_days": 10, "allow_short": False, "atr_sl_mult": 1.5, "sl_min_pct": 0.030, "sl_max_pct": 0.060, "atr_tp_mult": 3.2, "tp_min_pct": 0.060, "tp_max_pct": 0.140, "lot_mul": 1.2, "w": (1.8, 2.0, 0.9, 2.2, 1.2), "dur": "日足押し目確定翌営業日始値約定 → 最大10営業日保有", "beg_title": "スイングトレード実戦講座"},
    "バイ＆ホールド": {"pfx": "バイ＆ホールド", "tf": "1d", "max_hold_days": 20, "allow_short": False, "atr_sl_mult": 2.5, "sl_min_pct": 0.060, "sl_max_pct": 0.120, "atr_tp_mult": 5.0, "tp_min_pct": 0.120, "tp_max_pct": 0.250, "lot_mul": 0.9, "w": (0.8, 1.2, 0.4, 1.6, 2.8), "dur": "日足・週足支持帯反発翌営業日始値約定 → 最大20営業日保有", "beg_title": "バイ＆ホールド実戦講座"}
}

def get_style_spec(style: str) -> dict:
    pfx = style.split(" ")[1] if " " in str(style) else str(style)
    return STYLE_SPEC.get(pfx, STYLE_SPEC["デイトレード"])

GLOBAL_MARKET_TICKERS = [
    ("8035.T", "東京エレクトロン", "半導体・前工程・検査", "前工程コータ/エッチャ世界首位"),
    ("6857.T", "アドバンテスト", "半導体・前工程・検査", "GPU/HBMテスタ独占"),
    ("6920.T", "レーザーテック", "半導体・前工程・検査", "EUVマスクブランクス検査100%独占"),
    ("6146.T", "ディスコ", "半導体・前工程・検査", "切断・研削ダイサ世界シェア圧倒的"),
    ("6723.T", "ルネサスエレクトロニクス", "半導体・前工程・検査", "車載マイコン・エッジAI半導体"),
    ("7735.T", "SCREEN-HD", "半導体・前工程・検査", "ウエハ洗浄装置グローバルリーダー"),
    ("NVDA", "NVIDIA", "半導体・前工程・検査", "AIアクセラレータ・CUDA独占覇権"),
    ("TSM", "TSMC", "半導体・前工程・検査", "最先端2nmファウンドリ受託世界首位"),
    ("ARM", "Arm-Holdings", "半導体・前工程・検査", "超省電力AIプロセッサIP"),
    ("9984.T", "ソフトバンクG", "AI・ソフトウェア・SaaS", "Arm親会社・超知能AIエコシステム投資"),
    ("3778.T", "さくらインターネット", "AI・ソフトウェア・SaaS", "政府認定・国策GPUクラウド基盤"),
    ("PLTR", "パランティア", "AI・ソフトウェア・SaaS", "防衛省・米軍AIオントロジー統制"),
    ("MSFT", "Microsoft", "AI・ソフトウェア・SaaS", "Azure AI・OpenAI最大出資パートナー"),
    ("7011.T", "三菱重工業", "防衛・重工・造船", "防衛予算国策倍増・スタンドオフミサイル"),
    ("7012.T", "川崎重工業", "防衛・重工・造船", "潜水艦・防衛航空機・液体水素"),
    ("7013.T", "IHI", "防衛・重工・造船", "航空防衛エンジン・宇宙ロケット"),
    ("5803.T", "フジクラ", "AI電力・原発・電線", "AIデータセンター向け超高密度光配線"),
    ("5801.T", "古河電気工業", "AI電力・原発・電線", "超高圧送電ケーブル・AI光通信"),
    ("5802.T", "住友電気工業", "AI電力・原発・電線", "超高圧電力インフラ・車載ワイヤハーネス"),
    ("6501.T", "日立製作所", "AI電力・原発・電線", "送配電グリッド・グローバルインフラDX"),
    ("9501.T", "東京電力HD", "AI電力・原発・電線", "柏崎刈羽原発再稼働・AI電力供給"),
    ("VST", "ビストラ", "AI電力・原発・電線", "米AIデータセンター原子力直結電力"),
    ("5595.T", "QPS研究所", "宇宙・量子・ロボット", "小型SAR防衛衛星コンステレーション"),
    ("186A.T", "アストロスケール", "宇宙・量子・ロボット", "宇宙デブリ除去・軌道上サービス世界初"),
    ("TSLA", "テスラ", "宇宙・量子・ロボット", "FSD自律走行・Optimus人型ロボット"),
    ("IONQ", "アイオンQ", "宇宙・量子・ロボット", "イオントラップ型商用量子コンピュータ"),
    ("RGTI", "リゲッティ・コンピューティング", "宇宙・量子・ロボット", "超伝導量子プロセッサ"),
    ("8306.T", "三菱UFJフィナンシャルG", "金融・銀行・フィンテック", "金利上昇メリット・メガバンク首位"),
    ("8058.T", "三菱商事", "総合商社・資源・エネルギー", "総合商社・資源・AIインフラ投資"),
    ("4565.T", "ネクセラファーマ", "バイオ・創薬・ヘルスケア", "GPCR創薬・大型ライセンス提携"),
    ("5253.T", "カバー", "エンタメ・IP・消費グロース", "VTuber世界展開・グロース売買代金首位"),
    ("216A.T", "タイミー", "エンタメ・IP・消費グロース", "スキマバイト市場独占・HRビッグデータ"),
    ("3350.T", "メタプラネット", "小型急騰・仕手・モメンタム", "ビットコイン大量蓄積トレジャリー戦略"),
    ("4478.T", "フリー", "小型急騰・仕手・モメンタム", "クラウドSaaS・統合ERP"),
    ("4165.T", "プレイド", "小型急騰・仕手・モメンタム", "CXプラットフォーム・リアルタイム解析"),
]

# 要手動確認: 4483.T / 260A.T / 6594.T / 3436.T の現在の上場・取引ステータスを根拠日付付きで確認し維持または除外すること
DELISTED_OR_INVALID_CODES = {"4483.T", "260A.T", "6594.T", "3436.T"}

EXTENDED_SEED_LIST = GLOBAL_MARKET_TICKERS + [
    ("4063.T", "信越化学工業", "半導体・前工程・検査", "半導体シリコンウエハ世界首位"),
    ("6526.T", "ソシオネクスト", "半導体・前工程・検査", "先端カスタムSoCファブレス・AI半導体"),
    ("6525.T", "KOKUSAI ELECTRIC", "半導体・前工程・検査", "縦型成膜装置世界首位・最先端メモリ製造"),
    ("4369.T", "トリケミカル研究所", "半導体・前工程・検査", "最先端半導体向けHigh-k絶縁膜材料"),
    ("6254.T", "野村マイクロ・サイエンス", "半導体・前工程・検査", "半導体向け超純水装置"),
    ("6315.T", "TOWA", "半導体・前工程・検査", "HBM向けモールディング装置世界首位"),
    ("6871.T", "日本マイクロニクス", "半導体・前工程・検査", "HBM・DRAM向けプローブカード"),
    ("6323.T", "ローツェ", "半導体・前工程・検査", "半導体ウエハ搬送ロボット"),
    ("7741.T", "HOYA", "半導体・前工程・検査", "EUVマスクブランクス世界双璧"),
    ("6981.T", "村田製作所", "半導体・前工程・検査", "積層セラミックコンデンサ(MLCC)世界首位"),
    ("285A.T", "キオクシアHD", "半導体・前工程・検査", "次世代3D NANDフラッシュメモリ"),
    ("AVGO", "Broadcom", "半導体・前工程・検査", "カスタムAI ASIC・ネットワーク半導体"),
    ("AMD", "AMD", "半導体・前工程・検査", "AI GPU MIシリーズ・データセンターCPU"),
    ("6701.T", "NEC", "AI・ソフトウェア・SaaS", "防衛通信・顔認証・国策AI"),
    ("6702.T", "富士通", "AI・ソフトウェア・SaaS", "スーパーコンピュータ・防衛DX"),
    ("6532.T", "ベイカレント", "AI・ソフトウェア・SaaS", "総合DX戦略コンサルティング・高収益成長"),
    ("3993.T", "PKSHA Technology", "AI・ソフトウェア・SaaS", "アルゴリズム実装・企業向けAI"),
    ("5574.T", "ABEJA", "AI・ソフトウェア・SaaS", "生成AI基盤プラットフォーム"),
    ("3697.T", "SHIFT", "AI・ソフトウェア・SaaS", "ソフトウェアテスト・DX推進"),
    ("4194.T", "ビジョナル", "AI・ソフトウェア・SaaS", "ハイクラスHRテック・クラウド人材基盤"),
    ("9433.T", "KDDI", "AI・ソフトウェア・SaaS", "AIデータセンター・Starlink連携"),
    ("CRWD", "CrowdStrike", "AI・ソフトウェア・SaaS", "AIサイバーセキュリティ"),
    ("GOOGL", "Alphabet", "AI・ソフトウェア・SaaS", "Gemini AI・TPU・量子チップWillow"),
    ("META", "Meta Platforms", "AI・ソフトウェア・SaaS", "LlamaオープンAI・巨額GPU投資"),
    ("ORCL", "Oracle", "AI・ソフトウェア・SaaS", "OCI AIデータセンター・クラウド基盤"),
    ("7014.T", "名村造船所", "防衛・重工・造船", "造船国策・防衛艦艇建造"),
    ("7003.T", "三井E&S", "防衛・重工・造船", "船舶エンジン・港湾クレーン国策"),
    ("6503.T", "三菱電機", "防衛・重工・造船", "防衛レーダー・パワー半導体"),
    ("6946.T", "日本アビオニクス", "防衛・重工・造船", "防衛情報表示システム・赤外線"),
    ("7721.T", "東京計器", "防衛・重工・造船", "防衛航空計器・マイクロ波"),
    ("6208.T", "石川製作所", "防衛・重工・造船", "防衛機器・地政学テーマ"),
    ("4274.T", "細谷火工", "防衛・重工・造船", "自衛隊向け火工品・防衛関連"),
    ("LMT", "Lockheed Martin", "防衛・重工・造船", "米防衛最大手・F-35/ミサイル防衛"),
    ("NOC", "Northrop Grumman", "防衛・重工・造船", "ステルス爆撃機・宇宙防衛システム"),
    ("6367.T", "ダイキン工業", "AI電力・原発・電線", "AIデータセンター向け高効率空調・冷却システム"),
    ("9432.T", "NTT", "AI電力・原発・電線", "IOWN光電融合・次世代通信インフラ"),
    ("9502.T", "中部電力", "AI電力・原発・電線", "浜岡原発・データセンター電力供給"),
    ("9503.T", "関西電力", "AI電力・原発・電線", "原発稼働率首位・AI電力インフラ"),
    ("1942.T", "関電工", "AI電力・原発・電線", "データセンター電気設備工事"),
    ("1951.T", "エクシオグループ", "AI電力・原発・電線", "光通信・データセンターインフラ施工"),
    ("SMCI", "Super Micro Computer", "AI電力・原発・電線", "AIサーバー・液冷ラック"),
    ("OKLO", "Oklo", "AI電力・原発・電線", "次世代SMR小型モジュール原子炉"),
    ("CEG", "Constellation Energy", "AI電力・原発・電線", "米最大原子力発電・データセンター電力"),
    ("SMR", "NuScale Power", "AI電力・原発・電線", "小型モジュール原子炉(SMR)開発"),
    ("278A.T", "Terra Drone", "宇宙・量子・ロボット", "産業用ドローン・空飛ぶクルマ運航管理"),
    ("290A.T", "Synspective", "宇宙・量子・ロボット", "小型SAR衛星コンステレーション"),
    ("9348.T", "ispace", "宇宙・量子・ロボット", "民間月面探査・シスルナ経済圏"),
    ("247A.T", "Aiロボティクス", "宇宙・量子・ロボット", "AIマーケティング・D2C急成長"),
    ("6954.T", "ファナック", "宇宙・量子・ロボット", "FA・産業用ロボット世界大手"),
    ("6861.T", "キーエンス", "宇宙・量子・ロボット", "FAセンサー・高収益自動化インフラ"),
    ("RKLB", "Rocket Lab", "宇宙・量子・ロボット", "小型ロケット打ち上げ・宇宙システム"),
    ("ASTS", "AST SpaceMobile", "宇宙・量子・ロボット", "衛星直接スマホブロードバンド通信"),
    ("QBTS", "D-Wave Quantum", "宇宙・量子・ロボット", "量子アニーリング商用先駆"),
    ("QUBT", "Quantum Computing", "宇宙・量子・ロボット", "フォトニクス量子コンピュータ"),
    ("8316.T", "三井住友フィナンシャルG", "金融・銀行・フィンテック", "高配当・金利上昇恩恵"),
    ("8411.T", "みずほフィナンシャルG", "金融・銀行・フィンテック", "メガバンク・金利上昇恩恵"),
    ("5838.T", "楽天銀行", "金融・銀行・フィンテック", "金利上昇恩恵・ネット銀行フィンテック首位"),
    ("8766.T", "東京海上HD", "金融・銀行・フィンテック", "損害保険最大手・海外保険事業"),
    ("8604.T", "野村HD", "金融・銀行・フィンテック", "国内証券最大手・資産運用拡大"),
    ("8473.T", "SBIホールディングス", "金融・銀行・フィンテック", "ネット金融総合グループ・暗号資産"),
    ("JPM", "JPMorgan Chase", "金融・銀行・フィンテック", "米メガバンク首位・投資銀行"),
    ("HOOD", "Robinhood Markets", "金融・銀行・フィンテック", "個人投資家・暗号資産取引プラットフォーム"),
    ("8001.T", "伊藤忠商事", "総合商社・資源・エネルギー", "非資源ビジネス・高ROE商社"),
    ("8031.T", "三井物産", "総合商社・資源・エネルギー", "資源・LNG・エネルギー権益大手"),
    ("8002.T", "丸紅", "総合商社・資源・エネルギー", "電力・食料・非資源成長商社"),
    ("8053.T", "住友商事", "総合商社・資源・エネルギー", "インフラ・メディア・資源商社"),
    ("1605.T", "INPEX", "総合商社・資源・エネルギー", "国内最大エネルギー開発・原油/LNG"),
    ("5020.T", "ENEOSホールディングス", "総合商社・資源・エネルギー", "石油元売り首位・次世代エネルギー"),
    ("XOM", "ExxonMobil", "総合商社・資源・エネルギー", "米エネルギーメジャー最大手"),
    ("CVX", "Chevron", "総合商社・資源・エネルギー", "総合エネルギー大手・高配当"),
    ("4592.T", "サンバイオ", "バイオ・創薬・ヘルスケア", "再生細胞薬バイオモメンタム"),
    ("190A.T", "Chordia Therapeutics", "バイオ・創薬・ヘルスケア", "創薬バイオベンチャー"),
    ("4568.T", "第一三共", "バイオ・創薬・ヘルスケア", "ADC抗がん剤世界展開・製薬主力"),
    ("4519.T", "中外製薬", "バイオ・創薬・ヘルスケア", "抗体医薬・創薬力国内トップクラス"),
    ("4502.T", "武田薬品工業", "バイオ・創薬・ヘルスケア", "グローバル製薬大手・高配当ディフェンシブ"),
    ("4503.T", "アステラス製薬", "バイオ・創薬・ヘルスケア", "がん・遺伝子治療パイプライン"),
    ("LLY", "Eli Lilly", "バイオ・創薬・ヘルスケア", "肥満症/糖尿病薬GLP-1世界首位"),
    ("NVO", "Novo Nordisk", "バイオ・創薬・ヘルスケア", "GLP-1創薬グローバルリーダー"),
    ("6758.T", "ソニーグループ", "エンタメ・IP・消費グロース", "イメージセンサ・エンタメIP"),
    ("7974.T", "任天堂", "エンタメ・IP・消費グロース", "次世代機サイクル・世界的IP"),
    ("9166.T", "GENDA", "エンタメ・IP・消費グロース", "エンタメM&Aロールアップ成長株"),
    ("5032.T", "ANYCOLOR", "エンタメ・IP・消費グロース", "VTuberグループ運営・高収益IPモデル"),
    ("4385.T", "メルカリ", "エンタメ・IP・消費グロース", "フリマプラットフォーム・フィンテック"),
    ("6098.T", "リクルートHD", "エンタメ・IP・消費グロース", "HRテック・AIマッチング"),
    ("9983.T", "ファーストリテイリング", "エンタメ・IP・消費グロース", "グローバルアパレル首位・ユニクロ"),
    ("8136.T", "サンリオ", "エンタメ・IP・消費グロース", "グローバルキャラクターIPライセンス"),
    ("NFLX", "Netflix", "エンタメ・IP・消費グロース", "動画配信世界首位・広告プラン拡大"),
    ("6619.T", "ダブル・スコープ", "小型急騰・仕手・モメンタム", "EV電池セパレータ・高ボラ銘柄"),
    ("2334.T", "イオレ", "小型急騰・仕手・モメンタム", "小型グロース・需給テーマ株"),
    ("3905.T", "データセクション", "小型急騰・仕手・モメンタム", "AIデータセンター・小型急騰常連"),
    ("4881.T", "ファンペップ", "小型急騰・仕手・モメンタム", "機能性ペプチド創薬・高ボラ小型"),
    ("MSTR", "Strategy", "小型急騰・仕手・モメンタム", "ビットコイン大量保有・レバレッジ連動"),
    ("COIN", "Coinbase", "小型急騰・仕手・モメンタム", "米暗号資産取引所最大手"),
    ("SOUN", "SoundHound AI", "小型急騰・仕手・モメンタム", "音声AIモメンタム・高ボラティリティ"),
]

EXTENDED_SEED_DICT = {c: {"code": c, "name": n, "genre": g, "theme": t} for c, n, g, t in EXTENDED_SEED_LIST if c not in DELISTED_OR_INVALID_CODES}
STOCK_METADATA_CACHE = {c: {"name": n, "genre": g, "theme": t} for c, n, g, t in EXTENDED_SEED_LIST if c not in DELISTED_OR_INVALID_CODES}

# 静的参考メモ: 最新の申請・上場状況・主幹事・事業規模は必ずJPX/SEC公式リンクで参照すること
UPCOMING_IPO_WATCHLIST = [
    {
        "code": "未定",
        "en_name": "Anthropic",
        "is_us": True,
        "stage_label": "🟣 米国メガIPO監視候補（生成AI・フロンティアモデル）",
        "name": "Anthropic（アンソロピック）",
        "market": "米国NASDAQ / NYSE（マルチソース上場検証中）",
        "listing_date_disp": "マルチソース上場実態検証中",
        "offer_info": "市場データ・SEC登録情報照合中",
        "bb_info": "SEC EDGAR / 市場取引ステータス照合中",
        "lead_underwriter": "モルガン・スタンレー / ゴールドマン・サックス / JPモルガン（観測）（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "超大型メガIPO（グローバルAI機関投資家集中）",
        "theme": "次世代AIモデル『Claude』・AI安全基盤・Amazon/Google巨額出資パートナー",
        "business_desc": "フロンティアAI『Claude』シリーズを開発する世界トップクラスのAI安全性・基盤モデル企業。Amazon（AWS）およびAlphabet（Google）から巨額の戦略出資とクラウド計算資源供給を受け、エンタープライズ向けAI実装で急成長。NVIDIA・Broadcom・データセンター電力株（VST/CEG/フジクラ等）へ強力な連想資金を波及させます。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "SEC提出書類や上場取引開始が確認され次第、既上場IPOサバイバルプールへ自動昇格し、日米のAI半導体・データセンター電力インフラ銘柄との連動需給をリアルタイム追跡します。",
        "query": '("Anthropic" OR "アンソロピック") ("IPO" OR "上場" OR "S-1" OR "NASDAQ" OR "NYSE")'
    },
    {
        "code": "未定",
        "en_name": "OpenAI",
        "is_us": True,
        "stage_label": "🟣 米国メガIPO監視候補（生成AI・AGIインフラ）",
        "name": "OpenAI（オープンAI）",
        "market": "米国NASDAQ / NYSE（マルチソース上場検証中）",
        "listing_date_disp": "マルチソース上場実態検証中",
        "offer_info": "市場データ・SEC登録情報照合中",
        "bb_info": "SEC EDGAR / 市場取引ステータス照合中",
        "lead_underwriter": "ゴールドマン・サックス / モルガン・スタンレー（観測）（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "世界最大級メガIPO（AIインフラ・半導体セクター中核）",
        "theme": "ChatGPT・推論モデル群・Stargate超巨大AIデータセンター構想",
        "business_desc": "生成AIブームを牽引する世界最大のAI開発企業。営利法人への組織再編と『Stargate』超大型AIデータセンター建設計画を進めており、ソフトバンクG・Microsoft・NVIDIA・Oracle等と巨大なAIエコシステムを形成しています。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "上場準備・再編ニュースやSEC登録進展が出るたびにソフトバンクG（9984）や半導体前工程・検査装置株（アドバンテスト・東京エレクトロン）のボラティリティが急拡大する最重要カタリストです。",
        "query": '("OpenAI" OR "オープンAI") ("IPO" OR "上場" OR "S-1" OR "NASDAQ" OR "NYSE")'
    },
    {
        "code": "未定",
        "en_name": "Databricks",
        "is_us": True,
        "stage_label": "🟣 米国大型IPO監視候補（エンタープライズAI・データ基盤）",
        "name": "Databricks（データブリックス）",
        "market": "米国NASDAQ（マルチソース上場検証中）",
        "listing_date_disp": "マルチソース上場実態検証中",
        "offer_info": "市場データ・SEC登録情報照合中",
        "bb_info": "SEC EDGAR / 市場取引ステータス照合中",
        "lead_underwriter": "モルガン・スタンレー / ゴールドマン・サックス（観測）（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "超大型テックIPO（クラウド・AIソフトウェア中核）",
        "theme": "データレイクハウス基盤・企業向け生成AIエージェント統合プラットフォーム",
        "business_desc": "企業の膨大なデータを統合管理し、独自の生成AIモデル構築・運用を可能にする『データレイクハウス』のパイオニア。SnowflakeやPalantirと並ぶエンタープライズAIインフラの筆頭格であり、上場時期が常にウォール街で注目されています。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "AIソフトウェア・クラウド銘柄（Palantir・CrowdStrike・日本のDX/AI関連株）のバリュエーション再評価を促す大型IPO候補です。",
        "query": '("Databricks" OR "データブリックス") ("IPO" OR "上場" OR "S-1" OR "NASDAQ" OR "NYSE")'
    },
    {
        "code": "未定",
        "en_name": "PayPay",
        "is_us": False,
        "stage_label": "🟠 上場準備・承認監視候補（大型フィンテック）",
        "name": "PayPay（ペイペイ）",
        "market": "東証プライム / 米国NASDAQ（マルチソース上場検証中）",
        "listing_date_disp": "マルチソース上場実態検証中",
        "offer_info": "JPX/SEC/市場データ照合中",
        "bb_info": "JPX・Yahoo!ファイナンスIPO照合中",
        "lead_underwriter": "野村證券 / 三菱UFJモルガン・スタンレー / ゴールドマン・サックス（観測）（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "超大型（1,000億円超・機関投資家主導型）",
        "theme": "国内QRコード決済シェア圧倒的首位・金融スーパーアプリ基盤",
        "business_desc": "登録ユーザー6,500万人超を抱える国内最大のキャッシュレス決済プラットフォーム。PayPay銀行・PayPay証券・PayPayカードとの金融エコシステム統合により黒字化と高収益化を実現。ソフトバンクグループ・LYグループの中核フィンテック資産として国内外の機関投資家から最注目されています。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "超大型案件のため初値急騰（2倍超）よりも、公開価格近辺での落ち着いた初値形成後に海外パッシブ資金・指数組み入れ需要でじわじわ上昇する『セカンダリー順張り型』の需給構造が想定されます。",
        "query": '"PayPay" ("上場" OR "IPO" OR "新規上場")'
    },
    {
        "code": "未定",
        "en_name": "SpaceX",
        "is_us": True,
        "stage_label": "🟣 米国メガIPO監視候補（宇宙・衛星通信）",
        "name": "SpaceX / Starlink（スペースX・スターリンク）",
        "market": "米国NASDAQ / NYSE（マルチソース上場検証中）",
        "listing_date_disp": "マルチソース上場実態検証中",
        "offer_info": "市場データ・SEC登録情報照合中",
        "bb_info": "SEC EDGAR / 市場取引ステータス照合中",
        "lead_underwriter": "モルガン・スタンレー / ゴールドマン・サックス（観測）（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "世界最大級メガIPO（グローバル機関投資家集中）",
        "theme": "低軌道衛星ブロードバンド網Starlink・再使用型ロケットStarship世界独占",
        "business_desc": "世界の軌道上打ち上げ重量の8割以上を独占する宇宙輸送インフラ企業であり、衛星通信事業『Starlink』は世界100ヶ国以上で契約数を急拡大中。日本の宇宙関連株（QPS研究所・アストロスケール・ispace）や通信株への連想買いを直接引き起こす最重要グローバルIPO候補です。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "上場承認報道が出た瞬間から国内の宇宙・衛星関連セクターへ強力なテーマ資金が波及します。本体またはStarlink上場時は米国市場での流動性爆発と初動ボラティリティ拡大に要注目です。",
        "query": '("SpaceX" OR "Starlink") ("IPO" OR "上場" OR "S-1" OR "NASDAQ" OR "NYSE")'
    },
    {
        "code": "未定",
        "en_name": "Sakana AI",
        "is_us": False,
        "stage_label": "🟠 上場準備・承認監視候補（AI・クラウド）",
        "name": "Sakana AI（サカナAI）",
        "market": "東証プライム / グロース（マルチソース上場検証中）",
        "listing_date_disp": "マルチソース上場実態検証中",
        "offer_info": "JPX/市場データ照合中",
        "bb_info": "JPX・Yahoo!ファイナンスIPO照合中",
        "lead_underwriter": "野村證券 / SMBC日興証券 / モルガン・スタンレー（観測）（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "大型グロース〜プライム（機関・海外勢参入型）",
        "theme": "進化的モデルマージ技術・日本発の次世代生成AIユニコーン",
        "business_desc": "元Google Brainのトップ研究者らが東京で創業した日本発のAIユニコーン企業。少量の計算資源で複数のAIモデルを自動融合させる独自技術を持ち、NVIDIAや国内メガバンク・大手通信各社が出資参画。日本の国策AI・ソブリンAI開発の中核を担う存在です。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "AI・半導体テーマとの親和性が極めて高く、上場承認が発表されれば国内AI関連株（さくらインターネット・PKSHA等）の連れ高トリガーになりやすい注目案件です。",
        "query": '"Sakana AI" ("上場" OR "IPO" OR "資金調達" OR "新規上場")'
    },
    {
        "code": "未定",
        "en_name": "JSR",
        "is_us": False,
        "stage_label": "🟠 上場準備・承認監視候補（半導体・メモリ）",
        "name": "JSR（次世代半導体フォトレジスト再上場観測）",
        "market": "東証プライム（マルチソース再上場検証中）",
        "listing_date_disp": "マルチソース上場実態検証中",
        "offer_info": "JPX/市場データ照合中",
        "bb_info": "JPX・Yahoo!ファイナンスIPO照合中",
        "lead_underwriter": "野村證券 / 大和証券 / みずほ証券（観測）（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "超大型プライム（半導体セクター中核）",
        "theme": "EUVフォトレジスト世界首位級・最先端半導体材料インフラ",
        "business_desc": "最先端半導体製造に不可欠なEUV（極端紫外線）露光用フォトレジストで世界トップシェアを誇る化学材料メーカー。JICによる非公開化を経て業界再編と研究開発投資を加速させており、半導体前工程セクターのバリュエーション基準となる大型再上場候補です。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "東京エレクトロン・SCREEN・トリケミカル研究所など半導体材料・装置株と強い相関を持ち、再上場観測報道が出るたびに材料セクター全体の再評価買いを誘発します。",
        "query": '"JSR" ("再上場" OR "IPO" OR "新規上場" OR "半導体")'
    },
    {
        "code": "285A",
        "en_name": "Kioxia Holdings",
        "is_us": False,
        "stage_label": "🟢 既上場大型IPO（マルチソース検証対象）",
        "name": "キオクシアホールディングス",
        "market": "東証プライム（2024年12月18日上場）",
        "listing_date_disp": "2024-12-18 上場済（プライム大型）",
        "offer_info": "公開価格 1,455円 ／ 初値 1,440円（公募比 -1.0%）",
        "bb_info": "BB完了・東証プライム売買代金上位常連",
        "lead_underwriter": "三菱UFJモルガン・スタンレー / 野村 / SMBC日興（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "約1,200億円（超大型プライム・高流動性）",
        "theme": "AIデータセンター向け大容量エンタープライズSSD・3D NANDフラッシュ世界大手",
        "business_desc": "旧東芝メモリを源流とする世界屈指のフラッシュメモリ専業メーカー。AIサーバーの学習・推論データ爆発に伴うエンタープライズ向け大容量SSD需要の急拡大を背景に、業績回復と設備投資サイクルの恩恵を直接受ける東証プライムの大型IPO銘柄です。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "超大型上場のため初値は公募価格近辺で落ち着いたものの、上場後の業績モメンタムとAIメモリ需要を背景に機関投資家の組み入れが進み、セカンダリー相場で強いトレンドを形成しやすい典型例です。",
        "query": '"キオクシア" 株価'
    },
    {
        "code": "290A",
        "en_name": "Synspective",
        "is_us": False,
        "stage_label": "🟢 既上場グロースIPO（マルチソース検証対象）",
        "name": "Synspective（シンスペクティブ）",
        "market": "東証グロース（2024年12月19日上場）",
        "listing_date_disp": "2024-12-19 上場済（宇宙グロース）",
        "offer_info": "公開価格 480円 ／ 初値 603円（公募比 +25.6%）",
        "bb_info": "BB完了・防衛省/官公庁向けSAR衛星案件",
        "lead_underwriter": "野村證券（※静的参考メモ・最新状況は公式リンク参照）",
        "absorption_scale": "約138億円（中型グロース・テーマ性特化）",
        "theme": "小型SAR（合成開口レーダー）衛星コンステレーション開発・安全保障ソリューション",
        "business_desc": "天候や昼夜を問わず地表を高精細観測できる小型SAR衛星を自社開発・打ち上げ・解析まで一気通貫で提供する宇宙ベンチャー。防衛省や防災インフラ向けの長期契約が拡大しており、QPS研究所と並ぶ日本の宇宙国策グロースの双璧です。（※静的参考メモ・最新状況は公式リンク参照）",
        "supply_outlook": "公開価格480円から初値603円（+25.6%）と健全な初値形成後、宇宙・防衛予算関連の材料が出るたびに短期資金が集中しやすい高ボラティリティ銘柄です。ロックアップ解除期日とVWAP支持帯を意識した押し目狙いが有効です。",
        "query": '"Synspective" 株価'
    }
]

REAL_IPO_GROWTH_UNIVERSE = [
    ("186A.T", "アストロスケールHD", "東証グロース", "宇宙デブリ除去・軌道上サービス世界初"), ("216A.T", "タイミー", "東証グロース", "スキマバイト市場独占・HRビッグデータ"), ("5595.T", "QPS研究所", "東証グロース", "小型SAR防衛衛星コンステレーション"),
    ("9166.T", "GENDA", "東証グロース", "エンタメ・アミューズメントM&Aロールアップ"), ("6526.T", "ソシオネクスト", "東証プライム", "先端カスタムSoCファブレス・AI半導体設計"), ("285A.T", "キオクシアHD", "東証プライム", "次世代3D NANDフラッシュメモリ大型上場"),
    ("290A.T", "Synspective", "東証グロース", "小型SAR衛星コンステレーション開発・運用"), ("278A.T", "Terra Drone", "東証グロース", "産業用ドローン・空飛ぶクルマ運航管理"), ("247A.T", "Aiロボティクス", "東証グロース", "AIマーケティングシステム・自社ブランド展開"),
    ("4194.T", "ビジョナル", "東証プライム", "ハイクラスHRテック・クラウド人材基盤"), ("190A.T", "Chordia Therapeutics", "東証グロース", "RNA制御ストレス標的の次世代創薬バイオ"), ("9348.T", "ispace", "東証グロース", "民間月面資源開発・ランダー輸送サービス"),
    ("5253.T", "カバー", "東証グロース", "VTuberプロダクション・IPメタバース展開"), ("5032.T", "ANYCOLOR", "東証プライム", "VTuberグループ運営・高収益コマース"), ("5574.T", "ABEJA", "東証グロース", "エンタープライズ生成AI導入基盤"),
    ("3993.T", "PKSHA Technology", "東証スタンダード", "未来型アルゴリズム・自然言語処理AI"), ("4478.T", "フリー", "東証グロース", "統合型クラウドERP・スモールビジネスDX"), ("4165.T", "プレイド", "東証グロース", "CXプラットフォームKARTE・データ解析")
]

IPO_HISTORICAL_META = {
    "186A.T": {"listing_date": "2024-06-05", "offer_price": 850, "initial_price": 1281, "lead_underwriter": "三菱UFJモルガン・スタンレー証券", "absorption_scale": "約246億円（大型グロース）", "note": ""},
    "216A.T": {"listing_date": "2024-07-26", "offer_price": 1450, "initial_price": 1850, "lead_underwriter": "大和証券 / 三菱UFJモルガン・スタンレー", "absorption_scale": "約493億円（大型グロース）", "note": ""},
    "285A.T": {"listing_date": "2024-12-18", "offer_price": 1455, "initial_price": 1440, "lead_underwriter": "三菱UFJモルガン・スタンレー / 野村 / SMBC日興", "absorption_scale": "約1,200億円（超大型プライム）", "note": ""},
    "290A.T": {"listing_date": "2024-12-19", "offer_price": 480, "initial_price": 603, "lead_underwriter": "野村證券", "absorption_scale": "約138億円（中型グロース）", "note": ""},
    "278A.T": {"listing_date": "2024-11-29", "offer_price": 2350, "initial_price": 2162, "lead_underwriter": "SMBC日興証券 / 大和証券", "absorption_scale": "約62億円（中型グロース）", "note": ""},
    "247A.T": {"listing_date": "2024-09-27", "offer_price": 1760, "initial_price": 2453, "lead_underwriter": "SBI証券", "absorption_scale": "約29億円（小型グロース）", "note": ""},
    "190A.T": {"listing_date": "2024-06-14", "offer_price": 153, "initial_price": 252, "lead_underwriter": "SMBC日興証券", "absorption_scale": "約38億円（バイオ小型）", "note": ""},
    "5595.T": {"listing_date": "2023-12-06", "offer_price": 390, "initial_price": 860, "lead_underwriter": "SMBC日興証券", "absorption_scale": "約71億円（宇宙グロース）", "note": ""},
    "9166.T": {"listing_date": "2023-07-28", "offer_price": 1770, "initial_price": 1560, "lead_underwriter": "SBI証券 / SMBC日興証券", "absorption_scale": "約148億円（中型グロース）", "note": ""},
    "9348.T": {"listing_date": "2023-04-12", "offer_price": 254, "initial_price": 1000, "lead_underwriter": "SMBC日興証券", "absorption_scale": "約76億円（宇宙グロース）", "note": ""},
    "5253.T": {"listing_date": "2023-03-27", "offer_price": 750, "initial_price": 1422, "lead_underwriter": "三菱UFJモルガン・スタンレー / みずほ証券", "absorption_scale": "約105億円（中型グロース）", "note": ""},
    "5032.T": {"listing_date": "2022-06-08", "offer_price": 1530, "initial_price": 4810, "lead_underwriter": "三菱UFJモルガン・スタンレー / 大和証券", "absorption_scale": "約34億円（小型グロース）", "note": ""},
    "5574.T": {"listing_date": "2023-06-13", "offer_price": 1550, "initial_price": 4680, "lead_underwriter": "野村證券", "absorption_scale": "約24億円（AI小型グロース）", "note": ""},
    "6526.T": {"listing_date": "2022-10-12", "offer_price": 3650, "initial_price": 3835, "lead_underwriter": "野村證券 / SMBC日興証券", "absorption_scale": "約667億円（大型プライム）", "note": ""},
    "4194.T": {"listing_date": "2021-04-22", "offer_price": 5000, "initial_price": 7250, "lead_underwriter": "野村證券 / モルガン・スタンレーMUFG", "absorption_scale": "約694億円（大型マザーズ）", "note": ""},
    "3993.T": {"listing_date": "2017-09-22", "offer_price": 2400, "initial_price": 5480, "lead_underwriter": "SMBC日興証券", "absorption_scale": "約132億円（AIマザーズ）", "note": ""},
    "4478.T": {"listing_date": "2019-12-17", "offer_price": 2000, "initial_price": 2500, "lead_underwriter": "三菱UFJモルガン・スタンレー / 大和証券", "absorption_scale": "約384億円（大型SaaS）", "note": ""},
    "4165.T": {"listing_date": "2020-12-17", "offer_price": 1600, "initial_price": 3190, "lead_underwriter": "みずほ証券 / 野村證券", "absorption_scale": "約258億円（中型SaaS）", "note": ""}
}

_UNIQUE_IPO_GROWTH_UNIVERSE, _SEEN_IPO_UNIVERSE = [], set()
for _ic, _inm, _imkt, _ith in REAL_IPO_GROWTH_UNIVERSE:
    if _ic not in _SEEN_IPO_UNIVERSE and _ic not in DELISTED_OR_INVALID_CODES:
        _SEEN_IPO_UNIVERSE.add(_ic); _UNIQUE_IPO_GROWTH_UNIVERSE.append((_ic, _inm, _imkt, _ith))
        if _ic not in STOCK_METADATA_CACHE: STOCK_METADATA_CACHE[_ic] = {"name": _inm, "genre": "小型急騰・仕手・モメンタム", "theme": _ith}
REAL_IPO_GROWTH_UNIVERSE = _UNIQUE_IPO_GROWTH_UNIVERSE

TOPIX100_CORE_CODES = {"8035.T", "6857.T", "6920.T", "6146.T", "6723.T", "7011.T", "9984.T", "6501.T", "4063.T", "6758.T", "6701.T", "6702.T", "9432.T", "9433.T", "6098.T", "7974.T", "8306.T", "8316.T", "8411.T", "8058.T", "8001.T", "8031.T", "6367.T", "6981.T", "7741.T", "6954.T", "6861.T", "4568.T", "4519.T", "4502.T", "9983.T", "8766.T"}
HIGH_BETA_VOLATILE_CODES = {"6920.T", "6146.T", "6857.T", "5803.T", "6315.T", "6871.T", "6254.T", "6526.T", "6525.T", "285A.T", "NVDA", "SMCI", "ARM", "TSLA", "MSTR", "COIN"}
SMALL_MOMENTUM_SPEC_CODES = {"5595.T", "186A.T", "3350.T", "5253.T", "216A.T", "4478.T", "4165.T", "4592.T", "4565.T", "190A.T", "247A.T", "278A.T", "290A.T", "9348.T", "6208.T", "4274.T", "6619.T", "5574.T", "3993.T", "7014.T", "7003.T", "9166.T", "5032.T", "2334.T", "3905.T", "4881.T", "IONQ", "RGTI", "QBTS", "QUBT", "ASTS", "RKLB", "OKLO", "SMR", "SOUN"}
DEFENSIVE_LARGE_CODES = {"9432.T", "9433.T", "9501.T", "9502.T", "9503.T", "8306.T", "8316.T", "8411.T", "8766.T", "8058.T", "8001.T", "8031.T", "8002.T", "8053.T", "1605.T", "5020.T", "4502.T", "4568.T", "4519.T", "1942.T", "1951.T", "MSFT", "GOOGL", "JPM", "XOM", "CVX"}
BEARISH_NEWS_KEYWORDS = ["下方修正", "減益", "赤字", "希薄化", "売り出し", "公募増資", "ストップ安", "業績悪化", "不祥事", "訴訟", "立会外分売", "新株予約権", "第三者割当", "ロックアップ", "投資判断引き下げ", "延期"]

TSE_PRICE_LIMIT_TABLE = [
    (100.0, 30.0), (200.0, 50.0), (500.0, 80.0), (700.0, 100.0), (1000.0, 150.0),
    (1500.0, 300.0), (2000.0, 400.0), (3000.0, 500.0), (5000.0, 700.0), (7000.0, 1000.0),
    (10000.0, 1500.0), (15000.0, 3000.0), (20000.0, 4000.0), (30000.0, 5000.0),
    (50000.0, 7000.0), (70000.0, 10000.0), (100000.0, 15000.0), (150000.0, 30000.0),
    (200000.0, 40000.0), (300000.0, 50000.0), (500000.0, 70000.0), (700000.0, 100000.0),
    (1000000.0, 150000.0), (1500000.0, 300000.0), (2000000.0, 400000.0), (3000000.0, 500000.0),
    (5000000.0, 700000.0), (7000000.0, 1000000.0), (10000000.0, 1500000.0)
]

def get_tse_price_limit(prev_close: float) -> float:
    pc = float(prev_close or 0.0)
    if pc <= 0: return 0.0
    for thresh, lim in TSE_PRICE_LIMIT_TABLE:
        if pc < thresh: return lim
    return 1500000.0

def get_tse_tick_step(val: float, full_code: str) -> float:
    if ".T" not in str(full_code): return 0.01
    if str(full_code) in TOPIX100_CORE_CODES: return 0.1 if val <= 1000 else (0.5 if val <= 3000 else (1.0 if val <= 10000 else (5.0 if val <= 30000 else 10.0)))
    return 1.0 if val <= 3000 else (5.0 if val <= 5000 else (10.0 if val <= 30000 else (50.0 if val <= 50000 else 100.0)))

def round_to_tse_tick(val: float, full_code: str, mode: str = "nearest") -> float:
    if val <= 0: return 0.0
    if ".T" not in str(full_code): return round(float(val), 2)
    tick = get_tse_tick_step(val, full_code)
    q = float(val) / tick
    res = math.ceil(q - 1e-9) * tick if mode == "ceil" else (math.floor(q + 1e-9) * tick if mode == "floor" else round(q) * tick)
    return round(res, 1) if tick < 1.0 else float(int(round(res)))

def apply_unfavorable_tick_slip(val: float, full_code: str, is_long_entry_or_short_exit: bool) -> float:
    if val <= 0: return 0.0
    tick = get_tse_tick_step(val, full_code)
    if is_long_entry_or_short_exit:
        base = round_to_tse_tick(val, full_code, "ceil")
        return round(base + tick, 2) if tick < 1.0 else float(int(round(base + tick)))
    base = round_to_tse_tick(val, full_code, "floor")
    res = max(base - tick, tick)
    return round(res, 2) if tick < 1.0 else float(int(round(res)))

def fmt_px(val: float, is_jp: bool, full_code: str = "") -> str:
    if not is_jp: return f"${val:,.2f}"
    r_val = round_to_tse_tick(val, full_code or ".T", "nearest")
    return f"{r_val:,.1f}円" if r_val % 1 != 0 else f"{int(r_val):,}円"

def get_tse_session_regime() -> dict:
    now_dt = now_jst()
    if now_dt.weekday() >= 5: return {"label": "休場（週末）：翌営業日シナリオ準備期", "advice": "休場中のため、先物・SOX動向と前日VWAP・日足MA25・週足10年POCを確認し、翌朝9:05以降の確定足待ち指値シナリオを準備してください。"}
    mins = now_dt.hour * 60 + now_dt.minute
    if 9 * 60 <= mins < 9 * 60 + 30: return {"label": "初動ORB期 (9:00-9:30)", "advice": "寄付き直後の乱高下に飛びつかず、9:05以降の初動レンジ(OR15)と平均約定価格(VWAP)への押し目引きつけを確認してから執行してください。"}
    elif 9 * 60 + 30 <= mins < 11 * 60 + 30: return {"label": "前場トレンド期 (9:30-11:30)", "advice": "大口資金の流動性が最も高い時間帯です。OR15安値維持・押し目反発・高値ブレイク確定後の次バー執行を優先してください。"}
    elif 11 * 60 + 30 <= mins < 12 * 60 + 30: return {"label": "前引け昼休み：後場需給再点検期", "advice": "前場引け値と平均約定価格の位置関係を再点検し、後場寄付き（12:30）に備えて逆指値ラインを厳格設定してください。"}
    elif 12 * 60 + 30 <= mins < 13 * 60 + 30: return {"label": "後場需給転換期 (12:30-13:30)", "advice": "後場寄付き後の反転が発生しやすい時間帯です。新規エントリーの最終受付リミット（13:30）を意識してください。"}
    elif 13 * 60 + 30 <= mins <= 15 * 60 + 30: return {"label": "利益保護・手仕舞い期 (13:30-15:30)", "advice": "新規飛びつきは原則控え、既存建玉の+1.3R到達時35%分割利確・建値以上への逆指値ロックと大引け手仕舞いを優先してください。"}
    return {"label": "場外：翌営業日シナリオ準備期", "advice": "東証立会時間外のため、米市場・ドル円と当日終値・移動平均線から翌営業日の執行計画を事前セットしてください。"}

def get_market_session_regime(is_jp: bool = True) -> dict:
    if is_jp:
        return get_tse_session_regime()
    now_dt = now_market(False)
    if now_dt.weekday() >= 5:
        return {"label": "米国休場（週末）：翌営業日シナリオ準備期", "advice": "週末休場中のため、S&P500先物・SOX動向と前日VWAP・日足MA25・週足10年POCを確認し、翌営業日のNY時間9:35以降の確定足待ちシナリオを準備してください。"}
    mins = now_dt.hour * 60 + now_dt.minute
    if 4 * 60 <= mins < 9 * 60 + 30:
        return {"label": "米国プレマーケット (NY 4:00-9:30)", "advice": "薄商いのプレマーケットのため飛びつきを控え、9:30本場寄付き後の初動レンジ(OR15)とVWAP形成を待ってから執行してください。"}
    elif 9 * 60 + 30 <= mins < 10 * 60:
        return {"label": "米国序盤ORB期 (NY 9:30-10:00)", "advice": "寄付き直後の乱高下に飛びつかず、OR15レンジとVWAPへの押し目引きつけを確認してから執行してください。"}
    elif 10 * 60 <= mins < 12 * 60:
        return {"label": "米国前半トレンド期 (NY 10:00-12:00)", "advice": "機関投資家の流動性が高い時間帯です。OR15維持・押し目反発・高値ブレイク確定後の次バー執行を優先してください。"}
    elif 12 * 60 <= mins < 14 * 60 + 30:
        return {"label": "米国中盤レンジ期 (NY 12:00-14:30)", "advice": "NYランチタイムで出来高が細りやすい時間帯です。無理なブレイク追いは控え、VWAP支持・抵抗帯での反発確認を徹底してください。"}
    elif 14 * 60 + 30 <= mins <= 16 * 60:
        return {"label": "米国引け前手仕舞い期 (NY 14:30-16:00)", "advice": "引けにかけてのリバランスに注意し、既存建玉の+1.3R到達時35%分割利確・建値以上への逆指値ロックと大引け手仕舞いを優先してください。"}
    return {"label": "米国場外：翌営業日シナリオ準備期", "advice": "米国立会時間外のため、当日終値・移動平均線・アフター動向から翌営業日の執行計画を事前セットしてください。"}

def get_ticker_combat_profile(full_code: str, genre: str = "", rvol: float = 1.0, yz_vol: float = 0.3, market_cap: float = 0.0) -> dict:
    fc = str(full_code).upper()
    is_jp = ".T" in fc
    mcap = float(market_cap or 0.0)
    if mcap <= 0:
        mcap = float((STOCK_METADATA_CACHE.get(fc) or {}).get("market_cap", 0.0) or 0.0)
    if is_jp:
        if mcap >= 5e11 and "小型" not in genre:
            return {"tier_class": "Tier1: 超大型・機関コア主力", "cost_rate": 0.0008, "tp_mult": 1.00, "sl_mult": 1.00, "lot_cap_mult": 1.00, "min_rvol_req": 0.85, "max_gu_limit": 3.0}
        if 0 < mcap < 5e10:
            return {"tier_class": "Tier3: 小型高ボラ・モメンタム特化", "cost_rate": 0.0020, "tp_mult": 1.15, "sl_mult": 1.12, "lot_cap_mult": 0.60, "min_rvol_req": 1.15, "max_gu_limit": 2.5}
    else:
        if mcap >= 1e10 and fc not in SMALL_MOMENTUM_SPEC_CODES and "宇宙" not in genre and "半導体" not in genre:
            return {"tier_class": "Tier1: 超大型・機関コア主力", "cost_rate": 0.0008, "tp_mult": 1.00, "sl_mult": 1.00, "lot_cap_mult": 1.00, "min_rvol_req": 0.85, "max_gu_limit": 3.0}
        if 0 < mcap < 2e9:
            return {"tier_class": "Tier3: 小型高ボラ・モメンタム特化", "cost_rate": 0.0020, "tp_mult": 1.15, "sl_mult": 1.12, "lot_cap_mult": 0.60, "min_rvol_req": 1.15, "max_gu_limit": 2.5}
    if fc in SMALL_MOMENTUM_SPEC_CODES or "小型" in genre or "宇宙" in genre or "グロース" in genre or "バイオ" in genre: return {"tier_class": "Tier3: 小型高ボラ・モメンタム特化", "cost_rate": 0.0020, "tp_mult": 1.15, "sl_mult": 1.12, "lot_cap_mult": 0.60, "min_rvol_req": 1.15, "max_gu_limit": 2.5}
    elif fc in HIGH_BETA_VOLATILE_CODES or "半導体" in genre: return {"tier_class": "Tier2: 値嵩ハイベータ主力", "cost_rate": 0.0010, "tp_mult": 1.08, "sl_mult": 1.05, "lot_cap_mult": 0.85, "min_rvol_req": 0.90, "max_gu_limit": 2.8}
    elif fc in DEFENSIVE_LARGE_CODES or "電力" in genre or "金融" in genre or "商社" in genre or "資源" in genre: return {"tier_class": "Tier4: 大型インフラ・バリュー主力", "cost_rate": 0.0007, "tp_mult": 0.85, "sl_mult": 0.90, "lot_cap_mult": 1.00, "min_rvol_req": 0.80, "max_gu_limit": 2.2}
    return {"tier_class": "Tier1: 超大型・機関コア主力", "cost_rate": 0.0008, "tp_mult": 1.00, "sl_mult": 1.00, "lot_cap_mult": 1.00, "min_rvol_req": 0.85, "max_gu_limit": 3.0}

def is_jp_tier3_short_restricted(full_code: str, genre: str = "", combat_prof: dict = None) -> bool:
    fc = str(full_code).upper()
    if ".T" not in fc: return False
    prof = combat_prof or get_ticker_combat_profile(fc, genre)
    return ("Tier3" in str(prof.get("tier_class", ""))) or (fc in SMALL_MOMENTUM_SPEC_CODES)

def compute_ticker_macro_bias(full_code: str, genre: str, macro: dict) -> float:
    fc = str(full_code).upper()
    sox_d, nk_d, fx_d, sp_d, vix_d = [float(macro.get(k, {}).get("diff", 0.0)) for k in ("sox", "nk_fut", "usdjpy", "sp500", "vix")]
    bias = 0.0
    if "半導体" in genre or fc in {"8035.T", "6857.T", "6920.T", "6146.T", "NVDA", "TSM", "ARM", "AVGO", "AMD", "SMCI"}:
        bias += sox_d * 1.30 + fx_d * 0.45
    elif "金融" in genre or "銀行" in genre or fc in {"8306.T", "8316.T", "8411.T", "5838.T"}:
        bias += nk_d * 0.75 + fx_d * 0.60
    elif "防衛" in genre or "重工" in genre or "造船" in genre:
        bias += nk_d * 0.65 + fx_d * 0.55
    elif "商社" in genre or "資源" in genre:
        bias += nk_d * 0.70 + fx_d * 0.55
    elif "AI電力" in genre or "原発" in genre or "電線" in genre:
        bias += (sp_d * 0.55 + nk_d * 0.45) if ".T" in fc else (sp_d * 1.05 + sox_d * 0.35)
    elif "バイオ" in genre or "ヘルスケア" in genre:
        bias += (nk_d * 0.40) if ".T" in fc else (sp_d * 0.60)
    elif ".T" in fc:
        bias += nk_d * 0.85 + fx_d * 0.30
    else:
        bias += sp_d * 1.10 + sox_d * 0.50
    if vix_d >= 5.0 and (fc in SMALL_MOMENTUM_SPEC_CODES or "小型" in genre or "宇宙" in genre or "バイオ" in genre):
        bias -= (vix_d - 4.0) * 0.35
    return float(np.clip(bias, -4.0, 4.0))

def normalize_ohlcv_df(df_raw: pd.DataFrame, min_rows: int = 5, full_code: str = ""):
    if df_raw is None or not isinstance(df_raw, pd.DataFrame) or df_raw.empty: return None
    req_cols = [c for c in ("Close", "Open", "High", "Low", "Volume") if c in df_raw.columns]
    if len(req_cols) < 5: return None
    df = df_raw.dropna(subset=["Close", "Open", "High", "Low", "Volume"]).copy()
    if len(df) < min_rows: return None
    raw_idx = df.index
    fc_u = str(full_code or "").strip().upper()
    is_jp = fc_u.endswith(".T") if fc_u else True
    tz_t = JST if is_jp else (ZoneInfo("America/New_York") if ZoneInfo is not None else timezone(timedelta(hours=-5)))
    if isinstance(raw_idx, pd.DatetimeIndex):
        idx = raw_idx
        if idx.tz is not None and fc_u:
            idx = idx.tz_convert(tz_t).tz_localize(None)
    else:
        has_tz_str = False
        try:
            sample_vals = [str(x) for x in raw_idx[:10]]
            has_tz_str = any(bool(re.search(r"(Z|[+-]\d{2}:?\d{2})$", s.strip(), re.IGNORECASE)) for s in sample_vals)
        except Exception:
            has_tz_str = False
        idx = pd.to_datetime(raw_idx, utc=has_tz_str, errors="coerce")
    valid_mask = ~pd.isna(idx)
    df = df.loc[valid_mask]
    idx = idx[valid_mask]
    if len(df) < min_rows: return None
    if getattr(idx, "tz", None) is not None and fc_u:
        idx = idx.tz_convert(tz_t).tz_localize(None)
    df.index = idx
    df = df[~df.index.duplicated(keep="last")].sort_index()
    if len(df) < min_rows: return None
    if fc_u and len(df) >= 2:
        try:
            diffs_s = df.index.to_series().diff().dropna().dt.total_seconds()
            if not diffs_s.empty and float(diffs_s.median()) < 3600.0:
                mins = df.index.hour * 60 + df.index.minute
                if is_jp:
                    rth_mask = ((mins >= 540) & (mins <= 690)) | ((mins >= 750) & (mins <= 930))
                else:
                    rth_mask = (mins >= 570) & (mins <= 960)
                df_rth = df.loc[rth_mask]
                if len(df_rth) >= min_rows:
                    df = df_rth
                else:
                    return None
        except Exception:
            pass
    df["_trade_date"] = df.index.strftime("%Y-%m-%d"); df["_bar_hm"] = df.index.strftime("%H:%M")
    return df

# --- DB / Cache 互換エイリアス (storage_kv 一元化) ---
_DB_LOCK = storage_kv._DB_LOCK
_MEM_CACHE = storage_kv._MEM_CACHE
_MEM_HASH_CACHE = storage_kv._MEM_HASH_CACHE
_SB_WRITE_SEQ = storage_kv._SB_WRITE_SEQ
_PREFETCH_DONE = False
if "client_uuid" not in st.session_state: st.session_state["client_uuid"] = str(uuid.uuid4())

_SECRET_CACHE_LOCK = storage_kv._SECRET_CACHE_LOCK
_DECRYPT_CACHE = storage_kv._DECRYPT_CACHE
_MM_PRIV_KEY_CACHE = moomoo_client._MM_PRIV_KEY_CACHE

_PIN_LOCK = threading.RLock()
_PIN_FAIL_MAP = {}
_LOGIN_LOCK = threading.RLock()
_LOGIN_FAIL_MAP = {}

get_db_cursor = storage_kv.get_db_cursor
init_sqlite_db = storage_kv.init_sqlite_db
db_get = storage_kv.db_get
db_set = storage_kv.db_set

# 【フェーズ1】QuantG重み自動補正＆ALPHA FORGE毎朝TOP5ロック用キーを追加
CORE_PREFETCH_KEYS = (
    "mem",
    "sec",
    "llm",
    "smtp",
    "moomoo_cfg",
    "active_market_roster",
    "shared_ticker_intel",
    "dd_intel_index",
    "market_survival_logs",
    "last_discovery_audit",
    "dd_weights_evolution_v4",
    "dd_ledger_verify_index",
    "auto_factor_weights",
    "daily_top5_lock_index",
    "daily_top5_verify_stats",
)

DEFAULT_AUTO_FACTOR_WEIGHTS = {
    "core_vol": 1.0,
    "core_inst": 1.0,
    "core_mom": 1.0,
    "daily_1d": 1.0,
    "weekly_10y": 1.0,
    "updated_at": "",
    "sample_n": 0,
    "ic_map": {},
}

def load_auto_factor_weights() -> dict:
    raw = db_get("auto_factor_weights", None, deepcopy_result=True)
    if not isinstance(raw, dict):
        return dict(DEFAULT_AUTO_FACTOR_WEIGHTS)
    out = dict(DEFAULT_AUTO_FACTOR_WEIGHTS)
    for k in ("core_vol", "core_inst", "core_mom", "daily_1d", "weekly_10y"):
        try:
            v = float(raw.get(k, 1.0))
            if math.isfinite(v):
                out[k] = round(float(np.clip(v, 0.35, 1.45)), 3)
        except Exception:
            pass
    out["updated_at"] = str(raw.get("updated_at") or "")
    out["sample_n"] = int(raw.get("sample_n") or 0)
    if isinstance(raw.get("ic_map"), dict):
        out["ic_map"] = dict(raw["ic_map"])
    return out

def save_auto_factor_weights(payload: dict):
    if not isinstance(payload, dict):
        return
    clean = dict(DEFAULT_AUTO_FACTOR_WEIGHTS)
    for k in ("core_vol", "core_inst", "core_mom", "daily_1d", "weekly_10y"):
        try:
            v = float(payload.get(k, 1.0))
            clean[k] = round(float(np.clip(v, 0.35, 1.45)), 3) if math.isfinite(v) else 1.0
        except Exception:
            clean[k] = 1.0
    clean["updated_at"] = now_jst().strftime("%Y-%m-%d %H:%M:%S")
    clean["sample_n"] = int(payload.get("sample_n") or 0)
    clean["ic_map"] = dict(payload.get("ic_map") or {})
    db_set("auto_factor_weights", clean)

def db_prefetch_core_keys(force: bool = False):
    global _PREFETCH_DONE
    with _DB_LOCK:
        if _PREFETCH_DONE and not force:
            return
        _PREFETCH_DONE = True
        missing = [k for k in CORE_PREFETCH_KEYS if k not in _MEM_CACHE and k not in storage_kv.LOCAL_ONLY_KEYS]
    if not missing:
        return
    rows = storage_kv.supabase_rest_batch_get(missing)
    with _DB_LOCK:
        if isinstance(rows, list):
            for row in rows:
                rk = str(row.get("key") or "")
                if not rk or rk in storage_kv.LOCAL_ONLY_KEYS: continue
                rval = row.get("val")
                try:
                    parsed = json.loads(rval) if isinstance(rval, str) else rval
                except Exception as e_pj:
                    record_system_error("db_prefetch_core_keys:json", e_pj, rk)
                    continue
                _MEM_CACHE[rk] = copy.deepcopy(parsed)
                try:
                    s_str = rval if isinstance(rval, str) else json.dumps(parsed, ensure_ascii=False)
                    _MEM_HASH_CACHE[rk] = hashlib.md5(s_str.encode("utf-8")).hexdigest()
                    with get_db_cursor() as cur:
                        cur.execute("INSERT INTO kv_store (key, val, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET val=excluded.val, updated_at=CURRENT_TIMESTAMP;", (rk, s_str))
                except Exception:
                    pass
        still_missing = [k for k in missing if k not in _MEM_CACHE]
        if still_missing:
            try:
                placeholders = ",".join(["?"] * len(still_missing))
                with get_db_cursor() as cur:
                    cur.execute(f"SELECT key, val FROM kv_store WHERE key IN ({placeholders})", tuple(still_missing))
                    for rk, rval in cur.fetchall():
                        try:
                            parsed = json.loads(rval)
                            _MEM_CACHE[rk] = copy.deepcopy(parsed)
                            _MEM_HASH_CACHE[rk] = hashlib.md5(str(rval).encode("utf-8")).hexdigest()
                        except Exception:
                            pass
            except Exception:
                pass

db_prefetch_core_keys()

_derive_crypto_key = storage_kv.derive_crypto_key
encrypt_secret_str = storage_kv.encrypt_secret_str
decrypt_generic_secret = storage_kv.decrypt_generic_secret

def _is_valid_gemini_key(k: str) -> bool: return bool(k) and ((k.startswith("AQ.") and len(k) >= 40) or (k.startswith("AIza") and len(k) >= 35))

def decrypt_secret_str(c: str) -> str:
    clean_res = decrypt_generic_secret(c)
    return clean_res if _is_valid_gemini_key(clean_res) else ""

def clean_k(k: str) -> str: return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(k or "")).strip().strip("\"'"))

def sanitize_api_key(k: str) -> str:
    if not k: return ""
    norm = unicodedata.normalize("NFKC", str(k)).strip()
    m_aq = re.search(r"(AQ\.[0-9A-Za-z_\-\.]{40,70})", norm)
    if m_aq: return m_aq.group(1)
    m_aiza = re.search(r"(AIza[0-9A-Za-z_\-]{30,45})", norm)
    if m_aiza: return m_aiza.group(1)
    return re.sub(r"[^A-Za-z0-9_\-\.]", "", clean_k(norm))

def gen_code(em: str) -> str: return hmac.new(SECRET_KEY.encode(), em.strip().lower().encode(), hashlib.sha256).hexdigest()[:8].upper()
def gen_tok(em: str, act: str, day_offset: int = 0, tok_ver: int = 0) -> str: return hmac.new(SECRET_KEY.encode(), f"{em.strip().lower()}:{act}:{SECRET_KEY[:16]}:{int(tok_ver)}:{int(time.time() // 86400) + int(day_offset)}".encode(), hashlib.sha256).hexdigest()[:16]
def verify_tok(em: str, act: str, tok: str, valid_days: int = 7, tok_ver: int = 0) -> bool:
    if not em or not tok:
        return False
    tok_s = str(tok).strip()
    for d_off in range(int(valid_days)):
        if hmac.compare_digest(tok_s, gen_tok(em, act, day_offset=-d_off, tok_ver=tok_ver)):
            return True
    return False

PBKDF2_ROUNDS = 50000
def hash_pin(pin: str, user_salt: str = "") -> str: return hashlib.pbkdf2_hmac("sha256", pin.strip().encode(), (f"{SECRET_KEY}:{user_salt.strip().lower()}" if user_salt else SECRET_KEY).encode(), PBKDF2_ROUNDS).hex()[:24]
def _hash_pin_legacy(pin: str, user_salt: str = "") -> str: return hashlib.pbkdf2_hmac("sha256", pin.strip().encode(), (f"{SECRET_KEY}:{user_salt.strip().lower()}" if user_salt else SECRET_KEY).encode(), 10000).hex()[:16]
def verify_pin(stored: str, in_pin: str, em: str = "") -> bool: return bool(stored and in_pin) and any(hmac.compare_digest(stored, fn(in_pin, s)) for fn, s in [(hash_pin, em), (_hash_pin_legacy, em), (_hash_pin_legacy, "")])

def get_raw_header_fp() -> str:
    try:
        h = {str(k).lower(): str(v) for k, v in dict(getattr(st.context, "headers", {}) or {}).items()}
        raw = f"{h.get('user-agent','')}|{h.get('accept-language','')}|{h.get('sec-ch-ua-platform','')}"
    except Exception as e: record_system_error("get_raw_header_fp", e); raw = "default_env"
    return hashlib.sha256(raw.encode()).hexdigest()[:12].upper()

def get_client_fp() -> str:
    raw = get_raw_header_fp(); qf = st.query_params.get("dfp", "")
    if qf: st.session_state["client_dfp"] = qf
    dfp = st.session_state.get("client_dfp", "")
    return hashlib.sha256(f"{raw}|{dfp}".encode()).hexdigest()[:12].upper() if dfp else raw

def load_smtp(): return db_get("smtp", {"smtp_user": ADMIN_EMAIL, "smtp_pass": "", "smtp_server": "smtp.mail.yahoo.co.jp", "smtp_port": 465})
def save_smtp(user: str, pw: str, srv: str, port: int): db_set("smtp", {"smtp_user": user.strip(), "smtp_pass": pw.strip(), "smtp_server": srv.strip(), "smtp_port": int(port)}, sync_supabase=True)

def load_gemini_cfg() -> dict:
    raw = db_get("llm", {})
    if not isinstance(raw, dict): raw = {}
    mod = str(raw.get("gemini_model") or raw.get("models", {}).get("gemini", "gemini-3-flash-preview")).strip() or "gemini-3-flash-preview"
    dec_k = sanitize_api_key(decrypt_secret_str(raw.get("enc_gemini_key") or raw.get("enc_keys", {}).get("gemini", "")))
    if not _is_valid_gemini_key(dec_k):
        env_k = sanitize_api_key(_safe_get_env_or_secret("GEMINI_API_KEY"))
        dec_k = env_k if _is_valid_gemini_key(env_k) else ""
    return {"model": mod, "api_key": dec_k}

def save_llm_encrypted(model: str, api_key: str):
    clean_m = re.sub(r"[^A-Za-z0-9_\-\.]", "", str(model or "").strip()) or "gemini-3-flash-preview"
    clean_api_k = sanitize_api_key(api_key)
    db_set("llm", {"provider": "gemini", "gemini_model": clean_m, "enc_gemini_key": encrypt_secret_str(clean_api_k) if clean_api_k else ""}, sync_supabase=True)
    storage_kv.clear_decrypt_cache()
    st.session_state["last_working_gemini_model"] = ""
    st.session_state["last_working_gemini_auth"] = ""

# --- moomoo_client 互換エイリアス ---
_MM_DIAG_LOCK = moomoo_client._MM_DIAG_LOCK
_MM_DIAG_LOG = moomoo_client._MM_DIAG_LOG
_MM_CB_LOCK = moomoo_client._MM_CB_LOCK
_MM_CB_UNTIL = moomoo_client._MM_CB_UNTIL

_is_mm_ok_code = moomoo_client.is_mm_ok_code
_normalize_mm_cb_key = moomoo_client.normalize_mm_cb_key
_mm_cb_is_open = moomoo_client.mm_cb_is_open
_mm_cb_trip = moomoo_client.mm_cb_trip
_mm_cb_clear = moomoo_client.mm_cb_clear
record_moomoo_diag = moomoo_client.record_moomoo_diag
load_moomoo_cfg = moomoo_client.load_moomoo_cfg
save_moomoo_encrypted = moomoo_client.save_moomoo_encrypted
to_moomoo_symbol = moomoo_client.to_moomoo_symbol
from_moomoo_symbol = moomoo_client.from_moomoo_symbol
_normalize_moomoo_query = moomoo_client.normalize_moomoo_query
build_moomoo_signed_headers = moomoo_client.build_moomoo_signed_headers
_check_moomoo_payload_error = moomoo_client.check_moomoo_payload_error
moomoo_rest_get = moomoo_client.moomoo_rest_get
moomoo_rest_post = moomoo_client.moomoo_rest_post
test_moomoo_readonly_api = moomoo_client.test_moomoo_readonly_api
_parse_moomoo_ts_to_market_tz = moomoo_client.parse_moomoo_ts_to_market_tz
fetch_moomoo_quote_klines = moomoo_client.fetch_moomoo_quote_klines
fetch_moomoo_search_news = moomoo_client.fetch_moomoo_search_news
fetch_moomoo_market_earnings_map = moomoo_client.fetch_moomoo_market_earnings_days_map
fetch_moomoo_earnings_days = moomoo_client.fetch_moomoo_earnings_days
fetch_moomoo_snapshots_batch = moomoo_client.fetch_moomoo_snapshots_batch
fetch_moomoo_snapshot = moomoo_client.fetch_moomoo_snapshot
fetch_moomoo_capital_distribution = moomoo_client.fetch_moomoo_capital_distribution
fetch_moomoo_market_state = moomoo_client.fetch_moomoo_market_state
probe_moomoo_v1_capabilities = moomoo_client.probe_moomoo_v1_capabilities

def _app_moomoo_cache_clear_hook():
    for fn_name in (
        "_fetch_raw_market_bundle",
        "_fetch_pool_batch_core",
        "_fetch_one_with_df_cached",
        "_discover_challenger_tickers_core",
        "fetch_10y_macro_metrics",
        "fetch_2y_daily_metrics",
    ):
        fn_obj = globals().get(fn_name)
        if fn_obj is not None and hasattr(fn_obj, "clear"):
            try:
                fn_obj.clear()
            except Exception:
                pass
    try:
        bg_n_fn = globals().get("_get_bg_news_refresher")
        if callable(bg_n_fn):
            bg_n = bg_n_fn()
            with bg_n["lock"]:
                bg_n["items"] = None
                bg_n["updated_ts"] = 0.0
    except Exception:
        pass
    try:
        bg_m_fn = globals().get("_get_bg_market_refresher")
        if callable(bg_m_fn):
            bg_m = bg_m_fn()
            with bg_m["lock"]:
                bg_m["snapshot"] = None
                if "computed_pools" in bg_m:
                    bg_m["computed_pools"] = {}
    except Exception:
        pass
    try:
        bg_mac_fn = globals().get("_get_bg_macro_refresher")
        if callable(bg_mac_fn):
            bg_mac = bg_mac_fn()
            with bg_mac["lock"]:
                bg_mac["data"] = None
                bg_mac["updated_ts"] = 0.0
    except Exception:
        pass
    try:
        for k_pool in [k for k in list(st.session_state.keys()) if str(k).startswith("pool_v28_full_")]:
            del st.session_state[k_pool]
    except Exception:
        pass

moomoo_client.register_cache_clear_hook(_app_moomoo_cache_clear_hook)

def merge_5m_with_moomoo(df_yf, df_mm, full_code: str, snap_last_price: float = 0.0):
    is_jp = str(full_code or "").strip().upper().endswith(".T")
    open_fn = globals().get("_is_market_open_now")
    mkt_open = bool(open_fn(is_jp)) if callable(open_fn) else False
    return moomoo_client.merge_5m_with_moomoo(df_yf, df_mm, full_code, snap_last_price=snap_last_price, is_market_open=mkt_open)

def fetch_moomoo_screener_movers() -> list:
    raw_items = moomoo_client.fetch_moomoo_screener_movers(
        seed_items_for_fallback=tuple(EXTENDED_SEED_LIST),
        excluded_codes=tuple(sorted(DELISTED_OR_INVALID_CODES)),
    )
    out = []
    for it in (raw_items or []):
        if len(it) >= 6:
            fc, nm, genre, theme, src_lbl, mcap_val = it[:6]
            STOCK_METADATA_CACHE.setdefault(fc, {"name": nm, "genre": genre, "theme": theme})["market_cap"] = float(mcap_val or 0.0)
            out.append((fc, nm, genre, theme, src_lbl))
        elif len(it) >= 5:
            out.append(tuple(it[:5]))
    return out

def load_sec(deepcopy_result: bool = True): return db_get("sec", {"banned_fps": {}, "banned_emails": {}, "banned_pins": {}, "banned_names": [], "spoof_logs": [], "device_bio_map": {}}, deepcopy_result=deepcopy_result)
def load_mail_db(): return db_get("mail", {"logs": [], "messages": []}, deepcopy_result=True)

_PERSISTENT_MEMBER_SEEDS = ()

def load_mem(deepcopy_result: bool = True):
    db = db_get("mem", {}, deepcopy_result=deepcopy_result)
    if not isinstance(db, dict): db = {}
    if not deepcopy_result:
        return db
    changed = False
    ns = now_jst().strftime("%Y-%m-%d %H:%M")

    adm = ADMIN_EMAIL.strip().lower()
    if adm and adm not in db:
        db[adm] = {"name": "管理者", "email": adm, "status": "approved", "passcode": "", "pin_hash": "", "applied_at": ns, "approved_at": ns, "last_seen_ts": 0, "last_seen_str": "-", "fp": "-", "bio_enabled": False, "deep_dive_status": "approved", "deep_dive_allowed": True, "tok_ver": 0}
        changed = True
    elif adm and adm in db:
        if db[adm].get("pin_hash") == hash_pin("0000", adm) or bool(db[adm].get("passcode")):
            db[adm]["pin_hash"] = ""
            db[adm]["passcode"] = ""
            changed = True

    seed_records = list(_PERSISTENT_MEMBER_SEEDS)
    raw_extra_seeds = _safe_get_env_or_secret("SEED_MEMBERS_JSON")
    if raw_extra_seeds:
        try:
            parsed_extra = json.loads(raw_extra_seeds)
            if isinstance(parsed_extra, list):
                seed_records.extend([x for x in parsed_extra if isinstance(x, dict)])
        except Exception:
            pass

    for s_rec in seed_records:
        s_em = str(s_rec.get("email", "")).strip().lower()
        if not s_em or s_em == adm:
            continue
        if s_em not in db:
            dd_ok = bool(s_rec.get("dd_allowed", False))
            db[s_em] = {
                "name": str(s_rec.get("name") or "会員"),
                "email": s_em,
                "status": "approved",
                "passcode": gen_code(s_em),
                "pin_hash": str(s_rec.get("pin_hash") or ""),
                "applied_at": str(s_rec.get("applied_at") or ns),
                "approved_at": str(s_rec.get("approved_at") or ns),
                "last_seen_ts": 0,
                "last_seen_str": "-",
                "fp": "-",
                "bio_enabled": False,
                "deep_dive_status": "approved" if dd_ok else "none",
                "deep_dive_allowed": dd_ok,
                "tok_ver": 0,
            }
            changed = True

    if changed:
        db_set("mem", db, sync_supabase=True)
    return db

def _normalize_boost_keys(raw_boosts) -> list:
    valid_cores = {"core_vol", "core_inst", "core_mom"}
    if not isinstance(raw_boosts, (list, set, tuple)): return ["core_vol", "core_inst", "core_mom"]
    legacy_map = {"algo": "core_vol", "agi_q": "core_vol", "core_vol": "core_vol", "ms": "core_inst", "inst": "core_inst", "core_inst": "core_inst", "mom": "core_mom", "hft_front": "core_mom", "core_mom": "core_mom"}
    res = list(dict.fromkeys([legacy_map[k] for k in raw_boosts if k in legacy_map and legacy_map[k] in valid_cores]))
    return res if res else ["core_vol", "core_inst", "core_mom"]

def _user_store_key(prefix: str, em: str) -> str: return f"{prefix}_{hashlib.md5(em.strip().lower().encode()).hexdigest()[:16]}" if em else ""
def load_user_prefs(em: str) -> dict:
    if not em: return {}
    p = db_get(_user_store_key("user_prefs", em), {"investment_style": "⚡ デイトレード (前場・後場の波及を狙う)", "active_boosts": ["core_vol", "core_inst", "core_mom"], "total_capital": 1000000, "risk_tolerance_pct": 2.0, "survival_cut_pct": 75, "api_saver_mode": True}, deepcopy_result=True)
    if isinstance(p, dict):
        p["active_boosts"] = _normalize_boost_keys(p.get("active_boosts", ["core_vol", "core_inst", "core_mom"]))
        if "api_saver_mode" not in p:
            p["api_saver_mode"] = True
    return p
def save_user_prefs(em: str, p: dict):
    if em: db_set(_user_store_key("user_prefs", em), p)
def load_watchlist(em: str) -> dict:
    wl = db_get(_user_store_key("watchlist", em), {}, deepcopy_result=True) if em else {}
    return wl if isinstance(wl, dict) else {}
def save_watchlist(em: str, wl: dict):
    if em: db_set(_user_store_key("watchlist", em), wl)

def load_trade_journal(em: str) -> list:
    if not em: return []
    j = db_get(_user_store_key("trade_journal", em), [], deepcopy_result=True)
    return j if isinstance(j, list) else []

def save_trade_journal(em: str, entries: list):
    if em: db_set(_user_store_key("trade_journal", em), entries[:200])

def load_single_fwd_ledger(ledger_key: str) -> dict:
    lk = str(ledger_key or "").strip()
    if not lk:
        return {"signals": {}, "verified": {}, "algo_ver": ""}
    entry = db_get(f"fwd_ledger::{lk}", None, deepcopy_result=True)
    if isinstance(entry, dict) and ("verified" in entry or "signals" in entry):
        return entry
    legacy = db_get("daily_forward_ledger", {})
    if isinstance(legacy, dict):
        fb = legacy.get(lk)
        if isinstance(fb, dict):
            return copy.deepcopy(fb)
    return {"signals": {}, "verified": {}, "algo_ver": ""}

def save_single_fwd_ledger(ledger_key: str, entry: dict):
    lk = str(ledger_key or "").strip()
    if not lk or not isinstance(entry, dict):
        return
    db_set(f"fwd_ledger::{lk}", entry)

def load_shared_ticker_intel() -> dict:
    cur = st.session_state.get("shared_ticker_intel")
    if isinstance(cur, dict) and cur:
        return cur
    saved = db_get("shared_ticker_intel", {}, deepcopy_result=True)
    if not isinstance(saved, dict):
        saved = {}
    idx_list = db_get("dd_intel_index", [], deepcopy_result=False)
    if isinstance(idx_list, list):
        for fc_i in idx_list:
            fc_u = str(fc_i or "").strip().upper()
            if not fc_u:
                continue
            ent = db_get(f"dd_intel::{fc_u}", None, deepcopy_result=False)
            if isinstance(ent, dict) and ent:
                saved[fc_u] = ent
    if not saved:
        try:
            with get_db_cursor() as cur_sql:
                cur_sql.execute("SELECT key, val FROM kv_store WHERE key LIKE 'dd_intel::%'")
                for rk, rval in cur_sql.fetchall():
                    fc_u = str(rk).replace("dd_intel::", "", 1).strip().upper()
                    if fc_u:
                        parsed = json.loads(rval)
                        if isinstance(parsed, dict) and parsed:
                            saved[fc_u] = parsed
        except Exception:
            pass
    if not saved and _get_supabase_config()[0]:
        sb_rows = _supabase_rest_list_prefix("dd_intel::")
        for row in sb_rows:
            rk = str(row.get("key") or "")
            fc_u = rk.replace("dd_intel::", "", 1).strip().upper()
            if fc_u:
                rval = row.get("val")
                parsed = json.loads(rval) if isinstance(rval, str) else rval
                if isinstance(parsed, dict) and parsed:
                    saved[fc_u] = parsed
    st.session_state["shared_ticker_intel"] = saved
    return saved

def load_single_ticker_intel(fc: str) -> dict:
    fc_u = str(fc or "").strip().upper()
    if not fc_u:
        return {}
    entry = db_get(f"dd_intel::{fc_u}", None)
    if isinstance(entry, dict) and entry:
        return entry
    hub = load_shared_ticker_intel()
    fallback = hub.get(fc_u)
    return dict(fallback) if isinstance(fallback, dict) else {}

def save_single_ticker_intel(fc: str, entry: dict):
    fc_u = str(fc or "").strip().upper()
    if not fc_u or not isinstance(entry, dict):
        return
    db_set(f"dd_intel::{fc_u}", entry)
    try:
        storage_kv.upsert_intel_index(fc_u)
    except Exception:
        pass
    hub = st.session_state.get("shared_ticker_intel")
    if not isinstance(hub, dict):
        hub = {}
    hub[fc_u] = entry
    st.session_state["shared_ticker_intel"] = hub

def _compact_lab_full_for_shared(r: dict) -> dict:
    if not isinstance(r, dict):
        return {}
    comp = {}
    for k, v in r.items():
        if k == "forward_test" and isinstance(v, dict):
            comp[k] = {fk: fv for fk, fv in v.items() if fk != "history_rows"}
        elif k == "strat" and isinstance(v, dict):
            comp[k] = {sk: sv for sk, sv in v.items() if sk != "beginner_html"}
        else:
            comp[k] = v
    return comp

def sync_lab_intel_to_shared(r: dict, council_turns: list = None, rel_news_list: list = None, persist: bool = False):
    if not isinstance(r, dict) or not r.get("full_code"):
        return {}
    fc = str(r["full_code"]).strip().upper()
    intel_map = load_shared_ticker_intel()
    prev = intel_map.get(fc) if isinstance(intel_map.get(fc), dict) else {}
    now_s = now_jst().strftime("%Y-%m-%d %H:%M:%S")
    existing_dd_res = prev.get("dd_result") if isinstance(prev.get("dd_result"), dict) else None
    existing_dd_ts = str(prev.get("dd_updated_at") or "")
    entry = {
        "lab_full": _compact_lab_full_for_shared(r),
        "lab_council": list(council_turns) if isinstance(council_turns, list) else list(prev.get("lab_council") or []),
        "lab_related_news": list(rel_news_list) if isinstance(rel_news_list, list) else list(prev.get("lab_related_news") or []),
        "lab_updated_at": now_s,
        "dd_result": existing_dd_res,
        "dd_updated_at": existing_dd_ts,
    }
    intel_map[fc] = entry
    st.session_state["shared_ticker_intel"] = intel_map
    if persist:
        save_single_ticker_intel(fc, entry)
    return entry

def sync_dd_intel_from_session(fc: str):
    dd_latest = st.session_state.get("dd_latest_result")
    raw_target = fc
    if isinstance(dd_latest, dict) and dd_latest:
        raw_target = str(dd_latest.get("full_code") or dd_latest.get("code") or fc).strip()
    if not raw_target:
        return
    fc_u = str(raw_target).strip().upper()
    if re.match(r"^[0-9]{3}[0-9A-Z]$", fc_u):
        fc_u = f"{fc_u}.T"
    intel_map = load_shared_ticker_intel()
    prev = dict(intel_map.get(fc_u)) if isinstance(intel_map.get(fc_u), dict) else {}
    dd_in_hub = prev.get("dd_result")
    updated_dd = None
    if isinstance(dd_latest, dict) and dd_latest:
        updated_dd = dd_latest
    elif isinstance(dd_in_hub, dict) and dd_in_hub:
        updated_dd = dd_in_hub
    if updated_dd is not None:
        new_dd_ts = str(updated_dd.get("updated_at") or "").strip()
        if new_dd_ts and new_dd_ts == str(prev.get("dd_updated_at") or "").strip():
            return
        prev["dd_result"] = updated_dd
        prev["dd_updated_at"] = new_dd_ts or now_jst().strftime("%Y-%m-%d %H:%M:%S")
        save_single_ticker_intel(fc_u, prev)

def load_active_market_roster() -> list:
    roster = db_get("active_market_roster", None)
    changed = False
    valid_genres = set(DYNAMIC_GENRES)
    if not isinstance(roster, list) or len(roster) < 15:
        roster = [[c, n, g, t] for c, n, g, t in GLOBAL_MARKET_TICKERS if c not in DELISTED_OR_INVALID_CODES]
        changed = True
    else:
        filtered, seen_r = [], set()
        for it in roster:
            if len(it) >= 4 and it[0] not in DELISTED_OR_INVALID_CODES and it[0] not in seen_r:
                seen_r.add(it[0])
                fc_r, nm_r, g_r, t_r = str(it[0]), str(it[1]), str(it[2]), str(it[3])
                if g_r not in valid_genres:
                    seed_hit = EXTENDED_SEED_DICT.get(fc_r)
                    g_r = seed_hit["genre"] if seed_hit else _infer_genre_from_text(f"{nm_r} {t_r}", full_code=fc_r)
                    changed = True
                filtered.append([fc_r, nm_r, g_r, t_r])
        if len(filtered) != len(roster):
            changed = True
        roster = filtered

    seen_codes = {str(it[0]).strip().upper() for it in roster if len(it) >= 4}
    us_count = sum(1 for c in seen_codes if not c.endswith(".T"))
    if us_count < 8:
        us_priority_pool = [
            it for it in (GLOBAL_MARKET_TICKERS + EXTENDED_SEED_LIST)
            if not str(it[0]).endswith(".T") and it[0] not in DELISTED_OR_INVALID_CODES
        ]
        for c_u, n_u, g_u, t_u in us_priority_pool:
            if c_u not in seen_codes:
                roster.append([c_u, n_u, g_u, t_u])
                seen_codes.add(c_u)
                us_count += 1
                changed = True
                if us_count >= 10:
                    break

    if changed:
        db_set("active_market_roster", roster)
    for item in roster:
        if len(item) >= 4: STOCK_METADATA_CACHE[item[0]] = {"name": item[1], "genre": item[2], "theme": item[3]}
    return roster

DEFAULT_AGENTS = {
    "IGNIS": {"name": "IGNIS", "icon": "🔥", "role_type": "scalper", "role_title": "短期モメンタム・OR15分初動ブレイク執行", "good": "OR15分初動レンジ維持判定・5分足CLV資金フローと押し目高値更新ブレイク執行", "bad": "VWAP乖離+1.5%超や+2σ超の高値飛びつきは厳格に抑止"},
    "TECHNOS": {"name": "TECHNOS", "icon": "📐", "role_type": "data", "role_title": "3階層MTF・価格帯別出来高(LVN/HVN)・OB構造解析", "good": "週足10Y×日足2Y×5分足60Dの3階層MTF統合、価格帯別出来高(LVN/HVN)、PDH/PDL・機関オーダーブロック(OB)構造解析", "bad": "定量的根拠のない主観的推測は一切排除"},
    "SENTINEL": {"name": "SENTINEL", "icon": "👁️", "role_type": "cynic", "role_title": "悪材料・直上しこり壁(HVN)・VWAP+2σ過熱リスク監査", "good": "直上HVNしこり抵抗帯・VWAP+2σ過熱・ストップ高上限余地・上ヒゲ拒絶ベクトル・悪材料ヘッドラインの徹底警戒", "bad": "期待値過大評価への厳格なブレーキ監査"},
    "AEGIS": {"name": "AEGIS", "icon": "🛡️", "role_type": "risk", "role_title": "リークフリー検証・SQN・最大DD・ケリー資金管理", "good": "完全リークフリー検証(勝率/PF/SQN/最大DD)・動的ケリー基準・東証呼値丸め逆指値と+1.3R 35%分割利確管理", "bad": "検証未達(Grade-C)銘柄への無謀なエントリーを遮断"},
    "NEXUS": {"name": "NEXUS", "icon": "👑", "role_type": "leader", "role_title": "最終執行プラン・実戦適格ゲート裁定統括", "good": "5条件実戦適格ゲート・30分イントラデイRS先行度・投資スタイル別執行ルールの最終裁定統括", "bad": "一貫性のある冷徹な執行基準の維持"}
}

def load_quant_auditors() -> dict:
    return dict(DEFAULT_AGENTS)

def check_and_log_ban_spoof(em: str, nm: str, cfp: str, rhfp: str, p_h: str = "", act: str = "アクセス") -> tuple:
    em_c = em.strip().lower()
    if ADMIN_EMAIL and em_c == ADMIN_EMAIL.strip().lower(): return False, ""
    sec, db = load_sec(deepcopy_result=False), load_mem(deepcopy_result=False)
    bf, be, urec = sec.get("banned_fps", {}), sec.get("banned_emails", {}), db.get(em_c, {})
    has_client_entropy = bool(st.session_state.get("client_dfp") or st.query_params.get("dfp") or st.query_params.get("dtok") or st.session_state.get("client_dtok"))
    rs, tgt = [], ""
    if urec.get("status") == "banned" or em_c in be: rs.append("永久BAN対象メールアドレス一致"); tgt = em_c
    if has_client_entropy and cfp and cfp != "-" and cfp != rhfp and cfp in bf: rs.append(f"永久BAN環境ハッシュ(FP:{cfp})一致"); tgt = tgt or bf[cfp].get("email", "不明")
    if rhfp and rhfp != "-" and rhfp in bf and not rs:
        sec_w = load_sec(deepcopy_result=True)
        now = now_jst().strftime("%Y-%m-%d %H:%M:%S")
        logs = sec_w.get("spoof_logs", [])
        log = {"time": now, "action": f"ℹ️ 同一HTTPヘッダー参考記録({act})", "input_email": em_c or "未入力", "input_name": nm.strip() or urec.get("name", "不明"), "orig_banned_email": bf[rhfp].get("email", "不明"), "fp": cfp, "raw_hfp": rhfp, "reason": f"同一UA・言語ヘッダー(HFP:{rhfp})一致（ハードブロックなし）"}
        if not logs or logs[0].get("input_email") != log["input_email"] or logs[0].get("action") != log["action"] or (logs[0].get("time", "")[:16] != now[:16]):
            logs.insert(0, log); sec_w["spoof_logs"] = logs[:150]; db_set("sec", sec_w)
    if rs:
        sec_w = load_sec(deepcopy_result=True)
        now, r_str, is_sp = now_jst().strftime("%Y-%m-%d %H:%M:%S"), " / ".join(rs), bool(tgt and em_c and em_c != tgt)
        log = {"time": now, "action": f"🚨 なりすまし{act}検知（※HTTPヘッダー環境ハッシュ＆日次HMACトークン照合）" if is_sp else f"🚫 永久BAN遮断({act})", "input_email": em_c or "未入力", "input_name": nm.strip() or urec.get("name", "不明"), "orig_banned_email": tgt or em_c, "fp": cfp, "raw_hfp": rhfp, "reason": r_str}
        logs = sec_w.get("spoof_logs", [])
        if not logs or logs[0].get("input_email") != log["input_email"] or logs[0].get("action") != log["action"] or (logs[0].get("time", "")[:16] != now[:16]):
            logs.insert(0, log); sec_w["spoof_logs"] = logs[:150]
        if has_client_entropy and cfp and cfp != "-" and cfp != rhfp:
            sec_w.setdefault("banned_fps", {})[cfp] = {"email": tgt or em_c, "name": log["input_name"], "banned_at": now, "reason": r_str}
        if em_c: sec_w.setdefault("banned_emails", {})[em_c] = {"name": log["input_name"], "banned_at": now, "orig": tgt or em_c}
        db_set("sec", sec_w, sync_supabase=True)
        return True, r_str
    return False, ""

def send_mail(to_em: str, subj: str, body: str, cat: str = "自動通知") -> bool:
    to_c, now, route, c = to_em.strip().lower(), now_jst().strftime("%Y-%m-%d %H:%M:%S"), "アプリ内暗号化メールBOX", load_smtp()
    u, p, srv, port = c.get("smtp_user", "").strip(), c.get("smtp_pass", "").strip(), c.get("smtp_server", "").strip(), int(c.get("smtp_port", 465))
    if u and p:
        try:
            m = MIMEText(body, "plain", "utf-8"); m["Subject"], m["From"], m["To"] = subj, u, to_c; ctx = ssl.create_default_context()
            with (smtplib.SMTP_SSL(srv, port, context=ctx, timeout=2.5) if port == 465 else smtplib.SMTP(srv, port, timeout=2.5)) as s:
                if port != 465: s.starttls(context=ctx)
                s.login(u, p); s.send_message(m)
            route = "SMTP直送信＋暗号化BOX"
        except Exception as e: record_system_error("send_mail:smtp", e, f"To: {to_c}")
    mdb = load_mail_db()
    mdb.setdefault("logs", []).insert(0, {"id": hashlib.md5(f"{to_c}_{now}".encode()).hexdigest()[:8], "time": now, "to": to_c, "from": ADMIN_EMAIL, "subject": subj, "body": body, "category": cat, "route": route})
    mdb["logs"] = mdb["logs"][:120]; db_set("mail", mdb)
    return True

def build_gemini_url(model: str, key: str = "") -> str:
    clean_m = str(model or "").strip()
    if clean_m.startswith("models/"): clean_m = clean_m[7:]
    clean_m = re.sub(r"[^A-Za-z0-9_\-\.]", "", clean_m) or "gemini-3-flash-preview"
    return f"https://generativelanguage.googleapis.com/v1beta/models/{clean_m}:generateContent"

def _gemini_safety_settings() -> list: return [{"category": c, "threshold": "BLOCK_NONE"} for c in ["HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT"]]

def _gemini_headers(api_key: str = "", use_bearer: bool = False) -> dict:
    h, clean_k_val = {"Content-Type": "application/json", "User-Agent": "YamashishiLab/3.0"}, sanitize_api_key(api_key)
    if clean_k_val:
        if use_bearer: h["Authorization"] = f"Bearer {clean_k_val}"
        else: h["x-goog-api-key"] = clean_k_val
    return h

@st.cache_data(ttl=3600)
def fetch_available_gemini_models(api_key: str) -> list:
    clean_k_val = sanitize_api_key(api_key)
    if not clean_k_val: return []
    url = "https://generativelanguage.googleapis.com/v1beta/models"
    for use_bearer in ([False, True] if clean_k_val.startswith("AQ.") else [False]):
        try:
            raw_b = http_get_bytes(url, headers=_gemini_headers(clean_k_val, use_bearer=use_bearer), timeout=8.0)
            data = json.loads(raw_b.decode("utf-8"))
            avail = [m.get("name", "").replace("models/", "") for m in data.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", []) and not any(old in m.get("name", "") for old in ["gemini-1.", "gemini-2.0"]) and any(k in m.get("name", "") for k in ["flash", "pro"]) and not any(x in m.get("name", "") for x in ["image", "tts", "audio", "embedding", "vision", "deep-research"])]
            if avail:
                avail.sort(key=lambda n: (0 if ("gemini-3" in n and "flash" in n and "lite" not in n) else (1 if ("gemini-3" in n and "pro" in n) else (2 if "gemini-3" in n else (3 if n == "gemini-2.5-flash" else (4 if n == "gemini-2.5-pro" else 5)))), n))
                return avail
        except Exception: continue
    return []

def _build_fallback_chain(primary_model: str, api_key: str = "") -> list:
    chain = []
    last_m = ""
    try: last_m = str(st.session_state.get("last_working_gemini_model", "") or "").strip()
    except Exception: last_m = ""
    for cand in [last_m, str(primary_model or "").strip()] + GEMINI_MODELS:
        if cand and cand not in chain: chain.append(cand)
    return chain[:4]

def _get_ordered_auth_attempts(api_key: str) -> list:
    all_auths = [("x-goog-api-key", False, False), ("Authorization: Bearer", True, False), ("URL ?key=", False, True)] if api_key.startswith("AQ.") else [("x-goog-api-key", False, False), ("URL ?key=", False, True)]
    cached_auth = ""
    try: cached_auth = str(st.session_state.get("last_working_gemini_auth", "") or "").strip()
    except Exception: cached_auth = ""
    if cached_auth:
        hit = [a for a in all_auths if a[0] == cached_auth]
        if hit:
            return hit
    return all_auths

def _extract_gemini_response_text(resp_data: dict) -> str:
    cands = resp_data.get("candidates", [])
    if not cands or "content" not in cands[0]: return ""
    parts = cands[0]["content"].get("parts", [])
    non_thought = [p.get("text", "") for p in parts if "text" in p and not p.get("thought")]
    return "".join(non_thought) if non_thought else "".join([p.get("text", "") for p in parts if "text" in p])

def test_single_llm_api(mod: str, key: str) -> tuple:
    clean_api_k = sanitize_api_key(key)
    if not clean_api_k: return False, "Gemini APIキーが空です。キーを入力してからEnterを押してください。"
    if not _is_valid_gemini_key(clean_api_k): return False, f"APIキーの形式が正しくありません（入力値: {clean_api_k[:4]}...({len(clean_api_k)}文字)）。Google AI Studioのキー（AQ.〜 または AIza〜）を入力してください。"
    st.session_state["last_working_gemini_model"] = ""
    st.session_state["last_working_gemini_auth"] = ""
    avail_list = fetch_available_gemini_models(clean_api_k)
    candidates = []
    for c_m in ([str(mod or "").strip()] + avail_list + GEMINI_MODELS):
        if c_m and c_m not in candidates: candidates.append(c_m)
    candidates = candidates[:5]
    model_errors = []
    key_preview = f"{clean_api_k[:6]}...{clean_api_k[-4:]} ({len(clean_api_k)}文字)"
    auth_attempts = [("x-goog-api-key", False, False), ("Authorization: Bearer", True, False), ("URL ?key=", False, True)] if clean_api_k.startswith("AQ.") else [("x-goog-api-key", False, False), ("URL ?key=", False, True)]
    for idx, m_test in enumerate(candidates):
        base_url = build_gemini_url(m_test, clean_api_k)
        payload = {"contents": [{"role": "user", "parts": [{"text": "Respond with OK"}]}], "generationConfig": {"maxOutputTokens": 64}, "safetySettings": _gemini_safety_settings()}
        for auth_label, use_bearer, use_query_key in auth_attempts:
            try:
                target_u = f"{base_url}?key={urllib.parse.quote(clean_api_k)}" if use_query_key else base_url
                hdrs = _gemini_headers("") if use_query_key else _gemini_headers(clean_api_k, use_bearer=use_bearer)
                _, resp_b = http_post_json(target_u, payload, headers=hdrs, timeout=12.0)
                txt = _extract_gemini_response_text(json.loads(resp_b.decode("utf-8")))
                st.session_state["last_working_gemini_model"] = m_test
                st.session_state["last_working_gemini_auth"] = auth_label
                return True, f"接続成功 [認識キー: {key_preview}] (稼働モデル: {m_test}{' (※' + mod + 'から自動フォールバック)' if m_test != mod else ''}{' / 認証方式: ' + auth_label if (use_bearer or use_query_key) else ''})\n応答: {txt.strip()[:40]}"
            except HttpResponseError as he:
                clean_body = re.sub(r"\s+", " ", he.body)[:120] or he.reason
                model_errors.append(f"・{m_test} [{auth_label}]: HTTP {he.code} ({clean_body})")
                if he.code == 404: break
                if he.code in (400, 401, 403): time.sleep(0.05); continue
                break
            except Exception as e:
                model_errors.append(f"・{m_test} [{auth_label}]: 通信例外 ({str(e)})")
                if not use_query_key: time.sleep(0.05); continue
                break
        if idx < len(candidates) - 1: time.sleep(0.05)
    return False, f"全候補モデルの接続テストに失敗しました [送信キー: {key_preview}]:\n" + ("\n".join(model_errors) if model_errors else "詳細エラー情報なし")

def call_real_llm_api(sys_p: str, user_p: str, expect_json: bool = False, max_tokens: int = 2048, timeout: float = 25.0) -> tuple:
    cfg = load_gemini_cfg(); api_key, sel_mod = sanitize_api_key(cfg.get("api_key", "")), cfg.get("model", "gemini-3-flash-preview")
    if not api_key: return None, ""
    candidates = _build_fallback_chain(sel_mod, api_key)
    auth_attempts = _get_ordered_auth_attempts(api_key)

    def _build_payload_for_model(cand_m: str, allow_thinking: bool = True) -> dict:
        gen_cfg = {"temperature": 0.85, "maxOutputTokens": int(max_tokens)}
        if expect_json:
            gen_cfg["responseMimeType"] = "application/json"
        if allow_thinking and ("2.5" in str(cand_m)):
            t_budget = 1024 if int(max_tokens) >= 2560 else 512
            gen_cfg["thinkingConfig"] = {"thinkingBudget": t_budget}
            gen_cfg["maxOutputTokens"] = max(int(max_tokens), t_budget + (1536 if expect_json else 1024))
        return {
            "systemInstruction": {"parts": [{"text": sys_p}]},
            "contents": [{"role": "user", "parts": [{"text": user_p}]}],
            "generationConfig": gen_cfg,
            "safetySettings": _gemini_safety_settings(),
        }

    def _try_single_model(cand_m: str):
        base_url = build_gemini_url(cand_m, api_key)
        for auth_label, use_bearer, use_query_key in auth_attempts:
            target_u = f"{base_url}?key={urllib.parse.quote(api_key)}" if use_query_key else base_url
            hdrs = _gemini_headers("") if use_query_key else _gemini_headers(api_key, use_bearer=use_bearer)
            for allow_thk in ([True, False] if ("2.5" in str(cand_m)) else [False]):
                payload = _build_payload_for_model(cand_m, allow_thinking=allow_thk)
                try:
                    _, resp_b = http_post_json(target_u, payload, headers=hdrs, timeout=float(timeout))
                    resp_obj = json.loads(resp_b.decode("utf-8"))
                    out_txt = _extract_gemini_response_text(resp_obj)
                    if out_txt:
                        cands = resp_obj.get("candidates") or []
                        fin_reason = str(cands[0].get("finishReason", "")) if (cands and isinstance(cands[0], dict)) else ""
                        if fin_reason == "MAX_TOKENS" and (not expect_json):
                            out_txt = out_txt.rstrip() + "\n\n（※文字数上限のため一部省略されました）"
                        try:
                            st.session_state["last_working_gemini_model"] = cand_m
                            st.session_state["last_working_gemini_auth"] = auth_label
                        except Exception: pass
                        return out_txt, cand_m, 200
                    break
                except HttpResponseError as he:
                    record_system_error("call_real_llm_api:http", he, f"Model: {cand_m}, Auth: {auth_label}, Code: {he.code}")
                    if he.code == 400 and allow_thk:
                        continue
                    if he.code == 429:
                        return None, cand_m, 429
                    if he.code == 404:
                        return None, cand_m, 404
                    if he.code in (400, 401, 403):
                        time.sleep(0.05)
                        break
                    return None, cand_m, he.code
                except Exception as e:
                    record_system_error("call_real_llm_api", e, f"Model: {cand_m}, Auth: {auth_label}")
                    if not use_query_key:
                        time.sleep(0.05)
                        break
                    return None, cand_m, 500
        return None, cand_m, 403

    primary_m = candidates[0] if candidates else sel_mod
    txt1, used1, code1 = _try_single_model(primary_m)
    if txt1:
        return txt1, used1
    if code1 == 429:
        lite_fb = next((m for m in ("gemini-3.1-flash-lite-preview", "gemini-2.5-flash") if m != primary_m), "")
        if lite_fb:
            txt_fb, used_fb, _ = _try_single_model(lite_fb)
            if txt_fb:
                return txt_fb, used_fb
        return None, ""
    for cand in candidates[1:3]:
        txt_n, used_n, code_n = _try_single_model(cand)
        if txt_n:
            return txt_n, used_n
        if code_n == 429:
            break
    return None, ""

def inject_css():
    font_links = '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cinzel:wght@600;800&family=Plus+Jakarta+Sans:wght@400;600;800&family=JetBrains+Mono:wght@500;700;800&display=swap" media="print" onload="this.media=\'all\'">'
    css = """
html,body,[class*="css"]{font-family:'Plus Jakarta Sans',sans-serif;font-size:14px;background-color:#070b14;color:#e2e8f0;}
[data-stale="true"] { opacity: 0.72 !important; transition: opacity 0.15s ease !important; filter: none !important; }
.stApp, [data-testid="stAppViewContainer"], section.main, [data-testid="stVerticalBlock"] { opacity: 1 !important; transition: none !important; filter: none !important; }
[data-testid="stStatusWidget"]{opacity:0!important;pointer-events:none!important;}
.block-container{padding-top:2.85rem!important;}
div[data-baseweb="popover"],div[data-baseweb="menu"],div[role="listbox"],ul[role="listbox"]{z-index:2147483647!important;pointer-events:auto!important;}
header[data-testid="stHeader"]{background:transparent!important;pointer-events:none!important;height:3.2rem!important;z-index:999980!important;}
header[data-testid="stHeader"] [data-testid="stToolbar"],header[data-testid="stHeader"] [data-testid="stActionButtons"]{display:none!important;}
section[data-testid="stSidebar"]{position:fixed!important;top:0!important;left:0!important;height:100vh!important;z-index:999995!important;width:330px!important;max-width:88vw!important;min-width:320px!important;background:rgba(7,11,20,0.98)!important;backdrop-filter:blur(8px)!important;border-right:1px solid rgba(56,189,248,0.35)!important;visibility:visible!important;transition:transform 0.24s cubic-bezier(0.4,0,0.2,1)!important;}
section[data-testid="stSidebar"]:not([aria-expanded="true"]){transform:translateX(-120%)!important;pointer-events:none!important;}
section[data-testid="stSidebar"][aria-expanded="true"]{transform:translateX(0)!important;pointer-events:auto!important;}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"]{pointer-events:auto!important;}
[data-testid="collapsedControl"],[data-testid="stSidebarCollapsedControl"],[data-testid="stSidebarCollapseButton"],header button[kind="headerNoPadding"],section[data-testid="stSidebar"] button[aria-label*="Close"],section[data-testid="stSidebar"] button[aria-label*="閉じる"],section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"]{display:none!important;opacity:0!important;position:absolute!important;width:0!important;height:0!important;overflow:hidden!important;pointer-events:none!important;z-index:-1!important;}
section[data-testid="stSidebar"]+div,section.main,.stApp>header+div>div{margin-left:0!important;width:100%!important;max-width:100%!important;}
.sidebar-section-card{background:rgba(15,23,42,0.72);border:1px solid rgba(56,189,248,0.22);border-radius:10px;padding:10px 12px;margin-bottom:12px;}
.sidebar-header-badge{font-family:'JetBrains Mono',monospace;font-size:10px;font-weight:800;color:#38bdf8;letter-spacing:1px;margin-bottom:6px;display:flex;align-items:center;gap:5px;}
.stButton > button, .stFormSubmitButton > button{min-height:30px!important;padding:3px 10px!important;font-size:11.5px!important;font-weight:700!important;border-radius:7px!important;transition:transform 0.12s ease, border-color 0.12s ease, background-color 0.12s ease, box-shadow 0.12s ease!important;-webkit-tap-highlight-color:transparent!important;}
.stButton > button:active, .stFormSubmitButton > button:active{transform:scale(0.97)!important;}
.fixed-top-nav-bar,div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] div.top-nav-marker){position:fixed!important;top:8px!important;left:50%!important;transform:translateX(-50%)!important;z-index:999980!important;width:min(168px,calc(100vw - 8.5rem))!important;background:transparent!important;border:none!important;margin:0!important;padding:0!important;pointer-events:auto!important;}
div[data-testid="stElementContainer"]:has(div.top-nav-marker),div.element-container:has(div.top-nav-marker){display:none!important;height:0!important;margin:0!important;padding:0!important;border:none!important;}
.fixed-top-nav-bar div[data-testid="stHorizontalBlock"]{background:transparent!important;border:none!important;width:100%!important;display:flex!important;justify-content:center!important;}
.fixed-top-nav-bar button,div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] div.top-nav-marker) button{width:100%!important;height:28px!important;min-height:28px!important;max-height:28px!important;padding:0 12px!important;background:rgba(11,15,25,0.92)!important;color:#7dd3fc!important;border:1.5px solid rgba(56,189,248,0.55)!important;border-radius:8px!important;box-shadow:0 4px 14px rgba(0,0,0,0.65),0 0 10px rgba(56,189,248,0.2)!important;font-family:'JetBrains Mono',monospace!important;font-size:11px!important;font-weight:800!important;letter-spacing:0.6px!important;cursor:pointer!important;transition:all 0.12s ease!important;}
.fixed-top-nav-bar button:hover{background:rgba(15,23,42,0.98)!important;border-color:#38bdf8!important;color:#ffffff!important;box-shadow:0 4px 16px rgba(56,189,248,0.35)!important;}
.fixed-top-nav-bar button:active{background:rgba(56,189,248,0.22)!important;border-color:#fde047!important;color:#fde047!important;transform:scale(0.96)!important;}
div[data-testid="stElementContainer"]:has(div.top-breaking-news-marker),div.element-container:has(div.top-breaking-news-marker){display:none!important;height:0!important;margin:0!important;padding:0!important;}
div[data-testid="stElementContainer"]:has(div.top-breaking-news-marker) + div[data-testid="stElementContainer"],
div.element-container:has(div.top-breaking-news-marker) + div.element-container{
    margin-top:-10px!important;
}
div[data-testid="stElementContainer"]:has(div.top-breaking-news-marker) + div[data-testid="stElementContainer"] button,
div.element-container:has(div.top-breaking-news-marker) + div.element-container button{
    width:100%!important;
    background:linear-gradient(90deg,rgba(127,29,29,0.95) 0%,rgba(185,28,28,0.95) 55%,rgba(127,29,29,0.95) 100%)!important;
    color:#ffffff!important;
    font-weight:800!important;
    font-size:11px!important;
    border:1px solid rgba(252,165,165,0.75)!important;
    border-left:4px solid #fde047!important;
    border-radius:7px!important;
    padding:4px 10px!important;
    min-height:30px!important;
    height:30px!important;
    margin-top:0px!important;
    margin-bottom:4px!important;
    box-shadow:0 3px 12px rgba(220,38,38,0.35)!important;
    text-align:left!important;
    justify-content:flex-start!important;
    overflow:hidden!important;
    white-space:nowrap!important;
    text-overflow:ellipsis!important;
}
div[data-testid="stElementContainer"]:has(div.top-breaking-news-marker) + div[data-testid="stElementContainer"] button:hover,
div.element-container:has(div.top-breaking-news-marker) + div.element-container button:hover{
    border-color:#ffffff!important;
    filter:brightness(1.1)!important;
}
div[data-testid="stElementContainer"]:has(div.news-banner-btn-marker),div.element-container:has(div.news-banner-btn-marker){display:none!important;height:0!important;margin:0!important;padding:0!important;}
div[data-testid="stElementContainer"]:has(div.news-banner-btn-marker) + div[data-testid="stElementContainer"] button,
div.element-container:has(div.news-banner-btn-marker) + div.element-container button{
    background:linear-gradient(90deg,rgba(127,29,29,0.88) 0%,rgba(153,27,27,0.88) 100%)!important;
    color:#fef2f2!important;
    font-weight:700!important;
    font-size:10.5px!important;
    border:1px solid rgba(248,113,113,0.55)!important;
    border-left:3px solid #ef4444!important;
    border-radius:6px!important;
    padding:2px 8px!important;
    min-height:25px!important;
    height:25px!important;
    margin-bottom:2px!important;
    box-shadow:0 2px 8px rgba(0,0,0,0.35)!important;
    text-align:left!important;
    justify-content:flex-start!important;
}
div[data-testid="stElementContainer"]:has(div.news-banner-btn-marker) + div[data-testid="stElementContainer"] button:hover,
div.element-container:has(div.news-banner-btn-marker) + div.element-container button:hover{
    filter:brightness(1.12)!important;
    border-color:#fca5a5!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker),div.element-container:has(div.card-action-dock-marker){display:none!important;height:0!important;margin:0!important;padding:0!important;}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker) + div[data-testid="stHorizontalBlock"]{
    display:grid!important;
    grid-template-columns:repeat(4,1fr)!important;
    gap:4px!important;
    margin-top:2px!important;
    margin-bottom:8px!important;
    background:rgba(7,11,20,0.85)!important;
    border:1px solid rgba(56,189,248,0.22)!important;
    border-radius:8px!important;
    padding:4px!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker) + div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{
    width:100%!important;
    min-width:0!important;
    flex:unset!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker) + div[data-testid="stHorizontalBlock"] [data-testid="stVerticalBlock"]{
    gap:0!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker) + div[data-testid="stHorizontalBlock"] button{
    height:26px!important;
    min-height:26px!important;
    max-height:26px!important;
    padding:0 4px!important;
    font-family:'Plus Jakarta Sans','JetBrains Mono',sans-serif!important;
    font-size:10.2px!important;
    font-weight:800!important;
    letter-spacing:0.1px!important;
    border-radius:6px!important;
    background:linear-gradient(180deg,rgba(15,23,42,0.95) 0%,rgba(2,6,23,0.98) 100%)!important;
    color:#e2e8f0!important;
    border:1px solid rgba(56,189,248,0.32)!important;
    box-shadow:0 1px 4px rgba(0,0,0,0.45),inset 0 1px 0 rgba(255,255,255,0.05)!important;
    white-space:nowrap!important;
    overflow:hidden!important;
    text-overflow:ellipsis!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker) + div[data-testid="stHorizontalBlock"] button:hover{
    background:linear-gradient(180deg,rgba(30,41,59,0.95) 0%,rgba(15,23,42,0.98) 100%)!important;
    border-color:#38bdf8!important;
    color:#ffffff!important;
    box-shadow:0 0 8px rgba(56,189,248,0.28)!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker) + div[data-testid="stHorizontalBlock"] button[kind="primary"]{
    background:linear-gradient(135deg,rgba(14,116,144,0.48) 0%,rgba(30,58,138,0.58) 100%)!important;
    border:1px solid rgba(56,189,248,0.75)!important;
    color:#7dd3fc!important;
    box-shadow:0 0 10px rgba(56,189,248,0.22)!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-marker) + div[data-testid="stHorizontalBlock"] button[kind="primary"]:hover{
    background:linear-gradient(135deg,rgba(14,116,144,0.72) 0%,rgba(30,58,138,0.82) 100%)!important;
    border-color:#38bdf8!important;
    color:#ffffff!important;
    box-shadow:0 0 12px rgba(56,189,248,0.4)!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-short) + div[data-testid="stHorizontalBlock"] button[kind="primary"]{
    background:linear-gradient(135deg,rgba(159,18,57,0.48) 0%,rgba(136,19,55,0.58) 100%)!important;
    border:1px solid rgba(251,113,133,0.75)!important;
    color:#fecdd3!important;
    box-shadow:0 0 10px rgba(244,63,94,0.22)!important;
}
div[data-testid="stElementContainer"]:has(div.card-action-dock-short) + div[data-testid="stHorizontalBlock"] button[kind="primary"]:hover{
    background:linear-gradient(135deg,rgba(190,18,60,0.72) 0%,rgba(159,18,57,0.82) 100%)!important;
    border-color:#fb7185!important;
    color:#ffffff!important;
    box-shadow:0 0 12px rgba(244,63,94,0.4)!important;
}
div[data-testid="stPills"] > div, div[data-testid="stPills"] [role="radiogroup"], div[data-testid="stRadio"] [role="radiogroup"]{
    display:flex!important;
    flex-wrap:nowrap!important;
    overflow-x:auto!important;
    overflow-y:hidden!important;
    -webkit-overflow-scrolling:touch!important;
    scrollbar-width:none!important;
    gap:5px!important;
    padding-bottom:3px!important;
}
div[data-testid="stPills"] > div::-webkit-scrollbar, div[data-testid="stPills"] [role="radiogroup"]::-webkit-scrollbar, div[data-testid="stRadio"] [role="radiogroup"]::-webkit-scrollbar{
    display:none!important;
}
div[data-testid="stPills"] button, div[data-testid="stRadio"] label{
    flex-shrink:0!important;
    white-space:nowrap!important;
    font-size:11px!important;
    padding:4px 9px!important;
    min-height:28px!important;
}
.cross-filter-count{font-family:'JetBrains Mono',monospace;font-size:10.5px;color:#7dd3fc;font-weight:700;margin:0 0 6px 2px;}
.tab-guide-banner{background:rgba(14,165,233,0.12);border:1px solid rgba(56,189,248,0.34);border-left:3px solid #38bdf8;border-radius:7px;padding:6px 10px;margin:4px 0 8px 0;font-size:11px;color:#e0f2fe;line-height:1.55;}
.brand-luxury{font-family:'Cinzel',serif!important;font-size:clamp(16px,4.2vw,23px)!important;font-weight:800!important;letter-spacing:clamp(1px,0.5vw,3px)!important;background:linear-gradient(90deg,#f8fafc 0%,#38bdf8 50%,#a855f7 100%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;line-height:1.25;white-space:nowrap!important;display:block;width:100%;}
.glass-header{background:radial-gradient(circle at top right,rgba(168,85,247,0.14),transparent 60%),linear-gradient(145deg,#0f172a 0%,#070b14 100%);border:1px solid rgba(148,163,184,0.2);border-radius:12px;padding:8px 13px;margin-bottom:2px;box-shadow:0 8px 24px rgba(0,0,0,0.5);}
.lab-thin-ribbon{display:flex!important;flex-wrap:nowrap!important;align-items:center!important;overflow-x:auto!important;-webkit-overflow-scrolling:touch!important;scrollbar-width:none!important;gap:6px!important;padding:2px 2px!important;margin-bottom:6px!important;white-space:nowrap!important;}
.lab-thin-ribbon::-webkit-scrollbar{display:none!important;}
.lab-ribbon-chip{display:inline-flex;align-items:center;gap:4px;background:rgba(15,23,42,0.88);border:1px solid rgba(148,163,184,0.2);border-radius:6px;padding:3px 8px;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;font-size:10.5px;flex-shrink:0;}
.rank-card,.search-result-card{background:linear-gradient(180deg,#0f172a 0%,#070b14 100%)!important;color:#f8fafc!important;border-radius:12px;padding:10px 12px;margin-top:6px;margin-bottom:3px;box-shadow:0 8px 22px rgba(0,0,0,0.55);border:1px solid rgba(148,163,184,0.22);border-left:4px solid #10b981;font-variant-numeric:tabular-nums;}
.rank-card.card-short{border-left-color:#f43f5e;}
.rank-card.card-dd-fused{border-left-color:#f97316;box-shadow:0 8px 24px rgba(0,0,0,0.58),inset 0 1px 0 rgba(249,115,22,0.22);}
.search-result-card{border-left-color:#f59e0b;}
.card-top-meta{display:flex;align-items:center;justify-content:space-between;gap:4px;flex-wrap:wrap;margin-bottom:4px;}
.card-hero-row{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;}
.card-kpi-right{text-align:right;flex-shrink:0;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;background:rgba(2,6,23,0.72);border:1px solid rgba(148,163,184,0.2);border-radius:8px;padding:4px 7px;}
.prob-badge{font-family:'JetBrains Mono',monospace;font-size:clamp(13px,3.5vw,15px);font-weight:800;color:#38bdf8!important;}
.expect-badge{font-family:'JetBrains Mono',monospace;font-size:clamp(15.5px,4vw,18.5px);font-weight:900;color:#fde047!important;line-height:1.1;}
.card-expect-bar-bg{width:100%;height:4px;background:rgba(15,23,42,0.95);border-radius:3px;overflow:hidden;margin-top:5px;border:1px solid rgba(148,163,184,0.16);}
.card-expect-bar-fill{height:100%;border-radius:3px;}
.card-mtf-strip{display:flex;align-items:center;justify-content:space-between;gap:4px;background:rgba(15,23,42,0.76);border:1px solid rgba(56,189,248,0.18);border-radius:6px;padding:3px 7px;margin-top:5px;font-family:'JetBrains Mono',monospace;font-size:9.8px;color:#cbd5e1;overflow-x:auto;scrollbar-width:none;white-space:nowrap;}
.card-mtf-strip::-webkit-scrollbar{display:none;}
.card-action-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;background:rgba(2,6,23,0.85);border:1px solid rgba(148,163,184,0.18);border-radius:8px;padding:5px;margin-top:5px;text-align:center;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;}
@media (max-width:640px){.card-action-grid{grid-template-columns:repeat(2,1fr);}}
.card-action-cell{padding:2px 4px;background:rgba(15,23,42,0.52);border-radius:5px;}
.card-action-lbl{font-size:9px;color:#94a3b8;font-family:'Plus Jakarta Sans',sans-serif;font-weight:700;}
.card-action-val{font-size:11.5px;font-weight:800;margin-top:1px;}
.card-rr-track-wrap{margin-top:5px;background:rgba(2,6,23,0.75);border:1px solid rgba(148,163,184,0.16);border-radius:6px;padding:3px 7px;font-family:'JetBrains Mono',monospace;font-size:9px;}
.card-rr-bar{position:relative;width:100%;height:5px;background:linear-gradient(90deg,rgba(239,68,68,0.45) 0%,rgba(56,189,248,0.45) 45%,rgba(250,204,21,0.5) 72%,rgba(16,185,129,0.55) 100%);border-radius:3px;margin:2px 0;}
.card-rr-pin{position:absolute;top:-2.5px;width:3px;height:10px;border-radius:2px;transform:translateX(-50%);}
.card-perf-strip{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:4px;background:rgba(15,23,42,0.82);border:1px solid rgba(56,189,248,0.22);border-radius:6px;padding:4px 8px;margin-top:5px;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;font-size:10.2px;color:#cbd5e1;}
.winrate-bar{display:grid;grid-template-columns:repeat(auto-fit,minmax(65px,1fr));gap:6px;background:rgba(15,23,42,0.88)!important;border:1px solid rgba(148,163,184,0.18);border-radius:8px;padding:7px 6px;margin-top:6px!important;text-align:center;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;}
.trade-plan-box{display:grid;grid-template-columns:repeat(auto-fit,minmax(85px,1fr));gap:6px;margin-top:6px!important;background:rgba(2,6,23,0.78)!important;padding:7px 6px;border-radius:8px;border:1px solid rgba(148,163,184,0.18);text-align:center;font-family:'JetBrains Mono',monospace;font-variant-numeric:tabular-nums;}
.order-ticket-box{background:linear-gradient(135deg,#0f172a 0%,#082f49 100%);border:1.5px solid #38bdf8;border-radius:10px;padding:10px 12px;margin-bottom:10px;box-shadow:0 4px 16px rgba(56,189,248,0.18);font-variant-numeric:tabular-nums;}
.order-ticket-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:6px;margin-top:6px;}
.order-ticket-cell{background:rgba(2,6,23,0.82);border:1px solid rgba(148,163,184,0.22);border-radius:6px;padding:6px 8px;font-family:'JetBrains Mono',monospace;}
.admin-table-container{width:100%;overflow-x:auto;background:#0b0f19;border:1px solid rgba(56,189,248,0.25);border-radius:10px;margin-top:10px;}
.admin-table{width:100%;border-collapse:collapse;font-size:11.5px;text-align:left;color:#e2e8f0;}
.admin-table th{background:#1e293b;color:#38bdf8;padding:8px 10px;border-bottom:1px solid rgba(56,189,248,0.3);font-weight:700;white-space:nowrap;}
.admin-table td{padding:8px 10px;border-bottom:1px solid rgba(148,163,184,0.1);white-space:nowrap;}
.admin-table tr:hover{background:rgba(56,189,248,0.05);}
.ai-council-box{background:#080c16;border:1px solid rgba(56,189,248,0.35);border-radius:10px;padding:12px;margin-top:10px;}
.ai-engine-status-pill{background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.4);color:#6ee7b7;font-size:10.5px;font-weight:700;padding:4px 10px;border-radius:6px;margin-bottom:8px;display:block;}
.council-scroll-window{max-height:440px!important;height:400px!important;overflow-y:auto!important;overflow-x:hidden!important;padding-right:8px;padding-top:4px;display:flex;flex-direction:column;gap:6px;scroll-behavior:smooth;will-change:scroll-position;}
.council-scroll-window::-webkit-scrollbar{width:6px;}
.council-scroll-window::-webkit-scrollbar-track{background:rgba(15,23,42,0.6);border-radius:4px;}
.council-scroll-window::-webkit-scrollbar-thumb{background:#38bdf8;border-radius:4px;}
.chat-bubble-ai,.chat-bubble-user,.chat-bubble-agree,.chat-bubble-doubt,.chat-bubble-rage{padding:9px 12px;border-radius:8px;margin-bottom:4px;font-size:12px;line-height:1.5;word-break:break-word;}
.chat-bubble-ai{background:rgba(15,23,42,0.9);border-left:3px solid #38bdf8;}
.chat-bubble-agree{background:rgba(6,78,59,0.68);border-left:3px solid #10b981;}
.chat-bubble-doubt{background:rgba(120,53,15,0.68);border-left:3px solid #f59e0b;}
.chat-bubble-rage{background:rgba(127,29,29,0.68);border-left:3px solid #ef4444;}
.chat-bubble-user{background:rgba(56,189,248,0.24);border-left:4px solid #38bdf8;border-right:2px solid rgba(56,189,248,0.4);text-align:left;padding:10px 14px;margin-bottom:6px;border-radius:8px;box-shadow:0 4px 14px rgba(0,0,0,0.4);scroll-margin-top:6px!important;}
.round-divider{font-size:11px;font-weight:800;color:#94a3b8;text-align:center;margin:6px 0;letter-spacing:1px;}
.beginner-action-box{background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.4);border-radius:10px;padding:12px 14px;font-size:12px;line-height:1.7;color:#d1fae5;}
.combat-guide-box{background:rgba(56,189,248,0.08);border:1px solid rgba(56,189,248,0.26);padding:7px 10px;border-radius:6px;margin-top:6px;font-size:10.8px;color:#bae6fd;line-height:1.55;}
.macro10y-box{background:rgba(168,85,247,0.10);border:1px solid rgba(168,85,247,0.32);padding:7px 10px;border-radius:6px;margin-top:6px;font-size:10.8px;color:#e9d5ff;line-height:1.55;}
.daily2y-box{background:rgba(14,165,233,0.10);border:1px solid rgba(14,165,233,0.34);padding:7px 10px;border-radius:6px;margin-top:6px;font-size:10.8px;color:#bae6fd;line-height:1.55;}
.forward-verify-bar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:4px;background:linear-gradient(90deg,rgba(16,185,129,0.14),rgba(56,189,248,0.14));border:1px solid rgba(56,189,248,0.35);padding:6px 10px;border-radius:6px;margin-top:6px;font-size:11px;color:#e2e8f0;font-variant-numeric:tabular-nums;}
.quant-detail-drawer{margin-top:5px;background:rgba(2,6,23,0.72);border:1px solid rgba(148,163,184,0.18);border-radius:7px;padding:5px 9px;font-size:11px;cursor:pointer;}
.quant-detail-drawer summary{font-weight:800;color:#7dd3fc;outline:none;}
.pill-badge{font-size:clamp(9px,2.3vw,10px);padding:1.5px 5px;border-radius:5px;border:1px solid rgba(148,163,184,0.28);margin-right:3px;display:inline-block;white-space:nowrap!important;font-family:'JetBrains Mono',monospace;}
.ipo-status-pill{display:inline-block!important;max-width:100%!important;box-sizing:border-box!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important;font-size:clamp(9.5px,2.7vw,11px)!important;padding:2px 7px!important;border-radius:5px!important;vertical-align:middle!important;}
.quantum-badge{font-size:clamp(9.5px,2.4vw,10.5px);padding:2px 6px;border-radius:5px;background:rgba(168,85,247,0.15);border:1px solid rgba(168,85,247,0.4);color:#c084fc;margin-right:3px;display:inline-block;white-space:nowrap!important;font-family:'JetBrains Mono',monospace;}
.inst-badge{font-size:clamp(9.5px,2.4vw,10.5px);padding:2px 6px;border-radius:5px;background:rgba(56,189,248,0.15);border:1px solid rgba(56,189,248,0.4);color:#38bdf8;margin-right:3px;display:inline-block;white-space:nowrap!important;font-family:'JetBrains Mono',monospace;}
.compact-bar-label{font-family:'JetBrains Mono',monospace;font-size:10px;font-weight:800;color:#38bdf8;letter-spacing:0.6px;margin:4px 0 4px 2px;}
.ipo-link-btn{display:inline-block;padding:5px 12px;background:rgba(245,158,11,0.2);border:1px solid #f59e0b;border-radius:6px;color:#fde047;text-decoration:none;font-size:11.5px;font-weight:700;margin-right:6px;margin-top:4px;}
.consensus-banner{background:#0f172a;border:1px solid rgba(250,204,21,0.4);border-radius:10px;padding:12px;margin-top:10px;}
.disclaimer-banner{background:rgba(15,23,42,0.65);border:1px solid rgba(148,163,184,0.15);border-radius:8px;padding:10px 14px;margin-top:25px;margin-bottom:15px;font-size:11px;line-height:1.6;color:#94a3b8;}
.svg-chart-wrap{background:#020617;border:1px solid rgba(56,189,248,0.32);border-radius:10px;padding:8px 10px;margin-top:8px;margin-bottom:8px;overflow-x:auto;}
.manual-card{background:#0f172a;border:1px solid rgba(56,189,248,0.28);border-left:4px solid #38bdf8;border-radius:10px;padding:12px 14px;margin-bottom:10px;}
/* ヘッダー（YAMASHISHI LAB ＋ 実践マニュアルPDF 横並び＆スタイリッシュボタン） */
div[data-testid="stElementContainer"]:has(div.lab-hdr-row-marker),div.element-container:has(div.lab-hdr-row-marker){display:none!important;height:0!important;margin:0!important;padding:0!important;}
div[data-testid="stElementContainer"]:has(div.lab-hdr-row-marker) + div[data-testid="stHorizontalBlock"]{
    display:flex!important;
    flex-direction:row!important;
    flex-wrap:nowrap!important;
    align-items:flex-start!important;
    justify-content:space-between!important;
    gap:8px!important;
    width:100%!important;
}
div[data-testid="stElementContainer"]:has(div.lab-hdr-row-marker) + div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"]:first-child{
    flex:1 1 auto!important;
    min-width:0!important;
}
div[data-testid="stElementContainer"]:has(div.lab-hdr-row-marker) + div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"]:last-child{
    flex:0 0 auto!important;
    width:auto!important;
    min-width:0!important;
}
div[data-testid="stElementContainer"]:has(div.lab-hdr-row-marker) + div[data-testid="stHorizontalBlock"] .stDownloadButton > button,
.st-key-btn_dl_practice_manual_pdf button{
    height:26px!important;
    min-height:26px!important;
    max-height:26px!important;
    width:auto!important;
    padding:0 9px!important;
    margin-top:0!important;
    border-radius:6px!important;
    background:linear-gradient(135deg,rgba(14,165,233,0.18),rgba(168,85,247,0.16))!important;
    border:1px solid rgba(56,189,248,0.55)!important;
    color:#7dd3fc!important;
    font-family:'JetBrains Mono',sans-serif!important;
    font-size:10px!important;
    font-weight:800!important;
    letter-spacing:0.2px!important;
    white-space:nowrap!important;
    box-shadow:0 2px 8px rgba(0,0,0,0.45),0 0 8px rgba(56,189,248,0.16)!important;
}
div[data-testid="stElementContainer"]:has(div.lab-hdr-row-marker) + div[data-testid="stHorizontalBlock"] .stDownloadButton > button:hover,
.st-key-btn_dl_practice_manual_pdf button:hover{
    border-color:#38bdf8!important;
    color:#ffffff!important;
    background:linear-gradient(135deg,rgba(14,165,233,0.34),rgba(168,85,247,0.28))!important;
}
@keyframes alert-pulse{0%{box-shadow:0 0 0 0 rgba(239,68,68,0.8);}70%{box-shadow:0 0 0 10px rgba(239,68,68,0);}100%{box-shadow:0 0 0 0 rgba(239,68,68,0);}}"""
    st.markdown(f'<div id="page_top_anchor"></div>{font_links}<style>{css}</style>', unsafe_allow_html=True)

inject_css()

def check_auth():
    single_mode_on = _safe_get_env_or_secret("ENABLE_SINGLE_USER_MODE").lower() in ("1", "true", "yes")
    single_target_em = (_safe_get_env_or_secret("SINGLE_USER_EMAIL") or ADMIN_EMAIL).strip().lower()
    if single_mode_on and single_target_em:
        db_s = load_mem(deepcopy_result=True)
        if single_target_em not in db_s:
            ns_s = now_jst().strftime("%Y-%m-%d %H:%M")
            db_s[single_target_em] = {
                "name": "オーナー",
                "email": single_target_em,
                "status": "approved",
                "passcode": "",
                "pin_hash": "",
                "applied_at": ns_s,
                "approved_at": ns_s,
                "last_seen_ts": int(time.time()),
                "last_seen_str": ns_s,
                "fp": "-",
                "bio_enabled": False,
                "deep_dive_status": "approved",
                "deep_dive_allowed": True,
                "tok_ver": 0,
            }
            db_set("mem", db_s, sync_supabase=True)
        st.session_state["authenticated_user"] = single_target_em
        return True

    qu, qt = st.query_params.get("u", "").strip().lower(), st.query_params.get("t", "").strip()
    if not qu or not qt:
        try:
            ck = getattr(st.context, "cookies", None) or {}
            if not qu:
                qu = urllib.parse.unquote(str(ck.get("yamashishi_auth_u") or "")).strip().lower()
            if not qt:
                qt = urllib.parse.unquote(str(ck.get("yamashishi_auth_t") or "")).strip()
        except Exception:
            pass
    if "authenticated_user" not in st.session_state: st.session_state["authenticated_user"] = None
    db, cfp, rhfp = load_mem(deepcopy_result=False), get_client_fp(), get_raw_header_fp()
    adm_c = ADMIN_EMAIL.strip().lower()

    if not st.session_state["authenticated_user"] and qu and qt:
        qu_tok_ver = int((db.get(qu) or {}).get("tok_ver", 0))
        if verify_tok(qu, "session_keep", qt, valid_days=7, tok_ver=qu_tok_ver) and ((db.get(qu) and db[qu].get("status") == "approved") or (adm_c and qu == adm_c)):
            st.session_state["authenticated_user"] = qu
            st.session_state["_pending_persist_auth"] = {"u": qu, "t": qt}
        try:
            st.query_params.pop("t", None)
        except Exception:
            pass
    if st.session_state["authenticated_user"]:
        cu = st.session_state["authenticated_user"]; urec = db.get(cu, {})
        if not adm_c or cu != adm_c:
            now_chk_t = time.time()
            last_ban_chk = float(st.session_state.get("_last_ban_chk_ts", 0.0))
            if (now_chk_t - last_ban_chk) >= 60.0:
                st.session_state["_last_ban_chk_ts"] = now_chk_t
                is_b, _ = check_and_log_ban_spoof(cu, urec.get("name", ""), cfp, rhfp, urec.get("pin_hash", ""), "セッション維持")
                if is_b or urec.get("status") == "banned":
                    st.session_state["authenticated_user"] = None
                    for _qk in ("u", "t", "page", "code", "style"): st.query_params.pop(_qk, None)
                    st.error("💀 このアカウントまたは端末は永久BANされています。"); st.stop()
            elif urec.get("status") == "banned":
                st.session_state["authenticated_user"] = None
                for _qk in ("u", "t", "page", "code", "style"): st.query_params.pop(_qk, None)
                st.error("💀 このアカウントまたは端末は永久BANされています。"); st.stop()
            if not urec or urec.get("status") != "approved":
                st.session_state["authenticated_user"] = None
                for _qk in ("u", "t", "page", "code", "style"): st.query_params.pop(_qk, None)
                st.error("🚫 アカウント一時停止中、または削除されています。"); st.stop()
        cu_tok_ver = int(urec.get("tok_ver", 0)) if isinstance(urec, dict) else 0
        kt = gen_tok(cu, "session_keep", tok_ver=cu_tok_ver)
        if st.session_state.get("_last_persisted_auth_tok") != f"{cu}:{kt}":
            st.session_state["_pending_persist_auth"] = {"u": cu, "t": kt}
            st.session_state["_last_persisted_auth_tok"] = f"{cu}:{kt}"
        if "t" in st.query_params:
            try:
                st.query_params.pop("t", None)
            except Exception:
                pass
        return True
    components.html("""<script>(function(){try{const w=window.parent;if(w.sessionStorage.getItem('yamashishi_auth_tried')==='1')return;const au=w.localStorage.getItem('yamashishi_auth_u'),at=w.localStorage.getItem('yamashishi_auth_t');if(au&&at){w.sessionStorage.setItem('yamashishi_auth_tried','1');const sf=(w.location.protocol==='https:')?'; Secure':'';w.document.cookie='yamashishi_auth_u='+encodeURIComponent(au)+'; path=/; max-age=604800; SameSite=Lax'+sf;w.document.cookie='yamashishi_auth_t='+encodeURIComponent(at)+'; path=/; max-age=604800; SameSite=Lax'+sf;w.location.reload();}}catch(e){}})();</script>""", height=0)
    st.markdown('<style>section[data-testid="stSidebar"]{display:none!important;transform:translateX(-150%)!important;}#yamashishi-floating-sidebar-btn{display:none!important;}</style>', unsafe_allow_html=True)
    st.markdown('<div class="glass-header" style="text-align:center;padding:18px 12px;"><div class="brand-luxury">YAMASHISHI LAB</div><div class="brand-sub" style="margin-top:4px;">5-MIN 60D × DAILY 2Y × WEEKLY 10Y 3-TIER MTF QUANTITATIVE TERMINAL</div><div style="display:flex;justify-content:center;gap:8px;margin-top:10px;flex-wrap:wrap;"><span class="quantum-badge">⚛️ 3階層MTF融合 (週足10Y×日足2Y×5分足60D)</span><span class="inst-badge">🏛️ 5分足需給×日足トレンド×10年大局</span><span class="pill-badge" style="color:#10b981;border-color:rgba(16,185,129,0.3);">🔑 環境ハッシュ＆HMACトークン認証</span></div></div>', unsafe_allow_html=True)
    tab_login, tab_apply, tab_vault = st.tabs(["🔑 コードログイン", "📩 新規会員登録申請", "🔐 承認確認・暗号化コード照会"])
    with tab_login:
        if not ADMIN_PASS:
            st.caption("ℹ️ 環境変数/Secrets に `ADMIN_PASS` が未設定のため、管理者ログインは無効化されています。")
        with st.form("login"):
            ie, ic = st.text_input("📧 登録メールアドレス", placeholder="your@email.com"), st.text_input("🔑 専用アクセスコード", type="password", placeholder="8桁の専用コード")
            if st.form_submit_button("🔓 認証してターミナルを起動", use_container_width=True):
                cm = ie.strip().lower(); rec = db.get(cm)
                now_lg_t = time.time()
                with _LOGIN_LOCK:
                    _, lg_lock_until = _LOGIN_FAIL_MAP.get(cm, (0, 0.0))
                    is_lg_locked = (lg_lock_until > now_lg_t)
                    rem_lg_sec = max(0, int(lg_lock_until - now_lg_t))
                if is_lg_locked:
                    st.error(f"⏳ 連続ログイン失敗のため一時ロック中です（あと {rem_lg_sec} 秒お待ちください）。")
                elif adm_c and cm == adm_c and not ADMIN_PASS:
                    st.error("🚫 管理者パスワード(ADMIN_PASS)が未設定のため管理者ログインできません。")
                else:
                    is_admin_match = bool(adm_c and ADMIN_PASS and cm == adm_c and hmac.compare_digest(ic.strip(), ADMIN_PASS))
                    is_member_match = bool(rec and rec.get("status") == "approved" and hmac.compare_digest(ic.strip().upper(), gen_code(cm)) and (not adm_c or cm != adm_c))
                    if is_admin_match or is_member_match:
                        with _LOGIN_LOCK:
                            _LOGIN_FAIL_MAP.pop(cm, None)
                        cm_tok_ver = int((rec or {}).get("tok_ver", 0))
                        kt = gen_tok(cm, "session_keep", tok_ver=cm_tok_ver)
                        st.session_state["authenticated_user"] = cm
                        st.session_state["_pending_persist_auth"] = {"u": cm, "t": kt}
                        st.session_state["_last_persisted_auth_tok"] = f"{cm}:{kt}"
                        try:
                            st.query_params.pop("t", None)
                        except Exception:
                            pass
                        st.rerun()
                    else:
                        with _LOGIN_LOCK:
                            fc_lg, _ = _LOGIN_FAIL_MAP.get(cm, (0, 0.0))
                            fc_lg += 1
                            if fc_lg >= 5:
                                _LOGIN_FAIL_MAP[cm] = (fc_lg, time.time() + 300.0)
                                st.error("🚫 認証に連続5回失敗したため、300秒間ロックアウトしました。")
                            else:
                                _LOGIN_FAIL_MAP[cm] = (fc_lg, 0.0)
                                st.warning(f"⚠️ 未承認または専用アクセスコードが異なります（連続失敗 {fc_lg}/5回）。")
    with tab_apply:
        with st.form("apply"):
            st.caption("🔐 セキュリティ保護のため、申請時に「あなただけの4桁の暗証番号(PIN)」を設定してください。")
            an, am, apin = st.text_input("👤 お名前（ニックネーム可）"), st.text_input("📧 メールアドレス"), st.text_input("🔢 秘密の4桁暗証番号 (PIN・数字4桁)", type="password", max_chars=4, placeholder="例: 7788")
            if st.form_submit_button("📨 セキュア会員登録を申請する", use_container_width=True):
                if "@" not in am or len(apin.strip()) < 4 or not apin.strip().isdigit(): st.warning("⚠️ 正しいメールアドレスと数字4桁の暗証番号(PIN)を入力してください。")
                else:
                    cm, ns = am.strip().lower(), now_jst().strftime("%Y-%m-%d %H:%M"); nm, ph = an.strip() or "未入力", hash_pin(apin, cm)
                    if adm_c and cm == adm_c:
                        st.error("🚫 このメールアドレスは申請できません。")
                    else:
                        is_b, _ = check_and_log_ban_spoof(cm, nm, cfp, rhfp, ph, "新規登録申請")
                        existing_st = (db.get(cm) or {}).get("status")
                        if is_b or existing_st == "banned": st.error("💀 セキュリティ監視システムにより、申請は永久ブロックされました。")
                        elif existing_st in ("approved", "pending", "suspended"): st.error("🚫 このメールアドレスは既に登録・審査中または利用停止中です。")
                        else:
                            db_w = load_mem(deepcopy_result=True)
                            db_w[cm] = {"name": nm, "email": cm, "status": "pending", "passcode": gen_code(cm), "pin_hash": ph, "applied_at": ns, "approved_at": "-", "last_seen_ts": 0, "last_seen_str": "-", "fp": cfp, "raw_hfp": rhfp, "bio_enabled": False, "deep_dive_status": "none", "deep_dive_allowed": False, "tok_ver": 0}; db_set("mem", db_w, sync_supabase=True)
                            send_mail(cm, "【YAMASHISHI LAB】会員登録申請の受付完了", f"{nm} 様\n申請を受け付けました。管理者承認後、ログイン画面の『🔐 承認確認・暗号化コード照会』タブにて、暗証番号(PIN)を入力すると専用アクセスコードをご確認いただけます。")
                            st.success("✅ 申請を受け付けました！承認完了まで今しばらくお待ちください。")
    with tab_vault:
        st.caption("🛡️ 第三者による盗み見を防止するため、**申請時のメールアドレス** と **秘密の4桁暗証番号(PIN)** の両方が一致した場合のみ専用アクセスコードを開示します。")
        with st.form("vault_check"):
            chk_em, chk_pin = st.text_input("📧 申請したメールアドレス").strip().lower(), st.text_input("🔢 申請時に設定した4桁の暗証番号 (PIN)", type="password", max_chars=4).strip()
            if st.form_submit_button("🔍 本人確認して承認ステータスを照会", use_container_width=True):
                if adm_c and chk_em == adm_c:
                    st.error("🚫 管理者アカウントのコード照会はできません。")
                else:
                    now_pin_t = time.time()
                    with _PIN_LOCK:
                        fail_cnt, lock_until = _PIN_FAIL_MAP.get(chk_em, (0, 0.0))
                        is_pin_locked = (lock_until > now_pin_t)
                        rem_sec = max(0, int(lock_until - now_pin_t))
                    if is_pin_locked:
                        st.error(f"⏳ 連続PIN不一致のため一時ロック中です（あと {rem_sec} 秒お待ちください）。")
                    else:
                        u_info = db.get(chk_em)
                        is_b, _ = check_and_log_ban_spoof(chk_em, (u_info or {}).get("name", ""), cfp, rhfp, hash_pin(chk_pin, chk_em) if chk_pin else "", "コード照会")
                        if is_b or (u_info and u_info.get("status") == "banned"): st.error("💀 このアカウントまたは端末は永久BANされています。")
                        elif not u_info: st.error("❌ 該当する申請データが見つかりません。")
                        elif not u_info.get("pin_hash"):
                            st.error("🚫 このアカウントはPIN未設定のためコード照会できません。管理者にお問い合わせください。")
                        elif not verify_pin(u_info.get("pin_hash", ""), chk_pin, chk_em):
                            with _PIN_LOCK:
                                fc_cur, _ = _PIN_FAIL_MAP.get(chk_em, (0, 0.0))
                                fc_cur += 1
                                if fc_cur >= 5:
                                    _PIN_FAIL_MAP[chk_em] = (fc_cur, time.time() + 300.0)
                                    st.error("🚫 暗証番号(PIN)が連続5回一致しなかったため、300秒間ロックアウトしました。")
                                else:
                                    _PIN_FAIL_MAP[chk_em] = (fc_cur, 0.0)
                                    st.error(f"🚫 暗証番号(PIN)が一致しません（連続失敗 {fc_cur}/5回）。")
                        elif u_info.get("status") == "approved":
                            with _PIN_LOCK:
                                _PIN_FAIL_MAP.pop(chk_em, None)
                            if len(u_info.get("pin_hash", "")) < 24:
                                db_w = load_mem(deepcopy_result=True)
                                if chk_em in db_w:
                                    db_w[chk_em]["pin_hash"] = hash_pin(chk_pin, chk_em); db_set("mem", db_w, sync_supabase=True)
                            st.success(f"🎉 本人確認完了・承認済みです！専用アクセスコード: **`{u_info.get('passcode', gen_code(chk_em))}`**")
                        elif u_info.get("status") == "pending":
                            with _PIN_LOCK:
                                _PIN_FAIL_MAP.pop(chk_em, None)
                            st.info("⏳ 本人確認完了：現在、管理者の承認審査待ちです。")
                        else: st.error("🚫 現在このアカウントは一時停止中または利用できません。")
    st.stop()

check_auth()
saved_agents = load_quant_auditors()
cu_active = st.session_state.get("authenticated_user", "")
user_saved_prefs, user_saved_watchlist = load_user_prefs(cu_active), load_watchlist(cu_active)

if "user_prefs_loaded" not in st.session_state or st.session_state.get("last_loaded_user") != cu_active:
    st.session_state["investment_style_choice"] = user_saved_prefs.get("investment_style", "⚡ デイトレード (前場・後場の波及を狙う)")
    st.session_state["total_capital_input"] = int(user_saved_prefs.get("total_capital", 1000000))
    st.session_state["risk_tolerance_input"] = float(user_saved_prefs.get("risk_tolerance_pct", 2.0))
    st.session_state["survival_cut_input"] = int(user_saved_prefs.get("survival_cut_pct", 75))
    st.session_state["chk_api_saver_mode"] = bool(user_saved_prefs.get("api_saver_mode", True))
    saved_boosts = set(_normalize_boost_keys(user_saved_prefs.get("active_boosts", ["core_vol", "core_inst", "core_mom"])))
    for bk in ["core_vol", "core_inst", "core_mom"]: st.session_state[f"chk_{bk}"] = (bk in saved_boosts)
    st.session_state["watchlist"] = user_saved_watchlist; st.session_state["user_prefs_loaded"] = True; st.session_state["last_loaded_user"] = cu_active
    st.session_state["_last_saved_prefs_hash"] = hashlib.md5(json.dumps({"user": cu_active, "prefs": user_saved_prefs}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

defaults = {"active_debates": {}, "council_threads": {}, "council_meta": {}, "debate_round_seed": {}, "watchlist": user_saved_watchlist, "navigation_page": "TOP", "selected_news_item": None, "custom_search_code": "", "active_parent_group": "🏆 ランキング", "active_category": "🏆 総合TOP5", "last_cat": "🏆 総合TOP5", "nav_history": [], "scroll_top_trig": 0, "scroll_target_id": "", "focused_stock_item": None, "prev_focused_stock_item": None, "agent_roster": saved_agents, "stock_dialogue_signatures": {}, "news_ai_deep_cache": {}, "last_audit_similarity_penalty": 0, "last_working_gemini_model": "", "last_working_gemini_auth": "", "force_close_sidebar_trig": 0, "last_synced_style": "", "journal_audit_results": {}, "dd_lab_ctx": None, "shared_ticker_intel": db_get("shared_ticker_intel", {})}
for k, v in defaults.items():
    if k not in st.session_state: st.session_state[k] = v
if not isinstance(st.session_state.get("shared_ticker_intel"), dict):
    st.session_state["shared_ticker_intel"] = {}
st.session_state["agent_roster"] = dict(DEFAULT_AGENTS)

if not st.session_state.get("_qp_page_restored") and str(st.query_params.get("page") or "").lower() == "dd":
    st.session_state["navigation_page"] = "DEEP_DIVE"
    qp_code = str(st.query_params.get("code") or "").strip().upper()
    if qp_code:
        st.session_state["dd_target_code"] = qp_code
        st.session_state["dd_code_in"] = qp_code
    qp_style = str(st.query_params.get("style") or "").strip()
    if qp_style:
        st.session_state["dd_target_style"] = qp_style
        st.session_state["dd_style_in"] = qp_style
    st.session_state["_qp_page_restored"] = True

def _cb_reset_to_top():
    st.session_state["navigation_page"] = "TOP"
    st.session_state["focused_stock_item"] = None
    st.session_state["prev_focused_stock_item"] = None
    st.session_state["custom_search_code"] = ""
    st.session_state["selected_news_item"] = None
    st.session_state["active_parent_group"] = "🏆 ランキング"
    st.session_state["active_category"] = "🏆 総合TOP5"
    st.session_state["last_cat"] = "🏆 総合TOP5"
    if "search_code_input" in st.session_state:
        st.session_state["search_code_input"] = ""
    try:
        st.query_params["page"] = "TOP"
        st.query_params.pop("code", None)
        st.query_params.pop("style", None)
    except Exception:
        pass
    now_ms = int(time.time() * 1000)
    st.session_state["scroll_top_trig"] = now_ms
    st.session_state["force_close_sidebar_trig"] = now_ms

def _cb_open_page(page_name: str):
    st.session_state["navigation_page"] = page_name
    if page_name == "TOP":
        try:
            st.query_params["page"] = "TOP"
            st.query_params.pop("code", None)
            st.query_params.pop("style", None)
        except Exception:
            pass
    now_ms = int(time.time() * 1000)
    st.session_state["force_close_sidebar_trig"] = now_ms
    st.session_state["scroll_top_trig"] = now_ms

if st.session_state.get("navigation_page") != "DEEP_DIVE":
    with st.container():
        st.markdown('<div class="top-nav-marker"></div>', unsafe_allow_html=True)
        st.button("トップに戻る", key="top_nav_top", use_container_width=True, on_click=_cb_reset_to_top)

scroll_target_js = f"setTimeout(function(){{try{{if(window.parent.document.hidden)return;const el=window.parent.document.getElementById('{st.session_state.get('scroll_target_id')}');if(el){{const win=el.closest('.council-scroll-window');if(win){{win.scrollTo({{top:Math.max(0,el.offsetTop-4),behavior:'smooth'}});}}(el.closest('.ai-council-box')||el).scrollIntoView({{behavior:'smooth',block:'center'}});}}}}catch(e){{}}}},120);" if st.session_state.get("scroll_target_id") else ""
st.session_state["scroll_target_id"] = ""

is_overlay_page_active = (st.session_state.get("navigation_page") in ("ADMIN", "MANUAL", "DEEP_DIVE"))
force_close_trig = int(st.session_state.get("force_close_sidebar_trig", 0))
force_close_js = "window.parent.sessionStorage.setItem('yamashishi_sb_state','closed');closeCustomSidebar();" if is_overlay_page_active else (f"if(window.parent._lastForceCloseTrig!=={force_close_trig}){{window.parent._lastForceCloseTrig={force_close_trig};window.parent.sessionStorage.setItem('yamashishi_sb_state','closed');closeCustomSidebar();}}" if force_close_trig > 0 else "")
_pending_clear_sb = bool(st.session_state.get("_pending_clear_auth"))
_pending_auth_sb = st.session_state.get("_pending_persist_auth")
_persist_dtok_js = ""
if _pending_clear_sb:
    _persist_dtok_js += "try{window.parent.localStorage.removeItem('yamashishi_auth_u');window.parent.localStorage.removeItem('yamashishi_auth_t');window.parent.sessionStorage.removeItem('yamashishi_auth_tried');const _cf=(window.parent.location.protocol==='https:')?'; Secure':'';window.parent.document.cookie='yamashishi_auth_u=; path=/; max-age=0; SameSite=Lax'+_cf;window.parent.document.cookie='yamashishi_auth_t=; path=/; max-age=0; SameSite=Lax'+_cf;}catch(e){}"
    st.session_state["_pending_clear_auth"] = False
if isinstance(_pending_auth_sb, dict) and _pending_auth_sb.get("u") and _pending_auth_sb.get("t"):
    _persist_dtok_js += f"try{{const _au={json.dumps(str(_pending_auth_sb['u']))},_at={json.dumps(str(_pending_auth_sb['t']))};window.parent.localStorage.setItem('yamashishi_auth_u',_au);window.parent.localStorage.setItem('yamashishi_auth_t',_at);const _sf2=(window.parent.location.protocol==='https:')?'; Secure':'';window.parent.document.cookie='yamashishi_auth_u='+encodeURIComponent(_au)+'; path=/; max-age=604800; SameSite=Lax'+_sf2;window.parent.document.cookie='yamashishi_auth_t='+encodeURIComponent(_at)+'; path=/; max-age=604800; SameSite=Lax'+_sf2;window.parent.sessionStorage.removeItem('yamashishi_auth_tried');}}catch(e){{}}"
    st.session_state["_pending_persist_auth"] = None

components.html(f"""<script>(function(){{const doc=window.parent.document;if(doc.hidden)return;{_persist_dtok_js}function closeCustomSidebar(){{try{{const sb=doc.querySelector('section[data-testid="stSidebar"]'),o=doc.getElementById('yamashishi-sidebar-backdrop');if(sb){{sb.setAttribute('aria-expanded','false');sb.style.setProperty('transform','translateX(-120%)','important');sb.style.setProperty('pointer-events','none','important');}}if(o){{o.style.setProperty('display','none','important');o.style.setProperty('pointer-events','none','important');}}window.parent.sessionStorage.setItem('yamashishi_sb_state','closed');}}catch(e){{}}}}function openCustomSidebar(){{try{{const sb=doc.querySelector('section[data-testid="stSidebar"]'),o=doc.getElementById('yamashishi-sidebar-backdrop');if(sb){{sb.setAttribute('aria-expanded','true');sb.style.setProperty('transform','translateX(0)','important');sb.style.setProperty('pointer-events','auto','important');}}if(o){{o.style.setProperty('display','block','important');o.style.setProperty('pointer-events','auto','important');}}window.parent.sessionStorage.setItem('yamashishi_sb_state','open');}}catch(e){{}}}}window.parent._yamashishiCloseSidebar=closeCustomSidebar;window.parent._yamashishiOpenSidebar=openCustomSidebar;function setupCustomSidebar(){{try{{if(!doc.getElementById('yamashishi-custom-sidebar-styles')){{const s=doc.createElement('style');s.id='yamashishi-custom-sidebar-styles';s.textContent=`#yamashishi-floating-sidebar-btn{{position:fixed!important;top:8px!important;left:10px!important;z-index:2147483647!important;display:flex!important;align-items:center!important;justify-content:center!important;gap:4px!important;height:28px!important;padding:0 10px 0 8px!important;background:rgba(11,15,25,0.92)!important;border:1.5px solid rgba(56,189,248,0.55)!important;border-radius:8px!important;cursor:pointer!important;box-shadow:0 4px 14px rgba(0,0,0,0.65),0 0 10px rgba(56,189,248,0.2)!important;user-select:none!important;transition:all 0.12s ease!important;color:#7dd3fc!important;pointer-events:auto!important;outline:none!important;-webkit-tap-highlight-color:transparent!important;}}#yamashishi-floating-sidebar-btn:hover{{border-color:#38bdf8!important;color:#ffffff!important;}}#yamashishi-floating-sidebar-btn:active{{border-color:#fde047!important;color:#fde047!important;transform:scale(0.96)!important;}}#yamashishi-floating-sidebar-btn svg{{width:15px!important;height:15px!important;}}#yamashishi-floating-sidebar-btn span{{font-family:'JetBrains Mono',monospace!important;font-size:11px!important;font-weight:800!important;letter-spacing:0.6px!important;}}#yamashishi-sidebar-backdrop{{position:fixed!important;top:0!important;left:0!important;width:100vw!important;height:100vh!important;background:rgba(0,0,0,0.45)!important;backdrop-filter:blur(2px)!important;z-index:999990!important;display:none;pointer-events:auto!important;cursor:pointer!important;}}`;doc.head.appendChild(s);}}let o=doc.getElementById('yamashishi-sidebar-backdrop');if(!o){{o=doc.createElement('div');o.id='yamashishi-sidebar-backdrop';doc.body.appendChild(o);}}o.onclick=function(e){{e.preventDefault();e.stopPropagation();window.parent._yamashishiCloseSidebar();}};let b=doc.getElementById('yamashishi-floating-sidebar-btn');if(!b){{b=doc.createElement('div');b.id='yamashishi-floating-sidebar-btn';b.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><line x1="3" y1="12" x2="21" y2="12"></line><line x1="3" y1="6" x2="21" y2="6"></line><line x1="3" y1="18" x2="21" y2="18"></line></svg><span>MENU</span>';doc.body.appendChild(b);}}b.onclick=function(e){{e.preventDefault();e.stopPropagation();const sb=doc.querySelector('section[data-testid="stSidebar"]');const isOpen=sb&&(sb.getAttribute('aria-expanded')==='true'||window.parent.sessionStorage.getItem('yamashishi_sb_state')==='open');if(isOpen){{window.parent._yamashishiCloseSidebar();}}else{{window.parent._yamashishiOpenSidebar();}}}};if(!window.parent._yamashishiSidebarBound){{window.parent._yamashishiSidebarBound=true;doc._yamashishiOutsideHandler=function(e){{const sb=doc.querySelector('section[data-testid="stSidebar"]'),btn=doc.getElementById('yamashishi-floating-sidebar-btn');const isOpen=sb&&(sb.getAttribute('aria-expanded')==='true'||window.parent.sessionStorage.getItem('yamashishi_sb_state')==='open');if(!isOpen)return;const t=e.target;if((sb&&sb.contains(t))||(btn&&btn.contains(t))||(t&&t.closest&&t.closest('[data-baseweb="popover"],[data-baseweb="menu"],[role="listbox"],ul[role="listbox"]')))return;window.parent._yamashishiCloseSidebar();}};doc.addEventListener('pointerdown',doc._yamashishiOutsideHandler,true);doc.addEventListener('click',doc._yamashishiOutsideHandler,true);}}{force_close_js}if(window.parent.sessionStorage.getItem('yamashishi_sb_state')==='open'){{openCustomSidebar();}}else{{closeCustomSidebar();}}}}catch(e){{}}}}function fixTopNav(){{try{{const m=doc.querySelector('.top-nav-marker');if(!m)return;let bx=m.closest('[data-testid="stVerticalBlockBorderWrapper"]')||m.closest('[data-testid="stVerticalBlock"]');if(bx&&bx.querySelector('button'))bx.classList.add('fixed-top-nav-bar');}}catch(e){{}}}}setupCustomSidebar();fixTopNav();function scrollToTopAbsolute(){{try{{if(doc.hidden)return;try{{window.parent.scrollTo({{top:0,left:0,behavior:'instant'}});}}catch(e){{try{{window.parent.scrollTo(0,0);}}catch(e2){{}}}}[doc.documentElement,doc.body,doc.querySelector('section.main'),doc.querySelector('[data-testid="stMain"]'),doc.querySelector('[data-testid="stAppViewContainer"]'),doc.querySelector('.main')].forEach(el=>{{if(el){{try{{el.scrollTop=0;}}catch(e){{}}}}}});const ta=doc.getElementById('page_top_anchor');if(ta&&typeof ta.scrollIntoView==='function')try{{ta.scrollIntoView({{behavior:'instant',block:'start'}});}}catch(e){{}}}}catch(e){{}}}}if({st.session_state['scroll_top_trig']}>0&&window.parent._lastScrollTrig!=={st.session_state['scroll_top_trig']}){{window.parent._lastScrollTrig={st.session_state['scroll_top_trig']};scrollToTopAbsolute();if(window.parent.requestAnimationFrame){{window.parent.requestAnimationFrame(scrollToTopAbsolute);}}setTimeout(scrollToTopAbsolute,60);setTimeout(scrollToTopAbsolute,220);}}{scroll_target_js}}})();</script>""", height=0)

@st.cache_data(ttl=120)
def _count_sb_ledgers_cached() -> tuple:
    return (
        storage_kv.supabase_rest_count_prefix("fwd_ledger::"),
        storage_kv.supabase_rest_count_prefix("dd_ledger::"),
    )

def _compute_real_audit_metrics() -> dict:
    err_list_all = get_system_error_logs()
    err_cnt = len(err_list_all)
    bg_save_err_cnt = sum(1 for e in err_list_all if isinstance(e, dict) and str(e.get("module", "")).startswith("bg_save_"))
    sim_pen = int(st.session_state.get("last_audit_similarity_penalty", 0))
    gem_ok = bool(load_gemini_cfg().get("api_key"))
    has_sb = bool(_get_supabase_config()[0])
    sb_st = storage_kv.get_supabase_status()
    sb_last_ok = str(sb_st.get("last_ok_at", ""))
    sb_last_err = str(sb_st.get("last_err", ""))
    sb_ok = bool(has_sb and not sb_last_err)
    mm_cfg = load_moomoo_cfg()
    mm_set = bool(mm_cfg.get("app_key") and mm_cfg.get("private_key"))
    mm_diag_snap = moomoo_client.get_moomoo_diag_snapshot()
    mm_diag_err = any(not bool(v.get("ok")) for v in mm_diag_snap.values()) if mm_diag_snap else False
    fwd_cnt = storage_kv.count_kv_keys_prefix("fwd_ledger::")
    dd_cnt = storage_kv.count_kv_keys_prefix("dd_ledger::")
    sb_fwd_cnt, sb_dd_cnt = _count_sb_ledgers_cached() if has_sb else (-1, -1)
    legacy_ledger = db_get("daily_forward_ledger", {})
    legacy_cnt = len(legacy_ledger) if isinstance(legacy_ledger, dict) else 0
    health_score = 100 - err_cnt * 2 - sim_pen
    if not gem_ok:
        health_score -= 10
    if not has_sb:
        health_score -= 10
    elif sb_last_err:
        health_score -= 15
    if not mm_set:
        health_score -= 10
    elif mm_diag_err:
        health_score -= 10
    return {
        "health_score": int(np.clip(health_score, 0, 100)),
        "err_cnt": err_cnt,
        "bg_save_err_cnt": bg_save_err_cnt,
        "sim_pen": sim_pen,
        "gem_ok": gem_ok,
        "sb_ok": sb_ok,
        "sb_last_ok": sb_last_ok,
        "sb_last_err": sb_last_err,
        "mm_set": mm_set,
        "mm_diag_err": mm_diag_err,
        "ledger_entries": fwd_cnt,
        "dd_ledger_entries": dd_cnt,
        "sb_ledger_entries": sb_fwd_cnt,
        "sb_dd_ledger_entries": sb_dd_cnt,
        "legacy_ledger_entries": legacy_cnt,
    }

def render_disclaimer_footer():
    st.markdown('<div class="disclaimer-banner"><b>⚖️ 重要免責事項・法的表示</b><br>本システム「YAMASHISHI LAB」が提供するすべての指標（ボラティリティ突破指数・WKB統計近似モデル、5分足60日OHLCV需給ミクロ構造近似、日足2年中期トレンド・MAパーフェクトオーダー・MACD・52週位置・日足ATR14・価格帯別出来高Volume Profile(LVN上値真空/HVNしこり壁)・対ベンチマークRSα・30分イントラデイRS先行度、過去10年週足大局アルゴリズム・10年POC価格帯別出来高解析、BVC-VPIN・Kyle-λ統計近似、WRVヒゲ拒絶ベクトル、OR15分初動レンジ判定・時間帯補正RVOL・3階層MTF5条件執行品質ゲート、VWAP±1σ/2σ動的バンド過熱判定・PDH/PDL前日高値安値・機関オーダーブロック(OB)支持帯検出・東証値幅制限(ストップ高/ストップ安)自動キャップ、決算跨ぎリスク遮断ゲート、監視ポートフォリオ相関＆セクター集中リスク診断、10セクター資金ローテーション・ヒートマップ、当日実測寄付きギャップ／理論寄付き試算値、期待度パーセンテージ、LAB×DEEP DIVE双方向統合予測・同期判定、リークフリー検証統計(勝率/PF/SQN/平均R/最大DD/エクイティカーブ/時間帯別勝率)、スマホ即発注用OCOオーダーチケットBOX、Geminiクオンツ監査合議ログ、トレード日誌AI監査、および買い・空売り双方の売買プラン）は、過去の5分足・日足・週足四本値および出来高(OHLCV)データと数理アルゴリズムに基づく研究シミュレーション・情報提供を目的としたものであり、実際の板情報（Tick）やPTS実勢値に基づくものではなく、特定の有価証券の売買推奨や投資助言（投資助言・代理業等）を行うものではありません。株式投資（特に信用取引・空売り）には元本割れや元本超過損・市場変動のリスクが伴います。最終的な投資判断および資金配分は、必ず利用者ご自身の自己責任にて行っていただけますようお願い申し上げます。</div>', unsafe_allow_html=True)

def render_user_manual_page():
    st.markdown('<div class="glass-header" style="border-left:4px solid #38bdf8;"><div style="font-size:18px;font-weight:800;color:#f8fafc;">📖 YAMASHISHI LAB 公式説明書・用語＆アルゴリズム辞典</div><div style="font-size:11.5px;color:#94a3b8;margin-top:4px;">銘柄カードに表示される独自指標・執行グレード・3階層MTF・チャート記号・リークフリー検証の意味と実戦での使い方をわかりやすく解説します。</div></div>', unsafe_allow_html=True)
    st.button("⬅️ メイン画面に戻る", key="manual_back_top", use_container_width=True, type="primary", on_click=_cb_open_page, args=("TOP",))

    q_kw = st.text_input("🔍 分からない用語・記号を検索 (例: Grade, VWAP, SQN, HVN, RVOL, OB, Fusion)", placeholder="キーワードを入力すると該当解説だけをリアルタイム絞り込み表示します...", key="manual_search_input").strip().lower()

    manual_sections = [
        {
            "cat_id": "grade",
            "tab": "🚦 1. 執行品質グレード＆5条件ゲート・DD統合",
            "items": [
                ("🔥 LAB × DEEP DIVE 双方向統合（Fusion期待度＆同期判定）", "上位足・日足・5分足60日を評価する『YAMASHISHI LAB』と、当日5分足軌道・CVD・30分3分岐を解析する『DEEP DIVE』を双方向連動させた統合判定です。両者の方向性が一致すれば『🟢 LAB×DD完全同期』、乖離している場合は『⚠️ LAB×DD乖離警戒（押し目/戻り待ち推奨）』を表示します。", "【実戦の目安】DEEP DIVEで解析した銘柄はLABのチャート・OCOチケット・5名監査官へ自動反映されます。"),
                ("🟢 Grade-A: 即時執行適格（全5条件クリア）", "5つの定量条件すべてに合格した最上位シグナルです。上位足（週足10年・日足2年）と当日5分足の方向が一致し、かつ値動きの効率性・出来高・ヒゲ形状も良好なため、ルール通りのエントリーが最も機能しやすい状態です。", "【実戦の目安】5/5条件クリア。計画されたエントリー価格・逆指値（SL）・+1.3R 35%利確に従って執行します。"),
                ("🔵 Grade-B: 標準執行（4/5条件クリア・基準厳守）", "主要4条件をクリアした標準的な執行適格銘柄です。1項目だけ軽微な注意（例：ややRVOL控えめ等）があるため、飛びつき買いを避け、必ずVWAPや押し目支持線まで引きつけてから指値・逆指値で執行します。", "【実戦の目安】4/5条件クリア。高値追いせず引きつけてエントリー。"),
                ("🟡 Grade-C: 様子見・押し目/戻り待機（3条件以下）", "上位足と短期足の方向が噛み合っていない、上ヒゲ（売り圧力）が強すぎる、出来高不足、または過去検証成績（PF/勝率）が基準未満の状態です。リークフリー検証でもGrade-Cの日は『見送り（NO TRADE）』として無駄打ちを遮断しています。", "【実戦の目安】新規エントリーは見送り、条件が揃ってGrade-B以上に昇格するまで待機します。"),
                ("⚠️ 決算跨ぎ警戒 / VWAP+2σ過熱 / ストップ高張り付き減点", "①決算発表まで3営業日以内の銘柄は決算ギャンブル回避のため自動でグレード減点＋推奨ロット半減。②現在値がVWAP+2σを超えている場合は高値掴みリスクで減点。③ストップ高まで残り1.5%未満の場合は上値余地が乏しいため減点されます。", "【実戦の目安】これらの警告バッジが点灯している時は無理な追撃を控えてください。")
            ]
        },
        {
            "cat_id": "mtf",
            "tab": "⚛️ 2. 3階層MTF（週足10Y×日足2Y×5分足60D）",
            "items": [
                ("第1層：過去10年週足大局（10年POC・10年CAGR・200週MA）", "過去10年間の週足データから『長年の大口資金が最も売買した岩盤価格帯（10年POC）』と『年率成長率（CAGR）』を算出します。株価が10年POCより上にあれば岩盤サポート、下にあれば長期の戻り売り圧力として機能します。", "【良い例】10年大局スコア70点以上・現在値が10年POCより上・10年CAGRプラス。"),
                ("第2層：日足2年中期トレンド（パーフェクトオーダー・MA25/75/200）", "日足チャートで『現在値 > 5日線 > 25日線 > 75日線』かつ25日線が上向きの状態を『強気パーフェクトオーダー(PO)』と判定します。中期のトレンドが明確な銘柄ほど5分足の押し目買いが成功しやすくなります。", "【良い例】強気パーフェクトオーダー点灯、または25日移動平均線の上でMACDヒストグラムがプラス圏。"),
                ("第3層：5分足60日ミクロ需給＆執行タイミング", "上位足（週足・日足）で選んだ銘柄に対し、実際のエントリー・利確・損切りを5分足レベルで精密制御します。朝イチの乱高下を避け、9:05〜13:30の確定足ベースで執行タイミングを測ります。", "【悪い例】日足が25日線・75日線割れの下落トレンドなのに、5分足の小さな反発だけで飛びつくこと。")
            ]
        },
        {
            "cat_id": "chart",
            "tab": "📊 3. チャート＆出来高の重要用語",
            "items": [
                ("VWAP（出来高加重平均価格）＆ VWAP ±1σ / ±2σバンド", "当日市場で取引された『1株あたりの平均約定価格』です。機関投資家も基準にする最重要ラインで、現在値がVWAPより上なら当日の買い方が含み益（強気）、下なら含み損（弱気）を示します。±1σ・±2σは統計的な標準偏差バンドで、+2σ超えは買われすぎ（高値掴み警戒圏）を意味します。", "【実戦の見方】買いは『VWAP〜+1σへの押し目反発』が理想。+2σ超えへの成行飛びつきは厳禁。"),
                ("OR15（オープニングレンジ15分高値・安値）", "寄り付きから最初の15分間（5分足3本分）で形成された高値（OR15 High）と安値（OR15 Low）のレンジです。朝一番の迷いが凝縮された価格帯であり、OR15安値を維持したまま高値をブレイクすると強いトレンドが発生しやすくなります。", "【実戦の見方】OR15安値を明確に割り込んだ銘柄は、その日の買いシナリオを撤回します。"),
                ("PDH（前日高値）・PDL（前日安値）＆ ストップ高上限", "PDHは前営業日の最高値、PDLは前営業日の最安値です。PDHを上抜けると前日の売り方の損切りを巻き込んで上昇が加速しやすく、逆にPDH付近で跳ね返されるとダブルトップになりやすい節目です。日本株は前日終値に基づく東証公式の値幅制限（ストップ高）も自動計算して目標上限をキャップします。", "【実戦の見方】PDHブレイク後のサポレジ転換（PDHが支持線に変わる動き）は絶好の順張りポイントです。"),
                ("LVN（上値真空地帯）と HVN（直上しこり壁）", "過去1年間の価格帯別出来高（Volume Profile）を20段階に分解し、現在値の少し上（+1%〜+6%）に過去の売買が極端に少ない『真空地帯（LVN）』があれば抵抗なく急伸しやすく、逆に過去の出来高が極端に溜まった『しこり壁（HVN）』があれば戻り売りで上値を抑えられやすくなります。", "【実戦の見方】HVNしこり壁が直上にある場合、システムは自動的に利確目標(TP)を壁の少し手前に安全調整します。"),
                ("機関オーダーブロック（OB支持帯）", "当日5分足の中で『平均出来高の2.2倍以上の大商い』かつ『陽線実体比率60%以上』を伴って急伸した起点バーの安値ゾーンです。大口機関投資家の買い注文が集中した痕跡であり、その後価格が押してきた際に強力な下値支持帯として機能します。", "【実戦の目安】チャート上の緑色のOB支持帯付近での下げ止まりは押し目買いの好機です。")
            ]
        },
        {
            "cat_id": "quant",
            "tab": "🏛️ 4. 独自クオンツ指標・英字略語辞典",
            "items": [
                ("WKB統計近似突破率（ボラティリティ突破指数）", "量子力学のトンネル効果（WKB近似）を金融時系列に応用した独自指標です。直近のボラティリティ（σ）と出来高エネルギー（E）が、直上レジスタンス障壁（V0）を突破する確率を0〜99.5%で算出します。", "【数値の目安】80%以上＝上値障壁突破フェーズ / 50〜79%＝エネルギー干渉中 / 50%未満＝抵抗帯下で蓄積中。"),
                ("Kyle-λ（カイル・ラムダ）ステルス吸収率", "マーケットマイクロストラクチャー理論の指標で『出来高が急増しているのに価格が暴落せず吸収されている度合い』を測ります。高いほど大口機関投資家が板を崩さずに静かに玉を集めている（ステルス集積）可能性を示します。", "【数値の目安】68%以上＝大口のステルス吸収傾向あり。"),
                ("BVC-VPIN ＆ CLV資金フローZスコア", "VPINは売買注文の偏り（毒性フロー）を近似計測し、CLV資金フローZスコアはローソク足の終値位置（高値引けか安値引けか）×出来高から『実弾の買い圧力と売り圧力のどちらが優勢か』を-3.0〜+3.0で数値化します。", "【数値の目安】CLVフローZが +0.5以上なら買い優勢、-0.5以下なら売り流出優勢。"),
                ("DFA Hurst指数（ハースト指数）＆ 効率性ER", "Hurst指数は値動きの『トレンド持続性』を測る指標で、0.50を超えるとトレンドが継続しやすく、0.50未満は往復ビンタ（レンジ平均回帰）になりやすい特性を示します。効率性ER（Efficiency Ratio）はノイズに対する直線的な値動きの純度（0〜100%）です。", "【数値の目安】Hurst 0.55以上・効率性ER 30%以上が順張りに適した素直な波形です。"),
                ("WRV（上ヒゲ拒絶圧力 / 下ヒゲ支持力）", "直近12本のローソク足における上ヒゲと下ヒゲの長さを出来高で加重平均した指標です。上ヒゲ圧力が高い（45以上）銘柄は高値圏で強い利益確定売り（寄り天・天井打ち）が出ている危険サインです。", "【数値の目安】買い狙い時は『上ヒゲ圧力 45未満』が合格条件です。"),
                ("時間帯補正RVOL・日次RSα・30分イントラデイRS", "時間帯補正RVOLは『今日の朝〜現在までの累積出来高』を『過去数日の同じ時刻までの平均出来高』と比較した真の出来高倍率です。日次RSαと30分RSは、日経平均やS&P500（または市場中央値）に対してどれだけ強くアウトパフォーム（逆行高）しているかを示します。", "【数値の目安】RVOL 1.2倍以上・30分RS +0.8%以上は資金が集中している主役銘柄の証です。"),
                ("CVaR(99%)・YZ年率Vol・ケリー基準（Kelly %）", "CVaR(99%)は最悪1%の急落ケースにおける平均損失率、YZ年率Volは窓開け（ギャップ）も考慮したヤン・チャン方式の年率ボラティリティです。これらと勝率・ペイオフレシオから数学的に最適な資金配分比率（ケリー基準）と推奨株数を自動算出します。", "【実戦の目安】1トレードの許容リスク（初期設定2%）以内に収まるよう推奨ロットが自動調整されます。")
            ]
        },
        {
            "cat_id": "verify",
            "tab": "📈 5. リークフリー検証テーブルの見方",
            "items": [
                ("完全リークフリー検証とは？", "『前日までのデータだけで売買シグナルを判定し、翌営業日の確定後次バー始値＋不利な1ティックスリッページ＋往復取引コストを差し引いて損益を検証する』厳格なバックテスト方式です。未来のカンニング（ルックアヘッドバイアス）を完全に排除しています。", "【見送り(NO TRADE)】条件を満たさない日は無理にエントリーせず見送りとして記録されます。"),
                ("実質勝率・PF（プロフィットファクター）・SQNスコア", "①実質勝率は建値撤退を除いた勝ちトレード比率。②PF（総利益÷総損失）は1.0以上でプラス収益、1.5以上で優秀、2.0以上で極めて優秀です。③SQN（System Quality Number）はトレードの安定性を示す指標で、1.6以上なら良好、2.5以上なら非常に安定したエッジがあることを示します。", "【注意】直近検証で勝率45%未満またはPF 0.95未満の銘柄は自動でGrade-Cに降格し注意喚起されます。"),
                ("+1.3R 35%分割利確 ＆ 建値ロックルール", "エントリーから損切り幅の1.3倍の含み益（+1.3R）に到達した瞬間、保有株数の35%を利確して利益を確保し、残り65%の逆指値（損切りライン）を買値（建値＋コスト）まで引き上げるプロのリスク管理手法です。これにより残りの玉で大きなトレンドの伸びを安全に狙えます。", "【SCRATCH（建値撤退）】分割利確後に建値ロックで決済された場合などの微益・微損撤退を指します。")
            ]
        },
        {
            "cat_id": "guide",
            "tab": "🏛️ 6. 5名の監査官＆各機能ガイド",
            "items": [
                ("5名のプロフェッショナル・クオンツ監査官の役割", "🔥 IGNIS（短期モメンタム・OR15初動執行） / 📐 TECHNOS（3階層MTF・LVN/HVN・OB構造解析） / 👁️ SENTINEL（しこり壁・VWAP+2σ過熱・悪材料監査） / 🛡️ AEGIS（リークフリー検証・SQN・ケリー資金管理） / 👑 NEXUS（5条件ゲート最終裁定統括）の5名が多角的に銘柄を監査します。", "【質問投下機能】各銘柄の合議ボックス下部の入力欄から、気になる点や売買相談を直接質問できます。"),
                ("🎟️ 直近IPO・グロース実測分析タブの使い方", "取引所一次情報(JPX/SEC EDGAR)・Yahoo Finance Search/yfinance実売買データ・金融ポータル・日英ニュースの4系統マルチソースでクロス検証し、上場予定・承認企業と既上場IPOサバイバル銘柄を自動振り分け表示します。", "【実戦のコツ】上場後75〜105日・165〜195日はVC等のロックアップ解除売りに注意が必要です。"),
                ("📋 監視シート（相関リスク診断）＆ 📓 トレード日誌AI監査", "監視シートに2銘柄以上登録すると、直近60日の値動き相関係数とセクター集中度を自動計算し、同一テーマ偏重による同時被弾リスクを警告します。また、各銘柄カードの『📓 日誌』を押すとトレード日誌に保存され、決済後にAEGIS＆SENTINELが100点満点で規律採点を行います。", "【活用法】毎日の振り返りに使うことで、高値掴みや損切り遅れの癖を客観的に改善できます。")
            ]
        }
    ]

    total_hits = 0
    for sec in manual_sections:
        matched_items = []
        for title_s, desc_s, tip_s in sec["items"]:
            if not q_kw or (q_kw in title_s.lower() or q_kw in desc_s.lower() or q_kw in tip_s.lower()):
                matched_items.append((title_s, desc_s, tip_s))
        if not matched_items: continue
        total_hits += len(matched_items)
        with st.expander(f"{sec['tab']} （{len(matched_items)}項目）", expanded=True):
            for title_s, desc_s, tip_s in matched_items:
                st.markdown(
                    f'<div class="manual-card">'
                    f'<div style="font-size:13.5px;font-weight:800;color:#38bdf8;margin-bottom:4px;">{html.escape(title_s)}</div>'
                    f'<div style="font-size:12px;color:#e2e8f0;line-height:1.68;">{html.escape(desc_s)}</div>'
                    f'<div style="font-size:11.5px;color:#6ee7b7;background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.32);border-radius:6px;padding:5px 9px;margin-top:6px;font-weight:700;">{html.escape(tip_s)}</div>'
                    f'</div>',
                    unsafe_allow_html=True
                )
    if total_hits == 0:
        st.warning(f"「{html.escape(q_kw)}」に一致する用語が見つかりませんでした。別のキーワードでお試しください。")

    st.button("⬅️ メイン画面に戻る", key="manual_back_bottom", use_container_width=True, type="primary", on_click=_cb_open_page, args=("TOP",))
    render_disclaimer_footer()

with st.sidebar:
    cu = st.session_state.get("authenticated_user", "")
    adm_c_sb = ADMIN_EMAIL.strip().lower()
    is_admin_user = bool(adm_c_sb and cu == adm_c_sb)
    if cu:
        role_badge = "👑 MASTER ADMIN" if is_admin_user else "⚛️ MEMBER SESSION ACTIVE"
        st.markdown(f'<div class="sidebar-section-card"><div class="sidebar-header-badge">{role_badge}</div><div style="color:#f8fafc;font-size:12px;font-weight:700;">会員: {html.escape(cu)}</div></div>', unsafe_allow_html=True)
    st.button("📖 説明書・用語＆アルゴリズム辞典を開く", key="sidebar_open_manual_btn", use_container_width=True, type="primary", on_click=_cb_open_page, args=("MANUAL",))
    if is_admin_user:
        st.button("🖥️ 統合管理コントロールセンター起動", use_container_width=True, on_click=_cb_open_page, args=("ADMIN",))

    with st.expander("🎯 投資スタイル ＆ 3大コア・エンジン選択", expanded=True):
        style_list = ["⚡ デイトレード (前場・後場の波及を狙う)", "🚀 スキャルピング (秒〜分単位のモメンタム)", "📈 スイングトレード (数日〜数週間のトレンド)", "💎 バイ＆ホールド (中長期・IPO分散投資)"]
        cur_style_saved = st.session_state.get("investment_style_choice", style_list[0])
        if "_prev_style_for_council" not in st.session_state:
            st.session_state["_prev_style_for_council"] = cur_style_saved
        idx = style_list.index(cur_style_saved) if cur_style_saved in style_list else 0
        investment_style = st.selectbox("トレードスタイル", style_list, index=idx, key="investment_style_choice")
        if investment_style != st.session_state.get("_prev_style_for_council"):
            st.session_state["council_threads"] = {}
            st.session_state["council_meta"] = {}
            st.session_state["_prev_style_for_council"] = investment_style
        st.caption(f"選択中: **{investment_style.split(' ')[1]}**")
        st.markdown("<hr style='margin:8px 0; border-color:rgba(56,189,248,0.2);'><b>3大コア・エンジン（週足10Y×日足2Y×5分足60D連動）</b>", unsafe_allow_html=True)
        BOOST_MAP = {"⚛️ 量子ボラティリティ＆BBスクイーズ突破 (WKB・位相・Exp-Ratio)": "core_vol", "🏛️ 機関ミクロ需給＆ステルス吸収 (Kyle-λ・Hurst・BVC-VPIN・CLV)": "core_inst", "🔥 初動モメンタム＆ヒゲ拒絶スパイク (時間帯RVOL・Vol-Spike・WRV・報道熱量)": "core_mom"}
        ac_b = {k for l, k in BOOST_MAP.items() if st.checkbox(l, value=st.session_state.get(f"chk_{k}", True), key=f"chk_{k}")}
        if not ac_b: ac_b = {"core_vol", "core_inst", "core_mom"}
        st.markdown("<hr style='margin:8px 0; border-color:rgba(56,189,248,0.2);'><b>🔋 無料API枠保護設定</b>", unsafe_allow_html=True)
        api_saver_mode = st.checkbox("節約モード：AI合議はボタン押下時のみ生成する", value=bool(st.session_state.get("chk_api_saver_mode", True)), key="chk_api_saver_mode")

    with st.expander("💰 資金管理＆選抜フィルタ", expanded=False):
        if "total_capital_input" not in st.session_state:
            st.session_state["total_capital_input"] = int(user_saved_prefs.get("total_capital", 1000000))
        if "risk_tolerance_input" not in st.session_state:
            st.session_state["risk_tolerance_input"] = float(user_saved_prefs.get("risk_tolerance_pct", 2.0))
        if "survival_cut_input" not in st.session_state:
            st.session_state["survival_cut_input"] = int(user_saved_prefs.get("survival_cut_pct", 75))
        total_capital = st.number_input("総投資資金 (円)", min_value=10000, max_value=1000000000, step=50000, key="total_capital_input")
        risk_tolerance_pct = st.slider("1トレード許容リスク (%)", 0.5, 5.0, step=0.5, key="risk_tolerance_input")
        survival_cut_pct = st.slider("選抜合格率 (%)", 40, 100, step=5, key="survival_cut_input")

    if cu:
        prefs_payload = {"investment_style": investment_style, "active_boosts": sorted(list(ac_b)), "total_capital": int(total_capital), "risk_tolerance_pct": float(risk_tolerance_pct), "survival_cut_pct": int(survival_cut_pct), "api_saver_mode": bool(api_saver_mode)}
        prefs_hash = hashlib.md5(json.dumps({"user": cu, "prefs": prefs_payload}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if st.session_state.get("_last_saved_prefs_hash") != prefs_hash:
            save_user_prefs(cu, prefs_payload)
            st.session_state["_last_saved_prefs_hash"] = prefs_hash

    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("🚪 ログアウト", use_container_width=True):
        cu_l, db_l = st.session_state.get("authenticated_user"), load_mem()
        if cu_l in db_l:
            db_l[cu_l]["last_seen_ts"] = 0
            db_l[cu_l]["tok_ver"] = int(db_l[cu_l].get("tok_ver", 0)) + 1
            db_set("mem", db_l, sync_supabase=True)
        st.session_state["authenticated_user"] = None
        st.session_state["_pending_clear_auth"] = True
        st.session_state["_pending_persist_auth"] = None
        st.session_state["_last_persisted_auth_tok"] = ""
        for _qk in ("u", "t", "page", "code", "style", "dtok", "ot_u", "ot_e", "ot_s"): st.query_params.pop(_qk, None)
        st.rerun()

def _render_factor_ablation_audit_expander():
    """【L】管理画面用：ファクター寄与分布・Rank IC・アブレーション＆3本並列検証監査 + QuantG自動重み + ALPHA FORGE TOP5実績"""
    with st.expander("🧪 ファクター寄与・Rank IC・自動重み補正＆TOP5フォワード実績", expanded=False):
        pool_items = []
        for k_s, v_s in st.session_state.items():
            if str(k_s).startswith("pool_v28_full_") and isinstance(v_s, tuple) and len(v_s) == 2 and isinstance(v_s[1], list):
                pool_items = v_s[1]
                break
        if pool_items:
            f_keys = [
                "base_tech_score", "daily_trend_score", "long_10y_score",
                "core_vol_score", "core_inst_score", "core_mom_score",
                "style_fit_bonus", "vwap_band_adj", "rvol_penalty",
                "news_catalyst_adj", "ft_bonus", "sector_mom_adj",
                "pre_bayes_expect", "emp_implied_expect", "bayes_w",
                "q_fft_diag", "daily_cvar99",
            ]
            rows_f = ""
            for fk in f_keys:
                vals = []
                ic_pairs = []
                for it in pool_items:
                    fr = it.get("factor_raw")
                    if isinstance(fr, dict) and fr.get(fk) is not None:
                        try:
                            fv = float(fr[fk])
                            if math.isfinite(fv):
                                vals.append(fv)
                                ft_it = it.get("forward_test") or {}
                                if int(ft_it.get("total_days", 0)) >= 3 and it.get("ev_r") is not None:
                                    ev_v = float(it["ev_r"])
                                    if math.isfinite(ev_v):
                                        ic_pairs.append((fv, ev_v))
                        except Exception:
                            pass
                if vals:
                    ic_disp = "-"
                    if len(ic_pairs) >= 8:
                        try:
                            s_x = pd.Series([p[0] for p in ic_pairs]).rank()
                            s_y = pd.Series([p[1] for p in ic_pairs]).rank()
                            ic_v = float(s_x.corr(s_y))
                            if math.isfinite(ic_v):
                                ic_disp = f"{ic_v:+.3f}" + (" (剪定候補)" if abs(ic_v) < 0.05 else "")
                        except Exception:
                            ic_disp = "-"
                    rows_f += (
                        f"<tr><td><b>{html.escape(fk)}</b></td>"
                        f"<td style='font-family:monospace;'>{len(vals)}</td>"
                        f"<td style='font-family:monospace;'>{float(np.mean(vals)):+.2f}</td>"
                        f"<td style='font-family:monospace;'>{float(np.std(vals)):.2f}</td>"
                        f"<td style='font-family:monospace;'>{float(np.min(vals)):+.2f} 〜 {float(np.max(vals)):+.2f}</td>"
                        f"<td style='font-family:monospace;'>{html.escape(ic_disp)}</td></tr>"
                    )
            if rows_f:
                st.markdown(
                    f'<div class="admin-table-container"><table class="admin-table">'
                    f'<thead><tr><th>ファクター生値キー</th><th>N</th><th>平均</th><th>標準偏差</th><th>最小〜最大</th><th>IC (N>=8)</th></tr></thead>'
                    f'<tbody>{rows_f}</tbody></table></div>',
                    unsafe_allow_html=True,
                )
        else:
            st.caption("ℹ️ メイン画面のプール評価後にファクター寄与分布が表示されます。")

        af_w = load_auto_factor_weights()
        st.markdown(
            f'<div style="margin-top:8px;background:rgba(15,23,42,0.85);border:1px solid rgba(56,189,248,0.3);border-radius:7px;padding:7px 10px;font-size:11px;font-family:\'JetBrains Mono\',monospace;">'
            f'🧬 QuantG 自動ファクター重み (N={af_w.get("sample_n",0)} / 更新:{html.escape(af_w.get("updated_at","-"))}): '
            f'Vol=<b>{af_w.get("core_vol",1.0):.2f}</b> / Inst=<b>{af_w.get("core_inst",1.0):.2f}</b> / Mom=<b>{af_w.get("core_mom",1.0):.2f}</b> / 1D=<b>{af_w.get("daily_1d",1.0):.2f}</b> / 10Y=<b>{af_w.get("weekly_10y",1.0):.2f}</b>'
            f'</div>',
            unsafe_allow_html=True,
        )

        af_stats = db_get("daily_top5_verify_stats", {})
        if isinstance(af_stats, dict) and int(af_stats.get("n_days", 0)) > 0:
            st.markdown(
                f'<div style="margin-top:6px;background:rgba(15,23,42,0.85);border:1px solid rgba(250,204,21,0.35);border-radius:7px;padding:7px 10px;font-size:11px;font-family:\'JetBrains Mono\',monospace;">'
                f'📌 ALPHA FORGE 毎朝TOP5答え合わせ (N={int(af_stats.get("n_days",0))}日): '
                f'勝率=<b>{float(af_stats.get("win_rate_pct",0.0)):.1f}%</b> / 平均リターン=<b>{float(af_stats.get("avg_ret_pct",0.0)):+.2f}%</b> / 累計=<b>{float(af_stats.get("cum_ret_pct",0.0)):+.2f}%</b>'
                f'</div>',
                unsafe_allow_html=True,
            )

        pwf = db_get("last_portfolio_wf_stats", {})
        if isinstance(pwf, dict) and int(pwf.get("n_trades", 0)) > 0:
            st.markdown(
                f'<div style="margin-top:8px;background:rgba(15,23,42,0.85);border:1px solid rgba(16,185,129,0.35);border-radius:7px;padding:8px 10px;font-size:11.5px;font-family:\'JetBrains Mono\',monospace;">'
                f'ユニバース全体ポートフォリオ検証 (N={int(pwf.get("n_trades",0))}): '
                f'勝率=<b>{float(pwf.get("win_rate_pct",0.0)):.1f}%</b> ｜ '
                f'期待R=<b>{float(pwf.get("expectancy_r",0.0)):+.2f}R</b> ｜ '
                f'PF(R)=<b>{float(pwf.get("pf_r",0.0)):.2f}</b> ｜ '
                f'累計=<b>{float(pwf.get("total_r",0.0)):+.2f}R</b> ｜ '
                f'最大DD=<b>{float(pwf.get("max_dd_r",0.0)):.2f}R</b> ｜ '
                f'Sharpe=<b>{float(pwf.get("sharpe_r",0.0)):.2f}</b> ｜ '
                f'Sortino=<b>{float(pwf.get("sortino_r",0.0)):.2f}</b> ｜ '
                f'Calmar=<b>{float(pwf.get("calmar_r",0.0)):.2f}</b>'
                f'</div>',
                unsafe_allow_html=True,
            )

        v_idx = db_get("dd_ledger_verify_index", [])
        if isinstance(v_idx, list) and v_idx:
            v_3 = [r for r in v_idx if isinstance(r, dict) and r.get("err_lab") is not None and r.get("err_dd") is not None]
            if v_3:
                mae_u = float(np.mean([float(r.get("err_unified", r.get("err_pct", 0.0))) for r in v_3]))
                mae_l = float(np.mean([float(r["err_lab"]) for r in v_3]))
                mae_d = float(np.mean([float(r["err_dd"]) for r in v_3]))
                w_u = sum(1 for r in v_3 if r.get("winner") == "UNIFIED")
                w_l = sum(1 for r in v_3 if r.get("winner") == "LAB")
                w_d = sum(1 for r in v_3 if r.get("winner") == "DD")
                st.markdown(
                    f'<div style="margin-top:8px;background:rgba(15,23,42,0.85);border:1px solid rgba(56,189,248,0.3);border-radius:7px;padding:8px 10px;font-size:11.5px;font-family:\'JetBrains Mono\',monospace;">'
                    f'3本並列検証 (N={len(v_3)}): '
                    f'統合MAE=<b>{mae_u:.2f}%</b> ({w_u}勝) ｜ '
                    f'LAB単独MAE=<b>{mae_l:.2f}%</b> ({w_l}勝) ｜ '
                    f'DD単独MAE=<b>{mae_d:.2f}%</b> ({w_d}勝)'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.caption(f"ℹ️ dd_ledger_verify_index は {len(v_idx)} 件ありますが、3本並列検証（LAB単独・DD単独揃い）はまだ蓄積中です。")
        else:
            st.caption("ℹ️ 3本並列検証インデックス（dd_ledger_verify_index）はまだ蓄積中です。")

def render_admin_control_center():
    adm_c_page = ADMIN_EMAIL.strip().lower()
    st.markdown("### 👑 統合管理コントロールセンター (MASTER TERMINAL)")
    st.button("⬅️ メイン画面に戻る", use_container_width=True, type="primary", on_click=_cb_open_page, args=("TOP",))
    db_dd_chk = load_mem()
    dd_wait_cnt = sum(1 for u in db_dd_chk.values() if u.get("deep_dive_status") == "pending")
    tab_gemini_sys, tab_users, tab_employment, tab_apply_wait, tab_dd_wait, tab_error_logs = st.tabs([
        "🔑 Gemini / moomoo API・システム設定",
        "👥 会員情報管理",
        "🧠 クオンツエンジン稼働状態＆データ整合性監査",
        "📩 会員申し込み審査",
        f"🔥 ディープサーチ申請待ち ({dd_wait_cnt})",
        "⚠️ システムエラーログ"
    ])
    with tab_gemini_sys:
        has_sec_secret = storage_kv.is_secret_key_persistent()
        has_sb_secret = bool(_get_supabase_config()[0])
        if not has_sec_secret:
            st.warning("⚠️ **SECRET_KEY が `st.secrets` / 環境変数に固定されていません。** コンテナ再起動時に暗号化済みAPIキーや会員トークンが復号できなくなる恐れがあります。Streamlit Cloud の Secrets に `SECRET_KEY` を設定することを強く推奨します。")
        sb_st_adm = storage_kv.get_supabase_status()
        sb_ok_t = str(sb_st_adm.get("last_ok_at") or "-")
        sb_err_t = str(sb_st_adm.get("last_err_at") or "-")
        sb_err_m = str(sb_st_adm.get("last_err") or "")
        st.caption(f"🛡️ 永続化ステータス: SECRET_KEY={'🟢 st.secrets固定済' if has_sec_secret else '🟡 ローカル自動生成'} ｜ 外部永続DB(Supabase)={'🟢 永続化ON (kv_store同期中)' if has_sb_secret else '🟡 ローカルSQLite一時保存モード'}")
        if has_sb_secret:
            sb_detail_col = "#fca5a5" if sb_err_m else "#6ee7b7"
            sb_err_html = f'<br><span style="color:#fca5a5;">直近エラー ({html.escape(sb_err_t)}): {html.escape(sb_err_m)}</span>' if sb_err_m else ""
            st.markdown(f'<div style="background:rgba(15,23,42,0.85);border:1px solid {sb_detail_col};border-radius:6px;padding:6px 10px;font-size:11px;margin-bottom:8px;font-family:\'JetBrains Mono\',monospace;">Supabase最終成功: <b style="color:#6ee7b7;">{html.escape(sb_ok_t)}</b>{sb_err_html}</div>', unsafe_allow_html=True)
        st.markdown("#### 🔵 Google Gemini API 暗号化設定")
        gem_cur = load_gemini_cfg(); cur_m, cur_k = gem_cur.get("model", "gemini-3-flash-preview"), gem_cur.get("api_key", "")
        show_plain_key = st.checkbox("👁️ APIキーを平文表示して確認する", value=False, key="chk_show_gem_key")
        in_gem_key = sanitize_api_key(st.text_input("🔑 Google Gemini API Key (AQ.〜 または AIza〜)", value=cur_k, type="default" if show_plain_key else "password", key="admin_gem_key_input"))
        in_gem_mod = st.selectbox("🧠 デフォルト Gemini モデル選択", GEMINI_MODELS, index=GEMINI_MODELS.index(cur_m) if cur_m in GEMINI_MODELS else 0, format_func=lambda m: GEMINI_MODEL_DISPLAY_NAMES.get(m, m), key="admin_gem_mod_select")
        col_g1, col_g2 = st.columns([1, 1])
        if col_g1.button("💾 Gemini API設定を暗号化保存", type="primary", use_container_width=True):
            save_llm_encrypted(in_gem_mod, in_gem_key); st.session_state["council_threads"] = {}; st.session_state["council_meta"] = {}; st.session_state["news_ai_deep_cache"] = {}; st.success("✅ Gemini API設定を暗号化保存しました。")
        if col_g2.button("⚡ Gemini API 接続テスト実行", use_container_width=True):
            with st.spinner("接続テスト実行中..."):
                ok, t_msg = test_single_llm_api(in_gem_mod, in_gem_key)
                if ok: save_llm_encrypted(in_gem_mod, in_gem_key); st.session_state["council_threads"] = {}; st.session_state["council_meta"] = {}; st.session_state["news_ai_deep_cache"] = {}; st.success(f"✅ {t_msg}")
                else: st.error(f"❌ 接続テスト失敗:\n{t_msg}")

        st.markdown("<hr style='margin:14px 0; border-color:rgba(56,189,248,0.25);'><h4>🐂 moomoo証券 API 暗号化設定（日米リアルタイム優先連携 ／ 自動売買は保留）</h4>", unsafe_allow_html=True)
        mm_cur = load_moomoo_cfg()
        st.caption("🔒 取引パスコード（暗証番号）は一切登録不要です。日本株・米国株ともに moomoo リアルタイム情報を優先利用し、エラーや権限不足時は yfinance へ自動フォールバックします。")
        in_mm_ak = st.text_input("🔑 moomoo AppKey ID (MOOMOO_APP_KEY)", value=mm_cur.get("app_key", ""), type="password", key="admin_mm_ak_input")
        in_mm_pk = st.text_area("🔐 moomoo Private Key PEM全文 (MOOMOO_PRIVATE_KEY)", value=mm_cur.get("private_key", ""), height=95, key="admin_mm_pk_input", placeholder="-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----")
        in_mm_url = st.text_input("🌐 REST Base URL", value=mm_cur.get("base_url", "https://webapi.moomoo.com"), key="admin_mm_url_input")
        mb1, mb2, mb3 = st.columns([1, 1, 1])
        if mb1.button("💾 moomoo API設定を暗号化保存", use_container_width=True):
            ok_sv_m = save_moomoo_encrypted(in_mm_ak, in_mm_pk, True, in_mm_url)
            if not ok_sv_m:
                st.warning("⚠️ Supabase同期に失敗した可能性があります（ローカルSQLiteのみ保存済）。")
            st.success("✅ moomoo AppKey / 秘密鍵を暗号化保存し、moomoo・プール関連キャッシュを即時リセットしました。")
        if mb2.button("⚡ moomoo API 接続テスト実行", use_container_width=True):
            with st.spinner("moomoo WebAPI (Ed25519署名) 接続テスト中..."):
                ok_m, msg_m = test_moomoo_readonly_api(in_mm_ak, in_mm_pk, in_mm_url)
                if ok_m:
                    ok_sv_m = save_moomoo_encrypted(in_mm_ak, in_mm_pk, True, in_mm_url)
                    if not ok_sv_m:
                        st.warning("⚠️ Supabase同期に失敗した可能性があります（ローカルSQLiteのみ保存済）。")
                    st.success(f"✅ {msg_m}")
                else:
                    st.error(f"❌ 接続テスト失敗: {msg_m}")
        if mb3.button("🔍 v1利用可能機能を一括プローブ", use_container_width=True):
            with st.spinner("全9エンドポイントの疎通・権限を一括診断中..."):
                st.session_state["mm_probe_results"] = probe_moomoo_v1_capabilities(in_mm_ak, in_mm_pk, in_mm_url)

        probe_res = st.session_state.get("mm_probe_results")
        if isinstance(probe_res, list) and probe_res:
            p_rows = "".join([
                f"<tr><td><b>{html.escape(str(pr.get('name','')))}</b></td>"
                f"<td style='font-family:monospace;font-size:10.5px;'>{html.escape(str(pr.get('endpoint','')))}</td>"
                f"<td><b>{html.escape(str(pr.get('status','')))}</b></td>"
                f"<td style='font-size:10.5px;color:#cbd5e1;'>{html.escape(str(pr.get('detail','')))}</td></tr>"
                for pr in probe_res
            ])
            st.markdown(
                f'<div class="admin-table-container" style="margin-top:8px;margin-bottom:8px;"><table class="admin-table">'
                f'<thead><tr><th>機能名</th><th>エンドポイント</th><th>疎通結果</th><th>詳細 / 応答構造</th></tr></thead>'
                f'<tbody>{p_rows}</tbody></table></div>',
                unsafe_allow_html=True,
            )

        mm_diag_snap = moomoo_client.get_moomoo_diag_snapshot()
        mm_cb_snap = moomoo_client.get_moomoo_cb_snapshot()
        if mm_diag_snap:
            diag_lines = "".join([
                f'<div style="font-family:\'JetBrains Mono\',monospace;font-size:11px;padding:3px 0;border-bottom:1px solid rgba(148,163,184,0.12);">'
                f'{"🟢" if v.get("ok") else "🔴"} <b>{html.escape(k)}</b> <span style="color:#94a3b8;">[{html.escape(v.get("time",""))}]</span>: '
                f'<span style="color:{"#6ee7b7" if v.get("ok") else "#fca5a5"};">{html.escape(v.get("detail",""))}</span></div>'
                for k, v in mm_diag_snap.items()
            ])
        else:
            diag_lines = '<div style="font-size:11px;color:#94a3b8;">まだmoomoo APIリクエスト履歴はありません（相場・ニュース取得時に自動記録されます）。</div>'
        cb_note_html = f'<div style="font-size:10.5px;color:#fde047;margin-top:4px;">⏸️ サーキットブレーカー自動遮断中: {html.escape(", ".join(f"{k}(残{sec}s)" for k, sec in mm_cb_snap.items()))}</div>' if mm_cb_snap else ""
        st.markdown(
            f'<div style="background:rgba(15,23,42,0.88);border:1px solid rgba(56,189,248,0.32);border-left:3px solid #38bdf8;border-radius:7px;padding:8px 11px;margin-top:8px;">'
            f'<div style="font-size:11.5px;font-weight:800;color:#7dd3fc;margin-bottom:4px;">📡 moomoo API リアルタイム稼働診断</div>'
            f'{diag_lines}{cb_note_html}</div>',
            unsafe_allow_html=True,
        )

        st.markdown("<hr style='margin:14px 0; border-color:rgba(56,189,248,0.25);'><h4>📧 SMTPメール通知サーバー設定</h4>", unsafe_allow_html=True)
        smtp_cur = load_smtp()
        with st.form("admin_smtp_form"):
            sc1, sc2 = st.columns(2)
            s_user, s_pass = sc1.text_input("SMTP ユーザー", value=smtp_cur.get("smtp_user", ADMIN_EMAIL)), sc2.text_input("SMTP パスワード", value=smtp_cur.get("smtp_pass", ""), type="password")
            sc3, sc4 = st.columns([3, 1])
            s_srv, s_port = sc3.text_input("SMTP サーバーホスト", value=smtp_cur.get("smtp_server", "smtp.mail.yahoo.co.jp")), sc4.number_input("ポート番号", min_value=1, max_value=65535, value=int(smtp_cur.get("smtp_port", 465)))
            if st.form_submit_button("💾 SMTPメール設定を保存", use_container_width=True): save_smtp(s_user, s_pass, s_srv, int(s_port)); st.success("✅ SMTP設定を保存しました。")
        st.markdown("<hr style='margin:14px 0; border-color:rgba(56,189,248,0.25);'><h4>⚔️ 市場サバイバル入れ替え戦ログ</h4>", unsafe_allow_html=True)
        disc_aud_adm = db_get("last_discovery_audit", {})
        if isinstance(disc_aud_adm, dict) and disc_aud_adm:
            st.caption(f"📡 直近全市場スキャン実測 ({disc_aud_adm.get('time','-')}): moomoo {disc_aud_adm.get('mm_screener_cnt',0)}件 / 東証ランキング {disc_aud_adm.get('jp_rank_cnt',0)}件 / 米国スクリーナー {disc_aud_adm.get('us_screener_cnt',0)}件 / 日米ニュース {disc_aud_adm.get('rss_cnt',0)}件 / シード補完 {disc_aud_adm.get('seed_cnt',0)}件")
        surv_logs = db_get("market_survival_logs", [])
        if surv_logs:
            for sl in surv_logs[:20]: st.markdown(f'<div style="background:rgba(15,23,42,0.85);border-left:3px solid #f59e0b;padding:6px 10px;margin-bottom:6px;border-radius:4px;font-size:11.5px;"><span style="color:#94a3b8;font-size:10px;">{html.escape(sl.get("time",""))}</span><br><span style="color:#f8fafc;">{html.escape(sl.get("msg",""))}</span></div>', unsafe_allow_html=True)
        else: st.info("現在記録されている入れ替え戦ログはありません。")
    with tab_users:
        st.markdown("#### 📋 登録済み会員一覧")
        st.caption("🛡️ 端末識別・なりすまし検知の技術仕様:（※HTTPヘッダー環境ハッシュ＆日次HMACトークン照合）によりアクセス整合性を管理しています（ハードウェア生体認証ではありません）。")
        db_m, sec_m = load_mem(), load_sec()
        rows = ""
        for em, u in list(db_m.items())[:200]:
            dd_ok_u = (adm_c_page and em == adm_c_page) or (u.get("deep_dive_status") == "approved") or bool(u.get("deep_dive_allowed", False))
            dd_lbl = "<span style='color:#10b981;font-weight:800;'>🔥 許可済</span>" if dd_ok_u else ("<span style='color:#fde047;font-weight:800;'>⏳ 申請中</span>" if u.get("deep_dive_status") == "pending" else "<span style='color:#64748b;'>🔒 未許可</span>")
            rows += f"<tr><td><b>{html.escape(u.get('name',''))}</b></td><td>{html.escape(em)}</td><td style='color:#38bdf8;font-family:monospace;'>{html.escape(u.get('passcode','-'))}</td><td>{dd_lbl}</td><td style='color:#fde047;font-family:monospace;'>{html.escape(u.get('fp','-'))}</td><td>{html.escape(u.get('applied_at','-'))}</td><td><span style='color:{'#10b981' if u.get('status')=='approved' else ('#ef4444' if u.get('status')=='banned' else '#f59e0b')}'><b>{html.escape(u.get('status',''))}</b></span></td></tr>"
        st.markdown(f'<div class="admin-table-container"><table class="admin-table"><thead><tr><th>お名前</th><th>メールアドレス</th><th>専用パスコード</th><th>DD権限</th><th>環境ハッシュ(FP)</th><th>登録日</th><th>状態</th></tr></thead><tbody>{rows}</tbody></table></div>', unsafe_allow_html=True)
        spoof_logs = sec_m.get("spoof_logs", [])
        if spoof_logs:
            st.markdown("##### 🚨 なりすまし検知・BAN遮断ログ（※HTTPヘッダー環境ハッシュ＆日次HMACトークン照合）")
            s_rows = "".join([f"<tr><td>{html.escape(sl.get('time','-'))}</td><td>{html.escape(sl.get('action','-'))}</td><td>{html.escape(sl.get('input_email','-'))}</td><td style='font-family:monospace;color:#fde047;'>{html.escape(sl.get('fp','-'))}</td><td>{html.escape(sl.get('reason','-'))}</td></tr>" for sl in spoof_logs[:30]])
            st.markdown(f'<div class="admin-table-container"><table class="admin-table"><thead><tr><th>日時</th><th>検知種別（※HTTPヘッダー環境ハッシュ＆日次HMACトークン照合）</th><th>入力メール</th><th>環境ハッシュ(FP)</th><th>詳細理由</th></tr></thead><tbody>{s_rows}</tbody></table></div>', unsafe_allow_html=True)
        target_em = st.selectbox("操作対象会員を選択", list(db_m.keys()))
        if target_em and (not adm_c_page or target_em != adm_c_page):
            u_status = db_m[target_em].get("status", ""); b1, b2, b3, b4 = st.columns(4)
            if u_status == "approved":
                if b1.button("⏸️ 一時停止", use_container_width=True): db_m[target_em]["status"] = "suspended"; db_set("mem", db_m, sync_supabase=True); st.rerun()
            elif b1.button("▶️ 利用再開", use_container_width=True): db_m[target_em]["status"] = "approved"; db_set("mem", db_m, sync_supabase=True); st.rerun()
            if b2.button("🚫 永久BAN", use_container_width=True):
                db_m[target_em]["status"] = "banned"; now_s = now_jst().strftime("%Y-%m-%d %H:%M:%S")
                fp_v = db_m[target_em].get("fp"); rhfp_v = db_m[target_em].get("raw_hfp")
                if fp_v and fp_v != "-" and fp_v != rhfp_v:
                    sec_m.setdefault("banned_fps", {})[fp_v] = {"email": target_em, "banned_at": now_s, "reason": "管理者強制永久BAN（※HTTPヘッダー環境ハッシュ＆日次HMACトークン照合）"}
                sec_m.setdefault("banned_emails", {})[target_em] = {"banned_at": now_s, "orig": target_em}; db_set("mem", db_m, sync_supabase=True); db_set("sec", sec_m, sync_supabase=True); st.rerun()
            if b3.button("🗑️ 完全削除", use_container_width=True): del db_m[target_em]; db_set("mem", db_m, sync_supabase=True); st.rerun()
            dd_is_ok = (db_m[target_em].get("deep_dive_status") == "approved") or bool(db_m[target_em].get("deep_dive_allowed", False))
            if b4.button("🔥 DD取消" if dd_is_ok else "🔓 DD許可", use_container_width=True):
                db_m[target_em]["deep_dive_status"] = "none" if dd_is_ok else "approved"
                db_m[target_em]["deep_dive_allowed"] = not dd_is_ok
                db_set("mem", db_m, sync_supabase=True); st.rerun()
    with tab_employment:
        st.markdown("#### 🧠 クオンツエンジン稼働状態＆データ整合性監査")
        audit_m = _compute_real_audit_metrics(); h_col = "#10b981" if audit_m["health_score"] >= 90 else ("#fde047" if audit_m["health_score"] >= 75 else "#ef4444")
        gem_stat_txt = "🟢 Gemini API 接続済 (AIマルチペルソナ合議稼働中)" if audit_m["gem_ok"] else "🟡 Gemini API 未接続 (統計ルールベース精密推論モード稼働中)"
        mm_cfg_e = load_moomoo_cfg()
        mm_stat_txt = "🟢 moomoo WebAPI 接続済 (日米リアルタイム優先)" if (mm_cfg_e.get("app_key") and mm_cfg_e.get("private_key")) else "🟡 moomoo API 未設定 (yfinance＋RSS標準モード)"
        sb_stat_txt = "🟢 Supabase正常" if audit_m.get("sb_ok") else (f"🔴 Supabase異常 ({audit_m.get('sb_last_err','')})" if audit_m.get("sb_last_err") else "🟡 Supabase未設定(SQLiteのみ)")
        legacy_note = f" / 旧台帳:{audit_m.get('legacy_ledger_entries',0)}件" if audit_m.get("legacy_ledger_entries", 0) > 0 else ""
        sb_fwd_s = f"{audit_m.get('sb_ledger_entries', -1)}件" if int(audit_m.get("sb_ledger_entries", -1)) >= 0 else "未取得"
        sb_dd_s = f"{audit_m.get('sb_dd_ledger_entries', -1)}件" if int(audit_m.get("sb_dd_ledger_entries", -1)) >= 0 else "未取得"
        bg_err_n = int(audit_m.get("bg_save_err_cnt", 0))
        bg_err_html = f' ｜ <b style="color:#ef4444;">⚠️ 裏保存エラー: {bg_err_n}件</b>' if bg_err_n > 0 else f' ｜ 裏保存エラー: <b>0件</b>'
        st.markdown(f'<div style="background:rgba(16,185,129,0.12);border:1px solid #38bdf8;padding:10px 14px;border-radius:8px;font-size:12px;margin-bottom:12px;line-height:1.7;">📊 <b>システム整合性スコア:</b> <b style="color:{h_col};">{audit_m["health_score"]}点</b> ｜ <b>LLM推論状態:</b> {gem_stat_txt}<br>🐂 <b>moomooハイブリッド状態:</b> {mm_stat_txt} ｜ <b>永続DB:</b> {html.escape(sb_stat_txt)}<br>📁 <b>リークフリー検証台帳レコード数:</b> <b>SQLite LAB {audit_m["ledger_entries"]}件 / DD {audit_m.get("dd_ledger_entries",0)}件 ｜ Supabase LAB {sb_fwd_s} / DD {sb_dd_s}{legacy_note}</b> ｜ <b>例外ログ件数:</b> <b>{audit_m["err_cnt"]}件</b>{bg_err_html} ｜ <b>対話品質重複ペナルティ:</b> <b>{audit_m["sim_pen"]}pt</b></div>', unsafe_allow_html=True)
        d_col1, d_col2 = st.columns([3.0, 1.4])
        d_col1.warning(f"⚠️ **DELISTED_OR_INVALID_CODES 要手動確認リマインダー**: `{', '.join(sorted(DELISTED_OR_INVALID_CODES))}` の現在の上場・取引ステータスを根拠日付付きで確認し、維持または除外してください。")
        if d_col2.button("🔍 上場ステータスを今すぐyfinance実測確認", key="btn_check_delisted_live", use_container_width=True):
            chk_rows = []
            with st.spinner("yfinance 直近5営業日の実約定データを照会中..."):
                for dc in sorted(DELISTED_OR_INVALID_CODES):
                    try:
                        hdf_d = yf.Ticker(dc).history(period="5d", interval="1d", auto_adjust=True)
                        if hdf_d is not None and not hdf_d.empty and len(hdf_d.dropna(subset=["Close"])) > 0:
                            last_r = hdf_d.dropna(subset=["Close"]).iloc[-1]
                            last_dt = hdf_d.dropna(subset=["Close"]).index[-1].strftime("%Y-%m-%d")
                            chk_rows.append({"code": dc, "status": "🟢 取引データあり", "date": last_dt, "close": f"{float(last_r['Close']):,.1f}", "vol": f"{int(last_r['Volume']):,}"})
                        else:
                            chk_rows.append({"code": dc, "status": "🔴 データなし(廃止/停止候補)", "date": "-", "close": "-", "vol": "0"})
                    except Exception as e_dc:
                        chk_rows.append({"code": dc, "status": f"🟡 取得例外: {type(e_dc).__name__}", "date": "-", "close": "-", "vol": "-"})
            st.session_state["delisted_live_check_res"] = chk_rows
        chk_res = st.session_state.get("delisted_live_check_res")
        if isinstance(chk_res, list) and chk_res:
            cr_html = "".join([f"<tr><td><b>{html.escape(r['code'])}</b></td><td>{html.escape(r['status'])}</td><td style='font-family:monospace;'>{html.escape(r['date'])}</td><td style='font-family:monospace;'>{html.escape(r['close'])}</td><td style='font-family:monospace;'>{html.escape(r['vol'])}</td></tr>" for r in chk_res])
            st.markdown(f'<div class="admin-table-container" style="margin-top:4px;margin-bottom:10px;"><table class="admin-table"><thead><tr><th>コード</th><th>実測ステータス</th><th>最終取引日</th><th>終値</th><th>出来高</th></tr></thead><tbody>{cr_html}</tbody></table></div>', unsafe_allow_html=True)
        _render_factor_ablation_audit_expander()
        st.markdown("##### 🏛️ 5名固定プロフェッショナル・クオンツ監査官プロファイル")
        for ak, av in DEFAULT_AGENTS.items():
            st.markdown(f'<div style="background:rgba(15,23,42,0.88);border:1px solid rgba(56,189,248,0.3);border-left:4px solid #38bdf8;border-radius:6px;padding:8px 12px;margin-bottom:7px;font-size:12px;"><div style="display:flex;justify-content:space-between;align-items:center;"><span style="font-weight:800;color:#f8fafc;font-size:13px;">{html.escape(av["icon"])} {html.escape(av["name"])} <span style="color:#38bdf8;font-size:11px;">[{html.escape(av["role_title"])}]</span></span><span style="background:rgba(16,185,129,0.2);border:1px solid #10b981;color:#6ee7b7;padding:2px 8px;border-radius:4px;font-size:10.5px;font-weight:800;">🟢 常時稼働中</span></div><div style="color:#cbd5e1;margin-top:4px;font-size:11.5px;"><b>専門監査領域:</b> {html.escape(av["good"])}</div><div style="color:#94a3b8;margin-top:2px;font-size:11px;"><b>監査基準・制約:</b> {html.escape(av["bad"])}</div></div>', unsafe_allow_html=True)
    with tab_apply_wait:
        st.markdown("#### 📩 新規会員登録 審査待ちリスト")
        db_all = load_mem(); pending = {em: u for em, u in db_all.items() if u.get("status") == "pending"}
        if pending:
            for pem, pu in list(pending.items()):
                st.markdown(f'<div style="background:rgba(15,23,42,0.85);border:1px solid rgba(56,189,248,0.3);border-radius:8px;padding:10px 14px;margin-bottom:8px;"><b>{html.escape(pu.get("name","未入力"))}</b> ({html.escape(pem)})</div>', unsafe_allow_html=True)
                cb1, cb2 = st.columns([1, 1])
                if cb1.button(f"✅ 承認 ({pu.get('name','')})", key=f"appr_{pem}", use_container_width=True):
                    db_all[pem]["status"], db_all[pem]["approved_at"] = "approved", now_jst().strftime("%Y-%m-%d %H:%M"); db_set("mem", db_all, sync_supabase=True)
                    send_mail(pem, "【YAMASHISHI LAB】会員登録承認", f"{pu.get('name','')} 様\n専用アクセスコードは【 {db_all[pem]['passcode']} 】です。"); st.rerun()
                if cb2.button(f"🚫 却下 ({pu.get('name','')})", key=f"rej_{pem}", use_container_width=True): del db_all[pem]; db_set("mem", db_all, sync_supabase=True); st.rerun()
        else: st.info("承認待ちの新規申請はありません。")
    with tab_dd_wait:
        st.markdown("#### 🔥 ディープサーチ（DEEP DIVE）利用権限 申請待ちリスト")
        db_all = load_mem()
        dd_pending = {em: u for em, u in db_all.items() if u.get("deep_dive_status") == "pending"}
        if dd_pending:
            for pem, pu in list(dd_pending.items()):
                st.markdown(
                    f'<div style="background:rgba(15,23,42,0.85);border:1px solid rgba(245,158,11,0.4);border-left:4px solid #f59e0b;border-radius:8px;padding:10px 14px;margin-bottom:8px;">'
                    f'<b>{html.escape(pu.get("name","未入力"))}</b> ({html.escape(pem)}) '
                    f'<span style="color:#94a3b8;font-size:11px;margin-left:8px;">申請日時: {html.escape(pu.get("deep_dive_applied_at","-"))}</span></div>',
                    unsafe_allow_html=True
                )
                dc1, dc2 = st.columns([1, 1])
                if dc1.button(f"✅ 許可する ({pu.get('name','')})", key=f"dd_ok_{pem}", use_container_width=True, type="primary"):
                    db_all[pem]["deep_dive_status"] = "approved"
                    db_all[pem]["deep_dive_allowed"] = True
                    db_set("mem", db_all, sync_supabase=True); st.rerun()
                if dc2.button(f"🚫 却下する ({pu.get('name','')})", key=f"dd_ng_{pem}", use_container_width=True):
                    db_all[pem]["deep_dive_status"] = "none"
                    db_all[pem]["deep_dive_allowed"] = False
                    db_set("mem", db_all, sync_supabase=True); st.rerun()
        else:
            st.info("現在、ディープサーチ利用権限の申請待ちはありません。")
    with tab_error_logs:
        st.markdown("#### ⚠️ システムエラーログ管理")
        err_list = get_system_error_logs()
        if err_list:
            col_down, col_clear = st.columns([2, 2])
            col_down.download_button("📥 JSONエクスポート", data=json.dumps(err_list[:100], ensure_ascii=False), file_name="yamashishi_error_logs.json", mime="application/json", use_container_width=True)
            if col_clear.button("🗑️ 全消去", use_container_width=True): clear_system_error_logs(); st.rerun()
            rows_err = "".join([f"<tr><td>{html.escape(e.get('time','-'))}</td><td>{html.escape(e.get('module','-'))}</td><td>{html.escape(e.get('error_type','-'))}</td><td style='font-family:monospace;'>{int(e.get('count',1))}</td><td>{html.escape(str(e.get('message','-'))[:60])}</td></tr>" for e in err_list[:20]])
            st.markdown(f'<div class="admin-table-container"><table class="admin-table"><thead><tr><th>日時</th><th>モジュール</th><th>例外</th><th>回数</th><th>メッセージ</th></tr></thead><tbody>{rows_err}</tbody></table></div>', unsafe_allow_html=True)
        else: st.success("🎉 エラーはありません。")
    render_disclaimer_footer()
# === app.py PART 1/5 END ===
# === app.py PART 2/5 START ===
def _parse_news_age_hours(pub_str: str, default_tz=None) -> float:
    if not pub_str: return 99.0
    s = str(pub_str).strip()
    base_tz = default_tz if default_tz is not None else JST
    try:
        dt = parsedate_to_datetime(s)
        if dt is not None:
            if dt.tzinfo is None: dt = dt.replace(tzinfo=base_tz)
            return max(0.0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() / 3600.0)
    except Exception: pass
    try:
        m_iso = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})[T\s](\d{1,2}):(\d{2})(?::(\d{2}))?(Z)?", s, re.IGNORECASE)
        if m_iso:
            use_tz = timezone.utc if m_iso.group(7) else base_tz
            dt_obj = datetime(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)), int(m_iso.group(4)), int(m_iso.group(5)), int(m_iso.group(6) or 0), tzinfo=use_tz)
            return max(0.0, (datetime.now(timezone.utc) - dt_obj.astimezone(timezone.utc)).total_seconds() / 3600.0)
        m_hm = re.search(r"(?:(\d{1,2})/(\d{1,2})\s+)?(\d{1,2}):(\d{2})", s)
        if m_hm:
            now_d = datetime.now(base_tz)
            mo = int(m_hm.group(1)) if m_hm.group(1) else now_d.month
            dy = int(m_hm.group(2)) if m_hm.group(2) else now_d.day
            dt_obj = datetime(now_d.year, mo, dy, int(m_hm.group(3)), int(m_hm.group(4)), tzinfo=base_tz)
            if dt_obj > now_d + timedelta(hours=2):
                dt_obj -= timedelta(days=1)
            return max(0.0, (now_d - dt_obj).total_seconds() / 3600.0)
    except Exception: pass
    return 99.0

def _format_news_age_label(age_hours: float) -> str:
    h_val = max(0.0, float(age_hours))
    if h_val < 1.0:
        mins = max(1, int(round(h_val * 60.0)))
        return f"{mins}分前"
    return f"{int(round(h_val))}時間前"

TICKER_ALIAS_MAP = {
    "東エレク": "8035.T", "東京エレクトロン": "8035.T", "TEL": "8035.T",
    "アドテスト": "6857.T", "アドバンテスト": "6857.T",
    "レーザー": "6920.T", "レーザーテック": "6920.T",
    "ディスコ": "6146.T", "ルネサス": "6723.T", "SCREEN": "7735.T", "スクリーン": "7735.T",
    "三菱重": "7011.T", "三菱重工": "7011.T",
    "川重": "7012.T", "川崎重工": "7012.T", "川崎重工業": "7012.T",
    "IHI": "7013.T",
    "SBG": "9984.T", "ソフバン": "9984.T", "ソフトバンクG": "9984.T", "ソフトバンクグループ": "9984.T",
    "さくらネット": "3778.T", "さくらインターネット": "3778.T",
    "フジクラ": "5803.T", "古河電": "5801.T", "古河電工": "5801.T", "住友電": "5802.T", "住友電工": "5802.T",
    "日立": "6501.T", "東電": "9501.T", "東京電力": "9501.T",
    "QPS": "5595.T", "QPS研": "5595.T", "アストロスケール": "186A.T", "アイスペース": "9348.T",
    "カバー": "5253.T", "タイミー": "216A.T", "メタプラ": "3350.T", "メタプラネット": "3350.T",
    "信越化": "4063.T", "ソシオネクスト": "6526.T", "コクサイエレ": "6525.T", "KOKUSAI": "6525.T",
    "トリケミカル": "4369.T", "野村マイクロ": "6254.T", "TOWA": "6315.T", "ローツェ": "6323.T",
    "ソニーG": "6758.T", "任天堂": "7974.T", "三菱UFJ": "8306.T", "三井住友FG": "8316.T",
    "キオクシア": "285A.T", "シンスペクティブ": "290A.T", "楽天銀": "5838.T",
    "エヌビディア": "NVDA", "NVIDIA": "NVDA",
    "テスラ": "TSLA", "TESLA": "TSLA",
    "パランティア": "PLTR", "PALANTIR": "PLTR",
    "ブロードコム": "AVGO", "BROADCOM": "AVGO",
    "マイクロソフト": "MSFT", "MICROSOFT": "MSFT",
    "アルファベット": "GOOGL", "GOOGLE": "GOOGL",
    "メタ": "META", "META": "META",
    "TSMC": "TSM", "ARM": "ARM", "AMD": "AMD", "SMCI": "SMCI", "IONQ": "IONQ", "RKLB": "RKLB", "ASTS": "ASTS"
}

@st.cache_data(ttl=60)
def search_single_query(q: str, max_r: int, trusted_only: bool = False, max_age_hours: float = 18.0, lang: str = "ja") -> list:
    res = []
    q_with_when = q if "when:" in str(q) else f"{q} when:1d"
    if lang == "en":
        effective_q = f"{q_with_when} (site:finance.yahoo.com OR site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:marketwatch.com)" if trusted_only else q_with_when
        rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote(effective_q)}&hl=en-US&gl=US&ceid=US:en"
    else:
        effective_q = f"{q_with_when} (site:kabutan.jp OR site:jp.reuters.com OR site:bloomberg.co.jp OR site:minkabu.jp OR site:prtimes.jp)" if trusted_only else q_with_when
        rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote(effective_q)}&hl=ja&gl=JP&ceid=JP:ja"
    try:
        raw_b = http_get_bytes(rss_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=4.0)
        for it in ET.fromstring(raw_b).findall("./channel/item")[:20]:
            t = re.sub(r"\s*-\s*[^-]+$", "", re.sub(r"<[^>]+>", "", it.findtext("title") or "").strip())
            d = re.sub(r"<[^>]+>", "", it.findtext("description") or "").strip()
            pub = (it.findtext("pubDate") or "").strip()
            if _parse_news_age_hours(pub, default_tz=timezone.utc if lang == "en" else JST) > float(max_age_hours): continue
            if t:
                res.append(f"{t} ({d[:80]}...) [{pub[:16]}]")
                if len(res) >= max_r: break
    except Exception as e: record_system_error(f"search_single_query:{lang}", e, f"Query: {effective_q}")
    return res

def _infer_genre_from_text(txt: str, full_code: str = "", market_cap: float = 0.0) -> str:
    tu = (txt or "").upper()
    if any(k in tu for k in ["半導体", "ウエハ", "EUV", "HBM", "GPU", "チップ", "ファウンドリ", "検査装置", "NAND", "DRAM", "NVIDIA", "NVDA", "TSMC", "AVGO", "AMD", "SEMICONDUCTOR", "CHIP", "WAFER", "FOUNDRY"]):
        return "半導体・前工程・検査"
    if any(k in tu for k in ["防衛", "自衛隊", "重工", "造船", "ミサイル", "レーダー", "艦艇", "DEFENSE", "AEROSPACE", "SHIPBUILDING", "MISSILE", "LOCKHEED", "NORTHROP"]):
        return "防衛・重工・造船"
    if any(k in tu for k in ["電力", "原発", "原子力", "送電", "電線", "光ファイバー", "データセンター", "液冷", "原子炉", "SMR", "POWER", "UTILITY", "NUCLEAR", "GRID", "DATA CENTER"]):
        return "AI電力・原発・電線"
    if any(k in tu for k in ["宇宙", "衛星", "ロケット", "月面", "量子", "ドローン", "ロボット", "FA", "SPACE", "SATELLITE", "ROCKET", "QUANTUM", "ROBOT", "DRONE"]):
        return "宇宙・量子・ロボット"
    if any(k in tu for k in ["銀行", "メガバンク", "フィンテック", "証券", "保険", "決済", "リース", "金利", "BANK", "FINTECH", "INSURANCE", "BROKER", "PAYMENT", "FINANCIAL", "JPM"]):
        return "金融・銀行・フィンテック"
    if any(k in tu for k in ["商社", "資源", "石油", "原油", "LNG", "エネルギー", "鉱山", "金属", "TRADING", "ENERGY", "OIL", "GAS", "MINING", "COMMODITY", "EXXON", "CHEVRON"]):
        return "総合商社・資源・エネルギー"
    if any(k in tu for k in ["バイオ", "創薬", "製薬", "医薬", "ヘルスケア", "病院", "臨床", "治験", "GLP-1", "BIOTECH", "PHARMA", "DRUG", "HEALTHCARE", "THERAPEUTICS", "LILLY", "NOVO"]):
        return "バイオ・創薬・ヘルスケア"
    if any(k in tu for k in ["エンタメ", "ゲーム", "VTUBER", "アニメ", "IP", "アパレル", "小売", "消費", "配信", "メディア", "EC", "ENTERTAINMENT", "GAME", "MEDIA", "RETAIL", "CONSUMER", "STREAMING", "NETFLIX"]):
        return "エンタメ・IP・消費グロース"
    if any(k in tu for k in ["AI", "人工知能", "クラウド", "SAAS", "ソフトウェア", "サイバー", "セキュリティ", "DX", "通信", "CLOUD", "SOFTWARE", "CYBER", "SECURITY", "INTERNET", "DIGITAL"]):
        return "AI・ソフトウェア・SaaS"
    is_jp = str(full_code or "").upper().endswith(".T")
    mcap = float(market_cap or 0.0)
    if any(k in tu for k in ["小型", "仕手", "グロース", "ミーム", "ビットコイン", "暗号資産", "MEME", "SMALL CAP", "MICRO CAP", "PENNY", "CRYPTO", "BITCOIN"]) or (mcap > 0 and ((is_jp and mcap < 5e10) or ((not is_jp) and mcap < 2e9))):
        return "小型急騰・仕手・モメンタム"
    return "小型急騰・仕手・モメンタム"

def _clean_corp_name(raw_name: str) -> str:
    s = html.unescape(str(raw_name or "")).strip()
    s = re.sub(r"^(?:株式会社|\(株\)|（株）)|(?:株式会社|\(株\)|（株）)$", "", s).strip()
    return re.sub(r"\s+", " ", s)

@st.cache_data(ttl=86400)
def _fetch_remote_ticker_name(full_code: str) -> tuple:
    fc = str(full_code or "").strip().upper()
    is_jp = fc.endswith(".T"); code4 = fc.replace(".T", "")
    resolved_name, sector_hint = "", ""
    if is_jp:
        urls = [(f"https://finance.yahoo.co.jp/quote/{code4}.T", [r"^([^(\（\【\-｜|]+?)(?:\s*[\(\（\【]|株価)"]), (f"https://kabutan.jp/stock/?code={code4}", [r"【([^】]+)】", r"^([^(\（\【\-｜|]+?)(?:\s*[\(\（\【]|基本情報)"])]
        for u, pats in urls:
            try:
                raw_b = http_get_bytes(u, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}, timeout=3.0, max_bytes=32768)
                page_txt = raw_b.decode("utf-8", errors="ignore")
                m_title = re.search(r"<title[^>]*>(.*?)</title>", page_txt, re.IGNORECASE | re.DOTALL)
                if m_title:
                    t_clean = re.sub(r"\s+", " ", html.unescape(m_title.group(1))).strip()
                    for pat in pats:
                        m_nm = re.search(pat, t_clean)
                        if m_nm:
                            cand = _clean_corp_name(m_nm.group(1))
                            if cand and cand != code4 and not cand.isdigit() and len(cand) >= 2:
                                resolved_name = cand; sector_hint = t_clean; break
                if resolved_name: break
            except Exception: continue
        if not resolved_name:
            for h in search_single_query(f"{code4} 株価", 3, False, max_age_hours=72.0):
                m_h = re.search(rf"([^\s「」『』【】\(\)（）]{{2,18}})\s*[\(（<＜\[]?\s*{re.escape(code4)}", h)
                if m_h:
                    cand = _clean_corp_name(m_h.group(1))
                    if cand and cand != code4 and not cand.isdigit():
                        resolved_name = cand; sector_hint = h; break
    if not resolved_name:
        try:
            inf = yf.Ticker(fc).info or {}
            cand = _clean_corp_name(inf.get("longName") or inf.get("shortName") or "")
            if cand and cand.upper() != code4: resolved_name = cand
            sector_hint = f"{sector_hint} {inf.get('sector', '')} {inf.get('industry', '')}"
        except Exception: pass
    return resolved_name, sector_hint

def resolve_ticker_metadata(full_code: str) -> dict:
    fc = str(full_code or "").strip().upper()
    if re.match(r"^[0-9]{3}[0-9A-Z]$", fc): fc = f"{fc}.T"
    code4 = fc.replace(".T", "")
    cached = STOCK_METADATA_CACHE.get(fc)
    if cached and cached.get("name") and cached["name"] not in (code4, fc, f"東証{code4}"): return cached
    resolved_name, sector_hint = _fetch_remote_ticker_name(fc)
    final_name = resolved_name if resolved_name else (f"東証{code4}" if fc.endswith(".T") else code4)
    inferred_genre = _infer_genre_from_text(f"{final_name} {sector_hint}")
    meta = {"name": final_name, "genre": inferred_genre, "theme": (cached.get("theme") if cached and cached.get("theme") else f"{inferred_genre}・個別銘柄定量スキャン")}
    STOCK_METADATA_CACHE[fc] = meta
    return meta

US_TICKER_STOPWORDS = {"AI", "US", "UK", "EU", "JP", "IPO", "CEO", "CFO", "CTO", "COO", "GDP", "CPI", "PPI", "FED", "FOMC", "SEC", "ETF", "ETN", "REIT", "NYSE", "NASDAQ", "DOW", "SPX", "VIX", "SOX", "USD", "JPY", "EUR", "BTC", "ETH", "GPU", "CPU", "HBM", "EUV", "SSD", "DDR", "API", "LLM", "AGI", "SaaS", "AWS", "GCP", "INC", "CORP", "LTD", "PLC", "HOLDINGS", "GROUP", "NEW", "TOP", "HOT", "BUY", "SELL", "HIGH", "LOW", "ALL", "FOR", "THE", "AND", "WITH", "FROM", "STOCK", "STOCKS", "SHARE", "SHARES", "NEWS", "TODAY", "LIVE", "FREE", "BEST", "BIG", "NEXT", "TECH", "DATA", "BANK", "FUND", "GROW", "RISE", "FALL", "SURGE", "SOARS", "BEATS"}

def _is_noise_jp_etf_reit(code4: str) -> bool:
    c_up = str(code4 or "").strip().upper()
    if len(c_up) != 4 or not c_up[0].isdigit(): return True
    p2 = c_up[:2]
    if p2 in {"13", "14", "15", "16", "20", "25", "26", "28"} and c_up.isdigit():
        if c_up not in {"2501", "2502", "2503", "2531", "2587", "2801", "2802", "2809", "2810", "2811", "2871", "2875", "2897"}:
            return True
    if p2 in {"32", "34", "89"} and c_up.isdigit():
        num_c = int(c_up)
        if (3226 <= num_c <= 3299) or (3451 <= num_c <= 3498) or (8951 <= num_c <= 8987):
            return True
    return False

def _extract_tickers_from_text(txt: str) -> list:
    found, seen_local = [], set()
    raw_txt = txt or ""
    raw_upper = raw_txt.upper()
    fin_context_kws = ("株", "決算", "業績", "営業益", "最終益", "上方修正", "下方修正", "配当", "増配", "自社株買い", "東証", "上場", "ストップ高", "ストップ安", "目標株価", "レーティング", "買い", "売り", "STOCK", "SHARES", "EARNINGS", "GUIDANCE", "UPGRADE", "DOWNGRADE", "NASDAQ", "NYSE", "SEC")
    has_fin_ctx = any(fk in raw_upper for fk in fin_context_kws)
    ambiguous_short_words = {"カバー", "フリー", "メタ", "スクリーン", "ソフトバンク"}
    for alias_k, fc_target in TICKER_ALIAS_MAP.items():
        if fc_target in seen_local or fc_target in DELISTED_OR_INVALID_CODES:
            continue
        if alias_k in ambiguous_short_words and not has_fin_ctx:
            continue
        a_up = alias_k.upper()
        matched_alias = bool(re.search(rf"(?<![A-Z0-9]){re.escape(a_up)}(?![A-Z0-9])", raw_upper)) if re.match(r"^[A-Z0-9]+$", a_up) else (a_up in raw_upper)
        if matched_alias:
            seen_local.add(fc_target)
            if fc_target in EXTENDED_SEED_DICT:
                inf = EXTENDED_SEED_DICT[fc_target]
                found.append((fc_target, inf["name"], inf["genre"], inf["theme"]))
            else:
                meta = resolve_ticker_metadata(fc_target)
                found.append((fc_target, meta["name"], meta["genre"], meta["theme"]))
    for m_rc in re.finditer(r"(?<![0-9A-Za-z])([1-9][0-9]{2}[0-9A-Z])(?![0-9A-Za-z])", raw_txt):
        rc = m_rc.group(1)
        if re.match(r"^202[0-9]$", rc) or _is_noise_jp_etf_reit(rc): continue
        if rc[-1].isalpha():
            rc_last = rc[-1].upper()
            if rc_last in ("B", "E", "I", "O", "Q", "V", "Z"):
                continue
            if rc_last in ("K", "M", "B", "T", "G", "X", "W"):
                after_s = raw_txt[m_rc.end():m_rc.end() + 2]
                before_s = raw_txt[max(0, m_rc.start() - 12):m_rc.start()]
                if not after_s.startswith(".T") and not re.search(r"(東証|コード|証券|[\(（])\s*$", before_s):
                    continue
        fc = f"{rc}.T"
        if fc in seen_local or fc in DELISTED_OR_INVALID_CODES: continue
        seen_local.add(fc)
        if fc in EXTENDED_SEED_DICT:
            inf = EXTENDED_SEED_DICT[fc]; found.append((fc, inf["name"], inf["genre"], inf["theme"]))
        else:
            m_name = re.search(rf"([^\s「」『』【】\(\)（）]{{2,14}})\s*[\(（<＜]?\s*{re.escape(rc)}", raw_txt)
            est_name = _clean_corp_name(m_name.group(1)) if m_name else ""
            if not est_name or est_name == rc or est_name.isdigit():
                meta = resolve_ticker_metadata(fc)
                est_name, est_genre, est_theme = meta["name"], meta["genre"], meta["theme"]
            else:
                est_genre, est_theme = _infer_genre_from_text(raw_txt), "市況急動意・ニュース自動発掘銘柄"
                STOCK_METADATA_CACHE[fc] = {"name": est_name, "genre": est_genre, "theme": est_theme}
            found.append((fc, est_name, est_genre, est_theme))
    us_matches = re.findall(r"(?:\$([A-Z]{2,5})\b|\((?:NASDAQ|NYSE|AMEX)\s*:\s*([A-Z]{1,5})\))", raw_upper)
    for g1, g2 in us_matches:
        sym = (g1 or g2 or "").strip().upper()
        if not sym or sym in US_TICKER_STOPWORDS or sym in seen_local or sym in DELISTED_OR_INVALID_CODES: continue
        seen_local.add(sym)
        if sym in EXTENDED_SEED_DICT:
            inf = EXTENDED_SEED_DICT[sym]; found.append((sym, inf["name"], inf["genre"], inf["theme"]))
        else:
            meta = resolve_ticker_metadata(sym)
            found.append((sym, meta["name"], meta["genre"], "米国市場ニュース自動発掘銘柄"))
    if has_fin_ctx:
        for fc, inf in EXTENDED_SEED_DICT.items():
            if fc in seen_local or fc in DELISTED_OR_INVALID_CODES: continue
            full_nm = inf["name"].strip()
            short_nm = full_nm.replace("HD", "").replace("グループ", "").replace("フィナンシャルG", "").strip()
            if len(short_nm) < 3 or short_nm in ambiguous_short_words:
                continue
            if fc == "9984.T" and short_nm in ("ソフトバンク", "ソフトバンクG"):
                if any(k in raw_upper for k in ("ソフトバンクG", "ソフトバンクグループ", "SBG")):
                    seen_local.add(fc); found.append((fc, inf["name"], inf["genre"], inf["theme"]))
                continue
            if full_nm.upper() in raw_upper or (len(short_nm) >= 3 and short_nm.upper() in raw_upper):
                seen_local.add(fc); found.append((fc, inf["name"], inf["genre"], inf["theme"]))
    return found

_KABUTAN_CB_LOCK = threading.RLock()
_KABUTAN_CB_UNTIL = 0.0

_EXT_CB_LOCK = threading.RLock()
_EXT_CB_UNTIL = {}
_EXT_CB_FAILS = {}

def _ext_cb_is_open(key: str) -> bool:
    with _EXT_CB_LOCK:
        return time.time() < float(_EXT_CB_UNTIL.get(key, 0.0))

def _ext_cb_record_success(key: str):
    with _EXT_CB_LOCK:
        _EXT_CB_FAILS.pop(key, None)

def _ext_cb_record_fail(key: str, cooldown_sec: float = 1800.0, trip_after: int = 2):
    with _EXT_CB_LOCK:
        cnt = int(_EXT_CB_FAILS.get(key, 0)) + 1
        _EXT_CB_FAILS[key] = cnt
        if cnt >= trip_after:
            _EXT_CB_UNTIL[key] = time.time() + float(cooldown_sec)
            _EXT_CB_FAILS[key] = 0

@st.cache_data(ttl=240)
def fetch_jp_market_movers() -> list:
    global _KABUTAN_CB_UNTIL
    movers, seen_codes = [], set()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}
    urls = [
        "https://finance.yahoo.co.jp/stocks/ranking/up?market=all&term=daily",
        "https://finance.yahoo.co.jp/stocks/ranking/volumeIncrease?market=all",
        "https://finance.yahoo.co.jp/stocks/ranking/tradingValue?market=all&term=daily",
        "https://kabutan.jp/warning/?mode=2_1",
        "https://kabutan.jp/warning/?mode=4_1",
    ]
    def _scrape_jp_url(u: str) -> list:
        global _KABUTAN_CB_UNTIL
        if "kabutan.jp" in u:
            with _KABUTAN_CB_LOCK:
                if time.time() < _KABUTAN_CB_UNTIL:
                    return []
        if "finance.yahoo.co.jp/stocks/ranking/" in u and _ext_cb_is_open(f"jp_rank_{u}"):
            return []
        extracted = []
        try:
            raw_b = http_get_bytes(u, headers=headers, timeout=5.0, max_bytes=262144)
            html_txt = raw_b.decode("utf-8", errors="ignore")
            raw_codes = re.findall(r"(?:quote/|code=|/stocks/)([1-9][0-9]{2}[0-9A-Z])(?:\.T)?(?![0-9A-Za-z])", html_txt, re.IGNORECASE)
            for rc in raw_codes:
                c4 = rc.upper()
                if re.match(r"^202[0-9]$", c4) or _is_noise_jp_etf_reit(c4): continue
                fc = f"{c4}.T"
                if fc not in DELISTED_OR_INVALID_CODES and fc not in extracted:
                    extracted.append(fc)
                    if len(extracted) >= 12: break
            if "finance.yahoo.co.jp/stocks/ranking/" in u:
                _ext_cb_record_success(f"jp_rank_{u}")
        except HttpResponseError as he_u:
            if "kabutan.jp" in u and he_u.code == 405:
                with _KABUTAN_CB_LOCK:
                    _KABUTAN_CB_UNTIL = time.time() + 3600.0
                return []
            if "finance.yahoo.co.jp/stocks/ranking/" in u and he_u.code in (400, 404, 405):
                _ext_cb_record_fail(f"jp_rank_{u}", cooldown_sec=3600.0, trip_after=1)
                return []
            record_system_error("fetch_jp_market_movers:url", he_u, f"URL: {u}")
        except Exception as e_u:
            record_system_error("fetch_jp_market_movers:url", e_u, f"URL: {u}")
        return extracted

    candidate_fcs = []
    with ThreadPoolExecutor(max_workers=len(urls)) as ex:
        for f in as_completed([ex.submit(_scrape_jp_url, u) for u in urls]):
            try:
                for fc in f.result():
                    if fc not in seen_codes:
                        seen_codes.add(fc)
                        candidate_fcs.append(fc)
            except Exception as e_f:
                record_system_error("fetch_jp_market_movers:future", e_f)

    top_cands = candidate_fcs[:16]
    if not top_cands:
        return movers

    def _resolve_jp_item(fc_item: str):
        try:
            meta = resolve_ticker_metadata(fc_item)
            return fc_item, (fc_item, meta["name"], meta["genre"], "東証全市場ランキング急動意発掘", "JP_RANK")
        except Exception as e_m:
            record_system_error(f"fetch_jp_market_movers:meta:{fc_item}", e_m)
            return fc_item, None

    resolved_map = {}
    with ThreadPoolExecutor(max_workers=min(len(top_cands), 12)) as ex_m:
        for f_m in as_completed([ex_m.submit(_resolve_jp_item, fc) for fc in top_cands]):
            fc_k, res_tup = f_m.result()
            if res_tup is not None:
                resolved_map[fc_k] = res_tup

    for fc in top_cands:
        if fc in resolved_map:
            movers.append(resolved_map[fc])
    return movers

def _extract_ticker_df(raw_df, code: str, total_codes: int = 1):
    if raw_df is None:
        return None
    if isinstance(raw_df, dict):
        df_sub = raw_df.get(code)
        if df_sub is None or not isinstance(df_sub, pd.DataFrame) or df_sub.empty:
            return None
        return df_sub
    if not isinstance(raw_df, pd.DataFrame) or raw_df.empty:
        return None
    if isinstance(raw_df.columns, pd.MultiIndex):
        if code in raw_df.columns.get_level_values(0): return raw_df[code]
        if code in raw_df.columns.get_level_values(1): return raw_df.xs(code, axis=1, level=1)
        return None
    return raw_df if total_codes == 1 else (raw_df[code] if code in raw_df else None)

@st.cache_data(ttl=240)
def fetch_us_market_movers() -> list:
    movers, seen_syms = [], set()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36", "Accept": "application/json"}
    endpoints = [
        "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds=day_gainers&count=15",
        "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds=most_actives&count=15",
        "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds=growth_technology_stocks&count=15",
    ]
    def _fetch_us_ep(ep_url: str) -> list:
        out_ep = []
        try:
            raw_b = http_get_bytes(ep_url, headers=headers, timeout=5.0)
            data = json.loads(raw_b.decode("utf-8", errors="ignore"))
            results = (((data or {}).get("finance") or {}).get("result") or [])
            quotes = results[0].get("quotes", []) if results else []
            for q in quotes:
                if not isinstance(q, dict): continue
                if str(q.get("quoteType", "")).upper() != "EQUITY": continue
                sym = str(q.get("symbol", "")).strip().upper()
                if not re.match(r"^[A-Z]{1,5}$", sym): continue
                if sym in US_TICKER_STOPWORDS or sym in DELISTED_OR_INVALID_CODES: continue
                px = float(q.get("regularMarketPrice") or 0.0)
                vol = float(q.get("regularMarketVolume") or 0.0)
                if px < 5.0 or vol < 500000: continue
                raw_nm = _clean_corp_name(q.get("longName") or q.get("shortName") or sym)
                sec_str = f"{raw_nm} {q.get('sector', '')} {q.get('industry', '')}"
                mcap = float(q.get("marketCap") or 0.0)
                genre = _infer_genre_from_text(sec_str, full_code=sym, market_cap=mcap)
                STOCK_METADATA_CACHE[sym] = {"name": raw_nm or sym, "genre": genre, "theme": "米国全市場スクリーナー急動意発掘", "market_cap": mcap}
                out_ep.append((sym, raw_nm or sym, genre, "米国全市場スクリーナー急動意発掘", "US_SCREENER"))
        except Exception as e_ep:
            record_system_error("fetch_us_market_movers:ep", e_ep, f"URL: {ep_url}")
        return out_ep

    with ThreadPoolExecutor(max_workers=len(endpoints)) as ex:
        for f in as_completed([ex.submit(_fetch_us_ep, ep) for ep in endpoints]):
            try:
                for it in f.result():
                    if it[0] not in seen_syms:
                        seen_syms.add(it[0])
                        movers.append(it)
            except Exception as e_f:
                record_system_error("fetch_us_market_movers:future", e_f)

    if len(movers) < 6:
        us_seed_pool = [(c, n, g, t) for c, n, g, t in EXTENDED_SEED_LIST if not str(c).endswith(".T") and c not in seen_syms and c not in DELISTED_OR_INVALID_CODES]
        if us_seed_pool:
            us_codes = [c for c, _, _, _ in us_seed_pool]
            try:
                raw_us_5d = yf.download(us_codes, period="5d", interval="1d", group_by="ticker", threads=True, progress=False, timeout=8.0, auto_adjust=True)
                scored_us = []
                for c, n, g, t in us_seed_pool:
                    try:
                        df_u = _extract_ticker_df(raw_us_5d, c, len(us_codes))
                        if df_u is None: continue
                        df_u = df_u.dropna(subset=["Close", "Volume"])
                        if len(df_u) >= 2:
                            cl = df_u["Close"].values.astype(float)
                            vo = df_u["Volume"].values.astype(float)
                            rvol = float(vo[-1]) / max(float(np.mean(vo[:-1])) if len(vo) > 1 else float(vo[-1]), 1.0)
                            abs_chg = abs((float(cl[-1]) - float(cl[-2])) / max(float(cl[-2]), 1e-4)) * 100.0
                            scored_us.append((rvol * 10.0 + abs_chg * 3.0, (c, n, g, t, "米国シード5日急動意選抜")))
                    except Exception:
                        continue
                scored_us.sort(key=lambda x: x[0], reverse=True)
                for _, item_u in scored_us[:max(0, 10 - len(movers))]:
                    if item_u[0] not in seen_syms:
                        seen_syms.add(item_u[0])
                        movers.append(item_u)
            except Exception as e_u5d:
                record_system_error("fetch_us_market_movers:yf_5d_fb", e_u5d)
    return movers[:15]

@st.cache_data(ttl=240)
def _discover_challenger_tickers_core(existing_codes_tuple: tuple) -> tuple:
    seen = set(existing_codes_tuple) | DELISTED_OR_INVALID_CODES
    mm_movers, jp_movers, us_movers, rss_snippets = [], [], [], []

    jp_queries = [
        ('("ストップ高" OR "上方修正" OR "急騰" OR "最高益" OR "自社株買い" OR "新規上場") 株', True, "ja"),
        ('("急伸" OR "連騰" OR "買い気配" OR "好決算" OR "テーマ株") 東証', False, "ja"),
    ]
    en_queries = [
        ('("surge" OR "soars" OR "beats earnings" OR "AI stock") (NASDAQ OR NYSE)', False, "en"),
    ]

    with ThreadPoolExecutor(max_workers=6) as ex:
        f_mm = ex.submit(fetch_moomoo_screener_movers)
        f_jp = ex.submit(fetch_jp_market_movers)
        f_us = ex.submit(fetch_us_market_movers)
        f_rss = [ex.submit(search_single_query, q, 8, t_flag, 18.0, lng) for q, t_flag, lng in (jp_queries + en_queries)]
        try: mm_movers = f_mm.result()
        except Exception as e_mm: record_system_error("discover_challenger_tickers:mm", e_mm)
        try: jp_movers = f_jp.result()
        except Exception as e_jp: record_system_error("discover_challenger_tickers:jp", e_jp)
        try: us_movers = f_us.result()
        except Exception as e_us: record_system_error("discover_challenger_tickers:us", e_us)
        for f_r in as_completed(f_rss):
            try: rss_snippets.extend(f_r.result())
            except Exception as e_r: record_system_error("discover_challenger_tickers:rss", e_r)

    jp_challengers, us_challengers = [], []
    mm_added, jp_added, us_added, rss_added, seed_added = 0, 0, 0, 0, 0

    for item in mm_movers:
        fc = item[0]
        if fc in seen:
            continue
        seen.add(fc)
        meta = resolve_ticker_metadata(fc)
        nm_use = item[1] if item[1] != fc else meta["name"]
        genre_use = _infer_genre_from_text(nm_use, full_code=fc, market_cap=float(meta.get("market_cap") or 0.0)) if (not item[2] or item[2] == "AI・防衛・国策") else item[2]
        tup_m = (fc, nm_use, genre_use, item[3], item[4] if len(item) >= 5 else "🐂 moomooスクリーナー")
        if str(fc).endswith(".T"):
            if len(jp_challengers) < 4:
                jp_challengers.append(tup_m)
                mm_added += 1
        else:
            if len(us_challengers) < 6:
                us_challengers.append(tup_m)
                mm_added += 1

    mm_jp_rt_ok = bool(moomoo_client.load_moomoo_cfg().get("jp_realtime_enabled", False))
    mm_jp_cnt = sum(1 for x in mm_movers if str(x[0]).endswith(".T"))
    defer_jp_scrape = bool(mm_jp_rt_ok and mm_jp_cnt >= 4)

    if not defer_jp_scrape:
        for item in jp_movers:
            fc = item[0]
            if fc not in seen and len(jp_challengers) < 9:
                seen.add(fc)
                jp_challengers.append((fc, item[1], item[2], item[3], "東証全市場ランキング"))
                jp_added += 1

    for item in us_movers:
        sym = item[0]
        if sym not in seen and len(us_challengers) < 7:
            seen.add(sym)
            us_challengers.append((sym, item[1], item[2], item[3], item[4] if len(item) >= 5 else "米国全市場スクリーナー"))
            us_added += 1

    for snip in rss_snippets:
        for item in _extract_tickers_from_text(snip):
            fc = item[0]
            if fc in seen:
                continue
            meta = resolve_ticker_metadata(fc)
            tup_r = (fc, meta["name"], meta["genre"], meta["theme"], "日米速報ニュース")
            if str(fc).endswith(".T"):
                if len(jp_challengers) < 11:
                    seen.add(fc)
                    jp_challengers.append(tup_r)
                    rss_added += 1
            else:
                if len(us_challengers) < 8:
                    seen.add(fc)
                    us_challengers.append(tup_r)
                    rss_added += 1

    if defer_jp_scrape and len(jp_challengers) < 9:
        for item in jp_movers:
            fc = item[0]
            if fc not in seen and len(jp_challengers) < 9:
                seen.add(fc)
                jp_challengers.append((fc, item[1], item[2], item[3], "東証ランキング(補助)"))
                jp_added += 1

    if len(us_challengers) < 4:
        needed_us = 5 - len(us_challengers)
        us_seed_cands = [(c, n, g, t) for c, n, g, t in EXTENDED_SEED_LIST if not str(c).endswith(".T") and c not in seen]
        if us_seed_cands:
            cand_us_codes = [c for c, _, _, _ in us_seed_cands]
            scored_us_cands = []
            try:
                raw_us5 = yf.download(cand_us_codes, period="5d", interval="1d", group_by="ticker", threads=True, progress=False, timeout=6.0, auto_adjust=True)
                for c, n, g, t in us_seed_cands:
                    try:
                        df_raw_c = _extract_ticker_df(raw_us5, c, len(cand_us_codes))
                        if df_raw_c is None: continue
                        df_c = df_raw_c.dropna(subset=["Close", "Volume"])
                        if len(df_c) >= 2:
                            cl, vo = df_c["Close"].values.astype(float), df_c["Volume"].values.astype(float)
                            rvol = float(vo[-1]) / max(float(np.mean(vo[:-1])) if len(vo) > 1 else float(vo[-1]), 1.0)
                            abs_chg = abs((float(cl[-1]) - float(cl[-2])) / max(float(cl[-2]), 1e-4)) * 100.0
                            scored_us_cands.append((rvol * 10.0 + abs_chg * 3.0, (c, n, g, t)))
                    except Exception:
                        continue
            except Exception as e_us5:
                record_system_error("discover_challenger_tickers:us_seed_5d", e_us5)
            scored_us_cands.sort(key=lambda x: x[0], reverse=True)
            picked_us = [it for _, it in scored_us_cands[:needed_us]]
            if len(picked_us) < needed_us:
                picked_set = {x[0] for x in picked_us}
                for it in us_seed_cands:
                    if it[0] not in picked_set:
                        picked_us.append(it)
                        picked_set.add(it[0])
                        if len(picked_us) >= needed_us:
                            break
            for item in picked_us[:needed_us]:
                if item[0] not in seen:
                    seen.add(item[0])
                    us_challengers.append((item[0], item[1], item[2], item[3], "米国シード保証補完"))
                    seed_added += 1

    if len(jp_challengers) < 8:
        needed_jp = 10 - len(jp_challengers)
        jp_seed_cands = [(c, n, g, t) for c, n, g, t in EXTENDED_SEED_LIST if str(c).endswith(".T") and c not in seen]
        if jp_seed_cands:
            cand_jp_codes = [c for c, _, _, _ in jp_seed_cands]
            try:
                raw_jp5 = yf.download(cand_jp_codes, period="5d", interval="1d", group_by="ticker", threads=True, progress=False, timeout=6.0, auto_adjust=True)
                scored_jp_cands = []
                for c, n, g, t in jp_seed_cands:
                    try:
                        df_raw_c = _extract_ticker_df(raw_jp5, c, len(cand_jp_codes))
                        if df_raw_c is None: continue
                        df_c = df_raw_c.dropna(subset=["Close", "Volume"])
                        if len(df_c) >= 2:
                            cl, vo = df_c["Close"].values.astype(float), df_c["Volume"].values.astype(float)
                            rvol = float(vo[-1]) / max(float(np.mean(vo[:-1])) if len(vo) > 1 else float(vo[-1]), 1.0)
                            abs_chg = abs((float(cl[-1]) - float(cl[-2])) / max(float(cl[-2]), 1e-4)) * 100.0
                            scored_jp_cands.append((rvol * 10.0 + abs_chg * 3.0, (c, n, g, t)))
                    except Exception:
                        continue
                scored_jp_cands.sort(key=lambda x: x[0], reverse=True)
                for _, item in scored_jp_cands[:needed_jp]:
                    if item[0] not in seen:
                        seen.add(item[0])
                        jp_challengers.append((item[0], item[1], item[2], item[3], "日本シード緊急補完"))
                        seed_added += 1
            except Exception as e_jp5:
                record_system_error("discover_challenger_tickers:jp_seed_5d", e_jp5)

    challengers = (us_challengers[:8] + jp_challengers[:10])[:18]
    for item in challengers:
        STOCK_METADATA_CACHE[item[0]] = {"name": item[1], "genre": item[2], "theme": item[3]}

    audit_dict = {
        "time": now_jst().strftime("%Y-%m-%d %H:%M:%S"),
        "mm_screener_cnt": mm_added,
        "jp_rank_cnt": jp_added,
        "us_screener_cnt": us_added,
        "us_total_challengers": len(us_challengers),
        "jp_total_challengers": len(jp_challengers),
        "rss_cnt": rss_added,
        "seed_cnt": seed_added,
        "total_challengers": len(challengers),
        "sample_codes": [x[0] for x in challengers[:10]],
    }
    return challengers, audit_dict

def discover_challenger_tickers(existing_codes_tuple: tuple) -> list:
    challengers, audit_dict = _discover_challenger_tickers_core(existing_codes_tuple)
    try:
        db_set("last_discovery_audit", audit_dict)
    except Exception:
        pass
    return challengers

NEG_GUARD_PATTERNS = [
    "赤字縮小", "赤字脱却", "赤字解消", "下落せず", "懸念後退", "懸念払拭", "リスク軽減", "リスク後退", "不祥事.*他社", "訴訟.*和解", "訴訟.*勝訴",
    "NOT EXPECT", "AVOIDS", "DISMISSES", "SETTLES LAWSUIT", "RECOVERS FROM", "NARROWED LOSS", "NO LONGER", "WITHOUT IMPACT", "BEATS LOWERED",
]

def _strip_neg_guards(text: str) -> str:
    res = str(text or "")
    for pat in NEG_GUARD_PATTERNS:
        res = re.sub(pat, "", res, flags=re.IGNORECASE)
    return res

def _has_bearish_news_keyword(text: str) -> bool:
    cleaned = _strip_neg_guards(text).upper()
    return any(bw in cleaned for bw in BEARISH_NEWS_KEYWORDS)

def analyze_news_impact_and_links(title: str, cat: str, summary_text: str = "") -> dict:
    tu = (title + " " + summary_text).upper()
    clean_sum = re.sub(r"&nbsp;|&#\d+;", " ", re.sub(r"<[^>]+>", "", summary_text or "")).strip()
    dynamic_codes = list(dict.fromkeys([it[0] for it in _extract_tickers_from_text(f"{title} {clean_sum}")]))
    if _has_bearish_news_keyword(tu):
        base_codes, sf = [], "⚠️ 悪材料・下値警戒ニュース"
        bg_body = f"【報道ヘッドラインの要点】\n{clean_sum if len(clean_sum) > 25 else title}\n\n【悪材料リスク解説】\n下方修正・赤字・希薄化・売り出し・訴訟等のネガティブ材料が含まれており、短期的な売り圧力・ギャップダウン・戻り売り警戒が必要な局面です。"
        mech = "【資金が動く仕組み（悪材料時の需給）】\n①【投げ売りと損切り連鎖】失望売りや機関投資家のリバランス売りが重なり、支持線を割り込むと下値が軽くなりやすい傾向があります。\n②【自律反発の戻り売り】一度大きく下げた後の反発は、捕まった買い方のやれやれ売りが出やすく上値が重くなります。"
        timeline = "・朝イチ(9:00〜9:15): 気配値の切り下げや投げ売りが集中しやすく、安易な押し目買い（落ちるナイフ掴み）は厳禁です。\n・前場〜後場(9:15〜13:30): 平均約定価格(VWAP)やOR15安値を回復できるか、売り一巡の下げ止まりを静観します。\n・大引け前(13:30〜): 既存保有玉は損失拡大を防ぐ逆指値・リスク縮小を最優先します。"
        risk_note = "悪材料直後の『安くなったから買う』逆張りは含み損拡大の最大要因です。明確な下げ止まりとVWAP奪還を確認するまで飛びつき買いは禁止してください。"
        action_guide = "① 【基本姿勢】悪材料ヘッドラインが出ている間は新規の押し目飛びつき買いを見送り、キャッシュ比率を優先します。\n② 【リスク管理】保有中の場合は想定逆指値(SL)を厳守し、想定外のギャップダウン時は早期のポジション縮小・撤退を検討してください。"
    elif any(w in tu for w in ["半導体", "エヌビディア", "NVDA", "TSMC", "AVGO", "AMD", "AI", "アドバンテスト", "東エレク", "レーザー", "光配線", "データセンター", "CHIP", "SEMICONDUCTOR", "ANTHROPIC", "OPENAI"]):
        base_codes, sf = ["6857.T", "8035.T", "6146.T", "6920.T", "5803.T", "NVDA"], "AI半導体・先端パッケージング・光電融合インフラ"
        bg_body = f"【報道ヘッドラインの要点】\n{clean_sum if len(clean_sum) > 25 else title}\n\n【やさしいテーマ解説】\n世界のAI開発競争に伴い、データセンター向けの最新チップや製造・検査装置の需要が注目されています。"
        mech = "【資金が動く仕組み】\n①【海外市場との連動】米国半導体株の動きに日本の関連株が反応しやすい傾向があります。\n②【主役から周辺への波及】まず大型の主役株が買われ、その後に電線や部材など周辺銘柄へ買いが広がりやすい流れです。"
        timeline = "・朝イチ(9:00〜9:15): ニュースを見た短期の買いが集中し乱高下しやすい時間帯（飛びつき注意・OR15レンジ形成）。\n・前場〜後場(9:15〜13:30): 一度価格が落ち着き、平均約定価格(VWAP)や移動平均線で下げ止まったのを確認してから狙います。\n・大引け前(13:30〜): 利益が出ている半分を確定し、残りは損をしない位置に保険をかけて持ち越すか手仕舞いします。"
        risk_note = "ニュースを見て朝一番の高値に飛びつくと「高値掴み」になりやすいため厳禁です。OR15分安値や平均価格を割り込んで下落が続く場合は無理に買わず見送ります。"
        action_guide = "① 【どこで買う？】朝イチの急騰には飛びつかず、9:15〜13:30の間に価格が落ち着いてOR15分安値維持・平均約定価格(VWAP)や移動平均線付近で下げ止まり、再び上昇し始めたタイミングで買います（高値掴み防止）。\n② 【どこで利確・損切り？】買ったらすぐに損切りライン（逆指値）を予約し、利益が損切り幅の1.3倍(+1.3R)に伸びたらまず35%を利確して心の余裕を作りましょう。"
    elif any(w in tu for w in ["防衛", "三菱重", "川崎重", "IHI", "宇宙", "衛星", "地政学", "ミサイル", "ドローン", "安保"]):
        base_codes, sf = ["7011.T", "7012.T", "7013.T", "5595.T", "186A.T", "PLTR"], "防衛国策・宇宙衛星コンステレーション・重工インフラ"
        bg_body = f"【報道ヘッドラインの要点】\n{clean_sum if len(clean_sum) > 25 else title}\n\n【やさしいテーマ解説】\n国の防衛予算拡大や宇宙・衛星開発など、複数年にわたる国策プロジェクトの恩恵を受けるテーマです。"
        mech = "【資金が動く仕組み】\n①【独自材料の強さ】日経平均全体が弱い日でも、防衛・宇宙関連の報道が出ると独自の買いが集まりやすい特徴があります。\n②【大手から中小型への波及】まず重工大手が買われ、その後小型の宇宙・ドローン関連株へ資金が向かいやすくなります。"
        timeline = "・朝イチ(9:05〜9:45): 重工大手株に大口の買いが入りトレンドが生まれます。\n・中盤(9:45〜13:30): 押し目を作ったタイミングで中小型関連株へ買いが波及します。\n・終盤(13:30〜14:30): 35%分割利確と逆指値引き上げで利益を守ります。"
        risk_note = "地政学リスクの緩和や計画延期のニュースが出た場合は、一気に利益確定売りが出やすいため損切りラインを厳守してください。"
        action_guide = "① 【どこで買う？】寄付き直後の成行買いは避け、9:15〜13:30にOR15分安値を維持しつつ平均約定価格(VWAP)付近まで引きつけて反発を確認してから注文を出します。\n② 【どこで利確・損切り？】エントリーと同時に逆指値（損切り予約）を入れ、+1.3R到達で35%利確＋残りは買値に逆指値を移して安全に伸ばします。"
    else:
        base_codes, sf = [], "個別材料・市況ニュース（自動セクター分類対象外）"
        bg_body = f"【報道ヘッドラインの要点】\n{clean_sum if len(clean_sum) > 25 else title}\n\n【市況ニュース概要】\n特定テーマの自動分類に該当しない個別材料または市況全般ニュースです。一次報道元・適時開示の内容を確認の上、実際の出来高とVWAP反応を基準に判断してください。"
        mech = "【資金が動く仕組み】\n個別材料・市況ニュースは、内容のサプライズ度と市場の織り込み状況によって買い・売り双方向に振れます。\n記事から抽出できた関連銘柄の実際の板・出来高反応を確認してください。"
        timeline = "・前場〜後場(9:15〜13:30): 初動の乱高下が落ち着き、平均約定価格(VWAP)に対する強弱が明確になってから判断します。\n・大引け前(13:30〜): 方向感が定まらない場合は無理にエントリーせず見送りを優先します。"
        risk_note = "見出しだけで好材料・悪材料を決めつけず、必ず報道元の本文および実際の株価反応（OR15レンジ・VWAP位置）を確認してください。"
        action_guide = "① 【確認事項】報道元の一次ソースを確認し、記事内で言及された関連銘柄の出来高とVWAP位置を点検します。\n② 【執行規律】エントリーする場合は必ず逆指値（損切り予約）を同時設定し、想定と逆行した際は機械的に撤退します。"
    sector_ref_codes = [c for c in base_codes if c not in dynamic_codes]
    return {"sector_focus": sf, "news_body": bg_body, "mechanism": mech, "timeline": timeline, "risk_note": risk_note, "extracted_codes": dynamic_codes, "sector_ref_codes": sector_ref_codes, "related_codes": list(dict.fromkeys(dynamic_codes + base_codes))[:8], "action_guide": action_guide}

_BG_NEWS_AI_LOCK = threading.RLock()
_BG_NEWS_AI_CACHE = {}
AI_NEWS_CACHE_TTL_SEC = 21600.0
AI_NEWS_CACHE_MAX = 50

def _read_persisted_ai_news(ck: str) -> str:
    now_ts = time.time()
    with _BG_NEWS_AI_LOCK:
        if ck in _BG_NEWS_AI_CACHE:
            entry = _BG_NEWS_AI_CACHE[ck]
            if isinstance(entry, dict) and (now_ts - float(entry.get("ts", 0.0))) <= AI_NEWS_CACHE_TTL_SEC:
                return str(entry.get("text", ""))
            elif isinstance(entry, str) and entry:
                return entry
    try:
        sc = st.session_state.get("news_ai_deep_cache")
        if isinstance(sc, dict) and ck in sc and sc[ck]:
            return str(sc[ck])
    except Exception:
        pass
    try:
        db_c = db_get("ai_news_cache_v1", {})
        if isinstance(db_c, dict) and ck in db_c:
            item = db_c[ck]
            if isinstance(item, dict) and (now_ts - float(item.get("ts", 0.0))) <= AI_NEWS_CACHE_TTL_SEC:
                txt = str(item.get("text", ""))
                if txt:
                    with _BG_NEWS_AI_LOCK:
                        _BG_NEWS_AI_CACHE[ck] = {"text": txt, "ts": float(item.get("ts", now_ts))}
                    try:
                        st.session_state.setdefault("news_ai_deep_cache", {})[ck] = txt
                    except Exception:
                        pass
                    return txt
    except Exception:
        pass
    return ""

def _write_persisted_ai_news(ck: str, txt: str):
    now_ts = time.time()
    with _BG_NEWS_AI_LOCK:
        _BG_NEWS_AI_CACHE[ck] = {"text": txt, "ts": now_ts}
        if len(_BG_NEWS_AI_CACHE) > AI_NEWS_CACHE_MAX:
            oldest_k = next(iter(_BG_NEWS_AI_CACHE))
            del _BG_NEWS_AI_CACHE[oldest_k]
    try:
        st.session_state.setdefault("news_ai_deep_cache", {})[ck] = txt
    except Exception:
        pass
    try:
        db_c = db_get("ai_news_cache_v1", {}, deepcopy_result=True)
        if not isinstance(db_c, dict):
            db_c = {}
        valid_c = {k: v for k, v in db_c.items() if isinstance(v, dict) and (now_ts - float(v.get("ts", 0.0))) <= AI_NEWS_CACHE_TTL_SEC and v.get("text")}
        valid_c[ck] = {"text": txt, "ts": now_ts}
        if len(valid_c) > AI_NEWS_CACHE_MAX:
            sorted_ks = sorted(valid_c.keys(), key=lambda x: float(valid_c[x].get("ts", 0.0)), reverse=True)[:AI_NEWS_CACHE_MAX]
            valid_c = {k: valid_c[k] for k in sorted_ks}
        db_set("ai_news_cache_v1", valid_c)
    except Exception:
        pass

def get_cached_ai_news_deep_report(news_item: dict, style_name: str) -> str:
    if not isinstance(news_item, dict):
        return ""
    ck = f"{news_item.get('id', '')}_{style_name}"
    return _read_persisted_ai_news(ck)

def generate_ai_news_deep_report(news_item: dict, style_name: str) -> str:
    if not isinstance(news_item, dict):
        return ""
    ck = f"{news_item.get('id', '')}_{style_name}"
    cached_txt = _read_persisted_ai_news(ck)
    if cached_txt:
        return cached_txt
    if not load_gemini_cfg().get("api_key"): return ""
    clean_summary = re.sub(r'<[^>]+>', '', str(news_item.get('summary', ''))).strip()[:600]
    src_str = str(news_item.get('source', 'Market Wire')).strip()
    pub_str = str(news_item.get('pub_date', '')).strip()
    det_obj = news_item.get('detail') if isinstance(news_item.get('detail'), dict) else {}
    sec_focus = str(det_obj.get('sector_focus', '')).strip()
    ext_codes = det_obj.get('extracted_codes') or news_item.get('extracted_codes') or []
    ext_codes_str = ", ".join([str(c) for c in ext_codes[:8]]) if ext_codes else "特定なし"

    sys_p = f"""あなたは実践派の機関投資家ストラテジストです。速報ニュースの投資インパクトと具体的な売買戦略を、個人投資家にもわかりやすく濃密に解説してください。
【厳守ルール】
・文字数目安：800〜1,200文字程度で、文章の途中で絶対に途切れさせず最後の見出しまで完結させること。
・難解な専門略語（VWAP・RVOL・PER・HVNなど）を使う場合は、必ず括弧や平易な言葉で意味を補うこと。
・必ず以下の4つの見出し構成で出力すること：
【1. 速報の核心と背景】
（何が起きたのか、一過性の思惑材料か、それとも業績や需給構造を変える材料かを解説）

【2. 株価・需給への波及メカニズム】
（機関投資家・短期筋の資金がどう動きやすいか、注目セクター・関連銘柄への波及ルートを解説）

【3. {style_name}での具体的な立ち回り】
（高値掴み・飛びつき買いの回避方法、押し目待ちの目安、利確と損切りの具体的な考え方を解説）

【4. 見落としがちな死角・ダマシ警戒点】
（材料出尽くし売り・寄り天パターンや、想定と逆行した際の撤退条件を解説）"""

    user_p = (
        f"見出し: {news_item.get('title','')}\n"
        f"概要: {clean_summary}\n"
        f"配信元: {src_str} / 配信日時: {pub_str}\n"
        f"注目セクター領域: {sec_focus or '市況テーマ'}\n"
        f"抽出関連銘柄: {ext_codes_str}\n"
        f"対象トレードスタイル: {style_name}"
    )
    res, _ = call_real_llm_api(sys_p, user_p, expect_json=False, max_tokens=4096, timeout=28.0)
    if res and len(res.strip()) > 30:
        clean_out = re.sub(r'```[a-zA-Z]*|```', '', res).strip()
        _write_persisted_ai_news(ck, clean_out)
        return clean_out
    return ""

NEWS_IMPACT_KEYWORDS = ["ストップ高", "上方修正", "最高益", "増配", "自社株買い", "TOB", "提携", "急騰", "防衛", "半導体", "NVIDIA", "AI", "SURGE", "BEAT", "ANTHROPIC", "OPENAI", "開示", "決算", "EARNINGS", "UPGRADE", "DOWNGRADE", "GUIDANCE", "TARGET", "BUYBACK", "SEC", "FED", "CHIP", "RATE", "IPO"]
TRUSTED_PRIMARY_MEDIA = ["REUTERS", "ロイター", "BLOOMBERG", "ブルームバーグ", "株探", "KABUTAN", "PR TIMES", "日経", "NIKKEI", "みんかぶ", "MINKABU", "YAHOO FINANCE", "TDNET", "適時開示", "YAHOO!ファイナンス", "MOOMOO"]

def _compute_news_impact_score(title: str, desc: str, source: str = "", age_hours: float = 12.0, stream_tag: str = "") -> int:
    kw_hits = sum(1 for kw in NEWS_IMPACT_KEYWORDS if kw.upper() in f"{title} {desc}".upper())
    src_up = (source or "").upper()
    trust_bonus = 11 if any(tm in src_up for tm in TRUSTED_PRIMARY_MEDIA) else (8 if stream_tag in ("trusted", "tdnet", "kabutan", "yahoo_jp", "moomoo") else 0)
    if age_hours <= 1.0:
        fresh_adj = 25
    elif age_hours <= 3.0:
        fresh_adj = 15
    elif age_hours <= 6.0:
        fresh_adj = 8
    elif age_hours <= 12.0:
        fresh_adj = 0
    else:
        fresh_adj = -15
    return int(np.clip(62 + kw_hits * 4 + trust_bonus + fresh_adj, 40, 99))

@st.cache_data(ttl=300)
def fetch_single_news_rss(cat: str, q: str, stream_tag: str = "broad", max_age_hours: float = 18.0) -> list:
    cb_key = f"rss_{stream_tag}"
    if _ext_cb_is_open(cb_key):
        return []
    out = []
    try:
        if stream_tag == "us_semi":
            url = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=NVDA,TSM,AVGO,AMD&region=US&lang=en-US"
        elif stream_tag == "yahoo_jp":
            url = "https://news.yahoo.co.jp/rss/topics/business.xml"
        else:
            q_when = q if "when:" in str(q) else f"{q} when:1d"
            eff_q = f"{q_when} (site:kabutan.jp OR site:jp.reuters.com OR site:bloomberg.co.jp OR site:minkabu.jp OR site:prtimes.jp)" if stream_tag == "trusted" else q_when
            url = f"https://news.google.com/rss/search?q={urllib.parse.quote(eff_q)}&hl=ja&gl=JP&ceid=JP:ja"
        raw_b = http_get_bytes(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=3.8)
        for it in ET.fromstring(raw_b).findall("./channel/item")[:20]:
            raw_title = (it.findtext("title") or "").strip()
            t = re.sub(r"\s*-\s*[^-]+$", "", raw_title) if stream_tag not in ("us_semi", "yahoo_jp") else raw_title
            desc = re.sub(r"<[^>]+>", "", (it.findtext("description") or "").strip())
            pub_raw = (it.findtext("pubDate") or "").strip(); age_h = _parse_news_age_hours(pub_raw, default_tz=timezone.utc if stream_tag == "us_semi" else JST)
            if age_h > float(max_age_hours): continue
            default_src = "Yahoo Finance US" if stream_tag == "us_semi" else ("Yahoo!ニュース経済" if stream_tag == "yahoo_jp" else "Market Wire")
            src_txt = (it.findtext("source") or default_src).strip()
            if t:
                extracted = [x[0] for x in _extract_tickers_from_text(f"{t} {desc}")]
                out.append({"id": hashlib.md5(f"{stream_tag}_{t}".encode()).hexdigest()[:8], "cat": cat, "title": t, "summary": desc, "link": it.findtext("link") or "https://jp.reuters.com/", "source": src_txt, "stream_tag": stream_tag, "age_hours": round(age_h, 2), "age_label": _format_news_age_label(age_h), "is_breaking": bool(age_h <= 1.0), "pub_date": (pub_raw or now_jst().strftime("%Y-%m-%d %H:%M"))[:25], "extracted_codes": extracted, "impact_score": _compute_news_impact_score(t, desc, src_txt, age_h, stream_tag)})
                if len(out) >= 10: break
        _ext_cb_record_success(cb_key)
    except HttpResponseError as he:
        if he.code == 429:
            _ext_cb_record_fail(cb_key, cooldown_sec=900.0, trip_after=1)
            return []
        record_system_error(f"fetch_single_news_rss:{stream_tag}", he, f"Query: {q}")
    except Exception as e:
        record_system_error(f"fetch_single_news_rss:{stream_tag}", e, f"Query: {q}")
    return out

def _fetch_moomoo_impact_news(max_age_hours: float = 18.0) -> list:
    if _ext_cb_is_open("mm_news"):
        return []
    out, seen_titles = [], set()
    try:
        mm_items = []
        had_mm_err = False
        with ThreadPoolExecutor(max_workers=2) as ex_mm:
            f1 = ex_mm.submit(fetch_moomoo_search_news, "NVDA", 6, "AI", "news_AI")
            f2 = ex_mm.submit(fetch_moomoo_search_news, "earnings", 6, "earnings", "news_earnings")
            for f_res in (f1, f2):
                try:
                    mm_items.extend(f_res.result())
                except Exception:
                    had_mm_err = True
        if had_mm_err and not mm_items:
            _ext_cb_record_fail("mm_news", cooldown_sec=900.0, trip_after=2)
            return []
        if mm_items:
            _ext_cb_record_success("mm_news")
        for it in mm_items:
            t = str(it.get("title") or "").strip()
            nt = re.sub(r"\s+", "", t)
            if not nt or nt in seen_titles:
                continue
            seen_titles.add(nt)
            desc = str(it.get("summary") or t).strip()
            pub_raw = str(it.get("pub_date") or "").strip()
            if not pub_raw:
                continue
            age_h = _parse_news_age_hours(pub_raw)
            if age_h >= 99.0 or age_h > float(max_age_hours):
                continue
            src_txt = f"moomoo({it.get('source') or 'Wire'})"
            extracted = [x[0] for x in _extract_tickers_from_text(f"{t} {desc}")]
            out.append({
                "id": hashlib.md5(f"moomoo_{t}".encode()).hexdigest()[:8],
                "cat": "moomooグローバル速報・レーティング",
                "title": t,
                "summary": desc,
                "link": str(it.get("link") or "https://www.moomoo.com/"),
                "source": src_txt,
                "stream_tag": "moomoo",
                "age_hours": round(age_h, 2),
                "age_label": _format_news_age_label(age_h),
                "is_breaking": bool(age_h <= 1.0),
                "pub_date": (pub_raw or now_jst().strftime("%Y-%m-%d %H:%M"))[:25],
                "extracted_codes": extracted,
                "impact_score": _compute_news_impact_score(t, desc, src_txt, age_h, "moomoo")
            })
    except Exception:
        _ext_cb_record_fail("mm_news", cooldown_sec=900.0, trip_after=2)
    return out

def _fetch_kabutan_realtime_news(max_age_hours: float = 18.0) -> list:
    global _KABUTAN_CB_UNTIL
    with _KABUTAN_CB_LOCK:
        if time.time() < _KABUTAN_CB_UNTIL:
            return []
    out = []
    try:
        url = "https://kabutan.jp/news/marketnews/"
        raw_b = http_get_bytes(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}, timeout=3.8, max_bytes=262144)
        html_txt = raw_b.decode("utf-8", errors="ignore")
        for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", html_txt, re.DOTALL | re.IGNORECASE):
            row_h = m.group(1)
            m_lnk = re.search(r'<a[^>]+href=["\'](/news/marketnews/\?b=[^"\']+)["\'][^>]*>(.*?)</a>', row_h, re.DOTALL | re.IGNORECASE)
            if not m_lnk:
                continue
            href_rel = m_lnk.group(1)
            title_clean = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m_lnk.group(2)))).strip()
            if not title_clean or len(title_clean) < 6:
                continue
            m_tm = re.search(r"(\d{1,2}/\d{1,2}\s+\d{1,2}:\d{2}|\d{1,2}:\d{2})", re.sub(r"<[^>]+>", " ", row_h))
            pub_s = m_tm.group(1) if m_tm else ""
            age_h = _parse_news_age_hours(pub_s)
            if age_h > float(max_age_hours):
                continue
            extracted = [x[0] for x in _extract_tickers_from_text(title_clean)]
            out.append({
                "id": hashlib.md5(f"kabutan_{title_clean}".encode()).hexdigest()[:8],
                "cat": "株探リアルタイム材料速報",
                "title": title_clean,
                "summary": f"株探マーケットニュース一次速報 ({pub_s}): {title_clean}",
                "link": f"https://kabutan.jp{href_rel}",
                "source": "株探(Kabutan)",
                "stream_tag": "kabutan",
                "age_hours": round(age_h, 2),
                "age_label": _format_news_age_label(age_h),
                "is_breaking": bool(age_h <= 1.0),
                "pub_date": pub_s,
                "extracted_codes": extracted,
                "impact_score": _compute_news_impact_score(title_clean, "", "株探(Kabutan)", age_h, "kabutan")
            })
            if len(out) >= 12:
                break
    except HttpResponseError as he:
        if he.code == 405:
            with _KABUTAN_CB_LOCK:
                _KABUTAN_CB_UNTIL = time.time() + 3600.0
            return []
        record_system_error("_fetch_kabutan_realtime_news", he)
    except Exception as e:
        record_system_error("_fetch_kabutan_realtime_news", e)
    return out

def _fetch_tdnet_realtime_disclosures(max_age_hours: float = 18.0) -> list:
    if _ext_cb_is_open("tdnet"):
        return []
    out = []
    try:
        url = "https://webapi.yanoshin.jp/webapi/tdnet/list/recent.json?limit=30"
        raw_b = http_get_bytes(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=6.0)
        data = json.loads(raw_b.decode("utf-8", errors="ignore"))
        items = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        for raw_it in items[:30]:
            it = raw_it.get("Tdnet") if (isinstance(raw_it, dict) and "Tdnet" in raw_it) else raw_it
            if not isinstance(it, dict):
                continue
            c_raw = str(it.get("company_code") or "").strip().upper()
            c4 = c_raw[:4] if len(c_raw) >= 4 else c_raw
            comp_nm = _clean_corp_name(str(it.get("company_name") or ""))
            title_d = str(it.get("title") or "").strip()
            pub_d = str(it.get("pubdate") or "").strip()
            doc_url = str(it.get("document_url") or "https://www.release.tdnet.info/inbs/I_main_00.html").strip()
            if not title_d:
                continue
            age_h = _parse_news_age_hours(pub_d)
            if age_h > float(max_age_hours):
                continue
            full_title = f"【適時開示】{comp_nm}({c4}) {title_d}" if (comp_nm and c4) else f"【適時開示】{title_d}"
            extracted = []
            if re.match(r"^[1-9][0-9]{2}[0-9A-Z]$", c4) and not _is_noise_jp_etf_reit(c4):
                fc_td = f"{c4}.T"
                if fc_td not in DELISTED_OR_INVALID_CODES:
                    extracted.append(fc_td)
                    if comp_nm and fc_td not in STOCK_METADATA_CACHE:
                        STOCK_METADATA_CACHE[fc_td] = {"name": comp_nm, "genre": _infer_genre_from_text(f"{comp_nm} {title_d}"), "theme": "TDnet適時開示速報"}
            for x in _extract_tickers_from_text(full_title):
                if x[0] not in extracted:
                    extracted.append(x[0])
            out.append({
                "id": hashlib.md5(f"tdnet_{c4}_{title_d}_{pub_d}".encode()).hexdigest()[:8],
                "cat": "TDnet適時開示一次速報",
                "title": full_title,
                "summary": f"東証TDnet適時開示 ({pub_d}): {comp_nm} - {title_d}",
                "link": doc_url,
                "source": "TDnet適時開示",
                "stream_tag": "tdnet",
                "age_hours": round(age_h, 2),
                "age_label": _format_news_age_label(age_h),
                "is_breaking": bool(age_h <= 1.0),
                "pub_date": pub_d[:25] if pub_d else now_jst().strftime("%Y-%m-%d %H:%M"),
                "extracted_codes": extracted,
                "impact_score": _compute_news_impact_score(full_title, title_d, "TDnet適時開示", age_h, "tdnet")
            })
            if len(out) >= 12:
                break
        _ext_cb_record_success("tdnet")
    except Exception:
        _ext_cb_record_fail("tdnet", cooldown_sec=1800.0, trip_after=2)
    return out

def _collect_impact_news_with_horizon(max_age_hours: float) -> list:
    out_all, seen = [], set()
    tasks = [
        ("高信頼一次報道・半導体AI", "半導体 OR エヌビディア OR TSMC OR アドバンテスト 株価", "trusted"),
        ("高信頼一次報道・急騰国策", "ストップ高 OR 上方修正 OR 三菱重工 OR 防衛 株", "trusted"),
        ("広域マーケット速報・AI半導体", "半導体 OR エヌビディア OR TSMC OR アドバンテスト 株価", "broad"),
        ("広域マーケット速報・防衛国策", "ストップ高 OR 上方修正 OR 三菱重工 OR 防衛 株", "broad"),
        ("米国半導体・マクロ速報(US)", "NVDA TSM AVGO AMD", "us_semi"),
        ("Yahoo!ファイナンス経済速報", "", "yahoo_jp")
    ]
    with ThreadPoolExecutor(max_workers=9) as ex:
        futs = [ex.submit(fetch_single_news_rss, cat, q, stg, max_age_hours) for cat, q, stg in tasks]
        futs.append(ex.submit(_fetch_kabutan_realtime_news, max_age_hours))
        futs.append(ex.submit(_fetch_tdnet_realtime_disclosures, max_age_hours))
        futs.append(ex.submit(_fetch_moomoo_impact_news, max_age_hours))
        for f in as_completed(futs):
            try:
                for item in f.result():
                    norm_title = re.sub(r"\s+", "", item["title"])
                    if norm_title not in seen: out_all.append(item); seen.add(norm_title)
            except Exception as e: record_system_error("fetch_global_impact_news:futures", e)
    return out_all

def _build_global_impact_news_fresh() -> list:
    out_all = _collect_impact_news_with_horizon(18.0)
    if len(out_all) < 3:
        seen_titles = {re.sub(r"\s+", "", x["title"]) for x in out_all}
        for extra_it in _collect_impact_news_with_horizon(24.0):
            nt = re.sub(r"\s+", "", extra_it["title"])
            if nt not in seen_titles:
                out_all.append(extra_it)
                seen_titles.add(nt)
    ticker_source_streams = {}
    for it in out_all:
        for tc in it.get("extracted_codes", []): ticker_source_streams.setdefault(tc, set()).add(it.get("stream_tag", "broad"))
    for it in out_all:
        cross_streams = set()
        for tc in it.get("extracted_codes", []): cross_streams |= ticker_source_streams.get(tc, set())
        if len(cross_streams) >= 2: it["impact_score"] = int(np.clip(it.get("impact_score", 65) + (len(cross_streams) - 1) * 6, 45, 99)); it["cross_verified"] = True
        else: it["cross_verified"] = False
        age_v = float(it.get("age_hours", 12.0))
        it["age_label"] = _format_news_age_label(age_v)
        it["is_breaking"] = bool(age_v <= 1.0)
        it["detail"] = analyze_news_impact_and_links(it["title"], it["cat"], it.get("summary", ""))
    sort_fn = lambda x: (1 if float(x.get("age_hours", 99.0)) <= 1.0 else 0, x.get("impact_score", 60), -float(x.get("age_hours", 99.0)))
    mm_items = sorted([x for x in out_all if x.get("stream_tag") == "moomoo"], key=sort_fn, reverse=True)
    other_items = sorted([x for x in out_all if x.get("stream_tag") != "moomoo"], key=sort_fn, reverse=True)
    reserved_mm = mm_items[:3]
    reserved_ids = {x.get("id") for x in reserved_mm}
    rem_pool = sorted([x for x in (mm_items[3:] + other_items) if x.get("id") not in reserved_ids], key=sort_fn, reverse=True)
    merged_top12 = sorted(reserved_mm + rem_pool[:max(0, 12 - len(reserved_mm))], key=sort_fn, reverse=True)
    return merged_top12[:12]

def _compute_news_list_signature(items: list) -> str:
    if not items:
        return "empty"
    sig_parts = [f"{x.get('id','')}:{x.get('impact_score',0)}:{int(bool(x.get('is_breaking')))}" for x in items[:12]]
    return hashlib.md5("|".join(sig_parts).encode("utf-8")).hexdigest()[:12]

@st.cache_resource
def _get_bg_news_refresher():
    state = {"lock": threading.RLock(), "items": None, "news_sig": "init", "updated_ts": 0.0, "updated_hm": "--:--", "started": False}
    def _refresh_once():
        fresh_items = _build_global_impact_news_fresh()
        sig = _compute_news_list_signature(fresh_items)
        now_ts = time.time()
        now_hm = now_jst().strftime("%H:%M")
        with state["lock"]:
            state["items"] = fresh_items
            state["news_sig"] = sig
            state["updated_ts"] = now_ts
            state["updated_hm"] = now_hm
        try:
            db_set("last_bg_news_cache", {"items": fresh_items, "news_sig": sig, "updated_ts": now_ts, "updated_hm": now_hm}, persist_supabase=False)
        except Exception:
            pass
    def _news_daemon_loop():
        time.sleep(0.0)
        with state["lock"]:
            need_warmup = (state.get("items") is None)
        if need_warmup:
            try:
                _refresh_once()
            except Exception as e:
                record_system_error("_bg_news_refresher:warmup", e)
        while True:
            time.sleep(150.0)
            try:
                _refresh_once()
            except Exception as e:
                record_system_error("_bg_news_refresher:loop", e)
    with state["lock"]:
        if not state["started"]:
            t = threading.Thread(target=_news_daemon_loop, name="YamashishiBgNewsRefresher", daemon=True)
            t.start()
            state["started"] = True
    return state

def get_bg_news_snapshot(force_sync_if_empty: bool = True) -> dict:
    bg = _get_bg_news_refresher()
    with bg["lock"]:
        items = bg.get("items")
        if isinstance(items, list):
            return {"items": items, "news_sig": str(bg.get("news_sig", "init")), "updated_ts": float(bg.get("updated_ts", 0.0)), "updated_hm": str(bg.get("updated_hm", "--:--"))}
    cached_db = db_get("last_bg_news_cache", None, deepcopy_result=False)
    if isinstance(cached_db, dict) and isinstance(cached_db.get("items"), list):
        with bg["lock"]:
            if bg.get("items") is None:
                bg["items"] = cached_db["items"]
                bg["news_sig"] = str(cached_db.get("news_sig", "init"))
                bg["updated_ts"] = float(cached_db.get("updated_ts", 0.0))
                bg["updated_hm"] = str(cached_db.get("updated_hm", "--:--"))
        return {"items": cached_db["items"], "news_sig": str(cached_db.get("news_sig", "init")), "updated_ts": float(cached_db.get("updated_ts", 0.0)), "updated_hm": str(cached_db.get("updated_hm", "--:--"))}
    return {"items": [], "news_sig": "init", "updated_ts": 0.0, "updated_hm": "--:--"}

def fetch_global_impact_news() -> list:
    return get_bg_news_snapshot(force_sync_if_empty=True).get("items", [])

def get_cached_impact_news() -> list:
    if st.session_state.get("navigation_page") in ("MANUAL", "ADMIN", "DEEP_DIVE"):
        return []
    return fetch_global_impact_news()

def _extract_ipo_schedule_details(text_blob: str, is_unlisted_rumor: bool = False) -> dict:
    txt = str(text_blob or "")
    listing_date_disp = "上場準備・承認観測中（JPX/SEC公式参照）" if is_unlisted_rumor else "直近承認・スケジュール確認中（JPX公式参照）"
    m_date = re.search(r"(?:上場日|上場予定|新規上場)[\s:：]*([0-9]{4}[/\-年][0-9]{1,2}[/\-月][0-9]{1,2}日?|[0-9]{1,2}月[0-9]{1,2}日)", txt)
    if m_date:
        raw_d = m_date.group(1)
        m_ymd = re.match(r"([0-9]{4})[/\-年]([0-9]{1,2})[/\-月]([0-9]{1,2})", raw_d)
        listing_date_disp = f"{int(m_ymd.group(1)):04d}-{int(m_ymd.group(2)):02d}-{int(m_ymd.group(3)):02d}" if m_ymd else raw_d
    elif not is_unlisted_rumor:
        m_md_any = re.search(r"([0-9]{1,2}月[0-9]{1,2}日)(?:に)?(?:東証|新規上場|上場)", txt)
        if m_md_any: listing_date_disp = m_md_any.group(1)
    m_price = re.search(r"(?:公開価格|公募価格|想定価格|仮条件)[\s:：]*([0-9,]+(?:\s*[〜~\-]\s*[0-9,]+)?\s*円)", txt)
    m_bb = re.search(r"(?:ブックビルディング|BB期間|需要申告)[\s:：]*([0-9]{1,2}月[0-9]{1,2}日\s*[〜~\-]\s*[0-9]{1,2}月[0-9]{1,2}日|[0-9]{1,2}/[0-9]{1,2}\s*[〜~\-]\s*[0-9]{1,2}/[0-9]{1,2})", txt)
    m_uw = re.search(r"(?:主幹事)[\s:：]*([^\s、。,\(\)（）]{2,20}(?:証券|モルガン|サックス))", txt)
    m_mkt = re.search(r"(東証プライム|東証スタンダード|東証グロース|NASDAQ|NYSE)", txt)
    return {
        "listing_date_disp": listing_date_disp,
        "offer_info": m_price.group(1).strip() if m_price else "未公表 / 観測中",
        "bb_info": m_bb.group(1).strip() if m_bb else "スケジュール確認中",
        "lead_underwriter": m_uw.group(1).strip() if m_uw else "JPX/SEC目論見書参照",
        "market": m_mkt.group(1).strip() if m_mkt else "東証グロース/スタンダード"
    }

@st.cache_data(ttl=1800)
def _fetch_jpx_new_listings() -> list:
    records, seen = [], set()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}
    urls = [
        "https://www.jpx.co.jp/listing/stocks/new/index.html",
        "https://finance.yahoo.co.jp/stocks/ipo"
    ]
    for u in urls:
        try:
            raw_b = http_get_bytes(u, headers=headers, timeout=5.0, max_bytes=327680)
            html_txt = raw_b.decode("utf-8", errors="ignore")
            clean_txt = re.sub(r"<[^>]+>", " ", html.unescape(html_txt))
            clean_txt = re.sub(r"\s+", " ", clean_txt)
            for m in re.finditer(r"([0-9]{4}/[0-9]{1,2}/[0-9]{1,2})\s+([^\s]{2,24})\s+([1-9][0-9]{2}[0-9A-Z])", clean_txt):
                ld_raw, nm_raw, c4_raw = m.group(1), _clean_corp_name(m.group(2)), m.group(3).upper()
                if re.match(r"^202[0-9]$", c4_raw) or _is_noise_jp_etf_reit(c4_raw): continue
                if c4_raw in seen: continue
                seen.add(c4_raw)
                parts_d = ld_raw.split("/")
                ld_norm = f"{int(parts_d[0]):04d}-{int(parts_d[1]):02d}-{int(parts_d[2]):02d}"
                records.append({"code4": c4_raw, "full_code": f"{c4_raw}.T", "name": nm_raw, "listing_date": ld_norm, "source": "JPX/YahooIPO"})
            for m2 in re.finditer(r"([^\s「」『』【】\(\)（）]{2,20})\s*[\(（]\s*([1-9][0-9]{2}[0-9A-Z])\s*[\)）]", clean_txt):
                nm_raw, c4_raw = _clean_corp_name(m2.group(1)), m2.group(2).upper()
                if re.match(r"^202[0-9]$", c4_raw) or _is_noise_jp_etf_reit(c4_raw) or c4_raw in seen: continue
                seen.add(c4_raw)
                records.append({"code4": c4_raw, "full_code": f"{c4_raw}.T", "name": nm_raw, "listing_date": "", "source": "JPX/YahooIPO"})
        except Exception as e:
            record_system_error("_fetch_jpx_new_listings:url", e, f"URL: {u}")
    return records[:30]

def _verify_ipo_status_multisource(card_obj: dict) -> dict:
    item = dict(card_obj)
    name_jp = str(item.get("name", "")).strip()
    en_name = str(item.get("en_name") or name_jp.split("（")[0]).strip()
    is_us = bool(item.get("is_us", False)) or ("米国" in str(item.get("market", ""))) or ("🟣" in str(item.get("stage_label", "")))
    c_raw = str(item.get("code", "未定")).strip().upper()
    headers_web = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36", "Accept": "application/json,text/html,*/*"}
    sec_ua = _safe_get_env_or_secret("SEC_USER_AGENT")

    en_tokens = [tok.upper() for tok in re.findall(r"[A-Za-z0-9]{3,}", en_name) if tok.upper() not in {"INC", "CORP", "LTD", "HOLDINGS", "GROUP", "STARLINK", "TECH", "AI", "ENERGY", "LAB", "LABS", "SPACE", "FINANCE", "CAPITAL", "SYSTEMS", "DATA", "CLOUD"}]
    if not en_tokens and en_name:
        en_tokens = [en_name.upper()]

    def _matches_en_strict(target_text: str) -> bool:
        if not target_text:
            return False
        t_up = target_text.upper()
        if en_name and re.search(rf"(?<![A-Z0-9]){re.escape(en_name.upper())}(?![A-Z0-9])", t_up):
            return True
        return bool(en_tokens) and all(re.search(rf"(?<![A-Z0-9]){re.escape(tk)}(?![A-Z0-9])", t_up) for tk in en_tokens)

    def _src_a_market() -> dict:
        res_a = {"ok": False, "listed": False, "ticker": "", "exchange": "", "listing_date": "", "first_open": None, "curr_px": None, "chg_pct": 0.0, "rvol": 1.0, "period_range": "-", "from_high_pct": 0.0, "ann_vol": 0.0, "turnover_m": 0.0, "curr_vol": 0, "summary": "未確認"}
        cand_syms = []
        if re.match(r"^[1-9][0-9]{2}[0-9A-Z]$", c_raw):
            cand_syms.append(f"{c_raw}.T")
        elif re.match(r"^[A-Z]{1,5}$", c_raw) and c_raw not in {"未定", "IPO", "SEC", "JPX"}:
            cand_syms.append(c_raw)

        try:
            q_url = f"https://query1.finance.yahoo.com/v1/finance/search?q={urllib.parse.quote(en_name)}&quotesCount=6&newsCount=0"
            raw_b = http_get_bytes(q_url, headers=headers_web, timeout=4.0)
            data = json.loads(raw_b.decode("utf-8", errors="ignore"))
            res_a["ok"] = True
            for q in (data.get("quotes") or []):
                if not isinstance(q, dict): continue
                if str(q.get("quoteType", "")).upper() != "EQUITY": continue
                sym = str(q.get("symbol", "")).strip().upper()
                if not sym or sym in DELISTED_OR_INVALID_CODES: continue
                q_names = f"{q.get('longname', '')} {q.get('shortname', '')}".upper()
                if _matches_en_strict(q_names):
                    if sym not in cand_syms:
                        cand_syms.append(sym)
                    if not res_a["exchange"]:
                        res_a["exchange"] = str(q.get("exchDisp") or q.get("exchange") or "")
        except Exception as e_s:
            record_system_error("_verify_ipo:market_search", e_s, en_name)

        for sym in cand_syms[:3]:
            try:
                df_h = yf.Ticker(sym).history(period="max", interval="1d", auto_adjust=False)
                if df_h is not None and not df_h.empty:
                    df_c = df_h.dropna(subset=["Close", "Volume"]).sort_index()
                    df_c = df_c[(df_c["Close"] > 0) & (df_c["Volume"] > 0)]
                    if len(df_c) >= 1:
                        res_a["ok"] = True
                        res_a["listed"] = True
                        res_a["ticker"] = sym
                        cl = df_c["Close"].values.astype(float)
                        op = df_c["Open"].values.astype(float)
                        hi = df_c["High"].values.astype(float)
                        lo = df_c["Low"].values.astype(float)
                        vo = df_c["Volume"].values.astype(float)
                        curr_px = float(cl[-1])
                        prev_px = float(cl[-2]) if len(cl) >= 2 else float(op[-1])
                        chg_pct = round(((curr_px - prev_px) / max(prev_px, 1e-4)) * 100.0, 2)
                        first_dt = df_c.index[0].strftime("%Y-%m-%d") if hasattr(df_c.index[0], "strftime") else ""
                        first_op = round(float(op[0]), 2) if float(op[0]) > 0 else round(float(cl[0]), 2)
                        sub_1m = df_c.tail(22)
                        hi_1m, lo_1m = float(sub_1m["High"].max()), float(sub_1m["Low"].min())
                        from_hi = round(((curr_px - hi_1m) / max(hi_1m, 1e-4)) * 100.0, 2)
                        rvol = round(float(vo[-1]) / max(float(np.mean(vo[-6:-1])) if len(vo) >= 6 else float(np.mean(vo)), 1.0), 2)
                        rets = np.diff(cl[-30:]) / np.maximum(cl[-30:-1], 1e-4) if len(cl) >= 4 else np.array([])
                        ann_v = round(float(np.std(rets) * np.sqrt(252) * 100.0), 1) if len(rets) >= 3 else 0.0
                        is_jp_s = sym.endswith(".T")
                        rng_s = f"{lo_1m:,.0f}円〜{hi_1m:,.0f}円" if is_jp_s else f"${lo_1m:,.2f}〜${hi_1m:,.2f}"
                        res_a.update({
                            "listing_date": first_dt,
                            "first_open": first_op,
                            "curr_px": curr_px,
                            "chg_pct": chg_pct,
                            "rvol": rvol,
                            "period_range": rng_s,
                            "from_high_pct": from_hi,
                            "ann_vol": ann_v,
                            "turnover_m": round((curr_px * float(vo[-1])) / 1_000_000.0, 1),
                            "curr_vol": int(vo[-1]),
                            "summary": f"上場済({sym})"
                        })
                        return res_a
            except Exception as e_yf:
                record_system_error(f"_verify_ipo:yf:{sym}", e_yf)
        if res_a["ok"]:
            res_a["summary"] = "未上場(売買履歴なし)"
        return res_a

    def _src_b_regulator() -> dict:
        res_b = {"ok": False, "approved": False, "listed_doc": False, "doc_type": "", "filing_date": "", "code4": "", "summary": "未確認"}
        if is_us:
            if not sec_ua:
                res_b["summary"] = "SEC(SEC_USER_AGENT未設定・未確認)"
                res_b["ok"] = False
                return res_b
            headers_sec = {"User-Agent": sec_ua, "Accept": "application/json"}
            try:
                sec_url = f"https://efts.sec.gov/LATEST/search-index?q={urllib.parse.quote(en_name)}&forms=S-1,424B4,8-A12B"
                raw_b = http_get_bytes(sec_url, headers=headers_sec, timeout=4.5)
                sdata = json.loads(raw_b.decode("utf-8", errors="ignore"))
                res_b["ok"] = True
                hits = (((sdata or {}).get("hits") or {}).get("hits") or [])
                matched_forms, latest_dt = [], ""
                for h in hits[:10]:
                    src_d = h.get("_source") or {}
                    disp_names = " ".join(src_d.get("display_names") or []).upper()
                    if _matches_en_strict(disp_names):
                        frm = str(src_d.get("form") or "").upper()
                        fdt = str(src_d.get("file_date") or "")
                        if frm: matched_forms.append(frm)
                        if fdt and fdt > latest_dt: latest_dt = fdt
                if matched_forms:
                    res_b["approved"] = True
                    res_b["filing_date"] = latest_dt
                    if any(f in matched_forms for f in ("424B4", "8-A12B")):
                        res_b["listed_doc"] = True
                        res_b["doc_type"] = "424B4/8-A12B確定"
                        res_b["summary"] = f"SEC({res_b['doc_type']}:{latest_dt})"
                    else:
                        res_b["doc_type"] = matched_forms[0]
                        res_b["summary"] = f"SEC({matched_forms[0]}提出:{latest_dt})"
                else:
                    res_b["summary"] = "SEC(S-1未提出)"
            except Exception as e_sec:
                record_system_error("_verify_ipo:sec", e_sec, en_name)
        else:
            try:
                jpx_list = _fetch_jpx_new_listings()
                res_b["ok"] = True
                nm_clean = re.sub(r"（.*?）", "", name_jp).strip()
                for rec in jpx_list:
                    if (c_raw != "未定" and rec["code4"] == c_raw) or (nm_clean and nm_clean in rec["name"]) or (en_name and en_name.upper() in rec["name"].upper()):
                        res_b["approved"] = True
                        res_b["code4"] = rec["code4"]
                        res_b["filing_date"] = rec["listing_date"]
                        res_b["summary"] = f"JPX承認({rec['code4']}/{rec['listing_date'] or '予定'})"
                        break
                if not res_b["approved"]:
                    res_b["summary"] = "JPX(新規承認未掲載)"
            except Exception as e_jpx:
                record_system_error("_verify_ipo:jpx", e_jpx, name_jp)
        return res_b

    def _src_c_portal() -> dict:
        res_c = {"ok": False, "portal_hit": False, "summary": "未確認", "headlines": []}
        try:
            if is_us:
                q_p = f'"{en_name}" (NASDAQ OR NYSE OR "IPO" OR "S-1")'
                hits_p = search_single_query(q_p, 4, trusted_only=True, max_age_hours=720.0, lang="en")
                res_c["ok"] = True
                res_c["headlines"] = hits_p
                res_c["portal_hit"] = len(hits_p) > 0
                res_c["summary"] = f"米金融メディア({len(hits_p)}件)"
            else:
                q_p = f'"{name_jp.split("（")[0]}" ("新規上場" OR "公開価格" OR "初値")'
                hits_p = search_single_query(q_p, 4, trusted_only=True, max_age_hours=720.0, lang="ja")
                res_c["ok"] = True
                res_c["headlines"] = hits_p
                res_c["portal_hit"] = len(hits_p) > 0
                res_c["summary"] = f"国内金融ポータル({len(hits_p)}件)"
        except Exception as e_p:
            record_system_error("_verify_ipo:portal", e_p, en_name)
        return res_c

    def _src_d_news() -> dict:
        res_d = {"ok": False, "listed_signals": 0, "pre_signals": 0, "headlines": [], "summary": "未確認"}
        try:
            h_ja = search_single_query(item.get("query", f'"{name_jp.split("（")[0]}" IPO'), 5, trusted_only=False, max_age_hours=720.0, lang="ja")
            h_en = search_single_query(f'"{en_name}" ("IPO" OR "went public" OR "began trading" OR "ticker" OR "S-1")', 5, trusted_only=False, max_age_hours=720.0, lang="en")
            all_h = list(dict.fromkeys(h_ja + h_en))
            res_d["ok"] = True
            res_d["headlines"] = all_h
            listed_kws = ["上場した", "新規上場した", "初値", "売買開始", "取引開始", "WENT PUBLIC", "BEGAN TRADING", "IPO DEBUT", "LISTS ON NASDAQ", "LISTS ON NYSE", "TRADES UNDER", "NOW TRADING"]
            pre_kws = ["上場観測", "上場準備", "申請準備", "上場検討", "CONSIDERING IPO", "PLANS TO GO PUBLIC", "EYES IPO", "CONFIDENTIALLY FILED", "RUMORED"]
            blob = " \n ".join(all_h).upper()
            l_cnt = sum(1 for kw in listed_kws if kw in blob)
            p_cnt = sum(1 for kw in pre_kws if kw in blob)
            res_d["listed_signals"] = l_cnt
            res_d["pre_signals"] = p_cnt
            res_d["summary"] = f"日英報道(上場言及{l_cnt}/観測{p_cnt})"
        except Exception as e_n:
            record_system_error("_verify_ipo:news", e_n, en_name)
        return res_d

    with ThreadPoolExecutor(max_workers=4) as ex:
        fa = ex.submit(_src_a_market)
        fb = ex.submit(_src_b_regulator)
        fc = ex.submit(_src_c_portal)
        fd = ex.submit(_src_d_news)
        ra, rb, rc, rd = fa.result(), fb.result(), fc.result(), fd.result()

    sources_checked = sum(1 for r_x in (ra, rb, rc, rd) if r_x.get("ok"))
    today_dt = now_jst().replace(tzinfo=None)

    if ra.get("listed") or (rb.get("listed_doc") and rd.get("listed_signals", 0) >= 2):
        verified_status = "LISTED"
        resolved_ticker = ra.get("ticker") or (f"{c_raw}.T" if re.match(r"^[1-9][0-9]{2}[0-9A-Z]$", c_raw) else c_raw)
        ld_str = ra.get("listing_date") or rb.get("filing_date") or ""
        days_since = 0
        if ld_str:
            try:
                days_since = max(0, (today_dt - datetime.strptime(ld_str[:10], "%Y-%m-%d")).days)
            except Exception: pass
        item["verified_status"] = "LISTED"
        item["resolved_ticker"] = resolved_ticker
        item["listing_date"] = ld_str
        item["days_since_listing"] = days_since
        item["market_data"] = ra
    elif rb.get("approved"):
        verified_status = "APPROVED"
        item["verified_status"] = "APPROVED"
        if rb.get("code4") and c_raw == "未定":
            item["code"] = rb["code4"]
        if rb.get("filing_date"):
            item["listing_date_disp"] = f"{rb['filing_date']}（{rb.get('doc_type') or '承認確認済'}）"
        item["stage_label"] = "🔴 上場承認・申請確認済（複数ソース検証）"
        if rb.get("doc_type"):
            item["bb_info"] = f"{rb['doc_type']} 提出確認済（{rb.get('filing_date','-')}）"
    else:
        verified_status = "PRE_IPO"
        item["verified_status"] = "PRE_IPO"
        if is_us:
            item["stage_label"] = "🟣 米国メガIPO観測（マルチソース未上場確認）"
            item["listing_date_disp"] = "未上場・上場観測中（SEC/市場データ確認済）"
        else:
            item["stage_label"] = "🟠 上場準備・承認観測中（マルチソース未上場確認）"
            item["listing_date_disp"] = "未上場・上場準備中（JPX/市場データ確認済）"

    merged_headlines = list(dict.fromkeys((rc.get("headlines") or []) + (rd.get("headlines") or [])))
    today_tag = now_jst().strftime("%d %b %Y")
    buzz_cnt = len(merged_headlines)
    recent_cnt = sum(1 for h in merged_headlines if today_tag in h or "時間前" in h or "分前" in h or "hours ago" in h)
    item["heat_score"] = int(np.clip(buzz_cnt * 12 + recent_cnt * 10, 0, 99))
    if merged_headlines:
        item["latest_headline"] = re.sub(r"\(.*?\)|\[.*?\]", "", merged_headlines[0]).strip()

    item["verify_sources_count"] = int(sources_checked)
    item["verify_badge_text"] = f"🔍 複数ソース検証({int(sources_checked)}/4): {ra['summary']} / {rb['summary']} / {rc['summary']} / {rd['summary']}"

    code_for_link = str(item.get("resolved_ticker") or item.get("code") or "未定").strip()
    if code_for_link.endswith(".T"):
        c4_l = code_for_link.replace(".T", "")
        item["kabutan_url"] = f"https://kabutan.jp/stock/?code={c4_l}"
        item["yahoo_url"] = f"https://finance.yahoo.co.jp/quote/{c4_l}.T"
        item["jpx_ipo_url"] = "https://www.jpx.co.jp/listing/stocks/new/index.html"
    elif re.match(r"^[1-9][0-9]{2}[0-9A-Z]$", code_for_link):
        item["kabutan_url"] = f"https://kabutan.jp/stock/?code={code_for_link}"
        item["yahoo_url"] = f"https://finance.yahoo.co.jp/quote/{code_for_link}.T"
        item["jpx_ipo_url"] = "https://www.jpx.co.jp/listing/stocks/new/index.html"
    elif item.get("verified_status") == "LISTED" and re.match(r"^[A-Z]{1,5}$", code_for_link):
        item["kabutan_url"] = f"https://www.sec.gov/edgar/searchedgar/companysearch"
        item["yahoo_url"] = f"https://finance.yahoo.com/quote/{code_for_link}"
        item["jpx_ipo_url"] = "https://www.sec.gov/edgar/searchedgar/companysearch"
    else:
        q_enc = urllib.parse.quote(en_name)
        item["kabutan_url"] = f"https://kabutan.jp/news/?q={q_enc}"
        item["yahoo_url"] = f"https://finance.yahoo.com/lookup?s={q_enc}" if is_us else f"https://finance.yahoo.co.jp/search/?query={q_enc}"
        item["jpx_ipo_url"] = "https://www.sec.gov/edgar/searchedgar/companysearch" if is_us else "https://www.jpx.co.jp/listing/stocks/new/index.html"
    return item

@st.cache_data(ttl=600)
def fetch_upcoming_jpx_ipo_schedule() -> list:
    schedule_items, seen_names = [], set()
    for jrec in _fetch_jpx_new_listings()[:6]:
        nm = jrec.get("name", "")
        c4 = jrec.get("code4", "")
        ld = jrec.get("listing_date", "")
        if not nm or nm in seen_names: continue
        seen_names.add(nm)
        schedule_items.append({
            "code": c4 or "未定",
            "en_name": nm,
            "is_us": False,
            "stage_label": "🔴 東証新規上場承認・公式スケジュール抽出",
            "name": nm,
            "market": "東証グロース/スタンダード/プライム",
            "listing_date_disp": ld if ld else "直近承認・スケジュール確認中（JPX公式参照）",
            "offer_info": "JPX/目論見書参照",
            "bb_info": "スケジュール確認中",
            "lead_underwriter": "JPX目論見書参照",
            "absorption_scale": "目論見書・JPX公表値参照",
            "theme": "東証新規上場承認・IPOセカンダリー注目企業",
            "business_desc": f"JPX新規上場会社情報・金融ポータルで確認された注目IPO企業です（証券コード: {c4}）。",
            "supply_outlook": "上場初日は公開価格と初値の乖離率（公募比）および寄り付き後のVWAP維持が最重要ポイントです。初値高騰後の飛びつき買いは避け、OR15分レンジ形成後の押し目反発を確認してからエントリーしてください。",
            "latest_headline": f"新規上場承認確認: {nm} ({c4})",
            "query": f'"{nm}" IPO'
        })

    queries = [
        ('("新規上場" OR "上場承認") ("東証グロース" OR "東証プライム" OR "東証スタンダード" OR "公開価格")', "ja"),
        ('site:finance.yahoo.co.jp/stocks/ipo OR site:kabutan.jp "新規上場承認"', "ja"),
        ('("Anthropic" OR "OpenAI" OR "SpaceX" OR "Databricks" OR "Stripe") ("IPO" OR "S-1" OR "NASDAQ" OR "NYSE")', "en"),
    ]
    all_hits = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for f in as_completed([ex.submit(search_single_query, q, 6, False, 720.0, lng) for q, lng in queries]):
            try: all_hits.extend(f.result())
            except Exception as e_q: record_system_error("fetch_upcoming_jpx_ipo_schedule:q", e_q)

    for h in all_hits:
        clean_h = re.sub(r"\[.*?\]", "", h).strip()
        if not clean_h: continue
        is_us_mega = any(k in clean_h.upper() for k in ["ANTHROPIC", "OPENAI", "SPACEX", "DATABRICKS", "STRIPE", "S-1", "NASDAQ", "NYSE"])
        det = _extract_ipo_schedule_details(clean_h, is_unlisted_rumor=is_us_mega)
        codes_found = [dc for dc in dict.fromkeys(re.findall(r"(?<![0-9A-Za-z])([1-9][0-9]{2}[0-9A-Z])(?![0-9A-Za-z])", clean_h)) if not re.match(r"^202[0-9]$", dc)]
        corp_name = ""
        if codes_found:
            c4 = codes_found[0]
            m_nm = re.search(rf"([^\s「」『』【】\(\)（）]{{2,18}})\s*[\(（<＜\[]?\s*{re.escape(c4)}", clean_h)
            if m_nm: corp_name = _clean_corp_name(m_nm.group(1))
            if not corp_name or corp_name == c4:
                corp_name = resolve_ticker_metadata(f"{c4}.T").get("name", f"東証{c4}")
        else:
            m_c2 = re.search(r"([^\s「」『』【】\(\)（）]{2,18})(?:が|、)(?:東証|新規上場|上場承認)", clean_h)
            if m_c2: corp_name = _clean_corp_name(m_c2.group(1))
        if corp_name and corp_name not in seen_names and not any(ng in corp_name for ng in ["東証", "新規上場", "承認", "一覧", "スケジュール", "IPO"]):
            seen_names.add(corp_name)
            code_disp = codes_found[0] if codes_found else "未定"
            schedule_items.append({
                "code": code_disp,
                "en_name": corp_name,
                "is_us": is_us_mega,
                "stage_label": "🔴 東証新規上場承認・直近スケジュール抽出",
                "name": corp_name,
                "market": det["market"],
                "listing_date_disp": det["listing_date_disp"],
                "offer_info": det["offer_info"],
                "bb_info": det["bb_info"],
                "lead_underwriter": det["lead_underwriter"],
                "absorption_scale": "目論見書・JPX公表値参照",
                "theme": "東証新規上場承認・IPOセカンダリー注目企業",
                "business_desc": f"直近の市場報道・新規上場承認情報において確認された注目IPO企業です。{clean_h[:110]}",
                "supply_outlook": "上場初日は公開価格と初値の乖離率（公募比）および寄り付き後のVWAP維持が最重要ポイントです。初値高騰後の飛びつき買いは避け、OR15分レンジ形成後の押し目反発を確認してからエントリーしてください。",
                "latest_headline": clean_h,
                "query": f'"{corp_name}" IPO'
            })
        if len(schedule_items) >= 6: break
    return schedule_items

@st.cache_data(ttl=86400)
def _resolve_dynamic_ipo_listing_info(full_code: str) -> dict:
    if full_code in IPO_HISTORICAL_META:
        return dict(IPO_HISTORICAL_META[full_code])
    df_max = None
    try:
        df_max = yf.Ticker(full_code).history(period="max", interval="1d", auto_adjust=False)
        if df_max is not None and not df_max.empty:
            df_max = df_max.dropna(subset=["Open", "Close"]).sort_index()
    except Exception as e:
        record_system_error(f"_resolve_dynamic_ipo_listing_info:hist:{full_code}", e)
    yf_first_open = float(df_max["Open"].iloc[0]) if (df_max is not None and not df_max.empty and float(df_max["Open"].iloc[0]) > 0) else None
    yf_first_dt = df_max.index[0].strftime("%Y-%m-%d") if (df_max is not None and not df_max.empty and hasattr(df_max.index[0], "strftime")) else ""
    if yf_first_open is not None:
        return {"listing_date": yf_first_dt or now_jst().strftime("%Y-%m-%d"), "offer_price": None, "initial_price": round(yf_first_open, 2), "lead_underwriter": "取引所新規上場（実測履歴特定）", "absorption_scale": "市場データ自動検出", "note": "※公開価格は非公表/未登録のため初日始値を初値（実測）として表示"}
    return {"listing_date": now_jst().strftime("%Y-%m-%d"), "offer_price": None, "initial_price": None, "lead_underwriter": "東証グロース/新規発掘", "absorption_scale": "市場データ自動検出", "note": ""}

@st.cache_data(ttl=300)
def fetch_real_ipo_growth_analysis() -> dict:
    extracted_ipo_firms = fetch_upcoming_jpx_ipo_schedule()
    combined_candidates, seen_up_names = [], set()
    for it in extracted_ipo_firms:
        nm_k = re.sub(r"\s+", "", it["name"].split("（")[0]).upper()
        if nm_k not in seen_up_names:
            seen_up_names.add(nm_k); combined_candidates.append(dict(it))
    for w_it in UPCOMING_IPO_WATCHLIST:
        nm_k = re.sub(r"\s+", "", w_it["name"].split("（")[0]).upper()
        if nm_k not in seen_up_names and len(combined_candidates) < 12:
            seen_up_names.add(nm_k); combined_candidates.append(dict(w_it))

    verified_cards = []
    with ThreadPoolExecutor(max_workers=5) as ex:
        for f in as_completed([ex.submit(_verify_ipo_status_multisource, c) for c in combined_candidates]):
            try: verified_cards.append(f.result())
            except Exception as e: record_system_error("fetch_real_ipo_growth_analysis:verify", e)

    upcoming_cards, promoted_listed_items, verify_badge_by_code = [], [], {}
    for vc in verified_cards:
        v_status = vc.get("verified_status", "PRE_IPO")
        v_badge = str(vc.get("verify_badge_text", ""))
        if v_status == "LISTED":
            tkr_full = str(vc.get("resolved_ticker") or "").strip().upper()
            if tkr_full:
                verify_badge_by_code[tkr_full] = v_badge
                promoted_listed_items.append(vc)
        else:
            upcoming_cards.append(vc)

    upcoming_cards.sort(key=lambda x: (0 if x.get("verified_status") == "APPROVED" else (1 if "🟣" in x.get("stage_label", "") else 2), -x.get("heat_score", 60)))

    dynamic_ipo_pool, seen_ipo_codes = list(REAL_IPO_GROWTH_UNIVERSE), {it[0] for it in REAL_IPO_GROWTH_UNIVERSE} | DELISTED_OR_INVALID_CODES
    promoted_meta_map = {}
    for p_it in promoted_listed_items:
        tkr_f = str(p_it.get("resolved_ticker") or "").strip().upper()
        if not tkr_f or tkr_f in DELISTED_OR_INVALID_CODES: continue
        promoted_meta_map[tkr_f] = p_it
        if tkr_f not in seen_ipo_codes:
            seen_ipo_codes.add(tkr_f)
            mkt_lbl = p_it.get("market_data", {}).get("exchange") or ("米国NASDAQ/NYSE" if not tkr_f.endswith(".T") else "東証上場")
            dynamic_ipo_pool.insert(0, (tkr_f, p_it.get("name", tkr_f), mkt_lbl, p_it.get("theme", "新規上場IPO")))
            STOCK_METADATA_CACHE[tkr_f] = {"name": p_it.get("name", tkr_f), "genre": _infer_genre_from_text(p_it.get("theme", "")), "theme": p_it.get("theme", "新規上場IPO")}

    try:
        for snip in search_single_query('("IPO" OR "新規上場" OR "東証グロース") 株価 急騰', 8, trusted_only=False, max_age_hours=720.0):
            for fc, nm, _, th in _extract_tickers_from_text(snip):
                if fc.endswith(".T") and fc not in seen_ipo_codes:
                    seen_ipo_codes.add(fc); dynamic_ipo_pool.append((fc, nm, "東証グロース/新規発掘", th))
                    if len(dynamic_ipo_pool) >= 24: break
    except Exception as e_disc:
        record_system_error("fetch_real_ipo_growth_analysis:discover", e_disc)

    codes = [c for c, _, _, _ in dynamic_ipo_pool]
    raw = None
    try: raw = yf.download(codes, period="1mo", interval="1d", group_by="ticker", threads=True, progress=False, timeout=10.0, auto_adjust=False)
    except Exception as e: record_system_error("fetch_real_ipo_growth_analysis:download", e); raw = None
    bg_news_items = get_bg_news_snapshot(force_sync_if_empty=False).get("items", [])
    bg_news_by_code = {}
    for bn in (bg_news_items or []):
        for bc in (bn.get("detail", {}).get("extracted_codes") or bn.get("extracted_codes") or []):
            bg_news_by_code.setdefault(str(bc).strip().upper(), []).append(str(bn.get("title", "")))
    all_evaluated, today_dt = [], now_jst().replace(tzinfo=None)

    def _analyze_ipo_item(item):
        c, name, mkt, theme = item
        is_jp = c.endswith(".T")
        code_disp = c.replace(".T", "") if is_jp else c
        p_info = promoted_meta_map.get(c, {})
        v_badge = verify_badge_by_code.get(c, f"🔍 複数ソース検証: Market=上場済({c}) / 取引所履歴照合済")
        try:
            df_raw_c = _extract_ticker_df(raw, c, len(codes))
            if df_raw_c is None or df_raw_c.dropna(subset=["Close"]).empty:
                try: df_raw_c = yf.Ticker(c).history(period="1mo", interval="1d", auto_adjust=False)
                except Exception: df_raw_c = None
            df = normalize_ohlcv_df(df_raw_c, min_rows=3)
            hist_meta = _resolve_dynamic_ipo_listing_info(c)
            listing_date_str = str(p_info.get("listing_date") or hist_meta.get("listing_date") or "")
            days_since_listing, lockup_alert, lockup_note = 0, False, ""
            listing_age_label = ""
            if listing_date_str:
                try:
                    days_since_listing = max(0, (today_dt - datetime.strptime(listing_date_str[:10], "%Y-%m-%d")).days)
                    listing_age_label = "（過去IPO/既上場グロース枠）" if days_since_listing > 365 else "（直近1年以内IPO）"
                    if (75 <= days_since_listing <= 105) or (165 <= days_since_listing <= 195):
                        lockup_alert = True
                        lockup_note = f"⚠️ ロックアップ期間（{90 if days_since_listing <= 120 else 180}日）節目チェック推奨（上場後 {days_since_listing}日経過）"
                except Exception: pass
            offer_px = hist_meta.get("offer_price")
            init_px = (p_info.get("market_data", {}).get("first_open") if p_info else None) or hist_meta.get("initial_price")

            kabutan_u = f"https://kabutan.jp/stock/?code={code_disp}" if is_jp else "https://www.sec.gov/edgar/searchedgar/companysearch"
            yahoo_u = f"https://finance.yahoo.co.jp/quote/{code_disp}.T" if is_jp else f"https://finance.yahoo.com/quote/{code_disp}"
            jpx_u = "https://www.jpx.co.jp/listing/stocks/new/index.html" if is_jp else "https://www.sec.gov/edgar/searchedgar/companysearch"

            if df is None:
                m_d = p_info.get("market_data", {}) if p_info else {}
                fallback_px = float(m_d.get("curr_px") or init_px or offer_px or 0.0)
                offer_str = fmt_px(float(offer_px), is_jp, c) if (offer_px is not None and float(offer_px) > 0) else "非公表 / 市場実測"
                init_str = f"{fmt_px(float(init_px), is_jp, c)} ({round(((float(init_px) - float(offer_px)) / float(offer_px)) * 100.0, 1):+.1f}%)" if (offer_px and init_px and float(offer_px) > 0 and float(init_px) > 0) else (f"{fmt_px(float(init_px), is_jp, c)} (初日始値実測)" if init_px else "実測中")
                return {"code": code_disp, "full_code": c, "name": name, "market": mkt, "theme": theme, "listing_date": listing_date_str, "days_since_listing": days_since_listing, "listing_age_label": listing_age_label, "lockup_alert": lockup_alert, "lockup_note": lockup_note, "offer_price_str": offer_str, "initial_price_str": init_str, "curr_vs_init_str": "-", "lead_underwriter": p_info.get("lead_underwriter") or hist_meta.get("lead_underwriter", "-"), "absorption_scale": p_info.get("absorption_scale") or hist_meta.get("absorption_scale", "-"), "ipo_meta_note": hist_meta.get("note", ""), "verify_badge_text": v_badge, "price": fmt_px(fallback_px, is_jp, c) if fallback_px > 0 else "データ取得中", "chg_pct": None, "period_range": str(m_d.get("period_range", "-")), "from_high_pct": float(m_d.get("from_high_pct", 0.0)), "curr_vol": int(m_d.get("curr_vol", 0)), "rvol": float(m_d.get("rvol", 1.0)), "ann_vol": float(m_d.get("ann_vol", 0.0)), "turnover_m_yen": float(m_d.get("turnover_m", 0.0)), "turnover_unit": "百万円" if is_jp else "M$", "score": None, "tier": "⚪ データ未取得のため採点不可", "latest_headline": p_info.get("latest_headline") or "直近ニュース未取得（0件または取得失敗のため悪材料なしとは断定不可）", "kabutan_url": kabutan_u, "yahoo_url": yahoo_u, "jpx_ipo_url": jpx_u}

            cl, hi, lo, vo = [df[col].values.astype(float) for col in ["Close", "High", "Low", "Volume"]]
            vol_px_arr = df["Adj Close"].values.astype(float) if "Adj Close" in df.columns else cl
            curr_px, prev_px = float(cl[-1]), float(cl[-2]) if len(cl) >= 2 else float(cl[-1])
            chg_pct = round(((curr_px - prev_px) / max(prev_px, 1e-4)) * 100.0, 2)
            period_high, period_low = float(np.max(hi)), float(np.min(lo))
            from_high_pct = round(((curr_px - period_high) / max(period_high, 1e-4)) * 100.0, 2)
            rvol = round(float(vo[-1]) / max(float(np.mean(vo[-6:-1])) if len(vo) >= 6 else float(np.mean(vo)), 1.0), 2)
            rets = np.diff(vol_px_arr) / np.maximum(vol_px_arr[:-1], 1e-4)
            ann_v = round(float(np.std(rets) * np.sqrt(252) * 100.0), 1) if len(rets) >= 3 else 0.0
            bg_hits_c = bg_news_by_code.get(str(c).strip().upper(), [])
            promo_bonus = 8.0 if p_info else 0.0
            score = int(np.clip(50 + promo_bonus + chg_pct * 3.5 + (rvol - 1.0) * 18.0 + (20.0 + from_high_pct) * 0.6 + len(bg_hits_c) * 2.0, 15, 99))
            tier = "🔥 S級サバイバー：出来高急増・高値圏ブレイク態勢" if score >= 80 else ("⚡ A級サバイバー：順張り・押し目需給良好" if score >= 65 else ("🛡️ B級残留：底値固め・出来高待ちフェーズ" if score >= 52 else "💀 C級脱落圏：モメンタム低下・圏外淘汰候補"))
            if offer_px is not None and float(offer_px) > 0:
                offer_str = fmt_px(float(offer_px), is_jp, c)
                init_str = f"{fmt_px(float(init_px), is_jp, c)} ({round(((float(init_px) - float(offer_px)) / float(offer_px)) * 100.0, 1):+.1f}%)" if (init_px is not None and float(init_px) > 0) else "算出中"
            else:
                offer_str = "非公表 / 市場実測"
                init_str = f"{fmt_px(float(init_px), is_jp, c)} (初日始値実測)" if (init_px is not None and float(init_px) > 0) else "実測中"
            curr_vs_init_str = f"{round(((curr_px - float(init_px)) / float(init_px)) * 100.0, 1):+.1f}%" if (init_px is not None and float(init_px) > 0) else "-"
            range_str = f"{fmt_px(period_low, is_jp, c)} 〜 {fmt_px(period_high, is_jp, c)}"
            return {"code": code_disp, "full_code": c, "name": name, "market": mkt, "theme": theme, "listing_date": listing_date_str, "days_since_listing": days_since_listing, "listing_age_label": listing_age_label, "lockup_alert": lockup_alert, "lockup_note": lockup_note, "offer_price_str": offer_str, "initial_price_str": init_str, "curr_vs_init_str": curr_vs_init_str, "lead_underwriter": p_info.get("lead_underwriter") or hist_meta.get("lead_underwriter", "-"), "absorption_scale": p_info.get("absorption_scale") or hist_meta.get("absorption_scale", "-"), "ipo_meta_note": hist_meta.get("note", ""), "verify_badge_text": v_badge, "price": fmt_px(curr_px, is_jp, c), "chg_pct": chg_pct, "period_range": range_str, "from_high_pct": from_high_pct, "curr_vol": int(vo[-1]), "rvol": rvol, "ann_vol": ann_v, "turnover_m_yen": round((curr_px * float(vo[-1])) / 1_000_000.0, 1), "turnover_unit": "百万円" if is_jp else "M$", "score": score, "tier": tier, "latest_headline": bg_hits_c[0] if bg_hits_c else (p_info.get("latest_headline") or "直近ニュース未取得（0件または取得失敗のため悪材料なしとは断定不可）"), "kabutan_url": kabutan_u, "yahoo_url": yahoo_u, "jpx_ipo_url": jpx_u}
        except Exception as e_item: record_system_error(f"fetch_real_ipo_growth_analysis:{c}", e_item); return None

    with ThreadPoolExecutor(max_workers=6) as ex:
        for f in as_completed([ex.submit(_analyze_ipo_item, it) for it in dynamic_ipo_pool]):
            res_it = f.result()
            if res_it: all_evaluated.append(res_it)
    all_evaluated.sort(key=lambda x: (1 if x.get("score") is not None else 0, x["score"] if x.get("score") is not None else -1), reverse=True)
    survivors, eliminated = all_evaluated[:10], all_evaluated[10:]
    rss_targets = [it for it in survivors if str(it.get("full_code", "")).strip().upper() not in bg_news_by_code][:6]
    if rss_targets:
        def _fetch_one_ipo_rss(it_r: dict):
            time.sleep(0.12)
            c_r = str(it_r.get("full_code", ""))
            is_jp_r = c_r.endswith(".T")
            nm_r = str(it_r.get("name", ""))
            cd_r = str(it_r.get("code", ""))
            hits_r = search_single_query(f"{nm_r} 株価" if is_jp_r else f'"{nm_r}" OR "{cd_r}" stock', 4, trusted_only=False, max_age_hours=168.0, lang="ja" if is_jp_r else "en")
            return c_r, hits_r
        with ThreadPoolExecutor(max_workers=2) as ex_rss:
            for f_rr in as_completed([ex_rss.submit(_fetch_one_ipo_rss, it_t) for it_t in rss_targets]):
                try:
                    c_done, h_done = f_rr.result()
                    if h_done:
                        for it_s in survivors:
                            if it_s.get("full_code") == c_done:
                                it_s["latest_headline"] = re.sub(r"\[.*?\]", "", h_done[0]).strip()
                                break
                except Exception:
                    pass
    for idx, r in enumerate(survivors, 1): r["rank"] = idx
    return {"upcoming_ipos": upcoming_cards, "survivors": survivors, "eliminated": eliminated, "total_scanned": len(all_evaluated), "promoted_count": len(promoted_listed_items)}

def search_web_knowledge_parallel(q1: str, q2: str) -> list:
    res = []
    with ThreadPoolExecutor(max_workers=2) as ex:
        f1 = ex.submit(search_single_query, q1, 3, True); f2 = ex.submit(search_single_query, q2, 3, False) if q2 else None
        try:
            res.extend(f1.result())
            if f2: res.extend(f2.result())
        except Exception as e: record_system_error("search_web_knowledge_parallel", e)
    return list(dict.fromkeys(res))

def calculate_text_similarity(s1: str, s2: str) -> float:
    w1, w2 = set(re.findall(r"[\u4e00-\u9fa5\u3040-\u309f\u30a0-\u30ffa-zA-Z0-9]{2,}", s1)), set(re.findall(r"[\u4e00-\u9fa5\u3040-\u309f\u30a0-\u30ffa-zA-Z0-9]{2,}", s2))
    return float(len(w1 & w2)) / float(max(len(w1 | w2), 1)) if w1 and w2 else 0.0

def sanitize_and_verify_dialogue(turns: list, r: dict, uq: str = "") -> list:
    uq_clean = (uq or "").strip()
    cliches = ["おい！『", "神話級クオンツ分析完了", "おいおい！【", "って書いた奴！", "スレ民調子に乗るなよｗ 『", "ご質問ありがとうございます", "承知いたしました", "AIとしてお答えします", "投資は自己責任です"]
    m10 = r.get("macro_10y", {}); d2y = r.get("daily_2y", {}); ft = r.get("forward_test", {})
    vp_lbl = str(d2y.get("vp_struct_label", "標準出来高分布"))
    sqn_v = float(ft.get("sqn", 0.0)); max_dd_v = float(ft.get("max_dd_pct", 0.0)); avg_r_v = float(ft.get("avg_r", 0.0))
    rs_30m = float(r.get("intraday_rs_30m", 0.0))
    role_fallbacks = {
        "IGNIS": f"【定量監査置換】{r.get('name','')}（{r.get('code','')}）は当日VWAP（{r.get('vwap_price','-')}）とOR15分初動レンジを基準に、30分RS先行度（{rs_30m:+.2f}%）を確認した上で次バー始値で執行します。",
        "TECHNOS": f"【定量監査置換】週足10年POC（{m10.get('poc_10y_str','-')}）×日足MA25（{d2y.get('ma25_str','-')}）×価格帯別出来高構造（{vp_lbl}）の3階層MTF構造に基づき目標{r.get('tp_price','-')}を設定しています。",
        "SENTINEL": f"【定量監査置換】上ヒゲ圧力（{r.get('upper_wick_pressure',0):.1f}）および価格帯別出来高（{vp_lbl}）の抵抗帯を監視し、高値掴みを回避するため逆指値{r.get('sl_price','-')}を厳格設定します。",
        "AEGIS": f"【定量監査置換】リークフリー検証実績（実質勝率{ft.get('actual_win_rate',0):.1f}% / PF={ft.get('profit_factor',0):.2f} / SQN={sqn_v:.2f} / 平均{avg_r_v:+.2f}R / 最大DD={max_dd_v:.1f}%）と許容リスクに基づき推奨{r.get('lot_info',{}).get('shares',0):,}株・+1.3R 35%分割利確を適用します。",
        "NEXUS": f"【定量監査置換】実戦適格ゲート（{r.get('exec_grade','')}）および総合期待度{r.get('expect_pct',0)}%に基づき、{r.get('strat',{}).get('entry_mode','')}で執行します。"
    }
    sanitized = []
    for t in turns:
        if not isinstance(t, dict) or "round" in t or t.get("is_user"):
            sanitized.append(t); continue
        txt = str(t.get("text", "")).strip()
        spk = str(t.get("speaker", ""))
        matched_key = next((ak for ak in ("IGNIS", "TECHNOS", "SENTINEL", "AEGIS", "NEXUS") if ak in spk.upper()), "NEXUS")
        has_bad = (not txt) or any(cw in txt for cw in cliches) or (len(uq_clean) >= 6 and (f"『{uq_clean}』" in txt or f"「{uq_clean}」" in txt or uq_clean in txt))
        if has_bad:
            t_copy = dict(t); t_copy["text"] = role_fallbacks[matched_key]
            sanitized.append(t_copy)
        else:
            sanitized.append(t)
    txt_all = " ".join([t.get("text", "") for t in sanitized if isinstance(t, dict) and "text" in t and not t.get("is_user")])
    sigs = st.session_state.setdefault("stock_dialogue_signatures", {})
    sc = str(r.get("code", ""))
    max_sim = max([calculate_text_similarity(txt_all, ot) for oc, ot in sigs.items() if oc != sc] or [0.0])
    if sc: sigs[sc] = txt_all
    st.session_state["last_audit_similarity_penalty"] = int(max(0, round((max_sim - 0.25) * 30)))
    return sanitized

def _merge_dd_intel_into_lab_item(r: dict, intel_map_override: dict = None) -> dict:
    if not isinstance(r, dict):
        return r
    out = dict(r)
    fc = str(out.get("full_code", "")).strip().upper()
    intel_hub = intel_map_override if isinstance(intel_map_override, dict) else load_shared_ticker_intel()
    intel_entry = intel_hub.get(fc, {}) if fc else {}
    dd_res = intel_entry.get("dd_result") if isinstance(intel_entry, dict) else None
    dd_updated = str(intel_entry.get("dd_updated_at") or "") if isinstance(intel_entry, dict) else ""

    lab_exp = float(out.get("expect_pct", 50.0) or 50.0)
    if not isinstance(dd_res, dict) or not dd_res:
        out["has_dd_intel"] = False
        out["fusion_expect_pct"] = round(lab_exp, 1)
        out["dd_sync_label"] = ""
        out["dd_sync_ok"] = None
        out["dd_intel"] = {}
        return out

    side = str((out.get("strat") or {}).get("side", "LONG")).upper()
    is_long = (side != "SHORT")

    has_lf = bool(dd_res.get("has_lab_fusion", False))
    dd_dir_raw = dd_res.get("dd_dir_score")
    dd_side = str((dd_res.get("unified_meta") or {}).get("side") or dd_res.get("lab_side") or "").upper()
    if has_lf and dd_dir_raw is not None:
        if dd_side and dd_side != side:
            dd_sc = 100.0 - float(dd_dir_raw)
        else:
            dd_sc = float(dd_dir_raw)
    else:
        raw_dd_bull = float(dd_res.get("dd_score") or dd_res.get("comp_score") or (lab_exp if is_long else (100.0 - lab_exp)))
        dd_sc = raw_dd_bull if is_long else (100.0 - raw_dd_bull)
    dd_score_inverted_for_short = bool((not is_long) and not (has_lf and dd_dir_raw is not None and dd_side == side))
    dd_close_chg = float(dd_res.get("est_close_chg", 0.0) or 0.0)
    dd_close_px = float(dd_res.get("est_close_px", 0.0) or 0.0)
    dd_open_px = float(dd_res.get("est_open_px", 0.0) or 0.0)
    dip_time = str(dd_res.get("dip_time") or "-")
    dip_px = float(dd_res.get("dip_px", 0.0) or 0.0)
    peak_time = str(dd_res.get("peak_time") or "-")
    peak_px = float(dd_res.get("peak_px", 0.0) or 0.0)

    s3w = dd_res.get("short_horizon_3way") if isinstance(dd_res.get("short_horizon_3way"), dict) else {}
    p_up = int(s3w.get("p_up", 33))
    p_fl = int(s3w.get("p_flat", 34))
    p_dn = int(s3w.get("p_down", 33))

    exp_reg = dd_res.get("expansion_regime") if isinstance(dd_res.get("expansion_regime"), dict) else {}
    cvd_div = dd_res.get("cvd_div") if isinstance(dd_res.get("cvd_div"), dict) else {}
    scen_p = dd_res.get("scenario_probs") if isinstance(dd_res.get("scenario_probs"), dict) else {}

    dir_match = (dd_close_chg >= -0.15) if is_long else (dd_close_chg <= 0.15)
    if exp_reg.get("active"):
        if (is_long and exp_reg.get("dir") == "DOWN") or ((not is_long) and exp_reg.get("dir") == "UP"):
            dir_match = False

    fusion_expect = round(float(np.clip(lab_exp * 0.50 + dd_sc * 0.50, 5.0, 99.0)), 1)
    if dir_match:
        sync_lbl = "🟢 LAB×DD完全同期"
    else:
        sync_lbl = "⚠️ LAB×DD乖離警戒（押し目/戻り待ち推奨）"

    out["has_dd_intel"] = True
    out["dd_updated_at"] = dd_updated
    out["fusion_expect_pct"] = fusion_expect
    out["dd_sync_label"] = sync_lbl
    out["dd_sync_ok"] = dir_match
    out["dd_intel"] = {
        "fusion_score": dd_sc,
        "dd_dir_score": float(dd_dir_raw) if dd_dir_raw is not None else None,
        "dd_score_inverted_for_short": dd_score_inverted_for_short,
        "has_lab_fusion": has_lf,
        "est_open_px": dd_open_px,
        "est_close_px": dd_close_px,
        "est_close_chg": dd_close_chg,
        "dip_time": dip_time,
        "dip_px": dip_px,
        "peak_time": peak_time,
        "peak_px": peak_px,
        "fusion_entry_px": float(dd_res.get("fusion_entry_px", 0.0) or 0.0),
        "fusion_half_r_px": float(dd_res.get("fusion_half_r_px", 0.0) or 0.0),
        "fusion_tp_px": float(dd_res.get("fusion_tp_px", 0.0) or 0.0),
        "fusion_sl_px": float(dd_res.get("fusion_sl_px", 0.0) or 0.0),
        "short_3way": {"active": bool(s3w.get("active")), "p_up": p_up, "p_flat": p_fl, "p_down": p_dn},
        "expansion_active": bool(exp_reg.get("active")),
        "expansion_label": str(exp_reg.get("label") or "通常レジーム"),
        "expansion_dir": str(exp_reg.get("dir") or "NONE"),
        "cvd_label": str(cvd_div.get("label") or "計測中"),
        "cvd_state": str(cvd_div.get("state") or "WAIT"),
        "scenario_probs": scen_p,
        "verdict": str(dd_res.get("verdict") or ""),
        "summary": str(dd_res.get("summary") or ""),
    }
    return out

def _format_dd_shared_summary(dd_res: dict) -> str:
    if not isinstance(dd_res, dict) or not dd_res:
        return ""
    parts = []
    f_sc = dd_res.get("fusion_score") or dd_res.get("dd_score")
    if f_sc is not None:
        parts.append(f"統合スコア:{float(f_sc):.1f}%")
    if dd_res.get("est_close_chg") is not None:
        parts.append(f"DD大引け予測:{float(dd_res['est_close_chg']):+.2f}%")
    if dd_res.get("dip_time"):
        parts.append(f"押目:{dd_res['dip_time']} / 高値:{dd_res.get('peak_time','-')}")
    s3w = dd_res.get("short_horizon_3way")
    if isinstance(s3w, dict) and s3w.get("active"):
        parts.append(f"30分3分岐(▲{s3w.get('p_up',33)}%/▶{s3w.get('p_flat',34)}%/▼{s3w.get('p_down',33)}%)")
    cvd = dd_res.get("cvd_div")
    if isinstance(cvd, dict) and cvd.get("label"):
        parts.append(f"CVD:{cvd['label']}")
    exp_r = dd_res.get("expansion_regime")
    if isinstance(exp_r, dict) and exp_r.get("active"):
        parts.append(f"🚨{exp_r.get('label','ブレイク中')}")
    if not parts and dd_res.get("verdict"):
        parts.append(str(dd_res["verdict"])[:140])
    return " ｜ ".join(parts)

def _build_natural_fallback_dialogue(uq: str, r: dict, st_style: str, web_hits: list, ig: dict, tc: dict, sn: dict, nx: dict, ae: dict, dd_summary: str = "") -> list:
    r_m = _merge_dd_intel_into_lab_item(r)
    dd_i = r_m.get("dd_intel", {})
    has_dd = bool(r_m.get("has_dd_intel"))
    stock_kws = ["株", "買", "売", "配当", "決算", "チャート", "板", "気配", "PER", "PBR", "PTS", "利確", "損切", "ロット", "銘柄", "指数", "先物", "寄", "信用", "空売り"]
    game_kws = ["ゲーム", "ガチャ", "PS5", "Switch", "steam", "モンハン", "原神", "ポケモン", "RPG", "fps", "課金", "攻略", "ボス", "任天堂", "カプコン"]
    is_stock = any(kw in uq for kw in stock_kws) or (r['name'] in uq) or (r['code'] in uq) if uq else True
    is_game = any(gkw in uq for gkw in game_kws)
    is_short = (r.get("strat", {}).get("side") == "SHORT")
    spec = get_style_spec(st_style)
    exec_g = r.get("exec_grade", "🔵 Grade-B: 標準執行（基準厳守）")
    m10 = r.get("macro_10y", {}); m10_lbl = m10.get("regime_10y_label", "10年大局中立"); m10_poc = m10.get("poc_10y_str", "-")
    d2y = r.get("daily_2y", {}); d2y_lbl = d2y.get("regime_1d_label", "日足中立"); d2y_ma = d2y.get("ma_align_label", "MA均衡"); d2y_sc = d2y.get("daily_trend_score", 50)
    vp_lbl = d2y.get("vp_struct_label", "⚖️ 標準出来高分布")
    ft = r.get("forward_test", {})
    ft_win, ft_profit, ft_pf = float(ft.get("actual_win_rate", 50.0)), float(ft.get("total_profit_yen", 0.0)), float(ft.get("profit_factor", 0.0))
    ft_sqn, ft_dd, ft_avgr = float(ft.get("sqn", 0.0)), float(ft.get("max_dd_pct", 0.0)), float(ft.get("avg_r", 0.0))
    rs_30m = float(r.get("intraday_rs_30m", 0.0))

    dd_time_note = f"DD5分足軌道では押し目候補 {dd_i.get('dip_time','-')} / ピーク想定 {dd_i.get('peak_time','-')}（大引け予測 {dd_i.get('est_close_chg',0.0):+.2f}% / 30分3分岐 ▲{dd_i.get('short_3way',{}).get('p_up',33)}%/▼{dd_i.get('short_3way',{}).get('p_down',33)}%）を示唆。" if has_dd else ""
    dd_cvd_note = f"DD側CVD状態は『{dd_i.get('cvd_label','-')}』、レジームは『{dd_i.get('expansion_label','通常レジーム')}』を検知。" if has_dd else ""
    dd_fusion_note = f"【LAB×DD統合判定: {r_m.get('dd_sync_label','')} / 統合期待度 {r_m.get('fusion_expect_pct', r['expect_pct'])}%】" if has_dd else ""

    if not uq:
        diff_v, rvol_v = float(r.get("diff", 0.0)), float(r.get("rvol", 1.0))
        u_wick, l_wick = float(r.get("upper_wick_pressure", 0.0)), float(r.get("lower_wick_support", 0.0))
        b_edge, s_edge, rs_al = float(r.get("bull_edge", 0.0)), float(r.get("bear_edge", 0.0)), float(r.get("rs_alpha", 0.0))
        genre_s, theme_s = r.get("genre", ""), r.get("theme", "")
        clean_news = re.sub(r"\(.*?\)|\[.*?\]", "", web_hits[0]).strip() if web_hits else f"{theme_s}関連の需給思惑"

        if is_short:
            ig_msg = f"【統計ルール推論】{r['name']}（{r['code']}・{exec_g}）は日足『{d2y_lbl}』×10年大局『{m10_lbl}』に対しSHORT優勢度{s_edge:+.1f}（上ヒゲ圧力{u_wick:.1f} / 30分RS={rs_30m:+.2f}%）で売りシグナル点灯。{dd_time_note} VWAP（{r['vwap_price']}）割れの陰線確定後、次バー始値で空売り（SHORT）を執行します。"
            ig_tone = "rage"
            sn_msg = f"【統計ルール推論】価格帯別出来高（{vp_lbl}）、日足MA25（{d2y.get('ma25_str','-')}）、10年POC（{m10_poc}）と上ヒゲ圧力{u_wick:.1f}を厳格監視。{dd_cvd_note} 踏み上げ逆指値（{r['sl_price']}）を必ず設定します。"
            ae_msg = f"【統計ルール推論】リークフリー検証（実質勝率{ft_win:.1f}% / PF={ft_pf:.2f} / SQN={ft_sqn:.2f} / 平均{ft_avgr:+.2f}R / 最大DD={ft_dd:.1f}%）に基づき推奨{r['lot_info']['shares']:,}株を算出。+1.3R到達で35%買い戻し利確＋建値ロックを適用します。"
            nx_msg = f"【統計ルール推論・統括】{dd_fusion_note}『{r['name']}（{exec_g}）』は週足10年×日足2年×5分足SHORT優勢度({s_edge:+.1f})の合致により空売り（SHORT）を採択。推奨{r['lot_info']['shares']:,}株を目標{r['tp_price']}・逆指値{r['sl_price']}で執行します。"
        else:
            mode_note = f"（※{spec['pfx']}モードのため買い専念）" if not spec["allow_short"] else f"（LONG優勢度{b_edge:+.1f} / 日次RSα={rs_al:+.2f}% / 30分RS={rs_30m:+.2f}%）"
            if spec["tf"] == "1d":
                ref_ma = d2y.get("ma25_str", "-") if spec["pfx"] == "スイングトレード" else f"10年POC({m10_poc}) / MA75({d2y.get('ma75_str','-')})"
                ig_msg = f"【統計ルール推論】{r['name']}（{exec_g}）は{spec['pfx']}基準で{ref_ma}の支持帯と出来高構造（{vp_lbl}）を確認中。{dd_time_note} 押し目陽線確定の翌営業日始値で執行します。{mode_note}"
                ig_tone = "agree"
                sn_msg = f"【統計ルール推論】セクター（{genre_s}）の変動幅と価格帯別出来高（{vp_lbl}）の抵抗帯を警戒。{dd_cvd_note} 逆指値（{r['sl_price']}）を厳守します。"
                ae_msg = f"【統計ルール推論】リークフリー検証（実質勝率{ft_win:.1f}% / PF={ft_pf:.2f} / SQN={ft_sqn:.2f} / 平均{ft_avgr:+.2f}R / 最大DD={ft_dd:.1f}%）に基づき、推奨{r['lot_info']['shares']:,}株・+1.3R 35%利確＋建値ロックで資本を防衛します。"
                nx_msg = f"【統計ルール推論・統括】{dd_fusion_note}『{r['name']}（{exec_g}）』は週足10年『{m10_lbl}』×日足2年『{d2y_lbl}({d2y_sc}点)』が合致し【{r['strat']['tactic_type']}】を採択。推奨{r['lot_info']['shares']:,}株を目標{r['tp_price']}・逆指値{r['sl_price']}（最大{spec['max_hold_days']}営業日）で執行します。"
            else:
                if diff_v >= 2.5 and rvol_v >= 1.3:
                    ig_msg, ig_tone = f"【統計ルール推論】{r['name']}（{exec_g}）が前日比+{diff_v}%・RVOL {rvol_v}倍・30分RS {rs_30m:+.2f}%で先行。{dd_time_note} OR15分安値を維持しつつVWAP（{r['vwap_price']}）押し目確認＋高値更新陽線確定の次バー始値で執行します。{mode_note}", "agree"
                elif diff_v <= -1.5:
                    ig_msg, ig_tone = f"【統計ルール推論】{r['name']}（{exec_g}）が{diff_v}%まで調整中。日足MA25（{d2y.get('ma25_str','-')}）・10年POC（{m10_poc}）と下ヒゲ支持力{l_wick:.1f}を背景に{dd_time_note} VWAP（{r['vwap_price']}）奪還・陽線確定を確認すれば反発の好機です。{mode_note}", "doubt"
                else:
                    ig_msg, ig_tone = f"【統計ルール推論】{r['name']}（{r['code']}・{exec_g}）は現在値{r['price']}（日足:{d2y_lbl} / 30分RS:{rs_30m:+.2f}%）で推移。『{clean_news[:22]}』と{dd_time_note} VWAP押し目確認＋高値ブレイク陽線確定を待機します。{mode_note}", "agree"
                sn_msg = f"【統計ルール推論】セクター（{genre_s}）の往復ビンタと上値出来高（{vp_lbl}）の抵抗帯を警戒。{dd_cvd_note} VWAP+2σ超の飛びつきとOR15分安値割れでの逆張り買いは厳禁とし、逆指値（{r['sl_price']}）を厳守します。"
                ae_msg = f"【統計ルール推論】日足ATR14と検証成績（実質勝率{ft_win:.1f}% / PF={ft_pf:.2f} / SQN={ft_sqn:.2f} / 最大DD={ft_dd:.1f}%）に基づき推奨{r['lot_info']['shares']:,}株を算出。+1.3R到達時35%分割利確＋建値ロックを徹底します。"
                nx_msg = f"【統計ルール推論・統括】{dd_fusion_note}『{r['name']}（{exec_g}）』は週足10年『{m10_lbl}』×日足2年『{d2y_lbl}({d2y_sc}点)』×5分足OR15/VWAP波形が合致し【{r['strat']['tactic_type']}】を採択。推奨{r['lot_info']['shares']:,}株を目標{r['tp_price']}・逆指値{r['sl_price']}で執行します。"

        tc_msg = f"【{r['code']} 3階層MTF＆DD統合診断】週足10年={m10_lbl}（POC={m10_poc}）｜日足2年={d2y_lbl}（{d2y_ma} / {vp_lbl}）｜LONG={b_edge:+.1f} vs SHORT={s_edge:+.1f}｜30分RS={rs_30m:+.2f}%。{dd_time_note} リークフリー実質勝率{ft_win:.1f}%・PF={ft_pf:.2f}・SQN={ft_sqn:.2f}。"
        return [
            {"speaker": f"{ig['icon']} {ig['name']}", "role_label": f"{ig.get('role_title','短期モメンタム執行')} [統計推論]", "tone": ig_tone, "text": ig_msg},
            {"speaker": f"{tc['icon']} {tc['name']}", "role_label": f"{tc.get('role_title','3階層MTF・出来高構造解析')} [統計推論]", "tone": "normal", "text": tc_msg},
            {"speaker": f"{sn['icon']} {sn['name']}", "role_label": f"{sn.get('role_title','リスク・しこり壁監査')} [統計推論]", "tone": "doubt", "text": sn_msg},
            {"speaker": f"{ae['icon']} {ae['name']}", "role_label": f"{ae.get('role_title','検証・ケリー資金管理')} [統計推論]", "tone": "agree", "text": ae_msg},
            {"speaker": f"{nx['icon']} {nx['name']}", "role_label": f"{nx.get('role_title','最終執行裁定統括')} [統計推論]", "tone": "normal", "text": nx_msg}
        ]

    if is_game: return [{"speaker": f"{ig['icon']} {ig['name']}", "role_label": "短期モメンタム執行 [統計推論]", "tone": "agree", "text": "【統計ルール推論】ゲームの話題ですね。期待値管理と試行回数の最適化が重要です。"}, {"speaker": f"{tc['icon']} {tc['name']}", "role_label": "定量解析 [統計推論]", "tone": "normal", "text": "【統計ルール推論】期待値マイナスの試行を続けるのは統計的に非合理です。"}]
    if not is_stock:
        f_sum = ("・" + "\n・".join([re.sub(r'\(.*?\)|\[.*?\]', '', h).strip() for h in web_hits][:2])) if web_hits else ""
        return [{"speaker": f"{tc['icon']} {tc['name']}", "role_label": "定量解析 [統計推論]", "tone": "normal", "text": f"【統計ルール推論】WEBの最新動向を照合しました。\n{f_sum}\n構造を因数分解して判断するのが合理的です。" if f_sum else "【統計ルール推論】利害関係とインセンティブの構造を整理して考えるのが最も合理的です。"}, {"speaker": f"{ig['icon']} {ig['name']}", "role_label": "短期モメンタム執行 [統計推論]", "tone": "agree", "text": "【統計ルール推論】結論から整理して合理的に判断しましょう。"}]
    side_act = "VWAP割れの陰線確定後の次バー始値で空売り（SHORT）一括エントリー" if is_short else f"{r['strat']['entry_mode']}に従いOR15分安値維持・順張り買い（LONG）エントリー"
    return [{"speaker": f"{ig['icon']} {ig['name']}", "role_label": "短期モメンタム執行 [統計推論]", "tone": "agree", "text": f"【統計ルール推論】{dd_fusion_note} {r['name']}（現在{r['price']}・日足:{d2y_lbl}）は、{side_act}が有効です。{dd_time_note}"}, {"speaker": f"{ae['icon']} {ae['name']}", "role_label": "検証・ケリー資金管理 [統計推論]", "tone": "normal", "text": f"【統計ルール推論】東証呼値丸め済みの逆指値（{r['sl_price']}）と+1.3R到達時35%分割利確＋建値ロック（SQN={ft_sqn:.2f} / 最大DD={ft_dd:.1f}%）で執行するのが合理的です。"}]

def _parse_llm_json_turns(raw_res: str) -> list:
    if not raw_res: return []
    try:
        raw_clean = re.sub(r'```json|```', '', raw_res).strip()
        m_arr = re.search(r'\[.*\]', raw_clean, re.DOTALL)
        p = json.loads(m_arr.group(0) if m_arr else raw_clean)
        if isinstance(p, dict):
            for v in p.values():
                if isinstance(v, list): p = v; break
        if isinstance(p, list) and len(p) > 0: return [x for x in p if isinstance(x, dict) and "text" in x]
    except Exception as e: record_system_error("_parse_llm_json_turns", e)
    return []

@st.cache_data(ttl=1800)
def fetch_earnings_days_left(full_code: str):
    fc_u = str(full_code).strip().upper()
    mm_days = fetch_moomoo_earnings_days(fc_u)
    if mm_days is not None:
        return mm_days
    try:
        cal = yf.Ticker(fc_u).calendar
        if cal is None: return None
        dates_found = []
        if isinstance(cal, dict):
            ev = cal.get("Earnings Date")
            if isinstance(ev, (list, tuple)): dates_found.extend(ev)
            elif ev is not None: dates_found.append(ev)
        elif hasattr(cal, "loc") and "Earnings Date" in cal.index:
            row = cal.loc["Earnings Date"]
            dates_found.extend(row.tolist() if hasattr(row, "tolist") else [row])
        today_d = now_market(fc_u.endswith(".T")).date()
        future_days = []
        for d_item in dates_found:
            if d_item is None: continue
            ts = d_item if hasattr(d_item, "date") else pd.to_datetime(str(d_item), errors="coerce")
            if ts is None or pd.isna(ts):
                continue
            dt_obj = ts.date()
            diff_d = (dt_obj - today_d).days
            if 0 <= diff_d <= 7:
                bdays = int(np.busday_count(today_d.isoformat(), dt_obj.isoformat()))
                future_days.append(bdays)
        return min(future_days) if future_days else None
    except Exception:
        return None

def _is_market_open_now(is_jp: bool) -> bool:
    now_dt = now_market(is_jp)
    if now_dt.weekday() >= 5:
        return False
    mins = now_dt.hour * 60 + now_dt.minute
    if is_jp:
        return (9 * 60) <= mins <= (15 * 60 + 30)
    return (9 * 60 + 30) <= mins <= (16 * 60)

def _is_market_unconfirmed_now(is_jp: bool) -> bool:
    now_dt = now_market(is_jp)
    if now_dt.weekday() >= 5:
        return False
    mins = now_dt.hour * 60 + now_dt.minute
    if is_jp:
        return (9 * 60) <= mins < (16 * 60)
    return (9 * 60 + 30) <= mins < (16 * 60 + 30)

def _u_curve_vol_factor(mins_jst: int) -> float:
    if 9 * 60 <= mins_jst <= 9 * 60 + 30:
        return 1.25
    if 14 * 60 + 30 <= mins_jst <= 15 * 60 + 30:
        return 1.25
    if 10 * 60 + 30 <= mins_jst <= 14 * 60:
        return 0.75
    return 1.0

def _apply_key_level_damping(px: float, ref_px: float, levels: list) -> float:
    if px <= 0 or ref_px <= 0:
        return px
    res = px
    for lv in levels:
        if lv and lv > 0:
            if abs(res - lv) / lv <= 0.003:
                res = lv + (res - lv) * 0.65
    return res

def build_tomorrow_forecast_svg(r: dict) -> str:
    try:
        r_m = _merge_dd_intel_into_lab_item(r)
        fc = str(r_m.get("full_code", ""))
        is_jp = ".T" in fc
        cv = float(r_m.get("raw_close", 0.0))
        tp = float(r_m.get("raw_tp", cv * 1.03))
        sl = float(r_m.get("raw_sl", cv * 0.985))
        vwap = float(r_m.get("raw_vwap", cv))
        is_short = (r_m.get("strat", {}).get("side") == "SHORT")
        if cv <= 0: return ""

        d2y = r_m.get("daily_2y") or {}
        daily_atr = float(d2y.get("daily_atr14", 0.0))
        if daily_atr <= 0:
            daily_atr = max(abs(tp - sl) * 0.65, cv * 0.015)

        hvn_wall = float(d2y.get("hvn_wall_price", 0.0))
        pdh_val = float(r_m.get("pdh", 0.0))
        ob_sup = float(r_m.get("ob_support_px", 0.0))
        key_levels = [x for x in (hvn_wall, pdh_val, ob_sup, vwap) if x and x > 0]

        pgap = float(r_m.get("pts_gap_pct", 0.0))
        if pgap >= 1.5:
            gap_bias_mult = -0.35
            gap_tag = f"GU+{pgap:.1f}%利食い押し目反映"
        elif pgap <= -1.5:
            gap_bias_mult = 0.35
            gap_tag = f"GD{pgap:.1f}%自律反発戻り反映"
        else:
            gap_bias_mult = 0.0
            gap_tag = f"GAP{pgap:+.1f}%"

        is_live = _is_market_open_now(is_jp)
        now_dt = now_market(is_jp)
        cur_mins = now_dt.hour * 60 + now_dt.minute
        u_now = _u_curve_vol_factor(cur_mins) if is_live else 1.0
        live_tag = " ｜ 🟢 場中リアルタイム補正中" if is_live else ""

        has_dd = bool(r_m.get("has_dd_intel"))
        dd_i = r_m.get("dd_intel", {})

        if has_dd and float(dd_i.get("est_close_px", 0.0)) > 0:
            raw_open = float(dd_i.get("est_open_px", cv)) or cv
            raw_dip = float(dd_i.get("dip_px", 0.0)) or min(cv, vwap)
            dd_dip_tm = str(dd_i.get("dip_time") or "押目")
            raw_peak = float(dd_i.get("peak_px", 0.0)) or max(cv, tp)
            dd_peak_tm = str(dd_i.get("peak_time") or "高値")
            raw_close_est = float(dd_i.get("est_close_px", cv))

            ratio = float(np.clip(cv / max(raw_open, 1e-4), 0.90, 1.10)) if is_live else 1.0
            dd_open = cv if is_live else raw_open
            gap_shift_px = cv * (gap_bias_mult * 0.01) * _u_curve_vol_factor(9 * 60 + 15)

            if is_short:
                dd_peak_px = _apply_key_level_damping(raw_peak * ratio + gap_shift_px, cv, key_levels)
                dd_dip_px = _apply_key_level_damping(raw_dip * ratio, cv, key_levels)
                dd_close = _apply_key_level_damping(raw_close_est * ratio, cv, key_levels)
                entry_pt = round_to_tse_tick(float(dd_i.get("fusion_entry_px") or dd_peak_px), fc, "nearest")
                half_pt = round_to_tse_tick(float(dd_i.get("fusion_half_r_px") or (entry_pt - abs(sl - entry_pt) * 1.3)), fc, "floor")
                xs = [40.0, 95.0, 165.0, 250.0, 315.0]
                ys_px = [cv, dd_open, dd_peak_px, dd_dip_px, dd_close]
                u_weights = [0.15 * u_now, 1.25, 1.05, 0.85, 1.25]
                entry_lbl = f"📉 戻り売り {dd_peak_tm} ({fmt_px(dd_peak_px, is_jp, fc)})"
                path_col = "#fb7185"
                mid_idx = 2
            else:
                dd_dip_px = _apply_key_level_damping(raw_dip * ratio + gap_shift_px, cv, key_levels)
                dd_peak_px = _apply_key_level_damping(raw_peak * ratio, cv, key_levels)
                dd_close = _apply_key_level_damping(raw_close_est * ratio, cv, key_levels)
                entry_pt = round_to_tse_tick(float(dd_i.get("fusion_entry_px") or dd_dip_px), fc, "nearest")
                half_pt = round_to_tse_tick(float(dd_i.get("fusion_half_r_px") or (entry_pt + abs(entry_pt - sl) * 1.3)), fc, "ceil")
                xs = [40.0, 95.0, 165.0, 250.0, 315.0]
                ys_px = [cv, dd_open, dd_dip_px, dd_peak_px, dd_close]
                u_weights = [0.15 * u_now, 1.25, 1.05, 0.85, 1.25]
                entry_lbl = f"🛒 押目買い {dd_dip_tm} ({fmt_px(dd_dip_px, is_jp, fc)})"
                path_col = "#34d399"
                mid_idx = 2

            s3 = dd_i.get("short_3way", {})
            header_sub = (
                f"⚡ DD連動({gap_tag}): ▲{s3.get('p_up',33)}%/▶{s3.get('p_flat',34)}%/▼{s3.get('p_down',33)}% ｜ "
                f"CVD:{html.escape(dd_i.get('cvd_label','-'))}"
            )
            title_txt = f"🗺️ LAB × DEEP DIVE 統合軌道ナビ（P10-90確率コーン{live_tag}）"
        else:
            gap_shift_px = cv * (gap_bias_mult * 0.01) * _u_curve_vol_factor(9 * 60 + 15)
            if is_short:
                base_ent = max(cv, vwap) if vwap > 0 else cv
                if is_live:
                    base_ent = cv + (base_ent - cv) * 0.5
                entry_pt = round_to_tse_tick(_apply_key_level_damping(base_ent + gap_shift_px, cv, key_levels), fc, "nearest")
                half_pt = round_to_tse_tick(_apply_key_level_damping(entry_pt - abs(sl - entry_pt) * 1.3, cv, key_levels), fc, "floor")
                tp_damped = _apply_key_level_damping(tp, cv, key_levels)
                xs = [45.0, 135.0, 225.0, 305.0]
                ys_px = [cv, entry_pt, half_pt, tp_damped]
                u_weights = [0.15 * u_now, 1.25, 0.85, 1.25]
                entry_lbl = f"📉 空売り ({fmt_px(entry_pt, is_jp, fc)})"
                path_col = "#fb7185"
                mid_idx = 1
            else:
                base_ent = (min(cv, vwap) if vwap > 0 else cv * 0.995)
                if is_live:
                    base_ent = cv + (base_ent - cv) * 0.5
                entry_pt = round_to_tse_tick(_apply_key_level_damping(base_ent + gap_shift_px, cv, key_levels), fc, "nearest")
                if entry_pt <= sl:
                    entry_pt = round_to_tse_tick(cv * 0.997, fc, "nearest")
                half_pt = round_to_tse_tick(_apply_key_level_damping(entry_pt + abs(entry_pt - sl) * 1.3, cv, key_levels), fc, "ceil")
                tp_damped = _apply_key_level_damping(tp, cv, key_levels)
                xs = [45.0, 135.0, 225.0, 305.0]
                ys_px = [cv, entry_pt, half_pt, tp_damped]
                u_weights = [0.15 * u_now, 1.25, 0.85, 1.25]
                entry_lbl = f"🛒 買い ({fmt_px(entry_pt, is_jp, fc)})"
                path_col = "#34d399"
                mid_idx = 1

            header_sub = f"ATR14基準コーン ｜ {gap_tag}"
            title_txt = f"🗺️ 明日の想定値動きナビ（理想TPルート想定・SL到達リスクも同確率帯{live_tag}）"

        n_pts = len(xs)
        p75_arr, p25_arr, p90_arr, p10_arr = [], [], [], []
        for idx_p in range(n_pts):
            t_frac = (idx_p + 0.25) / float(n_pts)
            sigma_t = daily_atr * 0.42 * math.sqrt(t_frac) * u_weights[idx_p]
            p75_arr.append(ys_px[idx_p] + 0.675 * sigma_t)
            p25_arr.append(max(ys_px[idx_p] - 0.675 * sigma_t, cv * 0.5))
            p90_arr.append(ys_px[idx_p] + 1.282 * sigma_t)
            p10_arr.append(max(ys_px[idx_p] - 1.282 * sigma_t, cv * 0.5))

        all_p = list(ys_px) + p90_arr + p10_arr + [tp, sl, entry_pt, half_pt]
        p_min, p_max = min(all_p) * 0.9965, max(all_p) * 1.0035
        span = max(p_max - p_min, 1e-4)
        def to_y(val): return round(158.0 - ((val - p_min) / span) * 130.0, 1)

        poly_90_pts = " ".join([f"{xs[i]},{to_y(p90_arr[i])}" for i in range(n_pts)] + [f"{xs[i]},{to_y(p10_arr[i])}" for i in range(n_pts - 1, -1, -1)])
        poly_75_pts = " ".join([f"{xs[i]},{to_y(p75_arr[i])}" for i in range(n_pts)] + [f"{xs[i]},{to_y(p25_arr[i])}" for i in range(n_pts - 1, -1, -1)])
        cone_fill_90 = "rgba(251,113,133,0.10)" if is_short else "rgba(52,211,153,0.10)"
        cone_fill_75 = "rgba(251,113,133,0.20)" if is_short else "rgba(52,211,153,0.20)"

        extra_levels_svg = ""
        if hvn_wall > 0 and p_min <= hvn_wall <= p_max:
            yhvn = to_y(hvn_wall)
            extra_levels_svg += f'<line x1="35" y1="{yhvn}" x2="345" y2="{yhvn}" stroke="#f59e0b" stroke-width="1.1" stroke-dasharray="3,2"/><text x="38" y="{max(12.0, yhvn-2)}" fill="#fde047" font-size="8.2" font-weight="bold">🧱 HVN壁 ({fmt_px(hvn_wall, is_jp, fc)})</text>'
        if pdh_val > 0 and p_min <= pdh_val <= p_max:
            ypdh = to_y(pdh_val)
            extra_levels_svg += f'<line x1="35" y1="{ypdh}" x2="345" y2="{ypdh}" stroke="#facc15" stroke-width="1.0" stroke-dasharray="4,3"/><text x="38" y="{max(12.0, ypdh-2)}" fill="#fef08a" font-size="8.2" font-weight="bold">📍 PDH ({fmt_px(pdh_val, is_jp, fc)})</text>'
        if ob_sup > 0 and p_min <= ob_sup <= p_max:
            yob = to_y(ob_sup)
            extra_levels_svg += f'<line x1="35" y1="{yob}" x2="345" y2="{yob}" stroke="#10b981" stroke-width="1.0" stroke-dasharray="3,2"/><text x="38" y="{min(176.0, yob+9)}" fill="#6ee7b7" font-size="8.2" font-weight="bold">🏛️ OB支持 ({fmt_px(ob_sup, is_jp, fc)})</text>'

        y_tp, y_sl, y_half = to_y(tp), to_y(sl), to_y(half_pt)
        ys_svg = [to_y(v) for v in ys_px]
        if n_pts == 5:
            path_d = f"M {xs[0]} {ys_svg[0]} L {xs[1]} {ys_svg[1]} Q {round((xs[1]+xs[2])/2,1)} {ys_svg[2]}, {xs[2]} {ys_svg[2]} Q {round((xs[2]+xs[3])/2,1)} {round((ys_svg[2]+ys_svg[3])/2,1)}, {xs[3]} {ys_svg[3]} L {xs[4]} {ys_svg[4]}"
            end_lbl = f"大引け {fmt_px(ys_px[4], is_jp, fc)}"
            sub_pt_x, sub_pt_y = xs[3], ys_svg[3]
            sub_pt_lbl = str(dd_i.get("dip_time") if is_short else dd_i.get("peak_time") or "")
            open_pt_svg = f'<circle cx="{xs[1]}" cy="{ys_svg[1]}" r="3.6" fill="#c084fc"/><text x="{xs[1]}" y="{max(12.0, ys_svg[1]-6)}" fill="#e9d5ff" font-size="8.2" text-anchor="middle">{"現在/始" if is_live else "始値想定"}</text>'
        else:
            path_d = f"M {xs[0]} {ys_svg[0]} Q {round((xs[0]+xs[1])/2,1)} {round((ys_svg[0]+ys_svg[1])/2,1)}, {xs[1]} {ys_svg[1]} Q {round((xs[1]+xs[2])/2,1)} {round((ys_svg[1]+ys_svg[2])/2,1)}, {xs[2]} {ys_svg[2]} Q {round((xs[2]+xs[3])/2,1)} {round((ys_svg[2]+ys_svg[3])/2,1)}, {xs[3]} {ys_svg[3]}"
            end_lbl = f"TP到達 {fmt_px(ys_px[3], is_jp, fc)}"
            sub_pt_x, sub_pt_y = xs[2], ys_svg[2]
            sub_pt_lbl = "+1.3R"
            open_pt_svg = ""

        risk_path_svg = f'<path d="M {xs[0]} {ys_svg[0]} Q {round((xs[0]+xs[mid_idx])/2,1)} {round((ys_svg[0]+y_sl)/2,1)}, {xs[-1]} {y_sl}" fill="none" stroke="rgba(239,68,68,0.45)" stroke-width="1.6" stroke-dasharray="3,4"/>'
        mid_cx, mid_cy = xs[mid_idx], ys_svg[mid_idx]
        rect_x = round(min(max(mid_cx - 72.0, 42.0), 198.0), 1)
        rect_y = round(min(158.0, max(18.0, mid_cy + 7.0)), 1)

        return (
            f'<div class="svg-chart-wrap" style="border-color:{"rgba(249,115,22,0.5)" if has_dd else "rgba(16,185,129,0.45)"};margin-top:8px;">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;font-size:10.5px;font-weight:800;color:{"#fdba74" if has_dd else "#6ee7b7"};margin-bottom:4px;">'
            f'<span>{title_txt}</span>'
            f'<span style="font-family:JetBrains Mono,monospace;font-size:9.5px;color:#7dd3fc;">{header_sub}</span></div>'
            f'<svg viewBox="0 0 360 184" width="100%" style="max-height:190px;display:block;">'
            f'<polygon points="{poly_90_pts}" fill="{cone_fill_90}" stroke="none"/>'
            f'<polygon points="{poly_75_pts}" fill="{cone_fill_75}" stroke="none"/>'
            f'{extra_levels_svg}'
            f'<line x1="35" y1="{y_tp}" x2="345" y2="{y_tp}" stroke="#10b981" stroke-width="1.2" stroke-dasharray="4,3"/>'
            f'<text x="342" y="{max(12.0, y_tp-3)}" fill="#6ee7b7" font-size="8.8" font-weight="bold" text-anchor="end">🎯 TP ({fmt_px(tp, is_jp, fc)})</text>'
            f'<line x1="35" y1="{y_half}" x2="345" y2="{y_half}" stroke="#facc15" stroke-width="1" stroke-dasharray="3,3"/>'
            f'<text x="342" y="{max(22.0, y_half-3)}" fill="#fde047" font-size="8.5" font-weight="bold" text-anchor="end">💰 +1.3R ({fmt_px(half_pt, is_jp, fc)})</text>'
            f'<line x1="35" y1="{y_sl}" x2="345" y2="{y_sl}" stroke="#ef4444" stroke-width="1.4" stroke-dasharray="4,2"/>'
            f'<text x="342" y="{min(178.0, y_sl+11)}" fill="#fca5a5" font-size="8.8" font-weight="bold" text-anchor="end">🛡️ SL ({fmt_px(sl, is_jp, fc)})</text>'
            f'{risk_path_svg}'
            f'<path d="{path_d}" fill="none" stroke="{path_col}" stroke-width="2.6" stroke-dasharray="5,3"/>'
            f'<circle cx="{xs[0]}" cy="{ys_svg[0]}" r="4" fill="#94a3b8"/><text x="{xs[0]}" y="{max(12.0, ys_svg[0]-6)}" fill="#cbd5e1" font-size="8.5" text-anchor="middle">現在値</text>'
            f'{open_pt_svg}'
            f'<circle cx="{mid_cx}" cy="{mid_cy}" r="5.5" fill="#38bdf8" stroke="#fff" stroke-width="1.2"/>'
            f'<rect x="{rect_x}" y="{rect_y}" width="144" height="15" rx="4" fill="rgba(7,11,20,0.92)" stroke="#38bdf8" stroke-width="1"/>'
            f'<text x="{round(rect_x + 72.0, 1)}" y="{round(rect_y + 10.5, 1)}" fill="#7dd3fc" font-size="8.6" font-weight="bold" text-anchor="middle">{html.escape(entry_lbl)}</text>'
            f'<circle cx="{sub_pt_x}" cy="{sub_pt_y}" r="4.2" fill="#facc15"/><text x="{sub_pt_x}" y="{max(12.0, sub_pt_y-6)}" fill="#fde047" font-size="8.2" text-anchor="middle">{html.escape(sub_pt_lbl)}</text>'
            f'<circle cx="{xs[-1]}" cy="{ys_svg[-1]}" r="5.2" fill="{"#f97316" if has_dd else "#10b981"}" stroke="#fff" stroke-width="1.2"/>'
            f'<text x="{xs[-1]}" y="{min(178.0, ys_svg[-1]+12)}" fill="{"#fdba74" if has_dd else "#6ee7b7"}" font-size="8.6" font-weight="bold" text-anchor="middle">{html.escape(end_lbl)}</text>'
            f'</svg></div>'
        )
    except Exception:
        return ""

def build_intraday_svg_chart(df: pd.DataFrame, r: dict) -> str:
    try:
        if df is None or df.empty: return ""
        is_jp = ".T" in str(r.get("full_code", ""))
        fc = str(r.get("full_code", ""))
        latest_d = df["_trade_date"].iloc[-1]
        sub = df[df["_trade_date"] == latest_d].copy()
        if len(sub) < 3: sub = df.tail(40).copy()
        o, h, l, c, v = [sub[col].values.astype(float) for col in ["Open", "High", "Low", "Close", "Volume"]]
        n = len(c)
        typ_arr = (h + l + c) / 3.0
        cum_pv = np.cumsum(typ_arr * np.maximum(v, 1.0))
        cum_v = np.cumsum(np.maximum(v, 1.0))
        vwap_arr = cum_pv / cum_v
        cum_pv2 = np.cumsum((typ_arr ** 2) * np.maximum(v, 1.0))
        vwap_var_arr = np.maximum((cum_pv2 / cum_v) - (vwap_arr ** 2), 0.0)
        vwap_std_arr = np.sqrt(vwap_var_arr)
        vwap_p1_arr = vwap_arr + vwap_std_arr
        vwap_p2_arr = vwap_arr + 2.0 * vwap_std_arr

        or15_hi = float(r.get("or15_high", np.max(h[:min(3, n)])))
        or15_lo = float(r.get("or15_low", np.min(l[:min(3, n)])))
        cv = float(r.get("raw_close", c[-1]))
        tp = float(r.get("raw_tp", cv * 1.02))
        sl = float(r.get("raw_sl", cv * 0.99))
        hvn_wall = float(r.get("daily_2y", {}).get("hvn_wall_price", 0.0))
        pdh_val = float(r.get("pdh", 0.0))
        ob_sup = float(r.get("ob_support_px", 0.0))
        ob_hi = float(r.get("ob_high_px", 0.0))

        price_refs = [float(np.min(l)), float(np.max(h)), or15_hi, or15_lo, cv, tp, sl, float(np.max(vwap_p1_arr))]
        if hvn_wall > 0: price_refs.append(hvn_wall)
        if pdh_val > 0 and abs(pdh_val - cv) / max(cv, 1e-4) <= 0.08: price_refs.append(pdh_val)
        if ob_sup > 0: price_refs.append(ob_sup)
        p_min, p_max = min(price_refs) * 0.9985, max(price_refs) * 1.0015
        span = max(p_max - p_min, 1e-4)

        W, H, chart_r, vp_w = 420.0, 225.0, 325.0, 62.0
        def to_y(val): return round(200.0 - ((val - p_min) / span) * 175.0, 1)
        def to_x(idx): return round(18.0 + (idx / max(n - 1, 1)) * (chart_r - 24.0), 1)

        y_or_hi, y_or_lo = to_y(or15_hi), to_y(or15_lo)
        or_rect_y = min(y_or_hi, y_or_lo)
        or_rect_h = max(abs(y_or_lo - y_or_hi), 2.0)

        ob_band_svg = ""
        if ob_sup > 0 and p_min <= ob_sup <= p_max:
            y_ob_lo = to_y(ob_sup)
            y_ob_hi = to_y(ob_hi if (ob_hi > ob_sup and ob_hi <= p_max) else ob_sup * 1.004)
            ob_h = max(abs(y_ob_lo - y_ob_hi), 4.0)
            ob_band_svg = (
                f'<rect x="15" y="{min(y_ob_hi, y_ob_lo)}" width="{chart_r - 15}" height="{ob_h}" fill="rgba(16,185,129,0.16)" stroke="rgba(16,185,129,0.55)" stroke-width="0.8"/>'
                f'<text x="18" y="{min(212.0, max(12.0, y_ob_lo - 2))}" fill="#6ee7b7" font-size="8" font-weight="bold">🏛️ 機関OB支持帯 ({fmt_px(ob_sup, is_jp, fc)})</text>'
            )

        vp_bins = np.linspace(p_min, p_max, 13)
        vp_hist = np.bincount(np.clip(np.digitize(typ_arr, vp_bins) - 1, 0, 11), weights=np.maximum(v, 1.0), minlength=12)
        vp_max = max(float(np.max(vp_hist)), 1.0)
        vp_bars_svg = ""
        for bi in range(12):
            bw = round((float(vp_hist[bi]) / vp_max) * vp_w, 1)
            by1, by2 = to_y(vp_bins[bi + 1]), to_y(vp_bins[bi])
            bh = max(abs(by2 - by1) - 1.0, 2.0)
            vp_bars_svg += f'<rect x="{round(W - 10.0 - bw, 1)}" y="{min(by1, by2)}" width="{bw}" height="{bh}" fill="rgba(56,189,248,0.35)" stroke="rgba(56,189,248,0.6)" stroke-width="0.5"/>'

        bar_w = max(2.2, min(7.0, (chart_r - 24.0) / max(n * 1.45, 1.0)))
        candles_svg, vwap_pts, p1_pts, p2_pts = "", [], [], []
        for i in range(n):
            cx = to_x(i)
            yo, yh, yl, yc = to_y(o[i]), to_y(h[i]), to_y(l[i]), to_y(c[i])
            col = "#10b981" if c[i] >= o[i] else "#ef4444"
            candles_svg += f'<line x1="{cx}" y1="{yh}" x2="{cx}" y2="{yl}" stroke="{col}" stroke-width="1"/><rect x="{round(cx - bar_w/2, 1)}" y="{min(yo, yc)}" width="{round(bar_w, 1)}" height="{max(abs(yc - yo), 1.4)}" fill="{col}"/>'
            vwap_pts.append(f"{cx},{to_y(vwap_arr[i])}")
            p1_pts.append(f"{cx},{to_y(np.clip(vwap_p1_arr[i], p_min, p_max))}")
            p2_pts.append(f"{cx},{to_y(np.clip(vwap_p2_arr[i], p_min, p_max))}")

        y_tp, y_sl, y_cv = to_y(tp), to_y(sl), to_y(cv)
        hvn_svg = ""
        if hvn_wall > 0 and p_min <= hvn_wall <= p_max:
            yhvn = to_y(hvn_wall)
            hvn_svg = f'<line x1="15" y1="{yhvn}" x2="{chart_r}" y2="{yhvn}" stroke="#f59e0b" stroke-width="1.3" stroke-dasharray="4,2"/><text x="18" y="{max(12.0, yhvn-3)}" fill="#fde047" font-size="8.5" font-weight="bold">🧱 HVNしこり壁 ({fmt_px(hvn_wall, is_jp, fc)})</text>'

        pdh_svg = ""
        if pdh_val > 0 and p_min <= pdh_val <= p_max:
            ypdh = to_y(pdh_val)
            pdh_svg = f'<line x1="15" y1="{ypdh}" x2="{chart_r}" y2="{ypdh}" stroke="#facc15" stroke-width="1.2" stroke-dasharray="5,3"/><text x="{chart_r - 2}" y="{max(12.0, ypdh-3)}" fill="#fef08a" font-size="8" font-weight="bold" text-anchor="end">📍 PDH前日高値 ({fmt_px(pdh_val, is_jp, fc)})</text>'

        return (
            f'<div class="svg-chart-wrap">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;font-size:11px;font-weight:800;color:#38bdf8;margin-bottom:4px;">'
            f'<span>📊 当日5分足 × VWAP±1σ/2σ × OR15 × PDH × 機関OB支持帯</span>'
            f'<span style="font-size:9.5px;color:#94a3b8;">右端棒: 価格帯出来高</span></div>'
            f'<svg viewBox="0 0 {int(W)} {int(H)}" width="100%" style="max-height:230px;display:block;">'
            f'<rect x="15" y="{or_rect_y}" width="{chart_r - 15}" height="{or_rect_h}" fill="rgba(168,85,247,0.14)" stroke="rgba(168,85,247,0.4)" stroke-width="0.8" stroke-dasharray="2,2"/>'
            f'<text x="18" y="{max(11.0, or_rect_y + 9)}" fill="#d8b4fe" font-size="8">OR15帯 ({fmt_px(or15_lo, is_jp, fc)}〜{fmt_px(or15_hi, is_jp, fc)})</text>'
            f'{ob_band_svg}{vp_bars_svg}{candles_svg}'
            f'<polyline fill="none" stroke="rgba(56,189,248,0.55)" stroke-width="1.1" stroke-dasharray="3,2" points="{" ".join(p1_pts)}"/>'
            f'<polyline fill="none" stroke="rgba(244,114,182,0.55)" stroke-width="1.1" stroke-dasharray="2,2" points="{" ".join(p2_pts)}"/>'
            f'<polyline fill="none" stroke="#38bdf8" stroke-width="1.8" points="{" ".join(vwap_pts)}"/>'
            f'{hvn_svg}{pdh_svg}'
            f'<line x1="15" y1="{y_tp}" x2="{chart_r}" y2="{y_tp}" stroke="#10b981" stroke-width="1.2" stroke-dasharray="4,2"/>'
            f'<text x="{chart_r - 2}" y="{max(11.0, y_tp - 2)}" fill="#6ee7b7" font-size="8.5" font-weight="bold" text-anchor="end">TP {fmt_px(tp, is_jp, fc)}</text>'
            f'<line x1="15" y1="{y_sl}" x2="{chart_r}" y2="{y_sl}" stroke="#ef4444" stroke-width="1.2" stroke-dasharray="4,2"/>'
            f'<text x="{chart_r - 2}" y="{min(218.0, y_sl + 9)}" fill="#fca5a5" font-size="8.5" font-weight="bold" text-anchor="end">SL {fmt_px(sl, is_jp, fc)}</text>'
            f'<line x1="15" y1="{y_cv}" x2="{chart_r}" y2="{y_cv}" stroke="#f8fafc" stroke-width="0.9" stroke-dasharray="2,2"/>'
            f'</svg></div>'
        )
    except Exception:
        return ""

def _build_equity_and_session_html(hist_rows: list, is_jp: bool) -> str:
    traded = [x for x in reversed(hist_rows) if x.get("result_category") != "NOTRADE"]
    if not traded:
        return ""
    cum_vals = [0.0]
    acc = 0.0
    for tr in traded:
        acc += float(tr.get("return_pct", 0.0))
        cum_vals.append(round(acc, 2))
    c_min, c_max = min(cum_vals), max(cum_vals)
    span = max(c_max - c_min, 0.5)
    W, H = 340.0, 68.0
    pts = []
    for idx, val in enumerate(cum_vals):
        px = round(10.0 + (idx / max(len(cum_vals) - 1, 1)) * (W - 20.0), 1)
        py = round(56.0 - ((val - c_min) / span) * 44.0, 1)
        pts.append(f"{px},{py}")
    y_zero = round(56.0 - ((0.0 - c_min) / span) * 44.0, 1)
    line_col = "#10b981" if cum_vals[-1] >= 0 else "#ef4444"
    eq_svg = (
        f'<svg viewBox="0 0 {int(W)} {int(H)}" width="100%" style="max-height:72px;display:block;">'
        f'<line x1="10" y1="{y_zero}" x2="{int(W-10)}" y2="{y_zero}" stroke="rgba(148,163,184,0.35)" stroke-width="1" stroke-dasharray="3,2"/>'
        f'<polyline fill="none" stroke="{line_col}" stroke-width="2.2" points="{" ".join(pts)}"/>'
        f'<text x="12" y="12" fill="#94a3b8" font-size="8.5">累積リターン推移 ({len(traded)}戦)</text>'
        f'<text x="{int(W-12)}" y="12" fill="{line_col}" font-size="9.5" font-weight="bold" text-anchor="end">{cum_vals[-1]:+.2f}%</text>'
        f'</svg>'
    )

    if is_jp:
        buckets = {"前場初動 9:05-9:30": [0, 0], "前場トレンド 9:30-11:30": [0, 0], "後場 12:30-14:30": [0, 0]}
    else:
        buckets = {"米国序盤(開始30分)": [0, 0], "米国前半〜中盤": [0, 0], "米国後半〜引け前": [0, 0]}
    for tr in traded:
        hm = str(tr.get("entry_hm", ""))
        rcat = tr.get("result_category", "")
        if rcat not in ("WIN", "LOSE"): continue
        b_key = "前場トレンド 9:30-11:30" if is_jp else "米国前半〜中盤"
        if ":" in hm:
            try:
                hh, mm = [int(p) for p in hm.split(":")[:2]]
                mins = hh * 60 + mm
                if is_jp:
                    if mins < 9 * 60 + 30: b_key = "前場初動 9:05-9:30"
                    elif mins < 12 * 60: b_key = "前場トレンド 9:30-11:30"
                    else: b_key = "後場 12:30-14:30"
                else:
                    if mins < 10 * 60: b_key = "米国序盤(開始30分)"
                    elif mins < 14 * 60: b_key = "米国前半〜中盤"
                    else: b_key = "米国後半〜引け前"
            except Exception: pass
        buckets[b_key][1] += 1
        if rcat == "WIN": buckets[b_key][0] += 1

    sess_pills = ""
    for lbl, (w_n, tot_n) in buckets.items():
        wr_s = f"{(w_n / tot_n * 100.0):.0f}%" if tot_n > 0 else "-"
        col_s = "#6ee7b7" if (tot_n > 0 and (w_n / tot_n) >= 0.5) else "#cbd5e1"
        sess_pills += f'<div style="background:rgba(15,23,42,0.85);border:1px solid rgba(56,189,248,0.22);border-radius:6px;padding:4px 6px;text-align:center;"><div style="font-size:9px;color:#94a3b8;">{lbl}</div><div style="font-size:11px;font-weight:800;color:{col_s};">{tot_n}戦 / 勝率 {wr_s}</div></div>'

    return (
        f'<div style="background:rgba(15,23,42,0.65);border:1px solid rgba(56,189,248,0.25);border-radius:8px;padding:7px 9px;margin-bottom:7px;">'
        f'{eq_svg}'
        f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:5px;margin-top:5px;">{sess_pills}</div>'
        f'</div>'
    )
# === app.py PART 2/5 END ===
# === app.py PART 3/5 START ===
def _build_replay_narrative_html(hr: dict, is_jp: bool, fc: str) -> str:
    rcat = hr.get("result_category", "NOTRADE")
    side = str(hr.get("side") or ("SHORT" if "空売り" in str(hr.get("outcome", "")) else "LONG")).upper()
    is_short = (side == "SHORT")
    ent_px = float(hr.get("entry_price", 0.0) or 0.0)
    ext_px = float(hr.get("exit_price", 0.0) or 0.0)
    final_ext_px = float(hr.get("final_exit_px_raw") or ext_px)
    tp_px = float(hr.get("tp_price_raw", 0.0) or 0.0)
    sl_px = float(hr.get("sl_price_raw", 0.0) or 0.0)
    half_px = float(hr.get("half_px_raw", 0.0) or 0.0)
    ent_hm = str(hr.get("entry_hm") or "-")
    half_hm = str(hr.get("half_hm") or "")
    ext_hm = str(hr.get("exit_hm") or "-")
    plan_s = str(hr.get("plan_short") or "-")
    ret_v = float(hr.get("return_pct", 0.0) or 0.0)
    r_v = float(hr.get("r_mult", 0.0) or 0.0)
    prof_v = float(hr.get("profit_val", 0.0) or 0.0)
    out_txt = str(hr.get("outcome") or "-")
    prof_s = f"{'+' if prof_v >= 0 else ''}{prof_v:,.0f}円" if is_jp else f"{'+' if prof_v >= 0 else ''}${prof_v:,.2f}"
    side_lbl = "空売り(SHORT)" if is_short else "買い(LONG)"
    res_col = "#10b981" if rcat == "WIN" else ("#ef4444" if rcat == "LOSE" else "#fde047")

    tp_s = fmt_px(tp_px, is_jp, fc) if tp_px > 0 else "-"
    sl_s = fmt_px(sl_px, is_jp, fc) if sl_px > 0 else "-"
    ent_s = fmt_px(ent_px, is_jp, fc) if ent_px > 0 else "-"
    final_ext_s = fmt_px(final_ext_px, is_jp, fc) if final_ext_px > 0 else "-"
    avg_ext_note = f"（35%分割加重平均: {fmt_px(ext_px, is_jp, fc)}）" if (half_px > 0 and half_hm and abs(final_ext_px - ext_px) > 1e-4) else ""

    step1 = (
        f"前日までの3階層MTF判定（<b>{html.escape(plan_s)}</b>）を受け、"
        f"<b>{html.escape(ent_hm)}</b> の始値（不利1ティックスリップ反映）<b>{ent_s}</b> で<b>{side_lbl}約定</b>。"
        f"（計画TP: <b style='color:#10b981;'>{tp_s}</b> ／ 初期逆指値SL: <b style='color:#ef4444;'>{sl_s}</b>）"
    )
    if half_px > 0 and half_hm:
        step2 = (
            f"<b>{html.escape(half_hm)}</b> に <b>+1.3R ({fmt_px(half_px, is_jp, fc)})</b> へ到達したため"
            f"建玉の<b>35%を先行利確</b>し、次バー以降から残玉65%の逆指値を建値以上（コスト考慮）へ引き上げてリスクを限定しました。"
        )
    else:
        step2 = "＋1.3R分割利確ラインには未到達のまま、初期逆指値（SL）または時間軸・失速撤退ルールで管理を継続しました。"

    step3 = (
        f"<b>{html.escape(ext_hm)}</b> に <b>{final_ext_s}</b>{avg_ext_note} で最終決済（{html.escape(out_txt)}）。"
        f"往復コスト差引後のネット損益は <b style='color:{res_col};'>{ret_v:+.2f}%（{r_v:+.2f}R ／ {prof_s}）</b> です。"
    )

    return (
        f'<div style="background:rgba(15,23,42,0.82);border:1px solid rgba(56,189,248,0.28);border-radius:7px;padding:8px 10px;margin-top:6px;font-size:11px;line-height:1.65;color:#e2e8f0;">'
        f'<div style="margin-bottom:3px;"><b style="color:#38bdf8;">① エントリー根拠：</b>{step1}</div>'
        f'<div style="margin-bottom:3px;"><b style="color:#fde047;">② 途中の値動き・利益保護：</b>{step2}</div>'
        f'<div><b style="color:{res_col};">③ 最終決済と結果：</b>{step3}</div>'
        f'</div>'
    )


def build_trade_replay_svg(df_hist: pd.DataFrame, hr: dict, is_jp: bool, fc: str, is_1d_tf: bool = False) -> str:
    try:
        if df_hist is None or df_hist.empty or not isinstance(hr, dict):
            return ""
        ent_d = str(hr.get("entry_date") or hr.get("date") or "")[:10]
        ext_d = str(hr.get("exit_date") or ent_d)[:10]
        if not ent_d:
            return ""

        if is_1d_tf:
            d_col = "_d_str" if "_d_str" in df_hist.columns else "_trade_date"
            if d_col not in df_hist.columns:
                idx = df_hist.index if isinstance(df_hist.index, pd.DatetimeIndex) else pd.to_datetime(df_hist.index)
                df_w = df_hist.copy(); df_w[d_col] = idx.strftime("%Y-%m-%d")
            else:
                df_w = df_hist
            dates_all = df_w[d_col].tolist()
            if ent_d not in dates_all:
                return ""
            i_ent = dates_all.index(ent_d)
            i_ext = dates_all.index(ext_d) if ext_d in dates_all else i_ent
            sub = df_w.iloc[max(0, i_ent - 5):min(len(df_w), i_ext + 6)].copy()
            x_keys = sub[d_col].astype(str).tolist()
            ent_key, ext_key = ent_d, ext_d
            half_key = str(hr.get("half_hm") or "")
        else:
            if "_trade_date" not in df_hist.columns or "_bar_hm" not in df_hist.columns:
                df_norm = normalize_ohlcv_df(df_hist, min_rows=3, full_code=fc)
                if df_norm is None: return ""
            else:
                df_norm = df_hist
            sub = df_norm[df_norm["_trade_date"] == ent_d].copy()
            if sub.empty or len(sub) < 3:
                return ""
            x_keys = sub["_bar_hm"].astype(str).tolist()
            ent_key = str(hr.get("entry_hm") or "")
            ext_key = str(hr.get("exit_hm") or "")
            half_key = str(hr.get("half_hm") or "")

        o, h, l, c, v = [sub[col].values.astype(float) for col in ["Open", "High", "Low", "Close", "Volume"]]
        n = len(c)
        if n < 2: return ""

        def _find_idx(target_k: str, fallback: int) -> int:
            if target_k and target_k in x_keys:
                return x_keys.index(target_k)
            if target_k and ":" in target_k:
                t_m = _parse_hhmm_to_minutes(target_k)
                if t_m is not None:
                    best_i, best_d = fallback, 99999
                    for ii, xk in enumerate(x_keys):
                        xm = _parse_hhmm_to_minutes(xk)
                        if xm is not None and abs(xm - t_m) < best_d:
                            best_d, best_i = abs(xm - t_m), ii
                    return best_i
            return fallback

        idx_ent = _find_idx(ent_key, 0)
        idx_ext = _find_idx(ext_key, n - 1)
        idx_half = _find_idx(half_key, -1) if half_key else -1

        ent_px = float(hr.get("entry_price", c[idx_ent]) or c[idx_ent])
        ext_px = float(hr.get("final_exit_px_raw") or hr.get("exit_price", c[idx_ext]) or c[idx_ext])
        tp_px = float(hr.get("tp_price_raw", 0.0) or 0.0)
        sl_px = float(hr.get("sl_price_raw", 0.0) or 0.0)
        half_px = float(hr.get("half_px_raw", 0.0) or 0.0)
        side = str(hr.get("side") or ("SHORT" if "空売り" in str(hr.get("outcome", "")) else "LONG")).upper()
        is_short = (side == "SHORT")
        rcat = str(hr.get("result_category", "NOTRADE"))

        p_refs = [float(np.min(l)), float(np.max(h)), ent_px, ext_px]
        if tp_px > 0: p_refs.append(tp_px)
        if sl_px > 0: p_refs.append(sl_px)
        if half_px > 0: p_refs.append(half_px)
        p_min, p_max = min(p_refs) * 0.9975, max(p_refs) * 1.0025
        span = max(p_max - p_min, 1e-4)

        W, H, pl, pr, pt, pb = 420.0, 210.0, 14.0, 56.0, 16.0, 24.0
        cw = W - pl - pr
        ch = H - pt - pb
        def to_x(i): return round(pl + (i / max(n - 1, 1)) * cw, 1)
        def to_y(val): return round(pt + ch - ((val - p_min) / span) * ch, 1)

        # 約定〜決済ハイライト帯
        x_e1, x_e2 = to_x(min(idx_ent, idx_ext)), to_x(max(idx_ent, idx_ext))
        hi_col = "rgba(16,185,129,0.11)" if rcat == "WIN" else ("rgba(239,68,68,0.11)" if rcat == "LOSE" else "rgba(250,204,21,0.08)")
        hold_rect = f'<rect x="{x_e1}" y="{pt}" width="{max(x_e2 - x_e1, 4.0)}" height="{ch}" fill="{hi_col}"/>'

        # VWAP（5分足のみ）
        vwap_svg = ""
        if not is_1d_tf:
            typ_a = (h + l + c) / 3.0
            vw_a = np.cumsum(typ_a * np.maximum(v, 1.0)) / np.cumsum(np.maximum(v, 1.0))
            v_pts = " ".join([f"{to_x(i)},{to_y(vw_a[i])}" for i in range(n)])
            vwap_svg = f'<polyline fill="none" stroke="#38bdf8" stroke-width="1.3" stroke-dasharray="3,2" points="{v_pts}"/>'

        # TP / SL 基準線
        lvl_svg = ""
        if tp_px > 0 and p_min <= tp_px <= p_max:
            yt = to_y(tp_px)
            lvl_svg += f'<line x1="{pl}" y1="{yt}" x2="{W - pr}" y2="{yt}" stroke="#10b981" stroke-width="1.1" stroke-dasharray="4,3"/><text x="{W - pr + 3}" y="{yt + 3}" fill="#6ee7b7" font-size="8.0" font-weight="bold">TP {fmt_px(tp_px, is_jp, fc)}</text>'
        if sl_px > 0 and p_min <= sl_px <= p_max:
            ys = to_y(sl_px)
            lvl_svg += f'<line x1="{pl}" y1="{ys}" x2="{W - pr}" y2="{ys}" stroke="#ef4444" stroke-width="1.1" stroke-dasharray="4,3"/><text x="{W - pr + 3}" y="{ys + 3}" fill="#fca5a5" font-size="8.0" font-weight="bold">SL {fmt_px(sl_px, is_jp, fc)}</text>'

        # ローソク足
        bw = max(2.0, min(8.0, cw / max(n * 1.45, 1.0)))
        candles = ""
        for i in range(n):
            cx = to_x(i)
            yo, yh, yl, yc = to_y(o[i]), to_y(h[i]), to_y(l[i]), to_y(c[i])
            col = "#10b981" if c[i] >= o[i] else "#ef4444"
            candles += f'<line x1="{cx}" y1="{yh}" x2="{cx}" y2="{yl}" stroke="{col}" stroke-width="1"/><rect x="{round(cx - bw/2, 1)}" y="{min(yo, yc)}" width="{round(bw, 1)}" height="{max(abs(yc - yo), 1.4)}" fill="{col}"/>'

        # 売買ピン
        xe, ye = to_x(idx_ent), to_y(ent_px)
        xx, yx = to_x(idx_ext), to_y(ext_px)
        ent_col = "#fb7185" if is_short else "#38bdf8"
        ent_txt = f"▼売 {fmt_px(ent_px, is_jp, fc)}" if is_short else f"▲買 {fmt_px(ent_px, is_jp, fc)}"
        pins = (
            f'<circle cx="{xe}" cy="{ye}" r="4.6" fill="{ent_col}" stroke="#fff" stroke-width="1.2"/>'
            f'<text x="{xe}" y="{max(11.0, ye - 7)}" fill="{ent_col}" font-size="8.2" font-weight="bold" text-anchor="middle">{html.escape(ent_txt)}</text>'
        )
        if idx_half >= 0 and half_px > 0:
            xh, yh_p = to_x(idx_half), to_y(half_px)
            pins += (
                f'<circle cx="{xh}" cy="{yh_p}" r="4.0" fill="#facc15" stroke="#050811" stroke-width="1.1"/>'
                f'<text x="{xh}" y="{max(11.0, yh_p - 6)}" fill="#fde047" font-size="7.8" font-weight="bold" text-anchor="middle">+1.3R 35%</text>'
            )
        ext_col = "#10b981" if rcat == "WIN" else ("#ef4444" if rcat == "LOSE" else "#fde047")
        pins += (
            f'<circle cx="{xx}" cy="{yx}" r="4.6" fill="{ext_col}" stroke="#fff" stroke-width="1.2"/>'
            f'<text x="{xx}" y="{min(H - pb - 2, yx + 12)}" fill="{ext_col}" font-size="8.2" font-weight="bold" text-anchor="middle">■決済 {fmt_px(ext_px, is_jp, fc)}</text>'
        )

        # X軸ラベル（先頭・中間・末尾）
        x_lbls = ""
        for xi in sorted({0, n // 2, n - 1}):
            x_lbls += f'<text x="{to_x(xi)}" y="{H - 8}" fill="#94a3b8" font-size="8.2" text-anchor="middle">{html.escape(x_keys[xi][-5:])}</text>'

        return (
            f'<div class="svg-chart-wrap" style="border-color:rgba(56,189,248,0.42);margin-top:6px;">'
            f'<div style="display:flex;justify-content:space-between;font-size:10px;font-weight:800;color:#7dd3fc;margin-bottom:3px;">'
            f'<span>🎬 売買リプレイ：{html.escape(ent_d)}（{html.escape("日足" if is_1d_tf else "5分足")}・VWAP青破線）</span>'
            f'<span style="color:{ext_col};">{html.escape(str(hr.get("return_pct", 0.0)))}% / {float(hr.get("r_mult", 0.0)):+.2f}R</span>'
            f'</div>'
            f'<svg viewBox="0 0 {int(W)} {int(H)}" width="100%" style="max-height:220px;display:block;">'
            f'{hold_rect}{lvl_svg}{vwap_svg}{candles}{pins}{x_lbls}'
            f'</svg></div>'
        )
    except Exception:
        return ""


def _render_leakfree_trade_replay_ui(r_m: dict):
    ft = r_m.get("forward_test") or {}
    hist_rows = ft.get("history_rows") or []
    traded = [hr for hr in hist_rows if hr.get("result_category") != "NOTRADE"]
    if not traded:
        return
    fc = str(r_m.get("full_code", "")).strip().upper()
    is_jp = ".T" in fc
    is_1d_tf = (str((r_m.get("strat") or {}).get("tf", "5m")) == "1d")

    labels = []
    label_to_hr = {}
    for idx, hr in enumerate(traded[:12]):
        rcat = hr.get("result_category", "")
        mark = "⭕" if rcat == "WIN" else ("🛡️" if rcat == "LOSE" else "⚖️")
        lbl = f"{mark} {str(hr.get('entry_date', hr.get('date', '')))[5:]} {str(hr.get('entry_hm', ''))} ({float(hr.get('r_mult', 0.0)):+.2f}R)"
        if lbl in label_to_hr:
            lbl = f"{lbl} #{idx+1}"
        labels.append(lbl)
        label_to_hr[lbl] = hr

    with st.expander(f"🎬 約定トレードをクリックして売買リプレイ（チャート画像＋文章解説）を見る（{len(traded)}戦）", expanded=False):
        rk = f"replay_pick_{fc}_{str((r_m.get('strat') or {}).get('style_name', 'dt'))}"
        if hasattr(st, "pills"):
            sel_lbl = st.pills("リプレイ対象トレード", labels, default=labels[0], selection_mode="single", label_visibility="collapsed", key=rk) or labels[0]
        else:
            sel_lbl = st.radio("リプレイ対象トレード", labels, index=0, horizontal=True, label_visibility="collapsed", key=rk)
        hr_sel = label_to_hr.get(sel_lbl) or traded[0]

        df_hist = None
        if is_1d_tf:
            d2_cache = globals().get("_TICKER_2Y_CACHE", {})
            ent_2y = d2_cache.get(fc)
            if isinstance(ent_2y, tuple) and len(ent_2y) == 2 and isinstance(ent_2y[1], dict):
                df_hist = ent_2y[1].get("df_daily_clean")
        else:
            c5_cache = globals().get("_TICKER_5M_CACHE", {})
            ent_5m = c5_cache.get(fc)
            if isinstance(ent_5m, tuple) and len(ent_5m) == 2 and isinstance(ent_5m[1], pd.DataFrame):
                df_hist = ent_5m[1]
            if df_hist is None or df_hist.empty:
                try:
                    df_hist = yf.Ticker(fc).history(period="60d", interval="5m", auto_adjust=True)
                except Exception:
                    df_hist = None

        svg_html = build_trade_replay_svg(df_hist, hr_sel, is_jp, fc, is_1d_tf=is_1d_tf)
        if svg_html:
            st.markdown(svg_html, unsafe_allow_html=True)
        else:
            st.caption("ℹ️ 該当日の足データがキャッシュ期間外のため、チャート画像を表示できません（解説のみ表示）。")
        st.markdown(_build_replay_narrative_html(hr_sel, is_jp, fc), unsafe_allow_html=True)


def build_instant_verdict_html(r: dict) -> str:
    r_m = _merge_dd_intel_into_lab_item(r)
    has_dd = bool(r_m.get("has_dd_intel"))
    dd_i = r_m.get("dd_intel", {})
    ft = r_m.get("forward_test", {}); hist_rows = ft.get("history_rows", []); is_jp = ".T" in r_m.get("full_code", ""); is_short = (r_m.get("strat", {}).get("side") == "SHORT")
    fc = str(r_m.get("full_code", ""))
    m10 = r_m.get("macro_10y", {}); d2y = r_m.get("daily_2y", {})
    verified_span_days = int(ft.get("verified_span_days", len(hist_rows)))
    cv = float(r_m.get("raw_close", 0.0))
    tp_v = float(r_m.get("raw_tp", cv))
    sl_v = float(r_m.get("raw_sl", cv))
    vwap_v = float(r_m.get("raw_vwap", cv))
    sh_cnt = int(r_m.get("lot_info", {}).get("shares", 0))
    half_sh = 0 if sh_cnt <= 0 else max(1, int(round(sh_cnt * 0.35)))

    use_dd_oco = False
    dd_oco_fallback_note = ""
    if has_dd:
        f_ent = round_to_tse_tick(float(dd_i.get("fusion_entry_px") or 0.0), fc, "nearest")
        f_1r = round_to_tse_tick(float(dd_i.get("fusion_half_r_px") or 0.0), fc, "floor" if is_short else "ceil")
        f_tp = round_to_tse_tick(float(dd_i.get("fusion_tp_px") or 0.0), fc, "floor" if is_short else "ceil")
        f_sl = round_to_tse_tick(float(dd_i.get("fusion_sl_px") or 0.0), fc, "ceil" if is_short else "floor")
        inv_ok = (0 < f_tp < f_1r < f_ent < f_sl) if is_short else (0 < f_sl < f_ent < f_1r < f_tp)
        if inv_ok:
            use_dd_oco = True
            entry_ref_px, half_r_px, oco_tp_px, oco_sl_px = f_ent, f_1r, f_tp, f_sl
        else:
            dd_oco_fallback_note = "⚠️ DD統合価格が不変条件外のためLAB単独OCOへ統一"

    if not use_dd_oco:
        oco_tp_px = round_to_tse_tick(tp_v, fc, "floor" if is_short else "ceil")
        oco_sl_px = round_to_tse_tick(sl_v, fc, "ceil" if is_short else "floor")
        if is_short:
            base_ent = max(cv, vwap_v) if vwap_v > 0 else cv
            entry_ref_px = round_to_tse_tick(base_ent, fc, "nearest")
            if entry_ref_px >= oco_sl_px and cv < oco_sl_px:
                entry_ref_px = round_to_tse_tick(cv, fc, "nearest")
            raw_half = entry_ref_px - abs(oco_sl_px - entry_ref_px) * 1.3
            clamped_half = max(raw_half, entry_ref_px - max(entry_ref_px - oco_tp_px, 0.0) * 0.65) if oco_tp_px < entry_ref_px else raw_half
            half_r_px = round_to_tse_tick(clamped_half, fc, "floor")
        else:
            base_ent = min(cv, vwap_v) if vwap_v > 0 else cv
            entry_ref_px = round_to_tse_tick(base_ent, fc, "nearest")
            if entry_ref_px <= oco_sl_px and cv > oco_sl_px:
                entry_ref_px = round_to_tse_tick(cv, fc, "nearest")
            raw_half = entry_ref_px + abs(entry_ref_px - oco_sl_px) * 1.3
            clamped_half = min(raw_half, entry_ref_px + max(oco_tp_px - entry_ref_px, 0.0) * 0.65) if oco_tp_px > entry_ref_px else raw_half
            half_r_px = round_to_tse_tick(clamped_half, fc, "ceil")

    if is_short:
        if sh_cnt <= 0:
            side_order_lbl = "発注不可（資金不足または単元割れ）"
        elif is_jp and sh_cnt < 100:
            side_order_lbl = "発注不可（日本株空売りは100株単元必須）"
        else:
            side_order_lbl = f"{'信用新規売り' if is_jp else 'SHORT売り'} {sh_cnt:,}株"
    else:
        side_order_lbl = "発注不可（資金不足または単元割れ）" if sh_cnt <= 0 else f"{'現物/信用買い' if is_jp else 'LONG買い'} {sh_cnt:,}株"

    half_r_disp = "発注不可（0株）" if (sh_cnt <= 0 or (is_short and is_jp and sh_cnt < 100)) else f"{fmt_px(half_r_px, is_jp, fc)} ({half_sh:,}株利確)"
    tick_rule_lbl = "東証呼値丸め済・逆指値同時セット推奨" if is_jp else "米国$0.01刻み・逆指値同時セット推奨"
    oco_header_badge = "🔥 LAB×DD統合OCO（単一ソース検証済）" if use_dd_oco else (dd_oco_fallback_note if dd_oco_fallback_note else tick_rule_lbl)

    dd_oco_cells = ""
    if has_dd:
        s3 = dd_i.get("short_3way", {})
        target_tm = dd_i.get("peak_time", "-") if is_short else dd_i.get("dip_time", "-")
        target_px_s = fmt_px(float(dd_i.get("peak_px") if is_short else dd_i.get("dip_px")), is_jp, fc)
        exp_warn_txt = f"🚨 {dd_i.get('expansion_label','通常')}" if dd_i.get("expansion_active") else f"CVD: {dd_i.get('cvd_label','-')}"
        dd_oco_cells = (
            f'<div class="order-ticket-cell" style="border-color:rgba(249,115,22,0.45);"><div style="font-size:9.5px;color:#fdba74;">🕒 DD{"戻り" if is_short else "押し目"}候補時刻</div><div style="font-size:11.5px;font-weight:800;color:#fed7aa;">{html.escape(target_tm)} ({target_px_s})</div></div>'
            f'<div class="order-ticket-cell" style="border-color:rgba(249,115,22,0.45);"><div style="font-size:9.5px;color:#fdba74;">⚡ DD想定大引け＆3分岐</div><div style="font-size:11px;font-weight:800;color:#7dd3fc;">{fmt_px(float(dd_i.get("est_close_px",cv)), is_jp, fc)} ({float(dd_i.get("est_close_chg",0)):+.2f}%) ▲{s3.get("p_up",33)}%/▼{s3.get("p_down",33)}%</div></div>'
            f'<div class="order-ticket-cell" style="border-color:rgba(249,115,22,0.45);"><div style="font-size:9.5px;color:#fdba74;">🛡️ DDブレイク・CVD警戒</div><div style="font-size:11px;font-weight:800;color:#fde047;">{html.escape(exp_warn_txt)}</div></div>'
        )

    short_check_html = (
        '<div style="margin-top:6px;background:rgba(244,63,94,0.14);border:1px solid rgba(251,113,133,0.45);border-radius:6px;padding:5px 8px;font-size:10.5px;color:#fecdd3;font-weight:700;">'
        '⚠️ 発注前確認：信用区分（制度/一日信用在庫・売禁有無）・逆日歩/借株料を必ず証券アプリで確認してください。'
        '</div>'
        if is_short else ""
    )

    order_ticket_html = (
        f'<div class="order-ticket-box">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;">'
        f'<span style="font-size:12.5px;font-weight:900;color:#38bdf8;">📱 スマホ証券アプリ即発注用・OCOオーダーチケットBOX</span>'
        f'<span style="font-size:10px;color:#fde047;font-weight:700;">{html.escape(oco_header_badge)}</span>'
        f'</div>'
        f'<div class="order-ticket-grid">'
        f'<div class="order-ticket-cell"><div style="font-size:9.5px;color:#94a3b8;">① 売買方向 ＆ 推奨株数</div><div style="font-size:12px;font-weight:900;color:{"#fb7185" if is_short else "#6ee7b7"};">{html.escape(side_order_lbl)}</div></div>'
        f'<div class="order-ticket-cell"><div style="font-size:9.5px;color:#94a3b8;">② 推奨エントリー目安</div><div style="font-size:12px;font-weight:800;color:#f8fafc;">{fmt_px(entry_ref_px, is_jp, fc)} 付近</div></div>'
        f'<div class="order-ticket-cell"><div style="font-size:9.5px;color:#fde047;">③ +1.3R 35%分割利確</div><div style="font-size:12px;font-weight:800;color:#fde047;">{html.escape(half_r_disp)}</div></div>'
        f'<div class="order-ticket-cell"><div style="font-size:9.5px;color:#10b981;">④ 最終利確目標 (TP指値)</div><div style="font-size:12px;font-weight:900;color:#10b981;">{fmt_px(oco_tp_px, is_jp, fc)}</div></div>'
        f'<div class="order-ticket-cell"><div style="font-size:9.5px;color:#ef4444;">⑤ 必須・損切り逆指値 (SL)</div><div style="font-size:12px;font-weight:900;color:#ef4444;">{fmt_px(oco_sl_px, is_jp, fc)}</div></div>'
        f'{dd_oco_cells}'
        f'</div>{short_check_html}</div>'
    )

    table_rows_html = ""
    for hr in hist_rows:
        res_cat = hr.get("result_category") or ("WIN" if hr.get("is_win") is True else ("LOSE" if hr.get("is_win") is False else "NOTRADE"))
        res_color = "#10b981" if res_cat == "WIN" else ("#ef4444" if res_cat == "LOSE" else ("#fde047" if res_cat == "SCRATCH" else "#94a3b8"))
        ret_v, prof_v = float(hr.get("return_pct", 0.0)), float(hr.get("profit_val", 0.0))
        ret_s = "-" if res_cat == "NOTRADE" else f"{'+' if ret_v >= 0 else ''}{ret_v:.2f}%"
        if res_cat == "NOTRADE":
            prof_s = "未約定"
        elif sh_cnt <= 0:
            prof_s = "参考%"
        else:
            prof_s = f"{'+' if prof_v >= 0 else ''}{prof_v:,.0f}円" if is_jp else f"{'+' if prof_v >= 0 else ''}${prof_v:,.2f}"
        hold_days = int(hr.get("hold_days", 1))
        ehm = str(hr.get("entry_hm", ""))
        hm_tag = f" {ehm}" if (res_cat != "NOTRADE" and ehm and ehm != "-") else ""
        date_disp = f"{hr.get('date', '-')}{hm_tag} ({hold_days}日保有)" if (res_cat != "NOTRADE" and hold_days > 1) else f"{hr.get('date', '-')}{hm_tag}"
        table_rows_html += f"<tr><td>{html.escape(date_disp)}</td><td style='color:#38bdf8;'>{html.escape(str(hr.get('plan_short', '-')))}</td><td style='font-family:monospace;'>{html.escape(str(hr.get('entry_str', '-')))} → {html.escape(str(hr.get('exit_str', '-')))}</td><td style='color:{res_color};font-weight:800;'>{html.escape(str(hr.get('outcome', '-')))}</td><td style='color:{res_color};font-family:monospace;font-weight:800;'>{ret_s} ({prof_s})</td></tr>"
    if not table_rows_html: table_rows_html = "<tr><td colspan='5' style='text-align:center;color:#94a3b8;'>確定決済済みの市場データ蓄積後に自動検証ログが追記されます。</td></tr>"

    tot_p = float(ft.get("total_profit_native", ft.get("total_profit_yen", 0.0)))
    tot_p_str = "（0株のため参考%のみ）" if sh_cnt <= 0 else (f"{'+' if tot_p >= 0 else ''}{tot_p:,.0f}円" if is_jp else f"{'+' if tot_p >= 0 else ''}${tot_p:,.2f}")
    tot_p_col = "#94a3b8" if sh_cnt <= 0 else ("#10b981" if tot_p >= 0 else "#ef4444")
    traded_days = int(ft.get("total_days", 0)); win_cnt = int(ft.get("win_count", 0)); lose_cnt = int(ft.get("lose_count", max(0, traded_days - win_cnt))); scratch_cnt = int(ft.get("scratch_count", 0)); notrade_cnt = int(ft.get("notrade_count", max(0, len(hist_rows) - traded_days)))
    pf_val = float(ft.get("profit_factor", 0.0)); pf_str = f"{pf_val:.2f}" if pf_val < 99.0 else "∞"
    sqn_val = float(ft.get("sqn", 0.0)); max_dd_val = float(ft.get("max_dd_pct", 0.0)); avg_r_val = float(ft.get("avg_r", 0.0))
    nt_bd = ft.get("notrade_breakdown") if isinstance(ft.get("notrade_breakdown"), dict) else {}
    nt_bd_html = (
        f'<div style="font-size:10px;color:#cbd5e1;margin-bottom:5px;font-family:\'JetBrains Mono\',monospace;">'
        f'見送り内訳: {html.escape(" / ".join(f"{k}={v}" for k, v in sorted(nt_bd.items(), key=lambda x: -int(x[1]))))}'
        f'</div>'
        if nt_bd else ""
    )
    vp_struct_lbl = str(d2y.get("vp_struct_label", "⚖️ 標準出来高分布"))
    rs_30m_val = float(r_m.get("intraday_rs_30m", 0.0))
    tp_lbl = "🎯 空売り利確目標(買い戻し)" if is_short else "🎯 最終目標利確価格"
    sl_lbl = "🛡️ 構造的踏み上げ逆指値" if is_short else "🛡️ 構造的初期逆指値(損切)"
    tf_note = "日足マルチデイ検証" if r_m.get("strat", {}).get("tf") == "1d" else "5分足デイトレ検証"
    eq_sess_html = _build_equity_and_session_html(hist_rows, is_jp)
    forecast_svg_html = build_tomorrow_forecast_svg(r_m)

    daily2y_verdict_html = (
        f'<div style="background:rgba(14,165,233,0.14); border:1px solid rgba(14,165,233,0.42); border-radius:8px; padding:8px 11px; margin-bottom:8px; font-size:11.5px; line-height:1.65; color:#e0f2fe;">'
        f'<b>📈 日足2年中期トレンド＆価格帯別出来高(Volume Profile)診断（3階層MTF・第2層上位足基準）:</b><br>'
        f'・<b>日足レジーム:</b> <span style="color:#fde047;font-weight:800;">{html.escape(str(d2y.get("regime_1d_label", "日足中立")))}</span>（日足トレンドスコア: <b>{d2y.get("daily_trend_score", 50)}点</b> / MA並び: <b>{html.escape(str(d2y.get("ma_align_label", "MA均衡")))}</b>）<br>'
        f'・<b>上値出来高構造(1Y Volume Profile):</b> <b style="color:#6ee7b7;">{html.escape(vp_struct_lbl)}</b> ｜ <b>30分イントラデイRS先行度:</b> <b style="color:{"#34d399" if rs_30m_val>=0 else "#fb7185"};">{rs_30m_val:+.2f}%</b><br>'
        f'・<b>移動平均線・乖離:</b> MA25=<b>{html.escape(str(d2y.get("ma25_str", "-")))}</b> ({d2y.get("ma25_dev_pct", 0.0):+.1f}%) ｜ MA75=<b>{html.escape(str(d2y.get("ma75_str", "-")))}</b> ({d2y.get("ma75_dev_pct", 0.0):+.1f}%) ｜ MA200=<b>{html.escape(str(d2y.get("ma200_str", "-")))}</b><br>'
        f'・<b>モメンタム＆ボラ基準:</b> 日足MACDヒスト=<b>{d2y.get("macd_hist", 0.0):+.2f}</b> ｜ 日足RSI(14)=<b>{d2y.get("daily_rsi14", 50.0):.1f}%</b> ｜ 52週高安位置=<b>{d2y.get("pos_52w_pct", 50.0):.1f}%</b> ｜ 日足ATR14=<b>{html.escape(str(d2y.get("daily_atr14_str", "-")))}</b>'
        f'</div>'
    )
    macro10y_verdict_html = (
        f'<div style="background:rgba(168,85,247,0.14); border:1px solid rgba(168,85,247,0.42); border-radius:8px; padding:8px 11px; margin-bottom:10px; font-size:11.5px; line-height:1.65; color:#f3e8ff;">'
        f'<b>📅 過去10年週足大局アルゴリズム診断（3階層MTF・第1層大局基準）:</b><br>'
        f'・<b>10年レジーム:</b> <span style="color:#fde047;font-weight:800;">{html.escape(str(m10.get("regime_10y_label", "10年大局中立")))}</span>（10年大局スコア: <b>{m10.get("long_10y_score", 50)}点</b>）<br>'
        f'・<b>10年CAGR(年率成長率):</b> <b>{m10.get("cagr_10y", 0.0):+.1f}%</b> ｜ <b>10年レンジ高安位置:</b> <b>{m10.get("pos_10y_pct", 50.0):.1f}%</b> ｜ <b>200週移動平均乖離:</b> <b>{m10.get("ma200w_dev_pct", 0.0):+.1f}%</b><br>'
        f'・<b>10年最大出来高POC（岩盤支持/しこり帯）:</b> <b style="color:#6ee7b7;">{html.escape(str(m10.get("poc_10y_str", "-")))}</b>（{html.escape(str(m10.get("poc_relation_note", "")))}）'
        f'</div>'
    )
    data_span_lbl = str(r_m.get("data_span_label") or "").strip()
    data_span_tag = f" ｜ 実測:{html.escape(data_span_lbl)}" if data_span_lbl else ""
    sample_warn_tag = "（N&lt;10・参考値）" if traded_days < 10 else ""
    forward_table_html = (
        f'<div style="background:rgba(2,6,23,0.85); border:1px solid rgba(56,189,248,0.35); border-radius:8px; padding:10px 12px; margin-top:10px;">'
        f'<div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:4px;">'
        f'<span style="font-size:12.5px; font-weight:800; color:#38bdf8;">📊 直近{verified_span_days}営業日 完全リークフリー検証（{tf_note}・次バー始値+不利1ティックスリップ・コスト {r_m.get("combat_cost_pct",0.1)}%反映{data_span_tag}）</span>'
        f'<span style="font-size:11px; color:#fde047; font-weight:700;">約定 {traded_days}戦 / 見送り {notrade_cnt}日 ｜ 実質勝率: {ft.get("actual_win_rate", 0.0):.1f}%{sample_warn_tag} ({win_cnt}勝{lose_cnt}敗 / 建値{scratch_cnt}件) ｜ PF: <b style="color:#38bdf8;">{pf_str}</b>{sample_warn_tag} ｜ SQN: <b style="color:#c084fc;">{sqn_val:.2f}</b> ｜ 平均R: <b style="color:#6ee7b7;">{avg_r_val:+.2f}R</b> ｜ 最大DD: <b style="color:#f87171;">{max_dd_val:.1f}%</b> ｜ 累計純損益: <span style="color:{tot_p_col};">{tot_p_str}</span></span>'
        f'</div>'
        f'{eq_sess_html}'
        f'{nt_bd_html}'
        f'<div style="font-size:10.5px; color:#94a3b8; margin-bottom:6px;">※5分足・日足・週足四本値（OHLCV）から算出した統計モデル検証ログ（未来データ参照ゼロ・+1.3R 35%分割利確加重反映）</div>'
        f'<div class="admin-table-container" style="margin-top:4px;"><table class="admin-table">'
        f'<thead><tr><th>検証日・約定時刻</th><th>前日決定プラン</th><th>約定→35%分割決済</th><th>実測勝敗結果(±0.15R基準)</th><th>ネット損益率・純損益額</th></tr></thead>'
        f'<tbody>{table_rows_html}</tbody></table></div></div>'
    )
    return (
        f'{order_ticket_html}'
        f'<div style="background:rgba(0,0,0,0.35); border:1px solid rgba(255,255,255,0.12); border-radius:8px; padding:12px; margin-top:5px;">'
        f'{macro10y_verdict_html}{daily2y_verdict_html}'
        f'<div style="display:grid; grid-template-columns: 1fr 1fr 1fr; gap:6px; text-align:center; margin-bottom:10px;">'
        f'<div style="background:rgba(16,185,129,0.15); padding:6px; border-radius:6px; border:1px solid rgba(16,185,129,0.4);"><div style="font-size:10px; color:#a7f3d0;">{tp_lbl}</div><div style="font-size:14px; font-weight:800; color:#10b981;">{r_m["tp_price"]}</div></div>'
        f'<div style="background:rgba(239,68,68,0.15); padding:6px; border-radius:6px; border:1px solid rgba(239,68,68,0.4);"><div style="font-size:10px; color:#fca5a5;">{sl_lbl}</div><div style="font-size:14px; font-weight:800; color:#ef4444;">{r_m["sl_price"]}</div></div>'
        f'<div style="background:rgba(56,189,248,0.15); padding:6px; border-radius:6px; border:1px solid rgba(56,189,248,0.4);"><div style="font-size:10px; color:#bae6fd;">⏱️ 想定保有期間</div><div style="font-size:12.5px; font-weight:800; color:#38bdf8;">{r_m["strat"]["trade_duration"]}</div></div>'
        f'</div><div style="font-size:12px; line-height:1.7; color:#e2e8f0;"><b>⚡ プロ執行アクション詳細プラン ({r_m["strat"]["style_name"]}専科 / {r_m["strat"].get("side","LONG")} / {html.escape(r_m.get("exec_grade",""))}):</b><br>{r_m["strat"]["step_plan"]}</div>'
        f'</div><div class="beginner-action-box" style="margin-top:10px;">{r_m["strat"]["beginner_html"]}{forecast_svg_html}</div>{forward_table_html}'
    )

AI_COUNCIL_CACHE_TTL_SEC = 7200.0
AI_COUNCIL_CACHE_MAX = 40

def _build_council_persist_key(r_m: dict, st_style: str) -> str:
    fc = str(r_m.get("full_code") or r_m.get("code") or "").strip().upper()
    day_s = now_jst().strftime("%Y-%m-%d")
    dd_tag = "dd1" if r_m.get("has_dd_intel") else "dd0"
    return f"{fc}__{st_style}__{day_s}__{dd_tag}"

def _read_persisted_ai_council(p_key: str):
    now_ts = time.time()
    try:
        db_c = db_get("ai_council_cache_v1", {})
        if isinstance(db_c, dict) and p_key in db_c:
            ent = db_c[p_key]
            if isinstance(ent, dict) and (now_ts - float(ent.get("ts", 0.0))) <= AI_COUNCIL_CACHE_TTL_SEC:
                turns = ent.get("turns")
                if isinstance(turns, list) and len(turns) > 0:
                    return turns, str(ent.get("engine_status") or "🔵 Gemini AI生成クオンツ監査合議（キャッシュ済）")
    except Exception:
        pass
    return None, ""

def _write_persisted_ai_council(p_key: str, turns: list, engine_status: str):
    if not turns:
        return
    now_ts = time.time()
    try:
        db_c = db_get("ai_council_cache_v1", {}, deepcopy_result=True)
        if not isinstance(db_c, dict):
            db_c = {}
        valid_c = {
            k: v for k, v in db_c.items()
            if isinstance(v, dict) and (now_ts - float(v.get("ts", 0.0))) <= AI_COUNCIL_CACHE_TTL_SEC and isinstance(v.get("turns"), list)
        }
        valid_c[p_key] = {"turns": turns, "engine_status": engine_status, "ts": now_ts}
        if len(valid_c) > AI_COUNCIL_CACHE_MAX:
            sorted_ks = sorted(valid_c.keys(), key=lambda x: float(valid_c[x].get("ts", 0.0)), reverse=True)[:AI_COUNCIL_CACHE_MAX]
            valid_c = {k: valid_c[k] for k in sorted_ks}
        db_set("ai_council_cache_v1", valid_c)
    except Exception:
        pass

def generate_humanlike_2ch_debate(r: dict, uq: str = "", hist: list = None, force_rule_only: bool = False) -> tuple:
    r_m = _merge_dd_intel_into_lab_item(r)
    uq = (uq or "").strip(); st_style = r_m.get("strat", {}).get("style_name", "デイトレード")
    rl = DEFAULT_AGENTS
    ig, tc, sn, ae, nx = rl["IGNIS"], rl["TECHNOS"], rl["SENTINEL"], rl["AEGIS"], rl["NEXUS"]
    m10 = r_m.get("macro_10y", {}); d2y = r_m.get("daily_2y", {})
    fc_u = str(r_m.get("full_code", "")).strip().upper()
    intel_entry = load_shared_ticker_intel().get(fc_u, {}) if fc_u else {}
    dd_res_shared = intel_entry.get("dd_result") if isinstance(intel_entry, dict) else None
    dd_summary_txt = _format_dd_shared_summary(dd_res_shared)

    is_initial_run = (not uq) and (not hist)
    persist_k = _build_council_persist_key(r_m, st_style)
    if is_initial_run:
        cached_turns, cached_eng = _read_persisted_ai_council(persist_k)
        if cached_turns:
            return cached_turns, cached_eng

    h_lines = [f"ユーザー: {ht.get('text', '')}" if ht.get('is_user') else f"{re.sub(r'^[^\w]+', '', ht.get('speaker', '')).strip()}: {ht.get('text', '')}" for ht in (hist or [])[-6:] if "round" not in ht]
    h_str = "\n".join(h_lines) if h_lines else "（新規スレッド）"
    is_stk = any(kw in uq for kw in ["株", "決算", "買い", "売り", "チャート", "PTS", "利確", "損切", "寄り", "板", "気配", "PER", "目標", "相場", "信用", "空売り", "ロット", "配当"]) or (r_m['name'] in uq) if uq else True
    web_hits = (search_single_query(uq, 3, False) if not is_stk and len(uq) >= 2 else search_web_knowledge_parallel(f"{r_m['name']} {uq}", f"{r_m['code']} 株価")) if uq else search_web_knowledge_parallel(f"{r_m['name']} 株価 最新 ニュース", f"{r_m['name']} {r_m.get('genre', '')}")
    web_str = "\n".join([f"・{h}" for h in web_hits]) if web_hits else f"・{r_m['name']}は直近{r_m.get('genre', '')}分野で需給思惑が継続中。"

    dd_prompt_block = ""
    if r_m.get("has_dd_intel"):
        dd_i = r_m.get("dd_intel", {})
        s3 = dd_i.get("short_3way", {})
        dd_prompt_block = (
            f"\n[DEEP DIVE統合] 同期:{r_m.get('dd_sync_label','')} / 統合期待度:{r_m.get('fusion_expect_pct')}% (DD:{dd_i.get('fusion_score')}%) / "
            f"始値:{dd_i.get('est_open_px')} 押目:{dd_i.get('dip_time')}({dd_i.get('dip_px')}) 高値:{dd_i.get('peak_time')}({dd_i.get('peak_px')}) 大引け:{dd_i.get('est_close_px')}({dd_i.get('est_close_chg'):+.2f}%) / "
            f"30分3分岐:▲{s3.get('p_up',33)}%/▶{s3.get('p_flat',34)}%/▼{s3.get('p_down',33)}% CVD:{dd_i.get('cvd_label','-')} レジーム:{dd_i.get('expansion_label','通常')}"
        )

    has_api_key = bool(load_gemini_cfg().get("api_key"))
    llm_turns = []
    if force_rule_only:
        engine_status = "🔋 API節約モード待機中（統計ルール推論表示中・ボタンを押すとGemini AI合議を生成）"
    elif not has_api_key:
        engine_status = "⚙️ 統計ルールベース自動推論（API未接続時・週足10Y×日足2Y×5分足60D＋DD統合出力）"
    else:
        ft = r_m.get("forward_test", {}); v_days = int(ft.get("verified_span_days", len(ft.get("history_rows", []))))
        sys_p = f"""クオンツ監査委員会の5名（IGNIS / TECHNOS / SENTINEL / AEGIS / NEXUS）として対象銘柄の事業テーマ・ニュース・3階層MTF・検証成績・DD軌道に基づき論理的かつ簡潔に合議せよ（オウム返し・定型文厳禁）。
[履歴]\n{h_str}\n[ニュース]\n{web_str}{dd_prompt_block}
[銘柄] {r_m['code']} {r_m['name']} ({r_m.get('combat_tier','')} / {r_m.get('exec_grade','')}) / テーマ:{r_m.get('theme','')}
現在値:{r_m['price']} ({r_m.get('diff',0):+.2f}% / 日次RSα:{r_m.get('rs_alpha',0):+.2f}% / 30分RS:{r_m.get('intraday_rs_30m',0):+.2f}%) / VWAP:{r_m['vwap_price']} / TP:{r_m['tp_price']} / SL:{r_m['sl_price']} / 戦術:{r_m['strat']['algo_name']} ({r_m['strat'].get('side','LONG')})
10Y:{m10.get('regime_10y_label','')} (スコア{m10.get('long_10y_score',50)} / CAGR:{m10.get('cagr_10y',0):+.1f}% / POC:{m10.get('poc_10y_str','-')})
1D:{d2y.get('regime_1d_label','')} (スコア{d2y.get('daily_trend_score',50)} / {d2y.get('ma_align_label','')} / 出来高:{d2y.get('vp_struct_label','')} / MA25:{d2y.get('ma25_str','-')} / ATR14:{d2y.get('daily_atr14_str','-')})
5m({v_days}D検証): RSI={r_m.get('rsi',50)}% RVOL={r_m.get('rvol',1.0)}x 勝率:{ft.get('actual_win_rate',0):.1f}%({ft.get('win_count',0)}勝{ft.get('lose_count',0)}敗) PF={ft.get('profit_factor',0):.2f} SQN={ft.get('sqn',0):.2f} 平均R={ft.get('avg_r',0):+.2f}R 最大DD={ft.get('max_dd_pct',0):.1f}% 純損益:{ft.get('total_profit_yen',0):+,.0f}円
JSON配列のみ出力（5名）：[{{"speaker":"アイコン 名前","role_label":"専門スタンス","tone":"agree|doubt|rage|normal","text":"内容"}}]"""
        r_name = r_m["name"]
        user_msg = f"入力:『{uq if uq else f'{r_name}のLAB上位足分析とDEEP DIVE 5分足軌道・CVD・3分岐を統合した最終売買監査合議'}』"
        tok_limit = 2048 if is_initial_run else 1536
        raw_txt, used_mod = call_real_llm_api(sys_p, user_msg, expect_json=True, max_tokens=tok_limit)
        llm_turns = _parse_llm_json_turns(raw_txt)
        engine_status = f"🔵 Gemini AI生成クオンツ監査合議（稼働モデル: {GEMINI_MODEL_DISPLAY_NAMES.get(used_mod, used_mod)}）" if llm_turns else "⚙️ 統計ルールベース自動推論（API未接続/応答フォールバック時）"

    turns = []
    if not hist:
        header_tag = "🔥 Gemini AI クオンツ監査合議" if llm_turns else ("🔋 API節約モード（統計ルール推論）" if force_rule_only else "⚙️ 統計ルールベース自動推論（API未接続時）")
        turns.append({"round": f"{header_tag} 【{r_m['code']}】{r_m['name']} ｜ {st_style} 3階層MTF＋DD統合監査"})
    turns.extend(llm_turns if llm_turns else _build_natural_fallback_dialogue(uq, r_m, st_style, web_hits, ig, tc, sn, nx, ae, dd_summary=dd_summary_txt))
    turns = sanitize_and_verify_dialogue(turns, r_m, uq=uq)
    if is_initial_run and llm_turns:
        _write_persisted_ai_council(persist_k, turns, engine_status)
    news_pool = get_cached_impact_news()
    rel_news_for_sync = [n for n in news_pool if fc_u in (n.get("detail", {}).get("extracted_codes") or n.get("extracted_codes") or [])]
    sync_lab_intel_to_shared(r_m, council_turns=turns, rel_news_list=rel_news_for_sync, persist=True)
    return turns, engine_status

def run_gemini_council(r: dict, m5=None, seed: int = 0, uq: str = "", hist: list = None, force_rule_only: bool = False) -> dict:
    turns, engine_status = generate_humanlike_2ch_debate(r, uq, hist, force_rule_only=force_rule_only)
    return {"final_score": r["ai_score"], "dialogue": turns, "verdict_html": build_instant_verdict_html(r), "engine_status": engine_status}

def _fmt_turn(t: dict, idx: int = 0) -> str:
    if "round" in t: return f'<div class="round-divider">{html.escape(t["round"])}</div>'
    if t.get("is_user"):
        d_id = f' id="{html.escape(t.get("dom_id", ""))}"' if t.get("dom_id") else ""
        return f'<div class="chat-bubble-user"{d_id}><div style="font-weight:800;color:#38bdf8;font-size:11.5px;margin-bottom:3px;">🗣️ あなたの質問・投下レス:</div><div style="color:#ffffff;font-size:12.5px;font-weight:600;">{html.escape(t["text"])}</div></div>'
    b_cls = {"doubt": "chat-bubble-doubt", "rage": "chat-bubble-rage", "agree": "chat-bubble-agree"}.get(t.get("tone", "normal"), "chat-bubble-ai")
    role_lbl = t.get("role_label") or {"agree": "強気・追随スタンス", "doubt": "慎重・リスク警戒", "rage": "過熱・空売り警鐘スタンス"}.get(t.get("tone", "normal"), "多角分析スタンス")
    return f'<div class="{b_cls}"><div style="font-weight:700;color:#38bdf8;font-size:11px;margin-bottom:2px;">{html.escape(t["speaker"])} <span style="color:#94a3b8;font-size:10px;">[{html.escape(role_lbl)}]</span></div><div>{html.escape(t["text"])}</div></div>'

def _app_rerun():
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()

def _set_news_detail_state(news_obj: dict):
    cur_foc = st.session_state.get("focused_stock_item")
    if isinstance(cur_foc, dict) and cur_foc:
        st.session_state["prev_focused_stock_item"] = cur_foc
    st.session_state["selected_news_item"] = news_obj
    st.session_state["navigation_page"] = "NEWS_DETAIL"
    st.session_state["focused_stock_item"] = None
    st.session_state["custom_search_code"] = ""
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _navigate_to_news_detail(news_obj: dict):
    _set_news_detail_state(news_obj)
    _app_rerun()

def _cb_open_news_list():
    st.session_state["navigation_page"] = "NEWS_LIST"
    st.session_state["focused_stock_item"] = None
    st.session_state["custom_search_code"] = ""
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _cb_focus_stock(r_obj: dict):
    st.session_state["focused_stock_item"] = r_obj
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _cb_unfocus_stock():
    st.session_state["focused_stock_item"] = None
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _cb_toggle_watchlist(r_obj: dict):
    code_k = r_obj["code"]
    wl = st.session_state["watchlist"]
    if code_k in wl:
        del wl[code_k]
        st.toast(f"🗑️ 『{r_obj['name']}』を監視リストから解除しました")
    else:
        wl[code_k] = r_obj
        st.toast(f"⭐ 『{r_obj['name']}』を監視リストに追加しました")
    cu = st.session_state.get("authenticated_user", "")
    if cu:
        save_watchlist(cu, wl)

def _cb_open_deep_dive_card(r_obj: dict, rel_news_list: list):
    st_info = r_obj.get("strat", {})
    st.session_state["dd_target_code"] = r_obj["full_code"]
    st.session_state["dd_target_style"] = st_info.get("style_name", "デイトレード")
    st.session_state["dd_code_in"] = r_obj["full_code"]
    st.session_state["dd_style_in"] = st_info.get("style_name", "デイトレード")
    try:
        st.query_params["page"] = "dd"
        st.query_params["code"] = r_obj["full_code"]
        st.query_params["style"] = st_info.get("style_name", "デイトレード")
    except Exception:
        pass
    st_name_cur = st_info.get("style_name", "default")
    matched_council = []
    for c_key_cand, c_val_cand in st.session_state.get("council_threads", {}).items():
        if r_obj["code"] in str(c_key_cand) and st_name_cur in str(c_key_cand) and isinstance(c_val_cand, list):
            matched_council = c_val_cand
            break
    synced_entry = sync_lab_intel_to_shared(r_obj, council_turns=matched_council if matched_council else None, rel_news_list=rel_news_list, persist=False)
    if isinstance(synced_entry, dict) and synced_entry:
        storage_kv.submit_async_task(save_single_ticker_intel, r_obj["full_code"], copy.deepcopy(synced_entry))
    st.session_state["dd_lab_ctx"] = {
        "full_code": r_obj["full_code"],
        "side": st_info.get("side", "LONG"),
        "expect_pct": float(r_obj.get("expect_pct", 50.0)),
        "exec_grade": str(r_obj.get("exec_grade", "")),
        "tp": float(r_obj.get("raw_tp", 0.0)),
        "sl": float(r_obj.get("raw_sl", 0.0)),
        "vwap": float(r_obj.get("raw_vwap", 0.0)),
        "pts_gap_pct": float(r_obj.get("pts_gap_pct", 0.0)),
        "daily_atr14": float((r_obj.get("daily_2y") or {}).get("daily_atr14", 0.0)),
        "lab_full": r_obj,
        "lab_council": synced_entry.get("lab_council", []),
        "lab_related_news": synced_entry.get("lab_related_news", rel_news_list),
        "lab_updated_at": synced_entry.get("lab_updated_at", ""),
        "dd_result": synced_entry.get("dd_result"),
        "dd_updated_at": synced_entry.get("dd_updated_at", ""),
    }
    st.session_state["focused_stock_item"] = None
    st.session_state["active_debates"] = {}
    st.session_state["navigation_page"] = "DEEP_DIVE"
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _cb_add_trade_journal(r_obj: dict):
    cu_j = st.session_state.get("authenticated_user", "")
    if not cu_j:
        return
    st_info = r_obj.get("strat", {})
    lot = r_obj.get("lot_info", {})
    if int(lot.get("shares", 0)) <= 0:
        st.toast("⚠️ 推奨0株（発注不可または資金不足）のため日誌登録を見送りました")
        return
    j_list = load_trade_journal(cu_j)
    is_jp_j = ".T" in str(r_obj.get("full_code", ""))
    j_entry = {
        "id": hashlib.md5(f"{r_obj['full_code']}_{time.time_ns()}".encode()).hexdigest()[:10],
        "created_at": now_jst().strftime("%Y-%m-%d %H:%M"),
        "full_code": r_obj["full_code"],
        "code": r_obj["code"],
        "name": r_obj["name"],
        "genre": r_obj["genre"],
        "style": st_info.get("style_name", "デイトレード"),
        "side": st_info.get("side", "LONG"),
        "currency": "JPY" if is_jp_j else "USD",
        "tactic_type": st_info.get("tactic_type", "Type-E"),
        "exec_grade": str(r_obj.get("exec_grade", "")),
        "entry_price": float(r_obj.get("raw_close", 0.0)),
        "tp_price": float(r_obj.get("raw_tp", 0.0)),
        "sl_price": float(r_obj.get("raw_sl", 0.0)),
        "vwap_price": float(r_obj.get("raw_vwap", 0.0)),
        "shares": int(lot.get("shares", 100)),
        "status": "OPEN",
        "exit_price": None,
        "closed_at": None,
        "pnl_yen": 0.0,
        "pnl_amount": 0.0,
        "pnl_pct": 0.0,
        "ai_feedback": ""
    }
    j_list.insert(0, j_entry)
    save_trade_journal(cu_j, j_list)
    st.toast(f"✅ 『{r_obj['name']}』をトレード日誌に記録しました")

def _render_council_sec_impl(r, uk, auto_open=False):
    if st.session_state.get("navigation_page") != "TOP":
        return
    is_open = auto_open or st.session_state["active_debates"].get(uk, False)
    if not is_open: return

    side_title = "空売り(SHORT)" if r.get("strat", {}).get("side") == "SHORT" else "順張り買い(LONG)"
    st.markdown(f'<div class="consensus-banner"><div style="font-weight:800;color:#fde047;font-size:13px;margin-bottom:6px;">🏛️ 最終結論 ＆ プロ推奨{side_title}アクションプラン（{r["strat"]["style_name"]}専科）</div>{build_instant_verdict_html(r)}</div>', unsafe_allow_html=True)
    _render_leakfree_trade_replay_ui(r)
    ck = f"{uk}_{r.get('strat', {}).get('style_name', 'default')}"
    saver_on = bool(st.session_state.get("chk_api_saver_mode", True))
    has_gemini_connected = bool(load_gemini_cfg().get("api_key"))

    if ck not in st.session_state["council_threads"]:
        if saver_on and has_gemini_connected:
            deb = run_gemini_council(r, None, 0, "", hist=[], force_rule_only=True)
            st.session_state["council_threads"][ck], st.session_state["council_meta"][ck] = deb["dialogue"], deb
        else:
            with st.spinner("🔵 5名のクオンツ監査官がリアルタイム合議を生成中..."):
                deb = run_gemini_council(r, None, 0, "", hist=[], force_rule_only=False)
                st.session_state["council_threads"][ck], st.session_state["council_meta"][ck] = deb["dialogue"], deb

    meta, turns = st.session_state["council_meta"][ck], st.session_state["council_threads"][ck]
    eng_st = meta.get("engine_status", "⚙️ 統計ルールベース自動推論（API未接続時）")
    pill_style = "" if "Gemini AI生成" in eng_st else ' style="background:rgba(245,158,11,0.14);border-color:rgba(245,158,11,0.45);color:#fde047;"'
    st.markdown(f'<div class="ai-council-box" id="box_{uk}"><div class="ai-engine-status-pill"{pill_style}>{html.escape(eng_st)}</div><div class="council-scroll-window" id="scroll_window_{uk}">{"".join(_fmt_turn(t, i) for i, t in enumerate(turns))}</div></div>', unsafe_allow_html=True)

    tid = st.session_state.get("scroll_target_id")
    if tid:
        components.html(f"""<script>setTimeout(function(){{try{{if(window.parent.document.hidden)return;const el=window.parent.document.getElementById({json.dumps(str(tid))});if(el){{const win=el.closest('.council-scroll-window');if(win){{win.scrollTo({{top:Math.max(0,el.offsetTop-4),behavior:'smooth'}});}}(el.closest('.ai-council-box')||el).scrollIntoView({{behavior:'smooth',block:'center'}});}}}}catch(e){{}}}},120);</script>""", height=0)
        st.session_state["scroll_target_id"] = ""

    if has_gemini_connected and "Gemini AI生成" not in eng_st:
        if st.button("🧠 Gemini AIで精密合議を生成する（API 1回消費）", key=f"btn_gen_ai_council_{ck}", use_container_width=True, type="primary"):
            with st.spinner("🔵 5名のクオンツ監査官がGemini AIで精密合議を生成中..."):
                deb_ai = run_gemini_council(r, None, 0, "", hist=[], force_rule_only=False)
                st.session_state["council_threads"][ck], st.session_state["council_meta"][ck] = deb_ai["dialogue"], deb_ai
            st.rerun()

    if not has_gemini_connected:
        st.caption("※個別質問への対話応答には管理者設定でGemini APIキーの接続が必要です（現在は統計ルール自動推論モード）")
    with st.form(f"form_q_{uk}", clear_on_submit=True):
        jc1, jc2 = st.columns([3.2, 1])
        uop = jc1.text_input("質問・発言", placeholder=f"『{r['name']}』への質問・相談・追加の視点リクエスト" if has_gemini_connected else "Gemini APIキー接続後に個別質問が利用可能です", label_visibility="collapsed", disabled=not has_gemini_connected)
        if jc2.form_submit_button("💬 質問投下", use_container_width=True, disabled=not has_gemini_connected) and has_gemini_connected and uop.strip():
            ut, nid = uop.strip(), f"user_q_anchor_{uk}_{int(time.time()*1000)}"
            cur_t = list(st.session_state["council_threads"][ck])
            st.session_state["council_threads"][ck].append({"is_user": True, "text": ut, "dom_id": nid})
            with st.spinner("🔵 5名のクオンツ監査官が追加合議を生成中..."):
                deb_u = run_gemini_council(r, None, 0, uq=ut, hist=cur_t, force_rule_only=False)
            for nt in deb_u["dialogue"]: st.session_state["council_threads"][ck].append(nt)
            st.session_state["council_meta"][ck] = deb_u; st.session_state["scroll_target_id"] = nid; st.rerun()

    if auto_open and not st.session_state.get("custom_search_code"):
        st.markdown("<br>", unsafe_allow_html=True)
        st.button("⬅️ 一覧に戻る (他の銘柄を見る)", key=f"btn_back_bottom_{uk}", use_container_width=True, type="primary", on_click=_cb_unfocus_stock)

if hasattr(st, "fragment"):
    render_council_sec = st.fragment(_render_council_sec_impl)
else:
    render_council_sec = _render_council_sec_impl

def render_card(r, is_custom=False, rank=None, kp="card", is_focused=False, extra_origin_badge: str = "", intraday_df: pd.DataFrame = None, shared_intel_map: dict = None, news_by_code_map: dict = None):
    intel_hub = shared_intel_map if isinstance(shared_intel_map, dict) else load_shared_ticker_intel()
    r_m = r if ("has_dd_intel" in r and shared_intel_map is None) else _merge_dd_intel_into_lab_item(r, intel_map_override=intel_hub)
    has_dd = bool(r_m.get("has_dd_intel"))
    dd_i = r_m.get("dd_intel", {})
    fc_card = str(r_m.get("full_code", "")).strip().upper()
    if isinstance(news_by_code_map, dict):
        rel_news_list = news_by_code_map.get(fc_card, [])
    else:
        rel_news_list = [n for n in get_cached_impact_news() if fc_card in (n.get("detail", {}).get("extracted_codes") or n.get("extracted_codes") or [])]
    rel_news = rel_news_list[0] if rel_news_list else None
    is_jp = ".T" in fc_card

    dc, ds = ("#10b981" if r_m["diff"] >= 0 else "#ef4444"), ("+" if r_m["diff"] > 0 else "")
    lot, st_info = r_m["lot_info"], r_m["strat"]
    is_short_card = (st_info.get("side") == "SHORT")

    rk_h = f'<span class="pill-badge" style="background:#f59e0b;color:#0f172a;border:none;font-weight:900;">#{rank}</span>' if rank else ""
    side_badge = '<span class="pill-badge" style="background:rgba(225,29,72,0.25);border-color:#fb7185;color:#fecdd3;font-weight:900;">SHORT</span>' if is_short_card else '<span class="pill-badge" style="background:rgba(16,185,129,0.2);border-color:#34d399;color:#a7f3d0;font-weight:900;">LONG</span>'
    exec_grade = str(r_m.get("exec_grade", "🔵 Grade-B: 標準執行（基準厳守）"))
    exec_score = int(r_m.get("exec_score", 3))
    exec_badge_style = "background:rgba(16,185,129,0.22);border-color:#10b981;color:#6ee7b7;font-weight:900;" if exec_score >= 4 else ("background:rgba(56,189,248,0.20);border-color:#38bdf8;color:#7dd3fc;font-weight:800;" if exec_score == 3 else "background:rgba(245,158,11,0.22);border-color:#f59e0b;color:#fde047;font-weight:800;")
    exec_badge_html = f'<span class="pill-badge" style="{exec_badge_style}">{html.escape(exec_grade.split("（")[0].split(": ")[0])}</span>'
    dd_badge_html = '<span class="pill-badge" style="background:rgba(249,115,22,0.25);border-color:#f97316;color:#fdba74;font-weight:900;">🔥 DD統合済</span>' if has_dd else ""
    if r_m.get("moomoo_kline_active"):
        mm_badge_html = '<span class="pill-badge" style="background:rgba(245,158,11,0.22);border-color:#f59e0b;color:#fde047;font-weight:900;">🐂 moomoo K線RT</span>'
    elif r_m.get("moomoo_cap_active"):
        mm_badge_html = '<span class="pill-badge" style="background:rgba(245,158,11,0.22);border-color:#f59e0b;color:#fde047;font-weight:900;">🐂 moomoo 需給</span>'
    elif r_m.get("moomoo_snap_active"):
        mm_badge_html = '<span class="pill-badge" style="background:rgba(245,158,11,0.22);border-color:#f59e0b;color:#fde047;font-weight:900;">🐂 moomoo Snap</span>'
    elif r_m.get("moomoo_active"):
        mm_badge_html = '<span class="pill-badge" style="background:rgba(245,158,11,0.22);border-color:#f59e0b;color:#fde047;font-weight:900;">🐂 moomoo 連携</span>'
    else:
        mm_badge_html = ""
    orig_src_txt = str(r_m.get("origin_source", "")).strip()
    new_badge = f'<span class="pill-badge" style="background:rgba(16,185,129,0.2);border-color:#10b981;color:#6ee7b7;font-weight:800;">🆕 {html.escape(orig_src_txt) if orig_src_txt else "NEW"}</span>' if r_m.get("is_new_challenger") else ""

    news_cat_adj = float(r_m.get("news_catalyst_adj", 0.0) or 0.0)
    news_cat_badge = ""
    if news_cat_adj > 0.0:
        news_cat_badge = f'<span class="pill-badge" style="background:rgba(16,185,129,0.24);border-color:#34d399;color:#fde047;font-weight:900;">⚡速報反応 +{news_cat_adj:.1f}pt</span>'
    elif news_cat_adj < 0.0:
        if not is_short_card:
            news_cat_badge = f'<span class="pill-badge" style="background:rgba(220,38,38,0.38);border-color:#f87171;color:#ffffff;font-weight:900;">🚨悪材料注意 {news_cat_adj:.1f}pt</span>'
        else:
            news_cat_badge = f'<span class="pill-badge" style="background:rgba(239,68,68,0.26);border-color:#ef4444;color:#fca5a5;font-weight:900;">⚠️悪材料反応 {news_cat_adj:.1f}pt</span>'

    warn_badges = ""
    earnings_days = r_m.get("earnings_days_left")
    if earnings_days is not None and 0 <= int(earnings_days) <= 3:
        warn_badges += f'<span class="pill-badge" style="background:rgba(239,68,68,0.25);border-color:#ef4444;color:#fca5a5;font-weight:900;">⚠️決算{int(earnings_days)}日</span>'
    if bool(r_m.get("vwap_over_2sigma", False)) and not is_short_card:
        warn_badges += '<span class="pill-badge" style="background:rgba(244,63,94,0.25);border-color:#fb7185;color:#fecdd3;font-weight:900;">⚠️+2σ過熱</span>'
    if bool(r_m.get("limit_up_tight", False)) and not is_short_card:
        warn_badges += '<span class="pill-badge" style="background:rgba(245,158,11,0.28);border-color:#f59e0b;color:#fde047;font-weight:900;">⚠️S高接近</span>'

    disp_expect = float(r_m["fusion_expect_pct"] if has_dd else r_m["expect_pct"])
    if has_dd:
        expect_lbl_top = "FUSION EXPECT" if (dd_i.get("dd_dir_score") is not None and dd_i.get("has_lab_fusion")) else "FUSION(DD単体混合)"
    else:
        expect_lbl_top = "LAB EXPECT"
    sync_col = "#94a3b8" if r_m.get("dd_sync_ok") is None else ("#6ee7b7" if r_m.get("dd_sync_ok") else "#fde047")
    sync_sub_html = f'<div style="font-size:9.5px;font-weight:800;color:{sync_col};margin-top:2px;">{html.escape(r_m.get("dd_sync_label",""))}</div>' if has_dd else ""

    exp_bar_w = int(np.clip(round(disp_expect), 5, 100))
    exp_bar_grad = "linear-gradient(90deg,#f43f5e,#fb7185,#fde047)" if is_short_card else ("linear-gradient(90deg,#38bdf8,#f97316,#fde047)" if has_dd else "linear-gradient(90deg,#0284c7,#10b981,#fde047)")
    expect_bar_html = f'<div class="card-expect-bar-bg"><div class="card-expect-bar-fill" style="width:{exp_bar_w}%;background:{exp_bar_grad};"></div></div>'

    m10 = r_m.get("macro_10y", {}); d2y = r_m.get("daily_2y", {})
    s10_v = int(m10.get("long_10y_score", 50))
    s1d_v = int(d2y.get("daily_trend_score", 50))
    rvol_v = float(r_m.get("rvol", 1.0))
    rs30_v = float(r_m.get("intraday_rs_30m", 0.0))
    rsi_v = float(r_m.get("rsi", 50.0))
    mtf_strip_html = (
        f'<div class="card-mtf-strip">'
        f'<span>10Y:<b style="color:#c084fc;">{s10_v}pt</b></span>'
        f'<span>1D:<b style="color:#38bdf8;">{s1d_v}pt</b></span>'
        f'<span>RVOL:<b style="color:{"#fde047" if rvol_v>=1.2 else "#e2e8f0"};">{rvol_v:.2f}x</b></span>'
        f'<span>30mRS:<b style="color:{"#34d399" if rs30_v>=0 else "#fb7185"};">{rs30_v:+.2f}%</b></span>'
        f'<span>RSI:<b style="color:#e2e8f0;">{rsi_v:.0f}%</b></span>'
        f'</div>'
    )

    cv = float(r_m.get("raw_close", 0.0))
    vwap_v = float(r_m.get("raw_vwap", cv))
    tp_v = float(r_m.get("raw_tp", cv))
    sl_v = float(r_m.get("raw_sl", cv))
    if has_dd:
        ent_px_val = round_to_tse_tick(float(dd_i.get("fusion_entry_px") or (dd_i.get("peak_px") if is_short_card else dd_i.get("dip_px")) or cv), fc_card, "nearest")
        ent_tm_hint = f" ({dd_i.get('peak_time','-')})" if is_short_card else f" ({dd_i.get('dip_time','-')})"
        ent_disp = f"{fmt_px(ent_px_val, is_jp, fc_card)}{ent_tm_hint}"
        half_r_val = float(dd_i.get("fusion_half_r_px") or ((ent_px_val - abs(sl_v - ent_px_val) * 1.3) if is_short_card else (ent_px_val + abs(ent_px_val - sl_v) * 1.3)))
    else:
        ent_px_val = round_to_tse_tick(max(cv, vwap_v) if is_short_card else (min(cv, vwap_v) if vwap_v > 0 else cv), fc_card, "nearest")
        ent_disp = f"{fmt_px(ent_px_val, is_jp, fc_card)} 付近"
        half_r_val = (ent_px_val - abs(sl_v - ent_px_val) * 1.3) if is_short_card else (ent_px_val + abs(ent_px_val - sl_v) * 1.3)

    if bool(st.session_state.get("_daily_loss_lock_active", False)):
        ent_disp = "🚫 本日DD上限到達・新規停止"

    if is_short_card:
        rng_lo, rng_hi = min(tp_v, sl_v, cv, half_r_val), max(tp_v, sl_v, cv, half_r_val)
        span_rr = max(rng_hi - rng_lo, 1e-4)
        pos_tp = int(np.clip(round(((rng_hi - tp_v) / span_rr) * 100.0), 4, 96))
        pos_1r = int(np.clip(round(((rng_hi - half_r_val) / span_rr) * 100.0), 4, 96))
        pos_cv = int(np.clip(round(((rng_hi - cv) / span_rr) * 100.0), 4, 96))
        pos_sl = int(np.clip(round(((rng_hi - sl_v) / span_rr) * 100.0), 4, 96))
    else:
        rng_lo, rng_hi = min(sl_v, tp_v, cv, half_r_val), max(sl_v, tp_v, cv, half_r_val)
        span_rr = max(rng_hi - rng_lo, 1e-4)
        pos_sl = int(np.clip(round(((sl_v - rng_lo) / span_rr) * 100.0), 4, 96))
        pos_cv = int(np.clip(round(((cv - rng_lo) / span_rr) * 100.0), 4, 96))
        pos_1r = int(np.clip(round(((half_r_val - rng_lo) / span_rr) * 100.0), 4, 96))
        pos_tp = int(np.clip(round(((tp_v - rng_lo) / span_rr) * 100.0), 4, 96))

    rr_track_html = (
        f'<div class="card-rr-track-wrap">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;color:#94a3b8;">'
        f'<span style="color:#fca5a5;">SL {r_m["sl_price"]}</span>'
        f'<span style="color:#38bdf8;">現在 {r_m["price"]}</span>'
        f'<span style="color:#fde047;">+1.3R {fmt_px(half_r_val, is_jp, fc_card)}</span>'
        f'<span style="color:#6ee7b7;">TP {r_m["tp_price"]}</span>'
        f'</div>'
        f'<div class="card-rr-bar">'
        f'<span class="card-rr-pin" style="left:{pos_sl}%;background:#ef4444;" title="SL"></span>'
        f'<span class="card-rr-pin" style="left:{pos_cv}%;background:#38bdf8;width:4px;" title="現在値"></span>'
        f'<span class="card-rr-pin" style="left:{pos_1r}%;background:#fde047;" title="+1.3R"></span>'
        f'<span class="card-rr-pin" style="left:{pos_tp}%;background:#10b981;" title="TP"></span>'
        f'</div></div>'
    )

    tp_sign_c = "+" if r_m["tp_pct"] > 0 else ""; sl_sign_c = "+" if r_m["sl_pct"] > 0 else ""
    odd_lot_tag = " (S株)" if lot.get("is_odd_lot") else ""

    ft = r_m.get("forward_test", {})
    ft_total_days = int(ft.get("total_days", 0))
    sample_warn = "（N&lt;10・参考値）" if ft_total_days < 10 else ""
    w_cnt, l_cnt = int(ft.get("win_count", 0)), int(ft.get("lose_count", 0))
    pf_val = float(ft.get("profit_factor", 0.0)); pf_str = f"{pf_val:.2f}" if pf_val < 99.0 else "∞"
    sqn_val = float(ft.get("sqn", 0.0))
    sh_cnt_card = int(lot.get("shares", 0))
    tot_p = float(ft.get("total_profit_native", ft.get("total_profit_yen", 0.0)))
    tot_p_str = "参考%" if sh_cnt_card <= 0 else (f"{'+' if tot_p >= 0 else ''}{tot_p:,.0f}円" if is_jp else f"{'+' if tot_p >= 0 else ''}${tot_p:,.2f}")
    tot_p_col = "#94a3b8" if sh_cnt_card <= 0 else ("#10b981" if tot_p >= 0 else "#ef4444")

    nt_bd_d = ft.get("notrade_breakdown") if isinstance(ft.get("notrade_breakdown"), dict) else {}
    nt_bd_drawer_html = f'<b>■ 見送り内訳:</b> {html.escape(" / ".join(f"{k}={v}" for k, v in sorted(nt_bd_d.items(), key=lambda x: -int(x[1]))))}<br>' if nt_bd_d else ""
    daily_cvar99_val = r_m.get("daily_cvar99")
    daily_cvar_drawer_txt = f' / 日次CVaR(99%)=<b>{daily_cvar99_val}%</b>' if daily_cvar99_val is not None else ""

    vp_struct_lbl = str(d2y.get("vp_struct_label", "⚖️ 標準出来高分布"))
    rs_30m_v = float(r_m.get("intraday_rs_30m", 0.0))
    pdh_s = fmt_px(float(r_m.get("pdh", 0.0)), is_jp, fc_card) if float(r_m.get("pdh", 0.0)) > 0 else "-"
    pdl_s = fmt_px(float(r_m.get("pdl", 0.0)), is_jp, fc_card) if float(r_m.get("pdl", 0.0)) > 0 else "-"
    vp2_s = fmt_px(float(r_m.get("vwap_p2", 0.0)), is_jp, fc_card) if float(r_m.get("vwap_p2", 0.0)) > 0 else "-"
    ob_s = fmt_px(float(r_m.get("ob_support_px", 0.0)), is_jp, fc_card) if float(r_m.get("ob_support_px", 0.0)) > 0 else "未検出"
    lim_up_s = fmt_px(float(r_m.get("limit_up_px", 0.0)), is_jp, fc_card) if (is_jp and float(r_m.get("limit_up_px", 0.0)) > 0) else "制限なし"
    ev_r_disp = float(r_m.get("ev_r", 0.0))
    cal_exp_disp = float(r_m.get("calibrated_expect_pct", r_m.get("expect_pct", 50.0)))
    news_cat_lbl = str(r_m.get("news_catalyst_label", ""))
    session_reg = get_market_session_regime(is_jp)
    data_span_lbl = str(r_m.get("data_span_label") or "").strip()
    data_span_strip_tag = f" ({html.escape(data_span_lbl)})" if data_span_lbl else ""
    data_span_drawer_html = f'<b>■ 実測取得期間:</b> {html.escape(data_span_lbl)}<br>' if data_span_lbl else ""
    cvar99_val = r_m.get("cvar99", r_m.get("cvar95"))
    cvar_drawer_txt = f' / 5m CVaR(99%)=<b>{cvar99_val}%</b>' if cvar99_val is not None else ""
    dd_drawer_html = ""
    if has_dd:
        s3 = dd_i.get("short_3way", {})
        dd_drawer_html = (
            f'<div style="background:rgba(249,115,22,0.12);border:1px solid rgba(249,115,22,0.4);border-radius:6px;padding:6px 8px;margin-bottom:6px;color:#fed7aa;">'
            f'🔥 <b>DEEP DIVE 5分足連動サマリー ({html.escape(r_m.get("dd_updated_at",""))}):</b> '
            f'想定始値={fmt_px(float(dd_i.get("est_open_px",cv)), is_jp, fc_card)} ｜ 押目={html.escape(dd_i.get("dip_time","-"))}({fmt_px(float(dd_i.get("dip_px",cv)), is_jp, fc_card)}) ｜ 高値={html.escape(dd_i.get("peak_time","-"))}({fmt_px(float(dd_i.get("peak_px",cv)), is_jp, fc_card)}) ｜ 大引け予測={fmt_px(float(dd_i.get("est_close_px",cv)), is_jp, fc_card)} ({float(dd_i.get("est_close_chg",0)):+.2f}%) ｜ 30分3分岐=▲{s3.get("p_up",33)}%/▶{s3.get("p_flat",34)}%/▼{s3.get("p_down",33)}% ｜ CVD={html.escape(dd_i.get("cvd_label","-"))}'
            f'</div>'
        )
    news_drawer_html = f'<div style="background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.35);border-radius:6px;padding:5px 8px;margin-bottom:6px;color:#d1fae5;">📰 <b>速報カタリスト連動:</b> {html.escape(news_cat_lbl)}</div>' if news_cat_lbl else ""
    mm_cap_sum = str(r_m.get("moomoo_cap_summary", "")).strip()
    mm_tr_rate = r_m.get("moomoo_turnover_rate")
    mm_extra_parts = []
    if mm_cap_sum:
        mm_extra_parts.append(mm_cap_sum)
    if mm_tr_rate is not None and float(mm_tr_rate) > 0:
        mm_extra_parts.append(f"回転率 {float(mm_tr_rate):.2f}%")
    mm_drawer_html = f'<b>■ moomooリアルタイム需給:</b> <span style="color:#fde047;">{html.escape(" ｜ ".join(mm_extra_parts))}</span><br>' if mm_extra_parts else ""

    intraday_svg_block = build_intraday_svg_chart(intraday_df, r_m) if (is_focused or is_custom) and intraday_df is not None else ""

    disp_name = html.escape(str(r_m.get("name", r_m["code"])))
    disp_code = html.escape(str(r_m["code"]))
    card_cls = "search-result-card" if is_custom else ("rank-card card-short" if is_short_card else ("rank-card card-dd-fused" if has_dd else "rank-card"))

    kelly_html = f'Kelly(1/4)=<b>{r_m["kelly_pct"]}%</b>' if r_m.get("kelly_valid", False) else 'Kelly=<b>算出不可(検証不足/負エッジ)</b>'

    st.markdown(
        f'<div class="{card_cls}">'
        f'<div class="card-top-meta">'
        f'<div>{rk_h}{side_badge}{exec_badge_html}{dd_badge_html}{mm_badge_html}{news_cat_badge}{extra_origin_badge}{new_badge}{warn_badges}</div>'
        f'<span style="font-size:10px;color:#94a3b8;font-family:\'JetBrains Mono\',monospace;">{html.escape(r_m["genre"])} ｜ {html.escape(st_info["tactic_type"])}</span>'
        f'</div>'
        f'<div class="card-hero-row">'
        f'<div style="min-width:0;flex:1;">'
        f'<div style="font-size:16px;font-weight:800;color:#f8fafc;line-height:1.25;">{disp_name} <span style="font-size:11.5px;color:#38bdf8;font-family:\'JetBrains Mono\',monospace;">[{disp_code}]</span></div>'
        f'<div style="font-size:10.8px;color:#94a3b8;margin-top:1px;">{html.escape(r_m["theme"])}</div>'
        f'<div style="font-size:11.2px;color:#e2e8f0;margin-top:3px;font-family:\'JetBrains Mono\',monospace;">現在値: <b>{r_m["price"]}</b> (<span style="color:{dc};font-weight:800;">{ds}{r_m["diff"]}%</span>) ｜ VWAP: <b>{r_m["vwap_price"]}</b></div>'
        f'{sync_sub_html}'
        f'</div>'
        f'<div class="card-kpi-right">'
        f'<div style="font-size:8.8px;color:#fde047;font-weight:800;letter-spacing:0.5px;">{expect_lbl_top}</div>'
        f'<div><span class="expect-badge">{disp_expect}%</span></div>'
        f'<div style="font-size:9.8px;color:#94a3b8;">テク強度 <span class="prob-badge" style="font-size:11px;">{r_m["total_win_rate"]}pt</span></div>'
        f'</div></div>'
        f'{expect_bar_html}'
        f'{mtf_strip_html}'
        f'{intraday_svg_block}'
        f'<div class="card-action-grid">'
        f'<div class="card-action-cell"><div class="card-action-lbl">① エントリー目安</div><div class="card-action-val" style="color:#38bdf8;">{html.escape(ent_disp)}</div></div>'
        f'<div class="card-action-cell"><div class="card-action-lbl">② 最終利確 TP</div><div class="card-action-val" style="color:#10b981;">{r_m["tp_price"]} ({tp_sign_c}{r_m["tp_pct"]}%)</div></div>'
        f'<div class="card-action-cell"><div class="card-action-lbl">③ 厳格逆指値 SL</div><div class="card-action-val" style="color:#ef4444;">{r_m["sl_price"]} ({sl_sign_c}{r_m["sl_pct"]}%)</div></div>'
        f'<div class="card-action-cell"><div class="card-action-lbl">④ 推奨ロット</div><div class="card-action-val" style="color:#f8fafc;">{lot["shares"]:,}株{odd_lot_tag}</div></div>'
        f'</div>'
        f'{rr_track_html}'
        f'<div class="card-perf-strip">'
        f'<span>📊 検証{int(ft.get("verified_span_days", len(ft.get("history_rows", []))))}D{data_span_strip_tag}: 勝率 <b style="color:#fde047;">{ft.get("actual_win_rate",0.0):.1f}%</b>{sample_warn} ({w_cnt}勝{l_cnt}敗)</span>'
        f'<span>PF <b style="color:#38bdf8;">{pf_str}</b>{sample_warn} ｜ SQN <b style="color:#c084fc;">{sqn_val:.2f}</b> ｜ 累計 <b style="color:{tot_p_col};">{tot_p_str}</b></span>'
        f'</div>'
        f'<details class="quant-detail-drawer"><summary>📂 3階層MTF・東証プロファイル・全クオンツ指標を展開</summary>'
        f'<div style="font-size:11px;color:#cbd5e1;margin-top:6px;line-height:1.6;">'
        f'{dd_drawer_html}{news_drawer_html}{mm_drawer_html}{data_span_drawer_html}{nt_bd_drawer_html}'
        f'<b>■ 10年週足大局:</b> {html.escape(str(m10.get("regime_10y_label", "")))} (スコア{int(m10.get("long_10y_score", 50))}点 / CAGR={m10.get("cagr_10y", 0.0):+.1f}% / 10年POC={html.escape(str(m10.get("poc_10y_str", "-")))})<br>'
        f'<b>■ 日足2年中期:</b> {html.escape(str(d2y.get("regime_1d_label", "")))} ({html.escape(str(d2y.get("ma_align_label", "")))} / {html.escape(vp_struct_lbl)} / MA25乖離={d2y.get("ma25_dev_pct", 0.0):+.1f}% / ATR14={html.escape(str(d2y.get("daily_atr14_str", "-")))})<br>'
        f'<b>■ 執行プロファイル:</b> {html.escape(exec_grade)} ｜ {html.escape(str(r_m.get("combat_tier","")))} (コスト{r_m.get("combat_cost_pct",0.08):.2f}%) ｜ {html.escape(session_reg["label"])}<br>'
        f'<b>■ 重要節目ガード:</b> PDH=<b>{pdh_s}</b> / PDL=<b>{pdl_s}</b> / VWAP+2σ=<b>{vp2_s}</b> / 機関OB=<b>{ob_s}</b> / S高上限=<b>{lim_up_s}</b><br>'
        f'<b>■ 経験ベイズ期待値補正:</b> 実測期待値EV=<b>{ev_r_disp:+.2f}R</b> ｜ ベイズ補正後期待度=<b>{cal_exp_disp:.1f}%</b><br>'
        f'<b>■ 全クオンツ指標:</b> WKB突破率=<b>{r_m["q_tunnel"]}%</b> / Kyle吸収率=<b>{r_m["kyle_stealth"]}%</b> / VPIN=<b>{r_m["vpin"]}</b> / CLVフローZ=<b>{r_m["ofi_z"]}</b> / Hurst=<b>{r_m["hurst"]}</b> / RSI=<b>{r_m["rsi"]}%</b> / 時間帯RVOL=<b>{r_m["rvol"]}x</b> / 30分RS=<b>{rs_30m_v:+.2f}%</b>{cvar_drawer_txt}{daily_cvar_drawer_txt} / {kelly_html}'
        f'</div></details></div>',
        unsafe_allow_html=True
    )

    if rel_news:
        st.markdown('<div class="news-banner-btn-marker"></div>', unsafe_allow_html=True)
        brk_prefix = "⚡超速報 " if rel_news.get("is_breaking") else ""
        banner_lbl = f"🚨 {brk_prefix}{rel_news['title'][:34]}… ▶ 解説"
        st.button(banner_lbl, key=f"nb_banner_{kp}_{r_m['code']}_{rel_news.get('id','')}", use_container_width=True, on_click=_set_news_detail_state, args=(rel_news,))

    uk_card = f"foc_{r_m['code']}" if (is_focused or is_custom) else f"{kp}_{r_m['code']}"
    dock_cls = "card-action-dock-marker card-action-dock-short" if is_short_card else "card-action-dock-marker"
    st.markdown(f'<div class="{dock_cls}"></div>', unsafe_allow_html=True)
    b_col1, b_col2, b_col3, b_col4 = st.columns(4)
    with b_col1:
        if not (is_focused or is_custom):
            g_lbl = "📉 空売り合議" if is_short_card else "📊 ガイド・合議"
            st.button(g_lbl, key=f"btn_open_{uk_card}", use_container_width=True, type="primary", on_click=_cb_focus_stock, args=(r_m,))
        else:
            if rel_news:
                st.button("🚨 速報解説", key=f"nb_{kp}_{r_m['code']}", use_container_width=True, type="primary", on_click=_set_news_detail_state, args=(rel_news,))
            else:
                st.button("⬅️ 一覧へ戻る", key=f"btn_back_top_dock_{uk_card}", use_container_width=True, type="primary", on_click=_cb_unfocus_stock)
    with b_col2:
        st.button("🔥 DEEP DIVE", key=f"btn_dd_{kp}_{r_m['code']}", use_container_width=True, on_click=_cb_open_deep_dive_card, args=(r_m, rel_news_list))
    with b_col3:
        w_lbl = "✅ 監視中" if r_m["code"] in st.session_state["watchlist"] else "⭐ 監視"
        st.button(w_lbl, key=f"btn_watch_{uk_card}", use_container_width=True, on_click=_cb_toggle_watchlist, args=(r_m,))
    with b_col4:
        st.button("📓 日誌", key=f"btn_journal_add_{kp}_{r_m['code']}", use_container_width=True, on_click=_cb_add_trade_journal, args=(r_m,))

    if is_focused or is_custom or st.session_state.get("active_debates", {}).get(uk_card, False):
        render_council_sec(r_m, uk_card, auto_open=bool(is_focused or is_custom))
# === app.py PART 3/5 END ===
# === app.py PART 4/5 START ===
_BAR_CACHE_LOCK = threading.RLock()
_FETCH_10Y_LOCK = threading.RLock()
_FETCH_2Y_LOCK = threading.RLock()
_TICKER_10Y_CACHE = {}
_TICKER_2Y_CACHE = {}
_BENCH_2Y_CACHE = {}
_MAX_10Y_CACHE_ITEMS = 150
_MAX_2Y_CACHE_ITEMS = 150

USE_FFT_COHERENCE = False

def _prune_cache_dict(cache_dict: dict, max_items: int):
    if len(cache_dict) <= max_items:
        return
    try:
        sorted_keys = sorted(cache_dict.keys(), key=lambda k: float(cache_dict[k][0]) if isinstance(cache_dict[k], tuple) else 0.0)
        for rk in sorted_keys[: max(0, len(cache_dict) - max_items)]:
            cache_dict.pop(rk, None)
    except Exception:
        pass

def sanitize_ohlcv_anomaly_bars(df: pd.DataFrame, max_spike_pct: float = 0.22) -> pd.DataFrame:
    """【KabuForge式 データ整合性サニタイズ】非正価格・異常スパイクヒゲ(±22%超)・出来高0孤立バーを隔離"""
    if df is None or df.empty:
        return df
    try:
        out = df.copy()
        valid_px = (out["Close"] > 0) & (out["Open"] > 0) & (out["High"] >= out["Low"])
        out = out.loc[valid_px]
        if len(out) < 5:
            return out
        rng_pct = (out["High"] - out["Low"]) / out["Close"].clip(lower=1e-4)
        no_spike = rng_pct <= float(max_spike_pct)
        if int(no_spike.sum()) >= max(5, int(len(out) * 0.85)):
            out = out.loc[no_spike]
        return out
    except Exception:
        return df

def _compute_single_10y_metrics(df_w: pd.DataFrame, full_code: str) -> dict:
    is_jp = ".T" in str(full_code)
    default_res = {"cagr_10y": 0.0, "pos_10y_pct": 50.0, "poc_10y_price": 0.0, "poc_10y_str": "-", "low_10y_str": "-", "high_10y_str": "-", "ma200w_dev_pct": 0.0, "ma200w_slope_up": True, "long_10y_score": 50, "regime_10y_label": "📊 10年大局データ標準評価", "poc_relation_note": "データ蓄積中", "years_span": "10Y", "df_weekly_clean": None, "has_data": False}
    if df_w is None or df_w.empty: return default_res
    df = df_w.dropna(subset=["Close", "High", "Low", "Volume"]).copy()
    if len(df) < 8: return default_res
    idx = df.index if isinstance(df.index, pd.DatetimeIndex) else pd.to_datetime(df.index)
    df["_w_str"] = idx.strftime("%Y-%m-%d")
    df = df[~df["_w_str"].duplicated(keep="last")].sort_index()
    if "Open" not in df.columns: df["Open"] = df["Close"]
    df_weekly_clean = df[["Open", "High", "Low", "Close", "Volume", "_w_str"]].copy()
    c, h, l, v = [np.asarray(df_weekly_clean[col].values, dtype=float).reshape(-1) for col in ["Close", "High", "Low", "Volume"]]
    curr_px, oldest_px = float(c[-1]), max(float(c[0]), 1e-4)
    years = max(len(c) / 52.0, 0.25); years_lbl = f"{years:.1f}Y" if years < 9.5 else "10Y"
    cagr_10y = round(float(np.clip(((curr_px / oldest_px) ** (1.0 / years) - 1.0) * 100.0, -60.0, 180.0)), 1)
    hi_10y, lo_10y = float(np.max(h)), float(np.min(l)); span_10y = max(hi_10y - lo_10y, 1e-4)
    pos_10y_pct = round(float(np.clip(((curr_px - lo_10y) / span_10y) * 100.0, 0.0, 100.0)), 1)
    bins = np.linspace(lo_10y, hi_10y + 1e-4, 16); typ_px = (h + l + c) / 3.0
    vol_profile = np.bincount(np.clip(np.digitize(typ_px, bins) - 1, 0, 14), weights=np.maximum(v, 1.0), minlength=15)
    poc_bin = int(np.argmax(vol_profile)); poc_10y_price = round_to_tse_tick(float((bins[poc_bin] + bins[poc_bin + 1]) * 0.5), full_code, "nearest")
    ma_len = min(200, len(c)); ma200w = float(np.mean(c[-ma_len:]))
    ma200w_prev = float(np.mean(c[-ma_len - min(12, len(c) - ma_len):-min(12, len(c) - ma_len)])) if len(c) > ma_len + 4 else float(c[0])
    ma200w_dev_pct = round(float(((curr_px - ma200w) / max(ma200w, 1e-4)) * 100.0), 1); ma200w_slope_up = bool(ma200w >= ma200w_prev)
    cagr_pts = float(np.clip(cagr_10y * 1.15, -20.0, 28.0))
    pos_pts = 14.0 if pos_10y_pct >= 88.0 else (8.0 if pos_10y_pct >= 65.0 else (10.0 if (pos_10y_pct <= 28.0 and curr_px >= poc_10y_price * 0.96) else 0.0))
    poc_pts = 10.0 if curr_px >= poc_10y_price else -6.0
    ma_pts = (8.0 if ma200w_dev_pct >= 0 else -6.0) + (5.0 if ma200w_slope_up else -4.0)
    long_10y_score = int(np.clip(round(48.0 + cagr_pts + pos_pts + poc_pts + ma_pts), 10, 99))
    if pos_10y_pct >= 90.0 and curr_px >= poc_10y_price: regime_10y_label = f"🚀 10年青天井ブレイク態勢 (CAGR {cagr_10y:+.1f}%)"
    elif pos_10y_pct <= 25.0 and ma200w_slope_up: regime_10y_label = f"💎 10年長期底値圏・大局バリュー反発域 (CAGR {cagr_10y:+.1f}%)"
    elif curr_px >= poc_10y_price and ma200w_dev_pct >= 0: regime_10y_label = f"🏛️ 10年長期上昇・岩盤POC支持トレンド (CAGR {cagr_10y:+.1f}%)"
    elif curr_px < poc_10y_price and ma200w_dev_pct < -5.0: regime_10y_label = f"⚠️ 10年長期戻り売り警戒・POC下抜け圏 (CAGR {cagr_10y:+.1f}%)"
    else: regime_10y_label = f"⚖️ 10年大局レンジ中立・需給均衡帯 (CAGR {cagr_10y:+.1f}%)"
    poc_diff_pct = ((curr_px - poc_10y_price) / max(poc_10y_price, 1e-4)) * 100.0
    poc_relation_note = f"現在値は10年最大出来高POCより+{poc_diff_pct:.1f}%上方（岩盤下値支持として機能）" if poc_diff_pct >= 0 else f"現在値は10年最大出来高POCより{poc_diff_pct:.1f}%下方（上値しこり抵抗帯として意識）"
    return {"cagr_10y": cagr_10y, "pos_10y_pct": pos_10y_pct, "poc_10y_price": poc_10y_price, "poc_10y_str": fmt_px(poc_10y_price, is_jp, full_code), "low_10y_str": fmt_px(lo_10y, is_jp, full_code), "high_10y_str": fmt_px(hi_10y, is_jp, full_code), "ma200w_dev_pct": ma200w_dev_pct, "ma200w_slope_up": ma200w_slope_up, "long_10y_score": long_10y_score, "regime_10y_label": regime_10y_label, "poc_relation_note": poc_relation_note, "years_span": years_lbl, "df_weekly_clean": df_weekly_clean, "has_data": True}

def fetch_10y_macro_metrics(codes_tuple: tuple) -> dict:
    codes = [c for c in dict.fromkeys(codes_tuple) if c and c not in DELISTED_OR_INVALID_CODES]
    out = {}
    if not codes: return out
    ttl_10y = 259200.0
    with _FETCH_10Y_LOCK:
        now_t = time.time()
        missing = []
        with _BAR_CACHE_LOCK:
            for c in codes:
                ent = _TICKER_10Y_CACHE.get(c)
                if isinstance(ent, tuple) and len(ent) == 2 and (now_t - float(ent[0])) <= ttl_10y:
                    out[c] = ent[1]
                else:
                    missing.append(c)
        if not missing:
            return out
        chunks = [missing[i:i + 20] for i in range(0, len(missing), 20)]
        def _proc_chunk(ch):
            ch_out = {}
            raw_ch = None
            try: raw_ch = yf.download(ch, period="10y", interval="1wk", auto_adjust=True, group_by="ticker", threads=True, progress=False, timeout=15.0)
            except Exception as e: record_system_error("fetch_10y_macro_metrics:chunk", e, f"Chunk size: {len(ch)}")
            for c in ch:
                try:
                    df_c = _extract_ticker_df(raw_ch, c, len(ch))
                    if df_c is None or df_c.dropna(subset=["Close"]).empty: df_c = yf.Ticker(c).history(period="10y", interval="1wk", auto_adjust=True)
                    ch_out[c] = _compute_single_10y_metrics(df_c, c)
                except Exception as e_single: record_system_error(f"fetch_10y_macro_metrics:{c}", e_single); ch_out[c] = _compute_single_10y_metrics(None, c)
            return ch_out
        fetched_map = {}
        with ThreadPoolExecutor(max_workers=3) as ex_ch:
            for f_ch in as_completed([ex_ch.submit(_proc_chunk, ch) for ch in chunks]):
                try: fetched_map.update(f_ch.result())
                except Exception as e_f: record_system_error("fetch_10y_macro_metrics:future", e_f)
        save_t = time.time()
        with _BAR_CACHE_LOCK:
            for c_k, v_m in fetched_map.items():
                _TICKER_10Y_CACHE[c_k] = (save_t, v_m)
                out[c_k] = v_m
            _prune_cache_dict(_TICKER_10Y_CACHE, _MAX_10Y_CACHE_ITEMS)
    return out

def _compute_single_daily_metrics(df_d: pd.DataFrame, bench_ret_series: pd.Series, full_code: str) -> dict:
    is_jp = ".T" in str(full_code)
    default_res = {"ma5": 0.0, "ma25": 0.0, "ma75": 0.0, "ma200": 0.0, "ma5_str": "-", "ma25_str": "-", "ma75_str": "-", "ma200_str": "-", "ma5_dev_pct": 0.0, "ma25_dev_pct": 0.0, "ma75_dev_pct": 0.0, "ma200_dev_pct": 0.0, "ma25_slope_up": True, "ma75_slope_up": True, "bull_po": False, "bear_po": False, "ma_align_label": "MA均衡", "macd_line": 0.0, "macd_signal": 0.0, "macd_hist": 0.0, "daily_rsi14": 50.0, "pos_52w_pct": 50.0, "is_52w_break": False, "daily_atr14": 0.0, "daily_atr14_str": "-", "daily_yz_vol": 0.30, "daily_rs_alpha_map": {}, "latest_rs_alpha": 0.0, "daily_trend_score": 50, "regime_1d_label": "⚖️ 日足中期レンジ均衡", "is_lvn_breakout": False, "hvn_wall_price": 0.0, "vp_struct_label": "⚖️ 標準出来高分布", "recent_close_60": [], "recent_close_dates_60": [], "pdh": 0.0, "pdl": 0.0, "prev_close_1d": 0.0, "df_daily_clean": None, "has_data": False}
    if df_d is None or df_d.empty: return default_res
    df = df_d.dropna(subset=["Open", "High", "Low", "Close", "Volume"]).copy()
    if len(df) < 15: return default_res
    idx = df.index if isinstance(df.index, pd.DatetimeIndex) else pd.to_datetime(df.index)
    df["_d_str"] = idx.strftime("%Y-%m-%d")
    df = df[~df["_d_str"].duplicated(keep="last")].sort_index()
    o, h, l, c, v = [np.asarray(df[col].values, dtype=float).reshape(-1) for col in ["Open", "High", "Low", "Close", "Volume"]]
    curr_px = float(c[-1])
    market_today_str = now_market(is_jp).strftime("%Y-%m-%d")
    last_d_str = str(df["_d_str"].iloc[-1])
    if last_d_str == market_today_str and _is_market_open_now(is_jp) and len(c) >= 2:
        pdh_val = float(h[-2])
        pdl_val = float(l[-2])
        prev_close_1d = float(c[-2])
    else:
        pdh_val = float(h[-1])
        pdl_val = float(l[-1])
        prev_close_1d = float(c[-1])
    ma5, ma25, ma75, ma200 = [float(np.mean(c[-min(k, len(c)):])) for k in (5, 25, 75, 200)]
    ma25_slope_up = bool(ma25 >= (float(np.mean(c[-min(30, len(c)):-5])) if len(c) >= 10 else ma25))
    ma75_slope_up = bool(ma75 >= (float(np.mean(c[-min(80, len(c)):-5])) if len(c) >= 15 else ma75))
    ma5_dev_pct, ma25_dev_pct, ma75_dev_pct, ma200_dev_pct = [round(((curr_px - m) / max(m, 1e-4)) * 100.0, 2) for m in (ma5, ma25, ma75, ma200)]
    bull_po = bool((curr_px > ma5 > ma25 > ma75) and ma25_slope_up)
    bear_po = bool((curr_px < ma5 < ma25 < ma75) and (not ma25_slope_up))
    ma_align_label = "🔥 強気パーフェクトオーダー(C>5>25>75)" if bull_po else ("❄️ 弱気パーフェクトオーダー(C<5<25<75)" if bear_po else ("📈 上昇配列(C>MA25>MA75)" if (curr_px >= ma25 and ma25 >= ma75) else ("📉 下降配列(MA25・75割れ)" if (curr_px < ma25 and curr_px < ma75) else "⚖️ MA交錯・転換監視帯")))
    c_series = pd.Series(c); macd_s = c_series.ewm(span=12, adjust=False).mean() - c_series.ewm(span=26, adjust=False).mean(); sig_s = macd_s.ewm(span=9, adjust=False).mean()
    macd_line, macd_signal, macd_hist = round(float(macd_s.iloc[-1]), 3), round(float(sig_s.iloc[-1]), 3), round(float((macd_s - sig_s).iloc[-1]), 3)
    diffs = np.diff(c); g, ls = np.maximum(diffs, 0.0), np.maximum(-diffs, 0.0)
    if len(diffs) >= 14:
        ag, al = float(np.mean(g[:14])), float(np.mean(ls[:14]))
        for i in range(14, len(diffs)):
            ag = (ag * 13.0 + float(g[i])) / 14.0
            al = (al * 13.0 + float(ls[i])) / 14.0
        daily_rsi14 = round(float(np.clip(100.0 - (100.0 / (1.0 + ag / max(al, 1e-8))), 5.0, 95.0)), 1)
    else: daily_rsi14 = 50.0
    n_52w = min(252, len(c)); hi_52w, lo_52w = float(np.max(h[-n_52w:])), float(np.min(l[-n_52w:]))
    pos_52w_pct = round(float(np.clip(((curr_px - lo_52w) / max(hi_52w - lo_52w, 1e-4)) * 100.0, 0.0, 100.0)), 1); is_52w_break = bool(curr_px >= hi_52w * 0.992)

    h_vp, l_vp, c_vp, v_vp = h[-n_52w:], l[-n_52w:], c[-n_52w:], np.maximum(v[-n_52w:], 1.0)
    vp_bins = np.linspace(lo_52w, hi_52w + 1e-4, 21)
    vp_typ = (h_vp + l_vp + c_vp) / 3.0
    vp_hist = np.bincount(np.clip(np.digitize(vp_typ, vp_bins) - 1, 0, 19), weights=v_vp, minlength=20)
    vp_mean_vol = max(float(np.mean(vp_hist)), 1e-8)
    zone_lo, zone_hi = curr_px * 1.01, curr_px * 1.06
    above_bin_indices = [bi for bi in range(20) if vp_bins[bi + 1] >= zone_lo and vp_bins[bi] <= zone_hi]
    is_lvn_breakout, hvn_wall_price, vp_struct_label = False, 0.0, "⚖️ 標準出来高分布"
    if not above_bin_indices:
        if curr_px >= hi_52w * 0.985:
            is_lvn_breakout = True; vp_struct_label = "🚀 上値真空地帯(LVN・青天井)"
    else:
        above_vols = [float(vp_hist[bi]) for bi in above_bin_indices]
        above_avg_density = float(np.mean(above_vols))
        hvn_candidates = [bi for bi in above_bin_indices if float(vp_hist[bi]) >= vp_mean_vol * 1.8]
        if hvn_candidates:
            first_hvn_bin = min(hvn_candidates)
            raw_wall = max(float(vp_bins[first_hvn_bin]), curr_px * 1.005)
            hvn_wall_price = round_to_tse_tick(raw_wall, full_code, "nearest")
            vp_struct_label = f"🧱 直上しこり壁(HVN: {fmt_px(hvn_wall_price, is_jp, full_code)})"
        elif above_avg_density <= vp_mean_vol * 0.45 or curr_px >= hi_52w * 0.985:
            is_lvn_breakout = True; vp_struct_label = "🚀 上値真空地帯(LVN・青天井)"

    prev_c = np.roll(c, 1); prev_c[0] = c[0]; tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    daily_atr14 = max(float(np.mean(tr[-min(14, len(tr)):])), curr_px * 0.0115)
    n_yz = min(20, len(c) - 1)
    if n_yz >= 3:
        o_sub, h_sub, l_sub, c_sub, c_prev = o[-n_yz:], h[-n_yz:], l[-n_yz:], c[-n_yz:], c[-n_yz - 1:-1]
        log_oc, log_co = np.log(np.maximum(o_sub / np.maximum(c_prev, 1e-4), 1e-4)), np.log(np.maximum(c_sub / np.maximum(o_sub, 1e-4), 1e-4))
        log_ho, log_lo = np.log(np.maximum(h_sub / np.maximum(o_sub, 1e-4), 1e-4)), np.log(np.maximum(l_sub / np.maximum(o_sub, 1e-4), 1e-4))
        log_hc, log_lc = np.log(np.maximum(h_sub / np.maximum(c_sub, 1e-4), 1e-4)), np.log(np.maximum(l_sub / np.maximum(c_sub, 1e-4), 1e-4))
        k_yz = 0.34 / (1.34 + (n_yz + 1.0) / max(n_yz - 1.0, 1.0))
        yz_var = max(float(np.var(log_oc, ddof=1)) + k_yz * float(np.var(log_co, ddof=1)) + (1.0 - k_yz) * float(np.mean(log_ho * log_hc + log_lo * log_lc)), 1e-6)
        daily_yz_vol = round(float(np.clip(np.sqrt(yz_var * 252.0), 0.08, 2.50)), 2)
    else: daily_yz_vol = 0.30
    stk_ret_pct = pd.Series(c, index=df["_d_str"]).pct_change().fillna(0.0) * 100.0
    daily_rs_alpha_map = {str(d_k): round(float(s_r) - (float(bench_ret_series.get(d_k, 0.0)) if (bench_ret_series is not None and d_k in bench_ret_series.index) else 0.0), 3) for d_k, s_r in stk_ret_pct.items()}
    latest_rs_alpha = float(daily_rs_alpha_map.get(str(df["_d_str"].iloc[-1]), 0.0))
    po_pts = 16.0 if bull_po else (-16.0 if bear_po else (8.0 if (curr_px >= ma25 and ma25_slope_up) else (-7.0 if curr_px < ma25 else 0.0)))
    macd_pts = 8.0 if (macd_hist > 0 and macd_line > 0) else (4.0 if macd_hist > 0 else (-7.0 if (macd_hist < 0 and macd_line < 0) else -3.0))
    w52_pts = 10.0 if pos_52w_pct >= 88.0 else (5.0 if pos_52w_pct >= 65.0 else (-6.0 if pos_52w_pct <= 22.0 else 0.0))
    lvn_pts = 5.0 if is_lvn_breakout else 0.0
    daily_trend_score = int(np.clip(round(50.0 + po_pts + macd_pts + w52_pts + lvn_pts + (6.0 if ma200_dev_pct >= 0 else -5.0) + float(np.clip(latest_rs_alpha * 1.5, -6.0, 6.0))), 10, 99))
    regime_1d_label = "🚀 日足強気PO＋52週高値ブレイク" if (bull_po and is_52w_break) else ("🔥 日足強気パーフェクトオーダー上昇" if bull_po else ("❄️ 日足弱気パーフェクトオーダー下落" if bear_po else ("📈 日足MA25上・MACD好転トレンド" if (curr_px >= ma25 and macd_hist > 0) else ("📉 日足MA25・MA75割れ調整局面" if (curr_px < ma25 and curr_px < ma75) else "⚖️ 日足中期レンジ・方向感模索"))))
    recent_close_60 = [round(float(x), 4) for x in c[-61:]]
    recent_close_dates_60 = [str(x) for x in df["_d_str"].values[-61:]]
    return {"ma5": ma5, "ma25": ma25, "ma75": ma75, "ma200": ma200, "ma5_str": fmt_px(ma5, is_jp, full_code), "ma25_str": fmt_px(ma25, is_jp, full_code), "ma75_str": fmt_px(ma75, is_jp, full_code), "ma200_str": fmt_px(ma200, is_jp, full_code), "ma5_dev_pct": ma5_dev_pct, "ma25_dev_pct": ma25_dev_pct, "ma75_dev_pct": ma75_dev_pct, "ma200_dev_pct": ma200_dev_pct, "ma25_slope_up": ma25_slope_up, "ma75_slope_up": ma75_slope_up, "bull_po": bull_po, "bear_po": bear_po, "ma_align_label": ma_align_label, "macd_line": macd_line, "macd_signal": macd_signal, "macd_hist": macd_hist, "daily_rsi14": daily_rsi14, "pos_52w_pct": pos_52w_pct, "is_52w_break": is_52w_break, "daily_atr14": daily_atr14, "daily_atr14_str": fmt_px(daily_atr14, is_jp, full_code), "daily_yz_vol": daily_yz_vol, "daily_rs_alpha_map": daily_rs_alpha_map, "latest_rs_alpha": latest_rs_alpha, "daily_trend_score": daily_trend_score, "regime_1d_label": regime_1d_label, "is_lvn_breakout": is_lvn_breakout, "hvn_wall_price": hvn_wall_price, "vp_struct_label": vp_struct_label, "recent_close_60": recent_close_60, "recent_close_dates_60": recent_close_dates_60, "pdh": pdh_val, "pdl": pdl_val, "prev_close_1d": prev_close_1d, "df_daily_clean": df[["Open", "High", "Low", "Close", "Volume", "_d_str"]].copy(), "has_data": True}

def fetch_2y_daily_metrics(codes_tuple: tuple) -> dict:
    codes = [c for c in dict.fromkeys(codes_tuple) if c and c not in DELISTED_OR_INVALID_CODES]
    out = {}
    if not codes: return out
    ttl_2y = 1800.0
    with _FETCH_2Y_LOCK:
        now_t = time.time()
        missing_codes = []
        missing_benches = []
        with _BAR_CACHE_LOCK:
            for c in codes:
                ent = _TICKER_2Y_CACHE.get(c)
                if isinstance(ent, tuple) and len(ent) == 2 and (now_t - float(ent[0])) <= ttl_2y:
                    out[c] = ent[1]
                else:
                    missing_codes.append(c)
            for bc in ("^N225", "^GSPC"):
                bent = _BENCH_2Y_CACHE.get(bc)
                if not (isinstance(bent, tuple) and len(bent) == 2 and (now_t - float(bent[0])) <= ttl_2y):
                    missing_benches.append(bc)
        if not missing_codes and not missing_benches:
            return out
        all_req = list(dict.fromkeys(missing_codes + missing_benches))
        raw_all = None
        if all_req:
            try: raw_all = yf.download(all_req, period="2y", interval="1d", auto_adjust=True, group_by="ticker", threads=True, progress=False, timeout=12.0)
            except Exception as e: record_system_error("fetch_2y_daily_metrics:batch", e)
        def _build_bench_ret(b_code: str) -> pd.Series:
            with _BAR_CACHE_LOCK:
                bent = _BENCH_2Y_CACHE.get(b_code)
                if isinstance(bent, tuple) and len(bent) == 2 and (time.time() - float(bent[0])) <= ttl_2y:
                    return bent[1]
            try:
                bdf = _extract_ticker_df(raw_all, b_code, len(all_req))
                if bdf is None or bdf.dropna(subset=["Close"]).empty: bdf = yf.Ticker(b_code).history(period="2y", interval="1d", auto_adjust=True)
                if bdf is not None and not bdf.empty:
                    bdf = bdf.dropna(subset=["Close"]).copy(); b_idx = bdf.index if isinstance(bdf.index, pd.DatetimeIndex) else pd.to_datetime(bdf.index)
                    bdf["_d_str"] = b_idx.strftime("%Y-%m-%d"); bdf = bdf[~bdf["_d_str"].duplicated(keep="last")].sort_index()
                    ser = pd.Series(bdf["Close"].values.astype(float), index=bdf["_d_str"]).pct_change().fillna(0.0) * 100.0
                    with _BAR_CACHE_LOCK:
                        _BENCH_2Y_CACHE[b_code] = (time.time(), ser)
                    return ser
            except Exception as eb: record_system_error(f"fetch_2y_daily_metrics:bench:{b_code}", eb)
            return pd.Series(dtype=float)
        n225_ret, gspc_ret = _build_bench_ret("^N225"), _build_bench_ret("^GSPC")
        save_t = time.time()
        for c in missing_codes:
            try:
                df_c = _extract_ticker_df(raw_all, c, len(all_req))
                if df_c is None or df_c.dropna(subset=["Close"]).empty: df_c = yf.Ticker(c).history(period="2y", interval="1d", auto_adjust=True)
                m_res = _compute_single_daily_metrics(df_c, n225_ret if ".T" in str(c).upper() else gspc_ret, c)
            except Exception as e_c: record_system_error(f"fetch_2y_daily_metrics:{c}", e_c); m_res = _compute_single_daily_metrics(None, pd.Series(dtype=float), c)
            with _BAR_CACHE_LOCK:
                _TICKER_2Y_CACHE[c] = (save_t, m_res)
            out[c] = m_res
        with _BAR_CACHE_LOCK:
            _prune_cache_dict(_TICKER_2Y_CACHE, _MAX_2Y_CACHE_ITEMS)
    return out

@st.cache_data(ttl=300)
def fetch_real_market_buzz(tickers_tuple: tuple) -> dict:
    buzz_map = {}
    def _query_buzz(item):
        c, n, _, _ = item; time.sleep(0.05)
        is_jp_t = ".T" in str(c).upper()
        hits = search_single_query(f"{n} 株" if is_jp_t else f'"{n}" OR "{c}" stock', 5, trusted_only=False, lang="ja" if is_jp_t else "en")
        return c, {"news_hits": len(hits), "headlines": hits[:2]}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for f in as_completed([ex.submit(_query_buzz, it) for it in tickers_tuple]):
            try: c, info = f.result(); buzz_map[c] = info
            except Exception as e:
                record_system_error("fetch_real_market_buzz", e)
                for it in tickers_tuple: buzz_map.setdefault(it[0], {"news_hits": 0, "headlines": []})
    return buzz_map

def _fetch_macro_sync() -> dict:
    tks = {"sp500": ("^GSPC", "🇺🇸 S&P500"), "sox": ("^SOX", "💽 米SOX"), "usdjpy": ("JPY=X", "💴 ドル円"), "nk_fut": ("NIY=F", "🇯🇵 日経先物"), "vix": ("^VIX", "⚡ VIX")}
    res = {}
    try:
        raw = yf.download(list(c for c, _ in tks.values()), period="5d", group_by="ticker", threads=True, progress=False, timeout=2.5, auto_adjust=True)
        for k, (c, lbl) in tks.items():
            try:
                d = raw[c].dropna(subset=["Close"]); lc, pc = float(d["Close"].iloc[-1]), float(d["Close"].iloc[-2])
                res[k] = {"price": lc, "diff": round((lc - pc) / pc * 100, 2), "label": lbl}
            except Exception as e_tick: record_system_error(f"fetch_macro:{k}", e_tick); res[k] = {"price": 0.0, "diff": 0.0, "label": lbl}
    except Exception as e:
        record_system_error("fetch_macro", e)
        for k, (_, lbl) in tks.items(): res[k] = {"price": 0.0, "diff": 0.0, "label": lbl}
    return res

@st.cache_resource
def _get_bg_macro_refresher():
    state = {"lock": threading.RLock(), "data": None, "updated_ts": 0.0, "started": False}
    def _macro_daemon_loop():
        time.sleep(0.0)
        with state["lock"]:
            need_warmup = (state.get("data") is None)
        if need_warmup:
            try:
                m_init = _fetch_macro_sync()
                with state["lock"]:
                    if state.get("data") is None:
                        state["data"] = m_init
                        state["updated_ts"] = time.time()
                try:
                    db_set("last_bg_macro_cache", m_init, persist_supabase=False)
                except Exception:
                    pass
            except Exception as e:
                record_system_error("_bg_macro_refresher:warmup", e)
        while True:
            time.sleep(90.0)
            try:
                m_data = _fetch_macro_sync()
                with state["lock"]:
                    state["data"] = m_data
                    state["updated_ts"] = time.time()
                try:
                    db_set("last_bg_macro_cache", m_data, persist_supabase=False)
                except Exception:
                    pass
            except Exception as e:
                record_system_error("_bg_macro_refresher:loop", e)
    with state["lock"]:
        if not state["started"]:
            t = threading.Thread(target=_macro_daemon_loop, name="YamashishiBgMacroRefresher", daemon=True)
            t.start()
            state["started"] = True
    return state

def fetch_macro() -> dict:
    bg_m = _get_bg_macro_refresher()
    now_ts = time.time()
    with bg_m["lock"]:
        d_cached = bg_m.get("data")
        if isinstance(d_cached, dict) and d_cached and (now_ts - float(bg_m.get("updated_ts", 0.0))) <= 180.0:
            return dict(d_cached)
    cached_db = db_get("last_bg_macro_cache", None, deepcopy_result=False)
    if isinstance(cached_db, dict) and cached_db:
        with bg_m["lock"]:
            if bg_m.get("data") is None:
                bg_m["data"] = dict(cached_db)
                bg_m["updated_ts"] = time.time()
        return dict(cached_db)
    fresh_m = _fetch_macro_sync()
    with bg_m["lock"]:
        bg_m["data"] = dict(fresh_m)
        bg_m["updated_ts"] = time.time()
    try:
        db_set("last_bg_macro_cache", fresh_m, persist_supabase=False)
    except Exception:
        pass
    return fresh_m

def compute_smoothed_clv_z(c: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray, day_bars_count: int = 0) -> float:
    if len(c) < 10: return 0.0
    clv = (2.0 * c - h - l) / np.maximum(h - l, 1e-4); sf = clv * v
    std_ref = max(float(np.std(sf[-30:])) if len(sf) >= 30 else float(np.std(sf)), 1.0)
    mean_ref = float(np.mean(sf[-30:])) if len(sf) >= 30 else float(np.mean(sf))
    z_recent10 = (float(np.mean(sf[-10:])) - mean_ref) / std_ref
    n_day = day_bars_count if day_bars_count >= 3 else min(len(c), 45)
    c_d, h_d, l_d, v_d = c[-n_day:], h[-n_day:], l[-n_day:], v[-n_day:]
    clv_d = (2.0 * c_d - h_d - l_d) / np.maximum(h_d - l_d, 1e-4)
    z_day_vw = float(np.sum(clv_d * v_d) / max(float(np.sum(v_d)), 1e-8)) * 2.2
    return float(np.clip(z_day_vw * 0.60 + z_recent10 * 0.40, -3.0, 3.0))

def compute_quantum_wave_metrics(c: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray, o: np.ndarray = None, rsi_val: float = None, upper_wick_val: float = None) -> dict:
    n_win = min(20, len(c) - 1); c_sub, v_sub = c[-n_win:], v[-n_win:]
    vwma = float(np.sum(c_sub * v_sub) / max(np.sum(v_sub), 1e-8)) if np.sum(v_sub) > 0 else float(np.mean(c_sub))
    sigma = max(float(np.std(c_sub - vwma)), max(float(c[-1]) * 0.002, 1e-6))
    hh = h[-20:-1] if len(h) >= 20 else h[:-1]
    r_max, bars_since_high = (float(np.max(hh)), len(hh) - int(np.argmax(hh))) if len(hh) > 0 else (float(c[-1]), 1)
    v0 = max((r_max - float(c[-1])) / (sigma + 1e-8), 0.0)
    look_k = min(6, len(c)); mom_move = abs(float(c[-1] - c[-look_k]))
    base_v = float(np.mean(v[-20:-5])) if len(v) >= 20 else float(np.mean(v[:-1]))
    rvol = float(np.mean(v[-5:])) / max(base_v, 1.0)
    energy_e = (mom_move / (5.0 * sigma + 1e-8)) * max(rvol, 0.1)
    delta_x = float(np.clip(bars_since_high / 20.0, 0.2, 2.0))
    qt = float(np.clip(80.0 + (energy_e - v0) * 10.0, 80.0, 99.5)) if energy_e >= v0 else float(np.clip(80.0 * np.exp(-2.0 * np.sqrt(max(v0 - energy_e, 0.0)) * delta_x), 5.0, 99.5))
    if rsi_val is None:
        diffs_w = np.diff(c); gw, lw = np.maximum(diffs_w, 0.0), np.maximum(-diffs_w, 0.0)
        rsi_val = float(np.clip(100.0 - (100.0 / (1.0 + float(np.mean(gw[-14:])) / max(float(np.mean(lw[-14:])), 1e-8))), 5.0, 95.0)) if len(diffs_w) >= 14 else 50.0
    if upper_wick_val is None:
        nw = min(12, len(c)); o_arr = o[-nw:] if o is not None else np.roll(c, 1)[-nw:]
        hw, lw_arr, cw, vw = h[-nw:], l[-nw:], c[-nw:], np.maximum(v[-nw:], 1.0)
        upper_wick_val = float(np.clip((np.sum(((hw - np.maximum(o_arr, cw)) / np.maximum(hw - lw_arr, 1e-4)) * vw) / max(float(np.sum(vw)), 1e-8)) * 100.0, 0.0, 100.0))
    overheat_penalty = min(42.0, (float(rsi_val) - 75.0) * 1.4 + (float(upper_wick_val) - 45.0) * 0.65) if (float(rsi_val) > 75.0 and float(upper_wick_val) > 45.0) else 0.0
    if overheat_penalty > 0: qt = float(np.clip(qt - overheat_penalty, 5.0, 72.0))
    rets = np.diff(c) / np.maximum(c[:-1], 1e-4); rets_16 = rets[-16:] if len(rets) >= 16 else rets
    if len(rets_16) >= 5:
        hist_counts, _ = np.histogram(rets_16, bins=5); probs = hist_counts / max(float(np.sum(hist_counts)), 1.0); probs_nz = probs[probs > 0]
        h_norm = float(np.clip(float(-np.sum(probs_nz * np.log(probs_nz))) / np.log(5.0), 0.0, 1.0))
        order_pct = (1.0 - h_norm) * 100.0; phase_coh = float(np.abs(np.mean(np.exp(1j * np.angle(np.fft.rfft(rets_16))))) * 100.0)
    else: h_norm, order_pct, phase_coh = 0.5, 50.0, 50.0
    if USE_FFT_COHERENCE:
        coh = float(np.clip(phase_coh * 0.55 + order_pct * 0.45 - overheat_penalty * 0.4, 5.0, 99.0))
    else:
        coh = float(np.clip(order_pct - overheat_penalty * 0.4, 5.0, 99.0))
    q_score = int(np.clip(round(qt * 0.65 + coh * 0.35), 5, 99))
    q_state = f"⚠️ 天井過熱・上ヒゲ拒絶減衰中 (RSI={rsi_val:.0f}/上ヒゲ={upper_wick_val:.0f})" if overheat_penalty > 0 else ("⚛️ WKB統計近似・上値障壁突破フェーズ" if qt >= 80.0 else ("🌊 ボラティリティ位相コヒーレンス干渉" if qt >= 50.0 else "🧱 抵抗帯下・エネルギー蓄積中"))
    return {"q_score": q_score, "q_tunnel": round(qt, 1), "q_coherence": round(coh, 1), "q_fft_diag": round(phase_coh, 1), "q_entropy": round(h_norm, 2), "q_state": q_state}

def compute_inst_microstructure(c: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray) -> dict:
    rets = np.diff(c) / np.maximum(c[:-1], 1e-4); n = min(len(rets), 50)
    if n >= 20:
        cd = np.cumsum(rets[-n:] - np.mean(rets[-n:])); scales, fls = [4, 8, 16], []
        for s in scales:
            n_seg = n // s; segs = cd[:n_seg * s].reshape(n_seg, s); x_idx = np.arange(s); x_mean = np.mean(x_idx); x_var = np.sum((x_idx - x_mean) ** 2)
            slopes = np.sum((segs - np.mean(segs, axis=1, keepdims=True)) * (x_idx - x_mean), axis=1) / max(x_var, 1e-8)
            trends = slopes[:, None] * x_idx[None, :] + (np.mean(segs, axis=1) - slopes * x_mean)[:, None]
            fls.append(np.sqrt(max(float(np.mean((segs - trends) ** 2)), 1e-12)))
        hurst = float(np.clip(np.polyfit(np.log(scales), np.log(fls), 1)[0], 0.15, 0.95))
    else: hurst = 0.50
    dp = np.diff(c[-21:]) if len(c) >= 21 else np.diff(c); v_20 = v[-len(dp):]
    signs = np.zeros_like(dp, dtype=float)
    last_s = 0.0
    for i_s in range(len(dp)):
        if dp[i_s] > 0:
            last_s = 1.0
        elif dp[i_s] < 0:
            last_s = -1.0
        signs[i_s] = last_s
    sv = signs * v_20
    dp_rel = dp / max(float(c[-1]), 1e-4)
    sv_norm = sv / max(float(np.mean(v_20)), 1.0)
    kyle_lambda = float(np.mean((dp_rel - np.mean(dp_rel)) * (sv_norm - np.mean(sv_norm)))) / (float(np.var(sv_norm)) + 1e-8) if (len(dp_rel) >= 5 and np.var(sv_norm) > 1e-8) else 0.0
    base_v = float(np.mean(v[-20:-5])) if len(v) >= 20 else float(np.mean(v[:-1])); rvol = float(np.mean(v[-5:])) / max(base_v, 1.0)
    clv_recent = float(np.mean((2.0 * c[-5:] - h[-5:] - l[-5:]) / np.maximum(h[-5:] - l[-5:], 1e-4)))
    if rvol >= 0.8 and clv_recent >= 0.0 and abs(kyle_lambda) > 1e-6:
        stealth_absorption = float(np.clip(1.0 / (1.0 + abs(kyle_lambda) * 150.0), 0.0, 1.0))
        stealth_bonus = stealth_absorption * 22.0
    else:
        stealth_absorption = 0.0
        stealth_bonus = 0.0
    ks = float(np.clip(40.0 + (hurst - 0.50) * 70.0 + min(max(rvol - 0.8, 0.0), 3.0) * 10.0 + stealth_bonus + clv_recent * 15.0, 10.0, 99.0))
    ms_score = int(np.clip(round(ks), 10, 99))
    ms_regime = "📐 低価格インパクト・5分足ステルス集積近似" if (hurst >= 0.58 and ks >= 68.0) else ("🏛️ トレンド持続型・5分足フロー追従" if hurst >= 0.52 else "⚖️ 平均回帰・レンジ流動性中立")
    return {"ms_score": ms_score, "hurst": round(hurst, 2), "kyle_lambda": kyle_lambda, "kyle_stealth": round(ks, 1), "ms_regime": ms_regime, "kyle_normalized": True}

def compute_intraday_cumulative_rvol(df: pd.DataFrame, daily_df: pd.DataFrame = None) -> float:
    if df is not None and "_trade_date" in df.columns and len(df) >= 5:
        u_dates = sorted(df["_trade_date"].unique().tolist())
        if len(u_dates) >= 2:
            latest_d = u_dates[-1]; today_sub = df[df["_trade_date"] == latest_d]; k_bars = len(today_sub); today_cum_vol = float(today_sub["Volume"].sum())
            if k_bars >= 1 and today_cum_vol > 0:
                past_cum_vols = [float(df[df["_trade_date"] == pd_str]["Volume"].iloc[:min(k_bars, len(df[df["_trade_date"] == pd_str]))].sum()) for pd_str in u_dates[-7:-1] if len(df[df["_trade_date"] == pd_str]) >= 1]
                past_cum_vols = [pv for pv in past_cum_vols if pv > 0]
                if past_cum_vols: return round(float(np.clip(today_cum_vol / max(float(np.mean(past_cum_vols)), 1.0), 0.1, 15.0)), 2)
    if daily_df is not None and len(daily_df) >= 3:
        dv = daily_df["Volume"].values.astype(float)
        return round(float(dv[-1]) / max(float(np.mean(dv[-6:-1])) if len(dv) >= 6 else float(np.mean(dv[:-1])), 1.0), 2)
    return 1.0

def compute_advanced_quant_indicators(c: np.ndarray, o: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray, daily_df: pd.DataFrame = None, news_hits: int = 0, df: pd.DataFrame = None, real_daily_yz_vol: float = None) -> dict:
    diffs, rets = np.diff(c), np.diff(c) / np.maximum(c[:-1], 1e-4); g, ls = np.maximum(diffs, 0.0), np.maximum(-diffs, 0.0)
    if len(diffs) >= 14:
        ag, al = float(np.mean(g[:14])), float(np.mean(ls[:14]))
        for i in range(14, len(diffs)):
            ag = (ag * 13.0 + float(g[i])) / 14.0
            al = (al * 13.0 + float(ls[i])) / 14.0
        rsi = float(np.clip(100.0 - (100.0 / (1.0 + ag / max(al, 1e-8))), 5.0, 95.0))
    else: rsi = 50.0
    n_wick = min(12, len(c))
    if n_wick >= 1:
        h_w, l_w, o_w, c_w, v_w = h[-n_wick:], l[-n_wick:], o[-n_wick:], c[-n_wick:], np.maximum(v[-n_wick:], 1.0); rng_w = np.maximum(h_w - l_w, 1e-4); tot_vw = float(np.sum(v_w))
        upper_wick_pressure = round(float(np.clip((np.sum(((h_w - np.maximum(o_w, c_w)) / rng_w) * v_w) / max(tot_vw, 1e-8)) * 100.0, 0.0, 100.0)), 1)
        lower_wick_support = round(float(np.clip((np.sum(((np.minimum(o_w, c_w) - l_w) / rng_w) * v_w) / max(tot_vw, 1e-8)) * 100.0, 0.0, 100.0)), 1)
    else: upper_wick_pressure, lower_wick_support = 0.0, 0.0
    n_vpin = min(20, len(diffs))
    if n_vpin >= 5:
        dc_sub, v_sub = diffs[-n_vpin:], v[-n_vpin:]; z_t = dc_sub / max(float(np.std(dc_sub)), max(float(c[-1]) * 0.001, 1e-6))
        inv_sqrt2 = 1.0 / math.sqrt(2.0)
        phi_z = np.array([0.5 * (1.0 + math.erf(float(z) * inv_sqrt2)) for z in z_t], dtype=float)
        tot_v_sub = float(np.sum(v_sub))
        vpin = float(np.clip(np.sum(np.abs(v_sub * phi_z - v_sub * (1.0 - phi_z))) / max(tot_v_sub, 1e-8), 0.05, 0.98)) if tot_v_sub > 0 else 0.50
    else: vpin = 0.50
    if len(rets) >= 20:
        v99 = np.percentile(rets, 1); tl = rets[rets <= v99]
        cvar = float(np.clip(abs(np.mean(tl)) * 100.0 if len(tl) > 0 else abs(v99) * 100.0, 0.5, 18.0))
    else: cvar = 3.8
    er_n = min(20, len(c) - 1)
    eff_pct = int(np.clip(round((abs(float(c[-1] - c[-1 - er_n])) / max(float(np.sum(np.abs(np.diff(c[-1 - er_n:])))), 1e-8)) * 100.0), 1, 99)) if er_n >= 5 else 50
    pos_diffs, neg_diffs = diffs[diffs > 0], np.abs(diffs[diffs < 0])
    payoff = round(float(np.clip((float(np.mean(pos_diffs)) if len(pos_diffs) > 0 else float(c[-1] * 0.005)) / max(float(np.mean(neg_diffs)) if len(neg_diffs) > 0 else float(c[-1] * 0.005), 1e-8), 0.3, 6.0)), 2)
    bb_exp_ratio = round(float(np.clip((float(np.std(c[-5:])) / max(float(np.mean(c[-5:])), 1e-4)) / max(float(np.std(c[-25:-5])) / max(float(np.mean(c[-25:-5])), 1e-4), 1e-5), 0.2, 4.0)), 2) if len(c) >= 25 else 1.0
    if len(c) >= 20:
        v_win, c_win, o_win, h_win, l_win = v[-20:], c[-20:], o[-20:], h[-20:], l[-20:]
        vol_spike_bull_pct = round(float(np.mean((v_win >= (float(np.mean(v_win)) + 1.5 * float(np.std(v_win)))) & (((c_win - o_win) / np.maximum(h_win - l_win, 1e-4)) >= 0.55))) * 100.0, 1)
    else: vol_spike_bull_pct = 0.0
    rvol = compute_intraday_cumulative_rvol(df, daily_df=daily_df)
    yz_vol = float(real_daily_yz_vol) if (real_daily_yz_vol is not None and real_daily_yz_vol > 0) else 0.30
    surge_score = int(np.clip(30.0 + min(rvol, 4.0) * 15.0 + min(news_hits, 5) * 4.5 + abs(rets[-1]) * 180.0, 10, 99))
    return {
        "rsi": round(rsi, 1),
        "vpin": round(vpin, 2),
        "cvar95": round(cvar, 2),
        "cvar99": round(cvar, 2),
        "yz_vol": yz_vol,
        "eff_pct": eff_pct,
        "payoff": payoff,
        "rvol": rvol,
        "news_hits": news_hits,
        "surge_attention_score": surge_score,
        "bb_exp_ratio": bb_exp_ratio,
        "vol_spike_bull_pct": vol_spike_bull_pct,
        "upper_wick_pressure": upper_wick_pressure,
        "lower_wick_support": lower_wick_support,
    }

def compute_style_tp_sl_deltas(ref_px: float, atrv: float, is_short: bool, style: str, combat_prof: dict, full_code: str, recent_lows: np.ndarray = None, recent_highs: np.ndarray = None) -> tuple:
    spec = get_style_spec(style); sl_mult, tp_mult = float(combat_prof.get("sl_mult", 1.0)), float(combat_prof.get("tp_mult", 1.0))
    tick = get_tse_tick_step(ref_px, full_code)
    if spec["tf"] == "1d":
        atr_sl = atrv * float(spec["atr_sl_mult"]) * sl_mult
        if recent_lows is not None and len(recent_lows) > 0:
            struct_sl = max(0.0, (ref_px - float(np.min(recent_lows))) + tick)
            raw_sl = max(atr_sl, struct_sl)
        else: raw_sl = atr_sl
        sl_d = float(np.clip(raw_sl, ref_px * spec["sl_min_pct"], ref_px * spec["sl_max_pct"]))
        raw_tp = atrv * float(spec["atr_tp_mult"]) * tp_mult
        tp_d = float(np.clip(raw_tp, max(ref_px * spec["tp_min_pct"], sl_d * 1.6), ref_px * spec["tp_max_pct"]))
        return sl_d, tp_d
    atr_sl = max(atrv * float(spec["atr_sl_mult"]) * sl_mult, ref_px * spec["sl_min_pct"])
    if is_short:
        struct_dist = max(0.0, (float(np.max(recent_highs)) - ref_px) + tick) if (recent_highs is not None and len(recent_highs) > 0) else atr_sl
    else:
        struct_dist = max(0.0, (ref_px - float(np.min(recent_lows))) + tick) if (recent_lows is not None and len(recent_lows) > 0) else atr_sl
    sl_d = float(np.clip(max(atr_sl, min(struct_dist, ref_px * spec["sl_max_pct"])), ref_px * spec["sl_min_pct"], ref_px * spec["sl_max_pct"]))
    tp_d = float(np.clip(sl_d * float(spec["rr_mult"]) * tp_mult, sl_d * 1.5, ref_px * spec["tp_max_pct"]))
    return sl_d, tp_d

def compute_japanese_lot_sizing(cv: float, slv: float, total_capital: float, risk_tolerance_pct: float, is_jp: bool, style_mul: float = 1.0, lot_cap_mult: float = 1.0, earnings_days_left=None, usdjpy: float = 150.0, allow_odd_lot: bool = True) -> dict:
    earnings_mult = 0.5 if (earnings_days_left is not None and 0 <= int(earnings_days_left) <= 3) else 1.0
    eff_cap_mult = float(lot_cap_mult) * earnings_mult
    fx_rate = max(float(usdjpy or 150.0), 50.0)
    cap_eff = float(total_capital) if is_jp else (float(total_capital) / fx_rate)
    rm = cap_eff * (float(risk_tolerance_pct) / 100.0) * earnings_mult
    risk_per_share = max(abs(cv - slv), cv * 0.005)
    raw_shares = int(rm // risk_per_share)
    max_strict = int(cap_eff // max(cv, 1e-4))
    max_affordable = int((cap_eff * eff_cap_mult) // max(cv, 1e-4))
    if max_affordable < 1: max_affordable = int((cap_eff * earnings_mult) // max(cv, 1e-4))
    if max_affordable < 1: max_affordable = max_strict
    is_odd_lot = False
    odd_lot_blocked = False
    if max_affordable < 1:
        final_shares = 0
        is_odd_lot = bool(is_jp and allow_odd_lot)
        odd_lot_blocked = bool(is_jp and not allow_odd_lot)
    else:
        capped_shares = max(0, min(raw_shares, max_affordable, max_strict))
        if is_jp:
            if max_affordable >= 100 and capped_shares >= 100:
                final_shares = (capped_shares // 100) * 100
                if final_shares * cv > cap_eff:
                    if allow_odd_lot:
                        final_shares = min(capped_shares, max_strict)
                        is_odd_lot = True
                    else:
                        final_shares = 0
                        is_odd_lot = False
                        odd_lot_blocked = True
            else:
                if allow_odd_lot:
                    final_shares, is_odd_lot = capped_shares, True
                else:
                    final_shares = 0
                    is_odd_lot = False
                    odd_lot_blocked = True
        else:
            final_shares = min(capped_shares, max_strict)
    return {
        "currency": "JPY" if is_jp else "USD",
        "shares": final_shares,
        "position_value": final_shares * cv,
        "position_value_native": final_shares * cv,
        "risk_amount": rm,
        "risk_amount_native": rm,
        "is_odd_lot": is_odd_lot,
        "odd_lot_blocked": odd_lot_blocked,
        "usdjpy_used": round(fx_rate, 2),
        "over_risk_warning": bool(final_shares * risk_per_share > rm * 1.02),
        "unit_risk_exceeded": bool(is_jp and 100 * risk_per_share > rm),
    }

def compute_directional_edges(ofi_z: float, rsi: float, prev_trend_weak: bool, hurst: float, upper_wick_pressure: float, lower_wick_support: float, rel_news_title: str = "", rs_alpha: float = 0.0, below_vwap: bool = False, daily_ctx: dict = None, macro_10y: dict = None, cv: float = 0.0) -> tuple:
    bull_edge = ofi_z * 18.0 + (lower_wick_support - upper_wick_pressure) * 0.4 + (hurst - 0.5) * 40.0 * (1.0 if not prev_trend_weak else -0.5)
    bear_edge = (-ofi_z) * 18.0 + (upper_wick_pressure - lower_wick_support) * 0.45 + (12.0 if prev_trend_weak else 0.0) + max(0.0, rsi - 62.0) * 1.1
    if rs_alpha > 0.5: bull_edge += min((rs_alpha - 0.5) * 4.5 + 4.0, 18.0)
    elif rs_alpha < -0.5: bear_edge += min((abs(rs_alpha) - 0.5) * 4.5 + 4.0, 18.0)
    d_ctx, m10 = daily_ctx or {}, macro_10y or {}
    poc_10y = float(m10.get("poc_10y_price", 0.0))
    above_10y_poc = bool(poc_10y <= 0.0 or cv <= 0.0 or cv >= poc_10y * 0.995)
    below_10y_poc = bool(poc_10y > 0.0 and cv > 0.0 and cv < poc_10y * 0.990)
    if d_ctx.get("bull_po"):
        bull_edge += 11.0
        if above_10y_poc: bull_edge += 7.0; bear_edge -= 14.0
    elif d_ctx.get("bear_po"):
        bear_edge += 13.0
        if below_10y_poc: bear_edge += 7.0; bull_edge -= 10.0
    else:
        ma25_v, ma75_v, macd_h, pos_52w = float(d_ctx.get("ma25", 0.0)), float(d_ctx.get("ma75", 0.0)), float(d_ctx.get("macd_hist", 0.0)), float(d_ctx.get("pos_52w_pct", 50.0))
        if ma25_v > 0 and cv > 0:
            if cv >= ma25_v and d_ctx.get("ma25_slope_up", True): bull_edge += 6.5
            elif cv < ma25_v and (ma75_v <= 0 or cv < ma75_v): bear_edge += 8.5
        if macd_h > 0: bull_edge += 4.5
        elif macd_h < 0: bear_edge += 5.0
        if pos_52w >= 88.0: bull_edge += 5.0
        elif pos_52w <= 22.0 and below_10y_poc: bear_edge += 4.5
    if m10.get("has_data"):
        if above_10y_poc and m10.get("ma200w_dev_pct", 0.0) >= 0.0: bull_edge += 5.0
        elif below_10y_poc and m10.get("ma200w_dev_pct", 0.0) < -3.0: bear_edge += 6.0
    if rel_news_title:
        if _has_bearish_news_keyword(rel_news_title): bear_edge += 18.0
        elif below_vwap and upper_wick_pressure >= 35.0: bear_edge += 15.0
        else: bull_edge += 15.0; bear_edge -= 20.0
    return round(float(bull_edge), 2), round(float(bear_edge), 2)

def evaluate_execution_quality_gate(is_short: bool, prev_trend_weak: bool, cv: float, vwap_today: float, eff_pct: int, bull_edge: float, bear_edge: float, rvol: float, min_rvol_req: float, upper_wick_pressure: float, lower_wick_support: float, daily_ctx: dict = None, macro_10y: dict = None, macro: dict = None, rs_alpha: float = 0.0, earnings_days_left=None, vwap_over_2sigma: bool = False, limit_up_tight: bool = False, full_code: str = "") -> tuple:
    d_ctx, m10 = daily_ctx or {}, macro_10y or {}
    ma25_v, poc_10y = float(d_ctx.get("ma25", 0.0)), float(m10.get("poc_10y_price", 0.0))
    daily_bull_ok = (cv >= ma25_v * 0.992) if ma25_v > 0 else (not prev_trend_weak)
    daily_bear_ok = (cv <= ma25_v * 1.005) if ma25_v > 0 else prev_trend_weak
    weekly_bull_ok = (cv >= poc_10y * 0.985) if poc_10y > 0 else True
    weekly_bear_ok = (cv <= poc_10y * 1.02) if poc_10y > 0 else True
    cond1_mtf = ((cv <= vwap_today * 1.001) and (daily_bear_ok or prev_trend_weak) and (weekly_bear_ok or d_ctx.get("bear_po", False))) if is_short else ((cv >= vwap_today * 0.998) and daily_bull_ok and (weekly_bull_ok or d_ctx.get("bull_po", False)))
    cond2_er, cond3_spread, cond4_rvol = (int(eff_pct) >= 28), (abs(bull_edge - bear_edge) >= 8.0), (float(rvol) >= float(min_rvol_req))
    cond5_wick = (float(lower_wick_support) < 45.0) if is_short else (float(upper_wick_pressure) < 45.0)
    raw_exec_score = int(cond1_mtf) + int(cond2_er) + int(cond3_spread) + int(cond4_rvol) + int(cond5_wick)
    macro_risk_off, macro_note = False, ""
    if (not is_short) and isinstance(macro, dict):
        nk_d, sp_d = float(macro.get("nk_fut", {}).get("diff", 0.0)), float(macro.get("sp500", {}).get("diff", 0.0))
        is_jp_g = (".T" in str(full_code).upper()) if full_code else None
        idx_weak = (nk_d <= -1.2) if (is_jp_g is True) else ((sp_d <= -1.2) if (is_jp_g is False) else (nk_d <= -1.2 or sp_d <= -1.2))
        if idx_weak and float(rs_alpha) < 1.5:
            macro_risk_off = True; macro_note = f" / ⚠️指数リスクオフ減点(-1: 先物{nk_d:+.1f}%/SP{sp_d:+.1f}%, RSα={rs_alpha:+.1f}%<1.5%)"
    earnings_penalty, earnings_note = 0, ""
    if earnings_days_left is not None and 0 <= int(earnings_days_left) <= 3:
        earnings_penalty = 1
        earnings_note = f" / ⚠️決算跨ぎ減点(-1: 残り{int(earnings_days_left)}日・建玉半減)"
    vwap_2s_penalty, vwap_2s_note = 0, ""
    if (not is_short) and vwap_over_2sigma:
        vwap_2s_penalty = 1
        vwap_2s_note = " / ⚠️VWAP+2σ過熱減点(-1: 高値掴み警戒)"
    lim_penalty, lim_note = 0, ""
    if (not is_short) and limit_up_tight:
        lim_penalty = 1
        lim_note = " / ⚠️ストップ高張り付き減点(-1: 上値余地1.5%未満)"
    exec_score = max(0, raw_exec_score - (1 if macro_risk_off else 0) - earnings_penalty - vwap_2s_penalty - lim_penalty)
    exec_grade = "🟢 Grade-A: 即時執行適格（3階層MTF全5条件クリア）" if exec_score >= 5 else ("🔵 Grade-B: 標準執行（基準厳守）" if exec_score == 4 else "🟡 Grade-C: 様子見・押し目/戻り待機（厳選フィルタ/MTF注意）")
    wick_tag = f"下ヒゲ支持({lower_wick_support:.0f}<45)={'OK' if cond5_wick else 'NG(底堅い)'}" if is_short else f"上ヒゲ拒絶({upper_wick_pressure:.0f}<45)={'OK' if cond5_wick else 'NG(寄り天警戒)'}"
    return exec_score, exec_grade, f"3階層MTF(10Y/1D/5m)={'OK' if cond1_mtf else 'NG'} / 効率性ER({eff_pct}%)={'OK' if cond2_er else 'NG'} / 優位差({abs(bull_edge-bear_edge):.1f}pt)={'OK' if cond3_spread else 'NG'} / 時間帯RVOL({rvol}x)={'OK' if cond4_rvol else 'NG'} / {wick_tag}{macro_note}{earnings_note}{vwap_2s_note}{lim_note}"

def determine_tactic_classification(full_code: str, genre: str, ofi_z: float, vpin: float, rsi: float, pgap: float, expect_pct: float, prev_trend_weak: bool, qm: dict, ms: dict, rel_news_title: str = "", style: str = "", upper_wick_pressure: float = 0.0, lower_wick_support: float = 0.0, cv: float = 0.0, vwap_today: float = 0.0, rs_alpha: float = 0.0, daily_ctx: dict = None, macro_10y: dict = None) -> str:
    spec = get_style_spec(style)
    is_jp_t3 = is_jp_tier3_short_restricted(full_code, genre)
    hurst = float(ms.get("hurst", 0.50)); has_vwap = (cv > 0.0 and vwap_today > 0.0); below_vwap = bool(has_vwap and (cv < vwap_today))
    d_ctx, m10 = daily_ctx or {}, macro_10y or {}
    poc_10y, ma25_v, ma25_slope_up = float(m10.get("poc_10y_price", 0.0)), float(d_ctx.get("ma25", 0.0)), bool(d_ctx.get("ma25_slope_up", True))
    daily_clear_downtrend = bool(ma25_v > 0 and cv > 0 and (cv < ma25_v) and (not ma25_slope_up))
    strong_daily_weekly_bull = bool(d_ctx.get("bull_po", False) and (poc_10y <= 0.0 or cv <= 0.0 or cv >= poc_10y))

    if spec["allow_short"] and (not is_jp_t3) and (not (expect_pct >= 72.0 and (not daily_clear_downtrend))):
        bull_edge, bear_edge = compute_directional_edges(ofi_z, rsi, prev_trend_weak, hurst, upper_wick_pressure, lower_wick_support, rel_news_title=rel_news_title, rs_alpha=rs_alpha, below_vwap=below_vwap, daily_ctx=d_ctx, macro_10y=m10, cv=cv)
        if ((not has_vwap) or (cv < vwap_today)) and ofi_z <= -0.35 and (bear_edge >= bull_edge + 6.0) and bear_edge >= 14.0: return "Type-S1"
        if not strong_daily_weekly_bull:
            strong_bandwalk = bool(hurst >= 0.56 and ((not has_vwap) or (cv > vwap_today * 1.002)) and (lower_wick_support > upper_wick_pressure))
            if not strong_bandwalk and rsi >= 66.0 and upper_wick_pressure >= 38.0 and ((ofi_z <= 0.10) or (has_vwap and cv <= vwap_today * 1.003)) and (bear_edge >= bull_edge + 3.0) and bear_edge >= 11.0:
                return "Type-S2"

    if daily_clear_downtrend or expect_pct < 50.0: return "Type-E"
    is_good_news = bool(rel_news_title) and (not _has_bearish_news_keyword(rel_news_title)) and not (below_vwap and upper_wick_pressure >= 35.0)
    if is_good_news or ofi_z >= 0.55 or strong_daily_weekly_bull: return "Type-A"
    if pgap >= 0.8 or rsi >= 60.0 or d_ctx.get("is_52w_break", False): return "Type-B"
    if ms.get("kyle_stealth", 0) >= 56.0 or hurst >= 0.53: return "Type-C"
    if qm.get("q_tunnel", 0) >= 60.0: return "Type-D"
    return "Type-E"

def _build_beginner_guide_html(disp_name: str, style_title: str, q1: str, q2: str, q3: str, q4: str) -> str:
    return (
        f"<b>🔰 {html.escape(disp_name)} {html.escape(style_title)}</b><br>"
        f"<b>💡 1. なぜ今この銘柄に注目なのか？（やさしい現状解説）</b><br>{q1}<br>"
        f"<b>🛒 2. どうやって買えばいい？（失敗しない注文の出し方と理由）</b><br>{q2}<br>"
        f"<b>💰 3. どこで利益確定する？（欲張りすぎないコツ）</b><br>{q3}<br>"
        f"<b>🛡️ 4. もし予想と逆に下がったら？（資産を守る保険のかけ方）</b><br>{q4}"
    )

def select_dynamic_strategy(code: str, style: str, ofi_z: float, vpin: float, cvar95: float, rsi: float, lot_info: dict, pest_str: str, vwap_str: str, tp_str: str, sl_str: str, qm: dict, ms: dict, name: str = "", theme: str = "", rel_news_title: str = "", pgap: float = 0.0, expect_pct: float = 50.0, prev_trend_weak: bool = False, full_code: str = "", genre: str = "", upper_wick_pressure: float = 0.0, lower_wick_support: float = 0.0, cv: float = 0.0, vwap_today: float = 0.0, rs_alpha: float = 0.0, macro_10y: dict = None, daily_2y: dict = None) -> dict:
    spec = get_style_spec(style); pfx = spec["pfx"]
    sh = int(lot_info["shares"])
    if sh <= 0:
        part_sh, rem_sh, odd_note = 0, 0, "（発注不可：資金不足または100株単元未満・0株）"
    else:
        part_sh = max(1, int(round(sh * 0.35)))
        rem_sh = max(0, sh - part_sh)
        odd_note = "（※単元未満株・S株換算）" if lot_info.get("is_odd_lot") else ""
    disp_name = name or code
    m10, d2y = macro_10y or {}, daily_2y or {}
    m10_lbl, m10_poc_s, m10_cagr = str(m10.get("regime_10y_label", "10年大局中立")), str(m10.get("poc_10y_str", "-")), float(m10.get("cagr_10y", 0.0))
    d2y_lbl, d2y_ma5_s, d2y_ma25_s, d2y_ma75_s, d2y_ma200_s = str(d2y.get("regime_1d_label", "日足中立")), str(d2y.get("ma5_str", "-")), str(d2y.get("ma25_str", "-")), str(d2y.get("ma75_str", "-")), str(d2y.get("ma200_str", "-"))
    fc_eval = full_code or (f"{code}.T" if re.match(r"^[0-9]{3}[0-9A-Z]$", str(code)) else str(code))
    is_jp_s = ".T" in str(fc_eval).upper()
    tactic_type = determine_tactic_classification(fc_eval, genre, ofi_z, vpin, rsi, pgap, expect_pct, prev_trend_weak, qm, ms, rel_news_title=rel_news_title, style=style, upper_wick_pressure=upper_wick_pressure, lower_wick_support=lower_wick_support, cv=cv, vwap_today=vwap_today, rs_alpha=rs_alpha, daily_ctx=d2y, macro_10y=m10)

    def _adapt_market_session_terms(res_d: dict) -> dict:
        if is_jp_s:
            return res_d
        repls = [
            ("9:05〜11:00 前場集中・次バー始値約定 → 当日大引け完結", "寄付き15分後〜前場中盤・次バー始値約定 → 米国市場大引け完結"),
            ("9:05〜13:30 確定後次バー始値約定 → 14:30手仕舞い", "寄付き15分後〜引け1時間前 確定後次バー始値約定 → 引け前手仕舞い"),
            ("9:05〜11:00の前場トレンド時間帯", "寄付き15分後〜前場中盤のトレンド時間帯"),
            ("9:05〜11:00", "寄付き15分後〜前場中盤"),
            ("9:05〜13:30", "寄付き15分後〜引け1時間前"),
            ("14:30手仕舞い", "引け前手仕舞い"),
            ("14:30の手仕舞い時間", "引け前の手仕舞い時間"),
            ("14:30までに", "米国市場引け前までに"),
            ("大引け前15:15〜15:24の引け成行/指値", "米国市場大引け前の引け成行/指値"),
            ("大引け直前（15:15〜15:24）", "米国市場大引け前"),
            ("大引け前15:15〜15:24", "米国市場大引け前"),
            ("前場", "米国市場前半"),
            ("信用新規売り", "ショート新規売り"),
        ]
        for k_f in ("entry_mode", "algo_name", "risk_posture", "core_logic", "trade_duration", "step_plan", "beginner_html"):
            if k_f in res_d and isinstance(res_d[k_f], str):
                s_val = res_d[k_f]
                for old_s, new_s in repls:
                    s_val = s_val.replace(old_s, new_s)
                res_d[k_f] = s_val
        return res_d

    if tactic_type in ("Type-S1", "Type-S2") and spec["allow_short"]:
        is_s2 = (tactic_type == "Type-S2")
        s_tag = "過熱・上ヒゲ拒絶VWAP割れ" if is_s2 else "資金流出VWAP割れ順張り"
        return _adapt_market_session_terms({
            "style_name": pfx, "tf": spec["tf"], "side": "SHORT", "tactic_type": tactic_type,
            "entry_mode": f"【空売り】{s_tag}次バー始値＋35%利確",
            "algo_name": f"{'🟣' if is_s2 else '🔴'} [{pfx} / {tactic_type} 空売り] {s_tag}次バー始値空売り ＋ +1.3R 35%買い戻し型",
            "risk_posture": f"📉 空売り一括 <b>{sh:,}株</b> → +1.3Rで35%(<b>{part_sh:,}株</b>)利確＋次バー以降建値ロック{odd_note}",
            "core_logic": f"週足10年『{html.escape(m10_lbl)}』×日足2年『{html.escape(d2y_lbl)}』の抵抗帯を背に、5分足VWAP（{vwap_str}）割れの陰線確定後、次バー始値で空売り（SHORT）を実行し反落幅を収益化します。",
            "adj_shares": sh, "trade_duration": spec["dur"],
            "step_plan": f"① 【5分足VWAP割れ次バー始値空売り】9:05〜13:30に当日VWAP（<b>{vwap_str}</b>）または5本EMAを割り込む陰線確定後、次バー始値で<b>{sh:,}株</b>{odd_note}を一括信用新規売り（逆指値<b>{sl_str}</b>）。<br>② 【+1.3R 35%買い戻し＋建値ロック】損切り幅の1.3倍(+1.3R)到達で<b>{part_sh:,}株</b>を買い戻し利確、次バー以降に残り<b>{rem_sh:,}株</b>の逆指値を建値以下へロックして目標<b>{tp_str}</b>へ。",
            "beginner_html": _build_beginner_guide_html(
                disp_name, f"{spec['beg_title']}（空売り・下落狙い）",
                f"過去1ヶ月平均（MA25: <b>{html.escape(d2y_ma25_s)}</b>）や過去10年売買集中帯（<b>{html.escape(m10_poc_s)}</b>）の節目で買いの勢いが一服し、上値が重くなっている波です。",
                f"焦って成行売りせず、9:05〜13:30の間に今日の平均約定価格（<b>{vwap_str}</b>）を下に抜けて陰線が確定した次の足で<b>{sh:,}株</b>{odd_note}を信用新規売りします（高値掴みならぬ安値売り防止）。",
                f"利益が損切り幅の1.3倍（+1.3R）になったら、まず35%（<b>{part_sh:,}株</b>）を買い戻して利益を確定し、残玉65%（<b>{rem_sh:,}株</b>）で目標<b>{tp_str}</b>を狙います。",
                f"予想と逆に上がってしまった場合に備え、注文と同時に<b>{sl_str}</b>に買い戻しの逆指値（損切り予約）を入れ、損失拡大を確実に防ぎます。"
            )
        })

    if pfx == "スキャルピング":
        entry_mode = "【買い】前場OR15維持・5分足VWAP/5EMA押し目ブレイク"
        algo_name = f"🚀 [スキャルピング / {tactic_type} 買い] 前場9:05〜11:00集中・OR15安値維持＆5分足VWAP/5EMA押し目＋高値更新次バー始値型"
        risk_posture = f"⚡ 素早い回転売買 <b>{sh:,}株</b> → +1.3Rで35%(<b>{part_sh:,}株</b>)即利確＋建値ロック{odd_note}"
        core_logic = f"流動性と板の勢いが最も集中する前場（9:05〜11:00）に特化。OR15分安値を維持しつつ5分足VWAP（{vwap_str}）および5本EMAへの浅い押し目確認後、前バー高値を上抜く陽線確定の次バー始値で素早く約定します。"
        step_plan = f"① 【前場OR15維持・5分足押し目ブレイク】9:05〜11:00の前場トレンド時間帯に、OR15分安値を維持したまま5分足VWAP（<b>{vwap_str}</b>）または5本EMA付近で下げ止まり、前バー高値を上抜く陽線確定の次バー始値で<b>{sh:,}株</b>{odd_note}を素早く買い約定（逆指値<b>{sl_str}</b>）。<br>② 【+1.3R 35%利確＆当日大引け完結】ATR×0.45基準のタイトな損切り幅に対し+1.3R到達で即座に<b>{part_sh:,}株</b>を利確、残玉65%は建値ロックして目標<b>{tp_str}</b>を狙い、当日大引けまでに必ず手仕舞い。"
        q1 = f"直近の出来高と値動きの勢いが非常に活発で、過去1ヶ月平均（MA25: <b>{html.escape(d2y_ma25_s)}</b>）のトレンドに乗りながら短期資金が集中している強い波です。"
        q2 = f"最も動きが素直な前場（9:05〜11:00）に絞り、急騰への飛びつき（高値掴み）を避けてOR15分安値維持＆今日の平均価格（<b>{vwap_str}</b>）付近で反発した瞬間に<b>{sh:,}株</b>{odd_note}を指値・逆指値で素早く買います。"
        q3 = f"損切り幅の1.3倍（+1.3R）が出たらまず35%（<b>{part_sh:,}株</b>）を利確して心の余裕を作り、残り65%は建値に保険をかけて目標<b>{tp_str}</b>まで伸ばします。"
        q4 = f"勢いが止まって逆行したら一瞬で逃げるため、約定と同時に<b>{sl_str}</b>へ逆指値（自動損切り予約）を必ず設定し、その日のうちに必ず決済して翌日へ持ち越しません。"
    elif pfx == "デイトレード":
        entry_mode = "【買い】9:05〜13:30 OR15維持・VWAP押し目＋35%利確"
        algo_name = f"⚡ [デイトレード / {tactic_type} 買い] OR15分安値維持＆5分足VWAP押し目反発次バー始値 ＋ +1.3R 35%利確・14:30手仕舞い型"
        risk_posture = f"🚀 デイトレ一括 <b>{sh:,}株</b> → +1.3Rで35%(<b>{part_sh:,}株</b>)利確＋14:30手仕舞い{odd_note}"
        core_logic = f"週足10年『{html.escape(m10_lbl)}』×日足2年『{html.escape(d2y_lbl)}』の追い風を受け、9:05〜13:30の間にOR15分安値を維持しつつ5分足VWAP（{vwap_str}）への押し目反発＋前バー高値更新陽線確定の次バー始値で買い約定します。"
        step_plan = f"① 【9:05〜13:30 OR15維持＆5分足VWAP押し目待ち】朝イチの乱高下を見送り、9:05〜13:30にOR15分安値を維持したまま5分足VWAP（<b>{vwap_str}</b>）付近への押し目確認＋前バー高値更新陽線確定の次バー始値で<b>{sh:,}株</b>{odd_note}を買い約定（逆指値<b>{sl_str}</b>）。<br>② 【+1.3R 35%利確＆14:30手仕舞い】+1.3R到達で<b>{part_sh:,}株</b>を利確して建値ロック、目標<b>{tp_str}</b>を追いつつ14:30までに全決済してオーバーナイトリスクをゼロにします。"
        q1 = f"過去1ヶ月平均（MA25: <b>{html.escape(d2y_ma25_s)}</b>）および過去10年売買集中帯（<b>{html.escape(m10_poc_s)}</b>）を上回る上昇の波にあり、1日の中で素直な押し目買いが機能しやすい状態です。"
        q2 = f"高値掴みを防ぐため朝一番の飛びつき買いは我慢し、9:05〜13:30の間にOR15分安値を割っていないことと今日の平均約定価格（<b>{vwap_str}</b>）付近で反発したのを確認してから<b>{sh:,}株</b>{odd_note}を注文します。"
        q3 = f"目標は<b>{tp_str}</b>ですが、途中で損切り幅の1.3倍（+1.3R）の利益が出たらまず35%（<b>{part_sh:,}株</b>）を利確して利益を確保し、残り65%を14:30の手仕舞い時間まで伸ばします。"
        q4 = f"予想に反して平均価格を割り込み<b>{sl_str}</b>まで下がった場合は、逆指値（自動損切り保険）で一度撤退し、損失を限定して次のチャンスに資金を残します。"
    elif pfx == "スイングトレード":
        entry_mode = "【買い】日足MA25・MA5押し目確定翌営業日始値（数日〜2週間保有）"
        algo_name = f"📈 [スイングトレード / {tactic_type} 買い] 日足25日・5日移動平均線押し目反発＋最大10営業日トレンド追従型"
        risk_posture = f"📈 スイング保有 <b>{sh:,}株</b> → +1.3Rで35%(<b>{part_sh:,}株</b>)利確＋逆指値トレール{odd_note}"
        core_logic = f"日足25日移動平均線（{html.escape(d2y_ma25_s)}）の上向きトレンドおよび75日線（{html.escape(d2y_ma75_s)}）支持を軸に、日足終値がMA5（{html.escape(d2y_ma5_s)}）またはMA25付近へ押し目形成後の陽線確定翌営業日始値で買い約定し、数日〜2週間（最大10営業日）の波を捉えます。"
        step_plan = f"① 【日足MA25・MA5押し目確定＆翌朝寄付き/15:15〜15:24エントリー】日足チャートで25日線（<b>{html.escape(d2y_ma25_s)}</b>）または5日線（<b>{html.escape(d2y_ma5_s)}</b>）付近での下値支持と陽線確定を確認後、翌営業日の寄付き（または大引け前15:15〜15:24の引け成行/指値）で<b>{sh:,}株</b>{odd_note}を買い約定（逆指値<b>{sl_str}</b>）。<br>② 【数日〜2週間保有＆逆指値管理】最大10営業日を上限に保有し、+1.3R到達で<b>{part_sh:,}株</b>を分割利確・翌営業日以降に残り<b>{rem_sh:,}株</b>の逆指値を買値以上へ引き上げて目標<b>{tp_str}</b>を狙います。"
        q1 = f"過去1ヶ月平均（25日移動平均線: <b>{html.escape(d2y_ma25_s)}</b>）が上向きで、過去10年売買集中帯（<b>{html.escape(m10_poc_s)}</b>）も下支えしており、数日〜2週間かけてじわじわ上昇する中期トレンドの波に乗っています。"
        q2 = f"日中ずっと画面を見る必要はありません。日足で5日線（<b>{html.escape(d2y_ma5_s)}</b>）や25日線（<b>{html.escape(d2y_ma25_s)}</b>）付近まで押して陽線が出た翌朝の寄付き、または大引け直前（15:15〜15:24）に<b>{sh:,}株</b>{odd_note}を落ち着いて買います（急騰日の高値飛びつき厳禁）。"
        q3 = f"数日〜2週間かけて目標<b>{tp_str}</b>を目指します。途中で損切り幅の1.3倍（+1.3R）が出たら35%（<b>{part_sh:,}株</b>）を先に利確しておくと、残り65%は「負けない状態」でゆったり大きな値幅を狙えます。"
        q4 = f"寝ている間のニュース等で急落しても資産を守れるよう、買ったら必ず<b>{sl_str}</b>（25日線や直近5日安値割れ水準）に逆指値（損切り予約）を入れておき、塩漬けを絶対に防ぎます。"
    else:
        tranche1_sh = 0 if sh <= 0 else (max(1, (part_sh // 100) * 100) if (is_jp_s and sh >= 200) else part_sh)
        tranche2_sh = max(0, sh - tranche1_sh)
        entry_mode = "【買い】週足10年POC・日足75/200日線基準 2回分割時間分散買い"
        algo_name = f"💎 [バイ＆ホールド / {tactic_type} 買い] 週足10年POC×日足75/200日線サポート・2回分割時間分散中長期保有型"
        risk_posture = f"💎 2回分割買い 計<b>{sh:,}株</b>（1回目<b>{tranche1_sh:,}株</b>＋2回目<b>{tranche2_sh:,}株</b>）＋広め損切り{odd_note}"
        core_logic = f"過去10年週足の最大出来高価格帯POC（{html.escape(m10_poc_s)}・10年CAGR {m10_cagr:+.1f}%）と日足75日線（{html.escape(d2y_ma75_s)}）・200日線（{html.escape(d2y_ma200_s)}）の岩盤サポート帯を基準に、資金を2回に分けて時間分散エントリーし最大20営業日〜中長期で資産成長を狙います。"
        step_plan = f"① 【2回に分ける分割買い（時間分散）】週足10年POC（<b>{html.escape(m10_poc_s)}</b>）や日足75日線（<b>{html.escape(d2y_ma75_s)}</b>）・200日線（<b>{html.escape(d2y_ma200_s)}</b>）の支持帯反発を確認後、まず1回目として<b>{tranche1_sh:,}株</b>{odd_note}を翌営業日始値で買い、数日〜1週間後の押し目確認時に残り<b>{tranche2_sh:,}株</b>を追加して平均取得単価を平準化します。<br>② 【広い損切り設定と中長期保有】一時的なノイズで振り落とされないようATR×2.5基準の広い逆指値（<b>{sl_str}</b>）を設定し、+1.3R到達で35%利確＋建値ロックを行いながら目標<b>{tp_str}</b>（最大20営業日・中長期トレンド継続）を保有します。"
        q1 = f"過去10年間の年率成長率（CAGR <b>{m10_cagr:+.1f}%</b>）と10年分の売買が最も集中した岩盤ライン（<b>{html.escape(m10_poc_s)}</b>）、さらに過去3ヶ月〜1年平均（75日線 <b>{html.escape(d2y_ma75_s)}</b> / 200日線 <b>{html.escape(d2y_ma200_s)}</b>）に支えられた王道の中長期上昇トレンドです。"
        q2 = f"一度に全額を買うと高値掴みのリスクがあるため、予算を2回に分ける「時間分散買い」を行います。まず1回目に<b>{tranche1_sh:,}株</b>{odd_note}を買い、数日〜1週間後に相場が落ち着いたタイミングで残り<b>{tranche2_sh:,}株</b>を買い増します。"
        q3 = f"中長期の大きな波で目標<b>{tp_str}</b>を狙います。株価が大きく伸びて損切り幅の1.3倍（+1.3R）の含み益になったら35%（<b>{part_sh:,}株</b>）を利確し、残りは買値に逆指値を移して安心して長期保有を続けます。"
        q4 = f"日々の小さな上下動で慌てて売らないよう、通常より広めの<b>{sl_str}</b>（直近20日安値や200日線割れ水準）に逆指値（資産防衛の保険）を設定し、大局トレンドが崩れた場合のみ一度撤退します。"

    return _adapt_market_session_terms({
        "style_name": pfx, "tf": spec["tf"], "side": "LONG", "tactic_type": tactic_type,
        "entry_mode": entry_mode, "algo_name": algo_name, "risk_posture": risk_posture,
        "core_logic": core_logic, "adj_shares": sh, "trade_duration": spec["dur"], "step_plan": step_plan,
        "beginner_html": _build_beginner_guide_html(disp_name, spec["beg_title"], q1, q2, q3, q4)
    })

def _parse_hhmm_to_minutes(hm_str: str):
    if not hm_str or ":" not in str(hm_str):
        return None
    try:
        parts = str(hm_str).strip().split(":")
        hh, mm = int(parts[0]), int(parts[1])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    except Exception:
        pass
    return None

def _build_historical_daily_slice_ctx(df_daily_clean: pd.DataFrame, prev_d: str, fallback_close: float, full_code: str = "", df_weekly_clean: pd.DataFrame = None) -> dict:
    default_ctx = {"ma5": fallback_close, "ma25": fallback_close, "ma75": fallback_close, "ma200": fallback_close, "ma25_slope_up": True, "bull_po": False, "bear_po": False, "macd_hist": 0.0, "pos_52w_pct": 50.0, "daily_atr14": fallback_close * 0.015, "prev_trend_weak": False, "poc_10y_price": 0.0, "pos_10y_pct": 50.0, "ma200w_dev_pct": 0.0, "hvn_wall_price": 0.0, "daily_trend_score": 50.0, "long_10y_score": 50.0, "has_data": False}
    if df_daily_clean is None or df_daily_clean.empty: return default_ctx
    d_arr = df_daily_clean["_d_str"].to_numpy()
    pos_d = int(np.searchsorted(d_arr, prev_d, side="right"))
    if pos_d <= 0: return default_ctx
    sub = df_daily_clean.iloc[:pos_d]
    h, l, c = [np.asarray(sub[col].values, dtype=float).reshape(-1) for col in ["High", "Low", "Close"]]
    v = np.asarray(sub["Volume"].values, dtype=float).reshape(-1) if "Volume" in sub.columns else np.ones_like(c)
    px = float(c[-1])
    ma5, ma25, ma75, ma200 = [float(np.mean(c[-min(k, len(c)):])) for k in (5, 25, 75, 200)]
    ma25_slope_up = bool(ma25 >= (float(np.mean(c[-min(30, len(c)):-5])) if len(c) >= 10 else ma25))
    bull_po = bool((px > ma5 > ma25 > ma75) and ma25_slope_up)
    bear_po = bool((px < ma5 < ma25 < ma75) and (not ma25_slope_up))
    c_s = pd.Series(c); macd_s = c_s.ewm(span=12, adjust=False).mean() - c_s.ewm(span=26, adjust=False).mean()
    macd_hist = float((macd_s - macd_s.ewm(span=9, adjust=False).mean()).iloc[-1])
    n_52w = min(252, len(c)); hi_52w, lo_52w = float(np.max(h[-n_52w:])), float(np.min(l[-n_52w:]))
    pos_52w_pct = float(np.clip(((px - lo_52w) / max(hi_52w - lo_52w, 1e-4)) * 100.0, 0.0, 100.0))

    h_vp, l_vp, c_vp, v_vp = h[-n_52w:], l[-n_52w:], c[-n_52w:], np.maximum(v[-n_52w:], 1.0)
    vp_bins = np.linspace(lo_52w, hi_52w + 1e-4, 21)
    vp_typ = (h_vp + l_vp + c_vp) / 3.0
    vp_hist = np.bincount(np.clip(np.digitize(vp_typ, vp_bins) - 1, 0, 19), weights=v_vp, minlength=20)
    vp_mean_vol = max(float(np.mean(vp_hist)), 1e-8)
    zone_lo, zone_hi = px * 1.01, px * 1.06
    above_bin_indices = [bi for bi in range(20) if vp_bins[bi + 1] >= zone_lo and vp_bins[bi] <= zone_hi]
    hvn_wall_price = 0.0
    if above_bin_indices:
        hvn_candidates = [bi for bi in above_bin_indices if float(vp_hist[bi]) >= vp_mean_vol * 1.8]
        if hvn_candidates:
            first_hvn_bin = min(hvn_candidates)
            raw_wall = max(float(vp_bins[first_hvn_bin]), px * 1.005)
            hvn_wall_price = round_to_tse_tick(raw_wall, full_code, "nearest") if full_code else raw_wall

    prev_c = np.roll(c, 1); prev_c[0] = c[0]; tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    daily_atr14 = max(float(np.mean(tr[-min(14, len(tr)):])), px * 0.0115)
    prev_trend_weak = bool(px < ma25 * 0.992) if len(c) >= 5 else False

    try:
        prev_d_minus_7 = (datetime.strptime(prev_d[:10], "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")
    except Exception:
        prev_d_minus_7 = prev_d
    w_sub = None
    if df_weekly_clean is not None and not df_weekly_clean.empty and "_w_str" in df_weekly_clean.columns:
        w_arr = df_weekly_clean["_w_str"].to_numpy()
        pos_w = int(np.searchsorted(w_arr, prev_d_minus_7, side="right"))
        if pos_w > 0:
            w_sub = df_weekly_clean.iloc[:pos_w]
    if w_sub is not None and len(w_sub) >= 4:
        wh, wl, wc = [np.asarray(w_sub[col].values, dtype=float).reshape(-1) for col in ["High", "Low", "Close"]]
        wv = np.asarray(w_sub["Volume"].values, dtype=float).reshape(-1) if "Volume" in w_sub.columns else np.ones_like(wc)
        hi_10y, lo_10y = float(np.max(wh)), float(np.min(wl)); pos_10y_pct = float(np.clip(((px - lo_10y) / max(hi_10y - lo_10y, 1e-4)) * 100.0, 0.0, 100.0))
        bins = np.linspace(lo_10y, hi_10y + 1e-4, 16); vol_profile = np.bincount(np.clip(np.digitize((wh + wl + wc) / 3.0, bins) - 1, 0, 14), weights=np.maximum(wv, 1.0), minlength=15)
        poc_bin = int(np.argmax(vol_profile)); poc_raw = float((bins[poc_bin] + bins[poc_bin + 1]) * 0.5)
        poc_10y_price = round_to_tse_tick(poc_raw, full_code, "nearest") if full_code else poc_raw
        ma200w = float(np.mean(wc[-min(200, len(wc)):])); ma200w_dev_pct = float(((px - ma200w) / max(ma200w, 1e-4)) * 100.0)
    else:
        hi_hist, lo_hist = float(np.max(h)), float(np.min(l)); pos_10y_pct = float(np.clip(((px - lo_hist) / max(hi_hist - lo_hist, 1e-4)) * 100.0, 0.0, 100.0))
        bins = np.linspace(lo_hist, hi_hist + 1e-4, 16); vol_profile = np.bincount(np.clip(np.digitize((h + l + c) / 3.0, bins) - 1, 0, 14), weights=np.maximum(v, 1.0), minlength=15)
        poc_bin = int(np.argmax(vol_profile)); poc_raw = float((bins[poc_bin] + bins[poc_bin + 1]) * 0.5)
        poc_10y_price = round_to_tse_tick(poc_raw, full_code, "nearest") if full_code else poc_raw
        ma200w_dev_pct = float(((px - ma200) / max(ma200, 1e-4)) * 100.0)

    po_pts_s = 16.0 if bull_po else (-16.0 if bear_po else (8.0 if (px >= ma25 and ma25_slope_up) else (-7.0 if px < ma25 else 0.0)))
    macd_pts_s = 4.0 if macd_hist > 0 else -3.0
    w52_pts_s = 10.0 if pos_52w_pct >= 88.0 else (5.0 if pos_52w_pct >= 65.0 else (-6.0 if pos_52w_pct <= 22.0 else 0.0))
    ma200_pts_s = 6.0 if px >= ma200 else -5.0
    daily_trend_score_s = float(np.clip(50.0 + po_pts_s + macd_pts_s + w52_pts_s + ma200_pts_s, 10.0, 99.0))

    poc_pts_l = 10.0 if (poc_10y_price <= 0.0 or px >= poc_10y_price) else -6.0
    pos_pts_l = 14.0 if pos_10y_pct >= 88.0 else (8.0 if pos_10y_pct >= 65.0 else (10.0 if (pos_10y_pct <= 28.0 and (poc_10y_price <= 0.0 or px >= poc_10y_price * 0.96)) else 0.0))
    ma200w_pts_l = 8.0 if ma200w_dev_pct >= 0.0 else -6.0
    long_10y_score_s = float(np.clip(48.0 + poc_pts_l + pos_pts_l + ma200w_pts_l, 10.0, 99.0))

    return {"ma5": ma5, "ma25": ma25, "ma75": ma75, "ma200": ma200, "ma25_slope_up": ma25_slope_up, "bull_po": bull_po, "bear_po": bear_po, "macd_hist": macd_hist, "pos_52w_pct": pos_52w_pct, "daily_atr14": daily_atr14, "prev_trend_weak": prev_trend_weak, "poc_10y_price": poc_10y_price, "pos_10y_pct": pos_10y_pct, "ma200w_dev_pct": ma200w_dev_pct, "hvn_wall_price": hvn_wall_price, "daily_trend_score": daily_trend_score_s, "long_10y_score": long_10y_score_s, "has_data": True}

def record_and_verify_daily_Forward_test(df: pd.DataFrame, full_code: str, strat: dict, pest: float, vwap20: float, tpv: float, slv: float, shares: int, style: str, total_capital: float = 1000000.0, risk_tolerance_pct: float = 2.0, shared_ledger: dict = None, save_db: bool = True, genre: str = "", daily_2y: dict = None, macro_10y: dict = None, active_boosts: tuple = ("core_inst", "core_mom", "core_vol"), dirty_out: list = None) -> dict:
    is_jp = ".T" in full_code; now_dt = now_market(is_jp); today_str = now_dt.strftime("%Y-%m-%d"); today_utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%d"); is_market_open = _is_market_unconfirmed_now(is_jp)
    if df is not None and not df.empty and full_code:
        if ("_trade_date" not in df.columns) or ("_bar_hm" not in df.columns) or (not df.index.is_monotonic_increasing):
            df_norm_ft = normalize_ohlcv_df(df, min_rows=5, full_code=full_code)
            if df_norm_ft is not None:
                df = df_norm_ft
    combat_prof = get_ticker_combat_profile(full_code, genre)
    BASE_COST_RATE, max_gu_limit = float(combat_prof["cost_rate"]), float(combat_prof["max_gu_limit"])
    is_tier3_small = is_jp_tier3_short_restricted(full_code, genre, combat_prof)
    spec = get_style_spec(style); st_p, max_hold_days = spec["pfx"], int(spec["max_hold_days"])
    tactic_type = strat.get("tactic_type", "Type-E"); entry_mode = strat.get("entry_mode", "確定後次バー始値一括約定")
    plan_entry_price = round_to_tse_tick(float(vwap20 if tactic_type != "Type-D" else pest), full_code, "nearest")

    d2y, m10 = daily_2y or {}, macro_10y or {}
    df_daily_clean, df_weekly_clean, daily_rs_alpha_map = d2y.get("df_daily_clean"), m10.get("df_weekly_clean"), d2y.get("daily_rs_alpha_map", {})
    if spec["tf"] == "1d" and (df_daily_clean is None or len(df_daily_clean) < 35):
        empty_res = {
            "currency": "JPY" if is_jp else "USD",
            "win_count": 0, "lose_count": 0, "scratch_count": 0, "total_days": 0, "notrade_count": 0,
            "verified_span_days": 0, "actual_win_rate": 0.0, "decisive_win_rate": 0.0,
            "profit_factor": 0.0, "profit_factor_r": 0.0, "profit_factor_yen": 0.0,
            "sqn": 0.0, "avg_r": 0.0, "avg_win_r": 0.0, "avg_lose_r": 0.0,
            "max_dd_pct": 0.0, "sharpe_r": 0.0, "sortino_r": 0.0,
            "total_profit_yen": 0.0, "total_profit_native": 0.0,
            "daily_r_map": {}, "data_status": "INSUFFICIENT_1D",
            "notrade_breakdown": {"1Dデータ不足(<35日)": 1},
            "latest_result": {"date": today_str, "entry_hm": "-", "plan_short": f"{tactic_type}({entry_mode[:10]})", "entry_str": fmt_px(plan_entry_price, is_jp, full_code), "exit_str": "-", "outcome": "⚪ 日足データ不足(<35日)・検証対象外", "result_category": "NOTRADE", "is_win": None, "return_pct": 0.0, "r_mult": 0.0, "profit_val": 0.0, "hold_days": 1},
            "history_rows": [],
        }
        return empty_res

    active_set = set(active_boosts or ("core_vol", "core_inst", "core_mom"))
    if not active_set:
        active_set = {"core_vol", "core_inst", "core_mom"}
    boosts_key = "_".join(sorted([str(b) for b in active_set]))
    core_tag_1d = "".join([("V" if "core_vol" in active_set else ""), ("I" if "core_inst" in active_set else ""), ("M" if "core_mom" in active_set else "")])
    ledger_key = f"{full_code}__{st_p}__{boosts_key}"
    if shared_ledger is not None:
        ledger = shared_ledger if isinstance(shared_ledger, dict) else {}
        with _DB_LOCK:
            existing_sl = ledger.get(ledger_key)
            if not isinstance(existing_sl, dict):
                existing_sl = load_single_fwd_ledger(ledger_key)
            stock_ledger = {"signals": dict(existing_sl.get("signals", {})), "verified": dict(existing_sl.get("verified", {})), "algo_ver": existing_sl.get("algo_ver", "")} if isinstance(existing_sl, dict) else {"signals": {}, "verified": {}, "algo_ver": ""}
    else:
        ledger = {}
        existing_sl = load_single_fwd_ledger(ledger_key)
        stock_ledger = {"signals": dict(existing_sl.get("signals", {})), "verified": dict(existing_sl.get("verified", {})), "algo_ver": existing_sl.get("algo_ver", "")} if isinstance(existing_sl, dict) else {"signals": {}, "verified": {}, "algo_ver": ""}

    ALGO_VERSION_TAG = "QWM37_EXIT_RELAX_V1"
    ledger_mutated = False
    if stock_ledger.get("algo_ver") != ALGO_VERSION_TAG:
        stock_ledger["verified"], stock_ledger["algo_ver"] = {}, ALGO_VERSION_TAG
        ledger_mutated = True

    PARTIAL_RATIO, REMAINING_RATIO, BASE_LOT = 0.35, 0.65, (100 if is_jp else 1)
    unconf_dates = set()

    if spec["tf"] == "1d" and df_daily_clean is not None and len(df_daily_clean) >= 35:
        d_dates = sorted(df_daily_clean["_d_str"].unique().tolist())
        d_date_to_idx = {d_s: idx_d for idx_d, d_s in enumerate(d_dates)}
        latest_d_date = d_dates[-1] if d_dates else today_str
        unconf_dates = {today_str, today_utc_str, latest_d_date} if is_market_open else set()
        if unconf_dates:
            for k_v, v_rec in list(stock_ledger["verified"].items()):
                if k_v in unconf_dates or v_rec.get("exit_date", k_v) in unconf_dates:
                    del stock_ledger["verified"][k_v]
                    ledger_mutated = True
        new_sig_1d = {"date": today_str, "entry_type": entry_mode, "tactic_type": tactic_type, "plan_entry_price": round(plan_entry_price, 4), "tp_val": round(float(tpv), 4), "sl_val": round(float(slv), 4), "style": style}
        if stock_ledger["signals"].get(today_str) != new_sig_1d:
            stock_ledger["signals"][today_str] = new_sig_1d
            ledger_mutated = True
        try:
            next_free_idx = 0
            start_i = max(25, len(d_dates) - 55)
            for idx_prev in range(start_i, len(d_dates) - 1):
                entry_idx = idx_prev + 1
                prev_d, entry_d = d_dates[idx_prev], d_dates[entry_idx]
                if entry_d in unconf_dates:
                    continue
                if entry_d in stock_ledger["verified"]:
                    v_rec_chk = stock_ledger["verified"].get(entry_d)
                    if isinstance(v_rec_chk, dict) and v_rec_chk.get("result_category") != "NOTRADE":
                        ex_d_chk = str(v_rec_chk.get("exit_date") or "")
                        if ex_d_chk in d_date_to_idx:
                            next_free_idx = max(next_free_idx, d_date_to_idx[ex_d_chk] + 1)
                    continue
                if entry_idx < next_free_idx:
                    stock_ledger["verified"][entry_d] = {"date": entry_d, "entry_date": entry_d, "entry_hm": "09:00", "exit_date": entry_d, "hold_days": 1, "signal_date": prev_d, "plan_short": "-", "entry_price": 0.0, "exit_price": 0.0, "entry_str": "-", "exit_str": "保有中", "outcome": "⚪ 既存建玉保有中のため重複見送り (IN POSITION)", "result_category": "NOTRADE", "notrade_reason_code": "保有中重複", "is_win": None, "return_pct": 0.0, "r_mult": 0.0, "base_100_profit": 0.0}
                    ledger_mutated = True
                    continue
                sub_prev = df_daily_clean[df_daily_clean["_d_str"] <= prev_d]
                if len(sub_prev) < 25: continue
                p_close, p_open, p_high, p_low = float(sub_prev["Close"].iloc[-1]), float(sub_prev["Open"].iloc[-1]), float(sub_prev["High"].iloc[-1]), float(sub_prev["Low"].iloc[-1])
                hist_ctx = _build_historical_daily_slice_ctx(df_daily_clean, prev_d, p_close, full_code=full_code, df_weekly_clean=df_weekly_clean)
                ma5_p, ma25_p, ma75_p, ma200_p = hist_ctx["ma5"], hist_ctx["ma25"], hist_ctx["ma75"], hist_ctx["ma200"]
                poc_10y_p, p_atr, hvn_wall_1d = hist_ctx["poc_10y_price"], hist_ctx["daily_atr14"], float(hist_ctx.get("hvn_wall_price", 0.0))

                sp_c = sub_prev["Close"].values.astype(float)
                sp_h = sub_prev["High"].values.astype(float)
                sp_l = sub_prev["Low"].values.astype(float)
                sp_v = np.maximum(sub_prev["Volume"].values.astype(float), 1.0)
                ma20_p = float(np.mean(sp_c[-20:]))
                std5_r = float(np.std(sp_c[-5:])) / max(float(np.mean(sp_c[-5:])), 1e-4)
                std20_r = float(np.std(sp_c[-20:])) / max(ma20_p, 1e-4)
                core_vol_1d_ok = bool((std5_r >= std20_r * 0.45) or (p_close >= ma20_p * 0.985))
                clv_5d = (2.0 * sp_c[-5:] - sp_h[-5:] - sp_l[-5:]) / np.maximum(sp_h[-5:] - sp_l[-5:], 1e-4)
                lw_ratio = (min(p_open, p_close) - p_low) / max(p_high - p_low, 1e-4)
                uw_ratio = (p_high - max(p_open, p_close)) / max(p_high - p_low, 1e-4)
                core_inst_1d_ok = bool((float(np.mean(clv_5d)) >= -0.25) or (lw_ratio >= uw_ratio))
                ret_5d_ok = bool(p_close >= float(sp_c[-6])) if len(sp_c) >= 6 else False
                core_mom_1d_ok = bool((float(sp_v[-1]) >= float(np.mean(sp_v[-20:])) * 0.75) or ret_5d_ok)

                selected_checks = []
                if "core_vol" in active_set: selected_checks.append(core_vol_1d_ok)
                if "core_inst" in active_set: selected_checks.append(core_inst_1d_ok)
                if "core_mom" in active_set: selected_checks.append(core_mom_1d_ok)
                if not selected_checks:
                    selected_checks = [core_vol_1d_ok, core_inst_1d_ok, core_mom_1d_ok]
                need_cnt = 1 if len(selected_checks) == 1 else (1 if len(selected_checks) == 2 else 2)
                core_ok_1d = (sum(1 for fl in selected_checks if fl) >= need_cnt)

                if st_p == "スイングトレード":
                    trend_ok = bool((hist_ctx["ma25_slope_up"] and p_close >= ma25_p * 0.985) or (p_close >= ma75_p))
                    pullback_ok = bool((p_low <= ma5_p * 1.012) or (p_low <= ma25_p * 1.015))
                    bull_candle_ok = bool((p_close > p_open) and (p_close >= ma5_p * 0.992))
                    sig_ok = trend_ok and pullback_ok and bull_candle_ok and core_ok_1d
                    plan_lbl = f"スイング(MA5/25押し目)[{core_tag_1d}]"
                else:
                    support_ok = bool((poc_10y_p > 0 and p_close >= poc_10y_p * 0.985) or (p_close >= ma75_p * 0.985) or (p_close >= ma200_p * 0.985))
                    rebound_ok = bool((p_low <= max(ma75_p, ma200_p, poc_10y_p) * 1.025) and (p_close > p_open))
                    sig_ok = support_ok and rebound_ok and core_ok_1d
                    plan_lbl = f"バイ&ホールド(支持帯反発)[{core_tag_1d}]"

                hold_dates = d_dates[idx_prev + 1 : idx_prev + 1 + max_hold_days]
                span_d = df_daily_clean[df_daily_clean["_d_str"].isin(hold_dates)]
                if span_d.empty: continue
                if not sig_ok:
                    stock_ledger["verified"][entry_d] = {"date": entry_d, "entry_date": entry_d, "entry_hm": "09:00", "exit_date": entry_d, "hold_days": 1, "signal_date": prev_d, "plan_short": plan_lbl, "entry_price": round(p_close, 4), "exit_price": round(p_close, 4), "entry_str": f"待機 {fmt_px(p_close, is_jp, full_code)}", "exit_str": "未約定", "outcome": "⚪ 日足押し目/支持/コア条件未到達・見送り (NO TRADE)", "result_category": "NOTRADE", "notrade_reason_code": "トリガー未達", "is_win": None, "return_pct": 0.0, "r_mult": 0.0, "base_100_profit": 0.0}
                    ledger_mutated = True
                    continue

                look_lb = 5 if st_p == "スイングトレード" else 20
                rec_lows = sub_prev["Low"].values[-look_lb:].astype(float)
                entry_px = apply_unfavorable_tick_slip(float(span_d["Open"].iloc[0]), full_code, is_long_entry_or_short_exit=True)
                if entry_px <= 0 or not math.isfinite(entry_px):
                    stock_ledger["verified"][entry_d] = {"date": entry_d, "entry_date": entry_d, "entry_hm": "09:00", "exit_date": entry_d, "hold_days": 1, "signal_date": prev_d, "plan_short": plan_lbl, "entry_price": 0.0, "exit_price": 0.0, "entry_str": "-", "exit_str": "未約定", "outcome": "⚪ 始値データ異常(<=0)・見送り (NO TRADE)", "result_category": "NOTRADE", "notrade_reason_code": "始値異常", "is_win": None, "return_pct": 0.0, "r_mult": 0.0, "base_100_profit": 0.0}
                    ledger_mutated = True
                    continue
                sl_d, tp_d = compute_style_tp_sl_deltas(entry_px, p_atr, False, style, combat_prof, full_code, recent_lows=rec_lows)
                eff_tp = round_to_tse_tick(entry_px + tp_d, full_code, "ceil")
                if hvn_wall_1d > entry_px and eff_tp > hvn_wall_1d:
                    hvn_cap_1d = round_to_tse_tick(hvn_wall_1d * 0.995, full_code, "floor")
                    if hvn_cap_1d <= entry_px:
                        stock_ledger["verified"][entry_d] = {"date": entry_d, "entry_date": entry_d, "entry_hm": "09:00", "exit_date": entry_d, "hold_days": 1, "signal_date": prev_d, "plan_short": plan_lbl, "entry_price": round(entry_px, 4), "exit_price": round(entry_px, 4), "entry_str": f"待機 {fmt_px(entry_px, is_jp, full_code)}", "exit_str": "未約定", "outcome": "⚪ 直上HVN壁により上値余地不足・見送り", "result_category": "NOTRADE", "notrade_reason_code": "HVN壁", "is_win": None, "return_pct": 0.0, "r_mult": 0.0, "base_100_profit": 0.0}
                        ledger_mutated = True
                        continue
                    eff_tp = min(eff_tp, hvn_cap_1d)
                eff_sl = round_to_tse_tick(max(entry_px - sl_d, entry_px * 0.5), full_code, "floor")
                raw_half_1d = entry_px + sl_d * 1.3
                half_trig_px = round_to_tse_tick(min(raw_half_1d, entry_px + max(eff_tp - entry_px, 0.0) * 0.65) if eff_tp > entry_px else raw_half_1d, full_code, "ceil")
                half_done, half_px, half_day_idx, half_date_act = False, 0.0, -1, ""
                highest_high_1d = entry_px
                pending_be, outcome, result_cat, exit_px, final_exit_px_raw, exit_date_act, hold_days_act, realized_ret, r_mult = None, "", "NOTRADE", 0.0, 0.0, entry_d, 1, 0.0, 0.0

                for d_i in range(len(span_d)):
                    row_d = span_d.iloc[d_i]
                    cur_d_str = str(row_d["_d_str"])
                    do, dh, dl, dc = float(row_d["Open"]), float(row_d["High"]), float(row_d["Low"]), float(row_d["Close"])
                    if pending_be is not None and d_i > half_day_idx:
                        eff_sl = max(eff_sl, pending_be); pending_be = None
                    if half_done and d_i > half_day_idx:
                        be_floor_1d = round_to_tse_tick(entry_px * (1.0 + BASE_COST_RATE + 0.001), full_code, "ceil")
                        trail_cand_1d = round_to_tse_tick(highest_high_1d - p_atr * 1.2, full_code, "floor")
                        eff_sl = max(eff_sl, be_floor_1d, trail_cand_1d)
                    if d_i > 0 and do <= eff_sl:
                        sl_fill = apply_unfavorable_tick_slip(min(do, eff_sl), full_code, False)
                        final_exit_px_raw = sl_fill
                        exit_px = (PARTIAL_RATIO * half_px + REMAINING_RATIO * sl_fill) if half_done else sl_fill
                        realized_ret = ((PARTIAL_RATIO * ((half_px - entry_px) / entry_px) + REMAINING_RATIO * ((sl_fill - entry_px) / entry_px)) - BASE_COST_RATE) if half_done else (((sl_fill - entry_px) / entry_px) - BASE_COST_RATE)
                        exit_date_act, hold_days_act = cur_d_str, d_i + 1
                        r_mult = realized_ret / max(sl_d / entry_px, 0.005)
                        outcome, result_cat = (f"⭕ [買い]35%利確後トレール完遂 (+{r_mult:.2f}R) [{hold_days_act}日保有] (WIN)", "WIN") if r_mult >= 0.15 else (f"⚖️ [買い]建値撤退 ({r_mult:+.2f}R) [{hold_days_act}日保有] (SCRATCH)", "SCRATCH") if r_mult > -0.15 else (f"🛡️ [買い]逆指値損切 ({r_mult:.2f}R) [{hold_days_act}日保有] (LOSE)", "LOSE")
                        break
                    if dl <= eff_sl:
                        sl_fill = apply_unfavorable_tick_slip(eff_sl, full_code, False)
                        final_exit_px_raw = sl_fill
                        exit_px = (PARTIAL_RATIO * half_px + REMAINING_RATIO * sl_fill) if half_done else sl_fill
                        realized_ret = ((PARTIAL_RATIO * ((half_px - entry_px) / entry_px) + REMAINING_RATIO * ((sl_fill - entry_px) / entry_px)) - BASE_COST_RATE) if half_done else (((sl_fill - entry_px) / entry_px) - BASE_COST_RATE)
                        exit_date_act, hold_days_act = cur_d_str, d_i + 1
                        r_mult = realized_ret / max(sl_d / entry_px, 0.005)
                        outcome, result_cat = (f"⭕ [買い]35%利確後トレール完遂 (+{r_mult:.2f}R) [{hold_days_act}日保有] (WIN)", "WIN") if r_mult >= 0.15 else (f"⚖️ [買い]建値撤退 ({r_mult:+.2f}R) [{hold_days_act}日保有] (SCRATCH)", "SCRATCH") if r_mult > -0.15 else (f"🛡️ [買い]逆指値損切 ({r_mult:.2f}R) [{hold_days_act}日保有] (LOSE)", "LOSE")
                        break
                    if dh >= eff_tp:
                        tp_fill = max(do, eff_tp) if (d_i > 0 and do >= eff_tp) else eff_tp
                        if not half_done:
                            half_done = True; half_date_act = cur_d_str
                            half_px = min(max(do, half_trig_px) if (d_i > 0 and do >= half_trig_px) else half_trig_px, tp_fill)
                        final_exit_px_raw = tp_fill
                        exit_px = PARTIAL_RATIO * half_px + REMAINING_RATIO * tp_fill
                        realized_ret = (PARTIAL_RATIO * ((half_px - entry_px) / entry_px) + REMAINING_RATIO * ((tp_fill - entry_px) / entry_px)) - BASE_COST_RATE
                        exit_date_act, hold_days_act = cur_d_str, d_i + 1
                        r_mult = realized_ret / max(sl_d / entry_px, 0.005)
                        outcome, result_cat = f"⭕ [買い]35%分割＋目標到達完遂 (+{r_mult:.2f}R) [{hold_days_act}日保有] (WIN)", "WIN"
                        break
                    if dh > highest_high_1d:
                        highest_high_1d = dh
                    if (not half_done) and dh >= half_trig_px:
                        half_done = True; half_px = max(do, half_trig_px) if (d_i > 0 and do >= half_trig_px) else half_trig_px; half_day_idx = d_i; half_date_act = cur_d_str
                        pending_be = round_to_tse_tick(entry_px * (1.0 + BASE_COST_RATE + 0.001), full_code, "ceil")

                if outcome == "":
                    if len(span_d) < max_hold_days or str(span_d["_d_str"].iloc[-1]) in unconf_dates:
                        next_free_idx = max(next_free_idx, entry_idx + max_hold_days)
                        continue
                    close_fill = apply_unfavorable_tick_slip(float(span_d["Close"].iloc[-1]), full_code, False)
                    final_exit_px_raw = close_fill
                    exit_px = (PARTIAL_RATIO * half_px + REMAINING_RATIO * close_fill) if half_done else close_fill
                    realized_ret = ((PARTIAL_RATIO * ((half_px - entry_px) / entry_px) + REMAINING_RATIO * ((close_fill - entry_px) / entry_px)) - BASE_COST_RATE) if half_done else (((close_fill - entry_px) / entry_px) - BASE_COST_RATE)
                    exit_date_act, hold_days_act = str(span_d["_d_str"].iloc[-1]), len(span_d)
                    r_mult = realized_ret / max(sl_d / entry_px, 0.005)
                    outcome, result_cat = (f"⭕ [買い]満期大引け利確 (+{r_mult:.2f}R) [{hold_days_act}日保有] (WIN)", "WIN") if r_mult >= 0.15 else (f"🛡️ [買い]満期大引け損切 ({r_mult:.2f}R) [{hold_days_act}日保有] (LOSE)", "LOSE") if r_mult <= -0.15 else (f"⚖️ [買い]建値撤退 ({r_mult:+.2f}R) [{hold_days_act}日保有] (SCRATCH)", "SCRATCH")

                next_free_idx = entry_idx + hold_days_act
                ret_pct = realized_ret * 100.0; base_100_profit = (entry_px * BASE_LOT) * realized_ret
                is_win_bool = True if result_cat == "WIN" else (False if result_cat == "LOSE" else None)
                stock_ledger["verified"][entry_d] = {"date": exit_date_act, "entry_date": entry_d, "entry_hm": "09:00", "exit_date": exit_date_act, "exit_hm": exit_date_act, "half_hm": half_date_act, "half_px_raw": round(half_px, 4), "final_exit_px_raw": round(final_exit_px_raw, 4), "tp_price_raw": round(eff_tp, 4), "sl_price_raw": round(eff_sl, 4), "side": "LONG", "hold_days": hold_days_act, "signal_date": prev_d, "plan_short": plan_lbl, "entry_price": round(entry_px, 4), "exit_price": round(exit_px, 4), "entry_str": fmt_px(entry_px, is_jp, full_code), "exit_str": fmt_px(exit_px, is_jp, full_code), "outcome": outcome, "result_category": result_cat, "is_win": is_win_bool, "return_pct": round(ret_pct, 2), "r_mult": round(float(r_mult), 2), "base_100_profit": round(base_100_profit, 2)}
                ledger_mutated = True
        except Exception as e_1d: record_system_error("record_and_verify_daily_Forward_test:1d", e_1d, f"Code: {full_code}")
    else:
        unique_dates = sorted(df["_trade_date"].unique().tolist()) if (df is not None and not df.empty and "_trade_date" in df.columns) else []
        latest_trade_date = unique_dates[-1] if unique_dates else today_str
        unconf_dates = {today_str, today_utc_str, latest_trade_date} if is_market_open else set()
        if unconf_dates:
            for k_v, v_rec in list(stock_ledger["verified"].items()):
                if k_v in unconf_dates or v_rec.get("exit_date", k_v) in unconf_dates:
                    del stock_ledger["verified"][k_v]
                    ledger_mutated = True
        new_sig_5m = {"date": today_str, "entry_type": entry_mode, "tactic_type": tactic_type, "plan_entry_price": round(plan_entry_price, 4), "tp_val": round(float(tpv), 4), "sl_val": round(float(slv), 4), "style": style}
        if stock_ledger["signals"].get(today_str) != new_sig_5m:
            stock_ledger["signals"][today_str] = new_sig_5m
            ledger_mutated = True
        TACTIC_MODE_LABELS = {"Type-S2": "【空売り】過熱・WRV拒絶VWAP割れ", "Type-S1": "【空売り】資金流出VWAP割れ", "Type-A": "【買い】OR15維持+押し目高値更新始値", "Type-B": "【買い】OR15維持+押し目反発始値", "Type-C": "【買い】OR15維持+VWAP支持始値", "Type-D": "【買い】OR15高値ブレイク", "Type-E": "【買い】OR15維持+安値切上始値"}
        start_idx = max(0, len(unique_dates) - 55)
        all_days_cached = (len(unique_dates) >= 2) and all(
            (unique_dates[i + 1] in stock_ledger["verified"]) or (unique_dates[i + 1] in unconf_dates)
            for i in range(start_idx, len(unique_dates) - 1)
        )
        try:
            if len(unique_dates) >= 2 and not all_days_cached:
                bars_by_date = {d_k: g_df for d_k, g_df in df.groupby("_trade_date", sort=False)}
                all_c, all_o, all_h, all_l, all_v = [np.asarray(df[col].values, dtype=float).reshape(-1) for col in ["Close", "Open", "High", "Low", "Volume"]]
                all_daily_5m = df.groupby("_trade_date").agg(Open=("Open", "first"), High=("High", "max"), Low=("Low", "min"), Close=("Close", "last"), Volume=("Volume", "sum")).sort_index()
                date_end_pos = {}
                t_dates_arr = df["_trade_date"].values
                for pos_idx, td_val in enumerate(t_dates_arr):
                    date_end_pos[str(td_val)] = pos_idx + 1

                w_vol, w_inst, w_mom, w_1d, w_10y = spec["w"]
                use_vol = ("core_vol" in active_set)
                use_inst = ("core_inst" in active_set)
                use_mom = ("core_mom" in active_set)

                for idx_prev in range(start_idx, len(unique_dates) - 1):
                    try:
                        prev_d, entry_d = unique_dates[idx_prev], unique_dates[idx_prev + 1]
                        if entry_d in stock_ledger["verified"] or entry_d in unconf_dates: continue
                        prev_bars, entry_day_bars = bars_by_date.get(prev_d), bars_by_date.get(entry_d)
                        if prev_bars is None or prev_bars.empty or entry_day_bars is None or entry_day_bars.empty: continue
                        end_p = date_end_pos.get(prev_d, 0)
                        if end_p <= 0: continue
                        p_close = float(prev_bars["Close"].iloc[-1]); p_vol = prev_bars["Volume"].values.astype(float)
                        p_typ = (prev_bars["High"].values + prev_bars["Low"].values + prev_bars["Close"].values) / 3.0
                        p_vwap = float(np.sum(p_typ * p_vol) / np.sum(p_vol)) if np.sum(p_vol) > 0 else p_close
                        prev_or15_vol = float(np.sum(p_vol[:min(3, len(p_vol))])) if len(p_vol) > 0 else 0.0
                        hist_daily_5m = all_daily_5m.loc[:prev_d]
                        hist_daily_ctx = _build_historical_daily_slice_ctx(df_daily_clean, prev_d, p_close, full_code=full_code, df_weekly_clean=df_weekly_clean)
                        hist_macro_slice = {"poc_10y_price": hist_daily_ctx["poc_10y_price"], "pos_10y_pct": hist_daily_ctx["pos_10y_pct"], "ma200w_dev_pct": hist_daily_ctx["ma200w_dev_pct"], "has_data": hist_daily_ctx["has_data"]}
                        poc_hist_p, pos_hist_p, p_atr, hvn_wall_p = float(hist_daily_ctx["poc_10y_price"]), float(hist_daily_ctx["pos_10y_pct"]), float(hist_daily_ctx["daily_atr14"]), float(hist_daily_ctx.get("hvn_wall_price", 0.0))
                        daily_trend_score_p = float(hist_daily_ctx.get("daily_trend_score", 50.0))
                        long_10y_score_p = float(hist_daily_ctx.get("long_10y_score", 50.0))
                        rs_alpha_p, is_prev_trend_weak = float(daily_rs_alpha_map.get(prev_d, 0.0)), bool(hist_daily_ctx["prev_trend_weak"])

                        win_start = max(0, end_p - 120)
                        rvol_start = max(0, end_p - 600)
                        hc, ho, hh, hl, hv = all_c[win_start:end_p], all_o[win_start:end_p], all_h[win_start:end_p], all_l[win_start:end_p], all_v[win_start:end_p]
                        hist_df_slice = df.iloc[rvol_start:end_p]
                        hist_slot_vol_med = {}
                        if "_bar_hm" in hist_df_slice.columns and "Volume" in hist_df_slice.columns and not hist_df_slice.empty:
                            try:
                                g_hm = hist_df_slice.groupby("_bar_hm")["Volume"].median()
                                hist_slot_vol_med = {str(k_hm): float(v_hm) for k_hm, v_hm in g_hm.items() if float(v_hm) > 0}
                            except Exception:
                                hist_slot_vol_med = {}

                        ofi_p = compute_smoothed_clv_z(hc, hh, hl, hv, day_bars_count=len(prev_bars))
                        qa_p = compute_advanced_quant_indicators(hc, ho, hh, hl, hv, daily_df=hist_daily_5m, df=hist_df_slice) if len(hc) >= 20 else {"rsi": 50.0, "vpin": 0.50, "eff_pct": 50, "surge_attention_score": 50, "rvol": 1.0, "upper_wick_pressure": 0.0, "lower_wick_support": 0.0, "bb_exp_ratio": 1.0, "vol_spike_bull_pct": 0.0}
                        qm_p = compute_quantum_wave_metrics(hc, hh, hl, hv, o=ho, rsi_val=qa_p.get("rsi", 50.0), upper_wick_val=qa_p.get("upper_wick_pressure", 0.0)) if len(hc) >= 20 else {"q_tunnel": 50.0, "q_score": 50}
                        ms_p = compute_inst_microstructure(hc, hh, hl, hv) if len(hc) >= 20 else {"kyle_stealth": 50.0, "hurst": 0.50, "ms_score": 50}
                        r20_p = int(np.sum(np.diff(hc[-21:]) > 0)) if len(hc) >= 21 else 10
                        base_tech_p = float(np.clip((r20_p / 20.0) * 100.0 * 0.65 + (qa_p.get("eff_pct", 50) * 0.35), 10.0, 95.0))
                        inst_flow_p = float(np.clip(50.0 + ofi_p * 14.0 + (0.5 - qa_p.get("vpin", 0.50)) * 35.0, 10.0, 98.0))
                        bb_exp_p = float(np.clip(35.0 + (float(qa_p.get("bb_exp_ratio", 1.0)) - 0.8) * 32.0, 10.0, 98.0))
                        vol_spike_p = float(np.clip(30.0 + float(qa_p.get("vol_spike_bull_pct", 0.0)) * 2.5, 10.0, 98.0))
                        core_vol_p = float(qm_p.get("q_score", 50)) * 0.60 + bb_exp_p * 0.40
                        core_inst_p = float(ms_p.get("ms_score", 50)) * 0.52 + inst_flow_p * 0.48
                        core_mom_p = float(qa_p.get("surge_attention_score", 50)) * 0.55 + vol_spike_p * 0.45

                        w_sum_p = base_tech_p * 1.0 + daily_trend_score_p * w_1d + long_10y_score_p * w_10y
                        w_tot_p = 1.0 + w_1d + w_10y
                        if use_vol:
                            w_sum_p += core_vol_p * w_vol
                            w_tot_p += w_vol
                        if use_inst:
                            w_sum_p += core_inst_p * w_inst
                            w_tot_p += w_inst
                        if use_mom:
                            w_sum_p += core_mom_p * w_mom
                            w_tot_p += w_mom
                        tot_win_p = float(np.clip(w_sum_p / w_tot_p, 5.0, 97.8))
                        expect_pct_p = float(np.clip(tot_win_p * 0.85 + ofi_p * 3.8 + 6.0, 5.0, 99.5))
                        pgap_p = round(float(np.clip(ofi_p * 0.65, -2.5, 3.8)), 2); pest_p = round_to_tse_tick(p_close * (1.0 + pgap_p / 100.0), full_code, "nearest")
                        rsi_p, vpin_p, u_wick_p, l_wick_p = float(qa_p.get("rsi", 50.0)), float(qa_p.get("vpin", 0.50)), float(qa_p.get("upper_wick_pressure", 0.0)), float(qa_p.get("lower_wick_support", 0.0))

                        sig_tactic = determine_tactic_classification(full_code, genre, ofi_p, vpin_p, rsi_p, pgap_p, expect_pct_p, is_prev_trend_weak, qm_p, ms_p, rel_news_title="", style=style, upper_wick_pressure=u_wick_p, lower_wick_support=l_wick_p, cv=p_close, vwap_today=p_vwap, rs_alpha=rs_alpha_p, daily_ctx=hist_daily_ctx, macro_10y=hist_macro_slice)
                        sig_mode = TACTIC_MODE_LABELS.get(sig_tactic, "【買い】OR15維持+安値切上始値")
                        sig_plan_px = pest_p if sig_tactic == "Type-D" else round_to_tse_tick(p_vwap, full_code, "nearest")
                        is_short_sig = sig_tactic in ("Type-S1", "Type-S2")
                        bull_ep, bear_ep = compute_directional_edges(ofi_p, rsi_p, is_prev_trend_weak, float(ms_p.get("hurst", 0.50)), u_wick_p, l_wick_p, rel_news_title="", rs_alpha=rs_alpha_p, below_vwap=(p_close < p_vwap), daily_ctx=hist_daily_ctx, macro_10y=hist_macro_slice, cv=p_close)
                        exec_score_p, _, _ = evaluate_execution_quality_gate(is_short_sig, is_prev_trend_weak, p_close, p_vwap, int(qa_p.get("eff_pct", 50)), bull_ep, bear_ep, float(qa_p.get("rvol", 1.0)), float(combat_prof["min_rvol_req"]), u_wick_p, l_wick_p, daily_ctx=hist_daily_ctx, macro_10y=hist_macro_slice, rs_alpha=rs_alpha_p, full_code=full_code)

                        def _calc_structural_tp_sl(entry_px: float, is_short: bool, rec_lows: np.ndarray, rec_highs: np.ndarray) -> tuple:
                            sl_d, tp_d = compute_style_tp_sl_deltas(entry_px, p_atr, is_short, style, combat_prof, full_code, recent_lows=rec_lows, recent_highs=rec_highs)
                            if not is_short:
                                if pos_hist_p >= 90.0 and (poc_hist_p <= 0 or entry_px >= poc_hist_p): tp_d *= 1.10
                                elif poc_hist_p > entry_px and (poc_hist_p - entry_px) < tp_d: tp_d = min(tp_d, max((poc_hist_p - entry_px) * 0.94, 0.0))
                            if is_short:
                                tp_px = round_to_tse_tick(max(entry_px - tp_d, entry_px * 0.5), full_code, "floor")
                                sl_px = round_to_tse_tick(entry_px + sl_d, full_code, "ceil")
                                if is_jp and p_close > 0:
                                    lim_down_5m = max(p_close - get_tse_price_limit(p_close), 1.0)
                                    tk_dn = get_tse_tick_step(lim_down_5m, full_code)
                                    lim_cap_dn = round_to_tse_tick(lim_down_5m + tk_dn, full_code, "ceil")
                                    if lim_cap_dn >= entry_px:
                                        return (tp_px, sl_px, 0.0, max(sl_px - entry_px, entry_px * 0.004), False, "⚪ 値幅制限接近により余地なし・見送り (NO TRADE)", "値幅制限")
                                    if tp_px <= lim_down_5m:
                                        tp_px = max(tp_px, lim_cap_dn)
                                return (tp_px, sl_px, max(entry_px - tp_px, entry_px * 0.004), max(sl_px - entry_px, entry_px * 0.004), True, "", "")
                            tp_px = round_to_tse_tick(entry_px + tp_d, full_code, "ceil")
                            sl_px = round_to_tse_tick(max(entry_px - sl_d, entry_px * 0.5), full_code, "floor")
                            if hvn_wall_p > entry_px and tp_px > hvn_wall_p:
                                hvn_cap_5m = round_to_tse_tick(hvn_wall_p * 0.995, full_code, "floor")
                                if hvn_cap_5m <= entry_px:
                                    return (tp_px, sl_px, 0.0, max(entry_px - sl_px, entry_px * 0.004), False, "⚪ 直上HVN壁により上値余地不足・見送り (NO TRADE)", "HVN壁")
                                tp_px = min(tp_px, hvn_cap_5m)
                            if is_jp and p_close > 0:
                                lim_up_5m = p_close + get_tse_price_limit(p_close)
                                tk_5m = get_tse_tick_step(lim_up_5m, full_code)
                                lim_cap_up = round_to_tse_tick(lim_up_5m - tk_5m, full_code, "floor")
                                if lim_cap_up <= entry_px:
                                    return (tp_px, sl_px, 0.0, max(entry_px - sl_px, entry_px * 0.004), False, "⚪ 値幅制限接近により余地なし・見送り (NO TRADE)", "値幅制限")
                                if tp_px >= lim_up_5m:
                                    tp_px = min(tp_px, lim_cap_up)
                            return (tp_px, sl_px, max(tp_px - entry_px, entry_px * 0.004), max(entry_px - sl_px, entry_px * 0.004), True, "", "")

                        span_bars = entry_day_bars
                        n_bo, n_bh, n_bl, n_bc, n_bv = [span_bars[col].values.astype(float) for col in ["Open", "High", "Low", "Close", "Volume"]]
                        n_hms = span_bars["_bar_hm"].values.tolist() if "_bar_hm" in span_bars.columns else ["-"] * len(n_bo)
                        if entry_d == now_market(is_jp).strftime("%Y-%m-%d") and n_hms:
                            last_hm_mins = _parse_hhmm_to_minutes(n_hms[-1])
                            min_close_mins = (15 * 60 + 20) if is_jp else (15 * 60 + 50)
                            if last_hm_mins is not None and last_hm_mins < min_close_mins:
                                continue
                        total_span_bars = len(n_bo)
                        or15_bars = min(3, total_span_bars)
                        or15_high = round_to_tse_tick(float(np.max(n_bh[:or15_bars])) if or15_bars > 0 else p_close, full_code, "ceil")
                        or15_low = round_to_tse_tick(float(np.min(n_bl[:or15_bars])) if or15_bars > 0 else p_close, full_code, "floor")
                        open_gap_pct = ((float(n_bo[0]) - p_close) / max(p_close, 1e-4)) * 100.0 if total_span_bars > 0 else 0.0

                        or15_stage2_ok = True
                        if or15_bars >= 3:
                            or15_typ = (n_bh[:or15_bars] + n_bl[:or15_bars] + n_bc[:or15_bars]) / 3.0
                            or15_v_arr = np.maximum(n_bv[:or15_bars], 1.0)
                            or15_vwap_val = float(np.sum(or15_typ * or15_v_arr) / np.sum(or15_v_arr))
                            or15_cum_vol = float(np.sum(n_bv[:or15_bars]))
                            or15_vol_ratio_ok = (or15_cum_vol >= prev_or15_vol * 0.70) if prev_or15_vol > 0 else True
                            if is_short_sig:
                                or15_stage2_ok = bool((float(n_bc[or15_bars - 1]) <= or15_vwap_val * 1.002) and or15_vol_ratio_ok)
                            else:
                                or15_stage2_ok = bool((float(n_bc[or15_bars - 1]) >= or15_vwap_val * 0.998) and or15_vol_ratio_ok)

                        entered, avg_entry_px, first_entry_bar, entry_hm_act, exit_hm_act, half_hm_act = False, 0.0, -1, "-", "-", ""
                        skip_reason_override, skip_reason_code = "", ""
                        pending_entry_side, pending_entry_lows, pending_entry_highs, pending_exit_reason = "", np.array([]), np.array([]), ""
                        half_tp_done, half_tp_px, half_tp_bar_idx, pending_be_sl = False, 0.0, -1, None
                        highest_high_5m, lowest_low_5m = 0.0, float("inf")
                        eff_tp, eff_sl, tp_delta, sl_delta, pullback_touched = 0.0, 0.0, 0.0, 0.0, False
                        outcome, exit_px, final_exit_px_raw, result_category, realized_ret_rate, r_multiple_final = "", 0.0, 0.0, "NOTRADE", 0.0, 0.0
                        cum_pv, cum_pv2, cum_v, ema5, alpha_ema5 = 0.0, 0.0, 0.0, (float(n_bc[0]) if total_span_bars > 0 else p_close), 2.0 / 6.0
                        vwap_hist_list = []
                        saw_vol_fail, saw_slope_fail, saw_overheat_fail = False, False, False

                        for b_i in range(total_span_bars):
                            bo, bh, bl, bc, bv = float(n_bo[b_i]), float(n_bh[b_i]), float(n_bl[b_i]), float(n_bc[b_i]), float(n_bv[b_i])
                            prev_vwap_for_entry = (cum_pv / cum_v) if cum_v > 0 else p_vwap
                            typ_b = (bh + bl + bc) / 3.0
                            vol_b = max(bv, 1.0)
                            cum_pv += typ_b * vol_b; cum_pv2 += (typ_b ** 2) * vol_b; cum_v += vol_b
                            curr_vwap = cum_pv / cum_v
                            vwap_hist_list.append(curr_vwap)
                            curr_vwap_std = math.sqrt(max((cum_pv2 / cum_v) - (curr_vwap ** 2), 0.0))
                            curr_vwap_p2 = curr_vwap + 2.0 * curr_vwap_std
                            ema5 = bc if b_i == 0 else (bc * alpha_ema5 + ema5 * (1.0 - alpha_ema5))

                            bar_mins = _parse_hhmm_to_minutes(n_hms[b_i])
                            if bar_mins is not None:
                                if is_jp:
                                    is_afternoon_protect = (bar_mins >= 13 * 60)
                                    is_late_session = (bar_mins >= 14 * 60 + 50)
                                    in_entry_window = ((9 * 60 + 5) <= bar_mins <= (11 * 60)) if st_p == "スキャルピング" else ((9 * 60 + 5) <= bar_mins <= (13 * 60 + 30))
                                else:
                                    is_afternoon_protect = (bar_mins >= 14 * 60 + 30)
                                    is_late_session = (bar_mins >= 15 * 60 + 30)
                                    in_entry_window = ((9 * 60 + 35) <= bar_mins <= (12 * 60)) if st_p == "スキャルピング" else ((9 * 60 + 35) <= bar_mins <= (15 * 60))
                            else:
                                is_afternoon_protect = (b_i >= int(total_span_bars * 0.65))
                                is_late_session = (b_i >= int(total_span_bars * 0.80))
                                max_entry_bar = max(7, int(total_span_bars * (0.45 if st_p == "スキャルピング" else 0.72)))
                                in_entry_window = (1 <= b_i <= max_entry_bar)

                            def _finalize_split_exit(rem_exit_px: float) -> tuple:
                                rem_clean = round_to_tse_tick(rem_exit_px, full_code, "nearest")
                                trip_cost = BASE_COST_RATE + (((0.0006 if is_tier3_small else 0.0) + 0.0002) if is_short_sig else 0.0)
                                if is_short_sig:
                                    return ((PARTIAL_RATIO * (((avg_entry_px - half_tp_px) / max(avg_entry_px, 1e-4)) - trip_cost) + REMAINING_RATIO * (((avg_entry_px - rem_clean) / max(avg_entry_px, 1e-4)) - trip_cost)), (PARTIAL_RATIO * half_tp_px + REMAINING_RATIO * rem_clean)) if half_tp_done else ((((avg_entry_px - rem_clean) / max(avg_entry_px, 1e-4)) - trip_cost), rem_clean)
                                return ((PARTIAL_RATIO * (((half_tp_px - avg_entry_px) / max(avg_entry_px, 1e-4)) - trip_cost) + REMAINING_RATIO * (((rem_clean - avg_entry_px) / max(avg_entry_px, 1e-4)) - trip_cost)), (PARTIAL_RATIO * half_tp_px + REMAINING_RATIO * rem_clean)) if half_tp_done else ((((rem_clean - avg_entry_px) / max(avg_entry_px, 1e-4)) - trip_cost), rem_clean)

                            def _classify_r_outcome(net_ret_rate: float, entry_p: float, risk_d: float, side_lbl: str, win_desc: str, lose_desc: str) -> tuple:
                                r_mult_val = net_ret_rate / max(risk_d / max(entry_p, 1e-4), 0.003)
                                return (f"⭕ {side_lbl}{win_desc} (+{r_mult_val:.2f}R) (WIN)", "WIN", r_mult_val) if r_mult_val >= 0.15 else ((f"🛡️ {side_lbl}{lose_desc} ({r_mult_val:.2f}R) (LOSE)", "LOSE", r_mult_val) if r_mult_val <= -0.15 else (f"⚖️ {side_lbl}建値撤退 ({r_mult_val:+.2f}R) (SCRATCH)", "SCRATCH", r_mult_val))

                            if (not entered) and pending_entry_side:
                                is_long_dir = (pending_entry_side == "LONG")
                                cand_entry_px = apply_unfavorable_tick_slip(bo, full_code, is_long_entry_or_short_exit=is_long_dir)
                                if cand_entry_px <= 0 or not math.isfinite(cand_entry_px):
                                    pending_entry_side = ""
                                    skip_reason_override = "⚪ 始値データ異常(<=0)・見送り (NO TRADE)"
                                    skip_reason_code = "始値異常"
                                    break
                                eff_tp_c, eff_sl_c, tp_d_c, sl_d_c, tp_valid_c, skip_msg_c, skip_code_c = _calc_structural_tp_sl(cand_entry_px, not is_long_dir, pending_entry_lows, pending_entry_highs)
                                pending_entry_side = ""
                                if not tp_valid_c:
                                    skip_reason_override = skip_msg_c
                                    skip_reason_code = skip_code_c
                                    break
                                avg_entry_px = cand_entry_px
                                entered, first_entry_bar, entry_hm_act = True, b_i, str(n_hms[b_i])
                                highest_high_5m, lowest_low_5m = avg_entry_px, avg_entry_px
                                eff_tp, eff_sl, tp_delta, sl_delta = eff_tp_c, eff_sl_c, tp_d_c, sl_d_c

                            if entered and (pending_be_sl is not None) and (b_i > half_tp_bar_idx):
                                eff_sl = min(eff_sl, pending_be_sl) if is_short_sig else max(eff_sl, pending_be_sl); pending_be_sl = None

                            if entered:
                                side_tag = "[空売り]" if is_short_sig else "[買い]"
                                trip_cost_cur = BASE_COST_RATE + (((0.0006 if is_tier3_small else 0.0) + 0.0002) if is_short_sig else 0.0)
                                if pending_exit_reason and b_i > first_entry_bar:
                                    exec_out_px = apply_unfavorable_tick_slip(bo, full_code, is_long_entry_or_short_exit=is_short_sig)
                                    final_exit_px_raw = round_to_tse_tick(exec_out_px, full_code, "nearest")
                                    realized_ret_rate, exit_px = _finalize_split_exit(exec_out_px)
                                    exit_hm_act = str(n_hms[b_i])
                                    win_lbl_p = "35%利確後EMAトレール利確" if pending_exit_reason == "TRAIL_EMA" else ("失速早期利確撤退" if pending_exit_reason == "STALL" else "時間軸プラス手仕舞い")
                                    outcome, result_category, r_multiple_final = _classify_r_outcome(realized_ret_rate, avg_entry_px, sl_delta, side_tag, win_lbl_p, "モメンタム失速早期撤退" if pending_exit_reason == "STALL" else "時間軸手仕舞い")
                                    break
                                if half_tp_done and b_i > half_tp_bar_idx:
                                    trail_buf_5m = max(p_atr * 0.50, avg_entry_px * 0.0065)
                                    if is_short_sig:
                                        be_cap_s = round_to_tse_tick(avg_entry_px * (1.0 - trip_cost_cur - 0.0005), full_code, "floor")
                                        trail_s = round_to_tse_tick(lowest_low_5m + trail_buf_5m, full_code, "ceil")
                                        eff_sl = min(eff_sl, be_cap_s, trail_s)
                                    else:
                                        be_floor_l = round_to_tse_tick(avg_entry_px * (1.0 + trip_cost_cur + 0.0005), full_code, "ceil")
                                        trail_l = round_to_tse_tick(highest_high_5m - trail_buf_5m, full_code, "floor")
                                        eff_sl = max(eff_sl, be_floor_l, trail_l)
                                bars_held = b_i - first_entry_bar
                                if is_short_sig:
                                    raw_half_s = avg_entry_px - sl_delta * 1.3
                                    half_trigger_px = round_to_tse_tick(max(raw_half_s, avg_entry_px - max(avg_entry_px - eff_tp, 0.0) * 0.65) if eff_tp < avg_entry_px else raw_half_s, full_code, "floor")
                                    if (b_i > first_entry_bar and bo >= eff_sl) or bh >= eff_sl:
                                        sl_fill = apply_unfavorable_tick_slip(max(bo, eff_sl) if (b_i > first_entry_bar and bo >= eff_sl) else eff_sl, full_code, True)
                                        final_exit_px_raw = round_to_tse_tick(sl_fill, full_code, "nearest")
                                        realized_ret_rate, exit_px = _finalize_split_exit(sl_fill)
                                        exit_hm_act = str(n_hms[b_i])
                                        outcome, result_category, r_multiple_final = _classify_r_outcome(realized_ret_rate, avg_entry_px, sl_delta, side_tag, "35%利確後トレールロック完遂", "構造的逆指値損切"); break
                                    elif bl <= eff_tp:
                                        tp_fill = min(bo, eff_tp) if (b_i > first_entry_bar and bo <= eff_tp) else eff_tp
                                        if not half_tp_done:
                                            half_tp_done = True; half_hm_act = str(n_hms[b_i])
                                            half_tp_px = max(min(bo, half_trigger_px) if (b_i > first_entry_bar and bo <= half_trigger_px) else half_trigger_px, tp_fill)
                                        final_exit_px_raw = round_to_tse_tick(tp_fill, full_code, "nearest")
                                        realized_ret_rate, exit_px = _finalize_split_exit(tp_fill)
                                        exit_hm_act = str(n_hms[b_i])
                                        outcome, result_category, r_multiple_final = _classify_r_outcome(realized_ret_rate, avg_entry_px, sl_delta, side_tag, "35%分割＋下落目標到達", "目標決済"); break
                                    if bl < lowest_low_5m:
                                        lowest_low_5m = bl
                                    if (not half_tp_done) and (bl <= half_trigger_px):
                                        half_tp_done, half_tp_bar_idx, half_hm_act = True, b_i, str(n_hms[b_i])
                                        half_tp_px = min(bo, half_trigger_px) if (b_i > first_entry_bar and bo <= half_trigger_px) else half_trigger_px
                                        pending_be_sl = round_to_tse_tick(avg_entry_px * (1.0 - trip_cost_cur - 0.0005), full_code, "floor")
                                    if half_tp_done and b_i > half_tp_bar_idx and (not pending_exit_reason) and bc > ema5 and bc > avg_entry_px * (1.0 - trip_cost_cur - 0.001):
                                        pending_exit_reason = "TRAIL_EMA"
                                    elif (not half_tp_done) and (bars_held >= 12) and (bc > avg_entry_px * 0.9985) and (bc > curr_vwap * 1.003) and (bc > ema5): pending_exit_reason = "STALL"
                                    elif is_late_session and bc <= avg_entry_px * (1.0 - trip_cost_cur - 0.0020): pending_exit_reason = "TIME"
                                    elif is_afternoon_protect and bc <= avg_entry_px * (1.0 - trip_cost_cur - 0.0015): pending_be_sl = min(pending_be_sl if pending_be_sl is not None else eff_sl, round_to_tse_tick(avg_entry_px * (1.0 - trip_cost_cur - 0.0005), full_code, "floor"))
                                else:
                                    raw_half_l = avg_entry_px + sl_delta * 1.3
                                    half_trigger_px = round_to_tse_tick(min(raw_half_l, avg_entry_px + max(eff_tp - avg_entry_px, 0.0) * 0.65) if eff_tp > avg_entry_px else raw_half_l, full_code, "ceil")
                                    lim_dn_chk = max(p_close - get_tse_price_limit(p_close), 1.0) if (is_jp and p_close > 0) else 0.0
                                    is_limit_down_locked = bool(is_jp and lim_dn_chk > 0 and bl <= lim_dn_chk and bc <= lim_dn_chk)
                                    if (not is_limit_down_locked) and ((b_i > first_entry_bar and bo <= eff_sl) or bl <= eff_sl):
                                        sl_fill = apply_unfavorable_tick_slip(min(bo, eff_sl) if (b_i > first_entry_bar and bo <= eff_sl) else eff_sl, full_code, False)
                                        final_exit_px_raw = round_to_tse_tick(sl_fill, full_code, "nearest")
                                        realized_ret_rate, exit_px = _finalize_split_exit(sl_fill)
                                        exit_hm_act = str(n_hms[b_i])
                                        outcome, result_category, r_multiple_final = _classify_r_outcome(realized_ret_rate, avg_entry_px, sl_delta, side_tag, "35%利確後トレールロック完遂", "構造的逆指値損切"); break
                                    elif is_limit_down_locked and b_i == total_span_bars - 1:
                                        sl_fill = max(bc * 0.97, 1.0)
                                        final_exit_px_raw = round_to_tse_tick(sl_fill, full_code, "nearest")
                                        realized_ret_rate, exit_px = _finalize_split_exit(sl_fill)
                                        exit_hm_act = str(n_hms[b_i])
                                        outcome, result_category, r_multiple_final = _classify_r_outcome(realized_ret_rate, avg_entry_px, sl_delta, side_tag, "S安決済", "S安張り付き損切(約定不能ペナルティ)"); break
                                    elif bh >= eff_tp:
                                        tp_fill = max(bo, eff_tp) if (b_i > first_entry_bar and bo >= eff_tp) else eff_tp
                                        if not half_tp_done:
                                            half_tp_done = True; half_hm_act = str(n_hms[b_i])
                                            half_tp_px = min(max(bo, half_trigger_px) if (b_i > first_entry_bar and bo >= half_trigger_px) else half_trigger_px, tp_fill)
                                        final_exit_px_raw = round_to_tse_tick(tp_fill, full_code, "nearest")
                                        realized_ret_rate, exit_px = _finalize_split_exit(tp_fill)
                                        exit_hm_act = str(n_hms[b_i])
                                        outcome, result_category, r_multiple_final = _classify_r_outcome(realized_ret_rate, avg_entry_px, sl_delta, side_tag, "35%分割＋最終目標到達", "目標決済"); break
                                    if bh > highest_high_5m:
                                        highest_high_5m = bh
                                    if (not half_tp_done) and (bh >= half_trigger_px):
                                        half_tp_done, half_tp_bar_idx, half_hm_act = True, b_i, str(n_hms[b_i])
                                        half_tp_px = max(bo, half_trigger_px) if (b_i > first_entry_bar and bo >= half_trigger_px) else half_trigger_px
                                        pending_be_sl = round_to_tse_tick(avg_entry_px * (1.0 + trip_cost_cur + 0.0005), full_code, "ceil")
                                    if half_tp_done and b_i > half_tp_bar_idx and (not pending_exit_reason) and bc < ema5 and bc < avg_entry_px * (1.0 + trip_cost_cur + 0.001):
                                        pending_exit_reason = "TRAIL_EMA"
                                    elif (not half_tp_done) and (bars_held >= 12) and (bc < avg_entry_px * 1.0015) and (bc < curr_vwap * 0.997) and (bc < ema5): pending_exit_reason = "STALL"
                                    elif is_late_session and bc >= avg_entry_px * (1.0 + trip_cost_cur + 0.0020): pending_exit_reason = "TIME"
                                    elif is_afternoon_protect and bc >= avg_entry_px * (1.0 + trip_cost_cur + 0.0015): pending_be_sl = max(pending_be_sl if pending_be_sl is not None else eff_sl, round_to_tse_tick(avg_entry_px * (1.0 + trip_cost_cur + 0.0005), full_code, "ceil"))

                            if (not entered) and (not pending_entry_side) and (exec_score_p >= 3) and or15_stage2_ok and in_entry_window and (b_i >= 2) and (b_i + 1 < total_span_bars):
                                prev_close_bar, prev_high_bar = float(n_bc[b_i - 1]), float(n_bh[b_i - 1])
                                rec_lows, rec_highs = n_bl[max(0, b_i - 4):b_i + 1], n_bh[max(0, b_i - 4):b_i + 1]
                                vw_win = vwap_hist_list[max(0, len(vwap_hist_list) - 6):]
                                vwap_slope_val = float(np.polyfit(np.arange(len(vw_win)), vw_win, 1)[0]) if len(vw_win) >= 3 else 0.0
                                cur_hm_s = str(n_hms[b_i])
                                slot_med_v = hist_slot_vol_med.get(cur_hm_s, 0.0)
                                if slot_med_v > 0.0:
                                    break_vol_ok = bool(bv >= slot_med_v * 1.05)
                                else:
                                    rec_slice_v = n_bv[max(1, b_i - 5):b_i]
                                    break_vol_ok = True if (len(rec_slice_v) == 0) else bool(bv >= float(np.mean(rec_slice_v)) * 1.05)
                                if not break_vol_ok:
                                    saw_vol_fail = True
                                if is_short_sig:
                                    if vwap_slope_val > 0.0:
                                        saw_slope_fail = True
                                    if (expect_pct_p < 72.0 or is_prev_trend_weak) and (vwap_slope_val <= 0.0) and break_vol_ok and (((bc <= curr_vwap * 1.001 or bc <= ema5) and bc <= bo) or (b_i >= 2 and bl <= or15_low and bc < prev_close_bar)):
                                        pending_entry_side, pending_entry_lows, pending_entry_highs = "SHORT", rec_lows, rec_highs
                                elif b_i >= 2 and (expect_pct_p >= 50.0):
                                    or15_low_held = bool(bc >= or15_low)
                                    vwap_held = bool(bc >= curr_vwap * 0.998)
                                    bull_break_prev_high = bool((bc > bo) and (bc > prev_high_bar))
                                    not_overheated_vwap = bool(((bc - curr_vwap) / max(curr_vwap, 1e-4) <= 0.022) and ((bc - curr_vwap) <= 0.65 * p_atr) and (curr_vwap_std <= 0 or bc <= curr_vwap_p2))
                                    high_gap_ok = True if open_gap_pct <= 1.8 else bool((bl >= float(n_bl[b_i - 1]) * 0.999) and ((bh - bc) <= (bc - bo) * 0.6))
                                    if vwap_slope_val < 0.0:
                                        saw_slope_fail = True
                                    if not not_overheated_vwap:
                                        saw_overheat_fail = True
                                    if (vwap_slope_val >= 0.0) and break_vol_ok and or15_low_held and vwap_held and bull_break_prev_high and not_overheated_vwap and high_gap_ok:
                                        near_vwap_or_ema = bool((bl <= curr_vwap * 1.006) or (bl <= ema5 * 1.006) or (bc <= curr_vwap * 1.006) or (bc <= ema5 * 1.006))
                                        higher_lows_3 = bool(n_bl[b_i] >= n_bl[b_i - 1] >= n_bl[b_i - 2])
                                        if near_vwap_or_ema or higher_lows_3: pullback_touched = True
                                        if sig_tactic == "Type-D":
                                            if ((prev_close_bar >= prev_vwap_for_entry * 0.997) and (bc >= or15_high) and open_gap_pct <= max_gu_limit) or pullback_touched:
                                                pending_entry_side, pending_entry_lows, pending_entry_highs = "LONG", rec_lows, rec_highs
                                        elif sig_tactic == "Type-E":
                                            if higher_lows_3 or pullback_touched:
                                                pending_entry_side, pending_entry_lows, pending_entry_highs = "LONG", rec_lows, rec_highs
                                        else:
                                            if pullback_touched or (bc >= or15_high):
                                                pending_entry_side, pending_entry_lows, pending_entry_highs = "LONG", rec_lows, rec_highs

                        if not entered:
                            if skip_reason_override:
                                no_trade_reason = skip_reason_override
                                nt_code = skip_reason_code or "トリガー未達"
                            elif exec_score_p < 3:
                                no_trade_reason = "⚪ 執行ゲートGrade-C・見送り (NO TRADE)"
                                nt_code = "Grade-C"
                            elif not or15_stage2_ok:
                                no_trade_reason = "⚪ 第2段階OR15初動確認未達・見送り (NO TRADE)"
                                nt_code = "OR15未達"
                            elif saw_overheat_fail:
                                no_trade_reason = "⚪ VWAP過熱(+2σ/ATR超過)により見送り (NO TRADE)"
                                nt_code = "過熱除外"
                            elif saw_vol_fail:
                                no_trade_reason = "⚪ 同時刻帯出来高ブレイク不足・見送り (NO TRADE)"
                                nt_code = "出来高不足"
                            elif saw_slope_fail:
                                no_trade_reason = "⚪ VWAP傾き逆行・見送り (NO TRADE)"
                                nt_code = "VWAP傾き"
                            else:
                                no_trade_reason = "⚪ エントリー条件未到達・見送り (NO TRADE)"
                                nt_code = "トリガー未達"
                            outcome, avg_entry_px, exit_px, final_exit_px_raw, result_category, ret_pct, r_multiple_final, base_100_profit, entry_hm_act, exit_hm_act = no_trade_reason, sig_plan_px, sig_plan_px, sig_plan_px, "NOTRADE", 0.0, 0.0, 0.0, "-", "-"
                        else:
                            nt_code = ""
                            if outcome == "":
                                if entry_d in unconf_dates: continue
                                side_tag = "[空売り]" if is_short_sig else "[買い]"
                                close_fill = apply_unfavorable_tick_slip(float(n_bc[-1]), full_code, is_long_entry_or_short_exit=is_short_sig)
                                final_exit_px_raw = round_to_tse_tick(close_fill, full_code, "nearest")
                                realized_ret_rate, exit_px = _finalize_split_exit(close_fill)
                                exit_hm_act = str(n_hms[-1]) if n_hms else "-"
                                outcome, result_category, r_multiple_final = _classify_r_outcome(realized_ret_rate, avg_entry_px, sl_delta, side_tag, "最終大引け利確決済", "最終大引け損切決済")
                            ret_pct, base_100_profit = realized_ret_rate * 100.0, (avg_entry_px * BASE_LOT) * realized_ret_rate

                        is_win_bool = True if result_category == "WIN" else (False if result_category == "LOSE" else None)
                        stock_ledger["verified"][entry_d] = {"date": entry_d, "entry_date": entry_d, "entry_hm": entry_hm_act, "exit_date": entry_d, "exit_hm": exit_hm_act, "half_hm": half_hm_act, "half_px_raw": round(half_tp_px, 4), "final_exit_px_raw": round(final_exit_px_raw, 4), "tp_price_raw": round(eff_tp, 4), "sl_price_raw": round(eff_sl, 4), "side": "SHORT" if is_short_sig else "LONG", "hold_days": 1, "signal_date": prev_d, "plan_short": f"{sig_tactic}({sig_mode[:10]})", "entry_price": round(avg_entry_px, 4), "exit_price": round(exit_px, 4), "entry_str": fmt_px(avg_entry_px, is_jp, full_code) if result_category != "NOTRADE" else f"待機 {fmt_px(sig_plan_px, is_jp, full_code)}", "exit_str": fmt_px(exit_px, is_jp, full_code) if result_category != "NOTRADE" else "未約定", "outcome": outcome, "result_category": result_category, "notrade_reason_code": nt_code, "is_win": is_win_bool, "return_pct": round(ret_pct, 2), "r_mult": round(float(r_multiple_final), 2), "base_100_profit": round(base_100_profit, 2)}
                        ledger_mutated = True
                    except Exception as e_day: record_system_error("forward_test_day_loop", e_day, f"Code: {full_code}, Date: {prev_d}"); continue
        except Exception as e: record_system_error("record_and_verify_daily_Forward_test", e, f"Code: {full_code}")

    confirmed_items = [v for k, v in stock_ledger["verified"].items() if k not in unconf_dates and v.get("exit_date", k) not in unconf_dates]
    raw_verified_22 = sorted(confirmed_items, key=lambda x: x.get("entry_date", x.get("date", "")), reverse=True)[:45]
    for k_name in ("verified", "signals"):
        if len(stock_ledger[k_name]) > 80:
            keep = sorted(stock_ledger[k_name].keys(), reverse=True)[:80]; stock_ledger[k_name] = {k: stock_ledger[k_name][k] for k in keep}
    with _DB_LOCK:
        ledger[ledger_key] = stock_ledger
        if ledger_mutated and dirty_out is not None:
            dirty_out.append(ledger_key)
        if save_db and ledger_mutated:
            save_single_fwd_ledger(ledger_key, stock_ledger)

    user_shares, all_verified = max(0, int(shares)), []
    notrade_breakdown = {}
    for item in raw_verified_22:
        row_copy = dict(item)
        rcat = row_copy.get("result_category") or ("WIN" if row_copy.get("is_win") is True else ("LOSE" if row_copy.get("is_win") is False else "NOTRADE"))
        row_copy["result_category"] = rcat
        if rcat == "NOTRADE":
            rc_lbl = str(row_copy.get("notrade_reason_code") or "トリガー未達")
            notrade_breakdown[rc_lbl] = int(notrade_breakdown.get(rc_lbl, 0)) + 1
        row_copy["profit_val"] = 0.0 if (rcat == "NOTRADE" or user_shares <= 0) else round(float(row_copy["entry_price"]) * user_shares * (float(row_copy["return_pct"]) / 100.0), 2)
        all_verified.append(row_copy)

    traded_rows = [x for x in all_verified if x.get("result_category") != "NOTRADE"]
    total_days, notrade_count = len(traded_rows), len(all_verified) - len(traded_rows)
    win_count = sum(1 for x in traded_rows if x.get("result_category") == "WIN")
    lose_count = sum(1 for x in traded_rows if x.get("result_category") == "LOSE")
    scratch_count = sum(1 for x in traded_rows if x.get("result_category") == "SCRATCH")
    decisive_trades = win_count + lose_count
    actual_win_rate = round((win_count / total_days) * 100.0, 1) if total_days > 0 else 0.0
    decisive_win_rate = round((win_count / decisive_trades) * 100.0, 1) if decisive_trades > 0 else 0.0
    gross_profit = sum(float(x.get("profit_val", 0.0)) for x in traded_rows if float(x.get("profit_val", 0.0)) > 0.0)
    gross_loss = abs(sum(float(x.get("profit_val", 0.0)) for x in traded_rows if float(x.get("profit_val", 0.0)) < 0.0))
    profit_factor_yen = round(gross_profit / gross_loss, 2) if gross_loss > 0.0 else (99.9 if gross_profit > 0.0 else 0.0)
    total_profit_yen = round(sum(float(x.get("profit_val", 0.0)) for x in traded_rows), 2)

    daily_r_map = {}
    if traded_rows:
        r_list = [float(x.get("r_mult", float(x.get("return_pct", 0.0)) / 1.0)) for x in traded_rows]
        gross_r_win = sum(r_v for r_v in r_list if r_v > 0.0)
        gross_r_loss = abs(sum(r_v for r_v in r_list if r_v < 0.0))
        profit_factor_r = round(gross_r_win / gross_r_loss, 2) if gross_r_loss > 0.0 else (99.9 if gross_r_win > 0.0 else 0.0)
        for tr_d in traded_rows:
            ed_k = str(tr_d.get("entry_date", tr_d.get("date", "")))
            if ed_k:
                daily_r_map[ed_k] = round(float(tr_d.get("r_mult", 0.0)), 3)
        win_r_vals = [float(x.get("r_mult", 0.0)) for x in traded_rows if x.get("result_category") == "WIN"]
        lose_r_vals = [abs(float(x.get("r_mult", 0.0))) for x in traded_rows if x.get("result_category") == "LOSE"]
        avg_win_r = round(float(np.mean(win_r_vals)), 3) if win_r_vals else 0.0
        avg_lose_r = round(float(np.mean(lose_r_vals)), 3) if lose_r_vals else 0.0
        avg_r = round(float(np.mean(r_list)), 2)
        if len(r_list) >= 3:
            std_r_sqn = max(float(np.std(r_list, ddof=1)), 0.25)
            sqn = round(float(np.clip(np.sqrt(len(r_list)) * (float(np.mean(r_list)) / std_r_sqn), -5.0, 6.0)), 2)
        else:
            sqn = 0.0
        if len(r_list) >= 5:
            std_all = max(float(np.std(r_list, ddof=1)), 1e-4)
            sharpe_r = round(float(np.mean(r_list)) / std_all, 2)
            dn_r = [min(0.0, rv) for rv in r_list]
            dn_dev = math.sqrt(float(np.mean([d * d for d in dn_r])))
            sortino_r = round(float(np.mean(r_list)) / max(dn_dev, 1e-4), 2)
        else:
            sharpe_r, sortino_r = 0.0, 0.0
        chrono_trades = sorted(traded_rows, key=lambda x: x.get("entry_date", x.get("date", "")))
        eq_val, peak_eq, max_dd = 1.0, 1.0, 0.0
        for tr_it in chrono_trades:
            eq_val *= max(0.01, 1.0 + float(tr_it.get("return_pct", 0.0)) / 100.0)
            if eq_val > peak_eq: peak_eq = eq_val
            dd_pct = ((peak_eq - eq_val) / max(peak_eq, 1e-6)) * 100.0
            if dd_pct > max_dd: max_dd = dd_pct
        max_dd_pct = round(float(max_dd), 2)
    else:
        profit_factor_r, avg_win_r, avg_lose_r, avg_r, sqn, max_dd_pct, sharpe_r, sortino_r = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

    latest_result = traded_rows[0] if traded_rows else (all_verified[0] if all_verified else {"date": today_str, "entry_hm": "-", "plan_short": f"{tactic_type}({entry_mode[:10]})", "entry_str": fmt_px(plan_entry_price, is_jp, full_code), "exit_str": "-", "outcome": "⏳ 保有中・確定決済待機", "result_category": "NOTRADE", "is_win": None, "return_pct": 0.0, "r_mult": 0.0, "profit_val": 0.0, "hold_days": 1})
    return {
        "currency": "JPY" if is_jp else "USD",
        "win_count": win_count,
        "lose_count": lose_count,
        "scratch_count": scratch_count,
        "total_days": total_days,
        "notrade_count": notrade_count,
        "notrade_breakdown": notrade_breakdown,
        "verified_span_days": len(all_verified),
        "actual_win_rate": actual_win_rate,
        "decisive_win_rate": decisive_win_rate,
        "profit_factor": profit_factor_r,
        "profit_factor_r": profit_factor_r,
        "profit_factor_yen": profit_factor_yen,
        "sqn": sqn,
        "sharpe_r": sharpe_r,
        "sortino_r": sortino_r,
        "avg_r": avg_r,
        "avg_win_r": avg_win_r,
        "avg_lose_r": avg_lose_r,
        "max_dd_pct": max_dd_pct,
        "daily_r_map": daily_r_map,
        "total_profit_yen": total_profit_yen,
        "total_profit_native": total_profit_yen,
        "latest_result": latest_result,
        "history_rows": all_verified,
    }

def analyze_df(df_raw, code, name, theme, genre, macro, buzz_map, style, core_vol=True, core_inst=True, core_mom=True, total_capital=1000000, risk_tolerance_pct=2.0, shared_ledger=None, save_db=True, macro_10y_map=None, daily_2y_map=None, bench_30m_ret=None, earnings_days_left=None, news_by_code: dict = None, moomoo_extra: dict = None, dirty_out: list = None):
    try:
        df = normalize_ohlcv_df(df_raw, min_rows=25, full_code=code)
        if df is None: return None
        # 【KabuForge式】異常スパイクヒゲ・非正価格バーを隔離
        df = sanitize_ohlcv_anomaly_bars(df)
        if df is None or len(df) < 25: return None
        spec = get_style_spec(style); st_p = spec["pfx"]
        daily_df_5m = df.groupby("_trade_date").agg(Open=("Open", "first"), High=("High", "max"), Low=("Low", "min"), Close=("Close", "last"), Volume=("Volume", "sum")).sort_index()
        c, o, h, l, v = [np.array(df[col].values, dtype=float, copy=True).reshape(-1) for col in ["Close", "Open", "High", "Low", "Volume"]]

        mm_ex = moomoo_extra if isinstance(moomoo_extra, dict) else {}
        mm_cap = mm_ex.get("cap_dist") if isinstance(mm_ex.get("cap_dist"), dict) else {}
        mm_snap = mm_ex.get("snapshot") if isinstance(mm_ex.get("snapshot"), dict) else {}
        rt_snap_px = float(mm_snap.get("last_price") or 0.0)
        if rt_snap_px > 0 and math.isfinite(rt_snap_px) and _is_market_open_now(".T" in str(code).upper()) and str(df["_trade_date"].iloc[-1]) == now_market(".T" in str(code).upper()).strftime("%Y-%m-%d"):
            c[-1] = rt_snap_px
            h[-1] = max(float(h[-1]), rt_snap_px)
            l[-1] = min(float(l[-1]), rt_snap_px)
            df.iloc[-1, df.columns.get_loc("Close")] = rt_snap_px
            df.iloc[-1, df.columns.get_loc("High")] = h[-1]
            df.iloc[-1, df.columns.get_loc("Low")] = l[-1]

        cv = float(c[-1]); prev_day_close = float(daily_df_5m["Close"].iloc[-2]) if len(daily_df_5m) >= 2 else float(o[0])
        day_ret = float((cv - prev_day_close) / max(prev_day_close, 1e-4) * 100.0)

        today_bars = df[df["_trade_date"] == df["_trade_date"].iloc[-1]]
        to, th, tl, tc, tv = [today_bars[col].values.astype(float) for col in ["Open", "High", "Low", "Close", "Volume"]]
        stock_30m_ret = float(((tc[-1] - tc[-7]) / max(tc[-7], 1e-4)) * 100.0) if len(today_bars) >= 7 else 0.0
        if bench_30m_ret is not None:
            ref_30m = float(bench_30m_ret)
        else:
            m_key = "nk_fut" if ".T" in str(code) else "sp500"
            ref_30m = float(macro.get(m_key, {}).get("diff", 0.0)) * 0.3
        intraday_rs_30m = round(stock_30m_ret - ref_30m, 2)

        macro_10y = (macro_10y_map or {}).get(code) or _compute_single_10y_metrics(None, code)
        daily_2y = (daily_2y_map or {}).get(code) or _compute_single_daily_metrics(None, pd.Series(dtype=float), code)

        daily_cvar99 = None
        df_d_cl_cv = daily_2y.get("df_daily_clean")
        if df_d_cl_cv is not None and len(df_d_cl_cv) >= 31:
            try:
                dc_arr = df_d_cl_cv["Close"].values.astype(float)
                d_rets = np.diff(dc_arr) / np.maximum(dc_arr[:-1], 1e-4)
                dv99 = np.percentile(d_rets, 1)
                dtl = d_rets[d_rets <= dv99]
                daily_cvar99 = round(float(np.clip(abs(np.mean(dtl)) * 100.0 if len(dtl) > 0 else abs(dv99) * 100.0, 0.5, 35.0)), 2)
            except Exception:
                daily_cvar99 = None

        pdh_val = float(daily_2y.get("pdh", 0.0)) if daily_2y.get("has_data") and float(daily_2y.get("pdh", 0.0)) > 0 else (float(daily_df_5m["High"].iloc[-2]) if len(daily_df_5m) >= 2 else float(np.max(h)))
        pdl_val = float(daily_2y.get("pdl", 0.0)) if daily_2y.get("has_data") and float(daily_2y.get("pdl", 0.0)) > 0 else (float(daily_df_5m["Low"].iloc[-2]) if len(daily_df_5m) >= 2 else float(np.min(l)))
        ref_prev_close_lim = float(daily_2y.get("prev_close_1d", 0.0)) if (daily_2y.get("has_data") and float(daily_2y.get("prev_close_1d", 0.0)) > 0) else prev_day_close

        if daily_2y.get("has_data") and float(daily_2y.get("daily_atr14", 0.0)) > 0: atrv = max(float(daily_2y["daily_atr14"]), cv * 0.0115)
        elif len(daily_df_5m) >= 3:
            dh, dl, dc = [daily_df_5m[col].values.astype(float) for col in ["High", "Low", "Close"]]
            d_prev_c = np.roll(dc, 1); d_prev_c[0] = dc[0]
            atrv = max(float(np.mean(np.maximum(dh - dl, np.maximum(np.abs(dh - d_prev_c), np.abs(dl - d_prev_c)))[-14:])), cv * 0.0115)
        else:
            prev_c = np.roll(c, 1); prev_c[0] = c[0]
            atrv = max(float(np.mean(np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))[-14:])) * 1.8, cv * 0.0115)

        tot_tv = float(np.sum(tv))
        if tot_tv > 0:
            typ_t = (th + tl + tc) / 3.0
            vwap_today = float(np.sum(typ_t * tv) / tot_tv)
            vwap_var = max(float(np.sum(((typ_t - vwap_today) ** 2) * tv) / tot_tv), 0.0)
            vwap_std = math.sqrt(vwap_var)
            cum_pv_arr = np.cumsum(typ_t * np.maximum(tv, 1.0))
            cum_v_arr = np.cumsum(np.maximum(tv, 1.0))
            vwap_series_t = cum_pv_arr / cum_v_arr
            vwap_recent6 = vwap_series_t[-min(6, len(vwap_series_t)):]
            vwap_slope_up = bool(float(np.polyfit(np.arange(len(vwap_recent6)), vwap_recent6, 1)[0]) >= 0.0) if len(vwap_recent6) >= 3 else True
        else:
            vwap_today, vwap_std, vwap_slope_up = cv, 0.0, True
        last_bar_vol_spike = bool(float(tv[-1]) >= float(np.mean(tv[-6:-1])) * 1.20) if len(tv) >= 6 else True
        vwap_p1 = round_to_tse_tick(vwap_today + vwap_std, code, "nearest")
        vwap_p2 = round_to_tse_tick(vwap_today + 2.0 * vwap_std, code, "nearest")
        vwap_m1 = round_to_tse_tick(max(vwap_today - vwap_std, cv * 0.5), code, "nearest")
        vwap_m2 = round_to_tse_tick(max(vwap_today - 2.0 * vwap_std, cv * 0.5), code, "nearest")
        vwap_over_2sigma = bool(vwap_std > 0 and cv > (vwap_today + 2.0 * vwap_std))
        vwap_pullback_zone = bool(vwap_std > 0 and (vwap_today <= cv <= (vwap_today + vwap_std)))

        ob_support_px, ob_high_px = 0.0, 0.0
        if len(today_bars) >= 3:
            mean_tv = max(float(np.mean(tv)), 1.0)
            for bi_ob in range(len(today_bars) - 1, -1, -1):
                rng_b = max(float(th[bi_ob] - tl[bi_ob]), 1e-4)
                body_b = float(tc[bi_ob] - to[bi_ob])
                if float(tv[bi_ob]) >= mean_tv * 2.2 and (body_b / rng_b) >= 0.60:
                    ob_support_px = round_to_tse_tick(float(tl[bi_ob]), code, "floor")
                    ob_high_px = round_to_tse_tick(float(th[bi_ob]), code, "ceil")
                    break

        or15_n = min(3, len(today_bars))
        or15_low_today = float(np.min(tl[:or15_n])) if or15_n > 0 else cv
        or15_high_today = float(np.max(th[:or15_n])) if or15_n > 0 else cv

        is_jp = ".T" in code
        limit_up_px, limit_down_px, limit_up_tight = 0.0, 0.0, False
        if is_jp and ref_prev_close_lim > 0:
            lim_w = get_tse_price_limit(ref_prev_close_lim)
            limit_up_px = round_to_tse_tick(ref_prev_close_lim + lim_w, code, "floor")
            limit_down_px = round_to_tse_tick(max(ref_prev_close_lim - lim_w, 1.0), code, "ceil")
            rem_up_pct = ((limit_up_px - cv) / max(cv, 1e-4)) * 100.0
            limit_up_tight = bool(rem_up_pct < 1.5)

        code_u = str(code).strip().upper()
        matched_news_list = (news_by_code.get(code_u, []) if isinstance(news_by_code, dict) else [])
        rel_news_obj = matched_news_list[0] if matched_news_list else None
        rel_news_title = rel_news_obj["title"] if rel_news_obj else ""

        news_catalyst_adj = 0.0
        news_catalyst_label = ""
        is_bearish_news = False
        if rel_news_obj:
            imp_sc = float(rel_news_obj.get("impact_score", 65))
            is_brk_n = bool(rel_news_obj.get("is_breaking", False))
            is_crs_n = bool(rel_news_obj.get("cross_verified", False))
            is_bearish_news = _has_bearish_news_keyword(rel_news_title)
            if is_bearish_news:
                news_catalyst_adj = -min(12.0, 5.0 + max(0.0, imp_sc - 60.0) * 0.15 + (2.5 if is_brk_n else 0.0))
                news_catalyst_label = f"⚠️ 悪材料速報反応 ({news_catalyst_adj:.1f}pt): {rel_news_title[:28]}"
            else:
                news_catalyst_adj = min(6.5, 1.5 + max(0.0, imp_sc - 65.0) * 0.10 + (2.0 if is_brk_n else 0.0) + (1.0 if is_crs_n else 0.0))
                news_catalyst_label = f"⚡ 好材料速報反応 (+{news_catalyst_adj:.1f}pt): {rel_news_title[:28]}"

        base_buzz_hits = int((buzz_map or {}).get(code, {}).get("news_hits", 0))
        news_hits = max(base_buzz_hits, len(matched_news_list))
        q_adv = compute_advanced_quant_indicators(c, o, h, l, v, daily_df=daily_df_5m, news_hits=news_hits, df=df, real_daily_yz_vol=(float(daily_2y["daily_yz_vol"]) if daily_2y.get("has_data") else None))
        qm = compute_quantum_wave_metrics(c, h, l, v, o=o, rsi_val=q_adv["rsi"], upper_wick_val=q_adv["upper_wick_pressure"])
        ms = compute_inst_microstructure(c, h, l, v)

        long_10y_score, cagr_10y, pos_10y_pct, poc_10y_price, ma200w_dev_pct = float(macro_10y.get("long_10y_score", 50)), float(macro_10y.get("cagr_10y", 0.0)), float(macro_10y.get("pos_10y_pct", 50.0)), float(macro_10y.get("poc_10y_price", 0.0)), float(macro_10y.get("ma200w_dev_pct", 0.0))
        daily_trend_score = float(daily_2y.get("daily_trend_score", 50))
        combat_prof = get_ticker_combat_profile(code, genre, rvol=q_adv["rvol"], yz_vol=q_adv["yz_vol"])
        tier_str = str(combat_prof.get("tier_class", ""))
        ofi_z = compute_smoothed_clv_z(c, h, l, v, day_bars_count=len(today_bars))

        r20 = int(np.sum(np.diff(c[-21:]) > 0)) if len(c) >= 21 else 10
        base_tech_score = float(np.clip((r20 / 20.0) * 100.0 * 0.65 + (q_adv["eff_pct"] * 0.35), 10.0, 95.0))
        inst_flow_score = float(np.clip(50.0 + ofi_z * 14.0 + (0.5 - q_adv["vpin"]) * 35.0, 10.0, 98.0))
        bb_exp_score = float(np.clip(35.0 + (q_adv["bb_exp_ratio"] - 0.8) * 32.0, 10.0, 98.0))
        vol_spike_score = float(np.clip(30.0 + q_adv["vol_spike_bull_pct"] * 2.5, 10.0, 98.0))

        mm_big_ratio = float(mm_cap.get("big_net_ratio", 0.0) or 0.0)
        mm_inst_adj = float(np.clip(mm_big_ratio * 12.0, -5.0, 5.0)) if mm_cap else 0.0
        mm_kline_active = bool(mm_ex.get("kline_active"))
        mm_cap_active = bool(mm_cap)
        mm_snap_active = bool(mm_snap)
        mm_active = bool(mm_kline_active or mm_cap_active or mm_snap_active)
        mm_cap_summary = ""
        if mm_cap:
            inst_net_v = float(mm_cap.get("inst_net_total", 0.0) or 0.0)
            unit_c = "円" if is_jp else "$"
            mm_cap_summary = f"特大口＋大口純流入 {inst_net_v:+,.0f}{unit_c} (全体比 {mm_big_ratio*100:+.1f}%)"
        mm_turnover_rate = mm_snap.get("turnover_rate")
        mm_tr_bonus = float(np.clip((float(mm_turnover_rate) - 1.5) * 0.8, 0.0, 3.5)) if (mm_turnover_rate is not None and float(mm_turnover_rate) > 1.5) else 0.0

        is_30m_rs_leader = bool(intraday_rs_30m >= 0.8 and cv >= vwap_today)
        core_vol_score = float(qm["q_score"]) * 0.60 + bb_exp_score * 0.40
        core_inst_score = float(np.clip(float(ms["ms_score"]) * 0.52 + inst_flow_score * 0.48 + (6.0 if is_30m_rs_leader else 0.0) + (3.5 if ob_support_px > 0 else 0.0) + mm_inst_adj, 10.0, 99.0))
        core_mom_score = float(np.clip(float(q_adv["surge_attention_score"]) * 0.55 + vol_spike_score * 0.45 + mm_tr_bonus, 10.0, 99.0))

        m_bias = compute_ticker_macro_bias(code, genre, macro)
        rs_alpha = round(float(daily_2y["latest_rs_alpha"]), 2) if daily_2y.get("has_data") else round(day_ret - m_bias, 2)
        w_vol, w_inst, w_mom, w_1d, w_10y = spec["w"]
        # 【QuantG式】Rank IC連動の自動重み補正乗数を適用
        _af_w = load_auto_factor_weights()
        w_vol *= float(_af_w.get("core_vol", 1.0))
        w_inst *= float(_af_w.get("core_inst", 1.0))
        w_mom *= float(_af_w.get("core_mom", 1.0))
        w_1d *= float(_af_w.get("daily_1d", 1.0))
        w_10y *= float(_af_w.get("weekly_10y", 1.0))

        if st_p == "スキャルピング":
            fit_bonus = (4.5 if q_adv["yz_vol"] >= 0.35 else 0.0) + (4.0 if q_adv["rvol"] >= 1.2 else 0.0) + (3.5 if abs(ofi_z) >= 0.6 else 0.0) + (2.0 if ("Tier2" in tier_str or "Tier3" in tier_str) else (-8.0 if "Tier4" in tier_str else 0.0))
            style_fit_bonus = float(np.clip(fit_bonus, -10.0, 12.0))
        elif st_p == "スイングトレード":
            fit_bonus = (4.5 if ms["hurst"] >= 0.55 else 0.0) + (4.0 if ms["kyle_stealth"] >= 62.0 else 0.0) + (4.0 if (daily_2y.get("bull_po") or daily_2y.get("bear_po")) else 0.0) + (3.5 if abs(rs_alpha) >= 1.0 else 0.0) + (-7.0 if ("Tier3" in tier_str and q_adv["eff_pct"] < 35) else 0.0)
            style_fit_bonus = float(np.clip(fit_bonus, -10.0, 14.0))
        elif st_p == "バイ＆ホールド":
            fit_bonus = (min((cagr_10y - 10.0) * 0.35 + 4.0, 8.0) if cagr_10y >= 12.0 else 0.0) + (4.0 if (ma200w_dev_pct >= 0.0 and macro_10y.get("ma200w_slope_up", True)) else 0.0) + (3.0 if daily_2y.get("ma200_dev_pct", 0.0) >= 0.0 else 0.0) + (4.5 if ("Tier1" in tier_str or "Tier4" in tier_str) else 0.0) + (-10.0 if (("Tier3" in tier_str and cagr_10y < 5.0) or ma200w_dev_pct < -10.0) else 0.0)
            style_fit_bonus = float(np.clip(fit_bonus, -12.0, 16.0))
        else:
            fit_bonus = (4.5 if q_adv["eff_pct"] >= 45 else 0.0) + (3.5 if abs(cv - vwap_today) / max(vwap_today, 1e-4) <= 0.015 else 0.0) + (2.5 if daily_2y.get("bull_po") else 0.0)
            style_fit_bonus = float(np.clip(fit_bonus, -6.0, 10.0))

        vwap_band_adj = 2.5 if vwap_pullback_zone else (-4.5 if vwap_over_2sigma else 0.0)

        weighted_sum = base_tech_score * 1.0 + daily_trend_score * w_1d + long_10y_score * w_10y
        total_weight = 1.0 + w_1d + w_10y
        if core_vol: weighted_sum += core_vol_score * w_vol; total_weight += w_vol
        if core_inst: weighted_sum += core_inst_score * w_inst; total_weight += w_inst
        if core_mom: weighted_sum += core_mom_score * w_mom; total_weight += w_mom

        tot_win = float(np.clip((weighted_sum / total_weight) + style_fit_bonus * 0.65, 5.0, 97.8))
        rvol_penalty = -4.5 if q_adv["rvol"] < combat_prof["min_rvol_req"] else 0.0
        raw_expect_pct = float(np.clip(tot_win * 0.85 + ofi_z * 3.8 + m_bias * 1.8 + style_fit_bonus * 0.45 + vwap_band_adj + rvol_penalty + news_catalyst_adj + 6.0, 5.0, 99.5))

        if core_vol and q_adv["bb_exp_ratio"] >= 1.35 and not (q_adv["rsi"] > 75.0 and q_adv["upper_wick_pressure"] > 45.0): qm["q_state"] = f"🧠 BBスクイーズ拡大初動 ({q_adv['bb_exp_ratio']}x)"
        if is_30m_rs_leader: ms["ms_regime"] = f"🏛️ 機関資金・30分RS逆行高リーダー ({intraday_rs_30m:+.2f}%)"
        elif core_mom and q_adv["vol_spike_bull_pct"] >= 10.0: ms["ms_regime"] = f"⚠️ 出来高スパイク実体陽線頻度 {q_adv['vol_spike_bull_pct']}%"

        is_mkt_open = _is_market_open_now(is_jp)
        if is_mkt_open and len(today_bars) > 0:
            today_open_px = float(today_bars["Open"].iloc[0])
            pgap = round(float(((today_open_px - prev_day_close) / max(prev_day_close, 1e-4)) * 100.0), 2)
            pest = round_to_tse_tick(today_open_px, code, "nearest")
            pts_label_title = "📊 当日確定始値(Open) ＆ 実測寄付きギャップ率（※場中実測値）"
        else:
            news_gap_bias = float(np.clip(news_catalyst_adj * 0.12, -1.2, 0.8))
            pgap = round(float(np.clip(m_bias * 0.75 + ofi_z * 0.25 + news_gap_bias, -3.5, 4.5)), 2)
            pest = round_to_tse_tick(prev_day_close * (1.0 + pgap / 100.0), code, "nearest")
            pts_label_title = "📊 理論寄付き試算値（前日終値×マクロ・資金フロー推計）"
        vwap_rounded = round_to_tse_tick(vwap_today, code, "nearest")

        hist_gu_rate = float(np.mean(daily_df_5m["Open"].values[1:].astype(float) > daily_df_5m["Close"].values[:-1].astype(float))) * 100.0 if len(daily_df_5m) >= 3 else 50.0
        gu_prob_pct = round(float(np.clip(hist_gu_rate * 0.65 + (50.0 + pgap * 10.0) * 0.35, 5.0, 95.0)), 1)
        n_bar_chk = min(20, len(c)); c_sub20, o_sub20, h_sub20, l_sub20 = c[-n_bar_chk:], o[-n_bar_chk:], h[-n_bar_chk:], l[-n_bar_chk:]
        intraday_bull_pct = round(float(np.clip((float(np.mean(c_sub20 > o_sub20)) * 100.0) * 0.65 + (float(np.mean(np.clip((c_sub20 - o_sub20) / np.maximum(h_sub20 - l_sub20, 1e-4), -1.0, 1.0))) * 50.0 + 50.0) * 0.35, 5.0, 95.0)), 1)

        ma25_now, ma75_now = float(daily_2y.get("ma25", 0.0)), float(daily_2y.get("ma75", 0.0))
        prev_trend_weak = (cv < ma25_now * 0.992) if ma25_now > 0 else ((cv < float(np.mean(daily_df_5m["Close"].values[-5:].astype(float))) * 0.992) if len(daily_df_5m) >= 5 else False)

        u_wick_now, l_wick_now = float(q_adv.get("upper_wick_pressure", 0.0)), float(q_adv.get("lower_wick_support", 0.0))
        bull_edge, bear_edge = compute_directional_edges(ofi_z, q_adv["rsi"], prev_trend_weak, float(ms.get("hurst", 0.50)), u_wick_now, l_wick_now, rel_news_title=rel_news_title, rs_alpha=rs_alpha, below_vwap=(cv < vwap_today), daily_ctx=daily_2y, macro_10y=macro_10y, cv=cv)
        if is_30m_rs_leader:
            bull_edge = round(bull_edge + 5.0, 2)
        if vwap_pullback_zone:
            bull_edge = round(bull_edge + 3.0, 2)
        tactic_now = determine_tactic_classification(code, genre, ofi_z, q_adv["vpin"], q_adv["rsi"], pgap, round(raw_expect_pct, 1), prev_trend_weak, qm, ms, rel_news_title=rel_news_title, style=style, upper_wick_pressure=u_wick_now, lower_wick_support=l_wick_now, cv=cv, vwap_today=vwap_today, rs_alpha=rs_alpha, daily_ctx=daily_2y, macro_10y=macro_10y)
        is_short_now = (tactic_now in ("Type-S1", "Type-S2")) and spec["allow_short"]

        df_d_clean = daily_2y.get("df_daily_clean")
        if spec["tf"] == "1d" and df_d_clean is not None and len(df_d_clean) >= 5:
            lb_n = 5 if st_p == "スイングトレード" else 20
            rec_lows = df_d_clean["Low"].values[-lb_n:].astype(float)
            rec_highs = df_d_clean["High"].values[-lb_n:].astype(float)
        else:
            rec_lows, rec_highs = l[-5:], h[-5:]

        sl_delta_cur, tp_delta_cur = compute_style_tp_sl_deltas(cv, atrv, is_short_now, style, combat_prof, code, recent_lows=rec_lows, recent_highs=rec_highs)
        wall_rr_note = ""
        if spec["tf"] == "5m":
            if not is_short_now:
                if pos_10y_pct >= 90.0 and (poc_10y_price <= 0 or cv >= poc_10y_price): tp_delta_cur *= 1.10
                elif poc_10y_price > cv and (poc_10y_price - cv) < tp_delta_cur:
                    wall_dist = max((poc_10y_price - cv) * 0.94, 0.0)
                    tp_delta_cur = min(tp_delta_cur, wall_dist)
                    if (tp_delta_cur / max(sl_delta_cur, 1e-4)) < 1.35:
                        wall_rr_note = " / ⚠️直上壁/支持帯接近(RR低下)"
                for res_ma in (ma25_now, ma75_now):
                    if res_ma > cv and (res_ma - cv) < tp_delta_cur * 0.85:
                        wall_dist = max((res_ma - cv) * 0.95, 0.0)
                        tp_delta_cur = min(tp_delta_cur, wall_dist)
                        if (tp_delta_cur / max(sl_delta_cur, 1e-4)) < 1.35:
                            wall_rr_note = " / ⚠️直上壁/支持帯接近(RR低下)"
            else:
                for sup_lv in (ma25_now, ma75_now, poc_10y_price):
                    if 0 < sup_lv < cv and (cv - sup_lv) < tp_delta_cur * 0.85:
                        wall_dist = max((cv - sup_lv) * 0.95, 0.0)
                        tp_delta_cur = min(tp_delta_cur, wall_dist)
                        if (tp_delta_cur / max(sl_delta_cur, 1e-4)) < 1.35:
                            wall_rr_note = " / ⚠️直上壁/支持帯接近(RR低下)"

        exec_score, exec_grade, exec_detail = evaluate_execution_quality_gate(is_short_now, prev_trend_weak, cv, vwap_today, int(q_adv["eff_pct"]), bull_edge, bear_edge, float(q_adv["rvol"]), float(combat_prof["min_rvol_req"]), u_wick_now, l_wick_now, daily_ctx=daily_2y, macro_10y=macro_10y, macro=macro, rs_alpha=rs_alpha, earnings_days_left=earnings_days_left, vwap_over_2sigma=vwap_over_2sigma, limit_up_tight=(limit_up_tight if spec["tf"] == "5m" else False), full_code=code)
        if wall_rr_note:
            exec_detail += wall_rr_note
        base_exec_score, base_exec_grade = exec_score, exec_grade
        if is_bearish_news and (not is_short_now):
            exec_score = min(exec_score, 3)
            exec_grade = "🟡 Grade-C: 悪材料警戒・様子見推奨"
            exec_detail += " / ⚠️悪材料速報検知キャップ(スコア上限3)"
        if spec["tf"] == "5m":
            slope_matches = (not vwap_slope_up) if is_short_now else vwap_slope_up
            if not slope_matches:
                exec_score = max(0, exec_score - 1)
                base_exec_score = max(0, base_exec_score - 1)
                exec_detail += " / ⚠️VWAP傾き逆行減点(-1)"
                if exec_score < 4:
                    exec_grade = "🟡 Grade-C: 様子見・VWAP傾き逆行注意"
                if base_exec_score < 4:
                    base_exec_grade = "🟡 Grade-C: 様子見・VWAP傾き逆行注意"
        if is_short_now:
            tpv, slv = round_to_tse_tick(max(cv - tp_delta_cur, cv * 0.5), code, "floor"), round_to_tse_tick(cv + sl_delta_cur, code, "ceil")
            if spec["tf"] == "5m" and is_jp and limit_down_px > 0 and tpv <= limit_down_px:
                tk_d = get_tse_tick_step(limit_down_px, code)
                lim_cap_d = round_to_tse_tick(limit_down_px + tk_d, code, "ceil")
                if lim_cap_d < cv:
                    tpv = max(tpv, lim_cap_d)
                else:
                    tpv = round_to_tse_tick(min(cv, lim_cap_d), code, "ceil")
                    exec_score = min(exec_score, 2)
                    base_exec_score = min(base_exec_score, 2)
                    exec_grade = "🟡 Grade-C: 様子見（ストップ安張り付き・下値余地なし）"
                    base_exec_grade = exec_grade
                    exec_detail += " / ⚠️S安張り付き下値余地なし"
        else:
            tpv, slv = round_to_tse_tick(cv + tp_delta_cur, code, "ceil"), round_to_tse_tick(max(cv - sl_delta_cur, cv * 0.5), code, "floor")
            hvn_wall_px = float(daily_2y.get("hvn_wall_price", 0.0))
            if hvn_wall_px > cv and tpv > hvn_wall_px:
                hvn_cap_px = round_to_tse_tick(hvn_wall_px * 0.995, code, "floor")
                if hvn_cap_px > cv:
                    tpv = min(tpv, hvn_cap_px)
                else:
                    tpv = round_to_tse_tick(cv, code, "nearest")
                    exec_score = min(exec_score, 3)
                    base_exec_score = min(base_exec_score, 3)
                    exec_detail += " / ⚠️直上HVN壁接近(余地不足)"
            if spec["tf"] == "5m" and is_jp and limit_up_px > 0 and tpv >= limit_up_px:
                tk_u = get_tse_tick_step(limit_up_px, code)
                lim_cap_u = round_to_tse_tick(limit_up_px - tk_u, code, "floor")
                if lim_cap_u > cv:
                    tpv = min(tpv, lim_cap_u)
                else:
                    tpv = round_to_tse_tick(max(cv, lim_cap_u), code, "floor")
                    limit_up_tight = True
                    exec_score = min(exec_score, 2)
                    base_exec_score = min(base_exec_score, 2)
                    exec_grade = "🟡 Grade-C: 様子見（ストップ高張り付き・上値余地なし）"
                    base_exec_grade = exec_grade
                    exec_detail += " / ⚠️S高張り付き上値余地なし"

        usdjpy_now = float((macro or {}).get("usdjpy", {}).get("price") or 150.0)
        allow_odd_now = (not is_short_now) and (spec["tf"] == "1d")
        lot_info = compute_japanese_lot_sizing(cv, slv, total_capital, risk_tolerance_pct, is_jp, spec["lot_mul"], lot_cap_mult=combat_prof["lot_cap_mult"], earnings_days_left=earnings_days_left, usdjpy=usdjpy_now, allow_odd_lot=allow_odd_now)
        tp_pct_disp, sl_pct_disp = round((tpv - cv) / max(cv, 1e-4) * 100, 1), round((slv - cv) / max(cv, 1e-4) * 100, 1)
        tp_sign, sl_sign = ("+" if tp_pct_disp > 0 else ""), ("+" if sl_pct_disp > 0 else "")

        active_boosts_tuple = tuple(sorted([k for k, f in [("core_vol", core_vol), ("core_inst", core_inst), ("core_mom", core_mom)] if f]))
        strat = select_dynamic_strategy(code.replace(".T", ""), style, ofi_z, q_adv["vpin"], q_adv["cvar99"], q_adv["rsi"], lot_info, fmt_px(pest, is_jp, code), fmt_px(vwap_rounded, is_jp, code), f"{fmt_px(tpv, is_jp, code)}({tp_sign}{tp_pct_disp}%)", f"{fmt_px(slv, is_jp, code)}({sl_sign}{sl_pct_disp}%)", qm, ms, name=name, theme=theme, rel_news_title=rel_news_title, pgap=pgap, expect_pct=round(raw_expect_pct, 1), prev_trend_weak=prev_trend_weak, full_code=code, genre=genre, upper_wick_pressure=u_wick_now, lower_wick_support=l_wick_now, cv=cv, vwap_today=vwap_today, rs_alpha=rs_alpha, macro_10y=macro_10y, daily_2y=daily_2y)
        forward_test = record_and_verify_daily_Forward_test(df, code, strat, pest, vwap_rounded, tpv, slv, lot_info["shares"], style, total_capital=total_capital, risk_tolerance_pct=risk_tolerance_pct, shared_ledger=shared_ledger, save_db=save_db, genre=genre, daily_2y=daily_2y, macro_10y=macro_10y, active_boosts=active_boosts_tuple, dirty_out=dirty_out)

        ft_decisive_k = int(forward_test.get("win_count", 0)) + int(forward_test.get("lose_count", 0))
        ft_wr_k = float(forward_test.get("decisive_win_rate", 0.0))
        ft_aw_k = float(forward_test.get("avg_win_r", 0.0))
        ft_al_k = float(forward_test.get("avg_lose_r", 0.0))
        ft_pf_k = float(forward_test.get("profit_factor", 0.0))
        if ft_decisive_k >= 5 and ft_aw_k > 0.0 and ft_al_k > 0.0 and ft_pf_k >= 1.0:
            p_k = float(np.clip(ft_wr_k / 100.0, 0.0, 1.0))
            b_k = ft_aw_k / max(ft_al_k, 1e-4)
            kelly_full_pct = max(0.0, p_k - ((1.0 - p_k) / max(b_k, 0.1))) * 100.0
            kelly_pct = round(float(np.clip(kelly_full_pct * 0.25, 0.0, 15.0)), 1)
            kelly_valid = True
        else:
            kelly_pct = 0.0
            kelly_valid = False

        ft_days = int(forward_test.get("total_days", 0))
        ft_wr = float(forward_test.get("actual_win_rate", 50.0))
        ft_pf = float(forward_test.get("profit_factor", 0.0))
        ft_sqn = float(forward_test.get("sqn", 0.0))
        ft_prof = float(forward_test.get("total_profit_native", forward_test.get("total_profit_yen", 0.0)))

        ev_r = round(float(forward_test.get("avg_r", 0.0)), 3)
        bayes_w = float(ft_days) / (float(ft_days) + 15.0)
        ft_bonus = 0.0
        if ft_days >= 4:
            if ft_wr < 45.0 or ft_pf < 0.95 or ft_prof < 0:
                exec_score = min(exec_score, 3)
                base_exec_score = min(base_exec_score, 3)
                exec_grade = "🟡 Grade-C: アルゴ相性注意・見送り推奨（過去検証PF/勝率未達）"
                base_exec_grade = exec_grade
                exec_detail += f" / ⚠️過去検証未達(勝率{ft_wr:.1f}%/PF={ft_pf:.2f})"
            elif ft_wr >= 60.0 and ft_pf >= 1.5 and ft_sqn >= 1.2:
                exec_detail += f" / 🏆実証優良(勝率{ft_wr:.1f}%/PF={ft_pf:.2f}/SQN={ft_sqn:.2f})"

        if is_short_now:
            short_base_tech = float(np.clip(((20 - r20) / 20.0) * 100.0 * 0.65 + (q_adv["eff_pct"] * 0.35), 10.0, 95.0))
            short_inst_flow = float(np.clip(50.0 + (-ofi_z) * 14.0 + (q_adv["vpin"] - 0.5) * 35.0, 10.0, 98.0))
            inv_q_score = 100.0 - float(qm["q_score"])
            dir_surge_score = float(np.clip(50.0 + (float(q_adv["surge_attention_score"]) - 50.0) * (1.0 if ofi_z <= 0 else -0.5), 10.0, 98.0))
            short_tot_win = float(np.clip((short_base_tech + inv_q_score * 0.80 + ms["ms_score"] * 0.80 + short_inst_flow * 0.80 + dir_surge_score * 0.65) / 4.05, 10.0, 97.8))
            short_news_adj = abs(news_catalyst_adj) * 0.65 if is_bearish_news else (-news_catalyst_adj * 0.50)
            pre_bayes_expect = float(np.clip(short_tot_win * 0.82 + bear_edge * 0.42 + u_wick_now * 0.12 + (-m_bias) * 1.8 + style_fit_bonus * 0.40 + rvol_penalty + short_news_adj + 4.0, 5.0, 98.5))
        else:
            pre_bayes_expect = float(np.clip(raw_expect_pct, 5.0, 98.5))

        emp_implied_expect = float(np.clip(55.0 + ev_r * 32.0, 15.0, 96.0))
        expect_pct = round(float(np.clip((1.0 - bayes_w) * pre_bayes_expect + bayes_w * emp_implied_expect, 5.0, 98.5)), 1)
        calibrated_expect_pct = expect_pct
        eff_news_delta_for_base = (abs(news_catalyst_adj) * 0.65 if (is_short_now and is_bearish_news) else (-news_catalyst_adj * 0.50 if is_short_now else news_catalyst_adj)) * (1.0 - bayes_w)

        edge = round((expect_pct - 50.0) / 10.0 + abs(ofi_z) * 0.5, 2)
        if strat.get("side") == "SHORT":
            t_num, t_lbl, t_col, t_bg = (10, "【📉S級空売り：過熱天井・下落急襲モード】", "#fff", "linear-gradient(90deg,#9f1239,#be123c)") if expect_pct >= 88.0 else ((9, "【📉A級空売り：VWAP割れ順張りショート】", "#fff", "linear-gradient(90deg,#be123c,#6d28d9)") if expect_pct >= 78.0 else (8, "【📉空売り優位：反落収益化モード】", "#fff", "linear-gradient(90deg,#881337,#4c1d95)"))
        else:
            t_num, t_lbl, t_col, t_bg = (10, "【Lv.10：🔥S級・全力買い突破】", "#fff", "linear-gradient(90deg,#7e22ce,#dc2626)") if expect_pct >= 90.0 else ((9, "【Lv.9：⚡超強気順張り買い】", "#fff", "linear-gradient(90deg,#0369a1,#1d4ed8)") if expect_pct >= 80.0 else ((7, "【Lv.7：⭕押し目買い優位】", "#e2e8f0", "linear-gradient(90deg,#065f46,#0f766e)") if expect_pct >= 65.0 else (5, "【Lv.5：⚖️中立・押し目待機】", "#e2e8f0", "linear-gradient(90deg,#334155,#1e293b)")))

        factor_raw = {
            "base_tech_score": round(base_tech_score, 2),
            "daily_trend_score": round(daily_trend_score, 2),
            "long_10y_score": round(long_10y_score, 2),
            "core_vol_score": round(core_vol_score, 2),
            "core_inst_score": round(core_inst_score, 2),
            "core_mom_score": round(core_mom_score, 2),
            "style_fit_bonus": round(style_fit_bonus, 2),
            "vwap_band_adj": round(vwap_band_adj, 2),
            "rvol_penalty": round(rvol_penalty, 2),
            "news_catalyst_adj": round(news_catalyst_adj, 2),
            "ft_bonus": round(ft_bonus, 2),
            "pre_bayes_expect": round(pre_bayes_expect, 2),
            "emp_implied_expect": round(emp_implied_expect, 2),
            "bayes_w": round(bayes_w, 4),
            "raw_expect_pct": round(raw_expect_pct, 2),
            "sector_mom_adj": 0.0,
            "q_fft_diag": float(qm.get("q_fft_diag", 0.0)),
            "daily_cvar99": daily_cvar99,
        }

        if is_short_now:
            raw_half_intent = cv - abs(slv - cv) * 1.3
            clamped_half_intent = max(raw_half_intent, cv - max(cv - tpv, 0.0) * 0.65) if tpv < cv else raw_half_intent
            half_tp_intent = round_to_tse_tick(clamped_half_intent, code, "floor")
        else:
            raw_half_intent = cv + abs(cv - slv) * 1.3
            clamped_half_intent = min(raw_half_intent, cv + max(tpv - cv, 0.0) * 0.65) if tpv > cv else raw_half_intent
            half_tp_intent = round_to_tse_tick(clamped_half_intent, code, "ceil")

        order_intent = {
            "symbol": code,
            "side": "SELL" if is_short_now else "BUY",
            "qty": int(lot_info.get("shares", 0)),
            "entry_limit_px": float(vwap_rounded),
            "tp_px": float(tpv),
            "sl_px": float(slv),
            "half_tp_px": float(half_tp_intent),
            "valid_until_iso": (now_jst() + timedelta(hours=6)).isoformat(),
            "idempotency_key": hashlib.md5(f"{code}_{style}_{now_jst().strftime('%Y%m%d')}_{tactic_now}".encode()).hexdigest()[:16],
        }

        data_span_label = f"週足{macro_10y.get('years_span','-')} / 5m {len(daily_df_5m)}D"
        macro_10y_serializable = {k: v for k, v in macro_10y.items() if k != "df_weekly_clean"}
        daily_2y_serializable = {k: v for k, v in daily_2y.items() if k not in ("df_daily_clean", "daily_rs_alpha_map")}
        return {"full_code": code, "code": code.replace(".T", ""), "name": name, "genre": genre, "theme": theme, "combat_tier": combat_prof["tier_class"], "combat_cost_pct": round(combat_prof["cost_rate"] * 100, 2), "exec_grade": exec_grade, "exec_score": exec_score, "base_exec_grade": base_exec_grade, "base_exec_score": base_exec_score, "exec_detail": exec_detail, "earnings_days_left": earnings_days_left, "news_catalyst_adj": round(news_catalyst_adj, 1), "news_catalyst_label": news_catalyst_label, "news_bayes_weight": round(float(1.0 - bayes_w), 4), "rel_news_title": rel_news_title, "prev_trend_weak": prev_trend_weak, "base_expect_no_news": round(float(np.clip(expect_pct - eff_news_delta_for_base, 5.0, 98.5)), 1), "base_buzz_hits": base_buzz_hits, "rs_alpha": rs_alpha, "intraday_rs_30m": intraday_rs_30m, "or15_low": or15_low_today, "or15_high": or15_high_today, "pdh": pdh_val, "pdl": pdl_val, "ob_support_px": ob_support_px, "ob_high_px": ob_high_px, "limit_up_px": limit_up_px, "limit_down_px": limit_down_px, "limit_up_tight": limit_up_tight, "vwap_p1": vwap_p1, "vwap_p2": vwap_p2, "vwap_m1": vwap_m1, "vwap_m2": vwap_m2, "vwap_over_2sigma": vwap_over_2sigma, "vwap_slope_up": vwap_slope_up, "last_bar_vol_spike": last_bar_vol_spike, "ev_r": ev_r, "calibrated_expect_pct": calibrated_expect_pct, "style_fit_bonus": round(style_fit_bonus, 1), "factor_raw": factor_raw, "order_intent": order_intent, "macro_10y": macro_10y_serializable, "daily_2y": daily_2y_serializable, "price": fmt_px(cv, is_jp, code), "raw_close": cv, "raw_tp": tpv, "raw_sl": slv, "raw_vwap": vwap_rounded, "tp_price": fmt_px(tpv, is_jp, code), "tp_pct": tp_pct_disp, "sl_price": fmt_px(slv, is_jp, code), "sl_pct": sl_pct_disp, "vwap_price": fmt_px(vwap_rounded, is_jp, code), "inst_score": int(np.clip(round((ms["ms_score"] + inst_flow_score) * 0.5), 10, 99)), "vpin": q_adv["vpin"], "ofi_z": round(ofi_z, 2), "yz_vol": q_adv["yz_vol"], "cvar95": q_adv["cvar95"], "cvar99": q_adv["cvar99"], "daily_cvar99": daily_cvar99, "eff_pct": q_adv["eff_pct"], "kelly_pct": kelly_pct, "kelly_valid": kelly_valid, "bb_exp_ratio": q_adv["bb_exp_ratio"], "vol_spike_bull_pct": q_adv["vol_spike_bull_pct"], "upper_wick_pressure": u_wick_now, "lower_wick_support": l_wick_now, "bull_edge": bull_edge, "bear_edge": bear_edge, "q_score": qm["q_score"], "q_tunnel": qm["q_tunnel"], "q_coherence": qm["q_coherence"], "q_fft_diag": qm["q_fft_diag"], "q_entropy": qm["q_entropy"], "q_state": qm["q_state"], "ms_score": ms["ms_score"], "hurst": ms["hurst"], "kyle_lambda": ms["kyle_lambda"], "kyle_stealth": ms["kyle_stealth"], "kyle_normalized": bool(ms.get("kyle_normalized", False)), "ms_regime": ms["ms_regime"], "expect_pct": round(expect_pct, 1), "surge_attention_score": q_adv["surge_attention_score"], "rvol": q_adv["rvol"], "news_hits": news_hits, "pts_est_price": fmt_px(pest, is_jp, code), "pts_gap_pct": pgap, "pts_label_title": pts_label_title, "diff": round(day_ret, 2), "prob": gu_prob_pct, "intraday_win_rate": intraday_bull_pct, "total_win_rate": round(tot_win, 1), "rsi": q_adv["rsi"], "payoff": q_adv["payoff"], "edge": edge, "ai_score": int(np.clip(round(expect_pct * 0.92 + 4), 10, 99)), "tier_num": t_num, "tier_label": t_lbl, "tier_color": t_col, "tier_bg": t_bg, "lot_info": lot_info, "strat": strat, "forward_test": forward_test, "moomoo_active": mm_active, "moomoo_kline_active": mm_kline_active, "moomoo_cap_active": mm_cap_active, "moomoo_snap_active": mm_snap_active, "data_span_label": data_span_label, "moomoo_cap_summary": mm_cap_summary, "moomoo_turnover_rate": mm_turnover_rate}
    except Exception as e: record_system_error("analyze_df", e, f"Code: {code}"); return None
# === app.py PART 4/5 END ===
# === app.py PART 5/5 START ===
_TICKER_5M_CACHE = {}
_MAX_5M_CACHE_ITEMS = 100

def _download_5m_pool(codes: list) -> dict:
    now_t = time.time()
    out_cached = {}
    missing_codes = []
    with _BAR_CACHE_LOCK:
        for c_chk in codes:
            c_s = str(c_chk)
            is_jp_c = c_s.endswith(".T")
            ttl_c = 90.0 if _is_market_open_now(is_jp_c) else 300.0
            ent = _TICKER_5M_CACHE.get(c_s)
            if isinstance(ent, tuple) and len(ent) == 2 and (now_t - float(ent[0])) <= ttl_c and ent[1] is not None and not ent[1].empty:
                out_cached[c_s] = ent[1]
            else:
                missing_codes.append(c_s)
    if not missing_codes:
        return out_cached

    jp_codes = [c for c in missing_codes if c.endswith(".T")]
    us_codes = [c for c in missing_codes if not c.endswith(".T")]

    def _fetch_group(grp_codes: list, tag: str) -> dict:
        out_g = {}
        if not grp_codes:
            return out_g
        for p_str in ("60d", "1mo", "15d"):
            try:
                raw_g = yf.download(
                    grp_codes,
                    period=p_str,
                    interval="5m",
                    group_by="ticker",
                    threads=True,
                    progress=False,
                    timeout=12.0,
                    auto_adjust=True,
                )
                if raw_g is None or raw_g.empty:
                    continue
                for c_item in grp_codes:
                    if c_item in out_g:
                        continue
                    sub_df = _extract_ticker_df(raw_g, c_item, len(grp_codes))
                    if sub_df is not None and not sub_df.empty:
                        clean_sub = sub_df.dropna(subset=["Close"])
                        if len(clean_sub) >= 25:
                            out_g[c_item] = clean_sub.copy()
                if len(out_g) >= len(grp_codes):
                    break
            except Exception as e_g:
                record_system_error(f"_download_5m_pool:{tag}:{p_str}", e_g)
        return out_g

    merged_map = dict(out_cached)
    fetched_new = {}
    with ThreadPoolExecutor(max_workers=2) as ex_grp:
        f_jp = ex_grp.submit(_fetch_group, jp_codes, "JP")
        f_us = ex_grp.submit(_fetch_group, us_codes, "US")
        try:
            fetched_new.update(f_jp.result())
        except Exception as e_fj:
            record_system_error("_download_5m_pool:future_JP", e_fj)
        try:
            fetched_new.update(f_us.result())
        except Exception as e_fu:
            record_system_error("_download_5m_pool:future_US", e_fu)
    save_t = time.time()
    with _BAR_CACHE_LOCK:
        for ck_n, df_n in fetched_new.items():
            _TICKER_5M_CACHE[ck_n] = (save_t, df_n)
            merged_map[ck_n] = df_n
        _prune_cache_dict(_TICKER_5M_CACHE, _MAX_5M_CACHE_ITEMS)
    return merged_map

def _run_stage1_coarse_funnel(candidates: list, max_select: int = 42) -> list:
    """【v37 2段階ファンネル Stage 1】全候補(約100〜120銘柄)を日足5d一括取得し、各10セクター上位2銘柄・米国10・日本20を保証して最大42銘柄に圧縮"""
    if not candidates:
        return []
    uniq_cands, seen_c = [], set()
    for it in candidates:
        if len(it) < 4:
            continue
        fc = str(it[0]).strip().upper()
        if not fc or fc in seen_c or fc in DELISTED_OR_INVALID_CODES:
            continue
        seen_c.add(fc)
        uniq_cands.append((fc, str(it[1]), str(it[2]), str(it[3])))
    if len(uniq_cands) <= max_select:
        return uniq_cands

    all_codes = [c for c, _, _, _ in uniq_cands]
    scored = []
    raw_5d = None
    try:
        raw_5d = yf.download(all_codes, period="5d", interval="1d", group_by="ticker", threads=True, progress=False, timeout=10.0, auto_adjust=True)
    except Exception as e_s1:
        record_system_error("_run_stage1_coarse_funnel:download", e_s1)

    for c, n, g, t in uniq_cands:
        score = 0.0
        try:
            df_c = _extract_ticker_df(raw_5d, c, len(all_codes))
            if df_c is not None and not df_c.empty:
                df_c = df_c.dropna(subset=["Close", "Volume"])
                if len(df_c) >= 2:
                    cl = df_c["Close"].values.astype(float)
                    vo = df_c["Volume"].values.astype(float)
                    rvol_5d = float(vo[-1]) / max(float(np.mean(vo[:-1])) if len(vo) > 1 else float(vo[-1]), 1.0)
                    abs_chg = abs((float(cl[-1]) - float(cl[-2])) / max(float(cl[-2]), 1e-4)) * 100.0
                    turnover_ok = (float(cl[-1]) * float(vo[-1])) >= (5e7 if c.endswith(".T") else 1e6)
                    score = rvol_5d * 10.0 + abs_chg * 3.0 + (5.0 if turnover_ok else -5.0)
        except Exception:
            score = 0.0
        scored.append((score, (c, n, g, t)))

    scored.sort(key=lambda x: x[0], reverse=True)
    selected, sel_codes = [], set()

    for g_name in DYNAMIC_GENRES:
        g_cnt = 0
        for _, tup in scored:
            if tup[2] == g_name and tup[0] not in sel_codes:
                selected.append(tup)
                sel_codes.add(tup[0])
                g_cnt += 1
                if g_cnt >= 2 or len(selected) >= max_select:
                    break

    us_cnt = sum(1 for c, _, _, _ in selected if not c.endswith(".T"))
    if us_cnt < 10:
        for _, tup in scored:
            if len(selected) >= max_select or us_cnt >= 10:
                break
            if not tup[0].endswith(".T") and tup[0] not in sel_codes:
                selected.append(tup)
                sel_codes.add(tup[0])
                us_cnt += 1

    jp_cnt = sum(1 for c, _, _, _ in selected if c.endswith(".T"))
    if jp_cnt < 20:
        for _, tup in scored:
            if len(selected) >= max_select or jp_cnt >= 20:
                break
            if tup[0].endswith(".T") and tup[0] not in sel_codes:
                selected.append(tup)
                sel_codes.add(tup[0])
                jp_cnt += 1

    for _, tup in scored:
        if len(selected) >= max_select:
            break
        if tup[0] not in sel_codes:
            selected.append(tup)
            sel_codes.add(tup[0])

    return selected[:max_select]

def _update_auto_factor_weights_from_pool(evaluated_all: list):
    """【QuantG式】プール全体のRank ICを計算し、効いていないファクターの重みを自動で緩やかに減衰させる"""
    try:
        if not evaluated_all or len(evaluated_all) < 10:
            return
        mapping = {
            "core_vol": "core_vol_score",
            "core_inst": "core_inst_score",
            "core_mom": "core_mom_score",
            "daily_1d": "daily_trend_score",
            "weekly_10y": "long_10y_score",
        }
        cur_w = load_auto_factor_weights()
        ic_map = {}
        valid_n_max = 0
        changed = False
        for w_key, fr_key in mapping.items():
            pairs = []
            for it in evaluated_all:
                ft = it.get("forward_test") or {}
                if int(ft.get("total_days", 0)) < 3:
                    continue
                fr = it.get("factor_raw") or {}
                fv = fr.get(fr_key)
                ev = it.get("ev_r")
                if fv is not None and ev is not None:
                    try:
                        f_num, e_num = float(fv), float(ev)
                        if math.isfinite(f_num) and math.isfinite(e_num):
                            pairs.append((f_num, e_num))
                    except Exception:
                        pass
            if len(pairs) >= 10:
                valid_n_max = max(valid_n_max, len(pairs))
                s_x = pd.Series([p[0] for p in pairs]).rank()
                s_y = pd.Series([p[1] for p in pairs]).rank()
                ic_v = float(s_x.corr(s_y))
                if math.isfinite(ic_v):
                    ic_map[w_key] = round(ic_v, 3)
                    # 正のICなら微増、|IC|<0.05や負ICなら減衰（EMAで急変防止）
                    target_mult = float(np.clip(1.0 + ic_v * 1.4, 0.35, 1.35))
                    new_mult = round(float(cur_w.get(w_key, 1.0)) * 0.75 + target_mult * 0.25, 3)
                    if abs(new_mult - float(cur_w.get(w_key, 1.0))) >= 0.01:
                        cur_w[w_key] = new_mult
                        changed = True
        if changed:
            cur_w["sample_n"] = valid_n_max
            cur_w["ic_map"] = ic_map
            save_auto_factor_weights(cur_w)
    except Exception as e_af:
        record_system_error("_update_auto_factor_weights_from_pool", e_af)

def _maybe_lock_and_verify_daily_top5(all_sorted: list, bundle: dict):
    """【ALPHA FORGE式】毎朝TOP5を自動ロックし、大引け後に当日実測で答え合わせ集計する"""
    try:
        now_dt = now_jst()
        today_s = now_dt.strftime("%Y-%m-%d")
        mins = now_dt.hour * 60 + now_dt.minute
        idx_list = db_get("daily_top5_lock_index", [], deepcopy_result=True)
        if not isinstance(idx_list, list):
            idx_list = []

        # 1) 毎朝（平日 7:00〜9:20 JST）にその日のTOP5を未保存ならロック
        lock_key = f"daily_top5_lock::{today_s}"
        if now_dt.weekday() < 5 and (7 * 60 <= mins <= 9 * 60 + 20) and today_s not in idx_list and all_sorted:
            top5_rows = []
            for it in all_sorted[:5]:
                cv = float(it.get("raw_close") or 0.0)
                if cv <= 0:
                    continue
                side = str((it.get("strat") or {}).get("side", "LONG")).upper()
                top5_rows.append({
                    "full_code": str(it.get("full_code", "")),
                    "name": str(it.get("name", "")),
                    "side": side,
                    "ref_px": cv,
                    "expect_pct": float(it.get("expect_pct", 50.0)),
                })
            if top5_rows:
                db_set(lock_key, {"date": today_s, "items": top5_rows, "verified": False, "avg_ret_pct": 0.0})
                idx_list.append(today_s)
                idx_list = sorted(list(dict.fromkeys(idx_list)))[-60:]
                db_set("daily_top5_lock_index", idx_list)

        # 2) 大引け後（15:35以降 JST）に未検証のロック日を答え合わせ
        if mins >= (15 * 60 + 35) and idx_list:
            daily_2y_map = (bundle or {}).get("daily_2y_map") or {}
            stats_dirty = False
            verified_rets = []
            for d_k in idx_list[-30:]:
                lk_k = f"daily_top5_lock::{d_k}"
                rec = db_get(lk_k, None, deepcopy_result=True)
                if not isinstance(rec, dict) or not rec.get("items"):
                    continue
                if rec.get("verified"):
                    verified_rets.append(float(rec.get("avg_ret_pct", 0.0)))
                    continue
                # 当日または過去ロック日の終値で突合
                item_rets = []
                for row_it in rec["items"]:
                    fc_t = str(row_it.get("full_code", ""))
                    ref_px = float(row_it.get("ref_px") or 0.0)
                    if ref_px <= 0 or not fc_t:
                        continue
                    d2_ent = daily_2y_map.get(fc_t) or {}
                    df_d = d2_ent.get("df_daily_clean")
                    if df_d is not None and not df_d.empty and d_k in df_d["_d_str"].values:
                        close_px = float(df_d.loc[df_d["_d_str"] == d_k, "Close"].iloc[-1])
                        if close_px > 0:
                            raw_r = ((close_px - ref_px) / ref_px) * 100.0
                            if row_it.get("side") == "SHORT":
                                raw_r = -raw_r
                            item_rets.append(raw_r)
                if item_rets:
                    avg_r = round(float(np.mean(item_rets)), 3)
                    rec["verified"] = True
                    rec["avg_ret_pct"] = avg_r
                    rec["n_matched"] = len(item_rets)
                    db_set(lk_k, rec)
                    verified_rets.append(avg_r)
                    stats_dirty = True
            if stats_dirty and verified_rets:
                n_d = len(verified_rets)
                wins_d = sum(1 for rv in verified_rets if rv > 0)
                db_set("daily_top5_verify_stats", {
                    "n_days": n_d,
                    "win_rate_pct": round((wins_d / n_d) * 100.0, 1),
                    "avg_ret_pct": round(float(np.mean(verified_rets)), 2),
                    "cum_ret_pct": round(float(np.sum(verified_rets)), 2),
                    "updated_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
                })
    except Exception as e_t5:
        record_system_error("_maybe_lock_and_verify_daily_top5", e_t5)

def _fetch_all_earnings_parallel(codes: list) -> dict:
    earnings_map = {}
    with ThreadPoolExecutor(max_workers=8) as ex_e:
        fut_e = {ex_e.submit(fetch_earnings_days_left, c): c for c in codes}
        for f_e in as_completed(fut_e):
            c_e = fut_e[f_e]
            try: earnings_map[c_e] = f_e.result()
            except Exception: earnings_map[c_e] = None
    return earnings_map

def _collect_raw_market_snapshot(universe_tuple: tuple) -> dict:
    codes_tuple = tuple(c for c, _, _, _ in universe_tuple)
    codes = list(codes_tuple)
    buzz_map, macro_10y_map, daily_2y_map, earnings_map, raw = {}, {}, {}, {}, {}

    def _build_fast_buzz_from_bg_news(u_tup: tuple) -> dict:
        news_items = get_bg_news_snapshot(force_sync_if_empty=False).get("items", [])
        by_c = _build_news_by_code_map(news_items)
        b_out = {}
        for c_i, _, _, _ in u_tup:
            c_u = str(c_i).strip().upper()
            matched = by_c.get(c_u, [])
            b_out[c_i] = {
                "news_hits": len(matched),
                "headlines": [str(m.get("title", "")) for m in matched[:2]],
            }
        return b_out

    def _fetch_mm_pool_overrides(code_list: list) -> tuple:
        mm_cfg = load_moomoo_cfg()
        if not mm_cfg.get("app_key") or not mm_cfg.get("private_key"):
            return {}, {}
        targets = [c for c in code_list if c]
        if not targets:
            return {}, {}
        ov_map, extra_map = {}, {}
        snap_batch_map = fetch_moomoo_snapshots_batch(tuple(targets))
        for cm in targets:
            snap_m = snap_batch_map.get(str(cm).strip().upper(), {})
            if snap_m:
                extra_map[cm] = {"kline_active": False, "cap_dist": {}, "snapshot": snap_m}
        return ov_map, extra_map

    buzz_map = _build_fast_buzz_from_bg_news(universe_tuple)
    mm_overrides, mm_extra_map = {}, {}
    with ThreadPoolExecutor(max_workers=5) as ex_io:
        f_10y = ex_io.submit(fetch_10y_macro_metrics, codes_tuple)
        f_2y = ex_io.submit(fetch_2y_daily_metrics, codes_tuple)
        f_earn = ex_io.submit(_fetch_all_earnings_parallel, codes)
        f_5m = ex_io.submit(_download_5m_pool, codes)
        f_mm = ex_io.submit(_fetch_mm_pool_overrides, codes)
        try: macro_10y_map = f_10y.result()
        except Exception as e: record_system_error("_collect_raw_market_snapshot:10y", e)
        try: daily_2y_map = f_2y.result()
        except Exception as e: record_system_error("_collect_raw_market_snapshot:2y", e)
        try: earnings_map = f_earn.result()
        except Exception as e: record_system_error("_collect_raw_market_snapshot:earn", e)
        try: raw = f_5m.result()
        except Exception as e: record_system_error("_collect_raw_market_snapshot:5m", e)
        try: mm_overrides, mm_extra_map = f_mm.result()
        except Exception: mm_overrides, mm_extra_map = {}, {}

    if not isinstance(raw, dict):
        raw = {}

    missing_us_codes = []
    for c_chk in codes:
        if str(c_chk).endswith(".T"):
            continue
        df_b = _extract_ticker_df(raw, c_chk, len(codes))
        has_yf_ok = bool(df_b is not None and not df_b.empty and len(df_b.dropna(subset=["Close"])) >= 25)
        df_mm_c = mm_overrides.get(c_chk)
        has_mm_ok = bool(df_mm_c is not None and not df_mm_c.empty and len(df_mm_c) >= 25)
        if not has_yf_ok and not has_mm_ok:
            missing_us_codes.append(c_chk)

    if missing_us_codes:
        def _rescue_one_5m(c_res: str):
            try:
                hdf = yf.Ticker(c_res).history(period="1mo", interval="5m", auto_adjust=True)
                if hdf is not None and not hdf.empty and len(hdf.dropna(subset=["Close"])) >= 25:
                    return c_res, hdf.dropna(subset=["Close"]).copy()
            except Exception as e_res:
                record_system_error(f"_collect_raw_market_snapshot:rescue:{c_res}", e_res)
            return c_res, None
        with ThreadPoolExecutor(max_workers=min(len(missing_us_codes), 6)) as ex_res:
            for f_r in as_completed([ex_res.submit(_rescue_one_5m, cr) for cr in missing_us_codes]):
                ck, rdf = f_r.result()
                if rdf is not None:
                    raw[ck] = rdf

    return {
        "codes": tuple(codes),
        "buzz_map": buzz_map,
        "macro_10y_map": macro_10y_map,
        "daily_2y_map": daily_2y_map,
        "earnings_map": earnings_map,
        "raw_5m": raw,
        "mm_5m_overrides": mm_overrides,
        "mm_extra_map": mm_extra_map,
        "total_codes": len(codes),
        "fetched_ts": time.time(),
    }

@st.cache_data(ttl=90)
def _fetch_raw_market_bundle(universe_tuple: tuple) -> dict:
    return _collect_raw_market_snapshot(universe_tuple)

def _merge_bundle_snapshots(base_b: dict, delta_b: dict, target_codes: tuple) -> dict:
    if not isinstance(base_b, dict):
        return delta_b
    merged = {
        "codes": tuple(dict.fromkeys(list(base_b.get("codes", ())) + list(delta_b.get("codes", ())) + list(target_codes))),
        "buzz_map": dict(base_b.get("buzz_map", {})),
        "macro_10y_map": dict(base_b.get("macro_10y_map", {})),
        "daily_2y_map": dict(base_b.get("daily_2y_map", {})),
        "earnings_map": dict(base_b.get("earnings_map", {})),
        "raw_5m": dict(base_b.get("raw_5m", {})) if isinstance(base_b.get("raw_5m"), dict) else {},
        "mm_5m_overrides": dict(base_b.get("mm_5m_overrides", {})),
        "mm_extra_map": dict(base_b.get("mm_extra_map", {})),
        "fetched_ts": float(delta_b.get("fetched_ts", time.time())),
    }
    for k_d in ("buzz_map", "macro_10y_map", "daily_2y_map", "earnings_map", "mm_5m_overrides", "mm_extra_map"):
        merged[k_d].update(delta_b.get(k_d, {}) or {})
    if isinstance(delta_b.get("raw_5m"), dict):
        merged["raw_5m"].update(delta_b["raw_5m"])
    merged["total_codes"] = len(merged["codes"])
    return merged

def _compute_universe_portfolio_wf(evaluated_all: list) -> dict:
    by_date = {}
    for it in (evaluated_all or []):
        if int(it.get("exec_score", 0)) < 4:
            continue
        ft = it.get("forward_test") or {}
        d_map = ft.get("daily_r_map")
        if not isinstance(d_map, dict):
            continue
        exp_v = float(it.get("expect_pct", 50.0) or 50.0)
        for d_s, r_val in d_map.items():
            try:
                rv = float(r_val)
                if math.isfinite(rv):
                    by_date.setdefault(str(d_s), []).append((exp_v, rv))
            except Exception:
                pass
    all_r = []
    for d_s in sorted(by_date.keys()):
        day_cands = sorted(by_date[d_s], key=lambda x: x[0], reverse=True)[:5]
        day_acc = 0.0
        for _, rv in day_cands:
            all_r.append(rv)
            day_acc += rv
            if day_acc <= -3.0:
                break
    n_tr = len(all_r)
    if n_tr == 0:
        return {"n_trades": 0, "win_rate_pct": 0.0, "expectancy_r": 0.0, "pf_r": 0.0, "total_r": 0.0, "max_dd_r": 0.0, "sharpe_r": 0.0, "sortino_r": 0.0, "calmar_r": 0.0}
    wins = sum(1 for r in all_r if r >= 0.15)
    wr = round((wins / n_tr) * 100.0, 1)
    exp_r = float(np.mean(all_r))
    gw = sum(r for r in all_r if r > 0.0)
    gl = abs(sum(r for r in all_r if r < 0.0))
    pf_r = round(gw / gl, 2) if gl > 0.0 else (99.9 if gw > 0.0 else 0.0)
    cum, peak, max_dd_r = 0.0, 0.0, 0.0
    for r in all_r:
        cum += r
        if cum > peak:
            peak = cum
        dd = peak - cum
        if dd > max_dd_r:
            max_dd_r = dd
    std_r = max(float(np.std(all_r, ddof=1)) if n_tr >= 2 else 1.0, 1e-4)
    sharpe_r = round(exp_r / std_r, 2)
    dn_sq = [min(0.0, r) ** 2 for r in all_r]
    sortino_r = round(exp_r / max(math.sqrt(float(np.mean(dn_sq))), 1e-4), 2)
    calmar_r = round(cum / max(max_dd_r, 0.25), 2)
    return {
        "n_trades": n_tr,
        "win_rate_pct": wr,
        "expectancy_r": round(exp_r, 3),
        "pf_r": pf_r,
        "total_r": round(cum, 2),
        "max_dd_r": round(max_dd_r, 2),
        "sharpe_r": sharpe_r,
        "sortino_r": sortino_r,
        "calmar_r": calmar_r,
    }

def _compute_pool_from_bundle(universe_tuple: tuple, bundle: dict, macro: dict, style: str, core_vol: bool, core_inst: bool, core_mom: bool, challenger_origin_map: dict = None, run_survival_update: bool = False):
    c_origin_map = dict(challenger_origin_map or {})
    challenger_codes_set = set(c_origin_map.keys())
    codes = [c for c, _, _, _ in universe_tuple]
    buzz_map = bundle.get("buzz_map", {})
    macro_10y_map = bundle.get("macro_10y_map", {})
    daily_2y_map = bundle.get("daily_2y_map", {})
    earnings_map = bundle.get("earnings_map", {})
    raw = bundle.get("raw_5m", {})
    mm_overrides = bundle.get("mm_5m_overrides") or {}
    mm_extra_map = bundle.get("mm_extra_map") or {}
    news_snap = get_bg_news_snapshot(force_sync_if_empty=False)
    news_by_code = _build_news_by_code_map(news_snap.get("items", []))

    ret_30m_jp, ret_30m_us = [], []
    for c in codes:
        df_yf_tmp = _extract_ticker_df(raw, c, len(codes))
        mm_ex_tmp = mm_extra_map.get(c) or {}
        snap_px_tmp = float((mm_ex_tmp.get("snapshot") or {}).get("last_price") or 0.0)
        df_tmp = merge_5m_with_moomoo(df_yf_tmp, mm_overrides.get(c), c, snap_last_price=snap_px_tmp)
        if df_tmp is not None and not df_tmp.empty:
            c_arr = df_tmp["Close"].dropna().values.astype(float)
            if len(c_arr) >= 7 and c_arr[-7] > 0:
                ret_v = float(((c_arr[-1] - c_arr[-7]) / c_arr[-7]) * 100.0)
                if str(c).endswith(".T"):
                    ret_30m_jp.append(ret_v)
                else:
                    ret_30m_us.append(ret_v)
    median_30m_jp = round(float(np.median(ret_30m_jp)), 3) if ret_30m_jp else 0.0
    median_30m_us = round(float(np.median(ret_30m_us)), 3) if ret_30m_us else 0.0

    shared_ledger = {}
    ledger_dirty = []
    st_p = get_style_spec(style)["pfx"]
    active_b_set = {k for k, f in (("core_vol", core_vol), ("core_inst", core_inst), ("core_mom", core_mom)) if f} or {"core_vol", "core_inst", "core_mom"}
    boosts_key_pre = "_".join(sorted(list(active_b_set)))
    keys_needed = [f"fwd_ledger::{c}__{st_p}__{boosts_key_pre}" for c, _, _, _ in universe_tuple]
    if keys_needed:
        try:
            sb_rows = storage_kv.supabase_rest_batch_get(keys_needed)
            if isinstance(sb_rows, list):
                for row in sb_rows:
                    rk = str(row.get("key") or "")
                    if not rk.startswith("fwd_ledger::"):
                        continue
                    rval = row.get("val")
                    try:
                        parsed_l = json.loads(rval) if isinstance(rval, str) else rval
                        if isinstance(parsed_l, dict):
                            lk_short = rk.replace("fwd_ledger::", "", 1)
                            shared_ledger[lk_short] = parsed_l
                    except Exception:
                        pass
        except Exception as e_pref_l:
            record_system_error("_compute_pool_from_bundle:prefetch_ledgers", e_pref_l)

    evaluated_all = []
    def _w(c, n, g, t):
        df_yf_w = _extract_ticker_df(raw, c, len(codes))
        mm_ex_w = mm_extra_map.get(c) or {}
        snap_px_w = float((mm_ex_w.get("snapshot") or {}).get("last_price") or 0.0)
        df = merge_5m_with_moomoo(df_yf_w, mm_overrides.get(c), c, snap_last_price=snap_px_w)
        r = analyze_df(df, c, n, t, g, macro, buzz_map, style, core_vol=core_vol, core_inst=core_inst, core_mom=core_mom, total_capital=1000000, risk_tolerance_pct=2.0, shared_ledger=shared_ledger, save_db=False, macro_10y_map=macro_10y_map, daily_2y_map=daily_2y_map, bench_30m_ret=(median_30m_jp if str(c).endswith(".T") else median_30m_us), earnings_days_left=earnings_map.get(c), news_by_code=news_by_code, moomoo_extra=mm_ex_w, dirty_out=ledger_dirty)
        if r:
            r["is_new_challenger"] = (c in challenger_codes_set)
            r["origin_source"] = c_origin_map.get(c, "")
        return r

    with ThreadPoolExecutor(max_workers=min(max(len(universe_tuple), 1), 8)) as ex:
        for f in as_completed([ex.submit(_w, c, n, g, t) for c, n, g, t in universe_tuple]):
            try:
                r = f.result()
                if r: evaluated_all.append(r)
            except Exception as e: record_system_error("_compute_pool_from_bundle:future", e)

    try:
        pwf_stats = _compute_universe_portfolio_wf(evaluated_all)
        db_set("last_portfolio_wf_stats", pwf_stats, persist_supabase=False)
    except Exception as e_pwf:
        record_system_error("_compute_pool_from_bundle:portfolio_wf", e_pwf)

    # 【QuantG式】Rank IC連動の自動ファクター重み更新
    if run_survival_update:
        _update_auto_factor_weights_from_pool(evaluated_all)

    pending_updates = {}
    if ledger_dirty:
        dirty_items = [(lk_d, copy.deepcopy(shared_ledger[lk_d])) for lk_d in set(ledger_dirty) if lk_d in shared_ledger]
        if dirty_items:
            def _bg_save_dirty_ledgers(items_list: list):
                for lk_d_i, ent_d_i in items_list:
                    try:
                        save_single_fwd_ledger(lk_d_i, ent_d_i)
                    except Exception as e_sv:
                        record_system_error("bg_save_fwd_ledger", e_sv, lk_d_i)
            storage_kv.submit_async_task(_bg_save_dirty_ledgers, dirty_items)

    sec_stats_ranked = compute_sector_rotation_stats(evaluated_all)
    active_secs = [s["genre"] for s in sec_stats_ranked if int(s.get("count", 0)) > 0]
    top_sec_genre = active_secs[0] if active_secs else ""
    bottom_sec_genre = active_secs[-1] if len(active_secs) >= 2 else ""
    for item in evaluated_all:
        g_item = item.get("genre", "")
        sec_adj = 2.5 if (top_sec_genre and g_item == top_sec_genre) else (-2.0 if (bottom_sec_genre and g_item == bottom_sec_genre) else 0.0)
        if sec_adj != 0.0:
            new_exp = round(float(np.clip(float(item.get("expect_pct", 50.0)) + sec_adj, 5.0, 98.5)), 1)
            item["expect_pct"] = new_exp
            item["calibrated_expect_pct"] = new_exp
            item["base_expect_no_news"] = round(float(np.clip(float(item.get("base_expect_no_news", new_exp)) + sec_adj, 5.0, 98.5)), 1)
            item["sector_mom_adj"] = sec_adj
        else:
            item["sector_mom_adj"] = 0.0
        fr_item = item.get("factor_raw")
        if isinstance(fr_item, dict):
            fr_item["sector_mom_adj"] = sec_adj

    def _is_combat_eligible(item: dict) -> int:
        ft_d = item.get("forward_test", {})
        t_days = int(ft_d.get("total_days", 0))
        pf_v = float(ft_d.get("profit_factor", 0.0))
        return 1 if (int(item.get("exec_score", 0)) >= 4 and (t_days < 3 or pf_v >= 1.0)) else 0

    if st_p == "スキャルピング":
        evaluated_all.sort(key=lambda x: (_is_combat_eligible(x), x["expect_pct"] * 0.72 + x["surge_attention_score"] * 0.28), reverse=True)
    elif st_p == "スイングトレード":
        evaluated_all.sort(key=lambda x: (_is_combat_eligible(x), x["expect_pct"] * 0.68 + x.get("daily_2y", {}).get("daily_trend_score", 50) * 0.20 + x.get("macro_10y", {}).get("long_10y_score", 50) * 0.12), reverse=True)
    elif st_p == "バイ＆ホールド":
        evaluated_all.sort(key=lambda x: (_is_combat_eligible(x), x["expect_pct"] * 0.55 + x.get("daily_2y", {}).get("daily_trend_score", 50) * 0.15 + x.get("macro_10y", {}).get("long_10y_score", 50) * 0.30), reverse=True)
    else:
        evaluated_all.sort(key=lambda x: (_is_combat_eligible(x), x["expect_pct"] * 0.74 + x["surge_attention_score"] * 0.18 + x.get("daily_2y", {}).get("daily_trend_score", 50) * 0.08), reverse=True)

    survivors, survivor_codes = [], set()
    def _long_swing_score(it_ls: dict) -> float:
        d_sc = float((it_ls.get("daily_2y") or {}).get("daily_trend_score", 50.0))
        m_sc = float((it_ls.get("macro_10y") or {}).get("long_10y_score", 50.0))
        return d_sc * 0.5 + m_sc * 0.5

    protected_cands = [
        x for x in evaluated_all
        if ("Tier1" in str(x.get("combat_tier", "")) or "Tier4" in str(x.get("combat_tier", "")) or _long_swing_score(x) >= 68.0)
    ]
    protected_cands.sort(key=_long_swing_score, reverse=True)
    for item in protected_cands[:6]:
        if item["full_code"] not in survivor_codes:
            survivors.append(item); survivor_codes.add(item["full_code"])

    us_evals = [x for x in evaluated_all if not str(x["full_code"]).endswith(".T")]
    jp_evals = [x for x in evaluated_all if str(x["full_code"]).endswith(".T")]
    for item in us_evals[:8]:
        if item["full_code"] not in survivor_codes:
            survivors.append(item); survivor_codes.add(item["full_code"])
    for item in jp_evals[:18]:
        if item["full_code"] not in survivor_codes:
            survivors.append(item); survivor_codes.add(item["full_code"])
    for g in DYNAMIC_GENRES:
        for item in [x for x in evaluated_all if x["genre"] == g and float(x.get("expect_pct", 0.0)) >= 55.0][:2]:
            if len(survivors) >= 36: break
            if item["full_code"] not in survivor_codes: survivors.append(item); survivor_codes.add(item["full_code"])
    for item in evaluated_all:
        if len(survivors) >= 36: break
        if item["full_code"] not in survivor_codes: survivors.append(item); survivor_codes.add(item["full_code"])

    if run_survival_update and len(survivors) >= 15:
        base_roster = load_active_market_roster()
        prev_codes_set = {it[0] for it in base_roster}
        new_roster_rows = [[x["full_code"], x["name"], x["genre"], x["theme"]] for x in survivors]
        if len(us_evals) < 3:
            existing_us_rows = [it for it in base_roster if len(it) >= 4 and not str(it[0]).endswith(".T")]
            nr_codes = {r_it[0] for r_it in new_roster_rows}
            for e_us in existing_us_rows:
                if e_us[0] not in nr_codes:
                    new_roster_rows.append(e_us)
                    nr_codes.add(e_us[0])
        new_roster_codes_set = {r_it[0] for r_it in new_roster_rows}
        promoted = [x for x in survivors if x["full_code"] not in prev_codes_set]
        purged = [it for it in base_roster if it[0] not in new_roster_codes_set]
        pending_updates["active_market_roster"] = new_roster_rows
        if promoted or purged:
            now_s = now_jst().strftime("%Y-%m-%d %H:%M"); s_logs = db_get("market_survival_logs", [], deepcopy_result=True)
            if not isinstance(s_logs, list): s_logs = []
            for p_it in promoted[:6]:
                src_tag = p_it.get("origin_source") or "全市場自動発掘"
                msg_p = f"🟢 [新規昇格｜{src_tag}] {p_it['name']}({p_it['code']}) が期待度 {p_it['expect_pct']}% / RVOL {p_it['rvol']}倍 でロスター奪取！"
                if not s_logs or s_logs[0].get("msg") != msg_p: s_logs.insert(0, {"time": now_s, "msg": msg_p})
            for d_it in purged[:6]:
                msg_d = f"💀 [圏外追放] {d_it[1]}({d_it[0].replace('.T','')}) が期待度低下によりサバイバル脱落。"
                if not s_logs or s_logs[0].get("msg") != msg_d: s_logs.insert(0, {"time": now_s, "msg": msg_d})
            pending_updates["market_survival_logs"] = s_logs[:100]

        with _BAR_CACHE_LOCK:
            keep_set = set(new_roster_codes_set)
            for ck_old in list(_TICKER_5M_CACHE.keys()):
                if ck_old not in keep_set and len(_TICKER_5M_CACHE) > 50:
                    _TICKER_5M_CACHE.pop(ck_old, None)

    gmap = {g: [] for g in DYNAMIC_GENRES}
    for r in survivors: gmap.setdefault(r["genre"], []).append(r)
    for g in gmap: gmap[g] = sorted(gmap[g], key=lambda x: (_is_combat_eligible(x), x["expect_pct"]), reverse=True)
    all_sorted = sorted(survivors, key=lambda x: (_is_combat_eligible(x), x["expect_pct"]), reverse=True)

    # 【ALPHA FORGE式】毎朝TOP5自動ロック＆大引け後答え合わせ
    _maybe_lock_and_verify_daily_top5(all_sorted, bundle)

    return gmap, all_sorted, pending_updates

@st.cache_resource
def _get_bg_market_refresher():
    state = {
        "lock": threading.RLock(),
        "snapshot": None,
        "universe": None,
        "challenger_origin_map": {},
        "computed_pools": {},
        "last_discovery_ts": 0.0,
        "last_lock_jp_date": "",
        "last_lock_us_date": "",
        "started": False,
    }
    def _run_bg_cycle(do_discovery: bool = False):
        base_roster = load_active_market_roster()
        existing_codes = tuple(sorted([it[0] for it in base_roster]))
        c_origin_map = {}
        challengers = []
        if do_discovery:
            try:
                challengers = discover_challenger_tickers(existing_codes)
                for ch_it in challengers:
                    c_origin_map[ch_it[0]] = ch_it[4] if len(ch_it) >= 5 else "全市場自動発掘"
                with state["lock"]:
                    state["challenger_origin_map"] = dict(c_origin_map)
                    state["last_discovery_ts"] = time.time()
            except Exception as e_d:
                record_system_error("_bg_market_refresher:discovery", e_d)
        else:
            with state["lock"]:
                c_origin_map = dict(state.get("challenger_origin_map") or {})

        if do_discovery:
            raw_candidates = []
            seen_rc = set()
            for it in base_roster + [list(x[:4]) for x in challengers] + [list(x[:4]) for x in EXTENDED_SEED_LIST]:
                if len(it) >= 4 and it[0] not in seen_rc and it[0] not in DELISTED_OR_INVALID_CODES:
                    seen_rc.add(it[0])
                    raw_candidates.append((it[0], it[1], it[2], it[3]))
            selected_42 = _run_stage1_coarse_funnel(raw_candidates, max_select=42)
            combined_universe = []
            for fc_s, nm_s, g_s, t_s in selected_42:
                meta = resolve_ticker_metadata(fc_s)
                combined_universe.append((fc_s, meta["name"] if nm_s.startswith("東証") else nm_s, g_s, t_s))
        else:
            combined_universe, seen_c = [], set()
            for it in base_roster:
                if it[0] not in seen_c and it[0] not in DELISTED_OR_INVALID_CODES:
                    seen_c.add(it[0])
                    meta = resolve_ticker_metadata(it[0])
                    combined_universe.append((it[0], meta["name"] if it[1].startswith("東証") else it[1], it[2], it[3]))
            combined_universe = combined_universe[:36]

        u_tup = tuple(combined_universe)
        target_codes = tuple(c for c, _, _, _ in u_tup)

        with state["lock"]:
            prev_snap = state.get("snapshot")
            state["universe"] = u_tup

        if isinstance(prev_snap, dict) and prev_snap.get("codes"):
            missing_u = tuple(it for it in u_tup if it[0] not in set(prev_snap.get("codes", ())))
            if missing_u and not do_discovery:
                delta_snap = _collect_raw_market_snapshot(missing_u)
                snap = _merge_bundle_snapshots(prev_snap, delta_snap, target_codes)
            else:
                snap = _collect_raw_market_snapshot(u_tup)
        else:
            snap = _collect_raw_market_snapshot(u_tup)

        with state["lock"]:
            state["snapshot"] = snap

        macro_bg = fetch_macro()
        init_style = "⚡ デイトレード (前場・後場の波及を狙う)"
        gmap_bg, all_bg, pend_upd = _compute_pool_from_bundle(
            u_tup, snap, macro_bg, init_style, True, True, True,
            challenger_origin_map=c_origin_map,
            run_survival_update=do_discovery,
        )
        if pend_upd:
            for pk, pv in pend_upd.items():
                try:
                    db_set(pk, pv, sync_supabase=False, persist_supabase=True)
                except Exception as e_pu:
                    record_system_error("bg_save_pool_update", e_pu, pk)
        now_ts = time.time()
        with state["lock"]:
            state.setdefault("computed_pools", {})[init_style] = {
                "gmap": gmap_bg,
                "all_res": all_bg,
                "updated_ts": now_ts,
                "data_span_summary": "銘柄別に実測表示",
            }
        try:
            db_set("last_bg_pool_cache", {"style": init_style, "gmap": gmap_bg, "all_res": all_bg, "updated_ts": now_ts}, persist_supabase=False)
        except Exception as e_pc:
            record_system_error("bg_save_pool_cache", e_pc)

    def _maybe_run_dd_premarket_lock():
        try:
            jp_now = now_market(True)
            us_now = now_market(False)
            jp_d, jp_m = jp_now.strftime("%Y-%m-%d"), jp_now.hour * 60 + jp_now.minute
            us_d, us_m = us_now.strftime("%Y-%m-%d"), us_now.hour * 60 + us_now.minute
            targets = []
            with state["lock"]:
                if jp_now.weekday() < 5 and (420 <= jp_m < 540) and state.get("last_lock_jp_date") != jp_d:
                    state["last_lock_jp_date"] = jp_d
                    targets.append(("JP", jp_d))
                if us_now.weekday() < 5 and (450 <= us_m < 570) and state.get("last_lock_us_date") != us_d:
                    state["last_lock_us_date"] = us_d
                    targets.append(("US", us_d))
            if not targets:
                return
            import deep_dive
            roster_l = load_active_market_roster()
            for mkt_t, _ in targets:
                if mkt_t == "JP":
                    codes_t = [str(it[0]) for it in roster_l if len(it) >= 1 and str(it[0]).endswith(".T")][:10]
                else:
                    codes_t = [str(it[0]) for it in roster_l if len(it) >= 1 and not str(it[0]).endswith(".T")][:10]
                if codes_t and hasattr(deep_dive, "auto_lock_premarket_for_codes"):
                    deep_dive.auto_lock_premarket_for_codes(codes_t)
        except Exception as e_lk:
            record_system_error("bg_dd_premarket_lock", e_lk)

    def _daemon_loop():
        time.sleep(0.0)
        try:
            _run_bg_cycle(do_discovery=False)
        except Exception as e:
            record_system_error("_bg_market_refresher:warmup", e)
        _maybe_run_dd_premarket_lock()
        try:
            _run_bg_cycle(do_discovery=True)
        except Exception as e:
            record_system_error("_bg_market_refresher:warmup_disc", e)
        while True:
            is_any_open = _is_market_open_now(True) or _is_market_open_now(False)
            time.sleep(100.0 if is_any_open else 300.0)
            _maybe_run_dd_premarket_lock()
            with state["lock"]:
                last_disc = float(state.get("last_discovery_ts", 0.0))
            do_disc = (time.time() - last_disc) >= (1200.0 if is_any_open else 2700.0)
            try:
                _run_bg_cycle(do_discovery=do_disc)
            except Exception as e:
                record_system_error("_bg_market_refresher:loop", e)

    with state["lock"]:
        if not state["started"]:
            t = threading.Thread(target=_daemon_loop, name="YamashishiBgRefresher", daemon=True)
            t.start()
            state["started"] = True
    return state

def compute_sector_rotation_stats(all_stocks: list) -> list:
    out = []
    for g in DYNAMIC_GENRES:
        items = [x for x in all_stocks if x.get("genre") == g]
        if not items:
            out.append({"genre": g, "count": 0, "avg_rs30": 0.0, "avg_rvol": 1.0, "avg_ofi": 0.0, "flow_score": 0.0})
            continue
        avg_rs30 = round(float(np.mean([float(x.get("intraday_rs_30m", 0.0)) for x in items])), 2)
        avg_rvol = round(float(np.mean([float(x.get("rvol", 1.0)) for x in items])), 2)
        avg_ofi = round(float(np.mean([float(x.get("ofi_z", 0.0)) for x in items])), 2)
        flow_score = round(avg_rs30 * 12.0 + avg_ofi * 15.0 + (avg_rvol - 1.0) * 10.0, 1)
        out.append({"genre": g, "count": len(items), "avg_rs30": avg_rs30, "avg_rvol": avg_rvol, "avg_ofi": avg_ofi, "flow_score": flow_score})
    out.sort(key=lambda x: x["flow_score"], reverse=True)
    return out

def _build_news_by_code_map(news_list: list) -> dict:
    by_code = {}
    for n in (news_list or []):
        ext_codes = n.get("detail", {}).get("extracted_codes")
        if not isinstance(ext_codes, list):
            ext_codes = n.get("extracted_codes") or []
        for rc in dict.fromkeys(ext_codes):
            by_code.setdefault(str(rc).strip().upper(), []).append(n)
    return by_code

def _apply_news_overlay_fast(items: list, news_by_code: dict) -> list:
    if not items:
        return []
    out_list = []
    for raw_it in items:
        it = dict(raw_it)
        it.setdefault("base_exec_score", it.get("exec_score", 3))
        it.setdefault("base_exec_grade", it.get("exec_grade", "🔵 Grade-B: 標準執行（基準厳守）"))
        it["exec_score"] = int(it["base_exec_score"])
        it["exec_grade"] = str(it["base_exec_grade"])
        fc_u = str(it.get("full_code", "")).strip().upper()
        matched_news = news_by_code.get(fc_u, []) if isinstance(news_by_code, dict) else []
        rel_n = matched_news[0] if matched_news else None
        is_short = (str((it.get("strat") or {}).get("side", "LONG")).upper() == "SHORT")
        base_exp = float(it.get("base_expect_no_news", it.get("expect_pct", 50.0)))
        base_buzz = int(it.get("base_buzz_hits", it.get("news_hits", 0)))
        news_w = float(it.get("news_bayes_weight", 1.0))

        if rel_n:
            n_title = str(rel_n.get("title", ""))
            imp_sc = float(rel_n.get("impact_score", 65))
            is_brk_n = bool(rel_n.get("is_breaking", False))
            is_crs_n = bool(rel_n.get("cross_verified", False))
            is_bearish_n = _has_bearish_news_keyword(n_title)
            if is_bearish_n:
                cat_adj = -min(12.0, 5.0 + max(0.0, imp_sc - 60.0) * 0.15 + (2.5 if is_brk_n else 0.0))
                cat_lbl = f"⚠️ 悪材料速報反応 ({cat_adj:.1f}pt): {n_title[:28]}"
                eff_delta = abs(cat_adj) * 0.65 if is_short else cat_adj
                if not is_short:
                    it["exec_score"] = min(int(it.get("exec_score", 3)), 3)
                    it["exec_grade"] = "🟡 Grade-C: 悪材料注意・様子見推奨"
            else:
                cat_adj = min(6.5, 1.5 + max(0.0, imp_sc - 65.0) * 0.10 + (2.0 if is_brk_n else 0.0) + (1.0 if is_crs_n else 0.0))
                cat_lbl = f"⚡ 好材料速報反応 (+{cat_adj:.1f}pt): {n_title[:28]}"
                eff_delta = (-cat_adj * 0.50) if is_short else cat_adj
            new_exp = round(float(np.clip(base_exp + eff_delta * news_w, 5.0, 98.5)), 1)
            it["news_catalyst_adj"] = round(cat_adj, 1)
            it["news_catalyst_label"] = cat_lbl
            it["news_hits"] = max(base_buzz, len(matched_news))
            it["expect_pct"] = new_exp
            it["calibrated_expect_pct"] = new_exp
            it["ai_score"] = int(np.clip(round(new_exp * 0.92 + 4), 10, 99))
        else:
            new_exp = round(float(np.clip(base_exp, 5.0, 98.5)), 1)
            it["news_catalyst_adj"] = 0.0
            it["news_catalyst_label"] = ""
            it["news_hits"] = base_buzz
            it["expect_pct"] = new_exp
            it["calibrated_expect_pct"] = new_exp
            it["ai_score"] = int(np.clip(round(new_exp * 0.92 + 4), 10, 99))
        out_list.append(it)
    return out_list

@st.cache_data(ttl=600, show_spinner=False)
def _fetch_pool_batch_core(macro_sig: tuple, style: str, core_vol: bool, core_inst: bool, core_mom: bool, snap_ver: int = 0):
    bg_state = _get_bg_market_refresher()
    if core_vol and core_inst and core_mom:
        with bg_state["lock"]:
            cp = (bg_state.get("computed_pools") or {}).get(style)
            if isinstance(cp, dict) and cp.get("all_res"):
                return cp["gmap"], cp["all_res"], {}

    macro = {k: {"price": p_val, "diff": d, "label": l} for k, d, l, p_val in macro_sig}
    base_roster = load_active_market_roster()
    with bg_state["lock"]:
        c_origin_map = dict(bg_state.get("challenger_origin_map") or {})
        u_bg = bg_state.get("universe")
        snap = bg_state.get("snapshot")
    if isinstance(u_bg, tuple) and u_bg:
        universe_tuple = u_bg
    else:
        combined_universe, seen_c = [], set()
        for it in base_roster:
            if it[0] not in seen_c and it[0] not in DELISTED_OR_INVALID_CODES:
                seen_c.add(it[0])
                meta = resolve_ticker_metadata(it[0])
                combined_universe.append((it[0], meta["name"] if it[1].startswith("東証") else it[1], it[2], it[3]))
        universe_tuple = tuple(combined_universe[:42])

    bundle = snap if isinstance(snap, dict) else _fetch_raw_market_bundle(universe_tuple)
    if snap is None:
        with bg_state["lock"]:
            bg_state["snapshot"] = bundle
    gmap, all_sorted, pending_updates = _compute_pool_from_bundle(
        universe_tuple, bundle, macro, style, core_vol, core_inst, core_mom,
        challenger_origin_map=c_origin_map,
        run_survival_update=False,
    )
    return gmap, all_sorted, pending_updates

def _scale_stock_item_for_user(item: dict, style: str, total_cap: float, risk_pct: float, usdjpy: float = 150.0) -> dict:
    r = dict(item)
    code = str(r.get("full_code", ""))
    is_jp = ".T" in code
    cv = float(r.get("raw_close", 0.0))
    slv = float(r.get("raw_sl", cv * 0.99))
    spec = get_style_spec(style)
    old_strat = r.get("strat")
    is_short_now = (str((old_strat or {}).get("side", "LONG")).upper() == "SHORT") if isinstance(old_strat, dict) else False
    allow_odd_now = (not is_short_now) and (spec["tf"] == "1d")
    combat_prof = get_ticker_combat_profile(code, r.get("genre", ""), rvol=float(r.get("rvol", 1.0)), yz_vol=float(r.get("yz_vol", 0.3)))
    new_lot = compute_japanese_lot_sizing(cv, slv, total_cap, risk_pct, is_jp, spec["lot_mul"], lot_cap_mult=combat_prof["lot_cap_mult"], earnings_days_left=r.get("earnings_days_left"), usdjpy=usdjpy, allow_odd_lot=allow_odd_now)
    r["lot_info"] = new_lot

    if isinstance(old_strat, dict):
        old_sh = int(old_strat.get("adj_shares", 100))
        new_sh = int(new_lot.get("shares", 100))
        if old_sh != new_sh or float(total_cap) != 1000000.0 or float(risk_pct) != 2.0 or (not is_jp):
            tp_sign = "+" if float(r.get("tp_pct", 0.0)) > 0 else ""
            sl_sign = "+" if float(r.get("sl_pct", 0.0)) > 0 else ""
            r["strat"] = select_dynamic_strategy(
                r.get("code", code.replace(".T", "")), style, float(r.get("ofi_z", 0.0)), float(r.get("vpin", 0.5)),
                float(r.get("cvar99", r.get("cvar95", 2.5))), float(r.get("rsi", 50.0)), new_lot,
                str(r.get("pts_est_price", "-")), str(r.get("vwap_price", "-")),
                f"{r.get('tp_price', '-')}({tp_sign}{r.get('tp_pct', 0.0)}%)",
                f"{r.get('sl_price', '-')}({sl_sign}{r.get('sl_pct', 0.0)}%)",
                {"q_score": r.get("q_score", 50), "q_tunnel": r.get("q_tunnel", 50.0)},
                {"ms_score": r.get("ms_score", 50), "hurst": r.get("hurst", 0.5), "kyle_stealth": r.get("kyle_stealth", 50.0)},
                name=r.get("name", ""), theme=r.get("theme", ""), rel_news_title=str(r.get("rel_news_title", "")), pgap=float(r.get("pts_gap_pct", 0.0)),
                expect_pct=float(r.get("expect_pct", 50.0)), prev_trend_weak=bool(r.get("prev_trend_weak", False)), full_code=code, genre=r.get("genre", ""),
                upper_wick_pressure=float(r.get("upper_wick_pressure", 0.0)), lower_wick_support=float(r.get("lower_wick_support", 0.0)),
                cv=cv, vwap_today=float(r.get("raw_vwap", cv)), rs_alpha=float(r.get("rs_alpha", 0.0)),
                macro_10y=r.get("macro_10y", {}), daily_2y=r.get("daily_2y", {})
            )
        else:
            r["strat"] = dict(old_strat)

    ft = r.get("forward_test")
    if isinstance(ft, dict):
        ft_copy = dict(ft)
        user_shares = max(0, int(new_lot.get("shares", 0)))
        new_rows = []
        for hr in ft.get("history_rows", []):
            h_copy = dict(hr)
            rcat = h_copy.get("result_category", "NOTRADE")
            h_copy["profit_val"] = 0.0 if (rcat == "NOTRADE" or user_shares <= 0) else round(float(h_copy.get("entry_price", 0.0)) * user_shares * (float(h_copy.get("return_pct", 0.0)) / 100.0), 2)
            new_rows.append(h_copy)
        ft_copy["history_rows"] = new_rows
        traded_rows = [x for x in new_rows if x.get("result_category") != "NOTRADE"]
        tot_p_val = 0.0 if user_shares <= 0 else round(sum(float(x.get("profit_val", 0.0)) for x in traded_rows), 2)
        ft_copy["total_profit_yen"] = tot_p_val
        ft_copy["total_profit_native"] = tot_p_val
        if isinstance(ft.get("latest_result"), dict):
            lat_copy = dict(ft["latest_result"])
            l_cat = lat_copy.get("result_category", "NOTRADE")
            lat_copy["profit_val"] = 0.0 if (l_cat == "NOTRADE" or user_shares <= 0) else round(float(lat_copy.get("entry_price", 0.0)) * user_shares * (float(lat_copy.get("return_pct", 0.0)) / 100.0), 2)
            ft_copy["latest_result"] = lat_copy
        r["forward_test"] = ft_copy
    return r

def fetch_pool_batch(macro, style, core_vol=True, core_inst=True, core_mom=True, total_cap=1000000, risk_pct=2.0, snap_ver: int = 0, news_sig: str = "init"):
    macro_sig = tuple(sorted((k, round(float(v.get("diff", 0.0)) * 4.0) / 4.0, str(v.get("label", "")), round(float(v.get("price", 0.0)), 1)) for k, v in (macro or {}).items()))
    usdjpy_now = float((macro or {}).get("usdjpy", {}).get("price") or 150.0)
    core_gmap, core_all, pending_updates = _fetch_pool_batch_core(macro_sig, style, bool(core_vol), bool(core_inst), bool(core_mom), int(snap_ver))
    if isinstance(pending_updates, dict) and pending_updates:
        for pk, pv in pending_updates.items():
            try:
                p_hash = hashlib.md5(json.dumps(pv, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
                if st.session_state.get(f"_last_pool_upd_hash_{pk}") != p_hash:
                    db_set(pk, pv)
                    st.session_state[f"_last_pool_upd_hash_{pk}"] = p_hash
            except Exception:
                pass
    intel_hub = load_shared_ticker_intel()
    news_by_code = _build_news_by_code_map(get_cached_impact_news())
    overlaid_all = _apply_news_overlay_fast(core_all, news_by_code)

    sync_stamp = f"{int(snap_ver)}_{style}"
    need_persist_sync = (st.session_state.get("_last_shared_intel_sync_stamp") != sync_stamp)

    scaled_map = {}
    scaled_all = []
    entries_to_persist = []
    for item in overlaid_all:
        sc_item = _merge_dd_intel_into_lab_item(_scale_stock_item_for_user(item, style, float(total_cap), float(risk_pct), usdjpy=usdjpy_now), intel_map_override=intel_hub)
        scaled_map[sc_item["full_code"]] = sc_item
        scaled_all.append(sc_item)
        if need_persist_sync:
            rel_n_ev = news_by_code.get(sc_item["full_code"], [])
            entry_saved = sync_lab_intel_to_shared(sc_item, rel_news_list=rel_n_ev, persist=False)
            if isinstance(entry_saved, dict) and entry_saved:
                entries_to_persist.append((sc_item["full_code"], copy.deepcopy(entry_saved)))

    if scaled_all and need_persist_sync:
        st.session_state["_last_shared_intel_sync_stamp"] = sync_stamp
        def _bg_persist_entries(pairs_list: list):
            for fc_p, ent_p in pairs_list:
                try:
                    save_single_ticker_intel(fc_p, ent_p)
                except Exception as e_si:
                    record_system_error("bg_save_intel", e_si, fc_p)
        if entries_to_persist:
            storage_kv.submit_async_task(_bg_persist_entries, entries_to_persist)

    def _is_elig(it_x: dict) -> int:
        ft_d = it_x.get("forward_test", {})
        t_days = int(ft_d.get("total_days", 0))
        pf_v = float(ft_d.get("profit_factor", 0.0))
        return 1 if (int(it_x.get("exec_score", 0)) >= 4 and (t_days < 3 or pf_v >= 1.0)) else 0

    scaled_all.sort(key=lambda x: (_is_elig(x), float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0)))), reverse=True)
    scaled_gmap = {g: sorted([scaled_map[x["full_code"]] for x in items if x["full_code"] in scaled_map], key=lambda x: (_is_elig(x), float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0)))), reverse=True) for g, items in core_gmap.items()}
    return scaled_gmap, scaled_all

@st.cache_data(ttl=120)
def _fetch_one_with_df_cached(code: str, macro_sig: tuple, style: str, core_vol: bool, core_inst: bool, core_mom: bool, total_cap: float, risk_pct: float, news_sig: str = "init"):
    try:
        code = code.strip().upper()
        if re.match(r"^[0-9]{3}[0-9A-Z]$", code): code = f"{code}.T"
        if code in DELISTED_OR_INVALID_CODES: return None, None
        macro = {k: {"price": p_val, "diff": d, "label": l} for k, d, l, p_val in macro_sig}
        inf = resolve_ticker_metadata(code)
        is_jp_q = ".T" in code

        def _t_news():
            hits = search_single_query(f"{inf['name']} 株" if is_jp_q else f'"{inf["name"]}" OR "{code}" stock', 5, trusted_only=False, lang="ja" if is_jp_q else "en")
            mm_hits = fetch_moomoo_search_news(code.replace(".T", ""), max_items=4, fallback_kw=inf["name"], diag_key=f"news_{code.replace('.T','')}")
            return {code: {"news_hits": len(hits) + len(mm_hits)}}

        def _t_5m():
            df_yf_base = None
            tkr = yf.Ticker(code)
            for p_str in ("60d", "1mo", "15d"):
                hdf = tkr.history(period=p_str, interval="5m", auto_adjust=True)
                if hdf is not None and not hdf.empty:
                    df_yf_base = hdf
                    break
            df_mm = fetch_moomoo_quote_klines(code, interval="5m", count=370)
            has_k = bool(df_mm is not None and not df_mm.empty)
            return df_yf_base, df_mm, has_k

        def _t_mm_ex():
            cap_m = fetch_moomoo_capital_distribution(code)
            snap_m = fetch_moomoo_snapshot(code)
            return {"cap_dist": cap_m, "snapshot": snap_m}

        local_buzz, macro_10y_map, daily_2y_map, e_days, df_yf_raw, df_mm_raw, has_mm_k, mm_ex = {}, {}, {}, None, None, None, False, {}
        with ThreadPoolExecutor(max_workers=6) as ex_one:
            f_n = ex_one.submit(_t_news)
            f_10 = ex_one.submit(fetch_10y_macro_metrics, (code,))
            f_2 = ex_one.submit(fetch_2y_daily_metrics, (code,))
            f_e = ex_one.submit(fetch_earnings_days_left, code)
            f_5 = ex_one.submit(_t_5m)
            f_mx = ex_one.submit(_t_mm_ex)
            try: local_buzz = f_n.result()
            except Exception: local_buzz = {code: {"news_hits": 0}}
            try: macro_10y_map = f_10.result()
            except Exception: macro_10y_map = {}
            try: daily_2y_map = f_2.result()
            except Exception: daily_2y_map = {}
            try: e_days = f_e.result()
            except Exception: e_days = None
            try: df_yf_raw, df_mm_raw, has_mm_k = f_5.result()
            except Exception: df_yf_raw, df_mm_raw, has_mm_k = None, None, False
            try: mm_ex = f_mx.result()
            except Exception: mm_ex = {}

        if isinstance(mm_ex, dict):
            mm_ex["kline_active"] = has_mm_k
        snap_px_one = float(((mm_ex or {}).get("snapshot") or {}).get("last_price") or 0.0)
        hist_df = merge_5m_with_moomoo(df_yf_raw, df_mm_raw, code, snap_last_price=snap_px_one)

        norm_df = normalize_ohlcv_df(hist_df, min_rows=25, full_code=code)
        news_by_code = _build_news_by_code_map(get_bg_news_snapshot(force_sync_if_empty=False).get("items", []))
        res = analyze_df(hist_df, code, inf["name"], inf["theme"], inf["genre"], macro, local_buzz, style, core_vol=core_vol, core_inst=core_inst, core_mom=core_mom, total_capital=total_cap, risk_tolerance_pct=risk_pct, macro_10y_map=macro_10y_map, daily_2y_map=daily_2y_map, bench_30m_ret=None, earnings_days_left=e_days, news_by_code=news_by_code, moomoo_extra=mm_ex)
        return res, norm_df
    except Exception as e:
        record_system_error("_fetch_one_with_df_cached", e, f"Code: {code}")
        return None, None

def fetch_one_with_df(code, macro, style, core_vol=True, core_inst=True, core_mom=True, total_cap=1000000, risk_pct=2.0, news_sig: str = "init"):
    macro_sig = tuple(sorted((k, round(float(v.get("diff", 0.0)) * 4.0) / 4.0, str(v.get("label", "")), round(float(v.get("price", 0.0)), 1)) for k, v in (macro or {}).items()))
    usdjpy_now = float((macro or {}).get("usdjpy", {}).get("price") or 150.0)
    res, norm_df = _fetch_one_with_df_cached(str(code), macro_sig, style, bool(core_vol), bool(core_inst), bool(core_mom), float(total_cap), float(risk_pct), str(news_sig))
    if res:
        res = _scale_stock_item_for_user(res, style, float(total_cap), float(risk_pct), usdjpy=usdjpy_now)
        res = _merge_dd_intel_into_lab_item(res)
    return res, norm_df

def fetch_one(code, macro, style, core_vol=True, core_inst=True, core_mom=True, total_cap=1000000, risk_pct=2.0):
    res, _ = fetch_one_with_df(code, macro, style, core_vol=core_vol, core_inst=core_inst, core_mom=core_mom, total_cap=total_cap, risk_pct=risk_pct, news_sig="static")
    return res

def analyze_watchlist_portfolio_risk(wl_dict: dict) -> dict:
    items = list(wl_dict.values())
    n = len(items)
    if n < 2: return {"has_alert": False}
    genre_counts = {}
    for it in items:
        g = str(it.get("genre", "その他"))
        genre_counts[g] = genre_counts.get(g, 0) + 1
    top_genre, top_cnt = max(genre_counts.items(), key=lambda x: x[1])
    max_sector_pct = round((top_cnt / n) * 100.0, 1)

    dated_series_list = []
    fallback_ret_list = []
    for it in items:
        d2 = it.get("daily_2y") or {}
        closes = d2.get("recent_close_60") or []
        dates = d2.get("recent_close_dates_60") or []
        if len(closes) >= 15 and len(dates) == len(closes):
            s_c = pd.Series([float(x) for x in closes], index=[str(d) for d in dates], dtype=float)
            s_c = s_c[~s_c.index.duplicated(keep="last")].sort_index()
            dated_series_list.append(s_c)
        elif len(closes) >= 15:
            arr = np.asarray(closes, dtype=float)
            rets = np.diff(arr) / np.maximum(arr[:-1], 1e-4)
            fallback_ret_list.append(rets)

    avg_corr = 0.0
    if len(dated_series_list) >= 2:
        try:
            df_px = pd.concat(dated_series_list, axis=1)
            df_ret = df_px.pct_change(fill_method=None)
            corr_m = df_ret.corr(min_periods=10).values
            upper_vals = [float(corr_m[i, j]) for i in range(corr_m.shape[0]) for j in range(i + 1, corr_m.shape[1]) if not np.isnan(corr_m[i, j])]
            if upper_vals: avg_corr = round(float(np.mean(upper_vals)), 2)
        except Exception:
            avg_corr = 0.0
    elif len(fallback_ret_list) >= 2:
        min_len = min(len(r) for r in fallback_ret_list)
        if min_len >= 10:
            mat = np.vstack([r[-min_len:] for r in fallback_ret_list])
            corr_m = np.corrcoef(mat)
            upper_vals = [float(corr_m[i, j]) for i in range(len(fallback_ret_list)) for j in range(i + 1, len(fallback_ret_list)) if not np.isnan(corr_m[i, j])]
            if upper_vals: avg_corr = round(float(np.mean(upper_vals)), 2)

    is_high_risk = (avg_corr >= 0.70) or (max_sector_pct >= 60.0)
    return {"has_alert": True, "count": n, "avg_corr": avg_corr, "top_genre": top_genre, "max_sector_pct": max_sector_pct, "is_high_risk": is_high_risk}

def evaluate_journal_trade_audit(entry: dict, all_stocks: list) -> str:
    code = entry.get("code", "")
    full_code_j = str(entry.get("full_code", code)).strip().upper()
    is_jp_j = (".T" in full_code_j) or bool(re.match(r"^[0-9]{3}[0-9A-Z]$", full_code_j))
    name = entry.get("name", "")
    side = entry.get("side", "LONG")
    ep = float(entry.get("entry_price", 0.0))
    xp = float(entry.get("exit_price") or ep)
    tp = float(entry.get("tp_price", ep))
    sl = float(entry.get("sl_price", ep))
    pnl_pct = float(entry.get("pnl_pct", 0.0))
    pnl_val = float(entry.get("pnl_amount", entry.get("pnl_yen", 0.0)))
    pnl_disp = f"{pnl_val:+,.0f}円" if is_jp_j else f"{'+' if pnl_val >= 0 else '-'}${abs(pnl_val):,.2f}"
    ep_disp = fmt_px(ep, is_jp_j, full_code_j)
    xp_disp = fmt_px(xp, is_jp_j, full_code_j)
    tp_disp = fmt_px(tp, is_jp_j, full_code_j)
    sl_disp = fmt_px(sl, is_jp_j, full_code_j)
    exec_g = str(entry.get("exec_grade", ""))

    if load_gemini_cfg().get("api_key"):
        sys_p = "クオンツ監査委員会のAEGISとSENTINELとしてトレード記録を100点満点で採点し、エントリー根拠・損切り規律・利確執行の良かった点と改善点を300〜420文字で具体的に講評せよ。"
        u_p = f"銘柄:{name}({code}) / 市場:{'日本株(JPY)' if is_jp_j else '米国株(USD)'} / 方向:{side} / 執行グレード:{exec_g} / 約定:{ep_disp} / 決済:{xp_disp} / 計画TP:{tp_disp} / 計画SL:{sl_disp} / 損益:{pnl_pct:+.2f}% ({pnl_disp})"
        res, _ = call_real_llm_api(sys_p, u_p, expect_json=False, max_tokens=2048)
        if res and len(res.strip()) > 25:
            return re.sub(r'```[a-zA-Z]*|```', '', res).strip()

    sl_breached = (xp < sl * 0.995) if side == "LONG" else (xp > sl * 1.005)
    score = 75
    if pnl_pct > 0: score += 15
    if sl_breached: score -= 28
    if "Grade-C" in exec_g: score -= 12
    score = int(np.clip(score, 20, 98))
    sl_comment = "⚠️ 計画逆指値（SL）を超えて損失が拡大しています。次回はエントリーと同時に自動逆指値注文を必ず設定してください。" if sl_breached else "✅ 計画逆指値（SL）の規律範囲内でリスクコントロールが機能しています。"
    tp_comment = "🎯 計画通りの利確執行で期待値通りのトレードです。+1.3Rでの35%分割利確習慣を継続しましょう。" if pnl_pct >= 1.0 else ("⚖️ 微損・微損撤退です。方向感が崩れた際の早期撤退は資金防衛として有効です。" if pnl_pct > -1.0 else "🛡️ 損切り後のドテンやリベンジ売買を控え、次のGrade-A銘柄を待ちましょう。")
    return f"【AEGIS＆SENTINEL 規律監査スコア: {score}点】\n・損益結果: {pnl_pct:+.2f}%（{pnl_disp}）｜執行グレード: {exec_g}\n・リスク監査(SENTINEL): {sl_comment}\n・資金管理講評(AEGIS): {tp_comment}"

def _cb_back_from_news_detail():
    prev_f = st.session_state.get("prev_focused_stock_item")
    if prev_f:
        st.session_state["focused_stock_item"] = prev_f
        st.session_state["prev_focused_stock_item"] = None
    st.session_state["navigation_page"] = "TOP"
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _cb_clear_custom_search():
    st.session_state["custom_search_code"] = ""
    if "search_code_input" in st.session_state:
        st.session_state["search_code_input"] = ""
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _cb_open_ipo_diag(full_c: str):
    st.session_state["custom_search_code"] = full_c
    st.session_state["scroll_top_trig"] = int(time.time() * 1000)

def _render_news_cards_only(news_items: list, key_prefix: str = "nl"):
    if not news_items:
        st.info("現在、直近18〜24時間以内の新規重大ヘッドラインは検出されていません（バックグラウンドで自動監視中です）。")
        return
    src_opts = ["🌐 全て", "🐂 moomoo速報のみ", "🇯🇵 株探・TDnet"]
    cur_f = st.session_state.get(f"news_src_filter_{key_prefix}", "🌐 全て")
    if cur_f not in src_opts:
        cur_f = "🌐 全て"
    if hasattr(st, "pills"):
        sel_f = st.pills("ニュースソース絞り込み", src_opts, default=cur_f, selection_mode="single", label_visibility="collapsed", key=f"news_pills_{key_prefix}")
        cur_f = sel_f if sel_f in src_opts else "🌐 全て"
    else:
        cur_f = st.radio("ニュースソース絞り込み", src_opts, index=src_opts.index(cur_f), horizontal=True, label_visibility="collapsed", key=f"news_radio_{key_prefix}")
    st.session_state[f"news_src_filter_{key_prefix}"] = cur_f

    filtered_items = news_items
    if cur_f == "🐂 moomoo速報のみ":
        filtered_items = [x for x in news_items if x.get("stream_tag") == "moomoo"]
    elif cur_f == "🇯🇵 株探・TDnet":
        filtered_items = [x for x in news_items if x.get("stream_tag") in ("kabutan", "tdnet")]

    if not filtered_items:
        st.info(f"「{cur_f}」に該当する速報ニュースは現在ありません。")
        return

    for n in filtered_items:
        age_lbl = n.get("age_label") or _format_news_age_label(float(n.get("age_hours", 1.0)))
        breaking_tag = '<span class="pill-badge" style="background:#f59e0b;color:#0f172a;border-color:#fde047;font-weight:900;">⚡超速報</span> ' if n.get("is_breaking") else ""
        mm_tag = '<span class="pill-badge" style="background:rgba(245,158,11,0.22);border-color:#f59e0b;color:#fde047;font-weight:800;">🐂 moomoo</span> ' if n.get("stream_tag") == "moomoo" else ""
        cross_tag = '<span class="pill-badge" style="background:rgba(16,185,129,0.2);border-color:#10b981;color:#6ee7b7;font-weight:800;">✅ クロス検証済</span>' if n.get("cross_verified") else ""
        st.markdown(f'<div class="rank-card" style="border-left-color:#ef4444;"><div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;"><div>{breaking_tag}{mm_tag}<span style="font-size:11px;color:#f87171;font-weight:800;">🚨 {html.escape(n["cat"])}</span> {cross_tag}</div><div><span style="font-size:10.5px;color:#94a3b8;margin-right:6px;">{html.escape(n.get("source",""))} ({html.escape(age_lbl)})</span><span class="pill-badge" style="color:#fde047;border-color:#fde047;">実測重要度: {n.get("impact_score", 70)}点</span></div></div><div style="font-size:14.5px;font-weight:800;color:#f8fafc;margin-top:4px;margin-bottom:4px;">{html.escape(n["title"])}</div></div>', unsafe_allow_html=True)
        if st.button("🔥 詳細レポートを見る", key=f"{key_prefix}_{n['id']}", use_container_width=True):
            _navigate_to_news_detail(n)

def _render_top_breaking_news_bar_impl():
    if st.session_state.get("navigation_page") != "TOP":
        return
    snap_n = get_bg_news_snapshot(force_sync_if_empty=True)
    news_items = snap_n.get("items", [])
    if not news_items:
        return
    top_n = news_items[0]
    brk_tag = "⚡超速報 " if top_n.get("is_breaking") else ""
    age_s = top_n.get("age_label") or _format_news_age_label(float(top_n.get("age_hours", 1.0)))
    upd_hm = str(snap_n.get("updated_hm") or now_jst().strftime("%H:%M"))
    headline_lbl = f"🚨 {brk_tag}[{age_s}] {top_n['title'][:36]}… ▶ 解説 ｜ ● LIVE {upd_hm}"
    st.markdown('<div class="top-breaking-news-marker"></div>', unsafe_allow_html=True)
    if st.button(headline_lbl, key=f"top_brk_btn_{top_n.get('id', '0')}", use_container_width=True):
        _navigate_to_news_detail(top_n)

if hasattr(st, "fragment"):
    try:
        render_top_breaking_news_bar = st.fragment(run_every=90)(_render_top_breaking_news_bar_impl)
    except TypeError:
        render_top_breaking_news_bar = st.fragment(_render_top_breaking_news_bar_impl)
else:
    render_top_breaking_news_bar = _render_top_breaking_news_bar_impl

def _render_news_category_list_impl():
    if st.session_state.get("navigation_page") != "TOP":
        return
    snap_n = get_bg_news_snapshot(force_sync_if_empty=True)
    news_items = snap_n.get("items", [])
    st.caption(f"📡 バックグラウンド自動監視中（最終同期: {snap_n.get('updated_hm', '--:--')} JST / 150秒間隔シームレス自動更新）")
    _render_news_cards_only(news_items, key_prefix="tab_n")

if hasattr(st, "fragment"):
    try:
        render_news_category_list = st.fragment(run_every=120)(_render_news_category_list_impl)
    except TypeError:
        render_news_category_list = st.fragment(_render_news_category_list_impl)
else:
    render_news_category_list = _render_news_category_list_impl

active_nav_page = st.session_state.get("navigation_page", "TOP")

if active_nav_page == "MANUAL":
    render_user_manual_page()
    st.stop()

if active_nav_page == "DEEP_DIVE":
    cu_dd = st.session_state.get("authenticated_user", "").strip().lower()
    db_dd = load_mem()
    u_dd = db_dd.get(cu_dd, {})
    dd_st = u_dd.get("deep_dive_status", "approved" if u_dd.get("deep_dive_allowed") else "none")
    adm_c_dd = ADMIN_EMAIL.strip().lower()
    is_dd_ok = bool(adm_c_dd and cu_dd == adm_c_dd) or (dd_st == "approved")

    if not is_dd_ok:
        st.markdown(
            '<div class="glass-header" style="border-left:4px solid #f59e0b;">'
            '<div class="brand-luxury">YAMASHISHI DEEP DIVE</div>'
            '<div style="color:#fde047;font-weight:800;font-size:14px;margin-top:8px;">🔒 アクセス権限が必要です</div>'
            '<div style="color:#cbd5e1;font-size:12.5px;margin-top:6px;line-height:1.7;">'
            'ディープサーチ（単一銘柄・極限解析ターミナル）を利用するには、管理者からの閲覧権限が必要です。<br>'
            '下のボタンから利用権限を申請してください。</div></div>',
            unsafe_allow_html=True
        )
        if dd_st == "pending":
            st.info("⏳ 現在、管理者の承認審査待ちです。承認されるまでしばらくお待ちください。")
        else:
            if st.button("📩 管理者へディープサーチ利用権限を申請する", use_container_width=True, type="primary"):
                if cu_dd in db_dd:
                    db_dd[cu_dd]["deep_dive_status"] = "pending"
                    db_dd[cu_dd]["deep_dive_applied_at"] = now_jst().strftime("%Y-%m-%d %H:%M")
                    db_set("mem", db_dd, sync_supabase=True)
                    st.success("✅ 利用権限を申請しました！管理者の承認をお待ちください。")
                    st.rerun()
        st.button("⬅️ トップ画面に戻る", use_container_width=True, on_click=_cb_open_page, args=("TOP",))
        render_disclaimer_footer()
        st.stop()

    import deep_dive
    dd_tgt_fc = str(st.session_state.get("dd_target_code", "NVDA")).strip().upper()
    try:
        bg_m_dd = _get_bg_market_refresher()
        with bg_m_dd["lock"]:
            snap_dd = bg_m_dd.get("snapshot")
        if isinstance(snap_dd, dict) and isinstance(snap_dd.get("raw_5m"), (pd.DataFrame, dict)):
            raw_5m_dd = snap_dd["raw_5m"]
            tot_c_dd = int(snap_dd.get("total_codes") or 42)
            df_yf_pref = _extract_ticker_df(raw_5m_dd, dd_tgt_fc, tot_c_dd)
            mm_ov_pref = (snap_dd.get("mm_5m_overrides") or {}).get(dd_tgt_fc)
            mm_ex_pref = (snap_dd.get("mm_extra_map") or {}).get(dd_tgt_fc) or {}
            snap_px_pref = float((mm_ex_pref.get("snapshot") or {}).get("last_price") or 0.0)
            df_pref = merge_5m_with_moomoo(df_yf_pref, mm_ov_pref, dd_tgt_fc, snap_last_price=snap_px_pref)
            if df_pref is not None and not df_pref.empty and len(df_pref) >= 25:
                st.session_state["dd_prefetched_5m_cache"] = {dd_tgt_fc: (time.time(), df_pref)}
        if isinstance(snap_dd, dict) and isinstance(snap_dd.get("daily_2y_map"), dict):
            d2_ent = snap_dd["daily_2y_map"].get(dd_tgt_fc)
            if isinstance(d2_ent, dict):
                df_1d_clean_p = d2_ent.get("df_daily_clean")
                if isinstance(df_1d_clean_p, pd.DataFrame) and not df_1d_clean_p.empty:
                    req_1d_cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df_1d_clean_p.columns]
                    if len(req_1d_cols) >= 5:
                        df_1d_pref = df_1d_clean_p[req_1d_cols].copy()
                        idx_1d = pd.to_datetime(df_1d_pref.index, errors="coerce")
                        if getattr(idx_1d, "tz", None) is not None:
                            idx_1d = idx_1d.tz_localize(None)
                        df_1d_pref.index = idx_1d.normalize()
                        df_1d_pref = df_1d_pref[~df_1d_pref.index.duplicated(keep="last")].sort_index()
                        st.session_state["dd_prefetched_1d_cache"] = {dd_tgt_fc: (time.time(), df_1d_pref)}
    except Exception:
        pass
    deep_dive.render_deep_dive_page(
        init_code=dd_tgt_fc,
        init_style=st.session_state.get("dd_target_style", "デイトレード"),
        gemini_api_key=load_gemini_cfg().get("api_key", ""),
        lab_ctx=st.session_state.get("dd_lab_ctx")
    )
    sync_dd_intel_from_session(dd_tgt_fc)
    render_disclaimer_footer()
    st.stop()

adm_c_page = ADMIN_EMAIL.strip().lower()
if active_nav_page == "ADMIN" and adm_c_page and cu == adm_c_page:
    render_admin_control_center()
    st.stop()

if active_nav_page == "NEWS_LIST":
    snap_nl = get_bg_news_snapshot(force_sync_if_empty=True)
    news_items_page = snap_nl.get("items", [])
    st.markdown(
        f'<div class="glass-header" style="border-left:4px solid #ef4444;">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">'
        f'<div style="font-size:17px;font-weight:800;color:#f8fafc;">🚨 重大マーケットニュース＆適時開示 リアルタイム速報一覧（全{len(news_items_page)}件）</div>'
        f'<span style="font-size:10.5px;color:#fde047;font-family:\'JetBrains Mono\',monospace;">● LIVE 自動監視中 ({html.escape(str(snap_nl.get("updated_hm","--:--")))})</span>'
        f'</div></div>',
        unsafe_allow_html=True
    )
    st.button("⬅️ トップ画面に戻る", key="news_list_back_top", use_container_width=True, type="primary", on_click=_cb_reset_to_top)
    _render_news_cards_only(news_items_page, key_prefix="nl_page")
    st.button("⬅️ トップ画面に戻る", key="news_list_back_bottom", use_container_width=True, type="primary", on_click=_cb_reset_to_top)
    render_disclaimer_footer()
    st.stop()

if active_nav_page == "NEWS_DETAIL":
    tn = st.session_state.get("selected_news_item")
    if not tn:
        bg_items_fallback = get_bg_news_snapshot(force_sync_if_empty=True).get("items", [])
        tn = bg_items_fallback[0] if bg_items_fallback else None
    if not tn:
        st.info("現在、新規の重大ヘッドラインは検出されていません。")
        st.button("⬅️ 戻る", use_container_width=True, type="primary", on_click=_cb_back_from_news_detail)
        render_disclaimer_footer()
        st.stop()
    det = tn.get("detail") or analyze_news_impact_and_links(tn.get("title", ""), tn.get("cat", ""), tn.get("summary", ""))
    st_short = investment_style.split(" ")[1] if " " in investment_style else "デイトレード"
    body_html, mech_html, time_html, risk_html, act_html = [html.escape(det.get(k, "")).replace("\n", "<br>") for k in ("news_body", "mechanism", "timeline", "risk_note", "action_guide")]
    src_link = tn.get("link", "")
    link_btn = f'<div style="margin-top:10px;"><a href="{html.escape(src_link)}" target="_blank" rel="noopener noreferrer" class="ipo-link-btn">📰 報道元オリジナル記事を開く ({html.escape(tn.get("source", "News"))})</a></div>' if src_link else ""
    breaking_badge = '<span class="pill-badge" style="background:#f59e0b;color:#0f172a;border-color:#fde047;font-weight:900;">⚡超速報</span>' if tn.get("is_breaking") else ""
    cross_badge = '<span class="pill-badge" style="background:rgba(16,185,129,0.25);border-color:#10b981;color:#6ee7b7;font-weight:800;">✅ 複数メディア・クロス検証済</span>' if tn.get("cross_verified") else ""
    age_disp_det = tn.get("age_label") or _format_news_age_label(float(tn.get("age_hours", 1.0)))

    st.button("⬅️ 戻る", key="news_detail_back_top", use_container_width=True, type="primary", on_click=_cb_back_from_news_detail)
    st.markdown(f'<div class="glass-header" style="border-left:4px solid #ef4444;"><div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;"><div><span class="pill-badge" style="background:#ef4444;color:#fff;font-weight:800;">🚨 重大ニュース解説レポート ｜ {html.escape(tn.get("cat", "速報"))} (重要度: {tn.get("impact_score", 70)}点)</span>{breaking_badge}{cross_badge}</div><span style="font-size:11px;color:#94a3b8;">配信元: {html.escape(tn.get("source", "Market Wire"))} ｜ {html.escape(tn.get("pub_date", ""))} ({html.escape(age_disp_det)})</span></div><div style="font-size:17.5px;font-weight:800;color:#f8fafc;margin-top:8px;line-height:1.4;">{html.escape(tn["title"])}</div><div style="font-size:11.5px;color:#fde047;margin-top:6px;font-weight:700;">🎯 直撃テーマ領域: {html.escape(det.get("sector_focus", ""))}</div>{link_btn}</div>', unsafe_allow_html=True)

    ai_slot = st.empty()
    cached_ai_txt = get_cached_ai_news_deep_report(tn, st_short)
    has_gem_key = bool(load_gemini_cfg().get("api_key"))

    def _render_ai_deep_slot(txt_val: str):
        if txt_val:
            ai_slot.markdown(f'<div class="rank-card" style="border-left-color:#10b981;background:linear-gradient(180deg,#06281e 0%,#090d16 100%)!important;"><div style="font-size:14px;font-weight:800;color:#10b981;margin-bottom:6px;">🧠 Gemini AI生成・個別記事深掘り解析</div><div style="font-size:12.5px;line-height:1.75;color:#ecfdf5;">{html.escape(txt_val).replace(chr(10), "<br>")}</div></div>', unsafe_allow_html=True)
        else:
            ai_slot.markdown('<div class="rank-card" style="border-left-color:#f59e0b;background:linear-gradient(180deg,#1e180b 0%,#090d16 100%)!important;"><div style="font-size:13px;font-weight:800;color:#fde047;margin-bottom:4px;">⚙️ やさしいセクター＆立ち回り解説モード（Gemini API未接続時）</div><div style="font-size:12px;line-height:1.65;color:#fef3c7;">現在Gemini APIキーが未接続のため、報道要点と初心者にもわかりやすい立ち回りガイド（セクター共通フレームワーク）を表示しています。</div></div>', unsafe_allow_html=True)

    if cached_ai_txt or not has_gem_key:
        _render_ai_deep_slot(cached_ai_txt)

    st.markdown(f'<div class="rank-card" style="border-left-color:#38bdf8;"><div style="font-size:14px;font-weight:800;color:#38bdf8;margin-bottom:6px;">📰 1. ニュース要点 ＆ やさしいテーマ背景</div><div style="font-size:12.5px;line-height:1.75;color:#e2e8f0;">{body_html}</div></div><div class="rank-card" style="border-left-color:#a855f7;"><div style="font-size:14px;font-weight:800;color:#e9d5ff;margin-bottom:6px;">🧠 2. 資金が動く仕組み（セクター波及の流れ）（セクター共通フレームワーク）</div><div style="font-size:12.5px;line-height:1.75;color:#e2e8f0;">{mech_html}</div><hr style="border-color:rgba(168,85,247,0.25);margin:12px 0;"><div style="font-size:13.5px;font-weight:800;color:#fde047;margin-bottom:6px;">⏱️ 3. 時間帯別の値動きイメージ（セクター共通フレームワーク）</div><div style="font-size:12px;line-height:1.75;color:#cbd5e1;">{time_html}</div><hr style="border-color:rgba(239,68,68,0.25);margin:12px 0;"><div style="font-size:13px;font-weight:800;color:#f87171;margin-bottom:4px;">⚠️ 4. 高値掴み・ダマシ警戒リスク ＆ 撤退基準（セクター共通フレームワーク）</div><div style="font-size:12px;line-height:1.7;color:#fca5a5;">{risk_html}</div><div class="beginner-action-box" style="margin-top:12px;"><b>⚡ 5. 【{st_short}】初心者向け・失敗しない注文と利確・損切りガイド（セクター共通フレームワーク）</b><br>{act_html}</div></div>', unsafe_allow_html=True)
    st.button("⬅️ 戻る", key="news_detail_back_bottom", use_container_width=True, type="primary", on_click=_cb_back_from_news_detail)

    if (not cached_ai_txt) and has_gem_key:
        with ai_slot.container():
            with st.spinner("🧠 Gemini AIが個別記事を深掘り解析中..."):
                fresh_ai_txt = generate_ai_news_deep_report(tn, st_short)
        _render_ai_deep_slot(fresh_ai_txt)
    render_disclaimer_footer()
    st.stop()

news_snap_main = get_bg_news_snapshot(force_sync_if_empty=True)
all_impact_news = news_snap_main.get("items", [])
current_news_sig = str(news_snap_main.get("news_sig", "init"))
shared_intel_snapshot = load_shared_ticker_intel()
news_by_code_snapshot = _build_news_by_code_map(all_impact_news)

bg_mkt_main = _get_bg_market_refresher()
with bg_mkt_main["lock"]:
    snap_main_obj = bg_mkt_main.get("snapshot")
    current_snap_ver = int(float(snap_main_obj.get("fetched_ts", 0.0))) if isinstance(snap_main_obj, dict) else 0

@st.cache_data(ttl=86400)
def _load_practice_manual_pdf_bytes() -> bytes:
    fname = "YAMASHISHI LAB & DEEP DIVE 完全実践マニュアル（高密度・実戦アドバイス付）.pdf"
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
    for cand_p in (fname, os.path.join(base_dir, fname), os.path.join("docs", fname), os.path.join("assets", fname)):
        if os.path.exists(cand_p):
            try:
                with open(cand_p, "rb") as f_pdf:
                    raw_b = f_pdf.read()
                    if raw_b.startswith(b"%PDF"):
                        return raw_b
            except Exception:
                pass
    return b""

macro_info = fetch_macro()
mm_mkt_state = fetch_moomoo_market_state()
mm_state_chip = ""
if mm_mkt_state:
    us_st_s = mm_mkt_state.get("US", "-")
    jp_st_s = mm_mkt_state.get("JP", "-")
    mm_state_chip = f'<div class="lab-ribbon-chip" style="border-color:rgba(245,158,11,0.42);color:#fde047;"><span>🐂</span><span>US:{html.escape(us_st_s)} / JP:{html.escape(jp_st_s)}</span></div>'
ribbon_chips = "".join([
    f'<div class="lab-ribbon-chip">'
    f'<span style="color:#94a3b8;">{html.escape(str(m["label"]))}</span>'
    f'<span style="color:{"#10b981" if m["diff"]>=0 else "#ef4444"};font-weight:800;">{m["diff"]:+.2f}%</span>'
    f'</div>'
    for m in macro_info.values()
]) + mm_state_chip
manual_pdf_bytes = _load_practice_manual_pdf_bytes()
manual_dl_fname = "YAMASHISHI LAB & DEEP DIVE 完全実践マニュアル（高密度・実戦アドバイス付）.pdf"
manual_btn_html = ""
if manual_pdf_bytes:
    pdf_b64 = base64.b64encode(manual_pdf_bytes).decode("ascii")
    manual_btn_html = (
        f'<a href="data:application/pdf;base64,{pdf_b64}" '
        f'download="{html.escape(manual_dl_fname)}" '
        f'style="flex-shrink:0;display:inline-flex;align-items:center;height:26px;padding:0 9px;'
        f'border-radius:6px;background:linear-gradient(135deg,rgba(14,165,233,0.18),rgba(168,85,247,0.16));'
        f'border:1px solid rgba(56,189,248,0.55);color:#7dd3fc;text-decoration:none;'
        f'font-family:\'JetBrains Mono\',sans-serif;font-size:10px;font-weight:800;letter-spacing:0.2px;'
        f'white-space:nowrap;box-shadow:0 2px 8px rgba(0,0,0,0.45),0 0 8px rgba(56,189,248,0.16);">'
        f'実践マニュアルPDF</a>'
    )

st.markdown(
    f'<div class="glass-header">'
    f'<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;width:100%;min-width:0;">'
    f'<div class="brand-luxury" style="width:auto;flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;">YAMASHISHI LAB</div>'
    f'{manual_btn_html}'
    f'</div>'
    f'<div style="font-size:10px;color:#94a3b8;font-family:\'JetBrains Mono\',monospace;margin-top:2px;">3-TIER MTF × DEEP DIVE FUSION × 5-AUDITOR COUNCIL</div>'
    f'<div class="lab-thin-ribbon" style="margin-top:6px;margin-bottom:0;">{ribbon_chips}</div>'
    f'</div>',
    unsafe_allow_html=True
)

if active_nav_page == "TOP":
    render_top_breaking_news_bar()

_cache_pool_key = f"pool_v28_full_{investment_style}_{sorted(list(ac_b))}_{total_capital}_{risk_tolerance_pct}"
_bg_cp_ts = 0.0
_bg_cp_obj = None
with bg_mkt_main["lock"]:
    _bg_cp_obj = (bg_mkt_main.get("computed_pools") or {}).get(investment_style)
    if isinstance(_bg_cp_obj, dict):
        _bg_cp_ts = float(_bg_cp_obj.get("updated_ts", 0.0))

if _cache_pool_key not in st.session_state:
    if isinstance(_bg_cp_obj, dict) and _bg_cp_obj.get("all_res") and ac_b == {"core_vol", "core_inst", "core_mom"}:
        g_res, all_res = _bg_cp_obj["gmap"], _bg_cp_obj["all_res"]
        st.session_state[_cache_pool_key] = (g_res, all_res)
        st.session_state[f"_pool_ts_{_cache_pool_key}"] = _bg_cp_ts
    else:
        _persisted_pool = db_get("last_bg_pool_cache", None, deepcopy_result=False)
        if (
            isinstance(_persisted_pool, dict)
            and _persisted_pool.get("style") == investment_style
            and isinstance(_persisted_pool.get("gmap"), dict)
            and isinstance(_persisted_pool.get("all_res"), list)
            and _persisted_pool.get("all_res")
            and ac_b == {"core_vol", "core_inst", "core_mom"}
        ):
            g_res, all_res = _persisted_pool["gmap"], _persisted_pool["all_res"]
            st.session_state[_cache_pool_key] = (g_res, all_res)
            st.session_state[f"_pool_ts_{_cache_pool_key}"] = float(_persisted_pool.get("updated_ts", 0.0))
        else:
            with st.spinner(f"⚛️ 【{investment_style.split(' ')[1]}】週足10年×日足2年×5分足60日 3階層MTF＋速報連動スコアリングを実行中..."):
                g_res, all_res = fetch_pool_batch(macro_info, investment_style, core_vol=("core_vol" in ac_b), core_inst=("core_inst" in ac_b), core_mom=("core_mom" in ac_b), total_cap=total_capital, risk_pct=risk_tolerance_pct, snap_ver=current_snap_ver)
                st.session_state[_cache_pool_key] = (g_res, all_res)
                st.session_state[f"_pool_ts_{_cache_pool_key}"] = time.time()
else:
    g_res, all_res = st.session_state[_cache_pool_key]
    _cur_pool_ts = float(st.session_state.get(f"_pool_ts_{_cache_pool_key}", 0.0))
    if isinstance(_bg_cp_obj, dict) and _bg_cp_obj.get("all_res") and _bg_cp_ts > _cur_pool_ts and ac_b == {"core_vol", "core_inst", "core_mom"}:
        g_res, all_res = _bg_cp_obj["gmap"], _bg_cp_obj["all_res"]
        st.session_state[_cache_pool_key] = (g_res, all_res)
        st.session_state[f"_pool_ts_{_cache_pool_key}"] = _bg_cp_ts
    if st.session_state.get("_last_overlaid_news_sig") != current_news_sig:
        st.session_state["_last_overlaid_news_sig"] = current_news_sig
        overlaid_live = _apply_news_overlay_fast(all_res, news_by_code_snapshot)
        overlaid_map = {}
        new_all = []
        for it_ov in overlaid_live:
            merged_ov = _merge_dd_intel_into_lab_item(it_ov, intel_map_override=shared_intel_snapshot)
            overlaid_map[merged_ov["full_code"]] = merged_ov
            new_all.append(merged_ov)
        def _is_elig_live(it_x: dict) -> int:
            ft_d = it_x.get("forward_test", {})
            t_days = int(ft_d.get("total_days", 0))
            pf_v = float(ft_d.get("profit_factor", 0.0))
            return 1 if (int(it_x.get("exec_score", 0)) >= 4 and (t_days < 3 or pf_v >= 1.0)) else 0
        new_all.sort(key=lambda x: (_is_elig_live(x), float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0)))), reverse=True)
        new_gmap = {g: sorted([overlaid_map[x["full_code"]] for x in items if x["full_code"] in overlaid_map], key=lambda x: (_is_elig_live(x), float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0)))), reverse=True) for g, items in g_res.items()}
        g_res, all_res = new_gmap, new_all
        st.session_state[_cache_pool_key] = (g_res, all_res)

_usdjpy_cb = float((macro_info or {}).get("usdjpy", {}).get("price") or 150.0)
_j_list_cb = load_trade_journal(cu) if cu else []
_today_cb_s = now_jst().strftime("%Y-%m-%d")
_open_risk_yen = 0.0
_today_pnl_yen = 0.0
for _je_cb in _j_list_cb:
    if not isinstance(_je_cb, dict):
        continue
    _fc_cb = str(_je_cb.get("full_code") or _je_cb.get("code") or "").strip().upper()
    _is_jp_cb = (_je_cb.get("currency") == "JPY") or (".T" in _fc_cb) or bool(re.match(r"^[0-9]{3}[0-9A-Z]$", _fc_cb))
    _fx_cb = 1.0 if _is_jp_cb else _usdjpy_cb
    if _je_cb.get("status") == "OPEN":
        _ep_cb = float(_je_cb.get("entry_price", 0.0))
        _sl_cb = float(_je_cb.get("sl_price", 0.0))
        _sh_cb = int(_je_cb.get("shares", 0))
        _open_risk_yen += abs(_ep_cb - _sl_cb) * _sh_cb * _fx_cb
    elif _je_cb.get("status") == "CLOSED" and str(_je_cb.get("closed_at") or "").startswith(_today_cb_s):
        _today_pnl_yen += float(_je_cb.get("pnl_amount", _je_cb.get("pnl_yen", 0.0))) * _fx_cb
_cap_cb = max(float(total_capital or 1000000.0), 1.0)
_open_risk_pct = round((_open_risk_yen / _cap_cb) * 100.0, 2)
_today_pnl_pct = round((_today_pnl_yen / _cap_cb) * 100.0, 2)
_daily_loss_lock_active = bool(_today_pnl_pct <= -3.0)
st.session_state["_daily_loss_lock_active"] = _daily_loss_lock_active
_risk_chip_col = "#ef4444" if _daily_loss_lock_active else ("#fde047" if _open_risk_pct >= 6.0 else "#6ee7b7")
_risk_chip_txt = f"🚫 本日DD上限到達({_today_pnl_pct:+.2f}%)" if _daily_loss_lock_active else f"🛡️ 建玉リスク {_open_risk_pct:.1f}% / 本日損益 {_today_pnl_pct:+.2f}%"

_pool_jp_cnt = sum(1 for x in all_res if str(x.get("full_code", "")).endswith(".T"))
_pool_us_cnt = sum(1 for x in all_res if not str(x.get("full_code", "")).endswith(".T"))
_pool_mm_cnt = sum(1 for x in all_res if bool(x.get("moomoo_active", False)))
_mm_status_chip = (
    f'<span class="lab-ribbon-chip" style="border-color:rgba(16,185,129,0.45);color:#6ee7b7;font-weight:800;">🐂 moomoo RT反映: {_pool_mm_cnt}銘柄</span>'
    if _pool_mm_cnt > 0
    else '<span class="lab-ribbon-chip" style="border-color:rgba(239,68,68,0.45);color:#fca5a5;font-weight:800;">🔴 moomoo未反映（管理画面で診断確認）</span>'
)
_pwf_top = db_get("last_portfolio_wf_stats", {})
_pwf_chip = ""
if isinstance(_pwf_top, dict) and int(_pwf_top.get("n_trades", 0)) >= 10:
    _pwf_chip = (
        f'<span class="lab-ribbon-chip" style="border-color:rgba(168,85,247,0.45);color:#e9d5ff;font-weight:800;">'
        f'📊 全市場PF(R)={float(_pwf_top.get("pf_r",0.0)):.2f} / 期待{float(_pwf_top.get("expectancy_r",0.0)):+.2f}R / N={int(_pwf_top.get("n_trades",0))}'
        f'</span>'
    )
st.markdown(
    f'<div class="lab-thin-ribbon">'
    f'<span class="lab-ribbon-chip" style="border-color:rgba(56,189,248,0.4);color:#e0f2fe;font-weight:800;">🌐 プール: 🇯🇵 {_pool_jp_cnt}銘柄 / 🇺🇸 {_pool_us_cnt}銘柄</span>'
    f'<span class="lab-ribbon-chip" style="border-color:{_risk_chip_col};color:{_risk_chip_col};font-weight:800;">{_risk_chip_txt}</span>'
    f'{_pwf_chip}'
    f'<span class="lab-ribbon-chip" style="border-color:rgba(148,163,184,0.35);color:#cbd5e1;">📏 実測取得範囲: 銘柄別に実測表示</span>'
    f'{_mm_status_chip}'
    f'</div>',
    unsafe_allow_html=True,
)

if st.session_state.get("last_synced_style") != investment_style:
    st.session_state["last_synced_style"] = investment_style
    res_by_fc = {it["full_code"]: it for it in all_res}
    foc_cur = st.session_state.get("focused_stock_item")
    if isinstance(foc_cur, dict) and foc_cur.get("full_code"):
        fc_f = foc_cur["full_code"]
        refreshed_f = res_by_fc.get(fc_f) or fetch_one(fc_f, macro_info, investment_style, core_vol=("core_vol" in ac_b), core_inst=("core_inst" in ac_b), core_mom=("core_mom" in ac_b), total_cap=total_capital, risk_pct=risk_tolerance_pct)
        if refreshed_f: st.session_state["focused_stock_item"] = _merge_dd_intel_into_lab_item(refreshed_f, intel_map_override=shared_intel_snapshot)
    st.session_state["_wl_needs_style_sync"] = investment_style

focused_item = st.session_state.get("focused_stock_item")
if focused_item:
    res_by_fc_live = {it["full_code"]: it for it in all_res}
    foc_fc = str(focused_item.get("full_code", "")).strip().upper()
    if foc_fc in res_by_fc_live:
        focused_item = res_by_fc_live[foc_fc]
    focused_item = _merge_dd_intel_into_lab_item(focused_item, intel_map_override=shared_intel_snapshot)
    st.markdown("### 🔵 銘柄詳細・売買合議フォーカスモード")
    foc_df = None
    with bg_mkt_main["lock"]:
        snap_f = bg_mkt_main.get("snapshot")
    if isinstance(snap_f, dict):
        mm_ov_f = snap_f.get("mm_5m_overrides") or {}
        mm_ex_f = (snap_f.get("mm_extra_map") or {}).get(foc_fc) or {}
        snap_px_f = float((mm_ex_f.get("snapshot") or {}).get("last_price") or 0.0)
        df_yf_f = None
        if isinstance(snap_f.get("raw_5m"), (pd.DataFrame, dict)):
            raw_5m_snap = snap_f["raw_5m"]
            tot_codes_snap = int(snap_f.get("total_codes") or (len(snap_f.get("universe") or ()) or 42))
            df_yf_f = _extract_ticker_df(raw_5m_snap, foc_fc, tot_codes_snap)
        merged_f = merge_5m_with_moomoo(df_yf_f, mm_ov_f.get(foc_fc), foc_fc, snap_last_price=snap_px_f)
        if merged_f is not None and not merged_f.empty:
            foc_df = normalize_ohlcv_df(merged_f, min_rows=25, full_code=foc_fc)
    if foc_df is None:
        _, foc_df = fetch_one_with_df(foc_fc, macro_info, investment_style, core_vol=("core_vol" in ac_b), core_inst=("core_inst" in ac_b), core_mom=("core_mom" in ac_b), total_cap=total_capital, risk_pct=risk_tolerance_pct, news_sig="static")
    render_card(focused_item, is_custom=False, kp=f"foc_{focused_item['code']}", is_focused=True, intraday_df=foc_df, shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    render_disclaimer_footer()
    st.stop()

c1, c2 = st.columns([3.8, 1.0])
cin = c1.text_input("🔍 銘柄検索", placeholder="コード入力 (例: 6920 / 7203 / AAPL)", label_visibility="collapsed", key="search_code_input")
if c2.button("🔍 診断", use_container_width=True) and cin:
    st.session_state["custom_search_code"] = clean_k(cin); st.session_state["focused_stock_item"] = None; st.session_state["prev_focused_stock_item"] = None; st.session_state["navigation_page"] = "TOP"; st.session_state["scroll_top_trig"] = int(time.time() * 1000); st.rerun()

if st.session_state.get("custom_search_code"):
    st.markdown("### 🎯 個別銘柄・精密3階層MTFクオンツ診断モード")
    with st.spinner("📡 銘柄正式名称・週足10年・日足2年・5分足60日波形を並列解析中..."):
        cr, cr_df = fetch_one_with_df(st.session_state["custom_search_code"], macro_info, investment_style, core_vol=("core_vol" in ac_b), core_inst=("core_inst" in ac_b), core_mom=("core_mom" in ac_b), total_cap=total_capital, risk_pct=risk_tolerance_pct, news_sig="static")
    if cr:
        cr_overlaid = _apply_news_overlay_fast([cr], news_by_code_snapshot)[0]
        render_card(cr_overlaid, is_custom=True, kp="custom", intraday_df=cr_df, shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    else: st.warning("⚠️ 指定された銘柄コードのデータが取得できないか、上場廃止・無効な銘柄です。")
    st.button("⬅️ トップ画面（ランキング一覧）に戻る", key="btn_back_from_custom_diag", use_container_width=True, type="primary", on_click=_cb_clear_custom_search)
    render_disclaimer_footer()
    st.stop()

surv_logs_top = db_get("market_survival_logs", [])
disc_audit_top = db_get("last_discovery_audit", {})
if isinstance(surv_logs_top, list) and surv_logs_top:
    prom_items = [x for x in surv_logs_top if "[新規昇格" in x.get("msg", "")][:5]
    purg_items = [x for x in surv_logs_top if "[圏外追放]" in x.get("msg", "")][:5]
    bar_pills = "".join([
        f'<span class="lab-ribbon-chip" style="background:{"rgba(16,185,129,0.16)" if "[新規昇格" in it.get("msg","") else "rgba(239,68,68,0.16)"};border-color:{"rgba(16,185,129,0.42)" if "[新規昇格" in it.get("msg","") else "rgba(239,68,68,0.42)"};color:{"#6ee7b7" if "[新規昇格" in it.get("msg","") else "#fca5a5"};">'
        f'{html.escape(it.get("msg","").split(" が")[0])}</span>'
        for it in surv_logs_top[:6]
    ])
    st.markdown(
        f'<div class="lab-thin-ribbon">'
        f'<span class="lab-ribbon-chip" style="border-color:rgba(250,204,21,0.4);color:#fde047;font-weight:800;">⚔️ 入替戦 昇格{len(prom_items)}/追放{len(purg_items)}</span>'
        f'{bar_pills}</div>',
        unsafe_allow_html=True
    )
    with st.expander("⚔️ サバイバル入れ替え戦・詳細ログ", expanded=False):
        if isinstance(disc_audit_top, dict) and disc_audit_top:
            st.markdown(
                f'<div style="background:rgba(56,189,248,0.14);border:1px solid rgba(56,189,248,0.38);border-radius:6px;padding:6px 10px;margin-bottom:6px;font-size:11px;color:#e0f2fe;font-family:\'JetBrains Mono\',monospace;">'
                f'📡 <b>直近全市場スキャン実測 ({html.escape(str(disc_audit_top.get("time","-")))}):</b> '
                f'moomoo <b style="color:#fde047;">{int(disc_audit_top.get("mm_screener_cnt",0))}件</b> / '
                f'東証ランキング <b style="color:#6ee7b7;">{int(disc_audit_top.get("jp_rank_cnt",0))}件</b> / '
                f'米国スクリーナー <b style="color:#7dd3fc;">{int(disc_audit_top.get("us_screener_cnt",0))}件</b> / '
                f'日米ニュース <b style="color:#fde047;">{int(disc_audit_top.get("rss_cnt",0))}件</b> / '
                f'シード補完 <b style="color:#cbd5e1;">{int(disc_audit_top.get("seed_cnt",0))}件</b>'
                f'</div>',
                unsafe_allow_html=True
            )
        for sl in surv_logs_top[:12]:
            st.markdown(f'<div style="font-size:11px;color:#cbd5e1;padding:3px 0;border-bottom:1px solid rgba(148,163,184,0.12);"><span style="color:#94a3b8;font-family:JetBrains Mono,monospace;">{html.escape(sl.get("time",""))}</span> {html.escape(sl.get("msg",""))}</div>', unsafe_allow_html=True)

sec_rot_stats = compute_sector_rotation_stats(all_res)
if sec_rot_stats:
    sec_ribbon = "".join([
        f'<div class="lab-ribbon-chip" style="background:{"rgba(16,185,129,0.16)" if float(sr["flow_score"])>=0 else "rgba(239,68,68,0.16)"};border-color:{"rgba(16,185,129,0.42)" if float(sr["flow_score"])>=0 else "rgba(239,68,68,0.42)"};">'
        f'<span style="color:#f8fafc;font-weight:800;">{html.escape(sr["genre"].split("・")[0])}</span>'
        f'<span style="color:{"#6ee7b7" if float(sr["flow_score"])>=0 else "#fca5a5"};font-weight:800;">{sr["avg_rs30"]:+.2f}%</span>'
        f'<span style="color:#94a3b8;">({sr["avg_rvol"]}x)</span></div>'
        for sr in sec_rot_stats
    ])
    st.markdown(
        f'<div class="lab-thin-ribbon">'
        f'<span class="lab-ribbon-chip" style="border-color:rgba(168,85,247,0.45);color:#e9d5ff;font-weight:800;">🧭 セクター資金流</span>'
        f'{sec_ribbon}</div>',
        unsafe_allow_html=True
    )
    with st.expander("🧭 10セクター資金ローテーション・詳細指標", expanded=False):
        for sr in sec_rot_stats:
            st.markdown(f'<div style="font-size:11px;color:#cbd5e1;padding:3px 0;border-bottom:1px solid rgba(148,163,184,0.12);"><b>{html.escape(sr["genre"])}</b>（{sr["count"]}銘柄）: 30mRS <b>{sr["avg_rs30"]:+.2f}%</b> ｜ RVOL <b>{sr["avg_rvol"]}x</b> ｜ CLV <b>{sr["avg_ofi"]:+.2f}</b> ｜ FlowScore <b>{sr["flow_score"]:+.1f}</b></div>', unsafe_allow_html=True)

def cut_stocks(slist, pct): return slist[:max(3, int(round(len(slist) * (pct / 100.0))))] if slist else []

def _top5_eligibility_key(item: dict) -> tuple:
    ft_d = item.get("forward_test", {})
    t_days = int(ft_d.get("total_days", 0))
    pf_v = float(ft_d.get("profit_factor", 0.0))
    eligible = 1 if (int(item.get("exec_score", 0)) >= 4 and (t_days < 3 or pf_v >= 1.0)) else 0
    exp_val = float(item.get("fusion_expect_pct", item.get("expect_pct", 0.0)))
    return (eligible, exp_val)

def _is_large_non_spec_stock(x: dict) -> bool:
    return (
        x.get("genre") != "小型急騰・仕手・モメンタム"
        and "Tier3" not in str(x.get("combat_tier", ""))
        and x.get("full_code") not in SMALL_MOMENTUM_SPEC_CODES
    )

def _apply_cross_tab_filters(items: list, mkt_filter: str, excl_small: bool, grade_ab_only: bool, excl_earnings: bool) -> list:
    out = []
    for x in (items or []):
        fc = str(x.get("full_code", ""))
        if mkt_filter in ("🇯🇵 日本株のみ", "🇯🇵 日本株") and ".T" not in fc:
            continue
        if mkt_filter in ("🇺🇸 米国株のみ", "🇺🇸 米国株") and ".T" in fc:
            continue
        if excl_small and not _is_large_non_spec_stock(x):
            continue
        if grade_ab_only and int(x.get("exec_score", 0)) < 4:
            continue
        if excl_earnings:
            ed = x.get("earnings_days_left")
            if ed is not None and int(ed) <= 3:
                continue
        out.append(x)
    return out

def _render_ranking_debug_expander(items: list, tab_mode: str):
    if not items:
        return
    diag_rows = []
    for x in items:
        ft = x.get("forward_test") or {}
        t_days = int(ft.get("total_days", 0))
        nt_days = int(ft.get("notrade_count", 0))
        wr_v = float(ft.get("actual_win_rate", 0.0))
        pf_v = float(ft.get("profit_factor", 0.0))
        sqn_v = float(ft.get("sqn", 0.0))
        dd_v = float(ft.get("max_dd_pct", 0.0))
        es_v = int(x.get("exec_score", 0))
        ed = x.get("earnings_days_left")

        reasons = []
        if tab_mode == "auto":
            if es_v < 4:
                reasons.append("執行スコア不足(<4)")
            if "Tier3" in str(x.get("combat_tier", "")) or x.get("full_code") in SMALL_MOMENTUM_SPEC_CODES:
                reasons.append("小型/Tier3除外")
            if ed is not None and int(ed) <= 3:
                reasons.append("決算3日以内")
            if bool(x.get("vwap_over_2sigma", False)):
                reasons.append("VWAP+2σ過熱")
            if bool(x.get("limit_up_tight", False)):
                reasons.append("S高接近")
            if t_days < 2:
                reasons.append("約定不足(<2回)")
            if pf_v < 1.2:
                reasons.append("PF不足(<1.2)")
            if sqn_v < 0.8:
                reasons.append("SQN不足(<0.8)")
            if dd_v > 8.0:
                reasons.append("最大DD超過(>8%)")
        elif tab_mode == "elite":
            if t_days < 3:
                reasons.append("約定不足(<3回)")
            if wr_v < 50.0:
                reasons.append("勝率不足(<50%)")
            if pf_v < 1.3:
                reasons.append("PF不足(<1.3)")
        elif tab_mode == "ddsync":
            if not bool(x.get("has_dd_intel", False)):
                reasons.append("DD未実行")
            if x.get("dd_sync_ok") is not True:
                reasons.append("LAB×DD方向乖離")
        elif tab_mode == "short":
            if str((x.get("strat") or {}).get("side", "LONG")).upper() != "SHORT":
                reasons.append("LONG判定(空売り対象外)")
            if es_v < 4:
                reasons.append("執行スコア不足(<4)")
        elif tab_mode == "lvn":
            d2y_x = x.get("daily_2y") or {}
            if not bool(d2y_x.get("is_lvn_breakout", False)):
                reasons.append("LVN非該当")
            if float(d2y_x.get("hvn_wall_price", 0.0)) != 0.0:
                reasons.append("直上HVN壁あり")
            if float(x.get("intraday_rs_30m", 0.0)) <= 0.0:
                reasons.append("30mRSマイナス")

        is_pass = (len(reasons) == 0)
        exp_val = float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0)))
        diag_rows.append({
            "is_pass": is_pass,
            "reason_cnt": len(reasons),
            "exp_val": exp_val,
            "label": f"{x.get('name', '')} [{x.get('code', '')}]",
            "es_v": es_v,
            "td_nt": f"{t_days}/{nt_days}",
            "wr_s": f"{wr_v:.1f}%",
            "pf_s": f"{pf_v:.2f}" if pf_v < 99.0 else "∞",
            "sqn_s": f"{sqn_v:.2f}",
            "dd_s": f"{dd_v:.1f}%",
            "verdict_html": "<span style='color:#10b981;font-weight:800;'>✅ 厳格合格</span>" if is_pass else f"<span style='color:#fca5a5;'>{html.escape(' / '.join(reasons))}</span>"
        })

    diag_rows.sort(key=lambda r_d: (0 if r_d["is_pass"] else 1, r_d["reason_cnt"], -r_d["exp_val"]))
    trs_html = "".join([
        f"<tr><td><b>{html.escape(d_r['label'])}</b></td>"
        f"<td style='font-family:monospace;'>{d_r['es_v']}</td>"
        f"<td style='font-family:monospace;'>{html.escape(d_r['td_nt'])}</td>"
        f"<td style='font-family:monospace;'>{html.escape(d_r['wr_s'])}</td>"
        f"<td style='font-family:monospace;'>{html.escape(d_r['pf_s'])}</td>"
        f"<td style='font-family:monospace;'>{html.escape(d_r['sqn_s'])}</td>"
        f"<td style='font-family:monospace;'>{html.escape(d_r['dd_s'])}</td>"
        f"<td>{d_r['verdict_html']}</td></tr>"
        for d_r in diag_rows[:30]
    ])
    with st.expander("🔍 抽出条件デバッグ診断（各銘柄の通過・除外理由を確認）", expanded=False):
        st.markdown(
            f'<div class="admin-table-container" style="margin-top:4px;"><table class="admin-table">'
            f'<thead><tr><th>銘柄</th><th>執行スコア</th><th>約定/見送</th><th>勝率</th><th>PF</th><th>SQN</th><th>最大DD</th><th>判定 / 除外理由</th></tr></thead>'
            f'<tbody>{trs_html}</tbody></table></div>',
            unsafe_allow_html=True
        )

def _render_strict_tab_with_fallback(
    primary_items: list,
    runner_up_items: list,
    kp: str,
    shared_intel_snapshot: dict,
    news_by_code_snapshot: dict,
    banner_html: str = ""
):
    if banner_html:
        st.markdown(banner_html, unsafe_allow_html=True)
    if primary_items:
        for i, r in enumerate(primary_items[:5], 1):
            render_card(r, rank=i, kp=kp, shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
        return
    st.warning("現在、厳格条件をすべて満たす該当銘柄はありません（無理なエントリーは見送り推奨）。")
    if runner_up_items:
        st.markdown("##### ⚠️ 次点候補（一部条件未達・様子見参考）")
        for i, r in enumerate(runner_up_items[:3], 1):
            render_card(r, rank=i, kp=f"{kp}_sub", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    else:
        st.caption("※現在、次点候補に該当する銘柄もありません。")

def _render_category_hub_impl(all_res: list, g_res: dict, survival_cut_pct: int, investment_style: str, shared_intel_snapshot: dict, news_by_code_snapshot: dict, cu: str):
    if st.session_state.get("focused_stock_item") or st.session_state.get("custom_search_code") or st.session_state.get("navigation_page") != "TOP":
        _app_rerun()
        return

    parent_groups = ["🏆 ランキング", "📡 市況・IPO", "📂 セクター別", "📋 運用管理"]
    group_children = {
        "🏆 ランキング": [
            "🏆 総合TOP5",
            "🤖 自動売買推奨TOP5",
            "🏛️ 大型限定TOP5",
            "🔥 LAB×DD同期TOP5",
            "📉 空売り厳選TOP5",
            "🚀 青天井LVN TOP5",
            "📈 検証エリートTOP5",
            "⚛️ ボラティリティ突破TOP10",
            "🏛️ 5分足需給ミクロTOP10",
            "🏦 BVC-VPIN・CLV資金フロー",
            "🔥 出来高サージ＆市場注目度",
        ],
        "📡 市況・IPO": [
            "🚨 重大ニュース＆連動株",
            "🎟️ 直近IPO・グロース実測分析",
        ],
        "📂 セクター別": [f"📂 {g}" for g in DYNAMIC_GENRES],
        "📋 運用管理": [
            "📋 監視シート",
            "📓 トレード日誌＆AI監査",
        ],
    }

    st.markdown(f'<div class="compact-bar-label"><span>📂 QUANTITATIVE STRATEGY ({investment_style.split(" ")[1]})</span></div>', unsafe_allow_html=True)

    cur_cat = st.session_state.get("active_category", "🏆 総合TOP5")
    inferred_parent = next((pg for pg, ch_list in group_children.items() if cur_cat in ch_list), "🏆 ランキング")
    if st.session_state.get("active_parent_group") not in parent_groups:
        st.session_state["active_parent_group"] = inferred_parent
    elif cur_cat not in group_children.get(st.session_state["active_parent_group"], []):
        st.session_state["active_parent_group"] = inferred_parent

    def _on_parent_change():
        nw_pg = st.session_state.get("active_parent_selector")
        if nw_pg and nw_pg in group_children:
            st.session_state["active_parent_group"] = nw_pg
            ch_opts = group_children[nw_pg]
            if st.session_state.get("active_category") not in ch_opts:
                old_c = st.session_state.get("last_cat")
                if old_c:
                    st.session_state["nav_history"].append(old_c)
                st.session_state["active_category"] = ch_opts[0]
                st.session_state["last_cat"] = ch_opts[0]

    pg_idx = parent_groups.index(st.session_state["active_parent_group"])
    if hasattr(st, "pills"):
        st.pills("親グループ", parent_groups, default=parent_groups[pg_idx], selection_mode="single", label_visibility="collapsed", key="active_parent_selector", on_change=_on_parent_change)
    else:
        st.radio("親グループ", parent_groups, index=pg_idx, horizontal=True, label_visibility="collapsed", key="active_parent_selector", on_change=_on_parent_change)

    active_pg = st.session_state["active_parent_group"]
    cats = group_children[active_pg]
    if st.session_state.get("active_category") not in cats:
        st.session_state["active_category"] = cats[0]
        st.session_state["last_cat"] = cats[0]

    def _on_cat_change():
        nw = st.session_state.get("active_category_selector")
        if nw and nw != st.session_state.get("last_cat"):
            st.session_state["nav_history"].append(st.session_state["last_cat"])
            st.session_state["last_cat"] = st.session_state["active_category"] = nw

    cat_idx = cats.index(st.session_state["active_category"])
    if hasattr(st, "pills"):
        st.pills("カテゴリ", cats, default=cats[cat_idx], selection_mode="single", label_visibility="collapsed", key="active_category_selector", on_change=_on_cat_change)
    else:
        st.radio("カテゴリ", cats, index=cat_idx, horizontal=True, label_visibility="collapsed", key="active_category_selector", on_change=_on_cat_change)

    sel_cat = st.session_state.get("active_category")

    mkt_filter = st.session_state.get("cross_mkt_filter", "🌐 全て")
    excl_small = bool(st.session_state.get("cross_excl_small", False))
    grade_ab_only = bool(st.session_state.get("cross_grade_ab", False))
    excl_earnings = bool(st.session_state.get("cross_excl_earn", False))

    if active_pg in ("🏆 ランキング", "📂 セクター別"):
        mkt_opts = ["🌐 全て", "🇯🇵 日本株", "🇺🇸 米国株"]
        cond_opts = ["🚫 小型除外", "🟢 Grade-A/B", "🚫 決算3日除外"]
        default_conds = []
        if excl_small:
            default_conds.append("🚫 小型除外")
        if grade_ab_only:
            default_conds.append("🟢 Grade-A/B")
        if excl_earnings:
            default_conds.append("🚫 決算3日除外")

        if hasattr(st, "pills"):
            cur_mkt_idx = mkt_opts.index(mkt_filter) if mkt_filter in mkt_opts else 0
            sel_mkt = st.pills("市場フィルタ", mkt_opts, default=mkt_opts[cur_mkt_idx], selection_mode="single", label_visibility="collapsed", key="cross_mkt_pills")
            mkt_filter = sel_mkt if sel_mkt in mkt_opts else "🌐 全て"
            st.session_state["cross_mkt_filter"] = mkt_filter

            sel_conds = st.pills("条件フィルタ", cond_opts, default=default_conds, selection_mode="multi", label_visibility="collapsed", key="cross_cond_pills") or []
            excl_small = ("🚫 小型除外" in sel_conds)
            grade_ab_only = ("🟢 Grade-A/B" in sel_conds)
            excl_earnings = ("🚫 決算3日除外" in sel_conds)
            st.session_state["cross_excl_small"] = excl_small
            st.session_state["cross_grade_ab"] = grade_ab_only
            st.session_state["cross_excl_earn"] = excl_earnings
        else:
            cur_mkt_idx = mkt_opts.index(mkt_filter) if mkt_filter in mkt_opts else 0
            mkt_filter = st.radio("市場フィルタ", mkt_opts, index=cur_mkt_idx, horizontal=True, label_visibility="collapsed", key="cross_mkt_radio")
            st.session_state["cross_mkt_filter"] = mkt_filter
            sel_conds = st.multiselect("条件フィルタ", cond_opts, default=default_conds, placeholder="条件絞り込み（小型除外・Grade-A/B・決算3日除外）", label_visibility="collapsed", key="cross_cond_ms")
            excl_small = ("🚫 小型除外" in sel_conds)
            grade_ab_only = ("🟢 Grade-A/B" in sel_conds)
            excl_earnings = ("🚫 決算3日除外" in sel_conds)
            st.session_state["cross_excl_small"] = excl_small
            st.session_state["cross_grade_ab"] = grade_ab_only
            st.session_state["cross_excl_earn"] = excl_earnings

        is_any_filter_on = (mkt_filter != "🌐 全て") or excl_small or grade_ab_only or excl_earnings
        filtered_all_res = _apply_cross_tab_filters(all_res, mkt_filter, excl_small, grade_ab_only, excl_earnings)
        if is_any_filter_on:
            st.markdown(f'<div class="cross-filter-count">🔎 フィルタ適用中: {len(filtered_all_res)} / {len(all_res)}銘柄</div>', unsafe_allow_html=True)
    else:
        filtered_all_res = list(all_res)

    surv = cut_stocks(sorted(filtered_all_res, key=_top5_eligibility_key, reverse=True), survival_cut_pct)

    if sel_cat == "🏆 総合TOP5":
        top5_sorted = sorted(surv, key=_top5_eligibility_key, reverse=True)[:5]
        for i, r in enumerate(top5_sorted, 1): render_card(r, rank=i, kp="top5", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    elif sel_cat == "🤖 自動売買推奨TOP5":
        def _auto_trade_sort_key(x: dict) -> tuple:
            ft = x.get("forward_test") or {}
            sync_flag = 1 if x.get("dd_sync_ok") is True else 0
            n_tr = int(ft.get("total_days", 0))
            sqn_shrink = min(1.0, n_tr / 8.0) if n_tr < 5 else 1.0
            score_val = (
                float(ft.get("sqn", 0.0)) * 12.0 * sqn_shrink
                + min(float(ft.get("profit_factor", 0.0)), 5.0) * 8.0
                + float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0))) * 0.5
            )
            return (sync_flag, score_val)

        auto_strict = []
        for x in filtered_all_res:
            ft = x.get("forward_test") or {}
            ed = x.get("earnings_days_left")
            if (
                int(x.get("exec_score", 0)) >= 4
                and "Tier3" not in str(x.get("combat_tier", ""))
                and x.get("full_code") not in SMALL_MOMENTUM_SPEC_CODES
                and (ed is None or int(ed) > 3)
                and not bool(x.get("vwap_over_2sigma", False))
                and not bool(x.get("limit_up_tight", False))
                and int(ft.get("total_days", 0)) >= 2
                and float(ft.get("profit_factor", 0.0)) >= 1.2
                and float(ft.get("sqn", 0.0)) >= 0.8
                and float(ft.get("max_dd_pct", 99.0)) <= 8.0
            ):
                auto_strict.append(x)
        auto_strict.sort(key=_auto_trade_sort_key, reverse=True)

        auto_runner_up = []
        if not auto_strict:
            for x in filtered_all_res:
                ft = x.get("forward_test") or {}
                if (
                    int(x.get("exec_score", 0)) >= 3
                    and "Tier3" not in str(x.get("combat_tier", ""))
                    and x.get("full_code") not in SMALL_MOMENTUM_SPEC_CODES
                    and int(ft.get("total_days", 0)) >= 1
                    and float(ft.get("profit_factor", 0.0)) >= 1.0
                ):
                    auto_runner_up.append(x)
            auto_runner_up.sort(key=_auto_trade_sort_key, reverse=True)

        banner = '<div class="tab-guide-banner">🤖 <b>機械執行向け安全フィルタ適用中</b>（Grade-A/B・Tier3除外・決算3日以内除外・過熱除外・約定≥2回 / PF≥1.2 / SQN≥0.8 / 最大DD≤8%）</div>'
        _render_strict_tab_with_fallback(auto_strict, auto_runner_up, "autotop5", shared_intel_snapshot, news_by_code_snapshot, banner_html=banner)
        _render_ranking_debug_expander(filtered_all_res, "auto")
    elif sel_cat == "🏛️ 大型限定TOP5":
        large_strict = [x for x in filtered_all_res if _is_large_non_spec_stock(x)]
        large_strict.sort(key=_top5_eligibility_key, reverse=True)
        large_runner_up = sorted(filtered_all_res, key=_top5_eligibility_key, reverse=True) if not large_strict else []
        _render_strict_tab_with_fallback(large_strict, large_runner_up, "largetop5", shared_intel_snapshot, news_by_code_snapshot)
    elif sel_cat == "🔥 LAB×DD同期TOP5":
        dd_sync_strict = [
            x for x in filtered_all_res
            if bool(x.get("has_dd_intel", False)) and x.get("dd_sync_ok") is True
        ]
        dd_sync_strict.sort(key=lambda x: float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0))), reverse=True)
        dd_sync_runner_up = []
        if not dd_sync_strict:
            dd_sync_runner_up = [x for x in filtered_all_res if bool(x.get("has_dd_intel", False))]
            dd_sync_runner_up.sort(key=lambda x: float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0))), reverse=True)
        _render_strict_tab_with_fallback(dd_sync_strict, dd_sync_runner_up, "ddsynctop5", shared_intel_snapshot, news_by_code_snapshot)
        _render_ranking_debug_expander(filtered_all_res, "ddsync")
    elif sel_cat == "📉 空売り厳選TOP5":
        short_strict = [
            x for x in filtered_all_res
            if str((x.get("strat") or {}).get("side", "LONG")).upper() == "SHORT"
            and int(x.get("exec_score", 0)) >= 4
        ]
        short_strict.sort(key=lambda x: float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0))), reverse=True)
        short_runner_up = []
        if not short_strict:
            short_runner_up = [
                x for x in filtered_all_res
                if str((x.get("strat") or {}).get("side", "LONG")).upper() == "SHORT"
            ]
            short_runner_up.sort(key=lambda x: float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0))), reverse=True)
        _render_strict_tab_with_fallback(short_strict, short_runner_up, "shorttop5", shared_intel_snapshot, news_by_code_snapshot)
        _render_ranking_debug_expander(filtered_all_res, "short")
    elif sel_cat == "🚀 青天井LVN TOP5":
        lvn_strict = [
            x for x in filtered_all_res
            if bool((x.get("daily_2y") or {}).get("is_lvn_breakout", False))
            and float((x.get("daily_2y") or {}).get("hvn_wall_price", 0.0)) == 0.0
            and float(x.get("intraday_rs_30m", 0.0)) > 0.0
        ]
        lvn_strict.sort(key=lambda x: (int(x.get("exec_score", 0)) >= 4, float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0)))), reverse=True)
        lvn_runner_up = []
        if not lvn_strict:
            lvn_runner_up = [
                x for x in filtered_all_res
                if bool((x.get("daily_2y") or {}).get("is_lvn_breakout", False))
                or float((x.get("daily_2y") or {}).get("pos_52w_pct", 0.0)) >= 92.0
            ]
            lvn_runner_up.sort(key=lambda x: (int(x.get("exec_score", 0)) >= 4, float(x.get("fusion_expect_pct", x.get("expect_pct", 0.0)))), reverse=True)
        _render_strict_tab_with_fallback(lvn_strict, lvn_runner_up, "lvntop5", shared_intel_snapshot, news_by_code_snapshot)
        _render_ranking_debug_expander(filtered_all_res, "lvn")
    elif sel_cat == "📈 検証エリートTOP5":
        elite_strict = []
        for x in filtered_all_res:
            ft = x.get("forward_test") or {}
            if (
                int(ft.get("total_days", 0)) >= 3
                and float(ft.get("actual_win_rate", 0.0)) >= 50.0
                and float(ft.get("profit_factor", 0.0)) >= 1.3
            ):
                elite_strict.append(x)
        elite_strict.sort(key=lambda x: (float((x.get("forward_test") or {}).get("sqn", 0.0)), float((x.get("forward_test") or {}).get("profit_factor", 0.0))), reverse=True)
        elite_runner_up = []
        if not elite_strict:
            for x in filtered_all_res:
                ft = x.get("forward_test") or {}
                if int(ft.get("total_days", 0)) >= 1 and float(ft.get("profit_factor", 0.0)) >= 1.0:
                    elite_runner_up.append(x)
            elite_runner_up.sort(key=lambda x: (float((x.get("forward_test") or {}).get("sqn", 0.0)), float((x.get("forward_test") or {}).get("profit_factor", 0.0))), reverse=True)
        _render_strict_tab_with_fallback(elite_strict, elite_runner_up, "elitetop5", shared_intel_snapshot, news_by_code_snapshot)
        _render_ranking_debug_expander(filtered_all_res, "elite")
    elif sel_cat == "⚛️ ボラティリティ突破TOP10":
        for i, r in enumerate(sorted(surv, key=lambda x: x["q_score"], reverse=True)[:10], 1): render_card(r, rank=i, kp="qtop", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    elif sel_cat == "🏛️ 5分足需給ミクロTOP10":
        for i, r in enumerate(sorted(surv, key=lambda x: x["ms_score"], reverse=True)[:10], 1): render_card(r, rank=i, kp="mstop", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    elif sel_cat == "🚨 重大ニュース＆連動株":
        render_news_category_list()
    elif sel_cat == "🎟️ 直近IPO・グロース実測分析":
        st.markdown('<div class="glass-header"><div style="font-size:16px;font-weight:800;color:#f8fafc;">🎟️ 2階建てIPO・グロース市場 マルチソース実測サバイバルターミナル</div><div style="font-size:11px;color:#94a3b8;margin-top:3px;">① 未上場・新規承認IPO監視候補 ＋ ② 既上場IPO・グロース実測サバイバルTOP10（取引所一次情報・実約定データ・金融ポータル・日英報道4系統クロス検証自動振り分け）</div><div style="margin-top:8px;"><a href="https://www.jpx.co.jp/listing/stocks/new/index.html" target="_blank" rel="noopener noreferrer" class="ipo-link-btn" style="border-color:#38bdf8;color:#7dd3fc;">🏛️ 日本取引所グループ(JPX) 新規上場会社情報</a><a href="https://www.sec.gov/edgar/searchedgar/companysearch" target="_blank" rel="noopener noreferrer" class="ipo-link-btn" style="border-color:#a855f7;color:#e9d5ff;">🇺🇸 SEC EDGAR (S-1 / 424B4検索)</a></div></div>', unsafe_allow_html=True)
        with st.spinner("📡 取引所一次情報(JPX/SEC)・実市場データ・金融ポータル・日英報道の4系統クロス検証を実行中..."): ipo_bundle = fetch_real_ipo_growth_analysis()

        promoted_cnt = int(ipo_bundle.get("promoted_count", 0)) if isinstance(ipo_bundle, dict) else 0
        if promoted_cnt > 0:
            st.info(f"⚡ マルチソース実態検証により、監視候補のうち **{promoted_cnt}銘柄** の市場上場・実約定データを確認したため、自動的に「② 既上場IPO・グロース実測サバイバル」へ昇格移動しました。")

        st.markdown("### ① 上場予定・新規承認IPO 監視候補一覧（未上場確認済）")
        st.caption("※上場予定候補の事業内容・ユーザー数・主幹事観測等は静的参考メモであり自動更新されません。最新の申請・上場状況は必ずJPX/SEC公式リンクでご確認ください。")
        upcoming_ipos = ipo_bundle.get("upcoming_ipos", []) if isinstance(ipo_bundle, dict) else []
        if not upcoming_ipos:
            st.info("現在、未上場の監視候補はすべて上場済へ昇格したか、新規承認待機中です。")
        for idx_u, u_ipo in enumerate(upcoming_ipos, 1):
            c_raw_u = str(u_ipo.get("code", "未定")).strip()
            code_badge_u = f"証券コード: {c_raw_u}" if c_raw_u != "未定" else "コード未定（未上場・承認待ち）"
            ld_disp = str(u_ipo.get("listing_date_disp", "マルチソース上場検証中"))
            v_badge_u = str(u_ipo.get("verify_badge_text", "🔍 複数ソース検証済"))
            v_cnt_u = u_ipo.get("verify_sources_count")
            v_bg_u = "rgba(239,68,68,0.22)" if v_cnt_u == 0 else "rgba(56,189,248,0.12)"
            v_bd_u = "rgba(239,68,68,0.55)" if v_cnt_u == 0 else "rgba(56,189,248,0.35)"
            v_tx_u = "#fca5a5" if v_cnt_u == 0 else "#7dd3fc"
            if v_cnt_u == 0:
                v_badge_u = f"⚠️ 検証失敗: 0/4（ソース応答なし）"
            st.markdown(
                f'<div class="rank-card" style="border-left-color:#a855f7;background:linear-gradient(180deg,#160d2b 0%,#090d16 100%)!important;">'
                f'<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:6px;max-width:100%;overflow:hidden;">'
                f'<span class="ipo-status-pill" style="background:rgba(16,185,129,0.24);border:1px solid #10b981;color:#6ee7b7;font-weight:900;font-family:\'JetBrains Mono\',monospace;">📅 {html.escape(ld_disp)}</span>'
                f'<span class="pill-badge" style="background:#a855f7;color:#fff;font-weight:800;">{html.escape(str(u_ipo.get("stage_label", "上場注目企業")))}</span>'
                f'<span class="quantum-badge">報道熱量 {int(u_ipo.get("heat_score", 0))}点</span>'
                f'</div>'
                f'<div style="background:{v_bg_u};border:1px solid {v_bd_u};border-radius:5px;padding:4px 8px;margin-bottom:6px;font-size:10.5px;color:{v_tx_u};font-family:\'JetBrains Mono\',monospace;">{html.escape(v_badge_u)}</div>'
                f'<div style="font-size:17.5px;font-weight:800;color:#f8fafc;">🏷️ {html.escape(str(u_ipo.get("name", "")))} <span style="font-size:12px;color:#38bdf8;font-family:\'JetBrains Mono\',monospace;">[{html.escape(code_badge_u)}]</span></div>'
                f'<div style="font-size:11.5px;color:#cbd5e1;margin-top:4px;">🏛️ <b>上場市場:</b> {html.escape(str(u_ipo.get("market", "-")))} ｜ 🏦 <b>主幹事証券:</b> {html.escape(str(u_ipo.get("lead_underwriter", "-")))}</div>'
                f'<div class="winrate-bar" style="margin-top:8px;text-align:left;padding:8px 10px;">'
                f'<div><div style="font-size:9.5px;color:#fde047;">💰 想定価格 / 公開価格（仮条件）</div><div style="font-size:11.5px;font-weight:800;color:#f8fafc;">{html.escape(str(u_ipo.get("offer_info", "未公表 / 観測中")))}</div></div>'
                f'<div><div style="font-size:9.5px;color:#38bdf8;">🗓️ ブックビルディング(BB) / 登録書類</div><div style="font-size:11.5px;font-weight:800;color:#e0f2fe;">{html.escape(str(u_ipo.get("bb_info", "スケジュール確認中")))}</div></div>'
                f'<div><div style="font-size:9.5px;color:#c084fc;">📦 吸収金額規模・需給タイプ</div><div style="font-size:11.5px;font-weight:800;color:#f3e8ff;">{html.escape(str(u_ipo.get("absorption_scale", "-")))}</div></div>'
                f'</div>'
                f'<div style="background:rgba(15,23,42,0.88);border:1px solid rgba(56,189,248,0.28);border-radius:7px;padding:8px 10px;margin-top:7px;font-size:11.5px;line-height:1.65;color:#e2e8f0;">'
                f'<b>🎯 事業内容・強み・注目ポイント（{html.escape(str(u_ipo.get("theme", "")))}）:</b><br>{html.escape(str(u_ipo.get("business_desc", "")))}'
                f'</div>'
                f'<div style="background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.38);border-radius:7px;padding:8px 10px;margin-top:6px;font-size:11.5px;line-height:1.65;color:#d1fae5;">'
                f'<b>📊 初値・セカンダリー需給の見立て（クオンツ視点）:</b><br>{html.escape(str(u_ipo.get("supply_outlook", "")))}'
                f'</div>'
                f'<div style="background:rgba(2,6,23,0.75);border:1px solid rgba(168,85,247,0.3);border-radius:6px;padding:6px 10px;margin-top:6px;font-size:11.5px;color:#e9d5ff;">📰 <b>最新関連ニュース見出し:</b> {html.escape(str(u_ipo.get("latest_headline", "")))}</div>'
                f'<div style="margin-top:8px;">'
                f'<a href="{html.escape(str(u_ipo.get("jpx_ipo_url", "https://www.jpx.co.jp/listing/stocks/new/index.html")))}" target="_blank" rel="noopener noreferrer" class="ipo-link-btn" style="border-color:#10b981;color:#6ee7b7;">🏛️ JPX/SEC公式</a>'
                f'<a href="{html.escape(str(u_ipo.get("yahoo_url", "https://finance.yahoo.co.jp/stocks/ipo")))}" target="_blank" rel="noopener noreferrer" class="ipo-link-btn" style="border-color:#38bdf8;color:#7dd3fc;">💹 Yahoo!ファイナンスIPO</a>'
                f'<a href="{html.escape(str(u_ipo.get("kabutan_url", "https://kabutan.jp/")))}" target="_blank" rel="noopener noreferrer" class="ipo-link-btn">📊 株探/EDGARリンク</a>'
                f'</div></div>',
                unsafe_allow_html=True
            )
            if re.match(r"^[1-9][0-9]{2}[0-9A-Z]$", c_raw_u):
                st.button(f"🔵 {u_ipo['name']} ({c_raw_u}) の3階層MTF＆売買戦略を診断する", key=f"up_ipo_diag_{idx_u}_{c_raw_u}", use_container_width=True, on_click=_cb_open_ipo_diag, args=(f"{c_raw_u}.T",))

        st.markdown("### ② 既上場IPO・グロース実測サバイバルTOP10（上場確認済・日米統合）")
        survivors_ipo = ipo_bundle.get("survivors", []) if isinstance(ipo_bundle, dict) else []
        if not survivors_ipo:
            st.info("📡 現在既上場IPO銘柄の相場データを再取得中です。数秒後に再度お試しください。")
        for ipo in survivors_ipo:
            chg_val_i = ipo.get("chg_pct")
            chg_col = "#94a3b8" if chg_val_i is None else ("#10b981" if float(chg_val_i) >= 0 else "#ef4444")
            chg_disp_i = "N/A" if chg_val_i is None else f"{float(chg_val_i):+.2f}%"
            score_val_i = ipo.get("score")
            score_disp_i = "スコア N/A（採点不可）" if score_val_i is None else f"スコア {int(score_val_i)}点"
            age_lbl_i = str(ipo.get("listing_age_label") or "")
            age_badge_i = f'<span class="pill-badge" style="background:rgba(148,163,184,0.2);border-color:#94a3b8;color:#e2e8f0;">{html.escape(age_lbl_i)}</span>' if age_lbl_i else ""
            lockup_badge = f'<span class="pill-badge" style="background:rgba(245,158,11,0.25);border-color:#f59e0b;color:#fde047;font-weight:900;">{html.escape(ipo.get("lockup_note", ""))}</span>' if ipo.get("lockup_alert") else ""
            meta_note_html = f'<div style="font-size:10px;color:#6ee7b7;margin-top:3px;">{html.escape(ipo.get("ipo_meta_note", ""))}</div>' if ipo.get("ipo_meta_note") else ""
            v_badge_s = str(ipo.get("verify_badge_text", "🔍 複数ソース検証済"))
            t_unit = str(ipo.get("turnover_unit", "百万円"))
            is_jp_s = str(ipo.get("full_code", "")).endswith(".T")
            btn_lbl_1 = "📊 株探詳細" if is_jp_s else "🏛️ SEC EDGAR"
            btn_lbl_3 = "🏛️ JPX新規上場情報" if is_jp_s else "🇺🇸 SEC提出書類検索"
            ld_s_txt = f"{str(ipo.get('listing_date') or '実測特定済')} ({int(ipo.get('days_since_listing', 0)):,}日)"
            st.markdown(
                f'<div class="rank-card" style="border-left-color:#f59e0b;">'
                f'<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:6px;max-width:100%;overflow:hidden;">'
                f'<span class="ipo-status-pill" style="background:rgba(16,185,129,0.24);border:1px solid #10b981;color:#6ee7b7;font-weight:900;font-family:\'JetBrains Mono\',monospace;">📅 {html.escape(ld_s_txt)}</span>'
                f'{age_badge_i}{lockup_badge}'
                f'</div>'
                f'<div style="background:rgba(16,185,129,0.10);border:1px solid rgba(16,185,129,0.32);border-radius:5px;padding:4px 8px;margin-bottom:6px;font-size:10.5px;color:#6ee7b7;font-family:\'JetBrains Mono\',monospace;">{html.escape(v_badge_s)}</div>'
                f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;flex-wrap:wrap;gap:4px;">'
                f'<div><span class="pill-badge" style="background:#f59e0b;color:#0f172a;font-weight:900;">🏆 生存 第{ipo["rank"]}位</span><span class="pill-badge" style="background:rgba(250,204,21,0.2);color:#fde047;border-color:#facc15;">{html.escape(score_disp_i)}</span></div>'
                f'<div style="font-size:11px;color:#38bdf8;font-weight:700;">{html.escape(ipo["tier"])}</div>'
                f'</div>'
                f'<div><span style="font-size:18px;font-weight:800;color:#f8fafc;">{html.escape(ipo["name"])}</span> <span style="font-size:12px;color:#94a3b8;">({html.escape(str(ipo["code"]))} / {html.escape(ipo["market"])})</span></div>'
                f'<div style="font-size:11px;color:#cbd5e1;margin-top:3px;">🎯 {html.escape(ipo["theme"])} ｜ 🏦 主幹事: {html.escape(str(ipo.get("lead_underwriter", "-")))} ｜ 📦 吸収規模: {html.escape(str(ipo.get("absorption_scale", "-")))}</div>'
                f'<div class="winrate-bar" style="margin-top:8px;">'
                f'<div><div style="font-size:9.5px;color:#94a3b8;">🏷️ 公開価格</div><div style="font-size:12px;font-weight:800;color:#e2e8f0;">{html.escape(str(ipo.get("offer_price_str", "-")))}</div></div>'
                f'<div><div style="font-size:9.5px;color:#fde047;">🚀 初値 (公募比)</div><div style="font-size:12px;font-weight:800;color:#fde047;">{html.escape(str(ipo.get("initial_price_str", "-")))}</div></div>'
                f'<div><div style="font-size:9.5px;color:#38bdf8;">💰 現在値 (前日比 / 初値比)</div><div style="font-size:12px;font-weight:800;">{html.escape(str(ipo["price"]))} (<span style="color:{chg_col};">{chg_disp_i}</span> / 初値比 <b style="color:#6ee7b7;">{html.escape(str(ipo.get("curr_vs_init_str", "-")))}</b>)</div></div>'
                f'</div>'
                f'<div class="trade-plan-box" style="margin-top:6px;">'
                f'<div><div style="font-size:9.5px;color:#94a3b8;">📊 当日RVOL</div><div style="font-size:12px;font-weight:800;color:#fde047;">{ipo["rvol"]}倍</div></div>'
                f'<div><div style="font-size:9.5px;color:#94a3b8;">📏 1ヶ月高安レンジ (高値乖離)</div><div style="font-size:11.5px;font-weight:700;">{html.escape(ipo["period_range"])} ({ipo["from_high_pct"]}%)</div></div>'
                f'<div><div style="font-size:9.5px;color:#94a3b8;">💴 直近売買代金 / 年率Vol</div><div style="font-size:11.5px;font-weight:700;">{ipo["turnover_m_yen"]:,.1f}{html.escape(t_unit)} / {ipo["ann_vol"]}%</div></div>'
                f'</div>{meta_note_html}'
                f'<div style="background:rgba(2,6,23,0.75);border:1px solid rgba(245,158,11,0.28);border-radius:6px;padding:6px 10px;margin-top:6px;font-size:11.5px;color:#fef3c7;">📰 <b>最新ヘッドライン:</b> {html.escape(ipo["latest_headline"])}</div>'
                f'<div style="margin-top:8px;"><a href="{html.escape(ipo["kabutan_url"])}" target="_blank" rel="noopener noreferrer" class="ipo-link-btn">{btn_lbl_1}</a><a href="{html.escape(ipo["yahoo_url"])}" target="_blank" rel="noopener noreferrer" class="ipo-link-btn" style="border-color:#38bdf8;color:#7dd3fc;">💹 Yahoo!ファイナンス</a><a href="{html.escape(ipo["jpx_ipo_url"])}" target="_blank" rel="noopener noreferrer" class="ipo-link-btn" style="border-color:#10b981;color:#6ee7b7;">{btn_lbl_3}</a></div>'
                f'</div>',
                unsafe_allow_html=True
            )
            st.button(f"🔵 {ipo['name']} ({ipo['code']}) の実戦検証と売買戦略詳細を見る", key=f"ipo_diag_{ipo['code']}", use_container_width=True, on_click=_cb_open_ipo_diag, args=(ipo["full_code"],))
    elif sel_cat == "🏦 BVC-VPIN・CLV資金フロー":
        for i, r in enumerate(sorted(surv, key=lambda x: x["inst_score"], reverse=True)[:10], 1): render_card(r, rank=i, kp="inst", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    elif sel_cat == "🔥 出来高サージ＆市場注目度":
        for i, r in enumerate(sorted(surv, key=lambda x: x["surge_attention_score"], reverse=True)[:10], 1): render_card(r, rank=i, kp="mom", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    elif sel_cat == "📋 監視シート":
        wl = st.session_state["watchlist"]
        need_wl_style = st.session_state.get("_wl_needs_style_sync")
        if need_wl_style and isinstance(wl, dict) and wl:
            res_by_fc_wl = {it["full_code"]: it for it in all_res}
            to_fetch_wl = []
            updated_wl = dict(wl)
            for w_k, w_v in wl.items():
                fc_w = w_v.get("full_code") or (f"{w_k}.T" if re.match(r"^[0-9]{3}[0-9A-Z]$", str(w_k)) else str(w_k))
                if fc_w in res_by_fc_wl:
                    updated_wl[w_k] = _merge_dd_intel_into_lab_item(res_by_fc_wl[fc_w], intel_map_override=shared_intel_snapshot)
                else:
                    to_fetch_wl.append((w_k, fc_w))
            if to_fetch_wl:
                with ThreadPoolExecutor(max_workers=4) as ex_wl:
                    fut_wl = {ex_wl.submit(fetch_one, fc_w, macro_info, need_wl_style, ("core_vol" in ac_b), ("core_inst" in ac_b), ("core_mom" in ac_b), total_capital, risk_tolerance_pct): w_k for w_k, fc_w in to_fetch_wl}
                    for fw in as_completed(fut_wl):
                        wk_done = fut_wl[fw]
                        try:
                            rw = fw.result()
                            if rw:
                                updated_wl[wk_done] = _merge_dd_intel_into_lab_item(rw, intel_map_override=shared_intel_snapshot)
                        except Exception:
                            pass
            st.session_state["watchlist"] = updated_wl
            wl = updated_wl
            if cu: save_watchlist(cu, updated_wl)
            st.session_state["_wl_needs_style_sync"] = ""
        if len(wl) >= 2:
            pf_diag = analyze_watchlist_portfolio_risk(wl)
            if pf_diag.get("has_alert"):
                if pf_diag.get("is_high_risk"):
                    st.markdown(
                        f'<div class="rank-card" style="border-left-color:#ef4444;background:linear-gradient(180deg,#2a0d16 0%,#090d16 100%)!important;padding:12px 14px;">'
                        f'<div style="font-size:13px;font-weight:900;color:#fca5a5;">🛡️ AEGIS リスク監査官：セクター集中・相関過多リスク警告（監視 {pf_diag["count"]}銘柄）</div>'
                        f'<div style="font-size:11.5px;color:#fecdd3;margin-top:4px;line-height:1.6;">'
                        f'・<b>直近60日平均相関係数:</b> <b style="color:#fde047;">{pf_diag["avg_corr"]:.2f}</b>（閾値 0.70） ｜ '
                        f'<b>最大集中セクター:</b> <b style="color:#fde047;">{html.escape(pf_diag["top_genre"])} ({pf_diag["max_sector_pct"]:.1f}%)</b>（閾値 60%）<br>'
                        f'💡 <b>分散推奨メッセージ:</b> 監視銘柄の値動きが強く連動しており、セクター急落時に同時被弾するリスクが高い状態です。ディフェンシブ大型（電力・銀行・商社）や別テーマ銘柄を組み入れて相関分散を図ってください。'
                        f'</div></div>',
                        unsafe_allow_html=True
                    )
                else:
                    st.markdown(
                        f'<div class="rank-card" style="border-left-color:#10b981;padding:10px 14px;">'
                        f'<div style="font-size:12px;font-weight:800;color:#6ee7b7;">🛡️ AEGIS ポートフォリオ分散診断：良好（監視 {pf_diag["count"]}銘柄）</div>'
                        f'<div style="font-size:11px;color:#d1fae5;margin-top:2px;">直近60日平均相関係数: <b>{pf_diag["avg_corr"]:.2f}</b> ｜ 最大セクター比率: <b>{html.escape(pf_diag["top_genre"])} ({pf_diag["max_sector_pct"]:.1f}%)</b> — 適切なリスク分散が維持されています。</div>'
                        f'</div>',
                        unsafe_allow_html=True
                    )
        def _cb_register_top3_watchlist():
            wl_cur_b = st.session_state["watchlist"]
            for it in surv[:3]:
                wl_cur_b[it["code"]] = _merge_dd_intel_into_lab_item(it, intel_map_override=shared_intel_snapshot)
            if cu:
                save_watchlist(cu, wl_cur_b)
            st.toast("⚡ 総合TOP3を監視シートへ一括登録しました")
        st.button("⚡ 総合TOP3を一括登録", use_container_width=True, on_click=_cb_register_top3_watchlist)
        for wc, wi in list(wl.items()): render_card(wi, kp=f"wl_{wc}", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)
    elif sel_cat == "📓 トレード日誌＆AI監査":
        st.markdown('<div class="glass-header"><div style="font-size:16px;font-weight:800;color:#f8fafc;">📓 実戦トレード日誌 ＆ クオンツ監査官（AEGIS・SENTINEL）振り返り採点</div><div style="font-size:11px;color:#94a3b8;margin-top:3px;">銘柄カードから記録したエントリープランの決済確定・損益集計・AI規律監査を実行します</div></div>', unsafe_allow_html=True)
        j_entries = load_trade_journal(cu)
        if not j_entries:
            st.info("まだトレード日誌に記録がありません。各銘柄カードの『📓 日誌』ボタンから登録してください。")
        else:
            closed_j = [x for x in j_entries if x.get("status") == "CLOSED"]
            def _is_entry_jp(it_j: dict) -> bool:
                if it_j.get("currency") == "JPY": return True
                if it_j.get("currency") == "USD": return False
                fc_val = str(it_j.get("full_code") or it_j.get("code") or "").strip().upper()
                return (".T" in fc_val) or bool(re.match(r"^[0-9]{3}[0-9A-Z]$", fc_val))
            def _entry_pnl(it_j: dict) -> float:
                return float(it_j.get("pnl_amount", it_j.get("pnl_yen", 0.0)))
            closed_jp = [x for x in closed_j if _is_entry_jp(x)]
            closed_us = [x for x in closed_j if not _is_entry_jp(x)]
            tot_jp_pnl = sum(_entry_pnl(x) for x in closed_jp)
            tot_us_pnl = sum(_entry_pnl(x) for x in closed_us)
            win_j = sum(1 for x in closed_j if _entry_pnl(x) > 0)
            wr_j = round((win_j / len(closed_j)) * 100.0, 1) if closed_j else 0.0
            us_pnl_fmt = f"{'+' if tot_us_pnl >= 0 else '-'}${abs(tot_us_pnl):,.2f}"
            pnl_parts = []
            if closed_jp or not closed_us:
                pnl_parts.append(f'日本株 <b style="color:{"#10b981" if tot_jp_pnl>=0 else "#ef4444"};">{tot_jp_pnl:+,.0f}円</b>')
            if closed_us or not closed_jp:
                pnl_parts.append(f'米国株 <b style="color:{"#10b981" if tot_us_pnl>=0 else "#ef4444"};">{us_pnl_fmt}</b>')
            pnl_summary_html = " ｜ ".join(pnl_parts)
            st.markdown(f'<div class="forward-verify-bar" style="margin-bottom:10px;"><span>📊 <b>日誌通算成績:</b> 全{len(j_entries)}件（決済済 {len(closed_j)}件 / 保有中 {len(j_entries)-len(closed_j)}件）</span><span>勝率: <b style="color:#fde047;">{wr_j:.1f}%</b> ｜ 確定純損益: {pnl_summary_html}</span></div>', unsafe_allow_html=True)

            for idx_j, je in enumerate(j_entries):
                jid = je.get("id", str(idx_j))
                fc_j = str(je.get("full_code") or je.get("code") or "").strip().upper()
                is_jp_j = _is_entry_jp(je)
                ep_j = float(je.get("entry_price", 0.0))
                tp_j = float(je.get("tp_price", 0.0))
                sl_j = float(je.get("sl_price", 0.0))
                sh_j = int(je.get("shares", 100))
                side_j = je.get("side", "LONG")
                st_j = je.get("status", "OPEN")
                pnl_v_j = _entry_pnl(je)
                pnl_amt_disp = f"{pnl_v_j:+,.0f}円" if is_jp_j else f"{'+' if pnl_v_j >= 0 else '-'}${abs(pnl_v_j):,.2f}"
                border_c = "#38bdf8" if st_j == "OPEN" else ("#10b981" if pnl_v_j >= 0 else "#ef4444")
                status_badge = '<span class="pill-badge" style="background:rgba(56,189,248,0.22);border-color:#38bdf8;color:#7dd3fc;font-weight:800;">⏳ 保有中 (OPEN)</span>' if st_j == "OPEN" else f'<span class="pill-badge" style="background:{"rgba(16,185,129,0.22)" if pnl_v_j>=0 else "rgba(239,68,68,0.22)"};border-color:{border_c};color:#f8fafc;font-weight:800;">✅ 決済済 ({float(je.get("pnl_pct",0)):+.2f}% / {pnl_amt_disp})</span>'

                st.markdown(
                    f'<div class="rank-card" style="border-left-color:{border_c};margin-bottom:10px;">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;">'
                    f'<div><b>{html.escape(je.get("name",""))} [{html.escape(je.get("code",""))}]</b> <span style="font-size:11px;color:#94a3b8;">({html.escape(je.get("style",""))} / {side_j} / {sh_j:,}株)</span></div>'
                    f'<div>{status_badge}</div></div>'
                    f'<div style="font-size:11px;color:#cbd5e1;margin-top:4px;">記録日時: {html.escape(str(je.get("created_at","")))} ｜ 約定値: <b>{fmt_px(ep_j, is_jp_j, fc_j)}</b> ｜ 計画TP: <b style="color:#10b981;">{fmt_px(tp_j, is_jp_j, fc_j)}</b> ｜ 計画SL: <b style="color:#f87171;">{fmt_px(sl_j, is_jp_j, fc_j)}</b></div>'
                    f'</div>',
                    unsafe_allow_html=True
                )
                if st_j == "OPEN":
                    jc_a, jc_b, jc_c = st.columns([2.2, 1.3, 1.0])
                    exit_in = jc_a.number_input("決済価格", min_value=0.01, value=max(0.01, ep_j), step=1.0 if is_jp_j else 0.1, key=f"j_exit_px_{jid}", label_visibility="collapsed")
                    if jc_b.button("💰 決済確定＆AI監査", key=f"j_close_{jid}", use_container_width=True, type="primary"):
                        pnl_rate = ((exit_in - ep_j) / max(ep_j, 1e-4)) if side_j == "LONG" else ((ep_j - exit_in) / max(ep_j, 1e-4))
                        pnl_calc = round(ep_j * sh_j * pnl_rate, 2)
                        je["exit_price"] = float(exit_in)
                        je["closed_at"] = now_jst().strftime("%Y-%m-%d %H:%M")
                        je["status"] = "CLOSED"
                        je["pnl_pct"] = round(pnl_rate * 100.0, 2)
                        je["pnl_amount"] = pnl_calc
                        je["currency"] = "JPY" if is_jp_j else "USD"
                        je["pnl_yen"] = pnl_calc
                        with st.spinner("🛡️ AEGIS＆SENTINELがトレード規律を監査中..."):
                            je["ai_feedback"] = evaluate_journal_trade_audit(je, all_res)
                        j_pos = next((i_p for i_p, x_p in enumerate(j_entries) if str(x_p.get("id", i_p)) == str(jid)), None)
                        if j_pos is not None:
                            j_entries[j_pos] = je
                        save_trade_journal(cu, j_entries)
                        st.rerun()
                    if jc_c.button("🗑️ 削除", key=f"j_del_{jid}", use_container_width=True):
                        j_entries = [x_p for i_p, x_p in enumerate(j_entries) if str(x_p.get("id", i_p)) != str(jid)]
                        save_trade_journal(cu, j_entries)
                        st.rerun()
                else:
                    fb_txt = str(je.get("ai_feedback", ""))
                    if fb_txt:
                        st.markdown(f'<div class="beginner-action-box" style="margin-top:-4px;margin-bottom:12px;">{html.escape(fb_txt).replace(chr(10), "<br>")}</div>', unsafe_allow_html=True)
                    jb1, jb2 = st.columns([3, 1])
                    if jb1.button("🔄 AI監査を再実行", key=f"j_reaudit_{jid}", use_container_width=True):
                        with st.spinner("🛡️ クオンツ監査官が再採点中..."):
                            je["ai_feedback"] = evaluate_journal_trade_audit(je, all_res)
                        j_pos = next((i_p for i_p, x_p in enumerate(j_entries) if str(x_p.get("id", i_p)) == str(jid)), None)
                        if j_pos is not None:
                            j_entries[j_pos] = je
                        save_trade_journal(cu, j_entries)
                        st.rerun()
                    if jb2.button("🗑️ 削除", key=f"j_del_c_{jid}", use_container_width=True):
                        j_entries = [x_p for i_p, x_p in enumerate(j_entries) if str(x_p.get("id", i_p)) != str(jid)]
                        save_trade_journal(cu, j_entries)
                        st.rerun()
    elif sel_cat.startswith("📂 "):
        target_genre = sel_cat.replace("📂 ", "")
        genre_items_filtered = _apply_cross_tab_filters(g_res.get(target_genre, []), mkt_filter, excl_small, grade_ab_only, excl_earnings)
        if not genre_items_filtered:
            st.info(f"ℹ️ 『{target_genre}』に該当する銘柄は現在プール内にありません（次回のStage 1粗選抜スキャンで自動補充されます／フィルタ条件もご確認ください）。")
        else:
            for i, r in enumerate(cut_stocks(genre_items_filtered, survival_cut_pct), 1):
                render_card(r, rank=i, kp=f"g_{sel_cat}", shared_intel_map=shared_intel_snapshot, news_by_code_map=news_by_code_snapshot)

if hasattr(st, "fragment"):
    render_category_hub = st.fragment(_render_category_hub_impl)
else:
    render_category_hub = _render_category_hub_impl

with st.container():
    render_category_hub(all_res, g_res, survival_cut_pct, investment_style, shared_intel_snapshot, news_by_code_snapshot, cu)

render_disclaimer_footer()
# === app.py PART 5/5 END ===
