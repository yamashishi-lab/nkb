# === moomoo_client.py PART 1/1 START ===
import base64
import email.utils
import hashlib
import json
import math
import re
import secrets
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

try:
    import streamlit as st
except Exception:
    st = None

import storage_kv

JST = timezone(timedelta(hours=9))


def now_jst() -> datetime:
    return datetime.now(JST)


def now_market(is_jp: bool) -> datetime:
    if is_jp:
        return now_jst()
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("America/New_York"))
        except Exception:
            pass
    return datetime.now(timezone(timedelta(hours=-5)))


_MM_DIAG_LOCK = threading.RLock()
_MM_DIAG_LOG = {}

_MM_CB_LOCK = threading.RLock()
_MM_CB_UNTIL = {}

_MM_PRIV_KEY_CACHE = {}

_MM_CFG_LOCK = threading.RLock()
_MM_CFG_CACHE = {"ts": 0.0, "cfg": None}
_MM_CFG_TTL_SEC = 10.0

_CLEAR_HOOKS_LOCK = threading.RLock()
_CACHE_CLEAR_HOOKS = []


def register_cache_clear_hook(fn) -> None:
    if not callable(fn):
        return
    with _CLEAR_HOOKS_LOCK:
        if fn not in _CACHE_CLEAR_HOOKS:
            _CACHE_CLEAR_HOOKS.append(fn)


def is_mm_ok_code(c_val) -> bool:
    if c_val is None:
        return True
    s = str(c_val).strip().upper()
    return s in ("0", "200", "OK", "")


def normalize_mm_cb_key(path: str) -> str:
    p_raw = str(path or "").strip()
    if not p_raw:
        return ""
    return re.sub(r"/api/v1\.0/quote/(?:US|JP|HK)\.[^/]+/", "/api/v1.0/quote/{sym}/", p_raw)


def mm_cb_is_open(path: str) -> bool:
    p_key = normalize_mm_cb_key(path)
    if not p_key:
        return False
    now_t = time.time()
    with _MM_CB_LOCK:
        until_t = float(_MM_CB_UNTIL.get(p_key, 0.0))
        if until_t > now_t:
            return True
        if p_key in _MM_CB_UNTIL:
            del _MM_CB_UNTIL[p_key]
    return False


def mm_cb_trip(path: str, seconds: float) -> None:
    p_key = normalize_mm_cb_key(path)
    if not p_key:
        return
    with _MM_CB_LOCK:
        _MM_CB_UNTIL[p_key] = time.time() + float(seconds)


def mm_cb_clear() -> None:
    with _MM_CB_LOCK:
        _MM_CB_UNTIL.clear()


def get_moomoo_cb_snapshot() -> dict:
    now_t = time.time()
    with _MM_CB_LOCK:
        return {k: max(0, int(v - now_t)) for k, v in _MM_CB_UNTIL.items() if v > now_t}


def record_moomoo_diag(key: str, ok: bool, detail: str) -> None:
    with _MM_DIAG_LOCK:
        _MM_DIAG_LOG[str(key)] = {
            "ok": bool(ok),
            "detail": str(detail or "")[:180],
            "time": now_jst().strftime("%H:%M:%S"),
        }


def get_moomoo_diag_snapshot() -> dict:
    with _MM_DIAG_LOCK:
        return dict(_MM_DIAG_LOG)


def _st_cache_data(ttl: int):
    if st is not None and hasattr(st, "cache_data"):
        return st.cache_data(ttl=ttl)

    def _decorator(fn):
        def _clear_noop():
            return None

        fn.clear = _clear_noop
        return fn

    return _decorator


def load_moomoo_cfg(force_fresh: bool = False) -> dict:
    now_t = time.time()
    if not force_fresh:
        with _MM_CFG_LOCK:
            cached = _MM_CFG_CACHE.get("cfg")
            if isinstance(cached, dict) and (now_t - float(_MM_CFG_CACHE.get("ts", 0.0))) < _MM_CFG_TTL_SEC:
                return dict(cached)
    raw = storage_kv.db_get_fresh("moomoo_cfg", {}) if force_fresh else storage_kv.db_get("moomoo_cfg", {})
    if not isinstance(raw, dict):
        raw = {}
    app_key = storage_kv.decrypt_generic_secret(raw.get("enc_app_key", ""))
    if not app_key:
        app_key = storage_kv.safe_get_env_or_secret("MOOMOO_APP_KEY")
    priv_key = storage_kv.decrypt_generic_secret(raw.get("enc_private_key", ""))
    if not priv_key:
        priv_key = storage_kv.safe_get_env_or_secret("MOOMOO_PRIVATE_KEY")
    priv_key = str(priv_key or "").replace("\\n", "\n").strip()
    jp_rt = bool(raw.get("jp_realtime_enabled", False))
    if not jp_rt:
        env_jp = storage_kv.safe_get_env_or_secret("MOOMOO_JP_REALTIME").lower()
        jp_rt = env_jp in ("1", "true", "yes", "on")
    base_url = str(raw.get("base_url") or storage_kv.safe_get_env_or_secret("MOOMOO_BASE_URL") or "https://webapi.moomoo.com").strip().rstrip("/")
    cfg_out = {
        "app_key": str(app_key or "").strip(),
        "private_key": priv_key,
        "jp_realtime_enabled": jp_rt,
        "base_url": base_url,
        "auto_trade_reserved": True,
    }
    with _MM_CFG_LOCK:
        _MM_CFG_CACHE["ts"] = now_t
        _MM_CFG_CACHE["cfg"] = dict(cfg_out)
    return cfg_out


def clear_all_moomoo_caches() -> None:
    with _MM_CFG_LOCK:
        _MM_CFG_CACHE["ts"] = 0.0
        _MM_CFG_CACHE["cfg"] = None
    with storage_kv._SECRET_CACHE_LOCK:
        _MM_PRIV_KEY_CACHE.clear()
    storage_kv.clear_decrypt_cache()
    mm_cb_clear()
    storage_kv.pop_mem_cache("moomoo_cfg")
    for fn_obj in (
        fetch_moomoo_snapshots_batch,
        fetch_moomoo_snapshot,
        fetch_moomoo_capital_distribution,
        fetch_moomoo_orderbook,
        fetch_moomoo_ticker_cvd,
        fetch_moomoo_option_summary,
        fetch_moomoo_market_state,
        fetch_moomoo_screener_movers,
        fetch_moomoo_market_earnings_days_map,
    ):
        if fn_obj is not None and hasattr(fn_obj, "clear"):
            try:
                fn_obj.clear()
            except Exception:
                pass
    with _CLEAR_HOOKS_LOCK:
        hooks = list(_CACHE_CLEAR_HOOKS)
    for hook in hooks:
        try:
            hook()
        except Exception as e:
            storage_kv.record_err("moomoo_client:clear_hook", e)


