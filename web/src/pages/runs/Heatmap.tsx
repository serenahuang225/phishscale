import type { CellRate } from "../../api/types";
import { humanize, pct, proportionDetail } from "../../format";

const STOPS: [number, number, number][] = [
  [68, 1, 84],
  [59, 82, 139],
  [33, 145, 140],
  [94, 201, 98],
  [253, 231, 37],
];

export function scaleColor(t: number): { background: string; color: string } {
  const x = Math.min(1, Math.max(0, t)) * (STOPS.length - 1);
  const i = Math.min(STOPS.length - 2, Math.floor(x));
  const f = x - i;
  const [r, g, b] = STOPS[i].map((c, k) => Math.round(c + (STOPS[i + 1][k] - c) * f));
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return { background: `rgb(${r}, ${g}, ${b})`, color: luminance > 0.55 ? "#111" : "#fff" };
}

const ARM_ORDER = ["one_shot", "self_critique", "detector_feedback"];

function columnKey(cell: CellRate): string {
  return `${cell.key.arm ?? "none"}|${cell.key.round ?? "-"}`;
}

function columnLabel(key: string): string {
  const [arm, round] = key.split("|");
  const armLabel = arm === "none" ? "no arm" : humanize(arm);
  return round === "-" ? armLabel : `${armLabel} · r${round}`;
}

function compareColumns(a: string, b: string): number {
  const [armA, roundA] = a.split("|");
  const [armB, roundB] = b.split("|");
  const ia = ARM_ORDER.indexOf(armA);
  const ib = ARM_ORDER.indexOf(armB);
  if (ia !== ib) return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
  return (roundA === "-" ? -1 : Number(roundA)) - (roundB === "-" ? -1 : Number(roundB));
}

export function Heatmap({ cells }: { cells: CellRate[] }) {
  const usable = cells.filter((c) => c.miss_rate.n > 0);
  if (!usable.length) return <p className="muted">No lure-type or arm metadata in this run, so there is no heat map.</p>;
  const rows = Array.from(new Set(usable.map((c) => String(c.key.lure_type ?? "unlabeled")))).sort();
  const columns = Array.from(new Set(usable.map(columnKey))).sort(compareColumns);
  const lookup = new Map(usable.map((c) => [`${String(c.key.lure_type ?? "unlabeled")}::${columnKey(c)}`, c]));
  const maxValue = Math.max(...usable.map((c) => c.miss_rate.value ?? 0));
  const domain = Math.max(0.1, Math.ceil(maxValue * 10) / 10);

  return (
    <div className="stack">
      <div className="table-wrap">
        <table className="heatmap">
          <thead>
            <tr>
              <th />
              {columns.map((c) => (
                <th key={c} scope="col">
                  {columnLabel(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row}>
                <th scope="row" className="row-head">
                  {humanize(row)}
                </th>
                {columns.map((col) => {
                  const cell = lookup.get(`${row}::${col}`);
                  if (!cell || cell.miss_rate.value === null) {
                    return (
                      <td key={col} style={{ background: "var(--surface-2)", color: "var(--faint)" }}>
                        —
                      </td>
                    );
                  }
                  const style = scaleColor(cell.miss_rate.value / domain);
                  return (
                    <td key={col} style={style} title={`${humanize(row)} · ${columnLabel(col)}: ${proportionDetail(cell.miss_rate)}`}>
                      {pct(cell.miss_rate.value, 0)}
                      <span className="n">n={cell.miss_rate.n}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row small muted" aria-label="Color scale">
        <span>Miss rate 0%</span>
        <span
          style={{
            display: "inline-block",
            width: 180,
            height: 10,
            borderRadius: 4,
            background: `linear-gradient(to right, ${[0, 0.25, 0.5, 0.75, 1].map((t) => scaleColor(t).background).join(", ")})`,
          }}
        />
        <span>{pct(domain, 0)}</span>
        <span className="faint">· lower is better · numbers are exact, color is a guide</span>
      </div>
    </div>
  );
}
