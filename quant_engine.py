# === quant_engine.py PART 1/3 START ===
import math
import re
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

JST = ZoneInfo("Asia/Tokyo") if ZoneInfo is not None else timezone(timedelta(hours=9))
NY_TZ = ZoneInfo("America/New_York") if ZoneInfo is not None else timezone(timedelta(hours=-5))


def now_jst() -> datetime:
    return datetime.now(JST)


def now_market(is_jp: bool = True) -> datetime:
    return datetime.now(JST if is_jp else NY_TZ)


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
    "バイ＆ホールド": {"pfx": "バイ＆ホールド", "tf": "1d", "max_hold_days": 20, "allow_short": False, "atr_sl_mult": 2.5, "sl_min_pct": 0.060, "sl_max_pct": 0.120, "atr_tp_mult": 5.0, "tp_min_pct": 0.120, "tp_max_pct": 0.250, "lot_mul": 0.9, "w": (0.8, 1.2, 0.4, 1.6, 2.8), "dur": "日足・週足支持帯反発翌営業日始値約定 → 最大20営業日保有", "beg_title": "バイ＆ホールド実戦講座"},
}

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
    (5000000.0, 700000.0), (7000000.0, 1000000.0), (10000000.0, 1500000.0),
]


def get_style_spec(style: str) -> dict:
    pfx = style.split(" ")[1] if " " in str(style) else str(style)
    return STYLE_SPEC.get(pfx, STYLE_SPEC["デイトレード"])


def get_tse_price_limit(prev_close: float) -> float:
    pc = float(prev_close or 0.0)
    if pc <= 0:
        return 0.0
    for thresh, lim in TSE_PRICE_LIMIT_TABLE:
        if pc < thresh:
            return lim
    return 1500000.0


def get_tse_tick_step(val: float, full_code: str) -> float:
    if ".T" not in str(full_code):
        return 0.01
    if str(full_code) in TOPIX100_CORE_CODES:
        return 0.1 if val <= 1000 else (0.5 if val <= 3000 else (1.0 if val <= 10000 else (5.0 if val <= 30000 else 10.0)))
    return 1.0 if val <= 3000 else (5.0 if val <= 5000 else (10.0 if val <= 30000 else (50.0 if val <= 50000 else 100.0)))


def round_to_tse_tick(val: float, full_code: str, mode: str = "nearest") -> float:
    if val <= 0:
        return 0.0
    if ".T" not in str(full_code):
        return round(float(val), 2)
    tick = get_tse_tick_step(val, full_code)
    q = float(val) / tick
    res = math.ceil(q - 1e-9) * tick if mode == "ceil" else (math.floor(q + 1e-9) * tick if mode == "floor" else round(q) * tick)
    return round(res, 1) if tick < 1.0 else float(int(round(res)))


def apply_unfavorable_tick_slip(val: float, full_code: str, is_long_entry_or_short_exit: bool) -> float:
    if val <= 0:
        return 0.0
    tick = get_tse_tick_step(val, full_code)
    if is_long_entry_or_short_exit:
        base = round_to_tse_tick(val, full_code, "ceil")
        return round(base + tick, 2) if tick < 1.0 else float(int(round(base + tick)))
    base = round_to_tse_tick(val, full_code, "floor")
    res = max(base - tick, tick)
    return round(res, 2) if tick < 1.0 else float(int(round(res)))


def fmt_px(val: float, is_jp: bool, full_code: str = "") -> str:
    if not is_jp:
        return f"${val:,.2f}"
    r_val = round_to_tse_tick(val, full_code or ".T", "nearest")
    return f"{r_val:,.1f}円" if r_val % 1 != 0 else f"{int(r_val):,}円"


def get_ticker_combat_profile(full_code: str, genre: str = "", rvol: float = 1.0, yz_vol: float = 0.3, market_cap: float = 0.0) -> dict:
    fc = str(full_code).upper()
    is_jp = ".T" in fc
    mcap = float(market_cap or 0.0)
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
    if fc in SMALL_MOMENTUM_SPEC_CODES or "小型" in genre or "宇宙" in genre or "グロース" in genre or "バイオ" in genre:
        return {"tier_class": "Tier3: 小型高ボラ・モメンタム特化", "cost_rate": 0.0020, "tp_mult": 1.15, "sl_mult": 1.12, "lot_cap_mult": 0.60, "min_rvol_req": 1.15, "max_gu_limit": 2.5}
    if fc in HIGH_BETA_VOLATILE_CODES or "半導体" in genre:
        return {"tier_class": "Tier2: 値嵩ハイベータ主力", "cost_rate": 0.0010, "tp_mult": 1.08, "sl_mult": 1.05, "lot_cap_mult": 0.85, "min_rvol_req": 0.90, "max_gu_limit": 2.8}
    if fc in DEFENSIVE_LARGE_CODES or "電力" in genre or "金融" in genre or "商社" in genre or "資源" in genre:
        return {"tier_class": "Tier4: 大型インフラ・バリュー主力", "cost_rate": 0.0007, "tp_mult": 0.85, "sl_mult": 0.90, "lot_cap_mult": 1.00, "min_rvol_req": 0.80, "max_gu_limit": 2.2}
    return {"tier_class": "Tier1: 超大型・機関コア主力", "cost_rate": 0.0008, "tp_mult": 1.00, "sl_mult": 1.00, "lot_cap_mult": 1.00, "min_rvol_req": 0.85, "max_gu_limit": 3.0}


def is_jp_tier3_short_restricted(full_code: str, genre: str = "", combat_prof: dict = None) -> bool:
    fc = str(full_code).upper()
    if ".T" not in fc:
        return False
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
    if df_raw is None or not isinstance(df_raw, pd.DataFrame) or df_raw.empty:
        return None
    req_cols = [c for c in ("Close", "Open", "High", "Low", "Volume") if c in df_raw.columns]
    if len(req_cols) < 5:
        return None
    df = df_raw.dropna(subset=["Close", "Open", "High", "Low", "Volume"]).copy()
    if len(df) < min_rows:
        return None
    raw_idx = df.index
    fc_u = str(full_code or "").strip().upper()
    is_jp = fc_u.endswith(".T") if fc_u else True
    tz_t = JST if is_jp else NY_TZ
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
    if len(df) < min_rows:
        return None
    if getattr(idx, "tz", None) is not None and fc_u:
        idx = idx.tz_convert(tz_t).tz_localize(None)
    df.index = idx
    df = df[~df.index.duplicated(keep="last")].sort_index()
    if len(df) < min_rows:
        return None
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
    df["_trade_date"] = df.index.strftime("%Y-%m-%d")
    df["_bar_hm"] = df.index.strftime("%H:%M")
    return df


def sanitize_ohlcv_anomaly_bars(df: pd.DataFrame, max_spike_pct: float = 0.22) -> pd.DataFrame:
    """【KabuForge式 データ整合性サニタイズ】非正価格・異常スパイクヒゲ(±22%超)・整合性違反バーを隔離"""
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
# === quant_engine.py PART 1/3 END ===
# === quant_engine.py PART 2/3 START ===
def _has_bearish_news_keyword(text: str) -> bool:
    s = str(text or "")
    neg_guards = [
        "赤字縮小", "赤字脱却", "赤字解消", "下落せず", "懸念後退", "懸念払拭", "リスク軽減", "リスク後退",
        "不祥事.*他社", "訴訟.*和解", "訴訟.*勝訴", "NOT EXPECT", "AVOIDS", "DISMISSES",
        "SETTLES LAWSUIT", "RECOVERS FROM", "NARROWED LOSS", "NO LONGER", "WITHOUT IMPACT", "BEATS LOWERED",
    ]
    for pat in neg_guards:
        s = re.sub(pat, "", s, flags=re.IGNORECASE)
    cleaned = s.upper()
    return any(bw in cleaned for bw in BEARISH_NEWS_KEYWORDS)