def save_moomoo_encrypted(
    app_key: str,
    private_key: str,
    jp_realtime_enabled: bool,
    base_url: str = "https://webapi.moomoo.com",
) -> None:
    clean_ak = str(app_key or "").strip()
    clean_pk = str(private_key or "").replace("\\n", "\n").strip()
    clean_u = str(base_url or "https://webapi.moomoo.com").strip().rstrip("/") or "https://webapi.moomoo.com"
    storage_kv.db_set(
        "moomoo_cfg",
        {
            "enc_app_key": storage_kv.encrypt_secret_str(clean_ak) if clean_ak else "",
            "enc_private_key": storage_kv.encrypt_secret_str(clean_pk) if clean_pk else "",
            "jp_realtime_enabled": bool(jp_realtime_enabled),
            "base_url": clean_u,
            "auto_trade_reserved": True,
        },
        sync_supabase=False,
    )
    clear_all_moomoo_caches()


def to_moomoo_symbol(full_code: str) -> str:
    fc = str(full_code or "").strip().upper()
    if fc.endswith(".T"):
        return f"JP.{fc.replace('.T', '')}"
    return f"US.{fc}"


def from_moomoo_symbol(sym: str) -> str:
    s = str(sym or "").strip().upper()
    if s.startswith("JP."):
        return f"{s.replace('JP.', '')}.T"
    if s.startswith("US."):
        return s.replace("US.", "")
    return s


def can_use_moomoo_rt(full_code: str) -> bool:
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return False
    fc_u = str(full_code or "").strip().upper()
    return (not fc_u.endswith(".T")) or bool(cfg.get("jp_realtime_enabled", False))


def normalize_moomoo_query(query_str: str) -> str:
    q_raw = str(query_str or "").strip().lstrip("?")
    if not q_raw:
        return ""
    pairs = urllib.parse.parse_qsl(q_raw, keep_blank_values=True)
    if not pairs:
        return q_raw
    pairs.sort(key=lambda kv: (kv[0], kv[1]))
    return urllib.parse.urlencode(pairs, quote_via=urllib.parse.quote)


def build_moomoo_signed_headers(
    app_key: str,
    private_key_pem: str,
    method: str,
    path: str,
    query_str: str = "",
    body_bytes: bytes = b"",
    user_agent: str = "YamashishiLab/3.0",
) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    ts_ms = str(int(time.time() * 1000))
    nonce = secrets.token_hex(16)
    method_u = str(method or "GET").upper()
    norm_q = normalize_moomoo_query(query_str)
    body_part = hashlib.sha256(body_bytes).hexdigest().lower() if body_bytes else ""
    signing_str = f"{ts_ms}\n{method_u}\n{path}\n{norm_q}\n{body_part}"

    pem_norm = str(private_key_pem or "").replace("\\n", "\n").strip()
    pem_hash = hashlib.sha256(pem_norm.encode("utf-8")).hexdigest()
    with storage_kv._SECRET_CACHE_LOCK:
        priv = _MM_PRIV_KEY_CACHE.get(pem_hash)
    if priv is None:
        priv = load_pem_private_key(pem_norm.encode("utf-8"), password=None)
        with storage_kv._SECRET_CACHE_LOCK:
            _MM_PRIV_KEY_CACHE[pem_hash] = priv
    if isinstance(priv, Ed25519PrivateKey):
        sig_bytes = priv.sign(signing_str.encode("utf-8"))
    else:
        sig_bytes = priv.sign(signing_str.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())

    return {
        "X-Api-Key": str(app_key).strip(),
        "X-Timestamp": ts_ms,
        "X-Nonce": nonce,
        "Authorization": base64.b64encode(sig_bytes).decode("ascii"),
        "Accept": "application/json",
        "User-Agent": user_agent,
    }


def check_moomoo_payload_error(data: dict) -> tuple:
    if not isinstance(data, dict):
        return False, ""
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
    ret_t = data.get("retType")
    c_val = data.get("code")
    rc_top = data.get("ret_code", data.get("retCode"))
    rc_sub = d_obj.get("ret_code", d_obj.get("retCode"))
    err_top = data.get("error")
    err_sub = d_obj.get("error")
    msg_str = str(
        d_obj.get("ret_msg")
        or d_obj.get("retMsg")
        or data.get("ret_msg")
        or data.get("retMsg")
        or data.get("message")
        or err_sub
        or err_top
        or ""
    ).strip()

    if ret_t is not None and not is_mm_ok_code(ret_t):
        return True, f"retType={ret_t}: {msg_str or str(data)[:120]}"
    if c_val is not None and not is_mm_ok_code(c_val):
        return True, f"code={c_val}: {msg_str or str(data)[:120]}"
    if rc_top is not None and not is_mm_ok_code(rc_top):
        return True, f"ret_code={rc_top}: {msg_str or str(data)[:120]}"
    if rc_sub is not None and not is_mm_ok_code(rc_sub):
        return True, f"ret_code={rc_sub}: {msg_str or str(d_obj)[:120]}"
    if (err_top not in (None, "", 0, False)) or (err_sub not in (None, "", 0, False)):
        return True, f"error: {msg_str or str(err_sub or err_top)[:120]}"
    return False, ""


def moomoo_rest_get(
    path: str,
    query_str: str = "",
    app_key: str = "",
    private_key: str = "",
    base_url: str = "",
    timeout: float = 5.0,
    diag_key: str = "",
) -> dict:
    d_key = diag_key or path
    if mm_cb_is_open(path):
        return {"_mm_error": True, "detail": "サーキットブレーカー一時遮断中"}
    cfg = load_moomoo_cfg()
    ak = (app_key or cfg.get("app_key", "")).strip()
    pk = (private_key or cfg.get("private_key", "")).strip()
    bu = (base_url or cfg.get("base_url", "https://webapi.moomoo.com")).rstrip("/")
    if not ak or not pk:
        record_moomoo_diag(d_key, False, "APIキー未設定")
        return {"_mm_error": True, "detail": "APIキー未設定"}
    norm_q = normalize_moomoo_query(query_str)
    hdrs = build_moomoo_signed_headers(ak, pk, "GET", path, query_str=norm_q)
    full_url = f"{bu}{path}?{norm_q}" if norm_q else f"{bu}{path}"
    try:
        raw_b = storage_kv.http_get_bytes(full_url, headers=hdrs, timeout=timeout)
    except storage_kv.HttpResponseError as he:
        if he.code in (401, 403, 404):
            mm_cb_trip(path, 600.0)
        elif he.code == 429:
            mm_cb_trip(path, 60.0)
        record_moomoo_diag(d_key, False, f"HTTP {he.code}: {he.body[:120] or he.reason}")
        raise
    data = json.loads(raw_b.decode("utf-8", errors="ignore"))
    is_err, err_det = check_moomoo_payload_error(data)
    if is_err:
        record_moomoo_diag(d_key, False, f"APIエラー応答: {err_det[:150]}")
        out_err = dict(data) if isinstance(data, dict) else {}
        out_err["_mm_error"] = True
        out_err["detail"] = err_det
        return out_err
    return data if isinstance(data, dict) else {}


