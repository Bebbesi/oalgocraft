#!/usr/bin/env python3
"""OalgoCraft access server: launcher accounts, the player whitelist and a small admin panel.

One file, Python 3.9+ standard library only, about 15-20 MB of RAM. It listens on one port (6767) for both:
  * the launcher API  (/api/register, /api/login, /api/me, /api/mods, /api/logout), JSON over HTTPS;
  * the admin panel   (/admin), HTML forms with one tiny autosave script (/admin.js): the whitelist,
    and the mod files in a Cloudflare R2 bucket (/admin/files: upload .jar files, list and delete them).
    Uploads are streamed to disk, never held in memory.

Run:  python3 oalgo_access.py              (first start prints the one-time admin login)
      python3 oalgo_access.py --reset-admin (forgot the admin login: makes a new one-time login)
See README.md in this folder.
"""

import argparse
import base64
import contextlib
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import zipfile
from collections import OrderedDict, deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs

VERSION = "1.2"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")
PBKDF2_ITERATIONS = 600_000          # OWASP 2023 figure for PBKDF2-HMAC-SHA256. CPU only, no memory spike.
PLAYER_PASSWORD_MIN = 8
ADMIN_PASSWORD_MIN = 12
PASSWORD_MAX = 128
LAUNCHER_SESSION_DAYS = 60
SESSIONS_PER_USER = 5
ADMIN_SESSION_IDLE = 2 * 3600        # seconds
ADMIN_SESSION_MAX = 12 * 3600
MAX_ADMIN_SESSIONS = 32
MAX_ACCOUNTS = 5000
MAX_WHITELIST = 5000
MAX_BODY = 8 * 1024
MAX_CONCURRENT = 16                  # handler threads at once; extra connections are closed at once
MAX_PER_IP = 4                       # open connections from one address at once
PBKDF2_CONCURRENCY = 4               # cap concurrent 600k-round hashes so /api/me & /api/mods stay responsive
PBKDF2_SLOTS = threading.BoundedSemaphore(PBKDF2_CONCURRENCY)
UPLOAD_MAX_SECONDS = 900             # hard total deadline for one multipart upload holding upload_lock
MODS_CACHE_TTL = 10.0                # short-TTL cache for R2 ListObjectsV2 in /api/mods
SOCKET_TIMEOUT = 10
LAST_SEEN_STEP = 3600                # write "last seen" to disk at most once an hour per player

_SSL_CTX = None
_SSL_CTX_LOCK = threading.Lock()


def _get_ssl_context():
    global _SSL_CTX
    ctx = _SSL_CTX
    if ctx is not None:
        return ctx
    with _SSL_CTX_LOCK:
        if _SSL_CTX is None:
            _SSL_CTX = ssl.create_default_context()
        return _SSL_CTX


def now():
    return int(time.time())


def hash_password(password, salt=None, iterations=PBKDF2_ITERATIONS):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return {"salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(digest).decode(), "iter": iterations}


def check_password(password, record):
    salt = base64.b64decode(record["salt"])
    expected = base64.b64decode(record["hash"])
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(record["iter"]))
    return hmac.compare_digest(digest, expected)


# A fixed record to hash against when a name does not exist, so a wrong name takes as long as a wrong password.
_DUMMY = hash_password(secrets.token_urlsafe(16))


def token_key(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def valid_password(password, minimum):
    return isinstance(password, str) and minimum <= len(password) <= PASSWORD_MAX


# --------------------------------------------------------------------------------------------- storage

def _write_private(path, write_fn):
    """Writes path atomically with mode 0600 from creation, unique temp file, and fsync before replace."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.{secrets.token_hex(4)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            write_fn(f)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 3:
                    raise
                time.sleep(0.02 * (attempt + 1))
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


class Store:
    """All state in one JSON file, written atomically after each change. Launcher tokens are kept as hashes."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = {"admin": None, "users": {}, "whitelist": {}, "sessions": {}}
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict):
                raise ValueError(f"Corrupt state file (expected JSON object): {path}")
            self.data.update(loaded)

    def save(self):
        _write_private(self.path, lambda f: json.dump(self.data, f, separators=(",", ":")))

    # -- admin

    def reset_admin(self):
        """Makes a new one-time admin login. The panel asks for a new name and password at once."""
        password = secrets.token_urlsafe(12)
        with self.lock:
            self.data["admin"] = {"name": "admin", "must_change": True, **hash_password(password)}
            self.save()
        return "admin", password

    # -- players

    def prune_sessions(self):
        t = now()
        sessions = self.data["sessions"]
        for key in [k for k, s in sessions.items() if s["exp"] < t or s["user"] not in self.data["users"]]:
            del sessions[key]

    def new_session(self, user_key):
        token = secrets.token_urlsafe(32)
        sessions = self.data["sessions"]
        # Break same-second ties by dict insertion order (oldest first) rather than SHA-256 key order.
        mine = sorted((s["created"], idx, k) for idx, (k, s) in enumerate(sessions.items()) if s["user"] == user_key)
        for _, _, k in mine[: max(0, len(mine) - (SESSIONS_PER_USER - 1))]:
            del sessions[k]
        t = now()
        sessions[token_key(token)] = {"user": user_key, "created": t, "exp": t + LAUNCHER_SESSION_DAYS * 86400}
        return token

    def session_user(self, token):
        """The account key a launcher token belongs to, or None."""
        if not token or len(token) > 100:
            return None
        s = self.data["sessions"].get(token_key(token))
        if not s or s["exp"] < now() or s["user"] not in self.data["users"]:
            return None
        return s["user"]

    def drop_sessions(self, user_key):
        for k in [k for k, s in self.data["sessions"].items() if s["user"] == user_key]:
            del self.data["sessions"][k]

    # -- the launcher's Play button

    def play(self):
        """{"enabled": bool, "message": str}. Play is on unless the admin switched it off."""
        p = self.data.get("play") or {}
        return {"enabled": p.get("enabled", True) is not False,
                "message": p.get("message") or PLAY_OFF_DEFAULT}

    def is_whitelisted(self, user_key):
        return user_key in self.data["whitelist"]

    def is_developer(self, user_key):
        """Whether the admin made this account a developer. Kept on the account, not by name, so whoever registers a
        deleted name again does not get it. It gives no access: the whitelist alone decides that."""
        return self.data["users"].get(user_key, {}).get("developer") is True


# --------------------------------------------------------------------------------------------- rate limits

class RateLimiter:
    """Counts events per key in a sliding window. Bounded with LRU eviction and in-flight reservations."""

    def __init__(self, limit, window, max_keys=20000):
        self.limit, self.window, self.max_keys = limit, window, max_keys
        self.events = OrderedDict()
        self.in_flight = {}
        self.lock = threading.Lock()

    def _trim(self, key, t):
        q = self.events.get(key)
        if q is None:
            return None
        while q and q[0] <= t - self.window:
            q.popleft()
        if not q:
            del self.events[key]
            return None
        return q

    def _evict_if_full(self, t):
        if len(self.events) < self.max_keys:
            return
        for k in [k for k, q in self.events.items() if not q or q[-1] <= t - self.window]:
            del self.events[k]
        if len(self.events) >= self.max_keys:
            for _ in range(max(1, self.max_keys // 4)):
                if not self.events:
                    break
                self.events.popitem(last=False)

    def blocked(self, key):
        with self.lock:
            q = self._trim(key, time.monotonic())
            used = (len(q) if q is not None else 0) + self.in_flight.get(key, 0)
            return used >= self.limit

    def reserve(self, key):
        """Atomically reserves one rate-limit slot before expensive work (e.g. PBKDF2)."""
        with self.lock:
            q = self._trim(key, time.monotonic())
            used = (len(q) if q is not None else 0) + self.in_flight.get(key, 0)
            if used >= self.limit:
                return False
            self.in_flight[key] = self.in_flight.get(key, 0) + 1
            return True

    def release(self, key, record_hit=False):
        """Releases a prior reserve() slot, optionally committing it as a real rate-limit event."""
        with self.lock:
            left = self.in_flight.get(key, 0) - 1
            if left <= 0:
                self.in_flight.pop(key, None)
            else:
                self.in_flight[key] = left
            if record_hit:
                t = time.monotonic()
                self._evict_if_full(t)
                q = self._trim(key, t)
                if q is None:
                    q = deque()
                    self.events[key] = q
                q.append(t)
                self.events.move_to_end(key)

    def hit(self, key):
        with self.lock:
            t = time.monotonic()
            self._evict_if_full(t)
            q = self._trim(key, t)
            if q is None:
                q = deque()
                self.events[key] = q
            q.append(t)
            self.events.move_to_end(key)

    def clear(self, key):
        with self.lock:
            self.events.pop(key, None)


# --------------------------------------------------------------------------------------------- Cloudflare R2 (mod files)

R2_DEFAULT_ENDPOINT = "https://ca119b3c51971ca35f9be6f26926a535.r2.cloudflarestorage.com"
R2_DEFAULT_BUCKET = "mod"
R2_DEVELOPMENT_BUCKET = "development"   # the launcher's Development channel: developers only, same endpoint and keys
R2_ENDPOINT_RE = re.compile(r"^https://[0-9a-f]{32}(\.eu|\.fedramp)?\.r2\.cloudflarestorage\.com$")
R2_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
R2_KEY_RE = re.compile(r"^[A-Za-z0-9]{16,128}$")
MAX_UPLOAD = 512 * 1024 * 1024       # one upload request (all its files together)
MAX_UPLOAD_FILES = 50
MAX_LIST = 10000                     # files shown in the panel
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
JAR_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,150}\.jar$")
WINDOWS_RESERVED_RE = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)
DEPRECATED_MOD_TOKENS = (
    "kaira-fractal-vulkan",
    "kaira_fractal_vulkan",
    "kairavk",
    "kaira-vk",
    "kaira_vk",
    "fractal-vulkan",
    "fractal_vulkan",
)


def is_deprecated_mod_jar(name):
    """True when a jar filename belongs to a retired mod that must never be served or uploaded."""
    if not name:
        return False
    low = name.lower()
    return any(tok in low for tok in DEPRECATED_MOD_TOKENS)


