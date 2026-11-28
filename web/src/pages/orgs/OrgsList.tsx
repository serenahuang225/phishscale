import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import { ORG_KINDS, type OrgKind } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Badge, Button, Card, EmptyState, ErrorBox, Field, Loading, Modal, PageHeader, Table } from "../../components/ui";
import { date } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { ScopeSummary } from "./OrgDetail";

export function OrgsList() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const lookups = useLookups();
  const orgs = useAsync(() => api.orgs.list(), []);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<OrgKind>("enterprise");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const org = await api.orgs.create({ name: name.trim(), kind });
      await lookups.refresh();
      toast.success(`${org.name} created`);
      setOpen(false);
      navigate(`/orgs/${org.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="Organizations"
        subtitle="Design partners and your own internal org. Each partner gets keys that only see their own runs and reports."
        actions={
          isAdmin ? (
            <Button variant="primary" onClick={() => setOpen(true)}>
              New organization
            </Button>
          ) : null
        }
      />
      <Card flush>
        {orgs.error ? (
          <div className="card-body">
            <ErrorBox error={orgs.error} onRetry={orgs.reload} />
          </div>
        ) : orgs.data === undefined ? (
          <Loading />
        ) : (
          <Table
            rows={orgs.data}
            rowKey={(o) => o.id}
            onRowClick={(o) => navigate(`/orgs/${o.id}`)}
            empty={<EmptyState title="No organizations yet" body="Create an internal org for your own baselines, then one per design partner." />}
            columns={[
              { key: "name", header: "Name", render: (o) => <strong>{o.name}</strong> },
              { key: "kind", header: "Kind", render: (o) => <Badge tone={o.kind === "internal" ? "accent" : "neutral"}>{o.kind}</Badge> },
              { key: "scope", header: "Engagement scope", render: (o) => <ScopeSummary org={o} /> },
              { key: "detectors", header: "Detectors", render: (o) => <span className="num">{lookups.detectors.filter((d) => d.org_id === o.id && !d.archived).length}</span> },
              { key: "created", header: "Created", render: (o) => date(o.created_at) },
            ]}
          />
        )}
      </Card>
      <Modal
        open={open}
        title="New organization"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" type="submit" form="org-form" loading={busy} disabled={!name.trim()}>
              Create
            </Button>
          </>
        }
      >
        <form id="org-form" className="stack" onSubmit={create}>
          <Field label="Name">{(id) => <input id={id} className="input" value={name} onChange={(e) => setName(e.target.value)} autoFocus />}</Field>
          <Field label="Kind">
            {(id) => (
              <select id={id} className="select" value={kind} onChange={(e) => setKind(e.target.value as OrgKind)}>
                {ORG_KINDS.map((k) => (
                  <option key={k} value={k}>
                    {k}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <ErrorBox error={error} />
        </form>
      </Modal>
    </div>
  );
}