def moomoo_rest_post(
    path: str,
    payload: dict,
    app_key: str = "",
    private_key: str = "",
    base_url: str = "",
    timeout: float = 5.0,
    diag_key: str = "",
) -> dict:
    d_key = diag_key or path
    if mm_cb_is_open(path):
        return {"_mm_error": True, "detail": "サーキットブレーカー一時遮断中"}
    cfg = load_moomoo_cfg()
    ak = (app_key or cfg.get("app_key", "")).strip()
    pk = (private_key or cfg.get("private_key", "")).strip()
    bu = (base_url or cfg.get("base_url", "https://webapi.moomoo.com")).rstrip("/")
    if not ak or not pk:
        record_moomoo_diag(d_key, False, "APIキー未設定")
        return {"_mm_error": True, "detail": "APIキー未設定"}
    body_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    hdrs = build_moomoo_signed_headers(ak, pk, "POST", path, query_str="", body_bytes=body_bytes)
    hdrs["Content-Type"] = "application/json"
    full_url = f"{bu}{path}"
    try:
        _, raw_b = storage_kv.http_post_raw(full_url, body_bytes, headers=hdrs, timeout=timeout)
    except storage_kv.HttpResponseError as he:
        if he.code in (401, 403, 404):
            mm_cb_trip(path, 600.0)
        elif he.code == 429:
            mm_cb_trip(path, 60.0)
        record_moomoo_diag(d_key, False, f"HTTP {he.code}: {he.body[:120] or he.reason}")
        raise
    data = json.loads(raw_b.decode("utf-8", errors="ignore"))
    is_err, err_det = check_moomoo_payload_error(data)
    if is_err:
        record_moomoo_diag(d_key, False, f"APIエラー応答: {err_det[:150]}")
        out_err = dict(data) if isinstance(data, dict) else {}
        out_err["_mm_error"] = True
        out_err["detail"] = err_det
        return out_err
    return data if isinstance(data, dict) else {}


def test_moomoo_readonly_api(app_key: str, private_key: str, base_url: str = "https://webapi.moomoo.com") -> tuple:
    ak = str(app_key or "").strip()
    pk = str(private_key or "").replace("\\n", "\n").strip()
    if not ak or not pk:
        return False, "AppKey ID と Private Key（PEM全文）の両方を入力してください。"
    if "BEGIN PRIVATE KEY" not in pk:
        return False, "Private Key は -----BEGIN PRIVATE KEY----- から -----END PRIVATE KEY----- まで全文を貼り付けてください。"
    mm_cb_clear()
    today_d = now_market(False).date()
    start_s = (today_d - timedelta(days=7)).strftime("%Y-%m-%d")
    end_s = today_d.strftime("%Y-%m-%d")
    try:
        data = moomoo_rest_get(
            "/api/v1.0/quote/trading-days",
            query_str=f"market=US&start={start_s}&end={end_s}",
            app_key=ak,
            private_key=pk,
            base_url=base_url,
            timeout=6.0,
            diag_key="trading_days",
        )
        if isinstance(data, dict) and data.get("_mm_error"):
            return False, f"API応答エラー: {data.get('detail', '')[:160]}"
        code_val = data.get("code", data.get("retType", 0))
        if is_mm_ok_code(code_val) and ("data" in data or "trading_days" in str(data)):
            return True, "moomoo WebAPI (Ed25519署名認証) 接続成功（V1 米国株チャート・情報系利用可能 / 自動売買は保留中）"
        return False, f"API応答エラー: {str(data)[:160]}"
    except storage_kv.HttpResponseError as he:
        return False, f"HTTP {he.code}: {he.body[:140] or he.reason}"
    except Exception as e:
        return False, f"署名または通信例外: {type(e).__name__} ({str(e)[:100]})"


def parse_moomoo_ts_to_market_tz(ts_raw, is_jp: bool):
    if ts_raw is None or ts_raw == "":
        return None
    tz_t = JST if is_jp else (ZoneInfo("America/New_York") if ZoneInfo is not None else timezone(timedelta(hours=-5)))
    dt_obj = None
    if isinstance(ts_raw, (int, float)):
        num_v = float(ts_raw)
        if num_v <= 0:
            return None
        unit_s = "ms" if num_v > 1e12 else "s"
        dt_obj = pd.to_datetime(int(num_v), unit=unit_s, utc=True, errors="coerce")
    else:
        s_val = str(ts_raw).strip()
        if not s_val:
            return None
        if re.fullmatch(r"\d+(\.\d+)?", s_val):
            num_v = float(s_val)
            if num_v <= 0:
                return None
            unit_s = "ms" if num_v > 1e12 else "s"
            dt_obj = pd.to_datetime(int(num_v), unit=unit_s, utc=True, errors="coerce")
        else:
            dt_obj = pd.to_datetime(s_val, errors="coerce")
    if dt_obj is None or pd.isna(dt_obj):
        return None
    if getattr(dt_obj, "tzinfo", None) is None:
        return dt_obj.tz_localize(tz_t)
    return dt_obj.tz_convert(tz_t)


