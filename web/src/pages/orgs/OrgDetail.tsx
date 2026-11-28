import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { ApiKeyCreated, ApiKeyInfo, Org, Role } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Badge, Button, Card, CopyButton, EmptyState, ErrorBox, Field, KeyValue, Loading, Modal, PageHeader, StatusBadge, Table } from "../../components/ui";
import { ago, date, shortId } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";

export function ScopeSummary({ org }: { org: Org }) {
  if (!org.scope_domains.length) {
    return org.kind === "internal" ? <Badge>no scope · not needed for own endpoints</Badge> : <Badge tone="warning">no scope</Badge>;
  }
  if (!org.scope_active) return <Badge tone="danger">expired</Badge>;
  return (
    <Badge tone="success" title={org.scope_domains.join(", ")}>
      {org.scope_domains.length} domain{org.scope_domains.length === 1 ? "" : "s"}
      {org.scope_expires_at ? ` · until ${new Date(org.scope_expires_at).toLocaleDateString()}` : ""}
    </Badge>
  );
}

function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function parseDomains(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((d) => d.trim())
    .filter(Boolean);
}

function ScopeCard({ org, isAdmin, onSaved }: { org: Org; isAdmin: boolean; onSaved: (org: Org) => void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [domains, setDomains] = useState("");
  const [expires, setExpires] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  function start() {
    setDomains(org.scope_domains.join("\n"));
    setExpires(toLocalInput(org.scope_expires_at));
    setNote(org.scope_note ?? "");
    setError(null);
    setOpen(true);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const updated = await api.orgs.updateScope(org.id, {
        domains: parseDomains(domains),
        expires_at: expires ? new Date(expires).toISOString() : null,
        note: note.trim() || null,
      });
      onSaved(updated);
      toast.success("Engagement scope saved");
      setOpen(false);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const expired = org.scope_domains.length > 0 && !org.scope_active;
  return (
    <Card
      title="Engagement scope"
      hint="The domains this partner has authorized you to test. Test mailboxes and partner endpoints must be on these domains."
      actions={
        isAdmin ? (
          <Button size="small" onClick={start}>
            {org.scope_domains.length ? "Edit scope" : "Set scope"}
          </Button>
        ) : null
      }
    >
      <div className="stack">
        {org.scope_domains.length ? (
          <div className="row">
            {org.scope_domains.map((d) => (
              <Badge key={d} tone="accent">
                {d}
              </Badge>
            ))}
          </div>
        ) : (
          <div className={org.kind === "internal" ? "notice info small" : "notice warning small"}>
            {org.kind === "internal"
              ? "Internal organizations don't need a scope for their own endpoints (for example a demo or local model). Test mailboxes still need one."
              : "No scope yet. You can't register a partner endpoint or test mailbox for this organization until you add its domains."}
          </div>
        )}
        <KeyValue
          items={[
            [
              "Expires",
              org.scope_expires_at ? (
                <span className="row">
                  {date(org.scope_expires_at)}
                  {expired ? <Badge tone="danger">expired</Badge> : <Badge tone="success">active</Badge>}
                </span>
              ) : (
                "no expiry"
              ),
            ],
            ["Note", org.scope_note ?? <span className="faint">—</span>],
          ]}
        />
        {expired ? (
          <div className="notice warning small">The scope has expired. New external runs are refused and running mailbox runs stop delivering until you extend it.</div>
        ) : null}
      </div>
      <Modal
        open={open}
        title="Engagement scope"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" type="submit" form="scope-form" loading={busy}>
              Save scope
            </Button>
          </>
        }
      >
        <form id="scope-form" className="stack" onSubmit={save}>
          <Field label="Domains" hint="One per line or comma-separated. Subdomains are included, so acme.com also covers mail.acme.com.">
            {(id) => <textarea id={id} className="textarea" rows={5} value={domains} onChange={(e) => setDomains(e.target.value)} placeholder={"acme.com\nacme-test.onmicrosoft.com"} />}
          </Field>
          <Field label="Expires" hint="Optional. Use the end date of the signed engagement letter.">
            {(id) => <input id={id} className="input" type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} />}
          </Field>
          <Field label="Note" hint="For example the engagement letter or ticket that authorizes this testing.">
            {(id) => <input id={id} className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} />}
          </Field>
          <ErrorBox error={error} />
        </form>
      </Modal>
    </Card>
  );
}

