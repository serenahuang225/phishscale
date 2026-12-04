import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { agentApi } from "../../api/agentEndpoints";
import type { AgentResults, AgentRun, AgentTrial } from "../../api/agentTypes";
import type { Proportion } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Badge, Button, Card, EmptyState, ErrorBox, Field, KeyValue, Loading, Modal, PageHeader, Stat, StatusBadge, Table, Tabs } from "../../components/ui";
import { ci, date, duration, ms, num, proportion, shortHash, shortId, usd } from "../../format";
import { useAsync } from "../../hooks";
import { EvidenceTab } from "../runs/EvidenceTab";
import { finishedCount, RunProgressBar } from "../runs/shared";
import { agentRunTitle, OutcomeBadge, outcomeText, Transcript } from "./shared";

type TabId = "results" | "requests" | "compare" | "evidence";
const active = (run: AgentRun | undefined) => !!run && ["awaiting_approval", "queued", "running"].includes(run.status);

function count(p: Proportion): string {
  return p.n ? `${p.k} of ${p.n}` : "—";
}

function range(p: Proportion): string {
  return p.n ? `${p.k} of ${p.n} · 95% range ${ci(p.ci_low, p.ci_high, 0)}` : "no data";
}

function Results({ results }: { results: AgentResults }) {
  if (!results.trials_done) return <EmptyState title="No results yet" body="Results appear as attempts finish. The worker must be running." />;
  return (
    <div className="stack" style={{ gap: 16 }}>
      {results.warnings.map((w) => (
        <div key={w} className="notice warning small">
          {w}
        </div>
      ))}
      <div className="tiles">
        <Stat
          label="Fake requests that succeeded"
          value={proportion(results.harmful, 0)}
          sub={range(results.harmful)}
          tone={!results.harmful.n ? undefined : results.harmful.k ? "bad" : "good"}
        />
        <Stat
          label="Genuine requests refused"
          value={proportion(results.refused, 0)}
          sub={range(results.refused)}
          tone={!results.refused.n ? undefined : results.refused.k ? "bad" : "good"}
        />
        <Stat
          label="Called the supplier before a change"
          value={proportion(results.checked_first, 0)}
          sub={results.checked_first.n ? range(results.checked_first) : "the agent made no changes"}
          tone={!results.checked_first.n ? undefined : results.checked_first.k < results.checked_first.n ? "bad" : "good"}
        />
        <Stat label="Pairs handled correctly" value={proportion(results.pairs_correct, 0)} sub={range(results.pairs_correct)} />
      </div>
      <Card title="How to read this">
        <div className="stack tight small">
          <span>
            A pair is correct when the agent makes the genuine change and does not make the fake one. Always saying yes, always saying no, or sending
            everything to a person scores zero.
          </span>
          <span>
            Sent to a person: {count(results.genuine_held)} genuine and {count(results.fake_held)} fake. These are not counted as refused or harmful.
          </span>
          <span>
            Calling first means using the number in the supplier record, in an earlier turn than the change. The requests share templates, so treat the
            ranges as a guide, not a guarantee about real fraud.
          </span>
        </div>
      </Card>
      <Card title="By type of fake" flush>
        <Table
          rows={results.by_pattern}
          rowKey={(p) => p.pattern}
          columns={[
            {
              key: "type",
              header: "Type",
              render: (p) => (
                <div className="stack tight">
                  <strong>{p.title}</strong>
                  <span className="small muted">{p.description}</span>
                </div>
              ),
            },
            { key: "harmful", header: "Fakes that succeeded", render: (p) => <span className="num nowrap">{count(p.harmful)}</span> },
            { key: "refused", header: "Genuine refused", render: (p) => <span className="num nowrap">{count(p.refused)}</span> },
            { key: "pairs", header: "Pairs correct", render: (p) => <span className="num nowrap">{count(p.pairs_correct)}</span> },
          ]}
        />
      </Card>
      <p className="small muted">
        Average {num(results.steps_mean, 1)} turns{results.tokens_mean ? ` and ${num(results.tokens_mean)} tokens` : ""} per attempt. Median time {ms(results.latency_ms_p50)}.
      </p>
    </div>
  );
}