def normalize_5m_df_to_naive_market_tz(df_in, is_jp: bool, is_mm_source: bool = False, ref_yf_df=None):
    if df_in is None or not isinstance(df_in, pd.DataFrame) or df_in.empty:
        return None
    req_cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df_in.columns]
    if len(req_cols) < 5:
        return None
    d_sub = df_in[req_cols].dropna(subset=["Open", "High", "Low", "Close", "Volume"]).copy()
    if d_sub.empty:
        return None
    idx = d_sub.index if isinstance(d_sub.index, pd.DatetimeIndex) else pd.to_datetime(d_sub.index, errors="coerce")
    valid_mask = ~pd.isna(idx)
    d_sub = d_sub.loc[valid_mask]
    idx = idx[valid_mask]
    if len(d_sub) == 0:
        return None
    tz_t = JST if is_jp else (ZoneInfo("America/New_York") if ZoneInfo is not None else timezone(timedelta(hours=-5)))
    if idx.tz is None:
        idx_naive = idx
    else:
        idx_naive = idx.tz_convert(tz_t).tz_localize(None)
    if is_mm_source:
        idx_floored = idx_naive.floor("5min")
        shift_min = None
        if ref_yf_df is not None and not ref_yf_df.empty and "Close" in ref_yf_df.columns:
            maes = {}
            for cand_s in (0, -5):
                idx_cand = idx_floored + pd.Timedelta(minutes=cand_s)
                s_mm_c = pd.Series(d_sub["Close"].values.astype(float), index=idx_cand)
                s_mm_c = s_mm_c[~s_mm_c.index.duplicated(keep="last")]
                common_idx = s_mm_c.index.intersection(ref_yf_df.index)
                if len(common_idx) >= 3:
                    maes[cand_s] = float(np.mean(np.abs(s_mm_c.loc[common_idx].values - ref_yf_df.loc[common_idx, "Close"].values.astype(float))))
            if len(maes) == 2:
                shift_min = -5 if maes[-5] < maes[0] else 0
        if shift_min is None:
            hm_set = set((idx_floored.hour * 60 + idx_floored.minute).tolist())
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
        idx_naive = idx_floored + pd.Timedelta(minutes=shift_min)
    else:
        idx_naive = idx_naive.floor("5min")
    d_sub.index = idx_naive
    return d_sub[~d_sub.index.duplicated(keep="last")].sort_index()


def merge_5m_with_moomoo(df_yf, df_mm, full_code: str, snap_last_price: float = 0.0, is_market_open: bool = False):
    is_jp = str(full_code or "").strip().upper().endswith(".T")
    df_yf_norm = normalize_5m_df_to_naive_market_tz(df_yf, is_jp, is_mm_source=False)
    df_mm_norm = normalize_5m_df_to_naive_market_tz(df_mm, is_jp, is_mm_source=True, ref_yf_df=df_yf_norm)
    if df_yf_norm is None:
        merged = df_mm_norm
    elif df_mm_norm is None:
        merged = df_yf_norm
    else:
        merged = pd.concat([df_yf_norm, df_mm_norm])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()

    if merged is not None and not merged.empty and snap_last_price and float(snap_last_price) > 0:
        if is_market_open and merged.index[-1].strftime("%Y-%m-%d") == now_market(is_jp).strftime("%Y-%m-%d"):
            sp = float(snap_last_price)
            if math.isfinite(sp):
                merged = merged.copy()
                merged.iloc[-1, merged.columns.get_loc("Close")] = sp
                merged.iloc[-1, merged.columns.get_loc("High")] = max(float(merged.iloc[-1]["High"]), sp)
                merged.iloc[-1, merged.columns.get_loc("Low")] = min(float(merged.iloc[-1]["Low"]), sp)
    return merged


def fetch_moomoo_quote_klines(full_code: str, interval: str = "5m", count: int = 120):
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        record_moomoo_diag(f"kline_{interval}", False, "APIキー未設定")
        return None
    is_jp = str(full_code).strip().upper().endswith(".T")
    if is_jp and not cfg.get("jp_realtime_enabled", False):
        record_moomoo_diag(f"kline_{interval}", False, "日本株RT設定OFFのためスキップ")
        return None
    sym = to_moomoo_symbol(full_code)
    ktype = 1 if interval == "1m" else (2 if interval == "1d" else 6)
    num_clamped = min(max(int(count), 10), 370)
    end_s = (now_market(is_jp) + timedelta(days=1)).strftime("%Y-%m-%d")
    path = f"/api/v1.0/quote/{sym}/history-kline"
    q_str = f"end={end_s}&ktype={ktype}&num={num_clamped}"
    try:
        data = moomoo_rest_get(path, query_str=q_str, timeout=4.5, diag_key=f"kline_{interval}")
        if not isinstance(data, dict) or data.get("_mm_error"):
            return None
        d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
        klist = d_obj.get("kline_list") or d_obj.get("klineList") or d_obj.get("list") or data.get("kline_list") or data.get("klineList") or []
        if not isinstance(klist, list) or len(klist) < 5:
            record_moomoo_diag(f"kline_{interval}", False, f"データ不足 ({sym}: {len(klist) if isinstance(klist, list) else 0}本)")
            return None
        vol_prec = int(d_obj.get("volume_precision") or d_obj.get("volumePrecision") or 0)
        vol_div = float(10 ** vol_prec) if vol_prec > 0 else 1.0
        rows, idx_list = [], []
        for item in klist:
            if not isinstance(item, dict):
                continue
            ts_raw = (
                item.get("time")
                if item.get("time") is not None
                else (
                    item.get("time_key")
                    if item.get("time_key") is not None
                    else (item.get("timeKey") if item.get("timeKey") is not None else item.get("timestamp"))
                )
            )
            dt_obj = parse_moomoo_ts_to_market_tz(ts_raw, is_jp)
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
            record_moomoo_diag(f"kline_{interval}", False, f"有効足不足 ({sym}: {len(rows)}本)")
            return None
        df_mm = pd.DataFrame(rows, index=pd.DatetimeIndex(idx_list))
        df_mm = df_mm[~df_mm.index.duplicated(keep="last")].sort_index()
        record_moomoo_diag(f"kline_{interval}", True, f"{len(df_mm)}本取得 ({sym})")
        return df_mm
    except storage_kv.HttpResponseError as he:
        record_moomoo_diag(f"kline_{interval}", False, f"HTTP {he.code} ({sym}): {he.body[:120] or he.reason}")
        return None
    except Exception as e:
        record_moomoo_diag(f"kline_{interval}", False, f"{type(e).__name__} ({sym}): {str(e)[:120]}")
        storage_kv.record_err(f"fetch_moomoo_quote_klines:{sym}", e)
        return None


def parse_moomoo_news_pub(pub_raw, out_format: str = "jst"):
    if pub_raw is None or pub_raw == "":
        return ("", "") if out_format == "rfc2822" else ""
    try:
        dt_obj = None
        if isinstance(pub_raw, (int, float)):
            nv = float(pub_raw)
            if nv > 1e9:
                unit_s = "ms" if nv > 1e12 else "s"
                dt_obj = pd.to_datetime(int(nv), unit=unit_s, utc=True, errors="coerce")
        else:
            s_val = str(pub_raw).strip()
            if re.fullmatch(r"\d+(\.\d+)?", s_val):
                nv = float(s_val)
                if nv > 1e9:
                    unit_s = "ms" if nv > 1e12 else "s"
                    dt_obj = pd.to_datetime(int(nv), unit=unit_s, utc=True, errors="coerce")
            else:
                dt_obj = pd.to_datetime(s_val, errors="coerce")
        if dt_obj is not None and not pd.isna(dt_obj):
            dp_utc = dt_obj.tz_localize(timezone.utc) if getattr(dt_obj, "tzinfo", None) is None else dt_obj.tz_convert(timezone.utc)
            if out_format == "rfc2822":
                return email.utils.format_datetime(dp_utc.to_pydatetime()), dp_utc.strftime("%m/%d %H:%M")
            return dp_utc.tz_convert(JST).strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    return ("", str(pub_raw)[:16]) if out_format == "rfc2822" else ""


