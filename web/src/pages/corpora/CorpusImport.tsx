import { useState } from "react";
import { api } from "../../api/endpoints";
import { SPLITS, type Corpus, type ImportResult, type Split } from "../../api/types";
import { useToast } from "../../components/toast";
import { Button, Card, ErrorBox, Field, Stat, Table, Tabs } from "../../components/ui";
import { num } from "../../format";

const EXAMPLE = `{"external_id": "gen-000123", "label": "phish", "source": "generated", "split": "test",
 "lure_type": "invoice", "arm": "detector_feedback", "round": 2,
 "generator_model": "qwen3-8b", "generator_size_b": 8, "generator_reasoning": false,
 "valid": true, "subject": "Invoice 4471 overdue", "sender": "billing@vendor.example",
 "body_text": "Your invoice is overdue. Review it here: [LINK]", "body_html": null}`;

const FORMATS = [
  { id: "jsonl", label: "JSONL (one record per line)" },
  { id: "kaggle_kd10000", label: "Kaggle KD-10000 CSV" },
];

function parseRecords(text: string): { records?: Record<string, unknown>[]; error?: string } {
  const trimmed = text.trim();
  if (!trimmed) return { error: "Paste at least one record" };
  try {
    if (trimmed.startsWith("[")) {
      const parsed = JSON.parse(trimmed);
      if (!Array.isArray(parsed)) return { error: "Expected a JSON array" };
      return { records: parsed as Record<string, unknown>[] };
    }
    const records = trimmed
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line, i) => {
        try {
          return JSON.parse(line) as Record<string, unknown>;
        } catch {
          throw new Error(`Line ${i + 1} is not valid JSON`);
        }
      });
    if (records.some((r) => r === null || typeof r !== "object" || Array.isArray(r))) return { error: "Every line must be a JSON object" };
    return { records };
  } catch (err) {
    return { error: err instanceof Error ? err.message : "Could not parse the records" };
  }
}

function ResultPanel({ result }: { result: ImportResult }) {
  return (
    <div className="stack">
      <div className="tiles">
        <Stat label="Imported" value={num(result.imported)} tone={result.imported ? "good" : undefined} />
        <Stat label="Duplicates skipped" value={num(result.duplicates)} />
        <Stat label="Rejected" value={num(result.rejected.length)} tone={result.rejected.length ? "bad" : undefined} sub={result.rejected.length >= 500 ? "showing the first 500" : undefined} />
        <Stat label="Corpus size now" value={num(result.email_count)} />
      </div>
      {result.rejected.length ? (
        <Card title="Rejected records" flush>
          <Table
            columns={[
              { key: "id", header: "External ID", render: (r) => <span className="mono small">{r.external_id}</span> },
              { key: "reasons", header: "Reasons", render: (r) => r.reasons.join("; ") },
            ]}
            rows={result.rejected.slice(0, 100)}
            rowKey={(r) => `${r.external_id}-${r.reasons.join("|")}`}
          />
        </Card>
      ) : null}
    </div>
  );
}

export function CorpusImport({ corpus, onImported }: { corpus: Corpus; onImported: () => void }) {
  const toast = useToast();
  const [mode, setMode] = useState<"file" | "paste">("file");
  const [file, setFile] = useState<File | null>(null);
  const [format, setFormat] = useState("jsonl");
  const [split, setSplit] = useState<Split>("test");
  const [text, setText] = useState("");
  const [domains, setDomains] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const parsed = mode === "paste" && text.trim() ? parseRecords(text) : null;

  function chooseFormat(value: string) {
    setFormat(value);
    if (value === "kaggle_kd10000") setSplit("dev");
  }

  async function submit() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      let out: ImportResult;
      if (mode === "file") {
        if (!file) return;
        out = await api.corpora.upload(corpus.id, file, format, split);
      } else {
        if (!parsed?.records) return;
        out = await api.corpora.importRecords(corpus.id, {
          records: parsed.records,
          default_split: split,
          allowed_link_domains: domains
            .split(",")
            .map((d) => d.trim())
            .filter(Boolean),
        });
      }
      setResult(out);
      toast.success(`Imported ${num(out.imported)} email${out.imported === 1 ? "" : "s"}`);
      onImported();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const ready = mode === "file" ? Boolean(file) : Boolean(parsed?.records?.length);

  return (
    <div className="stack">
      <div className="notice">
        Generated phishing must contain the <code>[LINK]</code> placeholder and no live URLs or attachments, or it is rejected. Emails from other sources may contain real URLs; those are replaced before any email goes to an external detector.
      </div>
      <Card
        title="Import emails"
        hint="Imports only go into draft corpora. Records with an external_id that already exists are skipped."
        actions={<Tabs tabs={[{ id: "file", label: "Upload a file" }, { id: "paste", label: "Paste records" }]} value={mode} onChange={(m) => setMode(m)} />}
      >
        <div className="stack">
          {mode === "file" ? (
            <div className="form-grid">
              <Field label="File" hint={file ? `${file.name} · ${num(file.size)} bytes` : "JSONL or CSV"} className="full">
                {(id) => <input id={id} className="input" type="file" accept=".jsonl,.json,.csv,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />}
              </Field>
              <Field label="Format">
                {(id) => (
                  <select id={id} className="select" value={format} onChange={(e) => chooseFormat(e.target.value)}>
                    {FORMATS.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.label}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Default split" hint="Used when a record has no split">
                {(id) => (
                  <select id={id} className="select" value={split} onChange={(e) => setSplit(e.target.value as Split)}>
                    {SPLITS.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              {format === "kaggle_kd10000" ? (
                <div className="notice warning full">
                  The Kaggle file leaks its labels: every legitimate email starts with "Subject:" and every phishing email ends with "Keywords: …". The importer strips both and keeps the keywords as metadata. The records always go to the dev split: use them as a practice set, not for reported results.
                </div>
              ) : null}
            </div>
          ) : (
            <div className="form-grid">
              <Field label="Records" hint="A JSON array or one JSON object per line" className="full" error={parsed?.error}>
                {(id) => <textarea id={id} className={parsed?.error ? "textarea invalid" : "textarea"} rows={10} spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} placeholder={EXAMPLE} />}
              </Field>
              <Field label="Default split">
                {(id) => (
                  <select id={id} className="select" value={split} onChange={(e) => setSplit(e.target.value as Split)}>
                    {SPLITS.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Allowed link domains" hint="Comma-separated. Only needed if generated phishing links to a domain you own.">
                {(id) => <input id={id} className="input" value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="t.cams-test.org" />}
              </Field>
              {parsed?.records ? <span className="small muted full">{num(parsed.records.length)} records ready to import</span> : null}
            </div>
          )}
          <ErrorBox error={error} />
          <div className="row">
            <Button variant="primary" loading={busy} disabled={!ready} onClick={() => void submit()}>
              Import
            </Button>
          </div>
        </div>
      </Card>
      {result ? <ResultPanel result={result} /> : null}
      <Card title="Record format" hint="Fields beyond external_id, label, source and a body are optional">
        <pre className="code-block">{EXAMPLE}</pre>
        <p className="small muted" style={{ marginTop: 8 }}>
          label: phish | benign · source: generated | apwg | donated | synthetic_benign | public · split: dev | test | heldout · arm: one_shot | self_critique | detector_feedback. Set is_hard_negative on benign look-alikes. raw_eml may replace the body fields, and hidden_techniques is detected automatically when omitted.
        </p>
      </Card>
    </div>
  );
}
