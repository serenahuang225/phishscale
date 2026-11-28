import type { CellRate } from "../../api/types";
import { pct, proportionDetail } from "../../format";

export function RoundBars({ cells }: { cells: CellRate[] }) {
  const usable = cells
    .filter((c) => c.miss_rate.n > 0 && c.miss_rate.value !== null)
    .sort((a, b) => Number(a.key.round ?? -1) - Number(b.key.round ?? -1));
  if (!usable.length) return <p className="muted">No rewrite-round data in this run.</p>;

  const width = 560;
  const height = 240;
  const pad = { left: 44, right: 16, top: 24, bottom: 40 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const top = Math.max(...usable.map((c) => c.miss_rate.ci_high ?? c.miss_rate.value ?? 0));
  const yMax = Math.max(0.1, Math.ceil(top * 10) / 10);
  const y = (v: number) => pad.top + innerH - (v / yMax) * innerH;
  const slot = innerW / usable.length;
  const barW = Math.min(64, slot * 0.6);
  const ticks = Array.from({ length: 6 }, (_, i) => (yMax / 5) * i);

  return (
    <svg className="chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Miss rate by rewrite round" style={{ width: "100%", maxWidth: width, height: "auto" }}>
      {ticks.map((t) => (
        <g key={t}>
          <line className="grid-line" x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} />
          <text x={pad.left - 6} y={y(t) + 4} textAnchor="end">
            {pct(t, 0)}
          </text>
        </g>
      ))}
      <line x1={pad.left} x2={width - pad.right} y1={y(0)} y2={y(0)} stroke="var(--line)" />
      {usable.map((cell, i) => {
        const v = cell.miss_rate.value ?? 0;
        const cx = pad.left + slot * i + slot / 2;
        const low = cell.miss_rate.ci_low;
        const high = cell.miss_rate.ci_high;
        return (
          <g key={i}>
            <title>{`Round ${cell.key.round ?? "?"}: ${proportionDetail(cell.miss_rate)}`}</title>
            <rect x={cx - barW / 2} y={y(v)} width={barW} height={Math.max(0, y(0) - y(v))} fill="var(--warn)" rx={3} />
            {low !== null && high !== null ? (
              <g stroke="var(--ink)" strokeWidth={1.2} opacity={0.7}>
                <line x1={cx} x2={cx} y1={y(low)} y2={y(high)} />
                <line x1={cx - 6} x2={cx + 6} y1={y(low)} y2={y(low)} />
                <line x1={cx - 6} x2={cx + 6} y1={y(high)} y2={y(high)} />
              </g>
            ) : null}
            <text x={cx + barW / 2 + 4} y={y(v) + 4} style={{ fill: "var(--ink)", fontWeight: 600 }}>
              {pct(v, 0)}
            </text>
            <text x={cx} y={y(0) + 16} textAnchor="middle">
              {cell.key.round ?? "—"}
            </text>
          </g>
        );
      })}
      <text x={pad.left + innerW / 2} y={height - 6} textAnchor="middle">
        Rewrite round (whiskers: 95% CI)
      </text>
    </svg>
  );
}