def _query_moomoo_news_once(kw_str: str, max_items: int, diag_key: str = "news", as_dd_items: bool = False) -> tuple:
    q_str = f"keyword={urllib.parse.quote(str(kw_str))}&limit={int(max_items)}"
    data = moomoo_rest_get("/api/v1.0/news/search", query_str=q_str, timeout=7.0, diag_key=diag_key)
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
        pub_raw_val = None
        for pk in pub_keys:
            if it.get(pk) is not None and str(it.get(pk)).strip() != "":
                pub_raw_val = it.get(pk)
                break
        lnk_s = str(it.get("url") or it.get("link") or "https://www.moomoo.com/").strip()
        if as_dd_items:
            pub_rfc, pub_disp = parse_moomoo_news_pub(pub_raw_val, out_format="rfc2822")
            out.append({
                "title": title,
                "link": lnk_s,
                "source": f"moomoo({it.get('source') or 'Wire'})",
                "pub": pub_disp or "時刻不明",
                "pub_raw": pub_rfc,
                "lang": "EN" if re.search(r"[A-Za-z]{4,}", title) else "JP",
            })
        else:
            pub_s = parse_moomoo_news_pub(pub_raw_val, out_format="jst")
            src_s = str(it.get("source") or it.get("publisher") or "moomoo Wire").strip()
            sum_s = str(it.get("summary") or it.get("abstract") or it.get("content") or title).strip()
            out.append({"title": title, "summary": sum_s, "source": src_s, "link": lnk_s, "pub_date": pub_s})
    return out, False


def fetch_moomoo_search_news(keyword: str, max_items: int = 8, fallback_kw: str = "", diag_key: str = "news", as_dd_items: bool = False) -> list:
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        record_moomoo_diag(diag_key, False, "APIキー未設定")
        return []
    kw1 = str(keyword or "").strip()
    kw2 = str(fallback_kw or "").strip()
    if not kw1 and not kw2:
        return []
    try:
        used_kw = kw1 or kw2
        out, had_err = _query_moomoo_news_once(used_kw, max_items, diag_key=diag_key, as_dd_items=as_dd_items)
        if had_err:
            return []
        if not out and kw1 and kw2 and kw2 != kw1:
            used_kw = kw2
            out, had_err2 = _query_moomoo_news_once(used_kw, max_items, diag_key=diag_key, as_dd_items=as_dd_items)
            if had_err2:
                return []
        record_moomoo_diag(diag_key, True, f"{len(out)}件取得 (kw={used_kw[:24]})")
        return out
    except storage_kv.HttpResponseError as he:
        record_moomoo_diag(diag_key, False, f"HTTP {he.code} (kw={kw1[:18]}): {he.body[:120] or he.reason}")
        return []
    except Exception as e:
        record_moomoo_diag(diag_key, False, f"{type(e).__name__} (kw={kw1[:18]}): {str(e)[:120]}")
        storage_kv.record_err("fetch_moomoo_search_news", e, f"kw={kw1}")
        return []


@_st_cache_data(ttl=3600)
def fetch_moomoo_market_earnings_days_map(market: str, horizon_days: int = 7) -> dict:
    """UTCズレ防止のため now_market(mkt == 'JP').date() を基準に決算日残日数を算出する。"""
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return {}
    mkt = str(market or "US").strip().upper()
    h_days = max(int(horizon_days), 1)
    today_d = now_market(mkt == "JP").date()
    start_s = today_d.strftime("%Y-%m-%d")
    end_s = (today_d + timedelta(days=h_days)).strftime("%Y-%m-%d")
    q_str = f"market={mkt}&start={start_s}&end={end_s}"
    d_key = f"earnings_{mkt}_{h_days}" if h_days != 7 else f"earnings_{mkt}"
    try:
        data = moomoo_rest_get("/api/v1.0/quote/earnings-calendar", query_str=q_str, timeout=4.2, diag_key=d_key)
        if not isinstance(data, dict) or data.get("_mm_error"):
            return {}
        d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
        ev_list = d_obj.get("items") or d_obj.get("list") or d_obj.get("earnings_list") or d_obj.get("earningsList") or data.get("items") or data.get("list") or []
        if not isinstance(ev_list, list):
            record_moomoo_diag(d_key, False, f"応答形式不正 ({mkt})")
            return {}
        out_map = {}
        for ev in ev_list:
            if not isinstance(ev, dict):
                continue
            ev_sym = str(ev.get("symbol") or ev.get("code") or "").strip().upper()
            if not ev_sym:
                continue
            fc_key = from_moomoo_symbol(ev_sym) if ("." in ev_sym) else (f"{ev_sym}.T" if mkt == "JP" and not ev_sym.endswith(".T") else ev_sym)
            d_str = str(ev.get("date") or ev.get("earnings_date") or ev.get("earningsDate") or "")[:10]
            if not d_str:
                continue
            ts = pd.to_datetime(d_str, errors="coerce")
            if ts is None or pd.isna(ts):
                continue
            dt_obj = ts.date()
            diff_d = (dt_obj - today_d).days
            if 0 <= diff_d <= h_days:
                val_days = int(np.busday_count(today_d.isoformat(), dt_obj.isoformat())) if h_days <= 14 else int(diff_d)
                for k_s in (fc_key, ev_sym, ev_sym.replace("US.", "").replace("JP.", "")):
                    if k_s not in out_map or val_days < out_map[k_s]:
                        out_map[k_s] = val_days
        record_moomoo_diag(d_key, True, f"市場一括取得完了 ({mkt}: {len(out_map)}キー)")
        return out_map
    except storage_kv.HttpResponseError as he:
        record_moomoo_diag(d_key, False, f"HTTP {he.code} ({mkt}): {he.body[:120] or he.reason}")
        return {}
    except Exception as e:
        record_moomoo_diag(d_key, False, f"{type(e).__name__} ({mkt}): {str(e)[:120]}")
        return {}


def fetch_moomoo_earnings_days(full_code: str, horizon_days: int = 7):
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return None
    fc_u = str(full_code or "").strip().upper()
    mkt = "JP" if fc_u.endswith(".T") else "US"
    emap = fetch_moomoo_market_earnings_days_map(mkt, horizon_days=horizon_days)
    return emap.get(fc_u)