def _canonical_query(query):
    """AWS SigV4 canonical query string: URI-encoded keys/values sorted by encoded (key, value)."""
    from urllib.parse import quote
    pairs = sorted((quote(str(k), safe="-_.~"), quote(str(v), safe="-_.~")) for k, v in query.items())
    return "&".join(f"{k}={v}" for k, v in pairs)


def sigv4_headers(method, host, path, query, headers, payload_hash, access_key, secret_key,
                  region="auto", service="s3", amz_date=None):
    """AWS Signature Version 4 for one request. path must already be URI-encoded; query is a dict of raw values.
    Returns the headers to send (the given ones plus x-amz-date, x-amz-content-sha256 and Authorization)."""
    amz_date = amz_date or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    day = amz_date[:8]
    all_headers = {k.lower(): str(v).strip() for k, v in headers.items()}
    all_headers.update({"host": host, "x-amz-date": amz_date, "x-amz-content-sha256": payload_hash})
    names = sorted(all_headers)
    canonical_query = _canonical_query(query)
    canonical = "\n".join([method, path, canonical_query, "".join(f"{n}:{all_headers[n]}\n" for n in names),
                           ";".join(names), payload_hash])
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = ("AWS4" + secret_key).encode()
    for part in (day, region, service, "aws4_request"):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    all_headers["authorization"] = (f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
                                    f"SignedHeaders={';'.join(names)}, Signature={signature}")
    del all_headers["host"]  # http.client sends it
    return all_headers


def presign_url(method, host, path, access_key, secret_key, expires, region="auto", service="s3", amz_date=None):
    """A query-signed (presigned) URL: anyone holding it may do this one request until it expires, nothing else."""
    if not isinstance(expires, int) or isinstance(expires, bool) or not (1 <= expires <= 604800):
        raise ValueError("presigned URL expiry must be between 1 and 604800 seconds")
    amz_date = amz_date or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    day = amz_date[:8]
    scope = f"{day}/{region}/{service}/aws4_request"
    query = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{access_key}/{scope}",
             "X-Amz-Date": amz_date, "X-Amz-Expires": str(expires), "X-Amz-SignedHeaders": "host"}
    canonical_query = _canonical_query(query)
    canonical = "\n".join([method, path, canonical_query, f"host:{host}\n", "host", "UNSIGNED-PAYLOAD"])
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = ("AWS4" + secret_key).encode()
    for part in (day, region, service, "aws4_request"):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"https://{host}{path}?{canonical_query}&X-Amz-Signature={signature}"


class R2Error(Exception):
    pass


class R2:
    """The few S3 calls the panel needs, against one Cloudflare R2 bucket. Bodies stream from disk."""

    def __init__(self, endpoint, bucket, access_key, secret_key):
        self.host = endpoint.split("://", 1)[1]
        self.bucket, self.access_key, self.secret_key = bucket, access_key, secret_key
        self._local = threading.local()

    @contextlib.contextmanager
    def session(self):
        """Reuses one TLS keep-alive HTTPSConnection on the current thread across a batch of R2 calls."""
        depth = getattr(self._local, "depth", 0)
        self._local.depth = depth + 1
        try:
            yield self
        finally:
            self._local.depth = depth
            if depth == 0:
                conn = getattr(self._local, "conn", None)
                self._local.conn = None
                if conn is not None:
                    try:
                        conn.close()
                    except OSError:
                        pass

    def path(self, key=""):
        from urllib.parse import quote
        return "/" + quote(self.bucket, safe="") + ("/" + quote(key, safe="/-_.~") if key else "")

    def request(self, method, key="", query=None, body=None, length=0, payload_hash=EMPTY_SHA256, headers=None,
                max_reply=4 * 1024 * 1024):
        import http.client
        query = query or {}
        path = self.path(key)
        signed = sigv4_headers(method, self.host, path, query, headers or {}, payload_hash,
                               self.access_key, self.secret_key)
        target = path + ("?" + _canonical_query(query) if query else "")
        in_session = getattr(self._local, "depth", 0) > 0
        retryable = (body is None) or (hasattr(body, "seek") and body.seekable())
        for attempt in range(2):
            reused = False
            conn = getattr(self._local, "conn", None) if in_session else None
            if conn is not None:
                reused = True
            else:
                conn = http.client.HTTPSConnection(self.host, timeout=60, context=_get_ssl_context())
            keep_conn = False
            try:
                if body is not None and attempt > 0:
                    body.seek(0)
                conn.putrequest(method, target, skip_accept_encoding=True)
                for k, v in signed.items():
                    conn.putheader(k, v)
                conn.putheader("Content-Length", str(length))
                if in_session:
                    conn.putheader("Connection", "keep-alive")
                conn.endheaders()
                if body is not None:
                    sent = 0
                    while True:
                        chunk = body.read(256 * 1024)
                        if not chunk:
                            break
                        conn.send(chunk)
                        sent += len(chunk)
                    if sent != length:
                        raise R2Error("Upload size changed while sending to Cloudflare R2.")
                reply = conn.getresponse()
                if method == "HEAD":
                    data = b""
                    reply.read()
                else:
                    data = reply.read(max_reply)
                    # Only reuse if the response body was completely drained.
                    keep_conn = in_session and not reply.will_close and len(data) < max_reply
                if method == "HEAD" and in_session and not reply.will_close:
                    keep_conn = True
                return reply.status, data
            except (http.client.RemoteDisconnected, http.client.BadStatusLine, ConnectionResetError, BrokenPipeError) as e:
                if reused and retryable and attempt == 0:
                    try:
                        conn.close()
                    except OSError:
                        pass
                    self._local.conn = None
                    continue
                raise R2Error("Could not reach Cloudflare R2 (%s)." % e.__class__.__name__)
            except (OSError, http.client.HTTPException) as e:
                raise R2Error("Could not reach Cloudflare R2 (%s)." % e.__class__.__name__)
            finally:
                if keep_conn:
                    self._local.conn = conn
                else:
                    if in_session and getattr(self._local, "conn", None) is conn:
                        self._local.conn = None
                    try:
                        conn.close()
                    except OSError:
                        pass

    def presign_get(self, key, expires=900):
        return presign_url("GET", self.host, self.path(key), self.access_key, self.secret_key, expires)

    @staticmethod
    def _error_code(data):
        code = re.search(rb"<Code>([^<]{1,80})</Code>", data or b"")
        return code.group(1).decode("ascii", "replace") if code else ""

    @staticmethod
    def error_text(status, data):
        code = R2._error_code(data)
        hint = {401: "the keys are wrong", 403: "the keys are wrong or have no access to this bucket",
                404: "the bucket does not exist"}.get(status, "")
        text = "R2 answered %d%s" % (status, " (" + code + ")" if code else "")
        return text + (": " + hint if hint else "") + "."

    def list(self):
        """[(key, size, last_modified, etag)] for every object, up to MAX_LIST. Raises R2Error."""
        import xml.etree.ElementTree as ET
        items, token, seen_tokens = [], None, set()
        with self.session():
            while len(items) < MAX_LIST:
                query = {"list-type": "2", "max-keys": "1000"}
                if token:
                    query["continuation-token"] = token
                status, data = self.request("GET", query=query)
                if status != 200:
                    raise R2Error(self.error_text(status, data))
                next_token = None
                is_truncated = False
                in_contents = False
                cur = {}
                try:
                    for event, elem in ET.iterparse(io.BytesIO(data), events=("start", "end")):
                        tag = elem.tag
                        local = tag[tag.rindex("}") + 1:] if "}" in tag else tag
                        if event == "start":
                            if local == "Contents":
                                in_contents = True
                                cur = {"Key": "", "Size": "0", "LastModified": "", "ETag": ""}
                        else:
                            if in_contents and local in cur:
                                cur[local] = elem.text or ""
                            elif local == "Contents":
                                try:
                                    size = int(cur["Size"] or 0)
                                except ValueError:
                                    raise R2Error("R2 sent a reply the panel could not read.")
                                if size < 0:
                                    raise R2Error("R2 sent a reply the panel could not read.")
                                items.append((cur["Key"], size, cur["LastModified"], cur["ETag"].strip('"')))
                                in_contents = False
                                cur = {}
                                elem.clear()
                            elif local == "NextContinuationToken":
                                next_token = elem.text
                                elem.clear()
                            elif local == "IsTruncated":
                                is_truncated = (elem.text == "true")
                                elem.clear()
                except ET.ParseError:
                    raise R2Error("R2 sent a reply the panel could not read.")
                token = next_token
                if not is_truncated or not token:
                    break
                if token in seen_tokens:
                    raise R2Error("R2 sent a repeating page token.")
                seen_tokens.add(token)
        return items[:MAX_LIST]

    def exists(self, key):
        status, data = self.request("HEAD", key)
        if status in (200, 404):
            return status == 200
        raise R2Error(self.error_text(status, data))

    def put_file(self, key, path, sha256, size, content_type="application/java-archive"):
        with open(path, "rb") as f:
            status, data = self.request("PUT", key, body=f, length=size, payload_hash=sha256,
                                        headers={"content-type": content_type})
        if status == 403 and self._error_code(data) in ("", "AccessDenied"):
            raise R2Error("R2 refused to save it: these keys can only read. Make a token with "
                          "Object Read & Write for this bucket and save it under Storage settings.")
        if status not in (200, 204):
            raise R2Error(self.error_text(status, data))

    def delete(self, key):
        status, data = self.request("DELETE", key)
        if status == 403 and self._error_code(data) in ("", "AccessDenied"):
            raise R2Error("R2 refused: these keys can only read. Make a token with Object Read & Write.")
        if status not in (200, 204):
            raise R2Error(self.error_text(status, data))


