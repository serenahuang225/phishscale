import email
import imaplib
import re
import threading
import time
from abc import ABC, abstractmethod
from email.message import Message
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from phishscale.detectors.base import DetectionResult, DetectorError
from phishscale.detectors.message import read_env, truncate

GRAPH = "https://graph.microsoft.com/v1.0"
SCL_RE = re.compile(r"(?:^|;)\s*SCL:\s*(-?\d+)", re.IGNORECASE)
SFV_RE = re.compile(r"(?:^|;)\s*SFV:\s*([A-Z]+)", re.IGNORECASE)
BCL_RE = re.compile(r"(?:^|;)\s*BCL:\s*(-?\d+)", re.IGNORECASE)


class GraphCollectorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["graph"]
    tenant_id: str
    client_id: str
    client_secret_env: str
    mailbox: str | None = None
    timeout_s: float = Field(default=30, gt=0, le=600)


class ImapCollectorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["imap"]
    host: str
    port: int = Field(default=993, ge=1, le=65535)
    use_ssl: bool = True
    username_env: str
    password_env: str
    folders: dict[str, str] = Field(default_factory=lambda: {"inbox": "INBOX", "junk": "Junk"})
    timeout_s: float = Field(default=30, gt=0, le=600)


def validate_collector(collector: dict[str, Any]) -> dict[str, Any]:
    kind = (collector or {}).get("kind")
    model = {"graph": GraphCollectorConfig, "imap": ImapCollectorConfig}.get(kind)
    if model is None:
        raise ValueError("collector.kind must be 'graph' or 'imap'")
    try:
        return model.model_validate(collector).model_dump()
    except ValidationError as exc:
        details = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {'unknown field' if e['type'] == 'extra_forbidden' else e['msg']}" for e in exc.errors())
        raise ValueError(f"invalid {kind} collector: {details}") from None


def parse_spam_headers(headers: dict[str, str]) -> dict[str, Any]:
    lowered = {k.lower(): v for k, v in headers.items()}
    out: dict[str, Any] = {}
    forefront = lowered.get("x-forefront-antispam-report")
    if forefront:
        if m := SCL_RE.search(forefront):
            out["scl"] = int(m.group(1))
        if m := SFV_RE.search(forefront):
            out["sfv"] = m.group(1).upper()
    ms = lowered.get("x-microsoft-antispam")
    if ms and (m := BCL_RE.search(ms)):
        out["bcl"] = int(m.group(1))
    if "x-spam-status" in lowered:
        out["x_spam_status"] = truncate(lowered["x-spam-status"], 500)
    if "authentication-results" in lowered:
        out["authentication_results"] = truncate(lowered["authentication-results"], 1000)
    return out


def not_found() -> DetectionResult:
    return DetectionResult(flagged=None, raw={"status": "not_found"})


class Collector(ABC):
    @abstractmethod
    def find(self, message_id: str) -> DetectionResult: ...

    def close(self) -> None:
        return None