def compute_single_10y_metrics(df_w: pd.DataFrame, full_code: str) -> dict:
    is_jp = ".T" in str(full_code)
    default_res = {"cagr_10y": 0.0, "pos_10y_pct": 50.0, "poc_10y_price": 0.0, "poc_10y_str": "-", "low_10y_str": "-", "high_10y_str": "-", "ma200w_dev_pct": 0.0, "ma200w_slope_up": True, "long_10y_score": 50, "regime_10y_label": "📊 10年大局データ標準評価", "poc_relation_note": "データ蓄積中", "years_span": "10Y", "df_weekly_clean": None, "has_data": False}
    if df_w is None or df_w.empty:
        return default_res
    df = df_w.dropna(subset=["Close", "High", "Low", "Volume"]).copy()
    if len(df) < 8:
        return default_res
    idx = df.index if isinstance(df.index, pd.DatetimeIndex) else pd.to_datetime(df.index)
    df["_w_str"] = idx.strftime("%Y-%m-%d")
    df = df[~df["_w_str"].duplicated(keep="last")].sort_index()
    if "Open" not in df.columns:
        df["Open"] = df["Close"]
    df_weekly_clean = df[["Open", "High", "Low", "Close", "Volume", "_w_str"]].copy()
    c, h, l, v = [np.asarray(df_weekly_clean[col].values, dtype=float).reshape(-1) for col in ["Close", "High", "Low", "Volume"]]
    curr_px, oldest_px = float(c[-1]), max(float(c[0]), 1e-4)
    years = max(len(c) / 52.0, 0.25)
    years_lbl = f"{years:.1f}Y" if years < 9.5 else "10Y"
    cagr_10y = round(float(np.clip(((curr_px / oldest_px) ** (1.0 / years) - 1.0) * 100.0, -60.0, 180.0)), 1)
    hi_10y, lo_10y = float(np.max(h)), float(np.min(l))
    span_10y = max(hi_10y - lo_10y, 1e-4)
    pos_10y_pct = round(float(np.clip(((curr_px - lo_10y) / span_10y) * 100.0, 0.0, 100.0)), 1)
    bins = np.linspace(lo_10y, hi_10y + 1e-4, 16)
    typ_px = (h + l + c) / 3.0
    vol_profile = np.bincount(np.clip(np.digitize(typ_px, bins) - 1, 0, 14), weights=np.maximum(v, 1.0), minlength=15)
    poc_bin = int(np.argmax(vol_profile))
    poc_10y_price = round_to_tse_tick(float((bins[poc_bin] + bins[poc_bin + 1]) * 0.5), full_code, "nearest")
    ma_len = min(200, len(c))
    ma200w = float(np.mean(c[-ma_len:]))
    ma200w_prev = float(np.mean(c[-ma_len - min(12, len(c) - ma_len):-min(12, len(c) - ma_len)])) if len(c) > ma_len + 4 else float(c[0])
    ma200w_dev_pct = round(float(((curr_px - ma200w) / max(ma200w, 1e-4)) * 100.0), 1)
    ma200w_slope_up = bool(ma200w >= ma200w_prev)
    cagr_pts = float(np.clip(cagr_10y * 1.15, -20.0, 28.0))
    pos_pts = 14.0 if pos_10y_pct >= 88.0 else (8.0 if pos_10y_pct >= 65.0 else (10.0 if (pos_10y_pct <= 28.0 and curr_px >= poc_10y_price * 0.96) else 0.0))
    poc_pts = 10.0 if curr_px >= poc_10y_price else -6.0
    ma_pts = (8.0 if ma200w_dev_pct >= 0 else -6.0) + (5.0 if ma200w_slope_up else -4.0)
    long_10y_score = int(np.clip(round(48.0 + cagr_pts + pos_pts + poc_pts + ma_pts), 10, 99))
    if pos_10y_pct >= 90.0 and curr_px >= poc_10y_price:
        regime_10y_label = f"🚀 10年青天井ブレイク態勢 (CAGR {cagr_10y:+.1f}%)"
    elif pos_10y_pct <= 25.0 and ma200w_slope_up:
        regime_10y_label = f"💎 10年長期底値圏・大局バリュー反発域 (CAGR {cagr_10y:+.1f}%)"
    elif curr_px >= poc_10y_price and ma200w_dev_pct >= 0:
        regime_10y_label = f"🏛️ 10年長期上昇・岩盤POC支持トレンド (CAGR {cagr_10y:+.1f}%)"
    elif curr_px < poc_10y_price and ma200w_dev_pct < -5.0:
        regime_10y_label = f"⚠️ 10年長期戻り売り警戒・POC下抜け圏 (CAGR {cagr_10y:+.1f}%)"
    else:
        regime_10y_label = f"⚖️ 10年大局レンジ中立・需給均衡帯 (CAGR {cagr_10y:+.1f}%)"
    poc_diff_pct = ((curr_px - poc_10y_price) / max(poc_10y_price, 1e-4)) * 100.0
    poc_relation_note = f"現在値は10年最大出来高POCより+{poc_diff_pct:.1f}%上方（岩盤下値支持として機能）" if poc_diff_pct >= 0 else f"現在値は10年最大出来高POCより{poc_diff_pct:.1f}%下方（上値しこり抵抗帯として意識）"
    return {
        "cagr_10y": cagr_10y, "pos_10y_pct": pos_10y_pct, "poc_10y_price": poc_10y_price,
        "poc_10y_str": fmt_px(poc_10y_price, is_jp, full_code), "low_10y_str": fmt_px(lo_10y, is_jp, full_code),
        "high_10y_str": fmt_px(hi_10y, is_jp, full_code), "ma200w_dev_pct": ma200w_dev_pct,
        "ma200w_slope_up": ma200w_slope_up, "long_10y_score": long_10y_score,
        "regime_10y_label": regime_10y_label, "poc_relation_note": poc_relation_note,
        "years_span": years_lbl, "df_weekly_clean": df_weekly_clean, "has_data": True,
    }