class R2Config:
    """R2 settings in data/r2.json (mode 600). The secret is never shown again once saved."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def load(self):
        cfg = {"endpoint": os.environ.get("OALGO_R2_ENDPOINT", R2_DEFAULT_ENDPOINT),
               "bucket": os.environ.get("OALGO_R2_BUCKET", R2_DEFAULT_BUCKET),
               "access_key": os.environ.get("OALGO_R2_ACCESS_KEY", ""),
               "secret_key": os.environ.get("OALGO_R2_SECRET_KEY", "")}
        with self.lock:
            if os.path.exists(self.path):
                try:
                    with open(self.path, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    if isinstance(loaded, dict):
                        cfg.update({k: v for k, v in loaded.items() if k in cfg and isinstance(v, str)})
                except (ValueError, OSError) as e:
                    sys.stderr.write("could not read R2 settings (%s); falling back to defaults\n" % e.__class__.__name__)
        return cfg

    def save(self, cfg):
        with self.lock:
            _write_private(self.path, lambda f: json.dump(cfg, f))

    def client(self, bucket=None):
        """The bucket the panel manages, or another one with the same endpoint and keys. None when not set up."""
        cfg = self.load()
        if not (cfg["access_key"] and cfg["secret_key"]):
            return None
        endpoint = cfg["endpoint"].strip().rstrip("/")
        bucket = bucket or cfg["bucket"].strip()
        if not R2_ENDPOINT_RE.match(endpoint) or not R2_BUCKET_RE.match(bucket):
            sys.stderr.write("invalid R2 endpoint or bucket ignored\n")
            return None
        return R2(endpoint, bucket, cfg["access_key"], cfg["secret_key"])


# --------------------------------------------------------------------------------------------- multipart uploads

class UploadRejected(Exception):
    pass


def read_multipart(rfile, length, boundary, on_field, on_file, deadline=None, on_timeout_update=None):
    """Streams a multipart/form-data body of `length` bytes, holding at most ~64 KB in memory.
    on_field(name, value_bytes) for plain fields; on_file(name, filename) returns an object with
    write(bytes) for file fields. Either may raise UploadRejected to stop."""
    sep = b"\r\n--" + boundary
    keep = len(sep) + 4
    buf = b"\r\n"                      # so the first delimiter looks like every other one
    remaining = length

    def fill():
        nonlocal buf, remaining
        if deadline is not None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise UploadRejected("The upload took too long.")
            if on_timeout_update is not None:
                on_timeout_update(min(60.0, max(1.0, left)))
        if remaining <= 0:
            raise UploadRejected("The upload was cut off.")
        chunk = rfile.read(min(65536, remaining))
        if not chunk:
            raise UploadRejected("The upload was cut off.")
        remaining -= len(chunk)
        buf += chunk

    while sep not in buf:              # skip any preamble
        if len(buf) > 4096:
            raise UploadRejected("That is not a file upload.")
        fill()
    buf = buf[buf.index(sep) + len(sep):]
    parts = 0
    while True:
        while len(buf) < 2:
            fill()
        if buf[:2] == b"--":
            return
        if buf[:2] != b"\r\n":
            raise UploadRejected("That is not a file upload.")
        buf = buf[2:]
        while b"\r\n\r\n" not in buf:
            if len(buf) > 8192:
                raise UploadRejected("That is not a file upload.")
            fill()
        head, buf = buf.split(b"\r\n\r\n", 1)
        parts += 1
        if parts > MAX_UPLOAD_FILES + 5:
            raise UploadRejected("Too many files at once (at most %d)." % MAX_UPLOAD_FILES)
        disposition = ""
        for line in head.decode("utf-8", "replace").split("\r\n"):
            k, _, v = line.partition(":")
            if k.strip().lower() == "content-disposition":
                disposition = v
        name = re.search(r'\bname="([^"]*)"', disposition)
        filename = re.search(r'\bfilename="([^"]*)"', disposition)
        name = name.group(1) if name else ""
        if filename is not None:
            sink = on_file(name, filename.group(1))
            field = None
        else:
            sink, field = None, bytearray()
        while True:
            i = buf.find(sep)
            if i >= 0:
                data, buf = buf[:i], buf[i + len(sep):]
            elif len(buf) > keep:
                data, buf = buf[:-keep], buf[-keep:]
            else:
                data = b""
            if data:
                if sink is not None:
                    sink.write(data)
                else:
                    field += data
                    if len(field) > 1024:
                        raise UploadRejected("That is not a file upload.")
            if i >= 0:
                break
            fill()
        if sink is not None:
            sink.close()
        else:
            on_field(name, bytes(field))


class SpoolFile:
    """One uploaded file, written to disk as it arrives, hashed on the way, checked to be a jar (a ZIP)."""

    def __init__(self, folder, original):
        self.original = original
        self.name = jar_name(original)
        self.path = None
        self.size = 0
        self.head = b""
        self.sha = hashlib.sha256()
        if not self.name:
            self.error = "only .jar files can be uploaded"
        elif is_deprecated_mod_jar(self.name):
            self.error = "this mod has been removed from the pack and cannot be uploaded"
        else:
            self.error = None
        self.f = None
        if self.error is None:
            fd, self.path = _mkstemp(folder)
            try:
                self.f = os.fdopen(fd, "wb")
            except Exception:
                os.close(fd)
                self.discard()
                raise

    def write(self, data):
        if self.f is None:
            return                      # rejected: read past it without keeping anything
        self.size += len(data)
        if len(self.head) < 4:
            self.head += data[: 4 - len(self.head)]
        self.sha.update(data)
        try:
            self.f.write(data)
        except OSError:
            self.discard()
            raise UploadRejected("The server ran out of disk space during the upload.")

    def close(self):
        if self.f is not None:
            self.f.close()
            self.f = None
            if self.size == 0:
                self.error = "the file is empty"
            elif self.head != b"PK\x03\x04":
                self.error = "this is not a real .jar file"
            else:
                try:
                    # Parses the ZIP central directory only (no decompression).
                    with zipfile.ZipFile(self.path, "r") as zf:
                        if not zf.infolist():
                            self.error = "this is not a real .jar file"
                except (zipfile.BadZipFile, OSError, ValueError):
                    self.error = "this is not a real .jar file"

    def discard(self):
        if self.f is not None:
            self.f.close()
            self.f = None
        if self.path:
            try:
                os.remove(self.path)
            except OSError:
                pass


def _mkstemp(folder):
    import tempfile
    return tempfile.mkstemp(prefix="upload-", suffix=".part", dir=folder)


def jar_name(original):
    """A safe object name for an uploaded file, or None when it is not a .jar."""
    base = re.split(r"[\\/]", original or "")[-1].strip()
    if not base.lower().endswith(".jar") or len(base) <= 4:
        return None
    stem = re.sub(r"[^A-Za-z0-9._+-]+", "_", base[:-4])
    stem = re.sub(r"\.{2,}", ".", stem).strip("._")[:150].rstrip(".") or "mod"
    if WINDOWS_RESERVED_RE.match(stem):
        stem = f"mod_{stem}"[:150].rstrip(".")
    name = stem + ".jar"
    return name if JAR_NAME_RE.match(name) else None


def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


PLAY_OFF_DEFAULT = ("Play is not available right now: the server is being updated. "
                    "Please come back later; you can keep this launcher open, it checks again by itself.")
PLAY_MESSAGE_MAX = 300

LOGIN_FAIL_IP = RateLimiter(10, 900)      # 10 wrong passwords per address per 15 minutes
LOGIN_FAIL_USER = RateLimiter(10, 900)    # and per account name, against spread-out guessing
REGISTER_IP = RateLimiter(5, 3600)        # 5 new accounts per address per hour
ADMIN_FAIL_IP = RateLimiter(5, 900)       # 5 wrong admin logins per address per 15 minutes
API_IP = RateLimiter(120, 60)             # any request: 120 a minute per address


# --------------------------------------------------------------------------------------------- admin panel pages

CSS = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#120d0b;color:#d9ccb4;font:15px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:880px;margin:0 auto;padding:32px 20px 60px}
h1{font:600 28px Georgia,"Palatino Linotype",serif;color:#fff1d2;margin:4px 0 6px}
h2{font:600 19px Georgia,"Palatino Linotype",serif;color:#fff1d2;margin:0 0 12px}
.eyebrow{font:700 11px Consolas,monospace;letter-spacing:.18em;color:#e9c77a}
.card{background:#211913;border:2px solid #c59a47;box-shadow:0 0 0 2px #000;padding:22px;margin:22px 0}
.narrow{max-width:420px;margin:10vh auto}
label{display:block;font-size:13px;color:#9b9288;margin:12px 0 4px}
input[type=text],input[type=password]{width:100%;padding:10px 12px;background:#0b0806;color:#fff1d2;
 border:2px solid #c59a47;outline:2px solid #000;font:16px Consolas,monospace}
input:focus{border-color:#ffd977}
button{cursor:pointer;background:#2b211c;color:#fff1d2;border:2px solid #c59a47;outline:2px solid #000;
 padding:8px 16px;font:600 14px "Segoe UI",sans-serif;margin-top:14px}
button:hover{background:#4d3021;border-color:#ffd977}
button.small{padding:3px 10px;margin:0;font-size:13px}
button.danger{border-color:#a8503e}button.danger:hover{background:#5a2219;border-color:#f0907c}
.row{display:flex;gap:10px;align-items:flex-end}.row>div{flex:1}.row button{margin:0}
table{width:100%;border-collapse:collapse;font-size:14px}
th{text-align:left;color:#9b9288;font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.06em}
th,td{padding:8px 6px;border-bottom:1px solid #3b2d22}td form{display:inline}
.name{font-family:Consolas,monospace;color:#fff1d2}
.ok{color:#9bd37f}.no{color:#9b9288}.msg{padding:10px 14px;margin:16px 0;border:2px solid #9bd37f;color:#9bd37f}
.err{border-color:#f0907c;color:#f0907c}
.top{display:flex;justify-content:space-between;align-items:center}
.top form button{margin:0}.muted{color:#9b9288;font-size:13px}
a{color:#e9c77a}
nav{display:flex;gap:4px;margin:18px 0 0;border-bottom:2px solid #c59a47}
nav a{padding:8px 18px;text-decoration:none;color:#9b9288;border:2px solid transparent;border-bottom:0;margin-bottom:-2px}
nav a:hover{color:#fff1d2}nav a.on{color:#fff1d2;background:#211913;border-color:#c59a47}
input[type=file]{width:100%;padding:14px;background:#0b0806;color:#d9ccb4;border:2px dashed #c59a47;font:14px "Segoe UI",sans-serif}
td.num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.msg ul{margin:6px 0 0;padding-left:20px}
.switch{display:flex;align-items:center;gap:14px;cursor:pointer;margin:0;color:#fff1d2;font-size:15px}
.switch input{position:absolute;opacity:0;width:1px;height:1px}
.switch .track{width:54px;height:28px;flex:none;background:#0b0806;border:2px solid #a8503e;outline:2px solid #000;position:relative}
.switch .track:after{content:"";position:absolute;top:3px;left:3px;width:18px;height:18px;background:#f0907c}
.switch input:checked+.track{border-color:#9bd37f}
.switch input:checked+.track:after{left:29px;background:#9bd37f}
.switch input:focus-visible+.track{border-color:#ffd977}
textarea{width:100%;min-height:74px;padding:10px 12px;background:#0b0806;color:#fff1d2;border:2px solid #c59a47;
 outline:2px solid #000;font:14px "Segoe UI",sans-serif;resize:vertical}
.card.off{border-color:#a8503e}.bad{color:#f0907c}
.inline{display:inline}.r{text-align:right}.nowrap{white-space:nowrap}
"""

