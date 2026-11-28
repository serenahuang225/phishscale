import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import { useAuth } from "../../auth";
import { Badge, Button, Card, EmptyState, ErrorBox, Loading, PageHeader, Table } from "../../components/ui";
import { ago, shortHash } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { KIND_INFO } from "./templates";

export function DetectorsList() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const lookups = useLookups();
  const [showArchived, setShowArchived] = useState(false);
  const detectors = useAsync(() => api.detectors.list({ include_archived: showArchived }), [showArchived]);

  return (
    <div className="page">
      <PageHeader
        title="Detectors"
        subtitle="Filters you can benchmark: model endpoints, self-run baselines and test-mailbox delivery."
        actions={
          isAdmin ? (
            <Button variant="primary" onClick={() => navigate("/detectors/new")}>
              New detector
            </Button>
          ) : null
        }
      />
      <Card
        flush
        title="Registered detectors"
        actions={
          <label className="check small">
            <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
            Show archived
          </label>
        }
      >
        {detectors.error ? (
          <div className="card-body">
            <ErrorBox error={detectors.error} onRetry={detectors.reload} />
          </div>
        ) : detectors.data === undefined ? (
          <Loading />
        ) : (
          <Table
            rows={detectors.data}
            rowKey={(d) => d.id}
            onRowClick={(d) => navigate(`/detectors/${d.id}`)}
            empty={
              <EmptyState
                title="No detectors yet"
                body="Register an LLM from your model ladder or a self-run baseline to try the pipeline end to end."
                action={isAdmin ? <Button onClick={() => navigate("/detectors/new")}>New detector</Button> : undefined}
              />
            }
            columns={[
              { key: "name", header: "Name", render: (d) => <strong>{d.name}</strong> },
              { key: "kind", header: "Kind", render: (d) => <Badge tone="accent">{KIND_INFO[d.kind]?.title ?? d.kind}</Badge> },
              { key: "org", header: "Organization", render: (d) => lookups.orgName(d.org_id) },
              {
                key: "model",
                header: "Model",
                render: (d) => {
                  const size = d.meta?.model_size_b;
                  const model = d.config?.model as string | undefined;
                  return model ? (
                    <span className="small">
                      <span className="mono">{model}</span>
                      {size ? <span className="muted"> · {String(size)}B</span> : null}
                    </span>
                  ) : (
                    <span className="faint">—</span>
                  );
                },
              },
              { key: "hash", header: "Config hash", render: (d) => <span className="mono small">{shortHash(d.config_hash)}</span> },
              { key: "state", header: "State", render: (d) => (d.archived ? <Badge>archived</Badge> : <Badge tone="success">active</Badge>) },
              { key: "created", header: "Created", render: (d) => ago(d.created_at) },
            ]}
          />
        )}
      </Card>
    </div>
  );
}
