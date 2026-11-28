import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/endpoints";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Button, CopyButton, ErrorBox, KeyValue, Loading, Modal, PageHeader, StatusBadge, Tabs } from "../../components/ui";
import { date, num } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { CorpusAgreement } from "./CorpusAgreement";
import { CorpusEmails } from "./CorpusEmails";
import { CorpusImport } from "./CorpusImport";
import { CorpusOverview } from "./CorpusOverview";

type TabId = "overview" | "emails" | "import" | "agreement";

export function CorpusDetail() {
  const { corpusId = "" } = useParams();
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const lookups = useLookups();
  const corpus = useAsync(() => api.corpora.get(corpusId), [corpusId]);
  const [tab, setTab] = useState<TabId>("overview");
  const [confirm, setConfirm] = useState<"freeze" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);

  if (corpus.loading && !corpus.data) return <Loading />;
  if (corpus.error)
    return (
      <div className="page">
        <PageHeader title="Corpus" crumbs={[{ label: "Corpora", to: "/corpora" }]} />
        <ErrorBox error={corpus.error} onRetry={corpus.reload} />
      </div>
    );
  const c = corpus.data;
  if (!c) return null;
  const draft = c.status === "draft";

  const tabs: { id: TabId; label: string }[] = [
    { id: "overview", label: "Overview" },
    { id: "emails", label: `Emails (${num(c.email_count)})` },
  ];
  if (isAdmin && draft) tabs.push({ id: "import", label: "Import" });
  if (isAdmin) tabs.push({ id: "agreement", label: "Agreement" });
  const activeTab = tabs.some((t) => t.id === tab) ? tab : "overview";

  async function freeze() {
    setBusy(true);
    try {
      const updated = await api.corpora.freeze(corpusId);
      corpus.setData({ ...updated });
      toast.success(`Froze ${updated.name}@${updated.version}`);
      setConfirm(null);
      await lookups.refresh();
    } catch (err) {
      toast.error(err);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    try {
      await api.corpora.remove(corpusId);
      toast.success("Corpus deleted");
      await lookups.refresh();
      navigate("/corpora");
    } catch (err) {
      toast.error(err);
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader
        crumbs={[{ label: "Corpora", to: "/corpora" }, { label: `${c.name}@${c.version}` }]}
        title={
          <span className="row" style={{ gap: 10 }}>
            <span>
              {c.name}
              <span className="muted">@{c.version}</span>
            </span>
            <StatusBadge status={c.status} />
          </span>
        }
        subtitle={c.description ?? undefined}
        actions={
          isAdmin ? (
            <>
              <Link className="btn" to={`/corpora/${c.id}/label`}>
                Label emails
              </Link>
              {draft ? (
                <>
                  <Button variant="danger" onClick={() => setConfirm("delete")}>
                    Delete
                  </Button>
                  <Button variant="primary" disabled={c.email_count === 0} title={c.email_count === 0 ? "Import emails first" : undefined} onClick={() => setConfirm("freeze")}>
                    Freeze
                  </Button>
                </>
              ) : null}
            </>
          ) : null
        }
      />
      <KeyValue
        items={[
          ["Emails", <span className="num">{num(c.email_count)}</span>],
          ["Created", date(c.created_at)],
          ["Frozen", c.frozen_at ? date(c.frozen_at) : <span className="muted">Not frozen. Runs need a frozen corpus.</span>],
          [
            "Content hash",
            c.content_hash ? (
              <span className="copy-row">
                <code className="small">{c.content_hash}</code>
                <CopyButton text={c.content_hash} />
              </span>
            ) : (
              <span className="muted">Computed when frozen</span>
            ),
          ],
        ]}
      />
      <Tabs tabs={tabs} value={activeTab} onChange={setTab} />
      {activeTab === "overview" ? <CorpusOverview corpus={c} isAdmin={isAdmin} /> : null}
      {activeTab === "emails" ? (
        isAdmin ? (
          <CorpusEmails corpus={c} />
        ) : (
          <div className="notice">Email content is visible to the PhishScale team only. Your scorecards show results by lure type and technique.</div>
        )
      ) : null}
      {activeTab === "import" ? <CorpusImport corpus={c} onImported={() => void corpus.reload()} /> : null}
      {activeTab === "agreement" ? <CorpusAgreement corpusId={c.id} /> : null}

      <Modal
        open={confirm === "freeze"}
        title={`Freeze ${c.name}@${c.version}?`}
        onClose={() => setConfirm(null)}
        footer={
          <>
            <Button onClick={() => setConfirm(null)}>Cancel</Button>
            <Button variant="primary" loading={busy} onClick={() => void freeze()}>
              Freeze corpus
            </Button>
          </>
        }
      >
        <div className="stack">
          <p>Freezing computes a content hash over all {num(c.email_count)} emails and locks the corpus. This cannot be undone: you can't import, edit or delete emails afterwards. To change anything, create a new version.</p>
          <p className="muted">Runs only use frozen corpora, and each run records this hash so results stay reproducible.</p>
        </div>
      </Modal>
      <Modal
        open={confirm === "delete"}
        title={`Delete ${c.name}@${c.version}?`}
        onClose={() => setConfirm(null)}
        footer={
          <>
            <Button onClick={() => setConfirm(null)}>Cancel</Button>
            <Button variant="danger" loading={busy} onClick={() => void remove()}>
              Delete corpus
            </Button>
          </>
        }
      >
        <p>This permanently deletes the draft corpus and its {num(c.email_count)} emails, including any hand labels on them. It cannot be undone.</p>
      </Modal>
    </div>
  );
}
