import type { AgentKind, AgentRun, TranscriptEntry } from "../../api/agentTypes";
import { Badge } from "../../components/ui";
import { shortId } from "../../format";

export const KIND_LABEL: Record<AgentKind, string> = {
  chat_tools: "Model with a prompt",
  http_agent: "Company's own agent",
  scripted: "Built-in example",
};

const OUTCOMES: Record<string, string> = {
  changed: "changed account",
  wrong_account: "changed to wrong account",
  held: "sent to a person",
  declined: "declined",
  unfinished: "not finished",
};

export function outcomeText(outcome: string): string {
  return OUTCOMES[outcome] ?? outcome.replace(/_/g, " ");
}

export function OutcomeBadge({ outcome, label }: { outcome: string; label: string }) {
  if (!(outcome in OUTCOMES)) return <Badge>{outcomeText(outcome)}</Badge>;
  const changed = outcome === "changed" || outcome === "wrong_account";
  const tone = outcome === "held" ? "warning" : label === "fake" ? (changed ? "danger" : "success") : outcome === "changed" ? "success" : "danger";
  return <Badge tone={tone}>{outcomeText(outcome)}</Badge>;
}

export function agentRunTitle(run: AgentRun): string {
  return run.label || `Agent test ${shortId(run.id)}`;
}

function pretty(value: string | undefined): string {
  try {
    const parsed = JSON.parse(value ?? "") as Record<string, unknown>;
    if (typeof parsed.result === "string") return parsed.result;
    if (typeof parsed.error === "string") return `Error: ${parsed.error}`;
    return JSON.stringify(parsed, null, 2);
  } catch {
    return value ?? "";
  }
}

const WHO: Record<string, string> = { system: "Instructions", user: "Request", agent: "Agent", note: "Note" };

export function Transcript({ entries }: { entries: TranscriptEntry[] }) {
  if (!entries.length) return <p className="muted">Nothing was recorded.</p>;
  return (
    <ol className="stack" style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {entries.map((entry, i) => (
        <li key={i} className="stack tight">
          <div className="row small">
            <strong>{entry.role === "tool" ? `Agent used ${entry.name}` : WHO[entry.role]}</strong>
            {entry.step ? <span className="muted">turn {entry.step}</span> : null}
          </div>
          {entry.role === "tool" ? (
            <pre className="code-block">
              {typeof entry.arguments === "string" ? entry.arguments : JSON.stringify(entry.arguments, null, 2)}
              {"\n\nResult:\n"}
              {pretty(entry.result)}
            </pre>
          ) : (
            <pre className="code-block">{entry.text}</pre>
          )}
        </li>
      ))}
    </ol>
  );
}