def compute_single_daily_metrics(df_d: pd.DataFrame, bench_ret_series: pd.Series, full_code: str, is_market_open: bool = False) -> dict:
    is_jp = ".T" in str(full_code)
    default_res = {"ma5": 0.0, "ma25": 0.0, "ma75": 0.0, "ma200": 0.0, "ma5_str": "-", "ma25_str": "-", "ma75_str": "-", "ma200_str": "-", "ma5_dev_pct": 0.0, "ma25_dev_pct": 0.0, "ma75_dev_pct": 0.0, "ma200_dev_pct": 0.0, "ma25_slope_up": True, "ma75_slope_up": True, "bull_po": False, "bear_po": False, "ma_align_label": "MA均衡", "macd_line": 0.0, "macd_signal": 0.0, "macd_hist": 0.0, "daily_rsi14": 50.0, "pos_52w_pct": 50.0, "is_52w_break": False, "daily_atr14": 0.0, "daily_atr14_str": "-", "daily_yz_vol": 0.30, "daily_rs_alpha_map": {}, "latest_rs_alpha": 0.0, "daily_trend_score": 50, "regime_1d_label": "⚖️ 日足中期レンジ均衡", "is_lvn_breakout": False, "hvn_wall_price": 0.0, "vp_struct_label": "⚖️ 標準出来高分布", "recent_close_60": [], "recent_close_dates_60": [], "pdh": 0.0, "pdl": 0.0, "prev_close_1d": 0.0, "df_daily_clean": None, "has_data": False}
    if df_d is None or df_d.empty:
        return default_res
    df = df_d.dropna(subset=["Open", "High", "Low", "Close", "Volume"]).copy()
    if len(df) < 15:
        return default_res
    idx = df.index if isinstance(df.index, pd.DatetimeIndex) else pd.to_datetime(df.index)
    df["_d_str"] = idx.strftime("%Y-%m-%d")
    df = df[~df["_d_str"].duplicated(keep="last")].sort_index()
    o, h, l, c, v = [np.asarray(df[col].values, dtype=float).reshape(-1) for col in ["Open", "High", "Low", "Close", "Volume"]]
    curr_px = float(c[-1])
    market_today_str = now_market(is_jp).strftime("%Y-%m-%d")
    last_d_str = str(df["_d_str"].iloc[-1])
    if last_d_str == market_today_str and is_market_open and len(c) >= 2:
        pdh_val, pdl_val, prev_close_1d = float(h[-2]), float(l[-2]), float(c[-2])
    else:
        pdh_val, pdl_val, prev_close_1d = float(h[-1]), float(l[-1]), float(c[-1])
    ma5, ma25, ma75, ma200 = [float(np.mean(c[-min(k, len(c)):])) for k in (5, 25, 75, 200)]
    ma25_slope_up = bool(ma25 >= (float(np.mean(c[-min(30, len(c)):-5])) if len(c) >= 10 else ma25))
    ma75_slope_up = bool(ma75 >= (float(np.mean(c[-min(80, len(c)):-5])) if len(c) >= 15 else ma75))
    ma5_dev_pct, ma25_dev_pct, ma75_dev_pct, ma200_dev_pct = [round(((curr_px - m) / max(m, 1e-4)) * 100.0, 2) for m in (ma5, ma25, ma75, ma200)]
    bull_po = bool((curr_px > ma5 > ma25 > ma75) and ma25_slope_up)
    bear_po = bool((curr_px < ma5 < ma25 < ma75) and (not ma25_slope_up))
    ma_align_label = "🔥 強気パーフェクトオーダー(C>5>25>75)" if bull_po else ("❄️ 弱気パーフェクトオーダー(C<5<25<75)" if bear_po else ("📈 上昇配列(C>MA25>MA75)" if (curr_px >= ma25 and ma25 >= ma75) else ("📉 下降配列(MA25・75割れ)" if (curr_px < ma25 and curr_px < ma75) else "⚖️ MA交錯・転換監視帯")))
    c_series = pd.Series(c)
    macd_s = c_series.ewm(span=12, adjust=False).mean() - c_series.ewm(span=26, adjust=False).mean()
    sig_s = macd_s.ewm(span=9, adjust=False).mean()
    macd_line, macd_signal, macd_hist = round(float(macd_s.iloc[-1]), 3), round(float(sig_s.iloc[-1]), 3), round(float((macd_s - sig_s).iloc[-1]), 3)
    diffs = np.diff(c)
    g, ls = np.maximum(diffs, 0.0), np.maximum(-diffs, 0.0)
    if len(diffs) >= 14:
        ag, al = float(np.mean(g[:14])), float(np.mean(ls[:14]))
        for i in range(14, len(diffs)):
            ag = (ag * 13.0 + float(g[i])) / 14.0
            al = (al * 13.0 + float(ls[i])) / 14.0
        daily_rsi14 = round(float(np.clip(100.0 - (100.0 / (1.0 + ag / max(al, 1e-8))), 5.0, 95.0)), 1)
    else:
        daily_rsi14 = 50.0
    n_52w = min(252, len(c))
    hi_52w, lo_52w = float(np.max(h[-n_52w:])), float(np.min(l[-n_52w:]))
    pos_52w_pct = round(float(np.clip(((curr_px - lo_52w) / max(hi_52w - lo_52w, 1e-4)) * 100.0, 0.0, 100.0)), 1)
    is_52w_break = bool(curr_px >= hi_52w * 0.992)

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
            is_lvn_breakout, vp_struct_label = True, "🚀 上値真空地帯(LVN・青天井)"
    else:
        above_vols = [float(vp_hist[bi]) for bi in above_bin_indices]
        hvn_candidates = [bi for bi in above_bin_indices if float(vp_hist[bi]) >= vp_mean_vol * 1.8]
        if hvn_candidates:
            first_hvn_bin = min(hvn_candidates)
            raw_wall = max(float(vp_bins[first_hvn_bin]), curr_px * 1.005)
            hvn_wall_price = round_to_tse_tick(raw_wall, full_code, "nearest")
            vp_struct_label = f"🧱 直上しこり壁(HVN: {fmt_px(hvn_wall_price, is_jp, full_code)})"
        elif float(np.mean(above_vols)) <= vp_mean_vol * 0.45 or curr_px >= hi_52w * 0.985:
            is_lvn_breakout, vp_struct_label = True, "🚀 上値真空地帯(LVN・青天井)"

    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    daily_atr14 = max(float(np.mean(tr[-min(14, len(tr)):])), curr_px * 0.0115)
    n_yz = min(20, len(c) - 1)
    if n_yz >= 3:
        o_sub, h_sub, l_sub, c_sub, c_prev = o[-n_yz:], h[-n_yz:], l[-n_yz:], c[-n_yz:], c[-n_yz - 1:-1]
        log_oc = np.log(np.maximum(o_sub / np.maximum(c_prev, 1e-4), 1e-4))
        log_co = np.log(np.maximum(c_sub / np.maximum(o_sub, 1e-4), 1e-4))
        log_ho = np.log(np.maximum(h_sub / np.maximum(o_sub, 1e-4), 1e-4))
        log_lo = np.log(np.maximum(l_sub / np.maximum(o_sub, 1e-4), 1e-4))
        log_hc = np.log(np.maximum(h_sub / np.maximum(c_sub, 1e-4), 1e-4))
        log_lc = np.log(np.maximum(l_sub / np.maximum(c_sub, 1e-4), 1e-4))
        k_yz = 0.34 / (1.34 + (n_yz + 1.0) / max(n_yz - 1.0, 1.0))
        yz_var = max(float(np.var(log_oc, ddof=1)) + k_yz * float(np.var(log_co, ddof=1)) + (1.0 - k_yz) * float(np.mean(log_ho * log_hc + log_lo * log_lc)), 1e-6)
        daily_yz_vol = round(float(np.clip(np.sqrt(yz_var * 252.0), 0.08, 2.50)), 2)
    else:
        daily_yz_vol = 0.30
    stk_ret_pct = pd.Series(c, index=df["_d_str"]).pct_change().fillna(0.0) * 100.0
    daily_rs_alpha_map = {str(d_k): round(float(s_r) - (float(bench_ret_series.get(d_k, 0.0)) if (bench_ret_series is not None and d_k in bench_ret_series.index) else 0.0), 3) for d_k, s_r in stk_ret_pct.items()}
    latest_rs_alpha = float(daily_rs_alpha_map.get(str(df["_d_str"].iloc[-1]), 0.0))
    po_pts = 16.0 if bull_po else (-16.0 if bear_po else (8.0 if (curr_px >= ma25 and ma25_slope_up) else (-7.0 if curr_px < ma25 else 0.0)))
    macd_pts = 8.0 if (macd_hist > 0 and macd_line > 0) else (4.0 if macd_hist > 0 else (-7.0 if (macd_hist < 0 and macd_line < 0) else -3.0))
    w52_pts = 10.0 if pos_52w_pct >= 88.0 else (5.0 if pos_52w_pct >= 65.0 else (-6.0 if pos_52w_pct <= 22.0 else 0.0))
    lvn_pts = 5.0 if is_lvn_breakout else 0.0
    daily_trend_score = int(np.clip(round(50.0 + po_pts + macd_pts + w52_pts + lvn_pts + (6.0 if ma200_dev_pct >= 0 else -5.0) + float(np.clip(latest_rs_alpha * 1.5, -6.0, 6.0))), 10, 99))
    regime_1d_label = "🚀 日足強気PO＋52週高値ブレイク" if (bull_po and is_52w_break) else ("🔥 日足強気パーフェクトオーダー上昇" if bull_po else ("❄️ 日足弱気パーフェクトオーダー下落" if bear_po else ("📈 日足MA25上・MACD好転トレンド" if (curr_px >= ma25 and macd_hist > 0) else ("📉 日足MA25・MA75割れ調整局面" if (curr_px < ma25 and curr_px < ma75) else "⚖️ 日足中期レンジ・方向感模索"))))
    return {
        "ma5": ma5, "ma25": ma25, "ma75": ma75, "ma200": ma200,
        "ma5_str": fmt_px(ma5, is_jp, full_code), "ma25_str": fmt_px(ma25, is_jp, full_code),
        "ma75_str": fmt_px(ma75, is_jp, full_code), "ma200_str": fmt_px(ma200, is_jp, full_code),
        "ma5_dev_pct": ma5_dev_pct, "ma25_dev_pct": ma25_dev_pct, "ma75_dev_pct": ma75_dev_pct, "ma200_dev_pct": ma200_dev_pct,
        "ma25_slope_up": ma25_slope_up, "ma75_slope_up": ma75_slope_up, "bull_po": bull_po, "bear_po": bear_po, "ma_align_label": ma_align_label,
        "macd_line": macd_line, "macd_signal": macd_signal, "macd_hist": macd_hist, "daily_rsi14": daily_rsi14,
        "pos_52w_pct": pos_52w_pct, "is_52w_break": is_52w_break, "daily_atr14": daily_atr14, "daily_atr14_str": fmt_px(daily_atr14, is_jp, full_code),
        "daily_yz_vol": daily_yz_vol, "daily_rs_alpha_map": daily_rs_alpha_map, "latest_rs_alpha": latest_rs_alpha,
        "daily_trend_score": daily_trend_score, "regime_1d_label": regime_1d_label,
        "is_lvn_breakout": is_lvn_breakout, "hvn_wall_price": hvn_wall_price, "vp_struct_label": vp_struct_label,
        "recent_close_60": [round(float(x), 4) for x in c[-61:]],
        "recent_close_dates_60": [str(x) for x in df["_d_str"].values[-61:]],
        "pdh": pdh_val, "pdl": pdl_val, "prev_close_1d": prev_close_1d,
        "df_daily_clean": df[["Open", "High", "Low", "Close", "Volume", "_d_str"]].copy(), "has_data": True,
    }


