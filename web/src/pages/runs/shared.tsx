import { ACTIVE_RUN_STATUSES, type Run, type RunProgress, type RunStatus } from "../../api/types";
import { ProgressBar } from "../../components/ui";
import { shortId } from "../../format";

export const ACTIVE_STATUSES: RunStatus[] = ACTIVE_RUN_STATUSES;
export const FINISHED_STATUSES: RunStatus[] = ["completed", "stopped"];

export function isActive(run: Run | undefined): boolean {
  return !!run && ACTIVE_STATUSES.includes(run.status);
}

export function isFinished(run: Run | undefined): boolean {
  return !!run && FINISHED_STATUSES.includes(run.status);
}

export function statusLabel(status: string): string {
  return status === "awaiting_approval" ? "awaiting approval" : status.replace(/_/g, " ");
}

export function runTitle(run: Run): string {
  return run.label || `Run ${shortId(run.id)}`;
}

export function finishedCount(progress: RunProgress | null | undefined): number {
  if (!progress) return 0;
  const s = progress.by_status;
  return (s.done ?? 0) + (s.error ?? 0) + (s.cancelled ?? 0);
}

export function RunProgressBar({ progress }: { progress: RunProgress | null | undefined }) {
  const s = progress?.by_status ?? {};
  return (
    <ProgressBar
      label="Run progress"
      segments={[
        { value: s.done ?? 0, color: "var(--ok)", title: `done ${s.done ?? 0}` },
        { value: s.error ?? 0, color: "var(--bad)", title: `error ${s.error ?? 0}` },
        { value: s.delivered ?? 0, color: "var(--violet)", title: `delivered ${s.delivered ?? 0}` },
        { value: s.in_progress ?? 0, color: "var(--info)", title: `in progress ${s.in_progress ?? 0}` },
        { value: (s.pending ?? 0) + (s.cancelled ?? 0), color: "var(--line)", title: `pending ${s.pending ?? 0}` },
      ]}
    />
  );
}

export function parseNumber(text: string): number | null {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}