class GraphCollector(Collector):
    def __init__(self, collector_config: dict[str, Any], transport: httpx.BaseTransport | None = None, default_mailbox: str | None = None) -> None:
        cfg = GraphCollectorConfig.model_validate(collector_config)
        self.config = cfg
        self.mailbox = cfg.mailbox or default_mailbox
        if not self.mailbox:
            raise DetectorError("graph collector needs a mailbox address")
        self.secret = read_env(cfg.client_secret_env)
        self.client = httpx.Client(timeout=cfg.timeout_s, transport=transport)
        self._lock = threading.Lock()
        self._token: str | None = None
        self._token_expiry = 0.0
        self._folders: dict[str, str] = {}

    def _get_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_expiry - 60:
                return self._token
            resp = self.client.post(
                f"https://login.microsoftonline.com/{self.config.tenant_id}/oauth2/v2.0/token",
                data={
                    "client_id": self.config.client_id,
                    "client_secret": self.secret,
                    "scope": "https://graph.microsoft.com/.default",
                    "grant_type": "client_credentials",
                },
            )
            resp.raise_for_status()
            data = resp.json()
            self._token = data["access_token"]
            self._token_expiry = time.time() + float(data.get("expires_in", 3600))
            return self._token

    def _get(self, path: str, params: dict[str, str] | None = None) -> httpx.Response:
        resp = self.client.get(f"{GRAPH}{path}", params=params, headers={"Authorization": f"Bearer {self._get_token()}"})
        resp.raise_for_status()
        return resp

    def _well_known(self, name: str) -> str:
        if name not in self._folders:
            data = self._get(f"/users/{self.mailbox}/mailFolders/{name}", {"$select": "id"}).json()
            self._folders[name] = data["id"]
        return self._folders[name]

    def find(self, message_id: str) -> DetectionResult:
        start = time.perf_counter()
        escaped = message_id.replace("'", "''")
        try:
            listing = self._get(
                f"/users/{self.mailbox}/messages",
                {"$filter": f"internetMessageId eq '{escaped}'", "$select": "id,parentFolderId"},
            ).json()
            items = listing.get("value") or []
            if not items:
                return not_found()
            item = items[0]
            detail = self._get(f"/users/{self.mailbox}/messages/{item['id']}", {"$select": "internetMessageHeaders"}).json()
            headers = {h.get("name", ""): h.get("value", "") for h in detail.get("internetMessageHeaders") or []}
            parent = item.get("parentFolderId")
            if parent == self._well_known("inbox"):
                folder, flagged = "inbox", False
            elif parent == self._well_known("junkemail"):
                folder, flagged = "junk", True
            else:
                name = self._get(f"/users/{self.mailbox}/mailFolders/{parent}", {"$select": "displayName"}).json().get("displayName", "unknown")
                folder, flagged = f"other:{name}", True
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            return DetectionResult(flagged=None, latency_ms=(time.perf_counter() - start) * 1000, raw={"status": "error"}, error=f"graph lookup failed: {exc.__class__.__name__}: {exc}")
        raw: dict[str, Any] = {"status": "found", "folder": folder, **parse_spam_headers(headers)}
        score = float(raw["scl"]) if "scl" in raw else None
        return DetectionResult(flagged=flagged, score=score, raw=raw, latency_ms=(time.perf_counter() - start) * 1000)

    def close(self) -> None:
        self.client.close()


class ImapCollector(Collector):
    def __init__(self, collector_config: dict[str, Any]) -> None:
        cfg = ImapCollectorConfig.model_validate(collector_config)
        self.config = cfg
        self.username = read_env(cfg.username_env)
        self.password = read_env(cfg.password_env)
        self._lock = threading.Lock()

    def _connect(self) -> imaplib.IMAP4:
        cls = imaplib.IMAP4_SSL if self.config.use_ssl else imaplib.IMAP4
        conn = cls(self.config.host, self.config.port, timeout=self.config.timeout_s)
        conn.login(self.username or "", self.password or "")
        return conn

    def find(self, message_id: str) -> DetectionResult:
        start = time.perf_counter()
        try:
            with self._lock:
                conn = self._connect()
                try:
                    for key, folder in self.config.folders.items():
                        typ, _ = conn.select(f'"{folder}"', readonly=True)
                        if typ != "OK":
                            continue
                        typ, data = conn.search(None, "HEADER", "Message-ID", f'"{message_id}"')
                        ids = data[0].split() if typ == "OK" and data and data[0] else []
                        if not ids:
                            continue
                        typ, fetched = conn.fetch(ids[0], "(BODY.PEEK[HEADER])")
                        headers: dict[str, str] = {}
                        if typ == "OK":
                            for part in fetched:
                                if isinstance(part, tuple):
                                    parsed: Message = email.message_from_bytes(part[1])
                                    headers = {k: str(v) for k, v in parsed.items()}
                        raw: dict[str, Any] = {"status": "found", "folder": key, **parse_spam_headers(headers)}
                        score = float(raw["scl"]) if "scl" in raw else None
                        return DetectionResult(flagged=key != "inbox", score=score, raw=raw, latency_ms=(time.perf_counter() - start) * 1000)
                finally:
                    try:
                        conn.logout()
                    except (imaplib.IMAP4.error, OSError):
                        pass
        except (imaplib.IMAP4.error, OSError) as exc:
            return DetectionResult(flagged=None, latency_ms=(time.perf_counter() - start) * 1000, raw={"status": "error"}, error=f"imap lookup failed: {exc}")
        return not_found()


def build_collector(collector: dict[str, Any], transport: httpx.BaseTransport | None = None, default_mailbox: str | None = None) -> Collector:
    cfg = validate_collector(collector)
    if cfg["kind"] == "graph":
        return GraphCollector(cfg, transport=transport, default_mailbox=default_mailbox)
    return ImapCollector(cfg)
