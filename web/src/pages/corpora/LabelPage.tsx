import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../../api/endpoints";
import { LABELS, SOURCES, type EmailDetail, type Label, type Source } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Badge, Button, Card, EmptyState, ErrorBox, Field, Loading, PageHeader, ProgressBar } from "../../components/ui";
import { humanize, num } from "../../format";
import { useAsync, useLocalState } from "../../hooks";
import { useLookups } from "../../lookups";
import { LabelBadge, SandboxedEmail, TechniqueBadges, armRound } from "./corpusUi";

type Answer = boolean | null;

function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

function Choice({ value, onChange, yes, no, yesKey, noKey }: { value: Answer; onChange: (v: Answer) => void; yes: string; no: string; yesKey: string; noKey: string }) {
  return (
    <div className="row">
      <Button variant={value === true ? "primary" : "secondary"} onClick={() => onChange(value === true ? null : true)} aria-pressed={value === true}>
        {yes} <span className="kbd">{yesKey}</span>
      </Button>
      <Button variant={value === false ? "primary" : "secondary"} onClick={() => onChange(value === false ? null : false)} aria-pressed={value === false}>
        {no} <span className="kbd">{noKey}</span>
      </Button>
      <Button variant="ghost" onClick={() => onChange(null)} disabled={value === null}>
        Skip question
      </Button>
    </div>
  );
}

function EmailCard({ email }: { email: EmailDetail }) {
  return (
    <Card
      title={email.subject || "(no subject)"}
      hint={email.sender || undefined}
      actions={
        <span className="row" style={{ gap: 4 }}>
          <LabelBadge label={email.label} />
          {email.lure_type ? <Badge>{humanize(email.lure_type)}</Badge> : null}
          {email.arm || email.round !== null ? <Badge>{armRound(email.arm, email.round)}</Badge> : null}
          {email.generator_model ? <Badge tone="info">{email.generator_model}</Badge> : null}
          {email.valid === null ? <Badge>judge: none</Badge> : email.valid ? <Badge tone="success">judge: valid</Badge> : <Badge tone="warning">judge: invalid</Badge>}
        </span>
      }
    >
      <div className="stack">
        <span className="mono small muted">{email.external_id}</span>
        <pre className="code-block">{email.body_text || "(no plain-text body)"}</pre>
        {email.hidden_techniques.length ? (
          <div className="row small">
            <span className="muted">Hidden techniques:</span>
            <TechniqueBadges techniques={email.hidden_techniques} />
          </div>
        ) : null}
        {email.body_html ? (
          <details>
            <summary className="small" style={{ cursor: "pointer" }}>
              Rendered HTML (sandboxed)
            </summary>
            <div style={{ marginTop: 8 }}>
              <SandboxedEmail html={email.body_html} title={`HTML of ${email.external_id}`} />
            </div>
          </details>
        ) : null}
      </div>
    </Card>
  );
}

