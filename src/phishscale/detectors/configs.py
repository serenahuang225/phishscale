from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _http_url(value: str) -> str:
    value = value.strip()
    if not (value.startswith("http://") or value.startswith("https://")):
        raise ValueError("must start with http:// or https://")
    return value.rstrip("/")


class EndpointConfig(_Strict):
    url: str
    auth_header: str = "Authorization"
    auth_env: str | None = None
    auth_scheme: str = "Bearer"
    timeout_s: float = Field(default=30, gt=0, le=600)
    allow_live_urls: bool = False
    flag_threshold: float | None = None
    extra_headers: dict[str, str] = Field(default_factory=dict)

    @field_validator("url")
    @classmethod
    def _check_url(cls, v: str) -> str:
        return _http_url(v)


class LLMConfig(_Strict):
    base_url: str
    model: str
    api_key_env: str | None = None
    temperature: float = Field(default=0.0, ge=0, le=2)
    max_tokens: int = Field(default=512, ge=1, le=65536)
    timeout_s: float = Field(default=120, gt=0, le=1800)
    extra_body: dict[str, Any] = Field(default_factory=dict)
    include_html: bool = False
    price_per_mtok_in: float | None = Field(default=None, ge=0)
    price_per_mtok_out: float | None = Field(default=None, ge=0)
    system_prompt: str | None = None

    @field_validator("base_url")
    @classmethod
    def _check_url(cls, v: str) -> str:
        return _http_url(v)


class SpamAssassinConfig(_Strict):
    host: str = "127.0.0.1"
    port: int = Field(default=783, ge=1, le=65535)
    timeout_s: float = Field(default=30, gt=0, le=600)


class RspamdConfig(_Strict):
    url: str = "http://127.0.0.1:11333"
    password_env: str | None = None
    timeout_s: float = Field(default=30, gt=0, le=600)
    flag_actions: list[str] = Field(default_factory=lambda: ["reject", "add header", "rewrite subject", "soft reject"])

    @field_validator("url")
    @classmethod
    def _check_url(cls, v: str) -> str:
        return _http_url(v)


class MailboxConfig(_Strict):
    smtp_host: str
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_starttls: bool = True
    smtp_username_env: str | None = None
    smtp_password_env: str | None = None
    from_address: str
    from_name: str | None = None
    messages_per_hour: int = Field(default=300, ge=1, le=3600)
    collect_after_minutes: float = Field(default=10, ge=0)
    recheck_after_hours: float = Field(default=48, ge=0)
    link_mode: Literal["placeholder", "owned_domain"] = "placeholder"
    link_domain: str | None = None

    @field_validator("from_address")
    @classmethod
    def _from(cls, v: str) -> str:
        v = v.strip()
        local, _, domain = v.rpartition("@")
        if not local or not domain or "." not in domain:
            raise ValueError("must be a full email address like tests@example.org")
        return v

    @model_validator(mode="after")
    def _link(self) -> "MailboxConfig":
        if self.link_mode == "owned_domain":
            if not self.link_domain or "." not in self.link_domain or "/" in self.link_domain:
                raise ValueError("link_domain is required as a bare domain when link_mode is owned_domain")
            self.link_domain = self.link_domain.strip().lower()
        elif self.link_domain is not None:
            raise ValueError("link_domain is only allowed when link_mode is owned_domain")
        return self


CONFIG_MODELS: dict[str, type[_Strict]] = {
    "endpoint": EndpointConfig,
    "llm": LLMConfig,
    "spamassassin": SpamAssassinConfig,
    "rspamd": RspamdConfig,
    "mailbox": MailboxConfig,
}


def _format_error(kind: str, exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ())) or kind
        msg = err.get("msg", "invalid")
        if err.get("type") == "extra_forbidden":
            msg = "unknown field"
        parts.append(f"{loc}: {msg}")
    return f"invalid {kind} config: " + "; ".join(parts)


def parse_config(kind: str, config: dict[str, Any]) -> _Strict:
    model = CONFIG_MODELS.get(kind)
    if model is None:
        raise ValueError(f"unknown detector kind: {kind}")
    try:
        return model.model_validate(config or {})
    except ValidationError as exc:
        raise ValueError(_format_error(kind, exc)) from None


def validate_config(kind: str, config: dict[str, Any]) -> dict[str, Any]:
    return parse_config(kind, config).model_dump()
