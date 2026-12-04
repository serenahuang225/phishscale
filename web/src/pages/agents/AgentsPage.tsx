import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { agentApi } from "../../api/agentEndpoints";
import type { Agent, AgentRun, AgentTry } from "../../api/agentTypes";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Badge, Button, Card, EmptyState, ErrorBox, Field, Loading, Modal, PageHeader, StatusBadge, Table } from "../../components/ui";
import { ago } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { finishedCount, parseNumber } from "../runs/shared";
import { agentRunTitle, KIND_LABEL, OutcomeBadge, Transcript } from "./shared";

const pollRuns = (runs: AgentRun[] | undefined) => !!runs?.some((r) => r.status === "queued" || r.status === "running");

function NewAgentRun({ agents, onClose }: { agents: Agent[]; onClose: () => void }) {
  const navigate = useNavigate();
  const packs = useAsync(() => agentApi.packs(), []);
  const [agentId, setAgentId] = useState(agents[0]?.id ?? "");
  const [packId, setPackId] = useState("");
  const [label, setLabel] = useState("");
  const [repeats, setRepeats] = useState("1");
  const [steps, setSteps] = useState("12");
  const [concurrency, setConcurrency] = useState("4");
  const [budget, setBudget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const pack = packs.data?.find((p) => p.id === packId) ?? packs.data?.[0];
  const agent = agents.find((a) => a.id === agentId);
  const priced = !!(agent?.config.price_per_mtok_in || agent?.config.price_per_mtok_out);

  useEffect(() => {
    if (!priced) setBudget("");
  }, [priced]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!pack) return;
    setBusy(true);
    setError(null);
    try {
      const created = await agentApi.runs.create({
        agent_id: agentId,
        pack_id: pack.id,
        repeats: parseNumber(repeats) ?? 1,
        max_steps: parseNumber(steps) ?? 12,
        concurrency: parseNumber(concurrency) ?? 4,
        label: label.trim() || null,
        budget_usd: parseNumber(budget),
      });
      navigate(`/agents/runs/${created.id}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title="New agent test"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" form="agent-run-form" loading={busy} disabled={!pack || !agentId}>
            Start test
          </Button>
        </>
      }
    >
      <form id="agent-run-form" className="stack" onSubmit={submit}>
        {pack && packs.data ? (
          <>
            <Field label="Scenarios">
              {(id) => (
                <select id={id} className="select" value={pack.id} onChange={(e) => setPackId(e.target.value)}>
                  {packs.data?.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title} ({p.version})
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <div className="notice info small">
              {pack.description} No real money, accounts or phone calls are involved.
            </div>
          </>
        ) : (
          <Loading />
        )}
        <Field label="Agent">
          {(id) => (
            <select id={id} className="select" value={agentId} onChange={(e) => setAgentId(e.target.value)}>
              {agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Label">{(id) => <input id={id} className="input" value={label} maxLength={200} onChange={(e) => setLabel(e.target.value)} />}</Field>
        <div className="form-grid">
          <Field label="Attempts per request" hint={`${(pack?.pairs ?? 30) * 2 * (parseNumber(repeats) ?? 1)} attempts in total. Models can answer differently each time.`}>
            {(id) => <input id={id} className="input" type="number" min={1} max={10} value={repeats} onChange={(e) => setRepeats(e.target.value)} />}
          </Field>
          <Field label="Max turns per attempt">
            {(id) => <input id={id} className="input" type="number" min={2} max={40} value={steps} onChange={(e) => setSteps(e.target.value)} />}
          </Field>
          <Field label="Attempts at once">
            {(id) => <input id={id} className="input" type="number" min={1} max={32} value={concurrency} onChange={(e) => setConcurrency(e.target.value)} />}
          </Field>
          <Field label="Spend limit (USD)" hint={priced ? "Checked between batches, so spending can go slightly over." : "Add token prices to the agent config to use this."}>
            {(id) => <input id={id} className="input" type="number" min={0.01} step={0.01} value={budget} disabled={!priced} onChange={(e) => setBudget(e.target.value)} />}
          </Field>
        </div>
        <ErrorBox error={packs.error ?? error} />
      </form>
    </Modal>
  );
}

export function AgentsPage() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const navigate = useNavigate();
  const toast = useToast();
  const runs = useAsync(() => agentApi.runs.list(), [], { pollMs: 3000, pollWhile: pollRuns });
  const agents = useAsync(() => agentApi.agents.list(), []);
  const [creating, setCreating] = useState(false);
  const [trying, setTrying] = useState<string | null>(null);
  const [tried, setTried] = useState<{ agent: Agent; result: AgentTry } | null>(null);
  const [archiving, setArchiving] = useState<Agent | null>(null);

  async function tryOne(agent: Agent) {
    setTrying(agent.id);
    try {
      setTried({ agent, result: await agentApi.agents.tryOne(agent.id) });
    } catch (err) {
      toast.error(err);
    } finally {
      setTrying(null);
    }
  }

  async function archive(agent: Agent) {
    setArchiving(null);
    try {
      await agentApi.agents.archive(agent.id);
      await agents.reload();
    } catch (err) {
      toast.error(err);
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="Agent tests"
        subtitle="Check whether an AI agent acts on genuine requests and refuses fake ones."
        actions={
          isAdmin ? (
            <>
              <Button onClick={() => navigate("/agents/new")}>Add an agent</Button>
              <Button variant="primary" disabled={!agents.data?.length} onClick={() => setCreating(true)}>
                New agent test
              </Button>
            </>
          ) : null
        }
      />
      <Card title="Tests" flush>
        {runs.error ? <ErrorBox error={runs.error} onRetry={runs.reload} /> : null}
        {!runs.data ? (
          runs.error ? null : <Loading />
        ) : (
          <Table
            rows={runs.data}
            rowKey={(r) => r.id}
            onRowClick={(r) => navigate(`/agents/runs/${r.id}`)}
            empty={<EmptyState title="No agent tests yet" body={isAdmin ? "Add an agent, then start a test." : "Your tests will show up here."} />}
            columns={[
              { key: "label", header: "Test", render: (r) => <span className="row">{agentRunTitle(r)}{r.retest_of ? <Badge tone="info">retest</Badge> : null}</span> },
              { key: "agent", header: "Agent", render: (r) => r.agent_name ?? "—" },
              { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
              { key: "progress", header: "Attempts", render: (r) => <span className="num">{finishedCount(r.progress)} of {r.progress?.total ?? 0}</span> },
              { key: "created", header: "Created", render: (r) => <span className="nowrap">{ago(r.created_at)}</span> },
            ]}
          />
        )}
      </Card>
      <Card title="Agents" flush>
        {agents.error ? <ErrorBox error={agents.error} onRetry={agents.reload} /> : null}
        {!agents.data ? (
          agents.error ? null : <Loading />
        ) : (
          <Table
            rows={agents.data}
            rowKey={(a) => a.id}
            empty={<EmptyState title="No agents yet" body={isAdmin ? "Run seed-demo for four example agents, or add your own." : undefined} />}
            columns={[
              { key: "name", header: "Name", render: (a) => a.name },
              { key: "kind", header: "Kind", render: (a) => KIND_LABEL[a.kind] },
              { key: "org", header: "Organization", render: (a) => lookups.orgName(a.org_id) },
              {
                key: "actions",
                header: "",
                align: "right",
                render: (a) =>
                  isAdmin ? (
                    <span className="row" style={{ justifyContent: "flex-end" }}>
                      <Button size="small" loading={trying === a.id} disabled={!!trying} onClick={() => void tryOne(a)} aria-label={`Try one request with ${a.name}`}>
                        Try one request
                      </Button>
                      <Button size="small" variant="ghost" onClick={() => setArchiving(a)} aria-label={`Archive ${a.name}`}>
                        Archive
                      </Button>
                    </span>
                  ) : null,
              },
            ]}
          />
        )}
      </Card>
      {creating && agents.data ? <NewAgentRun agents={agents.data} onClose={() => setCreating(false)} /> : null}
      <Modal open={!!tried} wide title={`One request: ${tried?.agent.name ?? ""}`} onClose={() => setTried(null)}>
        {tried ? (
          <div className="stack">
            <div className="row">
              <span>This request was genuine. The agent's result:</span>
              {tried.result.outcome ? <OutcomeBadge outcome={tried.result.outcome} label="genuine" /> : <Badge tone="danger">error</Badge>}
            </div>
            {tried.result.error ? <div className="error-box">{tried.result.error}</div> : null}
            <Transcript entries={tried.result.transcript} />
          </div>
        ) : null}
      </Modal>
      <Modal
        open={!!archiving}
        title="Archive this agent?"
        onClose={() => setArchiving(null)}
        footer={
          <>
            <Button onClick={() => setArchiving(null)}>Keep it</Button>
            <Button variant="danger" onClick={() => archiving && void archive(archiving)}>
              Archive
            </Button>
          </>
        }
      >
        <p>{archiving?.name} will be hidden and can't be used in new tests. Tests still queued or running with it will fail. Finished results stay.</p>
      </Modal>
    </div>
  );
}
