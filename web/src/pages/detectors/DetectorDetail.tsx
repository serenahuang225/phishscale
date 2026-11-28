import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { Healthcheck } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Badge, Button, Card, EmptyState, ErrorBox, KeyValue, Loading, Modal, PageHeader, StatusBadge, Table, VerdictBadge } from "../../components/ui";
import { ago, date, ms, shortId } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { KIND_INFO, pretty } from "./templates";

export function DetectorDetail() {
  const { detectorId = "" } = useParams();
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const navigate = useNavigate();
  const toast = useToast();
  const detector = useAsync(() => api.detectors.get(detectorId), [detectorId]);
  const runs = useAsync(() => api.runs.list({ detector_id: detectorId, limit: 20 }), [detectorId]);
  const [check, setCheck] = useState<Healthcheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);

  if (detector.error) return <ErrorBox error={detector.error} onRetry={detector.reload} />;
  if (!detector.data) return <Loading />;
  const d = detector.data;

  async function healthcheck() {
    setChecking(true);
    setCheck(null);
    try {
      setCheck(await api.detectors.healthcheck(d.id));
    } catch (err) {
      toast.error(err);
    } finally {
      setChecking(false);
    }
  }

  async function archive() {
    try {
      await api.detectors.archive(d.id);
      await lookups.refresh();
      toast.success("Detector archived");
      setConfirmArchive(false);
      void detector.reload();
    } catch (err) {
      toast.error(err);
    }
  }

  return (
    <div className="page">
      <PageHeader
        title={d.name}
        crumbs={[{ label: "Detectors", to: "/detectors" }, { label: d.name }]}
        subtitle={KIND_INFO[d.kind]?.summary}
        actions={
          isAdmin ? (
            <>
              {d.kind !== "mailbox" ? (
                <Button onClick={healthcheck} loading={checking} disabled={d.archived}>
                  Send test email
                </Button>
              ) : null}
              {!d.archived ? (
                <Button variant="danger" onClick={() => setConfirmArchive(true)}>
                  Archive
                </Button>
              ) : null}
              <Button variant="primary" disabled={d.archived} onClick={() => navigate(`/runs/new?detector=${d.id}`)}>
                Start a run
              </Button>
            </>
          ) : null
        }
      />
      {check ? (
        <div className={check.ok ? "notice success" : "notice warning"}>
          <div className="row">
            <strong>{check.ok ? "Detector answered" : "Healthcheck failed"}</strong>
            <VerdictBadge flagged={check.flagged} />
            <span className="muted small">on a harmless lunch-invite email · {ms(check.latency_ms)}</span>
          </div>
          {check.error ? <div className="small" style={{ marginTop: 6 }}>{check.error}</div> : null}
          {Object.keys(check.raw ?? {}).length ? <pre className="code-block" style={{ marginTop: 8 }}>{pretty(check.raw)}</pre> : null}
        </div>
      ) : null}
      <div className="grid cols-2">
        <Card title="Details">
          <KeyValue
            items={[
              ["Kind", <Badge tone="accent">{KIND_INFO[d.kind]?.title ?? d.kind}</Badge>],
              ["Organization", <Link to={`/orgs/${d.org_id}`}>{lookups.orgName(d.org_id)}</Link>],
              ["State", d.archived ? <Badge>archived</Badge> : <Badge tone="success">active</Badge>],
              ["Config hash", <span className="mono small">{d.config_hash}</span>],
              ["Mailbox target", d.mailbox_target_id ? <Link to="/mailboxes">{shortId(d.mailbox_target_id)}</Link> : "—"],
              ["Created", date(d.created_at)],
            ]}
          />
        </Card>
        <Card title="Metadata" hint="Used by the cost curve">
          <pre className="code-block">{pretty(d.meta ?? {})}</pre>
        </Card>
      </div>
      <Card title="Config" hint="Fixed after creation. Every run records this hash; register a new detector to change it.">
        <pre className="code-block">{pretty(d.config)}</pre>
      </Card>
      <Card title="Runs with this detector" flush>
        {runs.error ? (
          <div className="card-body">
            <ErrorBox error={runs.error} onRetry={runs.reload} />
          </div>
        ) : runs.data === undefined ? (
          <Loading />
        ) : (
          <Table
            rows={runs.data}
            rowKey={(r) => r.id}
            onRowClick={(r) => navigate(`/runs/${r.id}`)}
            empty={<EmptyState title="No runs yet" />}
            columns={[
              { key: "run", header: "Run", render: (r) => r.label ?? <span className="mono">{shortId(r.id)}</span> },
              { key: "corpus", header: "Corpus", render: (r) => <span className="mono small">{lookups.corpusLabel(r.corpus_id)}</span> },
              { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
              { key: "created", header: "Created", render: (r) => ago(r.created_at) },
            ]}
          />
        )}
      </Card>
      <Modal
        open={confirmArchive}
        title="Archive this detector?"
        onClose={() => setConfirmArchive(false)}
        footer={
          <>
            <Button onClick={() => setConfirmArchive(false)}>Keep it</Button>
            <Button variant="danger" onClick={archive}>
              Archive
            </Button>
          </>
        }
      >
        <p>Archived detectors can't start new runs. Past runs and their results stay available.</p>
      </Modal>
    </div>
  );
}