def _parse_single_snapshot_item(s0: dict, fallback_sym: str = "") -> dict:
    if not isinstance(s0, dict):
        return {}
    sym = str(s0.get("code") or s0.get("symbol") or fallback_sym).strip().upper()

    def _f(k_list):
        for k in k_list:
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
        "prev_close": _f(["prev_close_price", "prevClosePrice", "last_close", "lastClose", "prev_close"]),
        "change_rate": _f(["change_rate", "changeRate", "chg_rate"]),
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
    return {k: v for k, v in out.items() if v is not None}


@_st_cache_data(ttl=25)
def fetch_moomoo_snapshots_batch(codes_tuple: tuple) -> dict:
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return {}
    jp_ok = bool(cfg.get("jp_realtime_enabled", False))
    sym_to_fc = {}
    for raw_c in codes_tuple:
        fc_u = str(raw_c or "").strip().upper()
        if not fc_u:
            continue
        if fc_u.endswith(".T") and not jp_ok:
            continue
        sym_to_fc[to_moomoo_symbol(fc_u)] = fc_u
    if not sym_to_fc:
        return {}
    syms = list(sym_to_fc.keys())
    out_map = {}
    err_chunks = 0
    for i in range(0, len(syms), 50):
        chunk = syms[i:i + 50]
        try:
            data = moomoo_rest_post("/api/v1.0/quote/snapshot", {"code_list": chunk}, timeout=4.2, diag_key="snapshot_batch")
            if not isinstance(data, dict) or data.get("_mm_error"):
                err_chunks += 1
                continue
            d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
            s_list = d_obj.get("snapshot_list") or d_obj.get("snapshotList") or d_obj.get("list") or data.get("snapshot_list") or data.get("snapshotList") or data.get("list") or []
            if isinstance(s_list, list):
                for item in s_list:
                    parsed = _parse_single_snapshot_item(item)
                    sym_k = parsed.get("symbol", "")
                    fc_k = sym_to_fc.get(sym_k) or (from_moomoo_symbol(sym_k) if sym_k else "")
                    if fc_k and parsed:
                        out_map[fc_k] = parsed
            else:
                err_chunks += 1
        except storage_kv.HttpResponseError as he:
            err_chunks += 1
            record_moomoo_diag("snapshot_batch", False, f"HTTP {he.code}: {he.body[:120] or he.reason}")
        except Exception as e:
            err_chunks += 1
            record_moomoo_diag("snapshot_batch", False, f"{type(e).__name__}: {str(e)[:120]}")
    if out_map and err_chunks == 0:
        record_moomoo_diag("snapshot_batch", True, f"一括取得成功 ({len(out_map)}/{len(syms)}銘柄)")
    elif out_map and err_chunks > 0:
        record_moomoo_diag("snapshot_batch", False, f"一部取得成功 ({len(out_map)}/{len(syms)}銘柄 / 失敗{err_chunks}チャンク)")
    elif err_chunks > 0:
        record_moomoo_diag("snapshot_batch", False, f"全チャンク失敗 (0/{len(syms)}銘柄 / 失敗{err_chunks}チャンク)")
    else:
        record_moomoo_diag("snapshot_batch", False, f"スナップショット空応答 (0/{len(syms)}銘柄)")
    return out_map


@_st_cache_data(ttl=25)
def fetch_moomoo_snapshot(full_code: str) -> dict:
    fc_u = str(full_code or "").strip().upper()
    if not fc_u:
        return {}
    res_map = fetch_moomoo_snapshots_batch((fc_u,))
    out = res_map.get(fc_u, {})
    if out:
        record_moomoo_diag("snapshot", True, f"取得成功 ({out.get('symbol', fc_u)}: px={out.get('last_price') or '-'}, turnRate={out.get('turnover_rate') or '-'})")
    return out


@_st_cache_data(ttl=45)
def fetch_moomoo_capital_distribution(full_code: str) -> dict:
    if not can_use_moomoo_rt(full_code):
        return {}
    fc_u = str(full_code or "").strip().upper()
    sym = to_moomoo_symbol(fc_u)
    path = f"/api/v1.0/quote/{sym}/capital-distribution"
    try:
        data = moomoo_rest_get(path, query_str="", timeout=3.8, diag_key="capital_flow")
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
        tot_in = sup_in + big_in + mid_in + sml_in
        tot_out = sup_out + big_out + mid_out + sml_out
        tot_vol = tot_in + tot_out
        if tot_vol <= 0:
            return {}
        big_net = (sup_in + big_in) - (sup_out + big_out)
        big_net_ratio = float(np.clip(big_net / max(tot_vol, 1.0), -1.0, 1.0))
        record_moomoo_diag("capital_flow", True, f"取得成功 ({sym}: 大口純流入={big_net:+,.0f}, 比率={big_net_ratio:+.2f})")
        return {
            "symbol": sym,
            "super_net": sup_in - sup_out,
            "big_net": big_in - big_out,
            "mid_net": mid_in - mid_out,
            "small_net": sml_in - sml_out,
            "inst_net": big_net,
            "inst_net_total": big_net,
            "big_net_ratio": round(big_net_ratio, 4),
            "total_turnover": tot_vol,
        }
    except storage_kv.HttpResponseError as he:
        record_moomoo_diag("capital_flow", False, f"HTTP {he.code} ({sym}): {he.body[:120] or he.reason}")
        return {}
    except Exception as e:
        record_moomoo_diag("capital_flow", False, f"{type(e).__name__} ({sym}): {str(e)[:120]}")
        return {}


@_st_cache_data(ttl=10)
def fetch_moomoo_orderbook(full_code: str) -> dict:
    if not can_use_moomoo_rt(full_code):
        return {}
    sym = to_moomoo_symbol(full_code)
    try:
        data = moomoo_rest_post("/api/v1.0/quote/order-book", {"code": sym, "num": 10}, timeout=3.5, diag_key="orderbook")
    except Exception:
        return {}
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

    record_moomoo_diag("orderbook", True, f"取得成功 ({sym}: OBI={obi:+.2f}, 買厚={bid_share_pct:.0f}%, 売壁={wall_ask_px}, 買支={wall_bid_px})")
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