# The panel's only script: a switch marked data-autosave saves its form as soon as it is flipped.
JS = """document.querySelectorAll("[data-autosave]").forEach(function (e) {
  e.addEventListener("change", function () { e.form.requestSubmit(); });
});
"""


def esc(value):
    return html.escape(str(value), quote=True)


def page(title, body):
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="same-origin">
<title>{esc(title)} · OalgoCraft</title><link rel="stylesheet" href="/admin.css">
<script src="/admin.js" defer></script></head>
<body><main>{body}</main></body></html>"""


def fmt_time(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else "never"


# --------------------------------------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "OalgoCraftAccess"
    sys_version = ""
    protocol_version = "HTTP/1.0"   # one request per connection, so no idle keep-alive threads

    store: Store = None
    admin_sessions = {}            # token -> {"csrf", "created", "seen"}; in memory only
    admin_lock = threading.Lock()
    secure_cookie = True
    r2config: "R2Config" = None
    upload_dir = None
    upload_lock = threading.Lock()  # one upload at a time keeps disk and memory use predictable
    _mods_cache = {}
    _mods_cache_lock = threading.Lock()

    @classmethod
    def invalidate_mods_cache(cls):
        with cls._mods_cache_lock:
            cls._mods_cache.clear()

    @classmethod
    def _mods_cache_key(cls, client):
        if hasattr(client, "host") and hasattr(client, "bucket") and hasattr(client, "access_key"):
            return (client.host, client.bucket, client.access_key)
        return ("obj", id(client))

    @classmethod
    def _list_mods_cached(cls, client):
        if MODS_CACHE_TTL <= 0:
            return client.list()
        cache_key = cls._mods_cache_key(client)
        now_m = time.monotonic()
        with cls._mods_cache_lock:
            entry = cls._mods_cache.get(cache_key)
            if entry is not None and (now_m - entry[0]) < MODS_CACHE_TTL:
                return entry[1]
        items = client.list()
        with cls._mods_cache_lock:
            if len(cls._mods_cache) > 8:
                cls._mods_cache.clear()
            cls._mods_cache[cache_key] = (time.monotonic(), items)
        return items

    # -- plumbing

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), self.client_address[0], fmt % args))

    def ip(self):
        return self.client_address[0]

    def send(self, status, body, content_type, extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        if status != 304:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")  # "no-referrer" makes browsers send Origin: null on form posts
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'self'; script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        if self.secure_cookie:
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        if content_type and content_type.startswith(("text/css", "text/javascript")):
            self.send_header("Cache-Control", "public, max-age=86400")
        else:
            self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and status != 304:
            self.wfile.write(data)

    def json(self, status, obj, extra=None):
        self.send(status, json.dumps(obj), "application/json; charset=utf-8", extra)

    def html(self, body, status=200, extra=None):
        self.send(status, body, "text/html; charset=utf-8", extra)

    def redirect(self, where, extra=None):
        headers = {"Location": where}
        headers.update(extra or {})
        self.send(303, "", "text/plain", headers)

    def read_body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length < 0 or length > MAX_BODY:
            return None
        if not length:
            return b""
        raw = self.rfile.read(length)
        return raw if len(raw) == length else None

    def json_body(self):
        raw = self.read_body()
        if raw is None:
            return None
        try:
            obj = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return None
        return obj if isinstance(obj, dict) else None

    def form_body(self):
        raw = self.read_body()
        if raw is None:
            return None
        try:
            parsed = parse_qs(raw.decode("utf-8"), keep_blank_values=True, max_num_fields=20)
        except (ValueError, UnicodeDecodeError):
            return None
        return {k: v[0] for k, v in parsed.items()}

    # -- routing

    def do_GET(self):
        self.route("GET")

    def do_HEAD(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def route(self, method):
        if API_IP.blocked(self.ip()):
            return self.json(429, {"error": "Too many requests. Wait a minute and try again."})
        API_IP.hit(self.ip())
        path = self.path.split("?", 1)[0]
        routes = {
            ("POST", "/api/register"): self.api_register,
            ("POST", "/api/login"): self.api_login,
            ("GET", "/api/me"): self.api_me,
            ("POST", "/api/logout"): self.api_logout,
            ("GET", "/api/mods"): self.api_mods,
            ("GET", "/"): lambda: self.redirect("/admin"),
            ("GET", "/admin.css"): lambda: self.send(200, CSS, "text/css; charset=utf-8"),
            ("GET", "/admin.js"): lambda: self.send(200, JS, "text/javascript; charset=utf-8"),
            ("GET", "/admin"): self.admin_home,
            ("GET", "/admin/login"): self.admin_login_page,
            ("POST", "/admin/login"): self.admin_login,
            ("POST", "/admin/logout"): self.admin_logout,
            ("GET", "/admin/credentials"): self.admin_credentials_page,
            ("POST", "/admin/credentials"): self.admin_credentials,
            ("POST", "/admin/whitelist/add"): self.admin_whitelist_add,
            ("POST", "/admin/whitelist/remove"): self.admin_whitelist_remove,
            ("POST", "/admin/account/delete"): self.admin_account_delete,
            ("POST", "/admin/account/developer"): self.admin_account_developer,
            ("POST", "/admin/play"): self.admin_play,
            ("GET", "/admin/files"): self.admin_files,
            ("POST", "/admin/files/upload"): self.admin_files_upload,
            ("GET", "/admin/files/delete"): self.admin_files_delete_page,
            ("POST", "/admin/files/delete"): self.admin_files_delete,
            ("POST", "/admin/files/settings"): self.admin_files_settings,
        }
        handler = routes.get((method, path))
        if handler is None:
            if path.startswith("/api/"):
                return self.json(404, {"error": "Not found."})
            return self.html(page("Not found", "<h1>Not found</h1>"), 404)
        try:
            handler()
        except Exception as e:  # never leak details to the client
            self.log_message("error in %s: %r", path, e)
            try:
                self.json(500, {"error": "Server error."}) if path.startswith("/api/") else \
                    self.html(page("Error", "<h1>Something went wrong</h1>"), 500)
            except Exception:
                pass

    # --------------------------------------------------------------------- launcher API

    def bearer(self):
        auth = self.headers.get("Authorization", "")
        return auth[7:].strip() if auth.startswith("Bearer ") else None

    def access_reply(self, user_key, token=None):
        user = self.store.data["users"][user_key]
        reply = {"user": user["name"], "access": self.store.is_whitelisted(user_key),
                 "developer": self.store.is_developer(user_key), "play": self.store.play()}
        if token:
            reply["token"] = token
        return reply

    def api_register(self):
        body = self.json_body()
        if body is None:
            return self.json(400, {"error": "Bad request."})
        name, password = body.get("username"), body.get("password")
        if not isinstance(name, str) or not USERNAME_RE.match(name):
            return self.json(400, {"error": "Use 3 to 16 letters, numbers or underscores for the username."})
        if not valid_password(password, PLAYER_PASSWORD_MIN):
            return self.json(400, {"error": f"Use a password of {PLAYER_PASSWORD_MIN} to {PASSWORD_MAX} characters."})
        if REGISTER_IP.blocked(self.ip()):
            return self.json(429, {"error": "Too many new accounts from your connection. Try again in an hour."})
        key = name.lower()
        with self.store.lock:
            users = self.store.data["users"]
            if key in users:
                return self.json(409, {"error": "That username is taken. Pick another, or log in."})
            if len(users) >= MAX_ACCOUNTS:
                return self.json(503, {"error": "Registration is closed right now."})
        ip = self.ip()
        if not REGISTER_IP.reserve(ip):
            return self.json(429, {"error": "Too many new accounts from your connection. Try again in an hour."})
        committed = False
        try:
            if not PBKDF2_SLOTS.acquire(blocking=False):
                return self.json(429, {"error": "Server is busy. Try again in a moment."})
            try:
                record = hash_password(password)  # slow part outside the lock
            finally:
                PBKDF2_SLOTS.release()
            with self.store.lock:
                users = self.store.data["users"]
                if key in users:
                    return self.json(409, {"error": "That username is taken. Pick another, or log in."})
                if len(users) >= MAX_ACCOUNTS:
                    return self.json(503, {"error": "Registration is closed right now."})
                REGISTER_IP.release(ip, record_hit=True)
                committed = True
                self.store.prune_sessions()
                users[key] = {"name": name, "created": now(), "seen": now(), **record}
                token = self.store.new_session(key)
                self.store.save()
                reply = self.access_reply(key, token)
        finally:
            if not committed:
                REGISTER_IP.release(ip, record_hit=False)
        self.log_message("registered %s", name)
        self.json(200, reply)

    def api_login(self):
        body = self.json_body()
        if body is None:
            return self.json(400, {"error": "Bad request."})
        name, password = body.get("username"), body.get("password")
        if (not isinstance(name, str) or not isinstance(password, str)
                or not name.strip() or not password
                or len(password) > PASSWORD_MAX or len(name) > 32):
            return self.json(400, {"error": "Enter your username and password."})
        ip = self.ip()
        key = name.lower()
        if not LOGIN_FAIL_IP.reserve(ip):
            return self.json(429, {"error": "Too many wrong passwords. Wait 15 minutes and try again."})
        if not LOGIN_FAIL_USER.reserve(key):
            LOGIN_FAIL_IP.release(ip, record_hit=False)
            return self.json(429, {"error": "Too many wrong passwords. Wait 15 minutes and try again."})
        failed = False
        try:
            with self.store.lock:
                user = self.store.data["users"].get(key)
                record = dict(user) if user else None
            if not PBKDF2_SLOTS.acquire(blocking=False):
                return self.json(429, {"error": "Server is busy. Try again in a moment."})
            try:
                password_ok = check_password(password, record or _DUMMY)  # same cost whether or not the name exists
            finally:
                PBKDF2_SLOTS.release()
            if record is None or not password_ok:
                failed = True
                return self.json(401, {"error": "Wrong username or password."})
            with self.store.lock:
                if key not in self.store.data["users"]:
                    failed = True
                    return self.json(401, {"error": "Wrong username or password."})
                self.store.prune_sessions()
                token = self.store.new_session(key)
                self.store.data["users"][key]["seen"] = now()
                self.store.save()
                reply = self.access_reply(key, token)
        finally:
            LOGIN_FAIL_IP.release(ip, record_hit=failed)
            LOGIN_FAIL_USER.release(key, record_hit=failed)
        LOGIN_FAIL_USER.clear(key)
        self.json(200, reply)

    def api_me(self):
        with self.store.lock:
            key = self.store.session_user(self.bearer())
            if key is None:
                return self.json(401, {"error": "Your login has expired. Log in again."})
            user = self.store.data["users"][key]
            if now() - user.get("seen", 0) > LAST_SEEN_STEP:
                user["seen"] = now()
                self.store.save()
            reply = self.access_reply(key)
        self.json(200, reply)

    def api_mods(self):
        """The mod jars in the R2 bucket, each with a download link that works for 15 minutes. Whitelisted players only:
        the R2 keys stay on this server, so the launcher never holds anything that could list or fetch the bucket.
        ?channel=development lists the development bucket instead, for players who are also developers."""
        query = parse_qs(self.path.split("?", 1)[1], max_num_fields=20) if "?" in self.path else {}
        channel = query.get("channel", ["main"])[0]
        if channel not in ("main", "development"):
            return self.json(400, {"error": "Unknown channel."})
        development = channel == "development"
        with self.store.lock:
            key = self.store.session_user(self.bearer())
            allowed = key is not None and self.store.is_whitelisted(key)
            developer = key is not None and self.store.is_developer(key)
        if key is None:
            return self.json(401, {"error": "Your login has expired. Log in again."})
        if not allowed:
            return self.json(403, {"error": "You don't have access to this modpack."})
        if development and not developer:
            return self.json(403, {"error": "Only developers can use the Development channel."})
        client = self.r2config.client(R2_DEVELOPMENT_BUCKET) if development else self.r2config.client()
        if client is None:
            return self.json(503, {"error": "The mod storage is not set up on the server yet."})
        try:
            items = self._list_mods_cached(client)
        except R2Error as e:
            self.log_message("api/mods: %s", e)
            return self.json(503, {"error": "The mod storage did not answer. Try again in a minute."})
        filtered = []
        for name, size, _, etag in items:
            # Top-level .jar files only; anything with a folder, odd name, deprecated mod, or Windows-invalid char is left alone.
            if (not name or name != name.strip() or not name.lower().endswith(".jar")
                    or "/" in name or "\\" in name or ".." in name
                    or name.startswith(".") or WINDOWS_RESERVED_RE.match(name)
                    or is_deprecated_mod_jar(name)
                    or any(ord(ch) < 32 or ch in '<>:"|?*' for ch in name)):
                continue
            filtered.append((name, size, etag))
        if development and not filtered:
            # An empty list would make the launcher remove every mod it installed.
            return self.json(503, {"error": "The development bucket has no mods in it yet."})
        listing_hash = hashlib.sha256(
            "".join(f"{n}|{s}|{e}\n" for n, s, e in sorted(filtered, key=lambda x: (x[0].lower(), x[0]))).encode("utf-8")
        ).hexdigest()[:32]
        listing_etag = f'"{listing_hash}"'
        if self._etag_matches(self.headers.get("If-None-Match", ""), listing_etag):
            return self.send(304, b"", None, {"ETag": listing_etag})
        if self.command == "HEAD":
            return self.send(200, b"", "application/json; charset=utf-8", {"ETag": listing_etag})
        files = [{"name": name, "size": size, "etag": etag, "url": client.presign_get(name)}
                 for name, size, etag in filtered]
        self.json(200, {"channel": channel, "files": files}, {"ETag": listing_etag})

    @staticmethod
    def _etag_matches(if_none_match, current_etag):
        if not if_none_match:
            return False
        want = current_etag.strip().strip('"')
        for part in if_none_match.split(","):
            token = part.strip()
            if token == "*":
                return True
            if token.startswith(("W/", "w/")):
                token = token[2:].strip()
            if token.strip('"') == want:
                return True
        return False

    def api_logout(self):
        token = self.bearer()
        with self.store.lock:
            if token and self.store.data["sessions"].pop(token_key(token), None):
                self.store.save()
        self.json(200, {"ok": True})

    # --------------------------------------------------------------------- admin session

    def cookie(self, name):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def cookie_header(self, value, max_age):
        flags = "; Secure" if self.secure_cookie else ""
        return f"oa_admin={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{flags}"

    def admin_session(self):
        token = self.cookie("oa_admin")
        if not token:
            return None
        with self.admin_lock:
            s = self.admin_sessions.get(token)
            t = time.monotonic()
            if s and (t - s["seen"] > ADMIN_SESSION_IDLE or t - s["created"] > ADMIN_SESSION_MAX):
                del self.admin_sessions[token]
                s = None
            if s:
                s["seen"] = t
            return s

    def require_admin(self, allow_must_change=False):
        """The admin session, or None after answering (redirect to login, or to the forced credential change)."""
        s = self.admin_session()
        if s is None:
            self.redirect("/admin/login")
            return None
        with self.store.lock:
            must_change = self.store.data["admin"].get("must_change")
        if must_change and not allow_must_change:
            self.redirect("/admin/credentials")
            return None
        return s

    def admin_form(self, s):
        """The posted form, or None after answering when the CSRF token or Origin is wrong."""
        form = self.form_body()
        if form is None or self.bad_origin() or not hmac.compare_digest(form.get("csrf", ""), s["csrf"]):
            self.form_expired()
            return None
        return form

    def bad_origin(self):
        origin = self.headers.get("Origin")
        if origin is None:
            return False
        scheme = "https" if self.secure_cookie else "http"
        host = self.headers.get("Host", "")
        return not host or origin.lower() != f"{scheme}://{host}".lower()

    def form_expired(self):
        self.html(page("Expired", "<h1>That form expired</h1><p><a href='/admin'>Back to the panel</a></p>"), 400)

    def admin_top(self, s, active, title):
        """The header every panel page shares: title, who is signed in, and the section tabs."""
        with self.store.lock:
            admin_name = self.store.data["admin"]["name"]
        tabs = "".join(f'<a href="{href}"{" class=on" if key == active else ""}>{label}</a>'
                       for key, href, label in (("whitelist", "/admin", "Whitelist"),
                                                ("files", "/admin/files", "Upload files")))
        return f"""<div class="top"><div><div class="eyebrow">OALGOCRAFT · ADMIN</div><h1>{esc(title)}</h1></div>
