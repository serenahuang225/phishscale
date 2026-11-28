import type { CostCurvePoint } from "../../api/types";
import { usd } from "../../format";

const PREFERRED_TICKS = [0.6, 1.7, 4, 8, 14, 32, 70];

function logTicks(min: number, max: number): number[] {
  const preferred = PREFERRED_TICKS.filter((t) => t >= min * 0.999 && t <= max * 1.001);
  if (preferred.length >= 2) return preferred;
  const ticks: number[] = [];
  for (let e = Math.floor(Math.log10(min)); e <= Math.ceil(Math.log10(max)); e++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** e;
      if (v >= min * 0.999 && v <= max * 1.001) ticks.push(v);
    }
  }
  return ticks.length ? ticks : [min, max];
}

function sizeLabel(v: number): string {
  if (v < 0.1) return `${Number((v * 1000).toPrecision(2))}M`;
  return v < 10 ? `${Number(v.toFixed(1))}B` : `${Math.round(v)}B`;
}

export function CostCurveChart({ points, sweetSpotId }: { points: CostCurvePoint[]; sweetSpotId?: string }) {
  const sized = points.filter((p) => p.model_size_b !== null && p.model_size_b > 0).sort((a, b) => (a.model_size_b ?? 0) - (b.model_size_b ?? 0));
  if (!sized.length) return <p className="muted">None of these runs has a model size. Set meta.model_size_b on the detector to plot it.</p>;

  const width = 760;
  const height = 380;
  const pad = { left: 56, right: 64, top: 28, bottom: 56 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;

  const sizes = sized.map((p) => p.model_size_b as number);
  let xMin = Math.min(...sizes);
  let xMax = Math.max(...sizes);
  if (xMin === xMax) {
    xMin = xMin / 2;
    xMax = xMax * 2;
  } else {
    xMin = xMin / 1.3;
    xMax = xMax * 1.3;
  }
  const lx = (v: number) => pad.left + ((Math.log10(v) - Math.log10(xMin)) / (Math.log10(xMax) - Math.log10(xMin))) * innerW;

  const accValues = sized.flatMap((p) => [p.balanced_accuracy, p.balanced_accuracy_ci[0], p.balanced_accuracy_ci[1]]).filter((v): v is number => v !== null);
  const yLow = Math.min(0.5, Math.floor((Math.min(...accValues, 0.5)) * 20) / 20);
  const yHigh = 1;
  const ly = (v: number) => pad.top + innerH - ((v - yLow) / (yHigh - yLow)) * innerH;
  const yTicks: number[] = [];
  for (let v = yLow; v <= yHigh + 1e-9; v += 0.05) yTicks.push(Math.round(v * 100) / 100);

  const costs = sized.filter((p) => p.usd_per_1k_emails !== null);
  const costMax = costs.length ? Math.max(...costs.map((p) => p.usd_per_1k_emails as number)) : 0;
  const cMax = costMax > 0 ? costMax * 1.1 : 1;
  const cy = (v: number) => pad.top + innerH - (v / cMax) * innerH;
  const costTicks = costs.length ? [0, 0.25, 0.5, 0.75, 1].map((f) => f * cMax) : [];

  const accPath = sized
    .filter((p) => p.balanced_accuracy !== null)
    .map((p, i) => `${i === 0 ? "M" : "L"}${lx(p.model_size_b as number)},${ly(p.balanced_accuracy as number)}`)
    .join(" ");
  const costPath = costs.map((p, i) => `${i === 0 ? "M" : "L"}${lx(p.model_size_b as number)},${cy(p.usd_per_1k_emails as number)}`).join(" ");

  return (
    <div className="stack">
      <svg className="chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Balanced accuracy and cost by model size" style={{ width: "100%", height: "auto" }}>
        {yTicks.map((t) => (
          <g key={`y${t}`}>
            <line className="grid-line" x1={pad.left} x2={width - pad.right} y1={ly(t)} y2={ly(t)} />
            <text x={pad.left - 8} y={ly(t) + 4} textAnchor="end">
              {t.toFixed(2)}
            </text>
          </g>
        ))}
        {logTicks(xMin, xMax).map((t) => (
          <g key={`x${t}`}>
            <line className="grid-line" x1={lx(t)} x2={lx(t)} y1={pad.top} y2={pad.top + innerH} />
            <text x={lx(t)} y={pad.top + innerH + 18} textAnchor="middle">
              {sizeLabel(t)}
            </text>
          </g>
        ))}
        {costTicks.map((t) => (
          <text key={`c${t}`} x={width - pad.right + 8} y={cy(t) + 4}>
            {usd(t)}
          </text>
        ))}
        <line x1={pad.left} x2={width - pad.right} y1={pad.top + innerH} y2={pad.top + innerH} stroke="var(--line)" />
        <text x={pad.left + innerW / 2} y={height - 14} textAnchor="middle">
          Model size (billions of parameters, log scale)
        </text>
        <text transform={`translate(16 ${pad.top + innerH / 2}) rotate(-90)`} textAnchor="middle">
          Balanced accuracy
        </text>
        {costs.length ? (
          <text transform={`translate(${width - 10} ${pad.top + innerH / 2}) rotate(90)`} textAnchor="middle">
            $ per 1,000 emails
          </text>
        ) : null}

        {costPath ? <path d={costPath} fill="none" stroke="var(--warn)" strokeWidth={2} strokeDasharray="6 4" /> : null}
        {costs.map((p) => {
          const x = lx(p.model_size_b as number);
          const y = cy(p.usd_per_1k_emails as number);
          return (
            <g key={`cost-${p.run_id}`}>
              <title>{`${p.detector_name}: ${usd(p.usd_per_1k_emails)} per 1,000 emails`}</title>
              <rect x={x - 4} y={y - 4} width={8} height={8} fill="var(--warn)" />
            </g>
          );
        })}

        {accPath ? <path d={accPath} fill="none" stroke="var(--accent)" strokeWidth={2} /> : null}
        {sized.map((p) => {
          if (p.balanced_accuracy === null) return null;
          const x = lx(p.model_size_b as number);
          const y = ly(p.balanced_accuracy);
          const [lo, hi] = p.balanced_accuracy_ci;
          const sweet = p.run_id === sweetSpotId;
          return (
            <g key={`acc-${p.run_id}`}>
              <title>{`${p.detector_name} (${sizeLabel(p.model_size_b as number)}): ${p.balanced_accuracy.toFixed(3)}`}</title>
              {lo !== null && hi !== null ? (
                <g stroke="var(--accent)" strokeWidth={1.2} opacity={0.7}>
                  <line x1={x} x2={x} y1={ly(lo)} y2={ly(hi)} />
                  <line x1={x - 5} x2={x + 5} y1={ly(lo)} y2={ly(lo)} />
                  <line x1={x - 5} x2={x + 5} y1={ly(hi)} y2={ly(hi)} />
                </g>
              ) : null}
              {sweet ? <circle cx={x} cy={y} r={10} fill="none" stroke="var(--ok)" strokeWidth={2} /> : null}
              <circle cx={x} cy={y} r={5} fill="var(--accent)" stroke="var(--surface)" strokeWidth={1.5} />
              <text x={x + 8} y={y - 8} style={{ fill: "var(--ink)" }}>
                {p.balanced_accuracy.toFixed(2)} · {p.detector_name}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="row small muted">
        <span className="row">
          <svg width="28" height="10" aria-hidden>
            <line x1="0" x2="28" y1="5" y2="5" stroke="var(--accent)" strokeWidth="2" />
            <circle cx="14" cy="5" r="4" fill="var(--accent)" />
          </svg>
          Balanced accuracy (whiskers: 95% CI)
        </span>
        {costs.length ? (
          <span className="row">
            <svg width="28" height="10" aria-hidden>
              <line x1="0" x2="28" y1="5" y2="5" stroke="var(--warn)" strokeWidth="2" strokeDasharray="6 4" />
              <rect x="10" y="1" width="8" height="8" fill="var(--warn)" />
            </svg>
            $ per 1,000 emails
          </span>
        ) : null}
        {sweetSpotId ? (
          <span className="row">
            <svg width="20" height="20" aria-hidden>
              <circle cx="10" cy="10" r="8" fill="none" stroke="var(--ok)" strokeWidth="2" />
            </svg>
            Sweet spot
          </span>
        ) : null}
      </div>
    </div>
  );
}
