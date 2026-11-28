import type { EmailSummary, Label } from "../../api/types";
import { Badge, EmptyState } from "../../components/ui";
import { humanize, num, pct } from "../../format";

export function LabelBadge({ label }: { label: Label }) {
  return label === "phish" ? <Badge tone="danger">phish</Badge> : <Badge tone="success">benign</Badge>;
}

export function TechniqueBadges({ techniques }: { techniques: string[] }) {
  if (!techniques.length) return <span className="faint">—</span>;
  return (
    <span className="row" style={{ gap: 4 }}>
      {techniques.map((t) => (
        <Badge key={t} tone="violet">
          {humanize(t)}
        </Badge>
      ))}
    </span>
  );
}

export function EmailFlags({ email }: { email: Pick<EmailSummary, "is_hard_negative" | "valid" | "has_live_urls"> }) {
  const flags = [];
  if (email.is_hard_negative) flags.push(<Badge key="hn" tone="info">hard negative</Badge>);
  if (email.valid === false) flags.push(<Badge key="inv" tone="warning">judged invalid</Badge>);
  if (email.has_live_urls) flags.push(<Badge key="url" tone="danger">live URLs</Badge>);
  if (!flags.length) return <span className="faint">—</span>;
  return <span className="row" style={{ gap: 4 }}>{flags}</span>;
}

export function armRound(arm: string | null, round: number | null): string {
  if (!arm && round === null) return "—";
  return `${arm ? humanize(arm) : "—"}${round !== null ? ` · r${round}` : ""}`;
}

export function BarList({ data, total, empty = "None" }: { data: Record<string, number>; total: number; empty?: string }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return <EmptyState title={empty} />;
  const max = Math.max(...entries.map(([, v]) => v), 1);
  return (
    <div className="stack tight">
      {entries.map(([key, value]) => (
        <div key={key} style={{ display: "grid", gridTemplateColumns: "minmax(0, 11rem) minmax(0, 1fr) auto", gap: 10, alignItems: "center" }}>
          <span className="truncate small" title={key}>
            {humanize(key)}
          </span>
          <div className="progress" aria-hidden>
            <span style={{ width: `${(value / max) * 100}%`, background: "var(--accent)" }} />
          </div>
          <span className="small num nowrap">
            {num(value)} <span className="muted">({pct(total ? value / total : null, 0)})</span>
          </span>
        </div>
      ))}
    </div>
  );
}

const FRAME_CSP = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:">`;

export function SandboxedEmail({ html, title }: { html: string; title: string }) {
  return <iframe className="email-frame" sandbox="" srcDoc={FRAME_CSP + html} title={title} referrerPolicy="no-referrer" />;
}

export const NAME_PATTERN = /^[A-Za-z0-9._-]+$/;