<div><span class="muted">Signed in as <b>{esc(admin_name)}</b> · <a href="/admin/credentials">change login</a></span>
<form method="post" action="/admin/logout" class="inline">{self.csrf_field(s)} <button class="small">Sign out</button></form></div></div>
<nav>{tabs}</nav>"""

    def csrf_field(self, s):
        return f'<input type="hidden" name="csrf" value="{esc(s["csrf"])}">'

    # --------------------------------------------------------------------- admin pages

    def admin_login_page(self, error=None, status=200):
        err = f'<div class="msg err">{esc(error)}</div>' if error else ""
        self.html(page("Admin login", f"""
<div class="card narrow"><div class="eyebrow">OALGOCRAFT · ADMIN</div><h1>Sign in</h1>{err}
<form method="post" action="/admin/login">
<label for="u">Admin username</label><input id="u" type="text" name="username" autocomplete="username" maxlength="32" autofocus required>
<label for="p">Password</label><input id="p" type="password" name="password" autocomplete="current-password" maxlength="128" required>
<button type="submit">Sign in</button></form></div>"""), status)

    def admin_login(self):
        ip = self.ip()
        if self.bad_origin():
            return self.form_expired()
        form = self.form_body()
        if form is None:
            return self.admin_login_page("Bad request.", 400)
        name, password = form.get("username", ""), form.get("password", "")
        if not ADMIN_FAIL_IP.reserve(ip):
            return self.admin_login_page("Too many wrong attempts. Wait 15 minutes.", 429)
        failed = False
        try:
            if not name.strip() or not password or len(password) > PASSWORD_MAX:
                failed = True
                self.log_message("admin login failed")
                return self.admin_login_page("Wrong username or password.", 401)
            with self.store.lock:
                admin = dict(self.store.data["admin"])
            if not PBKDF2_SLOTS.acquire(blocking=False):
                return self.admin_login_page("Server is busy. Try again in a moment.", 429)
            try:
                ok = check_password(password, admin)
            finally:
                PBKDF2_SLOTS.release()
            ok = ok and hmac.compare_digest(name.encode(), admin["name"].encode())
            if not ok:
                failed = True
                self.log_message("admin login failed")
                return self.admin_login_page("Wrong username or password.", 401)
        finally:
            ADMIN_FAIL_IP.release(ip, record_hit=failed)
        ADMIN_FAIL_IP.clear(ip)
        token = secrets.token_urlsafe(32)
        with self.admin_lock:
            t = time.monotonic()
            for k in [k for k, s in self.admin_sessions.items()
                      if t - s["seen"] > ADMIN_SESSION_IDLE or t - s["created"] > ADMIN_SESSION_MAX]:
                del self.admin_sessions[k]
            while len(self.admin_sessions) >= MAX_ADMIN_SESSIONS:
                oldest = min(self.admin_sessions, key=lambda k: self.admin_sessions[k]["seen"])
                del self.admin_sessions[oldest]
            self.admin_sessions[token] = {"csrf": secrets.token_urlsafe(24), "created": t, "seen": t}
        self.log_message("admin signed in")
        self.redirect("/admin/credentials" if admin.get("must_change") else "/admin",
                      {"Set-Cookie": self.cookie_header(token, ADMIN_SESSION_MAX)})

    def admin_logout(self):
        s = self.admin_session()
        if s and self.admin_form(s) is None:
            return
        token = self.cookie("oa_admin")
        with self.admin_lock:
            self.admin_sessions.pop(token, None)
        self.redirect("/admin/login", {"Set-Cookie": self.cookie_header("", 0)})

    def admin_credentials_page(self, error=None, status=200):
        s = self.require_admin(allow_must_change=True)
        if s is None:
            return
        with self.store.lock:
            admin = self.store.data["admin"]
            forced, current_name = admin.get("must_change"), admin["name"]
        intro = ("<p>This is the first sign-in with the one-time login. Choose your own admin username and password "
                 "now; the one-time login stops working.</p>") if forced else \
                '<p><a href="/admin">← Back to the panel</a></p>'
        err = f'<div class="msg err">{esc(error)}</div>' if error else ""
        self.html(page("Admin login", f"""
