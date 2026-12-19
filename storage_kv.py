# === storage_kv.py PART 1/1 START ===
import copy
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import ssl
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

try:
    import streamlit as st
except Exception:
    st = None

try:
    import requests
    from requests.adapters import HTTPAdapter
    _HAS_REQUESTS = True
except Exception:
    requests = None
    HTTPAdapter = None
    _HAS_REQUESTS = False

JST = timezone(timedelta(hours=9))


def _now_jst() -> datetime:
    return datetime.now(JST)


DB_SQLITE_PATH = "yamashishi_core.db"

_DB_LOCK = threading.RLock()
_INDEX_LOCK = threading.RLock()
_MEM_CACHE = {}
_MEM_HASH_CACHE = {}
_SB_WRITE_SEQ = {}
_CONN_LOCAL = threading.local()

_SECRET_CACHE_LOCK = threading.RLock()
_DECRYPT_CACHE = {}
_DECRYPT_CACHE_MAX = 64

SB_STATUS_LOCK = threading.RLock()
SB_STATUS = {"last_ok_at": "", "last_err_at": "", "last_err": ""}
SB_ERR_LAST_LOG = {}

_ERR_HOOK_LOCK = threading.RLock()
_ERROR_LOGGER_FN = None
_FALLBACK_ERR_LOGS = []
_MAX_FALLBACK_ERR_LOGS = 300

_HTTP_SESSION_LOCK = threading.RLock()
_HTTP_SESSION_SINGLETON = None

_SB_WRITER_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="kv_sb_writer")


def set_error_logger(fn) -> None:
    """循環インポートを避けるため、上位アプリからエラーログ関数を登録する。"""
    global _ERROR_LOGGER_FN
    with _ERR_HOOK_LOCK:
        _ERROR_LOGGER_FN = fn


def record_err(mod: str, err: Exception, ctx: str = "") -> None:
    with _ERR_HOOK_LOCK:
        fn = _ERROR_LOGGER_FN
    if callable(fn):
        try:
            fn(mod, err, ctx)
            return
        except Exception:
            pass
    now_s = _now_jst().strftime("%Y-%m-%d %H:%M:%S")
    entry = {
        "id": hashlib.md5(f"{now_s}_{mod}_{err}_{time.time_ns()}".encode("utf-8")).hexdigest()[:8],
        "time": now_s,
        "module": mod,
        "error_type": type(err).__name__,
        "message": str(err),
        "context": ctx,
        "traceback": traceback.format_exc(),
    }
    with _ERR_HOOK_LOCK:
        _FALLBACK_ERR_LOGS.insert(0, entry)
        del _FALLBACK_ERR_LOGS[_MAX_FALLBACK_ERR_LOGS:]


def get_fallback_error_logs() -> list:
    with _ERR_HOOK_LOCK:
        return list(_FALLBACK_ERR_LOGS)


def clear_fallback_error_logs() -> None:
    with _ERR_HOOK_LOCK:
        _FALLBACK_ERR_LOGS.clear()


class HttpResponseError(Exception):
    def __init__(self, code: int, reason: str = "", body: str = ""):
        self.code = int(code)
        self.reason = str(reason)
        self.body = str(body)
        super().__init__(f"HTTP {self.code}: {self.reason}")


def _build_http_session():
    if not _HAS_REQUESTS:
        return None
    sess = requests.Session()
    adapter = HTTPAdapter(pool_connections=32, pool_maxsize=32, max_retries=0)
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    sess.headers.update({"Accept-Encoding": "gzip, deflate", "Connection": "keep-alive"})
    return sess


def get_http_session():
    global _HTTP_SESSION_SINGLETON
    if not _HAS_REQUESTS:
        return None
    if st is not None and hasattr(st, "cache_resource"):
        try:
            return _get_st_cached_http_session()
        except Exception:
            pass
    with _HTTP_SESSION_LOCK:
        if _HTTP_SESSION_SINGLETON is None:
            _HTTP_SESSION_SINGLETON = _build_http_session()
        return _HTTP_SESSION_SINGLETON


