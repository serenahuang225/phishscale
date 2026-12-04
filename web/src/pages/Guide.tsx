import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import { Badge, Button, Card, Modal, PageHeader, ProgressBar } from "../components/ui";
import { useLocalState } from "../hooks";
import { GUIDE_PARTS, GUIDE_STEPS, type GuideShot, type GuideStep } from "./guideSteps";

const WHO_TONE = { admin: "accent", anyone: "neutral", partner: "violet" } as const;
const WHO_LABEL = { admin: "Admin", anyone: "Everyone", partner: "Partners" } as const;

function shotUrl(file: string): string {
  return `${import.meta.env.BASE_URL}tutorial/${file}`;
}

function Code({ text }: { text: string }) {
  const parts = text.split("`");
  return (
    <>
      {parts.map((part, i) => (i % 2 === 1 ? <code key={i}>{part}</code> : <span key={i}>{part}</span>))}
    </>
  );
}

function StepCard({ step, index, done, onToggle, onZoom }: { step: GuideStep; index: number; done: boolean; onToggle: () => void; onZoom: (shot: GuideShot) => void }) {
  return (
    <section id={`guide-${step.id}`} className="card" style={{ scrollMarginTop: 16 }}>
      <div className="card-header">
        <div className="stack tight" style={{ minWidth: 0 }}>
          <span className="small muted">Step {index + 1}</span>
          <h2>{step.title}</h2>
        </div>
        <div className="actions">
          <Badge tone={WHO_TONE[step.who]}>{WHO_LABEL[step.who]}</Badge>
          <label className="check small">
            <input type="checkbox" checked={done} onChange={onToggle} />
            Done
          </label>
        </div>
      </div>
      <div className="card-body stack">
        <p>{step.summary}</p>
        <ol className="stack tight" style={{ margin: 0, paddingLeft: 20 }}>
          {step.steps.map((s) => (
            <li key={s}>
              <Code text={s} />
            </li>
          ))}
        </ol>
        {step.warning ? (
          <div className="notice warning small">
            <strong>Before you start:</strong> <Code text={step.warning} />
          </div>
        ) : null}
        {step.tip ? (
          <div className="notice info small">
            <Code text={step.tip} />
          </div>
        ) : null}
        {step.shots.length ? (
          <div className={step.shots.length > 1 ? "grid cols-2" : "grid"}>
            {step.shots.map((shot) => (
              <figure key={shot.file} style={{ margin: 0 }} className="stack tight">
                <button
                  type="button"
                  onClick={() => onZoom(shot)}
                  style={{ padding: 0, border: "1px solid var(--line)", borderRadius: 6, background: "none", cursor: "zoom-in", display: "block" }}
                  aria-label={`Enlarge screenshot: ${shot.caption}`}
                >
                  <img src={shotUrl(shot.file)} alt={shot.caption} loading="lazy" style={{ display: "block", width: "100%", borderRadius: 6 }} />
                </button>
                <figcaption className="small muted">{shot.caption}</figcaption>
              </figure>
            ))}
          </div>
        ) : null}
        {step.links.length ? (
          <div className="row">
            {step.links.map((l) => (
              <Link key={l.to} to={l.to} className="btn small">
                {l.label} →
              </Link>
            ))}
          </div>
        ) : null}
      </div>
    </section>
  );
}

export function Guide() {
  const { isAdmin } = useAuth();
  const [done, setDone] = useLocalState<string[]>("phishscale.guideDone", []);
  const [zoom, setZoom] = useState<GuideShot | null>(null);
  const steps = isAdmin ? GUIDE_STEPS : GUIDE_STEPS.filter((s) => s.who !== "admin");
  const finished = steps.filter((s) => done.includes(s.id)).length;

  function toggle(id: string) {
    setDone(done.includes(id) ? done.filter((d) => d !== id) : [...done, id]);
  }

  return (
    <div className="page">
      <PageHeader
        title="Guide"
        subtitle={
          isAdmin
            ? "A walkthrough of a full benchmark: set up a partner, prepare a corpus, connect a detector, run it under the controls, and read the results."
            : "How to read your scorecards, comparisons and evidence."
        }
        actions={
          done.length ? (
            <Button size="small" variant="ghost" onClick={() => setDone([])}>
              Reset progress
            </Button>
          ) : null
        }
      />
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 220px) minmax(0, 1fr)", gap: 20, alignItems: "start" }} className="guide-layout">
        <nav className="card" aria-label="Guide steps" style={{ position: "sticky", top: 16 }}>
          <div className="card-body stack tight">
            <span className="small muted num">
              {finished} of {steps.length} done
            </span>
            <ProgressBar segments={[{ value: finished, color: "var(--ok)" }, { value: steps.length - finished, color: "var(--line)" }]} label="guide progress" />
            {GUIDE_PARTS.map((part) => {
              const inPart = steps.filter((s) => s.part === part);
              if (!inPart.length) return null;
              return (
                <div key={part} className="stack tight" style={{ marginTop: 8 }}>
                  <span className="small faint" style={{ textTransform: "uppercase", letterSpacing: "0.05em" }}>
                    {part}
                  </span>
                  {inPart.map((s) => (
                    <a
                      key={s.id}
                      href={`#/guide`}
                      onClick={(e) => {
                        e.preventDefault();
                        document.getElementById(`guide-${s.id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
                      }}
                      className="small"
                      style={{ display: "flex", gap: 6, alignItems: "baseline" }}
                    >
                      <span aria-hidden style={{ color: done.includes(s.id) ? "var(--ok)" : "var(--faint)" }}>
                        {done.includes(s.id) ? "✓" : "○"}
                      </span>
                      <span>{s.title}</span>
                    </a>
                  ))}
                </div>
              );
            })}
          </div>
        </nav>
        <div className="stack" style={{ gap: 16, minWidth: 0 }}>
          {isAdmin ? (
            <Card title="Before you start">
              <div className="stack tight small">
                <span>
                  Run the API with <code>uv run phishscale serve</code> and the worker with <code>uv run phishscale worker</code>. Runs only make progress while the worker is running.
                </span>
                <span>
                  For a sandbox with realistic data, run <code>uv run phishscale seed-demo</code> and <code>uv run phishscale demo-detector</code>. The screenshots below come from that demo workspace.
                </span>
              </div>
            </Card>
          ) : null}
          {steps.map((step, i) => (
            <StepCard key={step.id} step={step} index={i} done={done.includes(step.id)} onToggle={() => toggle(step.id)} onZoom={setZoom} />
          ))}
        </div>
      </div>
      <Modal open={!!zoom} title={zoom?.caption ?? ""} onClose={() => setZoom(null)} wide>
        {zoom ? <img src={shotUrl(zoom.file)} alt={zoom.caption} style={{ display: "block", width: "100%" }} /> : null}
      </Modal>
    </div>
  );
}