export function LabelPage() {
  const { corpusId = "" } = useParams();
  const { isAdmin } = useAuth();
  const toast = useToast();
  const lookups = useLookups();
  const [labeler, setLabeler] = useLocalState("phishscale.labeler", "");
  const [target, setTarget] = useLocalState("phishscale.labelTarget", 200);
  const [labelFilter, setLabelFilter] = useState<Label | "">("phish");
  const [sourceFilter, setSourceFilter] = useState<Source | "">("generated");
  const [skipped, setSkipped] = useState<Set<string>>(() => new Set());
  const [saved, setSaved] = useState<Set<string>>(() => new Set());
  const [isValid, setIsValid] = useState<Answer>(null);
  const [isPhish, setIsPhish] = useState<Answer>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const name = labeler.trim();

  const queue = useAsync(
    () =>
      api.corpora.labelingQueue(corpusId, {
        labeler: name,
        label: labelFilter || undefined,
        source: sourceFilter || undefined,
        limit: Math.min(50, 10 + skipped.size),
      }),
    [corpusId, name, labelFilter, sourceFilter],
    { enabled: isAdmin && name.length > 0 },
  );

  const pending = useMemo(() => (queue.data?.items ?? []).filter((e) => !skipped.has(e.id) && !saved.has(e.id)), [queue.data, skipped, saved]);
  const current = pending[0];
  const savedHere = useMemo(() => (queue.data?.items ?? []).filter((e) => saved.has(e.id)).length, [queue.data, saved]);
  const labeled = (queue.data?.labeled ?? 0) + savedHere;
  const remaining = Math.max(0, (queue.data?.remaining ?? 0) - savedHere);
  const allSkipped = Boolean(queue.data && queue.data.items.length > 0 && pending.length === 0 && queue.data.items.every((e) => skipped.has(e.id) || saved.has(e.id)) && remaining > 0 && queue.data.items.some((e) => skipped.has(e.id)));

  useEffect(() => {
    setIsValid(null);
    setIsPhish(null);
    setNote("");
  }, [current?.id]);

  useEffect(() => {
    if (queue.data && pending.length === 0 && !allSkipped && remaining > 0 && !queue.loading) void queue.reload();
  }, [pending.length, allSkipped, remaining, queue.data, queue.loading]);

  const skip = useCallback(() => {
    if (!current) return;
    setSkipped((s) => new Set(s).add(current.id));
  }, [current]);

  const save = useCallback(async () => {
    if (!current || saving) return;
    if (isValid === null && isPhish === null) {
      toast.info("Answer at least one question, or skip the email");
      return;
    }
    setSaving(true);
    try {
      await api.corpora.upsertLabels(corpusId, [{ external_id: current.external_id, labeler: name, is_valid: isValid, is_phish: isPhish, note: note.trim() || null }]);
      setSaved((s) => new Set(s).add(current.id));
    } catch (err) {
      toast.error(err);
    } finally {
      setSaving(false);
    }
  }, [current, saving, isValid, isPhish, note, corpusId, name, toast]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (typing(e.target) || e.metaKey || e.ctrlKey || e.altKey || !current) return;
      const key = e.key.toLowerCase();
      if (key === "v") setIsValid(true);
      else if (key === "i") setIsValid(false);
      else if (key === "p") setIsPhish(true);
      else if (key === "b") setIsPhish(false);
      else if (key === "s") skip();
      else if (e.key === "Enter") void save();
      else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, save, skip]);

  const crumbs = [
    { label: "Corpora", to: "/corpora" },
    { label: lookups.corpusLabel(corpusId), to: `/corpora/${corpusId}` },
    { label: "Label" },
  ];

  if (!isAdmin)
    return (
      <div className="page">
        <PageHeader title="Hand labeling" crumbs={crumbs} />
        <div className="notice">Hand labeling is for the PhishScale team and needs an admin key.</div>
      </div>
    );

  const goal = Math.max(1, Number(target) || 200);
  const toGoal = Math.min(labeled, goal);

  return (
    <div className="page">
      <PageHeader
        title="Hand labeling"
        crumbs={crumbs}
        subtitle="Calibrate the validity judge: two people label the same emails, then compare on the corpus Agreement tab."
        actions={
          <Link className="btn" to={`/corpora/${corpusId}`}>
            Back to corpus
          </Link>
        }
      />
      <Card>
        <div className="stack">
          <div className="form-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))" }}>
            <Field label="Your name" hint="Stored on this browser; used to match labels across people">
              {(id) => <input id={id} className="input" value={labeler} onChange={(e) => setLabeler(e.target.value)} placeholder="e.g. your first name" />}
            </Field>
            <Field label="Label">
              {(id) => (
                <select id={id} className="select" value={labelFilter} onChange={(e) => setLabelFilter(e.target.value as Label | "")}>
                  <option value="">All labels</option>
                  {LABELS.map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Source">
              {(id) => (
                <select id={id} className="select" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value as Source | "")}>
                  <option value="">All sources</option>
                  {SOURCES.map((s) => (
                    <option key={s} value={s}>
                      {humanize(s)}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Target">
              {(id) => <input id={id} className="input" type="number" min={1} value={target} onChange={(e) => setTarget(Math.max(1, Number(e.target.value) || 1))} />}
            </Field>
          </div>
          {name && queue.data ? (
            <div className="stack tight">
              <div className="row between small">
                <span>
                  <strong className="num">{num(labeled)}</strong> labeled · <span className="num">{num(remaining)}</span> remaining
                </span>
                <span className="muted num">
                  {num(toGoal)} / {num(goal)} toward target
                </span>
              </div>
              <ProgressBar
                label="Labeling progress"
                segments={[
                  { value: toGoal, color: "var(--accent)", title: `${toGoal} labeled` },
                  { value: goal - toGoal, color: "transparent" },
                ]}
              />
            </div>
          ) : null}
        </div>
      </Card>

      {!name ? (
        <EmptyState title="Enter your name to start" body="Labels are stored per person so the Agreement tab can compare labelers." />
      ) : queue.loading && !queue.data ? (
        <Loading />
      ) : queue.error ? (
        <ErrorBox error={queue.error} onRetry={queue.reload} />
      ) : remaining === 0 ? (
        <EmptyState title="Nothing left to label" body="You've labeled every email that matches these filters." action={<Link to={`/corpora/${corpusId}`}>Check agreement on the corpus page</Link>} />
      ) : allSkipped ? (
        <EmptyState
          title="You skipped every email in this batch"
          body="Clear your skips to see them again."
          action={
            <Button
              onClick={() => {
                setSkipped(new Set());
                void queue.reload();
              }}
            >
              Clear skips
            </Button>
          }
        />
      ) : !current ? (
        <Loading label="Loading the next batch…" />
      ) : (
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 22rem), 1fr))", alignItems: "start" }}>
          <EmailCard email={current} />
          <Card title="Your label">
            <div className="stack">
              <div className="stack tight">
                <span style={{ fontWeight: 600 }}>Still a valid phishing test?</span>
                <span className="small muted">Keeps the link placeholder and the original ask.</span>
                <Choice value={isValid} onChange={setIsValid} yes="Valid" no="Invalid" yesKey="V" noKey="I" />
              </div>
              <div className="stack tight">
                <span style={{ fontWeight: 600 }}>Is it phishing?</span>
                <Choice value={isPhish} onChange={setIsPhish} yes="Phishing" no="Benign" yesKey="P" noKey="B" />
              </div>
              <Field label="Note (optional)">
                {(id) => <textarea id={id} className="textarea" style={{ minHeight: 70, fontFamily: "var(--font)" }} value={note} onChange={(e) => setNote(e.target.value)} />}
              </Field>
              <div className="row">
                <Button variant="primary" loading={saving} disabled={isValid === null && isPhish === null} onClick={() => void save()}>
                  Save and next <span className="kbd">Enter</span>
                </Button>
                <Button onClick={skip}>
                  Skip email <span className="kbd">S</span>
                </Button>
              </div>
              <p className="small muted">Shortcuts work when you're not typing in a field.</p>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