if st is not None and hasattr(st, "cache_resource"):
    @st.cache_resource
    def _get_st_cached_http_session():
        return _build_http_session()
else:
    def _get_st_cached_http_session():
        return _build_http_session()


def http_get_bytes(url: str, headers: dict = None, timeout: float = 4.5, max_bytes: int = 0) -> bytes:
    hdrs = dict(headers or {})
    if "User-Agent" not in hdrs:
        hdrs["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    sess = get_http_session()
    if sess is not None:
        if max_bytes > 0:
            with sess.get(url, headers=hdrs, timeout=timeout, stream=True) as resp:
                if resp.status_code >= 400:
                    err_b = ""
                    try:
                        err_b = resp.text[:300]
                    except Exception:
                        pass
                    raise HttpResponseError(resp.status_code, resp.reason, err_b)
                chunks, total = [], 0
                for ch in resp.iter_content(chunk_size=16384):
                    if not ch:
                        continue
                    chunks.append(ch)
                    total += len(ch)
                    if total >= max_bytes:
                        break
                return b"".join(chunks)[:max_bytes]
        else:
            resp = sess.get(url, headers=hdrs, timeout=timeout)
            if resp.status_code >= 400:
                raise HttpResponseError(resp.status_code, resp.reason, (resp.text or "")[:300])
            return resp.content
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            return r.read(max_bytes) if max_bytes > 0 else r.read()
    except urllib.error.HTTPError as he:
        eb = ""
        try:
            eb = he.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        raise HttpResponseError(he.code, str(he.reason), eb)


def http_post_raw(url: str, body_bytes: bytes, headers: dict = None, timeout: float = 10.0) -> tuple:
    hdrs = {"Content-Type": "application/json", "User-Agent": "YamashishiLab/3.0"}
    if headers:
        hdrs.update(headers)
    sess = get_http_session()
    if sess is not None:
        resp = sess.post(url, data=body_bytes, headers=hdrs, timeout=timeout)
        if resp.status_code >= 400:
            raise HttpResponseError(resp.status_code, resp.reason, (resp.text or "")[:300])
        return int(resp.status_code), resp.content
    req = urllib.request.Request(url, data=body_bytes, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            return int(getattr(r, "status", 200)), r.read()
    except urllib.error.HTTPError as he:
        eb = ""
        try:
            eb = he.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        raise HttpResponseError(he.code, str(he.reason), eb)


def http_post_json(url: str, payload: dict, headers: dict = None, timeout: float = 10.0) -> tuple:
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return http_post_raw(url, body_bytes, headers=headers, timeout=timeout)


def safe_get_env_or_secret(k: str) -> str:
    val = os.environ.get(k)
    if val:
        return str(val).strip()
    if st is not None:
        try:
            if hasattr(st, "secrets") and k in st.secrets:
                return str(st.secrets[k]).strip()
        except Exception:
            pass
    return ""


def get_sec_val(env_k: str, fpath: str, gen_fn):
    val = os.environ.get(env_k)
    if not val and st is not None:
        try:
            if hasattr(st, "secrets") and env_k in st.secrets:
                val = st.secrets[env_k]
        except Exception:
            val = None
    if not val:
        if os.path.exists(fpath):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    val = f.read().strip()
            except Exception:
                val = gen_fn()
        else:
            val = gen_fn()
            try:
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write(val)
            except Exception:
                pass
    return str(val or "").strip()


SECRET_KEY_FILE = ".yamashishi_sys_seed.key"


def is_secret_key_persistent() -> bool:
    return bool(safe_get_env_or_secret("SECRET_KEY"))


def get_secret_key() -> str:
    return get_sec_val(
        "SECRET_KEY",
        SECRET_KEY_FILE,
        lambda: hashlib.sha3_512(f"{secrets.token_hex(64)}:{time.time_ns()}".encode("utf-8")).hexdigest(),
    )


def derive_crypto_key(salt: bytes) -> bytes:
    sk = get_secret_key()
    return hashlib.pbkdf2_hmac("sha256", sk.encode("utf-8"), salt, 60000, 32)


def encrypt_secret_str(p: str) -> str:
    if not p:
        return ""
    salt = secrets.token_bytes(16)
    k = derive_crypto_key(salt)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = secrets.token_bytes(12)
        return "enc:" + (salt + nonce + AESGCM(k).encrypt(nonce, p.encode("utf-8"), None)).hex()
    except Exception:
        d = p.encode("utf-8")
        s = hashlib.sha256(k + salt).digest()
        while len(s) < len(d):
            s += hashlib.sha256(s + k).digest()
        xb = bytes([b ^ s[i] for i, b in enumerate(d)])
        return "xor:" + (salt + hmac.new(k, xb, hashlib.sha256).digest()[:16] + xb).hex()


def clear_decrypt_cache() -> None:
    with _SECRET_CACHE_LOCK:
        _DECRYPT_CACHE.clear()


def decrypt_generic_secret(c: str) -> str:
    if not c or not (str(c).startswith("enc:") or str(c).startswith("xor:")):
        return str(c or "").strip()
    c_str = str(c)
    with _SECRET_CACHE_LOCK:
        if c_str in _DECRYPT_CACHE:
            return _DECRYPT_CACHE[c_str]
    try:
        sch, hd = c_str.split(":", 1)
        raw = bytes.fromhex(hd)
        res_str = ""
        if sch == "enc":
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            res_str = AESGCM(derive_crypto_key(raw[:16])).decrypt(raw[16:28], raw[28:], None).decode("utf-8")
        elif sch == "xor":
            salt, mac, xb = raw[:16], raw[16:32], raw[32:]
            k = derive_crypto_key(salt)
            if not hmac.compare_digest(mac, hmac.new(k, xb, hashlib.sha256).digest()[:16]):
                return ""
            s = hashlib.sha256(k + salt).digest()
            while len(s) < len(xb):
                s += hashlib.sha256(s + k).digest()
            res_str = bytes([b ^ s[i] for i, b in enumerate(xb)]).decode("utf-8")
        clean_val = res_str.strip()
        if clean_val:
            with _SECRET_CACHE_LOCK:
                if len(_DECRYPT_CACHE) >= _DECRYPT_CACHE_MAX:
                    _DECRYPT_CACHE.pop(next(iter(_DECRYPT_CACHE)), None)
                _DECRYPT_CACHE[c_str] = clean_val
        return clean_val
    except Exception as e:
        record_err("storage_kv:decrypt_generic_secret", e)
    return ""


def _record_sb_error(op: str, err: Exception) -> None:
    now_s = _now_jst().strftime("%Y-%m-%d %H:%M:%S")
    err_msg = f"{type(err).__name__}: {str(err)[:160]}"
    with SB_STATUS_LOCK:
        SB_STATUS["last_err_at"] = now_s
        SB_STATUS["last_err"] = f"[{op}] {err_msg}"
        last_t = float(SB_ERR_LAST_LOG.get(err_msg, 0.0))
        now_t = time.time()
        should_log = (now_t - last_t) >= 60.0
        if should_log:
            SB_ERR_LAST_LOG[err_msg] = now_t
    if should_log:
        record_err(f"supabase:{op}", err)


def _record_sb_ok() -> None:
    now_s = _now_jst().strftime("%Y-%m-%d %H:%M:%S")
    with SB_STATUS_LOCK:
        SB_STATUS["last_ok_at"] = now_s


def get_supabase_status() -> dict:
    with SB_STATUS_LOCK:
        return dict(SB_STATUS)


def get_supabase_config() -> tuple:
    sb_url = safe_get_env_or_secret("SUPABASE_URL").rstrip("/")
    sb_key = (
        safe_get_env_or_secret("SUPABASE_KEY")
        or safe_get_env_or_secret("SUPABASE_ANON_KEY")
        or safe_get_env_or_secret("SUPABASE_SERVICE_ROLE_KEY")
    )
    if sb_url and sb_key:
        return sb_url, sb_key
    return "", ""


def supabase_rest_get(key: str) -> tuple:
    sb_url, sb_key = get_supabase_config()
    if not sb_url or not sb_key:
        return False, None
    try:
        q_url = f"{sb_url}/rest/v1/kv_store?key=eq.{urllib.parse.quote(str(key), safe='')}&select=val&limit=1"
        raw_bytes = http_get_bytes(
            q_url,
            headers={
                "apikey": sb_key,
                "Authorization": f"Bearer {sb_key}",
                "Accept": "application/json",
                "User-Agent": "YamashishiLab/3.0",
            },
            timeout=4.0,
        )
        rows = json.loads(raw_bytes.decode("utf-8"))
        _record_sb_ok()
        if isinstance(rows, list) and len(rows) > 0:
            raw_val = rows[0].get("val")
            parsed = json.loads(raw_val) if isinstance(raw_val, str) else raw_val
            return True, parsed
    except Exception as e:
        _record_sb_error(f"get:{key}", e)
    return False, None


def supabase_rest_batch_get(keys: list):
    sb_url, sb_key = get_supabase_config()
    if not sb_url or not sb_key or not keys:
        return None
    try:
        in_clause = ",".join([urllib.parse.quote(str(k), safe="") for k in keys])
        q_url = f"{sb_url}/rest/v1/kv_store?key=in.({in_clause})&select=key,val"
        raw_b = http_get_bytes(
            q_url,
            headers={
                "apikey": sb_key,
                "Authorization": f"Bearer {sb_key}",
                "Accept": "application/json",
                "User-Agent": "YamashishiLab/3.0",
            },
            timeout=5.0,
        )
        parsed_rows = json.loads(raw_b.decode("utf-8"))
        if isinstance(parsed_rows, list):
            _record_sb_ok()
            return parsed_rows
    except Exception as e:
        _record_sb_error("prefetch_core", e)
    return None


def supabase_rest_upsert(key: str, val) -> bool:
    sb_url, sb_key = get_supabase_config()
    if not sb_url or not sb_key:
        return False
    try:
        u_url = f"{sb_url}/rest/v1/kv_store?on_conflict=key"
        payload = {
            "key": str(key),
            "val": json.dumps(val, ensure_ascii=False),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        status_c, _ = http_post_json(
            u_url,
            payload,
            headers={
                "apikey": sb_key,
                "Authorization": f"Bearer {sb_key}",
                "Prefer": "resolution=merge-duplicates,return=minimal",
                "User-Agent": "YamashishiLab/3.0",
            },
            timeout=4.5,
        )
        ok_res = 200 <= int(status_c) < 300
        if ok_res:
            _record_sb_ok()
        else:
            _record_sb_error(f"upsert:{key}", RuntimeError(f"HTTP status={status_c}"))
        return ok_res
    except Exception as e:
        _record_sb_error(f"upsert:{key}", e)
        return False


def supabase_rest_list_prefix(prefix: str) -> list:
    sb_url, sb_key = get_supabase_config()
    if not sb_url or not sb_key or not prefix:
        return []
    try:
        q_url = f"{sb_url}/rest/v1/kv_store?key=like.{urllib.parse.quote(str(prefix), safe='')}%25&select=key,val"
        raw_bytes = http_get_bytes(
            q_url,
            headers={
                "apikey": sb_key,
                "Authorization": f"Bearer {sb_key}",
                "Accept": "application/json",
                "User-Agent": "YamashishiLab/3.0",
            },
            timeout=5.0,
        )
        rows = json.loads(raw_bytes.decode("utf-8"))
        _record_sb_ok()
        if isinstance(rows, list):
            return rows
    except Exception as e:
        _record_sb_error(f"list_prefix:{prefix}", e)
    return []


def submit_async_task(fn, *args, **kwargs):
    """共有ThreadPoolExecutor(max_workers=2)へ非同期タスクを投入し、スレッド乱立を防ぐ。"""
    def _runner():
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            record_err(f"async:{getattr(fn, '__name__', 'task')}", e)
            return None
    try:
        return _SB_WRITER_POOL.submit(_runner)
    except Exception as e:
        record_err("storage_kv:submit_async_task", e)
        return None


def _supabase_async_upsert_worker(key: str, val, seq: int) -> None:
    with _DB_LOCK:
        if _SB_WRITE_SEQ.get(key) != seq:
            return
    supabase_rest_upsert(key, val)


def schedule_supabase_upsert(key: str, val) -> None:
    if not get_supabase_config()[0]:
        return
    with _DB_LOCK:
        seq = _SB_WRITE_SEQ.get(key, 0) + 1
        _SB_WRITE_SEQ[key] = seq
    submit_async_task(_supabase_async_upsert_worker, key, copy.deepcopy(val), seq)


@contextmanager
def get_db_cursor():
    conn = getattr(_CONN_LOCAL, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_SQLITE_PATH, check_same_thread=False, timeout=10.0)
        for q in (
            "PRAGMA journal_mode=WAL;",
            "PRAGMA synchronous=NORMAL;",
            "PRAGMA busy_timeout=10000;",
            "PRAGMA temp_store=MEMORY;",
        ):
            conn.execute(q)
        _CONN_LOCAL.conn = conn
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            _CONN_LOCAL.conn = None
        record_err("db_transaction_error", e)
        raise


def init_sqlite_db() -> None:
    with _DB_LOCK:
        try:
            with get_db_cursor() as c:
                c.execute(
                    "CREATE TABLE IF NOT EXISTS kv_store ("
                    "key TEXT PRIMARY KEY, "
                    "val TEXT, "
                    "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);"
                )
        except Exception as e:
            record_err("init_sqlite_db", e)


init_sqlite_db()


def db_get(key: str, default_val, deepcopy_result: bool = False):
    with _DB_LOCK:
        if key in _MEM_CACHE:
            val_cached = _MEM_CACHE[key]
            return copy.deepcopy(val_cached) if deepcopy_result else val_cached
    sb_ok, sb_val = supabase_rest_get(key)
    with _DB_LOCK:
        if key in _MEM_CACHE:
            val_cached = _MEM_CACHE[key]
            return copy.deepcopy(val_cached) if deepcopy_result else val_cached
        if sb_ok:
            _MEM_CACHE[key] = copy.deepcopy(sb_val)
            try:
                serialized_sb = json.dumps(sb_val, ensure_ascii=False)
                _MEM_HASH_CACHE[key] = hashlib.md5(serialized_sb.encode("utf-8")).hexdigest()
                with get_db_cursor() as cur:
                    cur.execute(
                        "INSERT INTO kv_store (key, val, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) "
                        "ON CONFLICT(key) DO UPDATE SET val=excluded.val, updated_at=CURRENT_TIMESTAMP;",
                        (key, serialized_sb),
                    )
            except Exception:
                pass
            return copy.deepcopy(_MEM_CACHE[key]) if deepcopy_result else _MEM_CACHE[key]
        try:
            with get_db_cursor() as cur:
                cur.execute("SELECT val FROM kv_store WHERE key = ?", (key,))
                row = cur.fetchone()
                if row:
                    val = json.loads(row[0])
                    _MEM_CACHE[key] = copy.deepcopy(val)
                    _MEM_HASH_CACHE[key] = hashlib.md5(str(row[0]).encode("utf-8")).hexdigest()
                    if get_supabase_config()[0]:
                        schedule_supabase_upsert(key, val)
                    return copy.deepcopy(_MEM_CACHE[key]) if deepcopy_result else _MEM_CACHE[key]
        except Exception as e:
            record_err(f"db_get:{key}", e)
        _MEM_CACHE[key] = copy.deepcopy(default_val)
        return copy.deepcopy(default_val)


def db_get_fresh(key: str, default_val):
    """_MEM_CACHE をバイパスし、SQLite（なければ Supabase）から最新値を直接取得する。"""
    with _DB_LOCK:
        try:
            with get_db_cursor() as cur:
                cur.execute("SELECT val FROM kv_store WHERE key = ?", (key,))
                row = cur.fetchone()
                if row:
                    return json.loads(row[0])
        except Exception as e:
            record_err(f"db_get_fresh:{key}", e)
    sb_ok, sb_val = supabase_rest_get(key)
    if sb_ok and sb_val is not None:
        return copy.deepcopy(sb_val)
    return copy.deepcopy(default_val)


def db_set(key: str, val, sync_supabase: bool = False) -> bool:
    with _DB_LOCK:
        try:
            serialized = json.dumps(val, ensure_ascii=False)
            new_hash = hashlib.md5(serialized.encode("utf-8")).hexdigest()
        except Exception:
            serialized = None
            new_hash = ""
        # ハッシュ一致時は既存キャッシュ参照を書き換えずそのまま返す（呼び出し元の後変更による汚染を防止）
        if (not sync_supabase) and new_hash and _MEM_HASH_CACHE.get(key) == new_hash:
            return True
        val_copy = copy.deepcopy(val)
        _MEM_CACHE[key] = val_copy
        if new_hash:
            _MEM_HASH_CACHE[key] = new_hash
        sqlite_ok = True
        try:
            payload_str = serialized if serialized is not None else json.dumps(val_copy, ensure_ascii=False)
            with get_db_cursor() as cur:
                cur.execute(
                    "INSERT INTO kv_store (key, val, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) "
                    "ON CONFLICT(key) DO UPDATE SET val=excluded.val, updated_at=CURRENT_TIMESTAMP;",
                    (key, payload_str),
                )
        except Exception as e:
            sqlite_ok = False
            record_err(f"db_set:{key}", e)
        has_sb = bool(get_supabase_config()[0])
        if has_sb:
            if sync_supabase:
                sb_ok = supabase_rest_upsert(key, val_copy)
                return bool(sb_ok)
            schedule_supabase_upsert(key, val_copy)
        return sqlite_ok


def db_list_keys_prefix(prefix: str) -> list:
    if not prefix:
        return []
    with _DB_LOCK:
        try:
            with get_db_cursor() as cur:
                cur.execute("SELECT key FROM kv_store WHERE key LIKE ?", (f"{prefix}%",))
                return [str(r[0]) for r in cur.fetchall() if r and r[0] is not None]
        except Exception as e:
            record_err(f"db_list_keys_prefix:{prefix}", e)
            return []


def count_kv_keys_prefix(prefix: str) -> int:
    if not prefix:
        return 0
    with _DB_LOCK:
        try:
            with get_db_cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM kv_store WHERE key LIKE ?", (f"{prefix}%",))
                row = cur.fetchone()
                return int(row[0]) if row else 0
        except Exception as e:
            record_err(f"count_kv_keys_prefix:{prefix}", e)
            return 0


def upsert_intel_index(fc_u: str) -> None:
    """_INDEX_LOCK と _DB_LOCK 下で dd_intel_index をアトミック更新し Lost Update を防止する。"""
    fc_clean = str(fc_u or "").strip().upper()
    if not fc_clean:
        return
    with _INDEX_LOCK:
        with _DB_LOCK:
            cur_list = db_get_fresh("dd_intel_index", [])
            if not isinstance(cur_list, list):
                cur_list = []
            if fc_clean not in cur_list:
                cur_list.append(fc_clean)
                db_set("dd_intel_index", cur_list)


def get_mem_cache_dict() -> dict:
    return _MEM_CACHE


def pop_mem_cache(key: str) -> None:
    with _DB_LOCK:
        _MEM_CACHE.pop(key, None)


# === storage_kv.py PART 1/1 END ===
