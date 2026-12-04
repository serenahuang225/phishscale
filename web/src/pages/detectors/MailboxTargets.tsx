import { useEffect, useState, type FormEvent } from "react";
import { api } from "../../api/endpoints";
import type { MailboxTarget } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Badge, Button, Card, CopyButton, EmptyState, ErrorBox, Field, JsonEditor, Loading, Modal, PageHeader, parseJsonObject } from "../../components/ui";
import { date } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { COLLECTOR_TEMPLATES, pretty } from "./templates";
import { TestingPermissionNotice } from "./TestingPermissionNotice";

function TargetCard({ target, onChanged }: { target: MailboxTarget; onChanged: () => void }) {
  const lookups = useLookups();
  const toast = useToast();
  const [verifying, setVerifying] = useState(false);

  async function verify() {
    setVerifying(true);
    try {
      await api.mailboxTargets.verify(target.id);
      toast.success(`${target.domain} verified`);
      onChanged();
    } catch (err) {
      toast.error(err);
    } finally {
      setVerifying(false);
    }
  }

  return (
    <Card
      title={<span className="mono">{target.address}</span>}
      hint={`${lookups.orgName(target.org_id)} · added ${date(target.created_at)}`}
      actions={
        target.verified_at ? (
          <Badge tone="success" dot>
            verified {date(target.verified_at)}
          </Badge>
        ) : (
          <>
            <Badge tone="warning" dot>
              not verified
            </Badge>
            <Button size="small" variant="primary" loading={verifying} onClick={verify}>
              Check DNS now
            </Button>
          </>
        )
      }
    >
      <div className="stack">
        {target.verification && !target.verified_at ? (
          <div className="stack tight">
            <span className="small muted">
              Ask the domain owner to add this TXT record. Runs can't deliver to this mailbox until it resolves.
            </span>
            <div className="copy-row">
              <span className="small muted nowrap">Name</span>
              <code>{target.verification.record_name}</code>
              <CopyButton text={target.verification.record_name} />
            </div>
            <div className="copy-row">
              <span className="small muted nowrap">Value</span>
              <code>{target.verification.record_value}</code>
              <CopyButton text={target.verification.record_value} />
            </div>
          </div>
        ) : null}
        <div className="stack tight">
          <span className="small muted">Collector (how verdicts are read back)</span>
          <pre className="code-block">{pretty(target.collector)}</pre>
        </div>
      </div>
    </Card>
  );
}

export function MailboxTargets() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const toast = useToast();
  const targets = useAsync(() => api.mailboxTargets.list(), []);
  const [open, setOpen] = useState(false);
  const [orgId, setOrgId] = useState("");
  const [address, setAddress] = useState("");
  const [collectorKind, setCollectorKind] = useState<"graph" | "imap">("graph");
  const [collector, setCollector] = useState(pretty(COLLECTOR_TEMPLATES.graph));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!orgId && lookups.orgs.length) setOrgId(lookups.orgs[0].id);
  }, [lookups.orgs, orgId]);

  const parsed = parseJsonObject(collector);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (parsed.error) return;
    setBusy(true);
    setError(null);
    try {
      await api.mailboxTargets.create({ org_id: orgId, address: address.trim(), collector: parsed.value ?? {} });
      toast.success("Test mailbox added. Add the TXT record to verify it.");
      setOpen(false);
      setAddress("");
      void targets.reload();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="Test mailboxes"
        subtitle="Dedicated mailboxes in a tenant you or a partner control. Used by mailbox detectors to test commercial filters."
        actions={
          isAdmin ? (
            <Button variant="primary" onClick={() => setOpen(true)} disabled={!lookups.orgs.length}>
              Add test mailbox
            </Button>
          ) : null
        }
      />
      <TestingPermissionNotice />
      <div className="notice info small">
        The mailbox must be filtered like a normal employee's mailbox and must not be on a phishing-simulation bypass list. Delivery only starts
        after the domain is verified with a DNS TXT record, and every message is rebuilt with inert links.
      </div>
      {targets.error ? (
        <ErrorBox error={targets.error} onRetry={targets.reload} />
      ) : targets.data === undefined ? (
        <Loading />
      ) : targets.data.length === 0 ? (
        <Card>
          <EmptyState title="No test mailboxes yet" body="Get the email provider's written permission before you add one." />
        </Card>
      ) : (
        <div className="grid cols-2">
          {targets.data.map((t) => (
            <TargetCard key={t.id} target={t} onChanged={targets.reload} />
          ))}
        </div>
      )}
      <Modal
        open={open}
        title="Add test mailbox"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" type="submit" form="mailbox-form" loading={busy} disabled={!address.trim() || !!parsed.error}>
              Add mailbox
            </Button>
          </>
        }
      >
        <form id="mailbox-form" className="stack" onSubmit={create}>
          <Field label="Organization">
            {(id) => (
              <select id={id} className="select" value={orgId} onChange={(e) => setOrgId(e.target.value)}>
                {lookups.orgs.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Mailbox address" hint="The domain part is what gets verified.">
            {(id) => <input id={id} className="input mono" type="email" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="phishscale-test@yourtenant.onmicrosoft.com" />}
          </Field>
          <Field label="Collector">
            {(id) => (
              <select
                id={id}
                className="select"
                value={collectorKind}
                onChange={(e) => {
                  const next = e.target.value as "graph" | "imap";
                  setCollectorKind(next);
                  setCollector(pretty(COLLECTOR_TEMPLATES[next]));
                }}
              >
                <option value="graph">Microsoft Graph (Microsoft 365)</option>
                <option value="imap">IMAP (other providers; Google needs written permission first)</option>
              </select>
            )}
          </Field>
          <Field label="Collector config (JSON)" hint="Secrets are environment variable names on the worker machine (fields ending in _env).">
            {(id) => <JsonEditor id={id} value={collector} onChange={setCollector} rows={8} />}
          </Field>
          <ErrorBox error={error} />
        </form>
      </Modal>
    </div>
  );
}
