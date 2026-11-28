import { useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { EmailDetail, EmailViews } from "../../api/types";
import { useAuth } from "../../auth";
import { Badge, Card, CopyButton, ErrorBox, KeyValue, Loading, PageHeader, Tabs } from "../../components/ui";
import { dash, humanize } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { EmailFlags, LabelBadge, SandboxedEmail, TechniqueBadges } from "./corpusUi";

type TabId = "views" | "html" | "eml";

function yesNo(value: boolean | null | undefined): string {
  if (value === null || value === undefined) return dash;
  return value ? "yes" : "no";
}

function ViewPanel({ title, subject, text, hint }: { title: string; subject: string; text: string; hint: string }) {
  return (
    <Card title={title} hint={hint}>
      <div className="stack">
        <div className="stack tight">
          <span className="small muted">Subject</span>
          <span style={{ fontWeight: 600, overflowWrap: "anywhere" }}>{subject || <span className="faint">(no subject)</span>}</span>
        </div>
        <pre className="code-block">{text || "(empty)"}</pre>
      </div>
    </Card>
  );
}

function RawVsDecoded({ views }: { views: EmailViews }) {
  const differs = views.raw.subject !== views.decoded.subject || views.raw.text.trim() !== views.decoded.text.trim() || Boolean(views.raw.html);
  const rawText = views.raw.text || (views.raw.html ? "(HTML only; see the right panel for its visible text or the Rendered HTML tab)" : "");
  return (
    <div className="stack">
      {views.hidden_techniques.length ? (
        <div className="notice warning">
          This email uses hidden techniques ({views.hidden_techniques.map(humanize).join(", ")}). A filter that reads the raw text sees content the reader never sees. The difference in miss rate between the raw and decoded views is the hidden-trick gap.
        </div>
      ) : differs ? (
        <div className="notice info">The decoded view differs from the raw text. Detectors score both views, and the difference in miss rate is the hidden-trick gap.</div>
      ) : (
        <div className="notice">Raw and decoded text are the same for this email.</div>
      )}
      <div className="split-view">
        <ViewPanel title="Raw" subject={views.raw.subject} text={rawText} hint="What a filter receives as text" />
        <ViewPanel title="Decoded" subject={views.decoded.subject} text={views.decoded.text} hint="Visible text only: hidden HTML removed, invisible Unicode stripped, base64 link parameters decoded" />
      </div>
    </div>
  );
}

function Metadata({ email }: { email: EmailDetail }) {
  const generator = email.generator_model
    ? `${email.generator_model}${email.generator_size_b ? ` · ${email.generator_size_b}B` : ""}${email.generator_reasoning === null ? "" : email.generator_reasoning ? " · reasoning on" : " · reasoning off"}`
    : dash;
  return (
    <Card title="Metadata">
      <div className="stack">
        <KeyValue
          items={[
            ["External ID", <span className="mono">{email.external_id}</span>],
            ["Label", <LabelBadge label={email.label} />],
            ["Source", humanize(email.source)],
            ["Split", email.split],
            ["Lure type", humanize(email.lure_type)],
            ["Arm", humanize(email.arm)],
            ["Round", email.round ?? dash],
            ["Generator", generator],
            ["Judged valid", yesNo(email.valid)],
            ["Flags", <EmailFlags email={email} />],
            ["Hidden techniques", <TechniqueBadges techniques={email.hidden_techniques} />],
            ["Sender", email.sender || dash],
            [
              "Content hash",
              <span className="copy-row">
                <code className="small">{email.content_hash}</code>
                <CopyButton text={email.content_hash} />
              </span>,
            ],
          ]}
        />
        {Object.keys(email.meta ?? {}).length ? (
          <div className="stack tight">
            <span className="small muted">meta</span>
            <pre className="code-block">{JSON.stringify(email.meta, null, 2)}</pre>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

export function EmailPage() {
  const { corpusId = "", emailId = "" } = useParams();
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const email = useAsync(() => api.corpora.email(corpusId, emailId), [corpusId, emailId], { enabled: isAdmin });
  const views = useAsync(() => api.corpora.emailViews(corpusId, emailId), [corpusId, emailId], { enabled: isAdmin });
  const [tab, setTab] = useState<TabId>("views");
  const crumbs = [
    { label: "Corpora", to: "/corpora" },
    { label: lookups.corpusLabel(corpusId), to: `/corpora/${corpusId}` },
    { label: "Email" },
  ];

  if (!isAdmin)
    return (
      <div className="page">
        <PageHeader title="Email" crumbs={crumbs} />
        <div className="notice">Email content is visible to the PhishScale team only.</div>
      </div>
    );
  if (email.loading && !email.data) return <Loading />;
  if (email.error)
    return (
      <div className="page">
        <PageHeader title="Email" crumbs={crumbs} />
        <ErrorBox error={email.error} onRetry={email.reload} />
      </div>
    );
  const e = email.data;
  if (!e) return null;

  const tabs: { id: TabId; label: string }[] = [{ id: "views", label: "Raw vs decoded" }];
  if (e.body_html) tabs.push({ id: "html", label: "Rendered HTML" });
  if (e.raw_eml) tabs.push({ id: "eml", label: "Raw EML" });
  const active = tabs.some((t) => t.id === tab) ? tab : "views";

  return (
    <div className="page">
      <PageHeader
        crumbs={crumbs}
        title={e.subject || "(no subject)"}
        subtitle={
          <span className="row" style={{ gap: 6 }}>
            <LabelBadge label={e.label} />
            <Badge>{humanize(e.source)}</Badge>
            <Badge>{e.split}</Badge>
            <span className="mono small muted">{e.external_id}</span>
          </span>
        }
      />
      <Metadata email={e} />
      <Tabs tabs={tabs} value={active} onChange={setTab} />
      {active === "views" ? (
        views.loading && !views.data ? (
          <Loading />
        ) : views.error ? (
          <ErrorBox error={views.error} onRetry={views.reload} />
        ) : views.data ? (
          <RawVsDecoded views={views.data} />
        ) : null
      ) : null}
      {active === "html" && e.body_html ? (
        <div className="stack">
          <div className="notice">Shown in a sandboxed frame: scripts, forms, navigation and all remote content (images, fonts, styles from the network) are blocked. Generated emails use inert [LINK] placeholders; real phishing from other sources may still contain live links, which cannot be followed from here.</div>
          <SandboxedEmail html={e.body_html} title={`Rendered HTML of ${e.external_id}`} />
        </div>
      ) : null}
      {active === "eml" && e.raw_eml ? <pre className="code-block">{e.raw_eml}</pre> : null}
    </div>
  );
}