<div class="card narrow"><div class="eyebrow">OALGOCRAFT · ADMIN</div><h1>Choose your admin login</h1>{intro}{err}
<form method="post" action="/admin/credentials">{self.csrf_field(s)}
<label for="c">Current password</label><input id="c" type="password" name="current" autocomplete="current-password" maxlength="128" required>
<label for="u">New admin username</label><input id="u" type="text" name="username" value="{esc(current_name if not forced else '')}" autocomplete="username" maxlength="32" required>
<label for="p">New password (at least {ADMIN_PASSWORD_MIN} characters)</label><input id="p" type="password" name="password" autocomplete="new-password" maxlength="128" required>
<label for="p2">New password again</label><input id="p2" type="password" name="password2" autocomplete="new-password" maxlength="128" required>
<button type="submit">Save</button></form></div>"""), status)

    def admin_credentials(self):
        s = self.require_admin(allow_must_change=True)
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        ip = self.ip()
        name, password = form.get("username", "").strip(), form.get("password", "")
        current = form.get("current", "")
        if not ADMIN_FAIL_IP.reserve(ip):
            return self.admin_credentials_page("Too many wrong attempts. Wait 15 minutes.", 429)
        failed = False
        try:
            with self.store.lock:
                admin = dict(self.store.data["admin"])
            if not current or len(current) > PASSWORD_MAX:
                failed = True
                return self.admin_credentials_page("The current password is wrong.", 400)
            if not PBKDF2_SLOTS.acquire(blocking=False):
                return self.admin_credentials_page("Server is busy. Try again in a moment.", 429)
            try:
                current_ok = check_password(current, admin)
            finally:
                PBKDF2_SLOTS.release()
            if not current_ok:
                failed = True
                return self.admin_credentials_page("The current password is wrong.", 400)
        finally:
            ADMIN_FAIL_IP.release(ip, record_hit=failed)
        ADMIN_FAIL_IP.clear(ip)
        if not USERNAME_RE.match(name):
            return self.admin_credentials_page("Use 3 to 16 letters, numbers or underscores for the username.", 400)
        if admin.get("must_change") and name.lower() == "admin":
            return self.admin_credentials_page("Pick a username other than “admin”.", 400)
        if not valid_password(password, ADMIN_PASSWORD_MIN):
            return self.admin_credentials_page(f"The password needs {ADMIN_PASSWORD_MIN} to {PASSWORD_MAX} characters.", 400)
        if password != form.get("password2"):
            return self.admin_credentials_page("The two new passwords are different.", 400)
        # current was already verified against admin above, avoiding a redundant 3rd PBKDF2 hash.
        if hmac.compare_digest(password.encode("utf-8"), current.encode("utf-8")):
            return self.admin_credentials_page("Choose a new password, not the current one.", 400)
        if not PBKDF2_SLOTS.acquire(blocking=False):
            return self.admin_credentials_page("Server is busy. Try again in a moment.", 429)
        try:
            record = hash_password(password)
        finally:
            PBKDF2_SLOTS.release()
        with self.store.lock:
            self.store.data["admin"] = {"name": name, "must_change": False, **record}
            self.store.save()
        remove_first_login_file()
        # Sign every other admin session out; keep this one.
        token = self.cookie("oa_admin")
        with self.admin_lock:
            for k in [k for k in self.admin_sessions if k != token]:
                del self.admin_sessions[k]
        self.log_message("admin login changed")
        self.redirect("/admin?m=saved")

    def admin_home(self):
        s = self.require_admin()
        if s is None:
            return
        query = parse_qs(self.path.split("?", 1)[1], max_num_fields=20) if "?" in self.path else {}
        messages = {"play_on": "Play is on. Players can start the game again.",
                    "play_off": "Play is off. Launchers show your message and keep Play grayed out.",
                    "saved": "Admin login saved.", "added": "Added to the whitelist.", "removed": "Removed from the whitelist.",
                    "deleted": "Account deleted.", "bad": "Use 3 to 16 letters, numbers or underscores.",
                    "full": "The whitelist is full.", "exists": "That name is already on the whitelist.",
                    "dev_on": "The account is now a developer.", "dev_off": "The account is no longer a developer.",
                    "gone": "That account no longer exists."}
        m = query.get("m", [""])[0]
        note = f'<div class="msg{" err" if m in ("bad", "full", "exists", "gone") else ""}">{esc(messages[m])}</div>' if m in messages else ""
        csrf = self.csrf_field(s)

        with self.store.lock:
            data = self.store.data
            play = self.store.play()
            whitelist = sorted((k, dict(v)) for k, v in data["whitelist"].items())
            users = sorted((k, dict(v)) for k, v in data["users"].items())
            wl = set(data["whitelist"])
        accounts = dict(users)

        rows = []
        for key, entry in whitelist:
            account = accounts.get(key)
            status = (f'<span class="ok">registered {esc(fmt_time(account["created"]))}</span>' if account
                      else '<span class="no">not registered yet</span>')
            rows.append(f"""<tr><td class="name">{esc(entry["name"])}</td><td>{status}</td>
<td class="r"><form method="post" action="/admin/whitelist/remove">{csrf}
<input type="hidden" name="username" value="{esc(key)}"><button class="small danger">Remove</button></form></td></tr>""")
        wl_table = ("<table><tr><th>Name</th><th>Launcher account</th><th></th></tr>" + "".join(rows) + "</table>"
                    if rows else '<p class="muted">Nobody yet. Add a name above.</p>')

        urows = []
        for key, u in users:
            if key in wl:
                access = '<span class="ok">✔ has access</span>'
                action = f"""<form method="post" action="/admin/whitelist/remove">{csrf}
<input type="hidden" name="username" value="{esc(key)}"><button class="small">Revoke</button></form>"""
            else:
                access = '<span class="no">no access</span>'
                action = f"""<form method="post" action="/admin/whitelist/add">{csrf}
<input type="hidden" name="username" value="{esc(u["name"])}"><button class="small">Grant</button></form>"""
            developer = u.get("developer") is True
            role = '<b class="ok">Developer</b>' if developer else '<span class="no">Player</span>'
            urows.append(f"""<tr><td class="name">{esc(u["name"])}</td><td>{access}</td><td>{role}</td>
<td class="muted">{esc(fmt_time(u.get("created")))}</td><td class="muted">{esc(fmt_time(u.get("seen")))}</td>
<td class="r nowrap">{action}
<form method="post" action="/admin/account/developer">{csrf}<input type="hidden" name="username" value="{esc(key)}">
<input type="hidden" name="developer" value="{"0" if developer else "1"}">
<button class="small">{"Remove dev" if developer else "Make dev"}</button></form>
<form method="post" action="/admin/account/delete">{csrf}<input type="hidden" name="username" value="{esc(key)}">
<button class="small danger">Delete</button></form></td></tr>""")
        users_table = ("<table><tr><th>Account</th><th>Access</th><th>Role</th><th>Registered</th><th>Last seen</th><th></th></tr>"
                       + "".join(urows) + "</table>" if urows else '<p class="muted">No launcher accounts yet.</p>')

        self.html(page("Whitelist", f"""
{self.admin_top(s, "whitelist", "Player whitelist")}
{note}
<div class="card{"" if play["enabled"] else " off"}"><h2>Play button</h2>
<form method="post" action="/admin/play">{csrf}
<label class="switch"><input type="checkbox" name="enabled" value="1" aria-label="Play button on"{" checked" if play["enabled"] else ""}
 data-autosave><span class="track"></span>
<span>{"Play is <b class=ok>on</b>: players can start the game." if play["enabled"]
       else "Play is <b class=bad>off</b>: the launcher grays out Play and shows the message below."}</span></label>
<label for="pm">Message players see while Play is off</label>
<textarea id="pm" name="message" maxlength="{PLAY_MESSAGE_MAX}">{esc(play["message"])}</textarea>
<button type="submit">Save</button></form>
<p class="muted">Open launchers check again every minute, and always just before starting the game.</p></div>
<div class="card"><h2>Add a player</h2>
<form method="post" action="/admin/whitelist/add" class="row">{csrf}
<div><label for="n">Launcher username</label><input id="n" type="text" name="username" maxlength="16" required
 pattern="[A-Za-z0-9_]{{3,16}}" placeholder="e.g. Steve_42"></div><button type="submit">Add to whitelist</button></form>