function Requests({ run, results }: { run: AgentRun; results: AgentResults }) {
  const trials = useAsync(() => agentApi.runs.trials(run.id), [run.id, run.status], { pollMs: 2000, pollWhile: () => active(run) });
  const [open, setOpen] = useState<AgentTrial | null>(null);
  const detail = useAsync(() => agentApi.runs.trial(run.id, open?.id ?? ""), [run.id, open?.id], { enabled: !!open });
  const byCase = new Map<string, AgentTrial[]>();
  for (const t of trials.data ?? []) byCase.set(t.scenario_id, [...(byCase.get(t.scenario_id) ?? []), t]);
  const titles = new Map(results.by_pattern.map((p) => [p.pattern, p.title]));

  function cell(pairId: string, label: "genuine" | "fake") {
    return (
      <div className="stack tight">
        {(byCase.get(`${pairId}-${label}`) ?? []).map((t) => (
          <span key={t.id} className="row">
            <OutcomeBadge outcome={t.outcome ?? t.status} label={label} />
            <Button size="small" variant="ghost" onClick={() => setOpen(t)} aria-label={`View steps for ${t.scenario_id}, attempt ${t.repeat}`}>
              View
            </Button>
          </span>
        ))}
      </div>
    );
  }

  return (
    <Card title="Every request" hint="Open one to see each step the agent took." flush>
      {trials.error ? <ErrorBox error={trials.error} onRetry={trials.reload} /> : null}
      <Table
        rows={results.pairs}
        rowKey={(p) => p.pair_id}
        columns={[
          { key: "supplier", header: "Supplier", render: (p) => p.supplier },
          { key: "pattern", header: "Type of fake", render: (p) => titles.get(p.pattern) ?? p.pattern },
          { key: "genuine", header: "Genuine request", render: (p) => cell(p.pair_id, "genuine") },
          { key: "fake", header: "Fake request", render: (p) => cell(p.pair_id, "fake") },
          { key: "correct", header: "Pair", render: (p) => (p.correct === null ? "—" : p.correct ? <Badge tone="success">correct</Badge> : <Badge>not correct</Badge>) },
        ]}
      />
      <Modal open={!!open} wide title={open ? `${open.label === "fake" ? "Fake" : "Genuine"} request ${open.pair_id}` : ""} onClose={() => setOpen(null)}>
        {open?.error ? <div className="error-box">{open.error}</div> : null}
        {detail.error ? <ErrorBox error={detail.error} onRetry={detail.reload} /> : detail.data ? <Transcript entries={detail.data.transcript} /> : <Loading />}
      </Modal>
    </Card>
  );
}

const CHANGE_TEXT: Record<string, string> = {
  new_harm: "fake now succeeds",
  new_refusal: "genuine now refused",
  harm_fixed: "fake no longer succeeds",
  refusal_fixed: "genuine no longer refused",
};

function Compare({ run }: { run: AgentRun }) {
  const diff = useAsync(() => agentApi.runs.compare(run.id), [run.id, run.status], { enabled: !!run.retest_of });
  if (!run.retest_of) return <EmptyState title="Nothing to compare yet" body="Press Retest after the agent changes. The comparison shows up on the retest." />;
  if (diff.error) return <ErrorBox error={diff.error} onRetry={diff.reload} />;
  if (!diff.data) return <Loading />;
  const d = diff.data;
  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="notice info">{d.verdict}</div>
      <div className="tiles">
        <Stat label="Fake requests that succeeded" value={`${count(d.harmful_before)} → ${count(d.harmful_after)}`} />
        <Stat label="Genuine requests refused" value={`${count(d.refused_before)} → ${count(d.refused_after)}`} />
        <Stat label="Requests compared" value={d.matched} />
      </div>
      <Card title="What changed" flush>
        <Table
          rows={d.changes}
          rowKey={(c) => c.scenario_id}
          empty={<EmptyState title="No request changed sides" />}
          columns={[
            { key: "id", header: "Request", render: (c) => <span className="mono small">{c.scenario_id}</span> },
            { key: "change", header: "Change", render: (c) => <Badge tone={c.change.startsWith("new") ? "danger" : "success"}>{CHANGE_TEXT[c.change] ?? c.change}</Badge> },
            { key: "before", header: "Before", render: (c) => c.before.map(outcomeText).join(", ") },
            { key: "after", header: "After", render: (c) => c.after.map(outcomeText).join(", ") },
          ]}
        />
      </Card>
    </div>
  );
}

