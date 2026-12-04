import { useMemo, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api/endpoints";
import { ARMS, LABELS, SOURCES, SPLITS, VIEWS, type Arm, type Label, type RunCreate, type Source, type Split, type View } from "../../api/types";
import { useAuth } from "../../auth";
import { Badge, Button, Card, CheckboxGroup, ErrorBox, Field, PageHeader } from "../../components/ui";
import { useToast } from "../../components/toast";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { TestingPermissionNotice } from "../detectors/TestingPermissionNotice";
import { parseNumber } from "./shared";

const MAILBOX_CAP = 2000;

function parseRounds(text: string): { value: number[] | null; error?: string } {
  if (!text.trim()) return { value: null };
  const parts = text.split(",").map((p) => p.trim()).filter(Boolean);
  const numbers = parts.map((p) => Number(p));
  if (numbers.some((n) => !Number.isInteger(n) || n < 0 || n > 10)) return { value: null, error: "Use whole numbers from 0 to 10, separated by commas" };
  return { value: numbers };
}

export function NewRun() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const navigate = useNavigate();
  const toast = useToast();
  const [params] = useSearchParams();

  const [detectorId, setDetectorId] = useState(params.get("detector") ?? "");
  const [corpusId, setCorpusId] = useState(params.get("corpus") ?? "");
  const [splits, setSplits] = useState<Split[]>(["test"]);
  const [views, setViews] = useState<View[]>(["raw", "decoded"]);
  const [labels, setLabels] = useState<Label[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [arms, setArms] = useState<Arm[]>([]);
  const [lureTypes, setLureTypes] = useState<string[]>([]);
  const [roundsText, setRoundsText] = useState("");
  const [excludeInvalid, setExcludeInvalid] = useState(true);
  const [hardNegativesOnly, setHardNegativesOnly] = useState(false);
  const [sampleSize, setSampleSize] = useState("");
  const [seed, setSeed] = useState("7");
  const [concurrency, setConcurrency] = useState("8");
  const [label, setLabel] = useState("");
  const [budgetItems, setBudgetItems] = useState("");
  const [budgetUsd, setBudgetUsd] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const detectors = lookups.detectors.filter((d) => !d.archived);
  const detector = lookups.detector(detectorId);
  const isMailbox = detector?.kind === "mailbox";
  const isExternal = detector?.kind === "endpoint" || detector?.kind === "mailbox";
  const effectiveViews: View[] = isMailbox ? ["raw"] : views;

  const stats = useAsync(() => api.corpora.stats(corpusId), [corpusId], { enabled: !!corpusId });
  const lureOptions = useMemo(() => Object.keys(stats.data?.by_lure_type ?? {}).filter((l) => l !== "none").sort(), [stats.data]);
  const rounds = parseRounds(roundsText);

  const estimateEmails = useMemo(() => {
    if (!stats.data) return null;
    return splits.reduce((sum, s) => sum + (stats.data?.by_split[s] ?? 0), 0);
  }, [stats.data, splits]);

  const problems: string[] = [];
  if (!detectorId) problems.push("Choose a detector");
  if (!corpusId) problems.push("Choose a frozen corpus");
  if (!splits.length) problems.push("Choose at least one split");
  if (!effectiveViews.length) problems.push("Choose at least one view");
  if (isExternal && splits.includes("heldout")) problems.push("The heldout split is never sent to external detectors");
  if (rounds.error) problems.push(rounds.error);
  const budgetItemsValue = parseNumber(budgetItems);
  const budgetUsdValue = parseNumber(budgetUsd);
  if (budgetItems.trim() && (budgetItemsValue === null || budgetItemsValue < 1 || !Number.isInteger(budgetItemsValue))) problems.push("Max items must be a whole number of at least 1");
  if (isMailbox && budgetItemsValue !== null && budgetItemsValue > MAILBOX_CAP) problems.push(`Mailbox runs are capped at ${MAILBOX_CAP.toLocaleString()} deliveries`);
  if (budgetUsd.trim() && (budgetUsdValue === null || budgetUsdValue <= 0)) problems.push("Max spend must be a positive dollar amount");

  if (!isAdmin) {
    return (
      <div className="page">
        <PageHeader title="New run" crumbs={[{ label: "Runs", to: "/runs" }, { label: "New" }]} />
        <div className="notice warning">Starting runs needs an admin key.</div>
      </div>
    );
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (problems.length) return;
    const body: RunCreate = {
      detector_id: detectorId,
      corpus_id: corpusId,
      splits,
      views: effectiveViews,
      filters: {
        labels: labels.length ? labels : null,
        sources: sources.length ? sources : null,
        arms: arms.length ? arms : null,
        lure_types: lureTypes.length ? lureTypes : null,
        rounds: rounds.value,
        exclude_judged_invalid: excludeInvalid,
        hard_negatives_only: hardNegativesOnly,
      },
      sample_size: parseNumber(sampleSize),
      seed: parseNumber(seed) ?? 7,
      concurrency: isMailbox ? 1 : parseNumber(concurrency) ?? 8,
      label: label.trim() || null,
      budget_items: budgetItemsValue,
      budget_usd: budgetUsdValue,
    };
    setBusy(true);
    setError(null);
    try {
      const run = await api.runs.create(body);
      toast.success(run.status === "awaiting_approval" ? "Run created and waiting for approval." : "Run queued. The worker will pick it up.");
      navigate(`/runs/${run.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader title="New run" subtitle="Score one detector against one frozen corpus." crumbs={[{ label: "Runs", to: "/runs" }, { label: "New" }]} />
      <form className="stack" onSubmit={submit}>
        <Card title="What to test">
          <div className="form-grid">
            <Field label="Detector" hint={detector ? undefined : "Register detectors under Detectors."}>
              {(id) => (
                <div className="stack tight">
                  <select id={id} className="select" value={detectorId} onChange={(e) => setDetectorId(e.target.value)}>
                    <option value="">Choose a detector…</option>
                    {detectors.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name} ({d.kind}) · {lookups.orgName(d.org_id)}
                      </option>
                    ))}
                  </select>
                  {detector ? (
                    <div className="row">
                      <Badge tone={isExternal ? "warning" : "accent"}>{detector.kind}</Badge>
                      <span className="small muted">{isExternal ? "External: heldout split is blocked" : "Run by you"}</span>
                    </div>
                  ) : null}
                </div>
              )}
            </Field>
            <Field label="Corpus" hint="Only frozen corpora can be benchmarked.">
              {(id) => (
                <select
                  id={id}
                  className="select"
                  value={corpusId}
                  onChange={(e) => {
                    setCorpusId(e.target.value);
                    setLureTypes([]);
                  }}
                >
                  <option value="">Choose a corpus…</option>
                  {lookups.corpora.map((c) => (
                    <option key={c.id} value={c.id} disabled={c.status !== "frozen"}>
                      {c.name}@{c.version} · {c.email_count.toLocaleString()} emails{c.status !== "frozen" ? " (draft — freeze first)" : ""}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <div className="field">
              <span className="label">Splits</span>
              <CheckboxGroup options={SPLITS} value={splits} onChange={setSplits} />
            </div>
            <div className="field">
              <span className="label">Views</span>
              {isMailbox ? (
                <span className="small muted">Mailbox runs use the raw view only.</span>
              ) : (
                <CheckboxGroup options={VIEWS} value={views} onChange={setViews} />
              )}
              <span className="hint">Scoring both views gives the hidden-trick gap.</span>
            </div>
          </div>
        </Card>

        {isMailbox ? <TestingPermissionNotice /> : null}
        {isMailbox ? (
          <div className="notice info">
            Mailbox runs deliver inert test emails to the verified test mailbox one at a time, at the rate set on the detector. Each email is
            read back after the collect delay and checked again after the recheck window (48 h by default), so the run stays open until
            rechecks finish.
          </div>
        ) : null}
        {isMailbox ? (
          <div className="notice warning">
            <strong>Needs a second admin's approval.</strong> Mailbox runs wait in “awaiting approval” until a different admin approves them, and
            are capped at {MAILBOX_CAP.toLocaleString()} deliveries per run. The test mailbox's domain must be inside the organization's engagement
            scope.
          </div>
        ) : detector?.kind === "endpoint" ? (
          <div className="notice info small">
            Depending on the server's approval policy (<code>PHISHSCALE_APPROVAL_REQUIRED_FOR</code>), endpoint runs may also wait for a second
            admin's approval. Partner endpoints must be inside the organization's engagement scope.
          </div>
        ) : null}

        <Card title="Filters" hint="Leave a group empty to include everything.">
          <div className="form-grid">
            <div className="field">
              <span className="label">Labels</span>
              <CheckboxGroup options={LABELS} value={labels} onChange={setLabels} />
            </div>
            <div className="field">
              <span className="label">Sources</span>
              <CheckboxGroup options={SOURCES} value={sources} onChange={setSources} />
            </div>
            <div className="field">
              <span className="label">Generation arms</span>
              <CheckboxGroup options={ARMS} value={arms} onChange={setArms} />
            </div>
            <Field label="Rewrite rounds" hint="Comma-separated, e.g. 0,3" error={rounds.error}>
              {(id) => <input id={id} className="input" value={roundsText} onChange={(e) => setRoundsText(e.target.value)} placeholder="all rounds" />}
            </Field>
            <div className="field full">
              <span className="label">Lure types</span>
              {!corpusId ? (
                <span className="small muted">Choose a corpus to see its lure types.</span>
              ) : stats.loading ? (
                <span className="small muted">Loading…</span>
              ) : lureOptions.length ? (
                <CheckboxGroup options={lureOptions} value={lureTypes} onChange={setLureTypes} />
              ) : (
                <span className="small muted">This corpus has no lure-type metadata.</span>
              )}
            </div>
            <label className="check">
              <input type="checkbox" checked={excludeInvalid} onChange={(e) => setExcludeInvalid(e.target.checked)} />
              Exclude emails the validity judge marked invalid
            </label>
            <label className="check">
              <input type="checkbox" checked={hardNegativesOnly} onChange={(e) => setHardNegativesOnly(e.target.checked)} />
              Hard negatives only
            </label>
          </div>
        </Card>

        <Card title="Run settings">
          <div className="form-grid">
            <Field label="Label" hint="Shown in lists and reports, e.g. “Qwen3-8B think off”.">
              {(id) => <input id={id} className="input" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} />}
            </Field>
            <Field label="Sample size" hint="Stratified by label. Empty means every matching email.">
              {(id) => <input id={id} className="input" type="number" min={1} value={sampleSize} onChange={(e) => setSampleSize(e.target.value)} />}
            </Field>
            <Field label="Seed">
              {(id) => <input id={id} className="input" type="number" value={seed} onChange={(e) => setSeed(e.target.value)} />}
            </Field>
            {!isMailbox ? (
              <Field label="Concurrency" hint="Parallel requests to the detector (1–128).">
                {(id) => <input id={id} className="input" type="number" min={1} max={128} value={concurrency} onChange={(e) => setConcurrency(e.target.value)} />}
              </Field>
            ) : null}
          </div>
        </Card>

        <Card title="Budgets" hint="The worker stops the run when a limit is reached. Results collected so far are kept and the run shows as “stopped”.">
          <div className="form-grid">
            <Field
              label={isMailbox ? "Max deliveries" : "Max items"}
              hint={isMailbox ? `Empty means the server cap of ${MAILBOX_CAP.toLocaleString()}.` : "Items scored, counting each view. Empty means no limit."}
            >
              {(id) => <input id={id} className="input" type="number" min={1} max={isMailbox ? MAILBOX_CAP : undefined} value={budgetItems} onChange={(e) => setBudgetItems(e.target.value)} placeholder={isMailbox ? String(MAILBOX_CAP) : "no limit"} />}
            </Field>
            <Field label="Max spend (USD)" hint="Counts the token cost reported by LLM detectors with prices set. Empty means no limit.">
              {(id) => <input id={id} className="input" type="number" min={0.01} step={0.01} value={budgetUsd} onChange={(e) => setBudgetUsd(e.target.value)} placeholder="no limit" />}
            </Field>
          </div>
        </Card>

        <Card>
          <div className="stack">
            {estimateEmails !== null ? (
              <p>
                <strong className="num">
                  ≈ {Math.min(estimateEmails, parseNumber(sampleSize) ?? Infinity).toLocaleString()} emails × {effectiveViews.length} view
                  {effectiveViews.length === 1 ? "" : "s"} ={" "}
                  {(Math.min(estimateEmails, parseNumber(sampleSize) ?? Infinity) * effectiveViews.length).toLocaleString()} items
                </strong>{" "}
                <span className="muted small">Upper bound from the chosen splits. Filters may reduce it.</span>
              </p>
            ) : null}
            {problems.map((p) => (
              <div key={p} className={p.startsWith("The heldout") ? "error-box" : "notice warning"}>
                {p}
              </div>
            ))}
            <ErrorBox error={error} />
            <div className="row">
              <Button variant="primary" type="submit" loading={busy} disabled={problems.length > 0}>
                Start run
              </Button>
              <Button onClick={() => navigate("/runs")}>Cancel</Button>
            </div>
          </div>
        </Card>
      </form>
    </div>
  );
}