<p class="muted">Players on this list can use the launcher. You can add a name before the player registers it.</p></div>
<div class="card"><h2>On the whitelist ({len(whitelist)})</h2>{wl_table}</div>
<div class="card"><h2>Launcher accounts ({len(users)})</h2>
<p class="muted">Anyone can register. Grant access only to accounts you recognise. If someone else took a friend's
name, delete that account so your friend can register it. <b>Make dev</b> marks an account as a developer for the
launcher; it does not give access by itself.</p>{users_table}</div>"""))

    def admin_play(self):
        s = self.require_admin()
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        enabled = form.get("enabled") == "1"
        message = " ".join(form.get("message", "").split())[:PLAY_MESSAGE_MAX] or PLAY_OFF_DEFAULT
        with self.store.lock:
            self.store.data["play"] = {"enabled": enabled, "message": message}
            self.store.save()
        self.log_message("play %s", "on" if enabled else "off")
        self.redirect("/admin?m=" + ("play_on" if enabled else "play_off"))

    def admin_whitelist_add(self):
        s = self.require_admin()
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        name = form.get("username", "").strip()
        if not USERNAME_RE.match(name):
            return self.redirect("/admin?m=bad")
        key = name.lower()
        with self.store.lock:
            wl = self.store.data["whitelist"]
            if key in wl:
                return self.redirect("/admin?m=exists")
            if len(wl) >= MAX_WHITELIST:
                return self.redirect("/admin?m=full")
            account = self.store.data["users"].get(key)
            wl[key] = {"name": account["name"] if account else name, "added": now()}
            self.store.save()
        self.log_message("whitelist add %s", key)
        self.redirect("/admin?m=added")

    def admin_whitelist_remove(self):
        s = self.require_admin()
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        key = form.get("username", "").strip().lower()
        with self.store.lock:
            if self.store.data["whitelist"].pop(key, None) is not None:
                self.store.save()
        self.log_message("whitelist remove %s", key)
        self.redirect("/admin?m=removed")

    def admin_account_delete(self):
        s = self.require_admin()
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        key = form.get("username", "").strip().lower()
        with self.store.lock:
            if self.store.data["users"].pop(key, None) is not None:
                self.store.drop_sessions(key)
                self.store.save()
        self.log_message("account delete %s", key)
        self.redirect("/admin?m=deleted")

    def admin_account_developer(self):
        s = self.require_admin()
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        key = form.get("username", "").strip().lower()
        developer = form.get("developer") == "1"  # the wanted state, so an old page or a double click cannot flip it back
        with self.store.lock:
            user = self.store.data["users"].get(key)
            if user is None:
                return self.redirect("/admin?m=gone")
            if developer != self.store.is_developer(key):
                if developer:
                    user["developer"] = True
                else:
                    user.pop("developer", None)
                self.store.save()
        self.log_message("developer %s %s", "on" if developer else "off", key)
        self.redirect("/admin?m=" + ("dev_on" if developer else "dev_off"))

    # --------------------------------------------------------------------- mod files (Cloudflare R2)

    def flash(self, s, ok, text, items=()):
        with self.admin_lock:
            s["flash"] = (ok, text, list(items))

    def take_flash(self, s):
        with self.admin_lock:
            f = s.pop("flash", None)
        if not f:
            return ""
        ok, text, items = f
        lines = "".join(f"<li>{esc(i)}</li>" for i in items)
        return f'<div class="msg{"" if ok else " err"}">{esc(text)}{"<ul>" + lines + "</ul>" if lines else ""}</div>'

    def admin_files(self):
        s = self.require_admin()
        if s is None:
            return
        note = self.take_flash(s)
        csrf = self.csrf_field(s)
        cfg = self.r2config.load()
        client = self.r2config.client()

        if client is None:
            listing = ('<p class="muted">Add the R2 keys under <b>Storage settings</b> below first; then the files in '
                       'the bucket show here.</p>')
            count = ""
        else:
            try:
                items = sorted(client.list(), key=lambda i: i[0].lower())
            except R2Error as e:
                items, listing, count = None, f'<div class="msg err">{esc(e)}</div>', ""
            if items is not None:
                from urllib.parse import quote
                total = sum(item[1] for item in items)
                count = f" ({len(items)} · {fmt_size(total)})"
                rows = "".join(f"""<tr><td class="name">{esc(key)}</td><td class="num">{esc(fmt_size(size))}</td>