function ActivityCard({ orgId }: { orgId: string }) {
  const events = useAsync(() => api.audit.list({ org_id: orgId, limit: 10 }), [orgId]);
  return (
    <Card title="Recent activity" actions={<Link to={`/audit?org=${orgId}`}>Full audit log</Link>} flush>
      {events.error ? (
        <div className="card-body">
          <ErrorBox error={events.error} onRetry={events.reload} />
        </div>
      ) : !events.data ? (
        <Loading />
      ) : (
        <Table
          rows={events.data.items}
          rowKey={(e) => e.id}
          empty={<EmptyState title="No activity yet" />}
          columns={[
            { key: "at", header: "When", render: (e) => <span className="nowrap" title={date(e.at)}>{ago(e.at)}</span> },
            { key: "actor", header: "Who", render: (e) => <span title={e.actor}>{e.actor_name ?? e.actor}</span> },
            { key: "action", header: "Action", render: (e) => <Badge tone="accent">{e.action}</Badge> },
          ]}
        />
      )}
    </Card>
  );
}

export function OrgDetail() {
  const { orgId = "" } = useParams();
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const lookups = useLookups();
  const org = useAsync(() => api.orgs.get(orgId), [orgId]);
  const keys = useAsync(() => api.orgs.keys(orgId), [orgId], { enabled: isAdmin });
  const runs = useAsync(() => api.runs.list({ org_id: orgId, limit: 20 }), [orgId]);
  const [open, setOpen] = useState(false);
  const [role, setRole] = useState<Role>("viewer");
  const [label, setLabel] = useState("");
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [revoking, setRevoking] = useState<ApiKeyInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  if (org.error) return <ErrorBox error={org.error} onRetry={org.reload} />;
  if (!org.data) return <Loading />;
  const o = org.data;
  const detectors = lookups.detectors.filter((d) => d.org_id === o.id);

  async function createKey(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setCreated(await api.orgs.createKey(o.id, { role, label: label.trim() || null }));
      setLabel("");
      void keys.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function revoke(key: ApiKeyInfo) {
    try {
      await api.orgs.revokeKey(o.id, key.id);
      toast.success(`Key ${key.prefix}… revoked`);
      setRevoking(null);
      void keys.reload();
    } catch (err) {
      toast.error(err);
    }
  }

  function closeKeyModal() {
    setOpen(false);
    setCreated(null);
    setError(null);
  }

  return (
    <div className="page">
      <PageHeader
        title={o.name}
        crumbs={[{ label: "Organizations", to: "/orgs" }, { label: o.name }]}
        subtitle={<Badge tone={o.kind === "internal" ? "accent" : "neutral"}>{o.kind}</Badge>}
        actions={
          isAdmin ? (
            <Button variant="primary" onClick={() => setOpen(true)}>
              Create API key
            </Button>
          ) : null
        }
      />
      <ScopeCard org={o} isAdmin={isAdmin} onSaved={(updated) => { org.setData(updated); void lookups.refresh(); }} />
      {isAdmin ? (
        <Card title="API keys" hint="Viewer keys can see this organization's detectors, runs, metrics and reports, but not email content or other organizations." flush>
          {keys.error ? (
            <div className="card-body">
              <ErrorBox error={keys.error} onRetry={keys.reload} />
            </div>
          ) : keys.data === undefined ? (
            <Loading />
          ) : (
            <Table
              rows={keys.data}
              rowKey={(k) => k.id}
              empty={<EmptyState title="No keys yet" body="Create a viewer key to give this partner read-only access to their reports." />}
              columns={[
                { key: "prefix", header: "Key", render: (k) => <span className="mono">{k.prefix}…</span> },
                { key: "label", header: "Label", render: (k) => k.label ?? <span className="faint">—</span> },
                { key: "role", header: "Role", render: (k) => <Badge tone={k.role === "admin" ? "warning" : "neutral"}>{k.role}</Badge> },
                { key: "created", header: "Created", render: (k) => date(k.created_at) },
                { key: "state", header: "State", render: (k) => (k.revoked_at ? <Badge tone="danger">revoked {ago(k.revoked_at)}</Badge> : <Badge tone="success">active</Badge>) },
                {
                  key: "actions",
                  header: "",
                  align: "right",
                  render: (k) =>
                    k.revoked_at ? null : (
                      <Button size="small" variant="danger" onClick={() => setRevoking(k)}>
                        Revoke
                      </Button>
                    ),
                },
              ]}
            />
          )}
        </Card>
      ) : null}
      <div className="grid cols-2">
        <Card title="Detectors" flush>
          <Table
            rows={detectors}
            rowKey={(d) => d.id}
            onRowClick={(d) => navigate(`/detectors/${d.id}`)}
            empty={<EmptyState title="No detectors" />}
            columns={[
              { key: "name", header: "Name", render: (d) => d.name },
              { key: "kind", header: "Kind", render: (d) => <Badge tone="accent">{d.kind}</Badge> },
              { key: "state", header: "State", render: (d) => (d.archived ? <Badge>archived</Badge> : <Badge tone="success">active</Badge>) },
            ]}
          />
        </Card>
        <Card title="Recent runs" flush>
          {runs.data === undefined ? (
            <Loading />
          ) : (
            <Table
              rows={runs.data}
              rowKey={(r) => r.id}
              onRowClick={(r) => navigate(`/runs/${r.id}`)}
              empty={<EmptyState title="No runs" />}
              columns={[
                { key: "run", header: "Run", render: (r) => r.label ?? <span className="mono">{shortId(r.id)}</span> },
                { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
                { key: "created", header: "Created", render: (r) => ago(r.created_at) },
              ]}
            />
          )}
        </Card>
      </div>
      {isAdmin ? <ActivityCard orgId={o.id} /> : null}
      <Modal
        open={open}
        title={created ? "Copy this key now" : "Create API key"}
        onClose={closeKeyModal}
        footer={
          created ? (
            <Button variant="primary" onClick={closeKeyModal}>
              I've saved it
            </Button>
          ) : (
            <>
              <Button onClick={closeKeyModal}>Cancel</Button>
              <Button variant="primary" type="submit" form="key-form" loading={busy}>
                Create key
              </Button>
            </>
          )
        }
      >
        {created ? (
          <div className="stack">
            <div className="notice warning">This is the only time the full key is shown. Send it to the partner over a secure channel.</div>
            <div className="copy-row">
              <code>{created.key}</code>
              <CopyButton text={created.key} />
            </div>
          </div>
        ) : (
          <form id="key-form" className="stack" onSubmit={createKey}>
            <Field label="Role" hint="Admin keys can see and change everything, so only give them to your team.">
              {(id) => (
                <select id={id} className="select" value={role} onChange={(e) => setRole(e.target.value as Role)}>
                  <option value="viewer">viewer (partner, read-only)</option>
                  <option value="admin">admin (team member)</option>
                </select>
              )}
            </Field>
            <Field label="Label" hint="Who or what this key is for">
              {(id) => <input id={id} className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Acme security team" />}
            </Field>
            <ErrorBox error={error} />
          </form>
        )}
      </Modal>
      <Modal
        open={!!revoking}
        title="Revoke this key?"
        onClose={() => setRevoking(null)}
        footer={
          <>
            <Button onClick={() => setRevoking(null)}>Keep it</Button>
            <Button variant="danger" onClick={() => revoking && revoke(revoking)}>
              Revoke
            </Button>
          </>
        }
      >
        <p>
          Anyone using <span className="mono">{revoking?.prefix}…</span> loses access immediately. This can't be undone; create a new key instead.
        </p>
      </Modal>
    </div>
  );
}
