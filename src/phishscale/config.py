from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PHISHSCALE_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./phishscale.db"
    admin_keys: str = ""
    link_placeholder: str = "[LINK]"
    worker_poll_seconds: float = 2.0
    lease_seconds: int = 300
    max_attempts: int = 3
    bootstrap_resamples: int = 1000
    random_seed: int = 7
    web_dist: str | None = None
    approval_required_for: str = "mailbox"
    max_mailbox_deliveries_per_run: int = 2000
    signing_key: str = ""
    egress_allowlist: str = ""

    @property
    def egress_entries(self) -> list[str]:
        return [e.strip().lower() for e in self.egress_allowlist.split(",") if e.strip()]

    def approval_kinds(self) -> set[str]:
        mode = self.approval_required_for.strip().lower()
        if mode == "none":
            return set()
        if mode == "all":
            return {"endpoint", "llm", "spamassassin", "rspamd", "mailbox", "chat_tools", "http_agent"}
        if mode == "external":
            return {"endpoint", "mailbox", "http_agent"}
        return {"mailbox"}

    @property
    def admin_key_set(self) -> set[str]:
        return {k.strip() for k in self.admin_keys.split(",") if k.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