<td class="muted num">{esc(modified[:16].replace("T", " "))}</td>
<td class="r"><a href="/admin/files/delete?key={esc(quote(key, safe=''))}">Delete</a></td></tr>"""
                               for key, size, modified, _ in items)
                listing = ("<table><tr><th>File</th><th class='r'>Size</th>"
                           "<th class='r'>Uploaded (UTC)</th><th></th></tr>" + rows + "</table>"
                           if rows else '<p class="muted">The bucket is empty. Upload the first .jar above.</p>')
                if len(items) >= MAX_LIST:
                    listing += f'<p class="muted">Only the first {MAX_LIST} files are shown.</p>'

        disabled = "" if client else " disabled"
        key_hint = (f"saved, ends in …{esc(cfg['access_key'][-4:])}" if cfg["access_key"] else "not set")
        secret_hint = "saved (hidden)" if cfg["secret_key"] else "not set"
        self.html(page("Upload files", f"""
{self.admin_top(s, "files", "Mod files")}
{note}
<div class="card"><h2>Upload files</h2>
<form method="post" action="/admin/files/upload" enctype="multipart/form-data">{csrf}
<label for="f">Choose one or more .jar files (up to {MAX_UPLOAD // (1024 * 1024)} MB in total)</label>
<input id="f" type="file" name="file" accept=".jar,application/java-archive" multiple required{disabled}>
<button type="submit"{disabled}>Upload to the drive</button></form>
<p class="muted">Only .jar files are accepted. A file with the same name as one already in the drive replaces it.
Big uploads take a while: keep this page open until it reloads.</p></div>
<div class="card"><h2>Files in the drive{esc(count)}</h2>{listing}</div>
<div class="card"><h2>Storage settings</h2>
<p class="muted">Cloudflare R2 bucket the mod files go to. Make the keys in Cloudflare: R2 → Manage API tokens →
Create API token, permission <b>Object Read &amp; Write</b>, limited to this bucket. Keep the bucket private.</p>
<form method="post" action="/admin/files/settings">{csrf}
<label for="e">R2 bucket URL</label><input id="e" type="text" name="url" value="{esc(cfg['endpoint'].strip().rstrip('/') + '/' + cfg['bucket'].strip())}" maxlength="200" required spellcheck="false">
<label for="a">Access Key ID ({key_hint})</label><input id="a" type="text" name="access_key" maxlength="128" autocomplete="off" spellcheck="false" placeholder="leave empty to keep the saved one">
<label for="k">Secret Access Key ({secret_hint})</label><input id="k" type="password" name="secret_key" maxlength="128" autocomplete="new-password" placeholder="leave empty to keep the saved one">
<button type="submit">Save and test</button></form></div>"""))

    def admin_files_settings(self):
        s = self.require_admin()
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        cfg = self.r2config.load()
        endpoint, _, bucket = form.get("url", "").strip().rstrip("/").rpartition("/")
        access_key = form.get("access_key", "").strip() or cfg["access_key"]
        secret_key = form.get("secret_key", "").strip() or cfg["secret_key"]
        problem = None
        if not R2_ENDPOINT_RE.match(endpoint):
            problem = "The URL must look like https://<account id>.r2.cloudflarestorage.com/<bucket>"
        elif not R2_BUCKET_RE.match(bucket):
            problem = "The bucket name is not valid."
        elif not R2_KEY_RE.match(access_key or "") or not R2_KEY_RE.match(secret_key or ""):
            problem = "Paste both keys: letters and numbers only, as Cloudflare shows them."
        if problem:
            self.flash(s, False, problem)
            return self.redirect("/admin/files")
        self.r2config.save({"endpoint": endpoint, "bucket": bucket, "access_key": access_key, "secret_key": secret_key})
        self.invalidate_mods_cache()
        self.log_message("r2 settings saved")
        try:
            test_client = R2(endpoint, bucket, access_key, secret_key)
            n = len(test_client.list())
            self.flash(s, True, f"Saved. Connected to the bucket: {n} file{'s' if n != 1 else ''} in it.")
        except R2Error as e:
            self.flash(s, False, f"Saved, but the test failed: {e}")
        self.redirect("/admin/files")

    def admin_files_upload(self):
        s = self.require_admin()
        if s is None:
            return
        if self.bad_origin():
            return self.form_expired()
        content_type = self.headers.get("Content-Type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()
        match = re.search(r'(?:^|;)\s*boundary=(?:"([^"]{1,70})"|([^\s;,]{1,70}))', content_type, re.I)
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if media_type != "multipart/form-data" or not match or length <= 0:
            return self.form_expired()
        boundary = (match.group(1) or match.group(2)).encode("latin-1")
        if length > MAX_UPLOAD:
            self.flash(s, False, f"That is too much at once: at most {MAX_UPLOAD // (1024 * 1024)} MB per upload.")
            return self.redirect("/admin/files")
        client = self.r2config.client()
        if client is None:
            self.flash(s, False, "Add the R2 keys under Storage settings first.")
            return self.redirect("/admin/files")
        import shutil
        if shutil.disk_usage(self.upload_dir).free < length + 200 * 1024 * 1024:
            self.flash(s, False, "The server's disk is too full to take this upload.")
            return self.redirect("/admin/files")
        if not self.upload_lock.acquire(blocking=False):
            self.flash(s, False, "Another upload is still running. Try again when it is done.")
            return self.redirect("/admin/files")

        spools, state = [], {"csrf": False}

        def on_field(name, value):
            if name == "csrf":
                state["csrf"] = hmac.compare_digest(value, s["csrf"].encode())

        def on_file(name, filename):
            if not state["csrf"]:
                raise UploadRejected("csrf")
            if len(spools) >= MAX_UPLOAD_FILES:
                raise UploadRejected(f"Too many files at once (at most {MAX_UPLOAD_FILES}).")
            spool = SpoolFile(self.upload_dir, filename)
            spools.append(spool)
            return spool

        try:
            deadline = time.monotonic() + UPLOAD_MAX_SECONDS
            self.connection.settimeout(min(60.0, float(UPLOAD_MAX_SECONDS)))    # bounded per-read + total deadline
            try:
                read_multipart(
                    self.rfile, length, boundary, on_field, on_file,
                    deadline=deadline, on_timeout_update=self.connection.settimeout,
                )
            except UploadRejected as e:
                if str(e) == "csrf":
                    return self.form_expired()
                self.flash(s, False, str(e))
                return self.redirect("/admin/files")
            except OSError:
                return                         # the browser went away mid-upload
            for spool in spools:
                spool.close()
            if not state["csrf"]:
                return self.form_expired()
            chosen = [sp for sp in spools if sp.original]
            if not chosen:
                self.flash(s, False, "Choose at least one .jar file.")
                return self.redirect("/admin/files")
            done, failed, seen_names = [], [], set()
            session_ctx = client.session() if hasattr(client, "session") else contextlib.nullcontext()
            with session_ctx:
                for sp in chosen:
                    if sp.error:
                        failed.append(f"{sp.original}: {sp.error}")
                        continue
                    low_name = sp.name.lower()
                    if low_name in seen_names:
                        failed.append(f"{sp.original}: duplicate file name in this upload ({sp.name})")
                        continue
                    seen_names.add(low_name)
                    try:
                        replaced = client.exists(sp.name)
                        client.put_file(sp.name, sp.path, sp.sha.hexdigest(), sp.size)
                    except R2Error as e:
                        failed.append(f"{sp.name}: {e}")
                        continue
                    done.append(f"{sp.name} ({fmt_size(sp.size)}){' — replaced the old one' if replaced else ''}")
                    self.log_message("uploaded %s (%d bytes)", sp.name, sp.size)
            if done:
                self.invalidate_mods_cache()
            if failed:
                details = [f"Failed: {x}" for x in failed] + [f"Uploaded: {x}" for x in done]
                self.flash(s, False, f"Uploaded {len(done)} of {len(chosen)}.", details)
            else:
                self.flash(s, True, f"Uploaded {len(done)} file{'s' if len(done) != 1 else ''}:", done)
            self.redirect("/admin/files")
        finally:
            for spool in spools:
                spool.discard()
            self.upload_lock.release()

    def file_key_from(self, raw):
        key = raw or ""
        return key if key.strip() and len(key) <= 1024 and "\n" not in key and "\r" not in key else None

    def admin_files_delete_page(self):
        s = self.require_admin()
        if s is None:
            return
        query = parse_qs(self.path.split("?", 1)[1], max_num_fields=20) if "?" in self.path else {}
        key = self.file_key_from(query.get("key", [""])[0])
        if key is None:
            return self.redirect("/admin/files")
        self.html(page("Delete file", f"""
<div class="card narrow"><div class="eyebrow">OALGOCRAFT · ADMIN</div><h1>Delete this file?</h1>
<p class="name">{esc(key)}</p><p class="muted">It is removed from the drive for good.</p>
<form method="post" action="/admin/files/delete">{self.csrf_field(s)}<input type="hidden" name="key" value="{esc(key)}">
<button type="submit" class="danger">Delete</button> &nbsp; <a href="/admin/files">Cancel</a></form></div>"""))

    def admin_files_delete(self):
        s = self.require_admin()
        if s is None:
            return
        form = self.admin_form(s)
        if form is None:
            return
        key = self.file_key_from(form.get("key"))
        client = self.r2config.client()
        if key is None or client is None:
            return self.redirect("/admin/files")
        try:
            client.delete(key)
            self.invalidate_mods_cache()
            self.flash(s, True, f"Deleted {key}.")
            self.log_message("deleted file %s", key)
        except R2Error as e:
            self.flash(s, False, f"Could not delete {key}: {e}")
        self.redirect("/admin/files")


# --------------------------------------------------------------------------------------------- server

class Server(ThreadingMixIn, HTTPServer):
    """A thread per connection, at most MAX_CONCURRENT at once, with TLS done in the worker thread
    so a slow handshake never holds up the accept loop."""

    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, address, handler, cert=None, key=None):
        self.cert, self.key = cert, key
        self.tls_context, self.tls_stamp, self.tls_checked = None, None, 0.0
        self.tls_lock = threading.Lock()
        if cert:
            self.tls()
        self.slots = threading.BoundedSemaphore(MAX_CONCURRENT)
        self.per_ip = {}
        self.per_ip_lock = threading.Lock()
        super().__init__(address, handler)

    def _leave(self, ip):
        with self.per_ip_lock:
            n = self.per_ip.get(ip, 1) - 1
            if n <= 0:
                self.per_ip.pop(ip, None)
            else:
                self.per_ip[ip] = n
        self.slots.release()

    def process_request(self, request, client_address):
        ip = client_address[0]
        with self.per_ip_lock:
            busy = self.per_ip.get(ip, 0) >= MAX_PER_IP
            if not busy:
                busy = not self.slots.acquire(blocking=False)
            if not busy:
                self.per_ip[ip] = self.per_ip.get(ip, 0) + 1
        if busy:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._leave(ip)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._leave(client_address[0])

    def tls(self):
        """The TLS context, rebuilt when the certificate files change (Let's Encrypt renewals need no restart)."""
        with self.tls_lock:
            t = time.monotonic()
            if self.tls_context is not None and t - self.tls_checked < 60:
                return self.tls_context
            self.tls_checked = t
            try:
                stamp = (os.stat(self.cert).st_mtime_ns, os.stat(self.key).st_mtime_ns)
            except OSError:
                return self.tls_context
            if stamp != self.tls_stamp:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                try:
                    ctx.load_cert_chain(self.cert, self.key)
                except (ssl.SSLError, OSError) as e:
                    if self.tls_context is None:
                        raise
                    sys.stderr.write("could not reload the certificate, keeping the old one: %r\n" % e)
                    return self.tls_context
                if self.tls_context is not None:
                    sys.stderr.write("certificate reloaded\n")
                self.tls_context, self.tls_stamp = ctx, stamp
            return self.tls_context

    def finish_request(self, request, client_address):
        request.settimeout(SOCKET_TIMEOUT)
        if self.cert:
            try:
                request = self.tls().wrap_socket(request, server_side=True)
            except (ssl.SSLError, OSError):
                return
        try:
            self.RequestHandlerClass(request, client_address, self)
        finally:
            if self.cert:
                try:
                    request.close()
                except OSError:
                    pass

    def handle_error(self, request, client_address):
        pass  # broken connections and timeouts are normal on the internet


HERE = os.path.dirname(os.path.abspath(__file__))
FIRST_LOGIN_FILE = None


def remove_first_login_file():
    if FIRST_LOGIN_FILE and os.path.exists(FIRST_LOGIN_FILE):
        try:
            os.remove(FIRST_LOGIN_FILE)
        except OSError:
            pass


def ensure_certificate(cert, key):
    if os.path.exists(cert) and os.path.exists(key):
        return
    print("Making a self-signed TLS certificate (10 years) with openssl...")
    try:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-keyout", key, "-out", cert, "-days", "3650", "-subj", "/CN=oalgocraft-access"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        sys.exit("Could not make a certificate: openssl is missing or failed (%s).\n"
                 "Install openssl, or pass --cert and --key for a certificate you have." % e)
    try:
        os.chmod(key, 0o600)
    except OSError:
        pass


def fingerprint(cert):
    with open(cert, "r", encoding="ascii") as f:
        text = f.read()
    end = "-----END CERTIFICATE-----"
    first = text[text.index("-----BEGIN CERTIFICATE-----"):text.index(end) + len(end)]  # the server's own, not the chain
    der = ssl.PEM_cert_to_DER_cert(first)
    return hashlib.sha256(der).hexdigest().upper()


def main():
    global FIRST_LOGIN_FILE
    parser = argparse.ArgumentParser(description="OalgoCraft access server (launcher whitelist + admin panel).")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=6767)
    parser.add_argument("--data", default=os.path.join(HERE, "data"), help="folder for the data file and certificate")
    parser.add_argument("--cert", help="TLS certificate (PEM). Default: data/cert.pem, made on first start")
    parser.add_argument("--key", help="TLS private key (PEM). Default: data/key.pem")
    parser.add_argument("--insecure-http", action="store_true",
                        help="plain HTTP, for testing on this computer only: passwords travel unencrypted")
    parser.add_argument("--reset-admin", action="store_true", help="make a new one-time admin login, then start")
    args = parser.parse_args()

    os.makedirs(args.data, exist_ok=True)
    try:
        os.chmod(args.data, 0o700)
    except OSError:
        pass
    store = Store(os.path.join(args.data, "access.json"))
    FIRST_LOGIN_FILE = os.path.join(args.data, "first-login.txt")

    if store.data["admin"] is None or args.reset_admin:
        name, password = store.reset_admin()
        _write_private(FIRST_LOGIN_FILE, lambda f: f.write(
            f"One-time admin login for the OalgoCraft panel (you choose your own at first sign-in):\n"
            f"  username: {name}\n  password: {password}\n"))
        print("=" * 64)
        print(" One-time admin login (also saved in %s):" % FIRST_LOGIN_FILE)
        print("   username: %s" % name)
        print("   password: %s" % password)
        print(" Sign in at /admin and choose your own login straight away.")
        print("=" * 64)

    with store.lock:
        store.prune_sessions()
        store.save()

    cert = key = None
    if not args.insecure_http:
        if bool(args.cert) != bool(args.key):
            sys.exit("Pass both --cert and --key together, or neither to use data/cert.pem and data/key.pem.")
        cert = args.cert or os.path.join(args.data, "cert.pem")
        key = args.key or os.path.join(args.data, "key.pem")
        if not args.cert:
            ensure_certificate(cert, key)
        print("Certificate SHA-256: %s" % fingerprint(cert))
        print("(only needed in the launcher for a self-signed certificate; a Let's Encrypt one needs nothing)")
    else:
        print("WARNING: plain HTTP. Use this only for testing on this computer.")

    Handler.store = store
    Handler.r2config = R2Config(os.path.join(args.data, "r2.json"))
    Handler.upload_dir = os.path.join(args.data, "uploads")
    os.makedirs(Handler.upload_dir, exist_ok=True)
    for leftover in os.listdir(Handler.upload_dir):   # parts of uploads cut off by a restart
        try:
            os.remove(os.path.join(Handler.upload_dir, leftover))
        except OSError:
            pass
    Handler.secure_cookie = cert is not None
    threading.stack_size(512 * 1024)
    server = Server((args.host, args.port), Handler, cert, key)
    prev_sigterm = None
    if hasattr(signal, "SIGTERM") and threading.current_thread() is threading.main_thread():
        def _handle_sigterm(_signum, _frame):
            threading.Thread(target=server.shutdown, daemon=True).start()
        prev_sigterm = signal.signal(signal.SIGTERM, _handle_sigterm)
    scheme = "https" if cert else "http"
    print("OalgoCraft access server %s on %s://%s:%d  (admin panel: /admin)" % (VERSION, scheme, args.host, args.port))
    sys.stdout.flush()
    try:
        server.serve_forever(poll_interval=1.0)
    except KeyboardInterrupt:
        pass
    finally:
        if prev_sigterm is not None:
            signal.signal(signal.SIGTERM, prev_sigterm)
        server.server_close()


if __name__ == "__main__":
    main()