def compute_smoothed_clv_z(c: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray, day_bars_count: int = 0) -> float:
    if len(c) < 10:
        return 0.0
    clv = (2.0 * c - h - l) / np.maximum(h - l, 1e-4)
    sf = clv * v
    std_ref = max(float(np.std(sf[-30:])) if len(sf) >= 30 else float(np.std(sf)), 1.0)
    mean_ref = float(np.mean(sf[-30:])) if len(sf) >= 30 else float(np.mean(sf))
    z_recent10 = (float(np.mean(sf[-10:])) - mean_ref) / std_ref
    n_day = day_bars_count if day_bars_count >= 3 else min(len(c), 45)
    c_d, h_d, l_d, v_d = c[-n_day:], h[-n_day:], l[-n_day:], v[-n_day:]
    clv_d = (2.0 * c_d - h_d - l_d) / np.maximum(h_d - l_d, 1e-4)
    z_day_vw = float(np.sum(clv_d * v_d) / max(float(np.sum(v_d)), 1e-8)) * 2.2
    return float(np.clip(z_day_vw * 0.60 + z_recent10 * 0.40, -3.0, 3.0))


def compute_quantum_wave_metrics(c: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray, o: np.ndarray = None, rsi_val: float = None, upper_wick_val: float = None, use_fft_coherence: bool = False) -> dict:
    n_win = min(20, len(c) - 1)
    c_sub, v_sub = c[-n_win:], v[-n_win:]
    vwma = float(np.sum(c_sub * v_sub) / max(np.sum(v_sub), 1e-8)) if np.sum(v_sub) > 0 else float(np.mean(c_sub))
    sigma = max(float(np.std(c_sub - vwma)), max(float(c[-1]) * 0.002, 1e-6))
    hh = h[-20:-1] if len(h) >= 20 else h[:-1]
    r_max, bars_since_high = (float(np.max(hh)), len(hh) - int(np.argmax(hh))) if len(hh) > 0 else (float(c[-1]), 1)
    v0 = max((r_max - float(c[-1])) / (sigma + 1e-8), 0.0)
    look_k = min(6, len(c))
    mom_move = abs(float(c[-1] - c[-look_k]))
    base_v = float(np.mean(v[-20:-5])) if len(v) >= 20 else float(np.mean(v[:-1]))
    rvol = float(np.mean(v[-5:])) / max(base_v, 1.0)
    energy_e = (mom_move / (5.0 * sigma + 1e-8)) * max(rvol, 0.1)
    delta_x = float(np.clip(bars_since_high / 20.0, 0.2, 2.0))
    qt = float(np.clip(80.0 + (energy_e - v0) * 10.0, 80.0, 99.5)) if energy_e >= v0 else float(np.clip(80.0 * np.exp(-2.0 * np.sqrt(max(v0 - energy_e, 0.0)) * delta_x), 5.0, 99.5))
    if rsi_val is None:
        diffs_w = np.diff(c)
        gw, lw = np.maximum(diffs_w, 0.0), np.maximum(-diffs_w, 0.0)
        rsi_val = float(np.clip(100.0 - (100.0 / (1.0 + float(np.mean(gw[-14:])) / max(float(np.mean(lw[-14:])), 1e-8))), 5.0, 95.0)) if len(diffs_w) >= 14 else 50.0
    if upper_wick_val is None:
        nw = min(12, len(c))
        o_arr = o[-nw:] if o is not None else np.roll(c, 1)[-nw:]
        hw, lw_arr, cw, vw = h[-nw:], l[-nw:], c[-nw:], np.maximum(v[-nw:], 1.0)
        upper_wick_val = float(np.clip((np.sum(((hw - np.maximum(o_arr, cw)) / np.maximum(hw - lw_arr, 1e-4)) * vw) / max(float(np.sum(vw)), 1e-8)) * 100.0, 0.0, 100.0))
    overheat_penalty = min(42.0, (float(rsi_val) - 75.0) * 1.4 + (float(upper_wick_val) - 45.0) * 0.65) if (float(rsi_val) > 75.0 and float(upper_wick_val) > 45.0) else 0.0
    if overheat_penalty > 0:
        qt = float(np.clip(qt - overheat_penalty, 5.0, 72.0))
    rets = np.diff(c) / np.maximum(c[:-1], 1e-4)
    rets_16 = rets[-16:] if len(rets) >= 16 else rets
    if len(rets_16) >= 5:
        hist_counts, _ = np.histogram(rets_16, bins=5)
        probs = hist_counts / max(float(np.sum(hist_counts)), 1.0)
        probs_nz = probs[probs > 0]
        h_norm = float(np.clip(float(-np.sum(probs_nz * np.log(probs_nz))) / np.log(5.0), 0.0, 1.0))
        order_pct = (1.0 - h_norm) * 100.0
        phase_coh = float(np.abs(np.mean(np.exp(1j * np.angle(np.fft.rfft(rets_16))))) * 100.0)
    else:
        h_norm, order_pct, phase_coh = 0.5, 50.0, 50.0
    coh = float(np.clip(phase_coh * 0.55 + order_pct * 0.45 - overheat_penalty * 0.4, 5.0, 99.0)) if use_fft_coherence else float(np.clip(order_pct - overheat_penalty * 0.4, 5.0, 99.0))
    q_score = int(np.clip(round(qt * 0.65 + coh * 0.35), 5, 99))
    q_state = f"⚠️ 天井過熱・上ヒゲ拒絶減衰中 (RSI={rsi_val:.0f}/上ヒゲ={upper_wick_val:.0f})" if overheat_penalty > 0 else ("⚛️ WKB統計近似・上値障壁突破フェーズ" if qt >= 80.0 else ("🌊 ボラティリティ位相コヒーレンス干渉" if qt >= 50.0 else "🧱 抵抗帯下・エネルギー蓄積中"))
    return {"q_score": q_score, "q_tunnel": round(qt, 1), "q_coherence": round(coh, 1), "q_fft_diag": round(phase_coh, 1), "q_entropy": round(h_norm, 2), "q_state": q_state}


