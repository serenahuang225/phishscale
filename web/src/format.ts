import type { Estimate, Proportion } from "./api/types";

export const dash = "—";

export function pct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return dash;
  return `${(value * 100).toFixed(digits)}%`;
}

export function ci(low: number | null | undefined, high: number | null | undefined, digits = 1): string {
  if (low === null || low === undefined || high === null || high === undefined) return "";
  return `${(low * 100).toFixed(digits)}–${(high * 100).toFixed(digits)}%`;
}

export function proportion(p: Proportion | null | undefined, digits = 1): string {
  if (!p || p.n === 0 || p.value === null) return dash;
  return pct(p.value, digits);
}

export function proportionDetail(p: Proportion | null | undefined, digits = 1): string {
  if (!p || p.n === 0) return "no data";
  const bounds = ci(p.ci_low, p.ci_high, digits);
  const zero = p.k === 0 && p.upper_bound_zero !== null ? ` · < ${pct(p.upper_bound_zero, 2)} (rule of 3)` : "";
  return `${p.k}/${p.n}${bounds ? ` · 95% CI ${bounds}` : ""}${zero}`;
}

export function estimate(e: Estimate | null | undefined, digits = 3): string {
  if (!e || e.value === null) return dash;
  return e.value.toFixed(digits);
}

export function estimateCi(e: Estimate | null | undefined, digits = 3): string {
  if (!e || e.ci_low === null || e.ci_high === null) return "";
  return `${e.ci_low.toFixed(digits)}–${e.ci_high.toFixed(digits)}`;
}

export function num(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return dash;
  return value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function ms(value: number | null | undefined): string {
  if (value === null || value === undefined) return dash;
  if (value >= 10000) return `${(value / 1000).toFixed(1)} s`;
  return `${Math.round(value).toLocaleString()} ms`;
}

export function usd(value: number | null | undefined): string {
  if (value === null || value === undefined) return dash;
  return value >= 100 ? `$${value.toFixed(0)}` : `$${value.toFixed(value >= 1 ? 2 : 4)}`;
}

export function date(value: string | null | undefined): string {
  if (!value) return dash;
  const d = new Date(value);
  return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function ago(value: string | null | undefined): string {
  if (!value) return dash;
  const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return `${Math.floor(seconds / 86400)} d ago`;
}

export function duration(start: string | null | undefined, end: string | null | undefined): string {
  if (!start) return dash;
  const seconds = Math.max(0, Math.round(((end ? new Date(end).getTime() : Date.now()) - new Date(start).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`;
}

export function shortId(id: string | null | undefined): string {
  return id ? id.slice(0, 8) : dash;
}

export function shortHash(hash: string | null | undefined): string {
  return hash ? hash.slice(0, 12) : dash;
}

export function humanize(value: string | null | undefined): string {
  if (!value) return dash;
  return value.replace(/_/g, " ");
}

export function kappa(value: number | null | undefined): string {
  if (value === null || value === undefined) return dash;
  return value.toFixed(2);
}
