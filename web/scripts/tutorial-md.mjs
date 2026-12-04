import { build } from "esbuild";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(here, "../src/pages/guideSteps.ts");
const target = resolve(here, "../../docs/TUTORIAL.md");
const work = mkdtempSync(join(tmpdir(), "phishscale-guide-"));
const bundle = join(work, "guideSteps.mjs");

await build({ entryPoints: [source], outfile: bundle, format: "esm", platform: "node", bundle: true, logLevel: "silent" });
const { GUIDE_PARTS, GUIDE_STEPS } = await import(pathToFileURL(bundle).href);
rmSync(work, { recursive: true, force: true });

const who = { admin: "Admin", anyone: "Everyone", partner: "Partners" };
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const lines = [];

lines.push("# PhishScale console tutorial", "");
lines.push(
  "This walkthrough follows one complete benchmark: set up a partner, prepare a corpus, connect a detector, run it under the control layer, and read the results. The same guide is inside the console under **Guide**.",
  "",
);
lines.push(
  "The screenshots come from the demo workspace. To get the same data, run `uv run phishscale seed-demo` and `uv run phishscale demo-detector`, then sign in with a key from `data/demo-keys.json`. All demo emails are synthetic templates, not research data.",
  "",
);
lines.push("Before you start, run the API with `uv run phishscale serve` and the worker with `uv run phishscale worker`. Runs only make progress while the worker is running.", "");
lines.push("## Contents", "");
let n = 0;
for (const part of GUIDE_PARTS) {
  const steps = GUIDE_STEPS.filter((s) => s.part === part);
  if (!steps.length) continue;
  lines.push(`**${part}**`, "");
  for (const step of steps) {
    n += 1;
    lines.push(`${n}. [${step.title}](#${slug(`${n}-${step.title}`)})`);
  }
  lines.push("");
}

n = 0;
for (const part of GUIDE_PARTS) {
  const steps = GUIDE_STEPS.filter((s) => s.part === part);
  if (!steps.length) continue;
  lines.push(`## ${part}`, "");
  for (const step of steps) {
    n += 1;
    lines.push(`### ${n}. ${step.title}`, "");
    lines.push(`*For: ${who[step.who]}*`, "");
    lines.push(step.summary, "");
    step.steps.forEach((s, i) => lines.push(`${i + 1}. ${s}`));
    lines.push("");
    if (step.warning) lines.push(`> **Warning:** ${step.warning}`, "");
    if (step.tip) lines.push(`> **Tip:** ${step.tip}`, "");
    for (const shot of step.shots) {
      lines.push(`![${shot.caption}](../web/public/tutorial/${shot.file})`, "");
      lines.push(`*${shot.caption}*`, "");
    }
    if (step.links.length) {
      lines.push(`In the console: ${step.links.map((l) => `**${l.label}** (\`/app/#${l.to}\`)`).join(", ")}.`, "");
    }
  }
}

lines.push("---", "", "Generated from `web/src/pages/guideSteps.ts` by `npm run docs:tutorial` (run in `web/`). Edit the steps there, not here.", "");
writeFileSync(target, lines.join("\n"));
console.log(`wrote ${target} (${GUIDE_STEPS.length} steps)`);