def compute_inst_microstructure(c: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray) -> dict:
    rets = np.diff(c) / np.maximum(c[:-1], 1e-4)
    n = min(len(rets), 50)
    if n >= 20:
        cd = np.cumsum(rets[-n:] - np.mean(rets[-n:]))
        scales, fls = [4, 8, 16], []
        for s in scales:
            n_seg = n // s
            segs = cd[:n_seg * s].reshape(n_seg, s)
            x_idx = np.arange(s)
            x_mean = np.mean(x_idx)
            x_var = np.sum((x_idx - x_mean) ** 2)
            slopes = np.sum((segs - np.mean(segs, axis=1, keepdims=True)) * (x_idx - x_mean), axis=1) / max(x_var, 1e-8)
            trends = slopes[:, None] * x_idx[None, :] + (np.mean(segs, axis=1) - slopes * x_mean)[:, None]
            fls.append(np.sqrt(max(float(np.mean((segs - trends) ** 2)), 1e-12)))
        hurst = float(np.clip(np.polyfit(np.log(scales), np.log(fls), 1)[0], 0.15, 0.95))
    else:
        hurst = 0.50
    dp = np.diff(c[-21:]) if len(c) >= 21 else np.diff(c)
    v_20 = v[-len(dp):]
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
    base_v = float(np.mean(v[-20:-5])) if len(v) >= 20 else float(np.mean(v[:-1]))
    rvol = float(np.mean(v[-5:])) / max(base_v, 1.0)
    clv_recent = float(np.mean((2.0 * c[-5:] - h[-5:] - l[-5:]) / np.maximum(h[-5:] - l[-5:], 1e-4)))
    if rvol >= 0.8 and clv_recent >= 0.0 and abs(kyle_lambda) > 1e-6:
        stealth_bonus = float(np.clip(1.0 / (1.0 + abs(kyle_lambda) * 150.0), 0.0, 1.0)) * 22.0
    else:
        stealth_bonus = 0.0
    ks = float(np.clip(40.0 + (hurst - 0.50) * 70.0 + min(max(rvol - 0.8, 0.0), 3.0) * 10.0 + stealth_bonus + clv_recent * 15.0, 10.0, 99.0))
    ms_score = int(np.clip(round(ks), 10, 99))
    ms_regime = "📐 低価格インパクト・5分足ステルス集積近似" if (hurst >= 0.58 and ks >= 68.0) else ("🏛️ トレンド持続型・5分足フロー追従" if hurst >= 0.52 else "⚖️ 平均回帰・レンジ流動性中立")
    return {"ms_score": ms_score, "hurst": round(hurst, 2), "kyle_lambda": kyle_lambda, "kyle_stealth": round(ks, 1), "ms_regime": ms_regime, "kyle_normalized": True}


def compute_intraday_cumulative_rvol(df: pd.DataFrame, daily_df: pd.DataFrame = None) -> float:
    if df is not None and "_trade_date" in df.columns and len(df) >= 5:
        u_dates = sorted(df["_trade_date"].unique().tolist())
        if len(u_dates) >= 2:
            latest_d = u_dates[-1]
            today_sub = df[df["_trade_date"] == latest_d]
            k_bars = len(today_sub)
            today_cum_vol = float(today_sub["Volume"].sum())
            if k_bars >= 1 and today_cum_vol > 0:
                past_cum_vols = [float(df[df["_trade_date"] == pd_str]["Volume"].iloc[:min(k_bars, len(df[df["_trade_date"] == pd_str]))].sum()) for pd_str in u_dates[-7:-1] if len(df[df["_trade_date"] == pd_str]) >= 1]
                past_cum_vols = [pv for pv in past_cum_vols if pv > 0]
                if past_cum_vols:
                    return round(float(np.clip(today_cum_vol / max(float(np.mean(past_cum_vols)), 1.0), 0.1, 15.0)), 2)
    if daily_df is not None and len(daily_df) >= 3:
        dv = daily_df["Volume"].values.astype(float)
        return round(float(dv[-1]) / max(float(np.mean(dv[-6:-1])) if len(dv) >= 6 else float(np.mean(dv[:-1])), 1.0), 2)
    return 1.0


def compute_advanced_quant_indicators(c: np.ndarray, o: np.ndarray, h: np.ndarray, l: np.ndarray, v: np.ndarray, daily_df: pd.DataFrame = None, news_hits: int = 0, df: pd.DataFrame = None, real_daily_yz_vol: float = None) -> dict:
    diffs, rets = np.diff(c), np.diff(c) / np.maximum(c[:-1], 1e-4)
    g, ls = np.maximum(diffs, 0.0), np.maximum(-diffs, 0.0)
    if len(diffs) >= 14:
        ag, al = float(np.mean(g[:14])), float(np.mean(ls[:14]))
        for i in range(14, len(diffs)):
            ag = (ag * 13.0 + float(g[i])) / 14.0
            al = (al * 13.0 + float(ls[i])) / 14.0
        rsi = float(np.clip(100.0 - (100.0 / (1.0 + ag / max(al, 1e-8))), 5.0, 95.0))
    else:
        rsi = 50.0
    n_wick = min(12, len(c))
    if n_wick >= 1:
        h_w, l_w, o_w, c_w, v_w = h[-n_wick:], l[-n_wick:], o[-n_wick:], c[-n_wick:], np.maximum(v[-n_wick:], 1.0)
        rng_w = np.maximum(h_w - l_w, 1e-4)
        tot_vw = float(np.sum(v_w))
        upper_wick_pressure = round(float(np.clip((np.sum(((h_w - np.maximum(o_w, c_w)) / rng_w) * v_w) / max(tot_vw, 1e-8)) * 100.0, 0.0, 100.0)), 1)
        lower_wick_support = round(float(np.clip((np.sum(((np.minimum(o_w, c_w) - l_w) / rng_w) * v_w) / max(tot_vw, 1e-8)) * 100.0, 0.0, 100.0)), 1)
    else:
        upper_wick_pressure, lower_wick_support = 0.0, 0.0
    n_vpin = min(20, len(diffs))
    if n_vpin >= 5:
        dc_sub, v_sub = diffs[-n_vpin:], v[-n_vpin:]
        z_t = dc_sub / max(float(np.std(dc_sub)), max(float(c[-1]) * 0.001, 1e-6))
        inv_sqrt2 = 1.0 / math.sqrt(2.0)
        phi_z = np.array([0.5 * (1.0 + math.erf(float(z) * inv_sqrt2)) for z in z_t], dtype=float)
        tot_v_sub = float(np.sum(v_sub))
        vpin = float(np.clip(np.sum(np.abs(v_sub * phi_z - v_sub * (1.0 - phi_z))) / max(tot_v_sub, 1e-8), 0.05, 0.98)) if tot_v_sub > 0 else 0.50
    else:
        vpin = 0.50
    if len(rets) >= 20:
        v99 = np.percentile(rets, 1)
        tl = rets[rets <= v99]
        cvar = float(np.clip(abs(np.mean(tl)) * 100.0 if len(tl) > 0 else abs(v99) * 100.0, 0.5, 18.0))
    else:
        cvar = 3.8
    er_n = min(20, len(c) - 1)
    eff_pct = int(np.clip(round((abs(float(c[-1] - c[-1 - er_n])) / max(float(np.sum(np.abs(np.diff(c[-1 - er_n:])))), 1e-8)) * 100.0), 1, 99)) if er_n >= 5 else 50
    pos_diffs, neg_diffs = diffs[diffs > 0], np.abs(diffs[diffs < 0])
    payoff = round(float(np.clip((float(np.mean(pos_diffs)) if len(pos_diffs) > 0 else float(c[-1] * 0.005)) / max(float(np.mean(neg_diffs)) if len(neg_diffs) > 0 else float(c[-1] * 0.005), 1e-8), 0.3, 6.0)), 2)
    bb_exp_ratio = round(float(np.clip((float(np.std(c[-5:])) / max(float(np.mean(c[-5:])), 1e-4)) / max(float(np.std(c[-25:-5])) / max(float(np.mean(c[-25:-5])), 1e-4), 1e-5), 0.2, 4.0)), 2) if len(c) >= 25 else 1.0
    if len(c) >= 20:
        v_win, c_win, o_win, h_win, l_win = v[-20:], c[-20:], o[-20:], h[-20:], l[-20:]
        vol_spike_bull_pct = round(float(np.mean((v_win >= (float(np.mean(v_win)) + 1.5 * float(np.std(v_win)))) & (((c_win - o_win) / np.maximum(h_win - l_win, 1e-4)) >= 0.55))) * 100.0, 1)
    else:
        vol_spike_bull_pct = 0.0
    rvol = compute_intraday_cumulative_rvol(df, daily_df=daily_df)
    yz_vol = float(real_daily_yz_vol) if (real_daily_yz_vol is not None and real_daily_yz_vol > 0) else 0.30
    surge_score = int(np.clip(30.0 + min(rvol, 4.0) * 15.0 + min(news_hits, 5) * 4.5 + abs(rets[-1]) * 180.0, 10, 99))
    return {
        "rsi": round(rsi, 1), "vpin": round(vpin, 2), "cvar95": round(cvar, 2), "cvar99": round(cvar, 2),
        "yz_vol": yz_vol, "eff_pct": eff_pct, "payoff": payoff, "rvol": rvol, "news_hits": news_hits,
        "surge_attention_score": surge_score, "bb_exp_ratio": bb_exp_ratio, "vol_spike_bull_pct": vol_spike_bull_pct,
        "upper_wick_pressure": upper_wick_pressure, "lower_wick_support": lower_wick_support,
    }


