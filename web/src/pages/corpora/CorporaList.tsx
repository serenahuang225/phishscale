import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { Corpus } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Button, Card, EmptyState, ErrorBox, Field, Loading, Modal, PageHeader, StatusBadge, Table, type Column } from "../../components/ui";
import { date, num, shortHash } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { NAME_PATTERN } from "./corpusUi";


function NewCorpusModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const toast = useToast();
  const lookups = useLookups();
  const [name, setName] = useState("");
  const [version, setVersion] = useState("v1");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const nameError = name && !NAME_PATTERN.test(name) ? "Use letters, digits, dot, dash or underscore" : undefined;
  const versionError = version && !NAME_PATTERN.test(version) ? "Use letters, digits, dot, dash or underscore" : undefined;
  const valid = name.trim() !== "" && version.trim() !== "" && !nameError && !versionError;

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError(null);
    try {
      const corpus = await api.corpora.create({ name, version, description: description.trim() || null });
      toast.success(`Created ${corpus.name}@${corpus.version}`);
      await lookups.refresh();
      onClose();
      navigate(`/corpora/${corpus.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      title="New corpus"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={busy} disabled={!valid} onClick={() => void submit()}>
            Create corpus
          </Button>
        </>
      }
    >
      <form className="stack" onSubmit={submit}>
        <div className="form-grid">
          <Field label="Name" error={nameError} hint="For example ai-phish-bench">
            {(id) => <input id={id} className={nameError ? "input invalid" : "input"} value={name} onChange={(e) => setName(e.target.value)} autoFocus />}
          </Field>
          <Field label="Version" error={versionError} hint="A new version for every change">
            {(id) => <input id={id} className={versionError ? "input invalid" : "input"} value={version} onChange={(e) => setVersion(e.target.value)} />}
          </Field>
          <Field label="Description" className="full">
            {(id) => <textarea id={id} className="textarea" style={{ fontFamily: "var(--font)", minHeight: 80 }} value={description} onChange={(e) => setDescription(e.target.value)} />}
          </Field>
        </div>
        <ErrorBox error={error} />
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}

export function CorporaList() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const corpora = useAsync(() => api.corpora.list(), []);
  const [creating, setCreating] = useState(false);

  const columns: Column<Corpus>[] = [
    {
      key: "name",
      header: "Corpus",
      render: (c) => (
        <div className="stack tight">
          <span style={{ fontWeight: 600 }}>
            {c.name}
            <span className="muted">@{c.version}</span>
          </span>
          {c.description ? <span className="small muted truncate" style={{ maxWidth: 360 }}>{c.description}</span> : null}
        </div>
      ),
    },
    { key: "status", header: "Status", render: (c) => <StatusBadge status={c.status} /> },
    { key: "count", header: "Emails", align: "right", render: (c) => <span className="num">{num(c.email_count)}</span> },
    { key: "hash", header: "Content hash", render: (c) => <span className="mono small">{shortHash(c.content_hash)}</span> },
    { key: "created", header: "Created", render: (c) => <span className="nowrap">{date(c.created_at)}</span> },
    { key: "frozen", header: "Frozen", render: (c) => <span className="nowrap">{date(c.frozen_at)}</span> },
  ];

  return (
    <div className="page">
      <PageHeader
        title="Corpora"
        subtitle="Versioned email sets. Import into a draft, then freeze it: runs only use frozen corpora, and every result is tied to the frozen content hash."
        actions={
          isAdmin ? (
            <Button variant="primary" onClick={() => setCreating(true)}>
              New corpus
            </Button>
          ) : null
        }
      />
      <Card flush>
        {corpora.loading && !corpora.data ? (
          <Loading />
        ) : corpora.error ? (
          <div className="card-body">
            <ErrorBox error={corpora.error} onRetry={corpora.reload} />
          </div>
        ) : (
          <Table
            columns={columns}
            rows={corpora.data ?? []}
            rowKey={(c) => c.id}
            onRowClick={(c) => navigate(`/corpora/${c.id}`)}
            empty={
              <EmptyState
                title="No corpora yet"
                body={isAdmin ? "Create a corpus, then import emails from a JSONL file or the Kaggle CSV." : "Your team has not shared any corpora yet."}
                action={
                  isAdmin ? (
                    <Button variant="primary" onClick={() => setCreating(true)}>
                      New corpus
                    </Button>
                  ) : null
                }
              />
            }
          />
        )}
      </Card>
      {creating ? <NewCorpusModal open={creating} onClose={() => setCreating(false)} /> : null}
    </div>
  );
}