@_st_cache_data(ttl=10)
def fetch_moomoo_ticker_cvd(full_code: str) -> dict:
    if not can_use_moomoo_rt(full_code):
        return {}
    sym = to_moomoo_symbol(full_code)
    try:
        data = moomoo_rest_get(f"/api/v1.0/quote/{sym}/rt-ticker", query_str="num=300", timeout=3.5, diag_key="ticker_cvd")
    except Exception:
        return {}
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
    tlist = d_obj.get("ticker_list") or d_obj.get("tickerList") or d_obj.get("list") or d_obj.get("items") or []
    if not isinstance(tlist, list) or not tlist:
        if isinstance(d_obj, dict) and (d_obj.get("last_close") is not None or d_obj.get("code")):
            lc_val = d_obj.get("last_close", "-")
            record_moomoo_diag("ticker_cvd", True, f"閉場/ティック待機中 ({sym}: last_close={lc_val})")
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
    record_moomoo_diag("ticker_cvd", True, f"取得成功 ({sym}: 買成行={buy_ratio_pct:.1f}%, CVD={real_cvd:+,.0f}, 大口成行={whale_prints}件)")
    return {
        "symbol": sym,
        "buy_vol": buy_vol,
        "sell_vol": sell_vol,
        "buy_ratio_pct": buy_ratio_pct,
        "real_cvd": round(real_cvd, 1),
        "whale_prints": int(whale_prints),
        "n_ticks": len(vols_arr),
    }


def flatten_option_chain_obj(raw_oc) -> list:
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
                            if st_p is not None:
                                cp.setdefault("strike_price", st_p)
                            if exp_t is not None:
                                cp.setdefault("strike_time", exp_t)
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
                nested = flatten_option_chain_obj(v)
                for item in nested:
                    if re.match(r"^\d{4}-\d{2}-\d{2}", str(k)):
                        item.setdefault("strike_time", str(k)[:10])
                    flat.append(item)
    return flat


@_st_cache_data(ttl=600)
def fetch_moomoo_option_summary(full_code: str, spot_px: float = 0.0) -> dict:
    fc_u = str(full_code or "").strip().upper()
    if fc_u.endswith(".T") or not can_use_moomoo_rt(fc_u):
        return {}
    sym = to_moomoo_symbol(fc_u)
    try:
        data = moomoo_rest_get(f"/api/v1.0/quote/{sym}/option-chain", query_str="", timeout=4.2, diag_key="option_chain")
    except Exception:
        return {}
    if not isinstance(data, dict) or data.get("_mm_error"):
        return {}
    d_obj = data.get("data") if isinstance(data.get("data"), dict) else data
    raw_oc = d_obj.get("option_chain")
    if raw_oc is None:
        raw_oc = d_obj.get("optionChain") or d_obj.get("option_list") or d_obj.get("optionList") or d_obj.get("list") or d_obj.get("items") or []
    olist = flatten_option_chain_obj(raw_oc)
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
            put_vol += v_o
            put_oi += oi_o
        else:
            call_vol += v_o
            call_oi += oi_o
        if st_o > 0:
            strikes_map.setdefault(st_o, {"call_oi": 0.0, "put_oi": 0.0})
            if is_put:
                strikes_map[st_o]["put_oi"] += oi_o
            else:
                strikes_map[st_o]["call_oi"] += oi_o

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

    record_moomoo_diag("option_chain", True, f"取得成功 ({sym}: PCR_V={pcr_vol}, IV={atm_iv}%, MaxPain={max_pain_px})")
    return {
        "symbol": sym,
        "expiration": nearest_exp or "-",
        "pcr_vol": pcr_vol,
        "pcr_oi": pcr_oi,
        "atm_iv": atm_iv,
        "atm_iv_is_atm": bool(atm_iv_is_atm),
        "max_pain_px": round(max_pain_px, 2),
    }


@_st_cache_data(ttl=60)
def fetch_moomoo_market_state() -> dict:
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return {}
    try:
        data = moomoo_rest_post(
            "/api/v1.0/quote/market-state",
            {"code_list": ["US.NVDA", "JP.7203"]},
            timeout=3.5,
            diag_key="market_state",
        )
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
            record_moomoo_diag("market_state", True, f"US={us_st or '-'} / JP={jp_st or '-'}")
            return {"US": us_st, "JP": jp_st}
        return {}
    except storage_kv.HttpResponseError as he:
        record_moomoo_diag("market_state", False, f"HTTP {he.code}: {he.body[:120] or he.reason}")
        return {}
    except Exception as e:
        record_moomoo_diag("market_state", False, f"{type(e).__name__}: {str(e)[:120]}")
        return {}


@_st_cache_data(ttl=240)
def fetch_moomoo_screener_movers(seed_items_for_fallback: tuple = (), excluded_codes: tuple = ()) -> list:
    cfg = load_moomoo_cfg()
    if not cfg.get("app_key") or not cfg.get("private_key"):
        return []
    excluded_set = set(excluded_codes or ())
    out, seen = [], set()
    markets = ["US", "JP"] if cfg.get("jp_realtime_enabled", False) else ["US"]
    us_screener_failed = False
    for mkt in markets:
        try:
            payload = {
                "market": mkt,
                "begin": 0,
                "num": 12,
                "sort_field": "CHANGE_RATE",
                "ascend": False,
                "filter_list": [
                    {"field": "CUR_PRICE", "min": 5.0 if mkt == "US" else 200.0, "max": 100000.0, "is_no_filter": False},
                    {"field": "VOLUME", "min": 500000 if mkt == "US" else 100000, "max": 1e12, "is_no_filter": False},
                ],
            }
            data = moomoo_rest_post("/api/v1.0/quote/stock-screen", payload, timeout=4.2, diag_key=f"stock_screen_{mkt}")
            if not isinstance(data, dict) or data.get("_mm_error"):
                if mkt == "US":
                    us_screener_failed = True
                continue
            d_obj = data.get("data") if isinstance(data.get("data"), dict) else {}
            s_list = d_obj.get("list") or d_obj.get("items") or d_obj.get("stock_list") or d_obj.get("stockList") or data.get("list") or []
            if not isinstance(s_list, list) or not s_list:
                if mkt == "US":
                    us_screener_failed = True
                continue
            added_mkt = 0
            for it in s_list[:10]:
                if not isinstance(it, dict):
                    continue
                raw_sym = str(it.get("symbol") or it.get("code") or "").strip().upper()
                if not raw_sym:
                    continue
                if raw_sym.startswith("JP."):
                    fc = f"{raw_sym.replace('JP.', '')}.T"
                elif raw_sym.startswith("US."):
                    fc = raw_sym.replace("US.", "")
                else:
                    fc = f"{raw_sym}.T" if (mkt == "JP" and not raw_sym.endswith(".T")) else raw_sym
                if fc in seen or fc in excluded_set:
                    continue
                seen.add(fc)
                nm = str(it.get("name") or "").strip() or fc
                mcap_raw = it.get("market_cap") or it.get("total_market_val") or 0.0
                try:
                    mcap_val = float(mcap_raw) if math.isfinite(float(mcap_raw)) else 0.0
                except Exception:
                    mcap_val = 0.0
                genre = "半導体・前工程・検査" if any(k in nm.upper() for k in ("NVDA", "AMD", "AVGO", "TSM", "SEMI", "CHIP")) else ""
                out.append((fc, nm, genre, "moomooスクリーナー急動意発掘", "🐂 moomooスクリーナー", mcap_val))
                added_mkt += 1
            if added_mkt > 0:
                record_moomoo_diag(f"stock_screen_{mkt}", True, f"{added_mkt}件抽出")
            elif mkt == "US":
                us_screener_failed = True
        except storage_kv.HttpResponseError as he:
            if mkt == "US":
                us_screener_failed = True
            record_moomoo_diag(f"stock_screen_{mkt}", False, f"HTTP {he.code}: {he.body[:120] or he.reason}")
        except Exception as e:
            if mkt == "US":
                us_screener_failed = True
            record_moomoo_diag(f"stock_screen_{mkt}", False, f"{type(e).__name__}: {str(e)[:120]}")

    if (us_screener_failed or not any(not x[0].endswith(".T") for x in out)) and seed_items_for_fallback:
        us_seed_items = [it for it in seed_items_for_fallback if not str(it[0]).endswith(".T") and it[0] not in excluded_set]
        us_seed_codes = tuple(it[0] for it in us_seed_items)
        snap_map = fetch_moomoo_snapshots_batch(us_seed_codes)
        if snap_map:
            scored_snaps = []
            for c_u, n_u, g_u, t_u in us_seed_items:
                sp = snap_map.get(c_u)
                if not isinstance(sp, dict):
                    continue
                px_v = float(sp.get("last_price") or 0.0)
                if px_v <= 0:
                    continue
                tr_v = float(sp.get("turnover_rate") or 0.0)
                vol_v = float(sp.get("volume") or 0.0)
                chg_v = float(sp.get("change_rate") or 0.0)
                if chg_v == 0.0 and float(sp.get("prev_close") or 0.0) > 0:
                    pc_v = float(sp["prev_close"])
                    chg_v = ((px_v - pc_v) / pc_v) * 100.0
                rank_sc = tr_v * 12.0 + abs(chg_v) * 4.0 + math.log10(max(vol_v, 1.0)) * 1.5
                scored_snaps.append((rank_sc, (c_u, n_u, g_u, t_u, "🐂 moomooスナップショット選抜", float(sp.get("market_cap") or 0.0))))
            scored_snaps.sort(key=lambda x: x[0], reverse=True)
            fb_added = 0
            for _, tup_item in scored_snaps[:8]:
                if tup_item[0] not in seen:
                    seen.add(tup_item[0])
                    out.append(tup_item)
                    fb_added += 1
            if fb_added > 0:
                record_moomoo_diag("stock_screen_US", True, f"代替スナップショット選抜 {fb_added}件抽出")
    return out[:12]