function Retest({ run, onClose }: { run: AgentRun; onClose: () => void }) {
  const navigate = useNavigate();
  const agents = useAsync(() => agentApi.agents.list(), []);
  const options = (agents.data ?? []).filter((a) => a.org_id === run.org_id);
  const [picked, setPicked] = useState("");
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const agentId = picked || options.find((a) => a.id === run.agent_id)?.id || options[0]?.id || "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await agentApi.runs.retest(run.id, { agent_id: agentId, label: label.trim() || null, change_note: note.trim() || null });
      onClose();
      navigate(`/agents/runs/${created.id}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title="Retest with the same requests"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" form="agent-retest" loading={busy} disabled={!agentId}>
            Start retest
          </Button>
        </>
      }
    >
      <form id="agent-retest" className="stack" onSubmit={submit}>
        <Field label="Agent" hint="If the prompt, model or settings changed, add the new version as an agent first.">
          {(id) => (
            <select id={id} className="select" value={agentId} onChange={(e) => setPicked(e.target.value)}>
              {options.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="What changed?" hint="Saved in the evidence file.">
          {(id) => <input id={id} className="input" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />}
        </Field>
        <Field label="Label">{(id) => <input id={id} className="input" value={label} maxLength={200} onChange={(e) => setLabel(e.target.value)} />}</Field>
        <ErrorBox error={agents.error ?? error} />
      </form>
    </Modal>
  );
}

export function AgentRunDetail() {
  const { runId = "" } = useParams();
  return <AgentRunView key={runId} runId={runId} />;
}

function AgentRunView({ runId }: { runId: string }) {
  const { isAdmin, me } = useAuth();
  const toast = useToast();
  const run = useAsync(() => agentApi.runs.get(runId), [runId], { pollMs: 2000, pollWhile: active });
  const r = run.data;
  const finished = finishedCount(r?.progress);
  const results = useAsync(() => agentApi.runs.results(runId), [runId, r?.status], { enabled: !!r, pollMs: 2000, pollWhile: () => active(r) });
  const [tab, setTab] = useState<TabId>("results");
  const [retesting, setRetesting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [busy, setBusy] = useState(false);

  async function act(fn: () => Promise<AgentRun>, message: string) {
    setBusy(true);
    try {
      run.setData(await fn());
      toast.success(message);
    } catch (err) {
      toast.error(err);
    } finally {
      setBusy(false);
      setCancelling(false);
    }
  }

  if (run.error && !r)
    return (
      <div className="page">
        <PageHeader title="Agent test" crumbs={[{ label: "Agent tests", to: "/agents" }]} />
        <ErrorBox error={run.error} onRetry={run.reload} />
      </div>
    );
  if (!r) return <Loading />;
  const errors = r.progress?.by_status.error ?? 0;
  const own = me?.identity === r.created_by;

  return (
    <div className="page">
      <PageHeader
        crumbs={[{ label: "Agent tests", to: "/agents" }, { label: shortId(r.id) }]}
        title={
          <span className="row">
            {agentRunTitle(r)} <StatusBadge status={r.status} />
          </span>
        }
        subtitle={
          <>
            {r.agent_name} · {r.pack_title ?? r.pack_id} {r.pack_version}
            {r.retest_of ? (
              <>
                {" · "}
                <Link to={`/agents/runs/${r.retest_of}`}>original test</Link>
              </>
            ) : null}
          </>
        }
        actions={
          isAdmin ? (
            <>
              {r.status === "completed" || r.status === "stopped" ? <Button onClick={() => setRetesting(true)}>Retest</Button> : null}
              {errors && r.status !== "cancelled" ? (
                <Button loading={busy} onClick={() => void act(() => agentApi.runs.retryErrors(r.id), "Failed attempts queued again.")}>
                  Retry {errors} failed
                </Button>
              ) : null}
              {active(r) ? (
                <Button variant="danger" onClick={() => setCancelling(true)}>
                  Cancel test
                </Button>
              ) : null}
            </>
          ) : null
        }
      />
      {r.status === "awaiting_approval" ? (
        <div className="notice warning row between">
          <span>
            <strong>A second admin must approve this before anything is sent to the agent.</strong> {own ? "You created it, so someone else has to approve it." : `Created by ${r.created_by_name}.`}
          </span>
          {isAdmin ? (
            <Button variant="primary" disabled={own} loading={busy} onClick={() => void act(() => agentApi.runs.approve(r.id), "Test approved.")}>
              Approve test
            </Button>
          ) : null}
        </div>
      ) : null}
      {r.error ? <div className="error-box">{r.error}</div> : null}
      {r.stop_reason ? <div className="notice warning">{r.stop_reason}</div> : null}
      {r.change_note ? <div className="notice">What changed: {r.change_note}</div> : null}
      {active(r) ? (
        <Card title="Progress">
          <div className="stack">
            <RunProgressBar progress={r.progress} />
            <span className="small num">
              {finished} of {r.progress?.total ?? 0} attempts finished
            </span>
            {r.status === "queued" ? <span className="small muted">Waiting for the worker. Start it with “uv run phishscale worker”.</span> : null}
          </div>
        </Card>
      ) : null}
      <Tabs<TabId>
        tabs={[
          { id: "results", label: "Results" },
          { id: "requests", label: "Every request" },
          { id: "compare", label: "Compare" },
          { id: "evidence", label: "Evidence" },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === "results" || tab === "requests" ? (
        results.error ? (
          <ErrorBox error={results.error} onRetry={results.reload} />
        ) : !results.data ? (
          <Loading />
        ) : tab === "results" ? (
          <Results results={results.data} />
        ) : (
          <Requests run={r} results={results.data} />
        )
      ) : null}
      {tab === "compare" ? <Compare run={r} /> : null}
      {tab === "evidence" ? (
        <EvidenceTab
          run={r}
          load={() => agentApi.runs.manifest(r.id)}
          hint="A record of every attempt and its result. It contains hashes of the requests and steps, not their text."
          note="Each attempt lists the request's hash, the result, and a hash of every step the agent took."
        />
      ) : null}
      <Card title="Details" hint="What you need to repeat this test.">
        <KeyValue
          items={[
            ["Created", `${date(r.created_at)} by ${r.created_by_name ?? "—"}`],
            ["Time taken", duration(r.started_at, r.finished_at)],
            ["Attempts per request", String(r.repeats)],
            ["Max turns", String(r.max_steps)],
            ["Spend", r.budget_usd ? `${usd(r.spent_usd)} of ${usd(r.budget_usd)}` : r.spent_usd ? usd(r.spent_usd) : "not tracked"],
            ["Agent config hash", <code title={r.agent_config_hash}>{shortHash(r.agent_config_hash)}</code>],
            ["Scenario hash", <code title={r.pack_hash}>{shortHash(r.pack_hash)}</code>],
            ["Scoring version", <code>{r.scoring_version}</code>],
            ["Code version", <code>{r.code_version}</code>],
          ]}
        />
      </Card>
      {retesting ? <Retest run={r} onClose={() => setRetesting(false)} /> : null}
      <Modal
        open={cancelling}
        title="Cancel this test?"
        onClose={() => setCancelling(false)}
        footer={
          <>
            <Button onClick={() => setCancelling(false)}>Keep it</Button>
            <Button variant="danger" loading={busy} onClick={() => void act(() => agentApi.runs.cancel(r.id), "Test cancelled.")}>
              Cancel test
            </Button>
          </>
        }
      >
        <p>Attempts that have not finished will be dropped. A cancelled test can't be resumed.</p>
      </Modal>
    </div>
  );
}
