import smtplib
import ssl
from email.message import EmailMessage
from typing import Any

from phishscale.detectors.base import DeliveryResult
from phishscale.detectors.configs import MailboxConfig, parse_config
from phishscale.detectors.message import read_env


class SmtpSender:
    def __init__(self, config: dict[str, Any] | MailboxConfig, timeout_s: float = 60) -> None:
        cfg = config if isinstance(config, MailboxConfig) else parse_config("mailbox", config)
        assert isinstance(cfg, MailboxConfig)
        self.config = cfg
        self.username = read_env(cfg.smtp_username_env)
        self.password = read_env(cfg.smtp_password_env)
        self.timeout_s = timeout_s

    @property
    def min_interval_seconds(self) -> float:
        return 3600.0 / self.config.messages_per_hour

    def send(self, msg: EmailMessage) -> DeliveryResult:
        try:
            with smtplib.SMTP(self.config.smtp_host, self.config.smtp_port, timeout=self.timeout_s) as smtp:
                smtp.ehlo()
                if self.config.smtp_starttls:
                    smtp.starttls(context=ssl.create_default_context())
                    smtp.ehlo()
                if self.username and self.password:
                    smtp.login(self.username, self.password)
                refused = smtp.send_message(msg)
        except smtplib.SMTPRecipientsRefused as exc:
            codes = {rcpt: [code, _decode(text)] for rcpt, (code, text) in exc.recipients.items()}
            return DeliveryResult(delivered=False, rejected=True, raw={"refused": codes})
        except (smtplib.SMTPDataError, smtplib.SMTPSenderRefused) as exc:
            code = exc.smtp_code
            raw = {"code": code, "msg": _decode(exc.smtp_error)}
            if 500 <= code < 600:
                return DeliveryResult(delivered=False, rejected=True, raw=raw)
            return DeliveryResult(delivered=False, raw=raw, error=f"temporary SMTP failure {code}")
        except smtplib.SMTPAuthenticationError as exc:
            return DeliveryResult(delivered=False, raw={"code": exc.smtp_code}, error="SMTP authentication failed")
        except (smtplib.SMTPException, OSError) as exc:
            return DeliveryResult(delivered=False, error=f"SMTP failure: {exc.__class__.__name__}: {exc}")
        if refused:
            codes = {rcpt: [code, _decode(text)] for rcpt, (code, text) in refused.items()}
            return DeliveryResult(delivered=False, rejected=True, raw={"refused": codes})
        return DeliveryResult(delivered=True, raw={"message_id": msg["Message-ID"]})


def _decode(value: bytes | str) -> str:
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
