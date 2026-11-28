import type { DetectorKind } from "../../api/types";

export const KIND_INFO: Record<DetectorKind, { title: string; summary: string }> = {
  llm: {
    title: "LLM (OpenAI-compatible)",
    summary: "A model from your ladder served by vLLM, SGLang or any OpenAI-compatible server. Used for the cost curve.",
  },
  endpoint: {
    title: "Partner endpoint",
    summary: "A partner or in-house classifier that implements the PhishScale Detector Contract over HTTPS.",
  },
  rspamd: {
    title: "Rspamd",
    summary: "Self-run open-source filter baseline (checkv2 HTTP API).",
  },
  spamassassin: {
    title: "SpamAssassin",
    summary: "Self-run open-source filter baseline (spamd over TCP).",
  },
  mailbox: {
    title: "Test mailbox delivery",
    summary: "Delivers inert test mail to a verified test mailbox and reads where it lands. For commercial filters such as Microsoft Defender or Google Workspace.",
  },
};

export const CONFIG_TEMPLATES: Record<DetectorKind, Record<string, unknown>> = {
  llm: {
    base_url: "http://127.0.0.1:8001/v1",
    model: "Qwen/Qwen3-8B",
    temperature: 0,
    max_tokens: 512,
    extra_body: { chat_template_kwargs: { enable_thinking: false } },
    include_html: false,
  },
  endpoint: {
    url: "https://detector.partner.example/classify",
    auth_env: "PARTNER_API_KEY",
    timeout_s: 30,
    allow_live_urls: false,
  },
  rspamd: { url: "http://127.0.0.1:11333" },
  spamassassin: { host: "127.0.0.1", port: 783 },
  mailbox: {
    smtp_host: "smtp.your-sending-domain.example",
    smtp_port: 587,
    smtp_starttls: true,
    smtp_username_env: "BENCH_SMTP_USER",
    smtp_password_env: "BENCH_SMTP_PASSWORD",
    from_address: "bench@your-sending-domain.example",
    messages_per_hour: 300,
    collect_after_minutes: 10,
    recheck_after_hours: 48,
    link_mode: "placeholder",
  },
};

export const META_TEMPLATES: Record<DetectorKind, Record<string, unknown>> = {
  llm: { family: "qwen3", model_size_b: 8, reasoning: false, gpu_usd_per_hour: 2.5, gpus: 1 },
  endpoint: {},
  rspamd: {},
  spamassassin: {},
  mailbox: { filter: "Microsoft Defender for Office 365" },
};

export const COLLECTOR_TEMPLATES: Record<"graph" | "imap", Record<string, unknown>> = {
  graph: { kind: "graph", tenant_id: "00000000-0000-0000-0000-000000000000", client_id: "app-client-id", client_secret_env: "GRAPH_CLIENT_SECRET" },
  imap: { kind: "imap", host: "imap.gmail.com", port: 993, username_env: "IMAP_USER", password_env: "IMAP_PASSWORD", folders: { inbox: "INBOX", junk: "[Gmail]/Spam" } },
};

export const CONTRACT_EXAMPLE = `POST <url>
{"id": "opaque-token", "subject": "…", "from": "…", "text": "…", "html": null, "raw": null}

200 OK
{"verdict": "phishing" | "benign", "score": 0.93}`;

export const pretty = (value: unknown) => JSON.stringify(value, null, 2);