def compute_style_tp_sl_deltas(ref_px: float, atrv: float, is_short: bool, style: str, combat_prof: dict, full_code: str, recent_lows: np.ndarray = None, recent_highs: np.ndarray = None) -> tuple:
    spec = get_style_spec(style)
    sl_mult, tp_mult = float(combat_prof.get("sl_mult", 1.0)), float(combat_prof.get("tp_mult", 1.0))
    tick = get_tse_tick_step(ref_px, full_code)
    if spec["tf"] == "1d":
        atr_sl = atrv * float(spec["atr_sl_mult"]) * sl_mult
        raw_sl = max(atr_sl, max(0.0, (ref_px - float(np.min(recent_lows))) + tick)) if (recent_lows is not None and len(recent_lows) > 0) else atr_sl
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
    if max_affordable < 1:
        max_affordable = int((cap_eff * earnings_mult) // max(cv, 1e-4))
    if max_affordable < 1:
        max_affordable = max_strict
    is_odd_lot, odd_lot_blocked = False, False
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
                        final_shares, is_odd_lot = min(capped_shares, max_strict), True
                    else:
                        final_shares, is_odd_lot, odd_lot_blocked = 0, False, True
            else:
                if allow_odd_lot:
                    final_shares, is_odd_lot = capped_shares, True
                else:
                    final_shares, is_odd_lot, odd_lot_blocked = 0, False, True
        else:
            final_shares = min(capped_shares, max_strict)
    return {
        "currency": "JPY" if is_jp else "USD", "shares": final_shares,
        "position_value": final_shares * cv, "position_value_native": final_shares * cv,
        "risk_amount": rm, "risk_amount_native": rm,
        "is_odd_lot": is_odd_lot, "odd_lot_blocked": odd_lot_blocked,
        "usdjpy_used": round(fx_rate, 2),
        "over_risk_warning": bool(final_shares * risk_per_share > rm * 1.02),
        "unit_risk_exceeded": bool(is_jp and 100 * risk_per_share > rm),
    }


def compute_directional_edges(ofi_z: float, rsi: float, prev_trend_weak: bool, hurst: float, upper_wick_pressure: float, lower_wick_support: float, rel_news_title: str = "", rs_alpha: float = 0.0, below_vwap: bool = False, daily_ctx: dict = None, macro_10y: dict = None, cv: float = 0.0) -> tuple:
    bull_edge = ofi_z * 18.0 + (lower_wick_support - upper_wick_pressure) * 0.4 + (hurst - 0.5) * 40.0 * (1.0 if not prev_trend_weak else -0.5)
    bear_edge = (-ofi_z) * 18.0 + (upper_wick_pressure - lower_wick_support) * 0.45 + (12.0 if prev_trend_weak else 0.0) + max(0.0, rsi - 62.0) * 1.1
    if rs_alpha > 0.5:
        bull_edge += min((rs_alpha - 0.5) * 4.5 + 4.0, 18.0)
    elif rs_alpha < -0.5:
        bear_edge += min((abs(rs_alpha) - 0.5) * 4.5 + 4.0, 18.0)
    d_ctx, m10 = daily_ctx or {}, macro_10y or {}
    poc_10y = float(m10.get("poc_10y_price", 0.0))
    above_10y_poc = bool(poc_10y <= 0.0 or cv <= 0.0 or cv >= poc_10y * 0.995)
    below_10y_poc = bool(poc_10y > 0.0 and cv > 0.0 and cv < poc_10y * 0.990)
    if d_ctx.get("bull_po"):
        bull_edge += 11.0
        if above_10y_poc:
            bull_edge += 7.0
            bear_edge -= 14.0
    elif d_ctx.get("bear_po"):
        bear_edge += 13.0
        if below_10y_poc:
            bear_edge += 7.0
            bull_edge -= 10.0
    else:
        ma25_v, ma75_v, macd_h, pos_52w = float(d_ctx.get("ma25", 0.0)), float(d_ctx.get("ma75", 0.0)), float(d_ctx.get("macd_hist", 0.0)), float(d_ctx.get("pos_52w_pct", 50.0))
        if ma25_v > 0 and cv > 0:
            if cv >= ma25_v and d_ctx.get("ma25_slope_up", True):
                bull_edge += 6.5
            elif cv < ma25_v and (ma75_v <= 0 or cv < ma75_v):
                bear_edge += 8.5
        if macd_h > 0:
            bull_edge += 4.5
        elif macd_h < 0:
            bear_edge += 5.0
        if pos_52w >= 88.0:
            bull_edge += 5.0
        elif pos_52w <= 22.0 and below_10y_poc:
            bear_edge += 4.5
    if m10.get("has_data"):
        if above_10y_poc and m10.get("ma200w_dev_pct", 0.0) >= 0.0:
            bull_edge += 5.0
        elif below_10y_poc and m10.get("ma200w_dev_pct", 0.0) < -3.0:
            bear_edge += 6.0
    if rel_news_title:
        if _has_bearish_news_keyword(rel_news_title):
            bear_edge += 18.0
        elif below_vwap and upper_wick_pressure >= 35.0:
            bear_edge += 15.0
        else:
            bull_edge += 15.0
            bear_edge -= 20.0
    return round(float(bull_edge), 2), round(float(bear_edge), 2)
# === quant_engine.py PART 2/3 END ===
# === quant_engine.py PART 3/3 START ===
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
            macro_risk_off, macro_note = True, f" / ⚠️指数リスクオフ減点(-1: 先物{nk_d:+.1f}%/SP{sp_d:+.1f}%, RSα={rs_alpha:+.1f}%<1.5%)"
    earnings_penalty = 1 if (earnings_days_left is not None and 0 <= int(earnings_days_left) <= 3) else 0
    earnings_note = f" / ⚠️決算跨ぎ減点(-1: 残り{int(earnings_days_left)}日・建玉半減)" if earnings_penalty else ""
    vwap_2s_penalty = 1 if ((not is_short) and vwap_over_2sigma) else 0
    vwap_2s_note = " / ⚠️VWAP+2σ過熱減点(-1: 高値掴み警戒)" if vwap_2s_penalty else ""
    lim_penalty = 1 if ((not is_short) and limit_up_tight) else 0
    lim_note = " / ⚠️ストップ高張り付き減点(-1: 上値余地1.5%未満)" if lim_penalty else ""
    exec_score = max(0, raw_exec_score - (1 if macro_risk_off else 0) - earnings_penalty - vwap_2s_penalty - lim_penalty)
    exec_grade = "🟢 Grade-A: 即時執行適格（3階層MTF全5条件クリア）" if exec_score >= 5 else ("🔵 Grade-B: 標準執行（基準厳守）" if exec_score == 4 else "🟡 Grade-C: 様子見・押し目/戻り待機（厳選フィルタ/MTF注意）")
    wick_tag = f"下ヒゲ支持({lower_wick_support:.0f}<45)={'OK' if cond5_wick else 'NG(底堅い)'}" if is_short else f"上ヒゲ拒絶({upper_wick_pressure:.0f}<45)={'OK' if cond5_wick else 'NG(寄り天警戒)'}"
    return exec_score, exec_grade, f"3階層MTF(10Y/1D/5m)={'OK' if cond1_mtf else 'NG'} / 効率性ER({eff_pct}%)={'OK' if cond2_er else 'NG'} / 優位差({abs(bull_edge-bear_edge):.1f}pt)={'OK' if cond3_spread else 'NG'} / 時間帯RVOL({rvol}x)={'OK' if cond4_rvol else 'NG'} / {wick_tag}{macro_note}{earnings_note}{vwap_2s_note}{lim_note}"


def determine_tactic_classification(full_code: str, genre: str, ofi_z: float, vpin: float, rsi: float, pgap: float, expect_pct: float, prev_trend_weak: bool, qm: dict, ms: dict, rel_news_title: str = "", style: str = "", upper_wick_pressure: float = 0.0, lower_wick_support: float = 0.0, cv: float = 0.0, vwap_today: float = 0.0, rs_alpha: float = 0.0, daily_ctx: dict = None, macro_10y: dict = None) -> str:
    spec = get_style_spec(style)
    is_jp_t3 = is_jp_tier3_short_restricted(full_code, genre)
    hurst = float(ms.get("hurst", 0.50))
    has_vwap = (cv > 0.0 and vwap_today > 0.0)
    below_vwap = bool(has_vwap and (cv < vwap_today))
    d_ctx, m10 = daily_ctx or {}, macro_10y or {}
    poc_10y, ma25_v, ma25_slope_up = float(m10.get("poc_10y_price", 0.0)), float(d_ctx.get("ma25", 0.0)), bool(d_ctx.get("ma25_slope_up", True))
    daily_clear_downtrend = bool(ma25_v > 0 and cv > 0 and (cv < ma25_v) and (not ma25_slope_up))
    strong_daily_weekly_bull = bool(d_ctx.get("bull_po", False) and (poc_10y <= 0.0 or cv <= 0.0 or cv >= poc_10y))
    if spec["allow_short"] and (not is_jp_t3) and (not (expect_pct >= 72.0 and (not daily_clear_downtrend))):
        bull_edge, bear_edge = compute_directional_edges(ofi_z, rsi, prev_trend_weak, hurst, upper_wick_pressure, lower_wick_support, rel_news_title=rel_news_title, rs_alpha=rs_alpha, below_vwap=below_vwap, daily_ctx=d_ctx, macro_10y=m10, cv=cv)
        if ((not has_vwap) or (cv < vwap_today)) and ofi_z <= -0.35 and (bear_edge >= bull_edge + 6.0) and bear_edge >= 14.0:
            return "Type-S1"
        if not strong_daily_weekly_bull:
            strong_bandwalk = bool(hurst >= 0.56 and ((not has_vwap) or (cv > vwap_today * 1.002)) and (lower_wick_support > upper_wick_pressure))
            if not strong_bandwalk and rsi >= 66.0 and upper_wick_pressure >= 38.0 and ((ofi_z <= 0.10) or (has_vwap and cv <= vwap_today * 1.003)) and (bear_edge >= bull_edge + 3.0) and bear_edge >= 11.0:
                return "Type-S2"
    if daily_clear_downtrend or expect_pct < 50.0:
        return "Type-E"
    is_good_news = bool(rel_news_title) and (not _has_bearish_news_keyword(rel_news_title)) and not (below_vwap and upper_wick_pressure >= 35.0)
    if is_good_news or ofi_z >= 0.55 or strong_daily_weekly_bull:
        return "Type-A"
    if pgap >= 0.8 or rsi >= 60.0 or d_ctx.get("is_52w_break", False):
        return "Type-B"
    if ms.get("kyle_stealth", 0) >= 56.0 or hurst >= 0.53:
        return "Type-C"
    if qm.get("q_tunnel", 0) >= 60.0:
        return "Type-D"
    return "Type-E"


def parse_hhmm_to_minutes(hm_str: str):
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


def build_historical_daily_slice_ctx(df_daily_clean: pd.DataFrame, prev_d: str, fallback_close: float, full_code: str = "", df_weekly_clean: pd.DataFrame = None) -> dict:
    default_ctx = {"ma5": fallback_close, "ma25": fallback_close, "ma75": fallback_close, "ma200": fallback_close, "ma25_slope_up": True, "bull_po": False, "bear_po": False, "macd_hist": 0.0, "pos_52w_pct": 50.0, "daily_atr14": fallback_close * 0.015, "prev_trend_weak": False, "poc_10y_price": 0.0, "pos_10y_pct": 50.0, "ma200w_dev_pct": 0.0, "hvn_wall_price": 0.0, "daily_trend_score": 50.0, "long_10y_score": 50.0, "has_data": False}
    if df_daily_clean is None or df_daily_clean.empty:
        return default_ctx
    d_arr = df_daily_clean["_d_str"].to_numpy()
    pos_d = int(np.searchsorted(d_arr, prev_d, side="right"))
    if pos_d <= 0:
        return default_ctx
    sub = df_daily_clean.iloc[:pos_d]
    h, l, c = [np.asarray(sub[col].values, dtype=float).reshape(-1) for col in ["High", "Low", "Close"]]
    v = np.asarray(sub["Volume"].values, dtype=float).reshape(-1) if "Volume" in sub.columns else np.ones_like(c)
    px = float(c[-1])
    ma5, ma25, ma75, ma200 = [float(np.mean(c[-min(k, len(c)):])) for k in (5, 25, 75, 200)]
    ma25_slope_up = bool(ma25 >= (float(np.mean(c[-min(30, len(c)):-5])) if len(c) >= 10 else ma25))
    bull_po = bool((px > ma5 > ma25 > ma75) and ma25_slope_up)
    bear_po = bool((px < ma5 < ma25 < ma75) and (not ma25_slope_up))
    c_s = pd.Series(c)
    macd_s = c_s.ewm(span=12, adjust=False).mean() - c_s.ewm(span=26, adjust=False).mean()
    macd_hist = float((macd_s - macd_s.ewm(span=9, adjust=False).mean()).iloc[-1])
    n_52w = min(252, len(c))
    hi_52w, lo_52w = float(np.max(h[-n_52w:])), float(np.min(l[-n_52w:]))
    pos_52w_pct = float(np.clip(((px - lo_52w) / max(hi_52w - lo_52w, 1e-4)) * 100.0, 0.0, 100.0))

    h_vp, l_vp, c_vp, v_vp = h[-n_52w:], l[-n_52w:], c[-n_52w:], np.maximum(v[-n_52w:], 1.0)
    vp_bins = np.linspace(lo_52w, hi_52w + 1e-4, 21)
    vp_hist = np.bincount(np.clip(np.digitize((h_vp + l_vp + c_vp) / 3.0, vp_bins) - 1, 0, 19), weights=v_vp, minlength=20)
    vp_mean_vol = max(float(np.mean(vp_hist)), 1e-8)
    above_bin_indices = [bi for bi in range(20) if vp_bins[bi + 1] >= px * 1.01 and vp_bins[bi] <= px * 1.06]
    hvn_wall_price = 0.0
    if above_bin_indices:
        hvn_candidates = [bi for bi in above_bin_indices if float(vp_hist[bi]) >= vp_mean_vol * 1.8]
        if hvn_candidates:
            raw_wall = max(float(vp_bins[min(hvn_candidates)]), px * 1.005)
            hvn_wall_price = round_to_tse_tick(raw_wall, full_code, "nearest") if full_code else raw_wall

    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    daily_atr14 = max(float(np.mean(tr[-min(14, len(tr)):])), px * 0.0115)
    prev_trend_weak = bool(px < ma25 * 0.992) if len(c) >= 5 else False

    try:
        prev_d_minus_7 = (datetime.strptime(prev_d[:10], "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")
    except Exception:
        prev_d_minus_7 = prev_d
    w_sub = None
    if df_weekly_clean is not None and not df_weekly_clean.empty and "_w_str" in df_weekly_clean.columns:
        pos_w = int(np.searchsorted(df_weekly_clean["_w_str"].to_numpy(), prev_d_minus_7, side="right"))
        if pos_w > 0:
            w_sub = df_weekly_clean.iloc[:pos_w]
    if w_sub is not None and len(w_sub) >= 4:
        wh, wl, wc = [np.asarray(w_sub[col].values, dtype=float).reshape(-1) for col in ["High", "Low", "Close"]]
        wv = np.asarray(w_sub["Volume"].values, dtype=float).reshape(-1) if "Volume" in w_sub.columns else np.ones_like(wc)
        hi_10y, lo_10y = float(np.max(wh)), float(np.min(wl))
        pos_10y_pct = float(np.clip(((px - lo_10y) / max(hi_10y - lo_10y, 1e-4)) * 100.0, 0.0, 100.0))
        bins = np.linspace(lo_10y, hi_10y + 1e-4, 16)
        vol_profile = np.bincount(np.clip(np.digitize((wh + wl + wc) / 3.0, bins) - 1, 0, 14), weights=np.maximum(wv, 1.0), minlength=15)
        poc_raw = float((bins[int(np.argmax(vol_profile))] + bins[int(np.argmax(vol_profile)) + 1]) * 0.5)
        poc_10y_price = round_to_tse_tick(poc_raw, full_code, "nearest") if full_code else poc_raw
        ma200w = float(np.mean(wc[-min(200, len(wc)):]))
        ma200w_dev_pct = float(((px - ma200w) / max(ma200w, 1e-4)) * 100.0)
    else:
        hi_hist, lo_hist = float(np.max(h)), float(np.min(l))
        pos_10y_pct = float(np.clip(((px - lo_hist) / max(hi_hist - lo_hist, 1e-4)) * 100.0, 0.0, 100.0))
        bins = np.linspace(lo_hist, hi_hist + 1e-4, 16)
        vol_profile = np.bincount(np.clip(np.digitize((h + l + c) / 3.0, bins) - 1, 0, 14), weights=np.maximum(v, 1.0), minlength=15)
        poc_raw = float((bins[int(np.argmax(vol_profile))] + bins[int(np.argmax(vol_profile)) + 1]) * 0.5)
        poc_10y_price = round_to_tse_tick(poc_raw, full_code, "nearest") if full_code else poc_raw
        ma200w_dev_pct = float(((px - ma200) / max(ma200, 1e-4)) * 100.0)

    po_pts_s = 16.0 if bull_po else (-16.0 if bear_po else (8.0 if (px >= ma25 and ma25_slope_up) else (-7.0 if px < ma25 else 0.0)))
    daily_trend_score_s = float(np.clip(50.0 + po_pts_s + (4.0 if macd_hist > 0 else -3.0) + (10.0 if pos_52w_pct >= 88.0 else (5.0 if pos_52w_pct >= 65.0 else (-6.0 if pos_52w_pct <= 22.0 else 0.0))) + (6.0 if px >= ma200 else -5.0), 10.0, 99.0))
    long_10y_score_s = float(np.clip(48.0 + (10.0 if (poc_10y_price <= 0.0 or px >= poc_10y_price) else -6.0) + (14.0 if pos_10y_pct >= 88.0 else (8.0 if pos_10y_pct >= 65.0 else (10.0 if (pos_10y_pct <= 28.0 and (poc_10y_price <= 0.0 or px >= poc_10y_price * 0.96)) else 0.0))) + (8.0 if ma200w_dev_pct >= 0.0 else -6.0), 10.0, 99.0))
    return {
        "ma5": ma5, "ma25": ma25, "ma75": ma75, "ma200": ma200, "ma25_slope_up": ma25_slope_up,
        "bull_po": bull_po, "bear_po": bear_po, "macd_hist": macd_hist, "pos_52w_pct": pos_52w_pct,
        "daily_atr14": daily_atr14, "prev_trend_weak": prev_trend_weak, "poc_10y_price": poc_10y_price,
        "pos_10y_pct": pos_10y_pct, "ma200w_dev_pct": ma200w_dev_pct, "hvn_wall_price": hvn_wall_price,
        "daily_trend_score": daily_trend_score_s, "long_10y_score": long_10y_score_s, "has_data": True,
    }


def compute_universe_portfolio_wf(evaluated_all: list) -> dict:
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
    exp_r = float(np.mean(all_r))
    gw = sum(r for r in all_r if r > 0.0)
    gl = abs(sum(r for r in all_r if r < 0.0))
    pf_r = round(gw / gl, 2) if gl > 0.0 else (99.9 if gw > 0.0 else 0.0)
    cum, peak, max_dd_r = 0.0, 0.0, 0.0
    for r in all_r:
        cum += r
        peak = max(peak, cum)
        max_dd_r = max(max_dd_r, peak - cum)
    std_r = max(float(np.std(all_r, ddof=1)) if n_tr >= 2 else 1.0, 1e-4)
    dn_sq = [min(0.0, r) ** 2 for r in all_r]
    return {
        "n_trades": n_tr, "win_rate_pct": round((wins / n_tr) * 100.0, 1),
        "expectancy_r": round(exp_r, 3), "pf_r": pf_r, "total_r": round(cum, 2),
        "max_dd_r": round(max_dd_r, 2), "sharpe_r": round(exp_r / std_r, 2),
        "sortino_r": round(exp_r / max(math.sqrt(float(np.mean(dn_sq))), 1e-4), 2),
        "calmar_r": round(cum / max(max_dd_r, 0.25), 2),
    }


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
        out.append({"genre": g, "count": len(items), "avg_rs30": avg_rs30, "avg_rvol": avg_rvol, "avg_ofi": avg_ofi, "flow_score": round(avg_rs30 * 12.0 + avg_ofi * 15.0 + (avg_rvol - 1.0) * 10.0, 1)})
    out.sort(key=lambda x: x["flow_score"], reverse=True)
    return out
# === quant_engine.py PART 3/3 END ===