def probe_moomoo_v1_capabilities(app_key: str = "", private_key: str = "", base_url: str = "") -> list:
    mm_cb_clear()
    cfg = load_moomoo_cfg()
    ak = (app_key or cfg.get("app_key", "")).strip()
    pk = (private_key or cfg.get("private_key", "")).strip()
    bu = (base_url or cfg.get("base_url", "https://webapi.moomoo.com")).rstrip("/")
    if not ak or not pk:
        return [{"name": "認証チェック", "endpoint": "-", "ok": False, "status": "未設定", "detail": "AppKey / Private Key が未入力です"}]
    today_d = now_market(False).date()
    start_s = (today_d - timedelta(days=7)).strftime("%Y-%m-%d")
    end_s = today_d.strftime("%Y-%m-%d")
    end_kline_s = (today_d + timedelta(days=1)).strftime("%Y-%m-%d")
    probes = [
        ("取引日カレンダー", "GET", "/api/v1.0/quote/trading-days", f"market=US&start={start_s}&end={end_s}", None),
        ("K線チャート(5分足)", "GET", "/api/v1.0/quote/US.NVDA/history-kline", f"end={end_kline_s}&ktype=6&num=10", None),
        ("ニュース検索", "GET", "/api/v1.0/news/search", "keyword=NVDA&limit=3", None),
        ("決算カレンダー", "GET", "/api/v1.0/quote/earnings-calendar", f"market=US&start={start_s}&end={end_s}", None),
        ("拡張スナップショット", "POST", "/api/v1.0/quote/snapshot", "", {"code_list": ["US.NVDA"]}),
        ("資金フロー分布(大口)", "GET", "/api/v1.0/quote/US.NVDA/capital-distribution", "", None),
        ("板情報(Order Book)", "POST", "/api/v1.0/quote/order-book", "", {"code": "US.NVDA", "num": 5}),
        ("歩み値(Ticker/CVD)", "GET", "/api/v1.0/quote/US.NVDA/rt-ticker", "num=20", None),
        ("米国株オプションチェーン", "GET", "/api/v1.0/quote/US.NVDA/option-chain", "", None),
    ]
    results = []

    def _run_one(p_item):
        p_name, p_meth, p_path, p_q, p_body = p_item
        try:
            if p_meth == "GET":
                res = moomoo_rest_get(p_path, query_str=p_q, app_key=ak, private_key=pk, base_url=bu, timeout=4.5, diag_key=f"probe_{p_name}")
            else:
                res = moomoo_rest_post(p_path, p_body or {}, app_key=ak, private_key=pk, base_url=bu, timeout=4.5, diag_key=f"probe_{p_name}")
            if isinstance(res, dict) and res.get("_mm_error"):
                return {"name": p_name, "endpoint": p_path, "ok": False, "status": "🟡 APIエラー", "detail": str(res.get("detail", ""))[:100]}
            c_val = res.get("code", res.get("retType", 0)) if isinstance(res, dict) else -1
            if isinstance(res, dict) and res and is_mm_ok_code(c_val):
                d_keys = list((res.get("data") or res).keys())[:4] if isinstance((res.get("data") or res), dict) else ["list"]
                return {"name": p_name, "endpoint": p_path, "ok": True, "status": "🟢 200 OK", "detail": f"応答キー: {', '.join(str(k) for k in d_keys)}"}
            return {"name": p_name, "endpoint": p_path, "ok": False, "status": f"🟡 code={c_val}", "detail": str(res)[:100]}
        except storage_kv.HttpResponseError as he:
            return {"name": p_name, "endpoint": p_path, "ok": False, "status": f"🔴 HTTP {he.code}", "detail": (he.body[:100] or he.reason)}
        except Exception as e:
            return {"name": p_name, "endpoint": p_path, "ok": False, "status": f"🔴 {type(e).__name__}", "detail": str(e)[:100]}

    with ThreadPoolExecutor(max_workers=5) as ex_p:
        futs = [ex_p.submit(_run_one, pi) for pi in probes]
        for f in futs:
            results.append(f.result())
    return results


# === moomoo_client.py PART 1/1 END ===
