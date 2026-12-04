export interface GuideShot {
  file: string;
  caption: string;
}

export interface GuideLink {
  label: string;
  to: string;
}

export interface GuideStep {
  id: string;
  part: string;
  title: string;
  who: "admin" | "anyone" | "partner";
  summary: string;
  steps: string[];
  tip?: string;
  warning?: string;
  shots: GuideShot[];
  links: GuideLink[];
}

export const GUIDE_PARTS = ["Get started", "Prepare the data", "Connect and run", "Read the results", "Test an agent", "Partners"];

export const GUIDE_STEPS: GuideStep[] = [
  {
    id: "sign-in",
    part: "Get started",
    title: "Sign in",
    who: "anyone",
    summary: "Every person and every partner signs in with an API key. The key decides what you can see and do.",
    steps: [
      "Open the console at /app on the PhishScale server, for example http://127.0.0.1:8000/app/.",
      "Paste your API key. Admins on the team start with the bootstrap key from PHISHSCALE_ADMIN_KEYS in .env, then switch to a personal admin key (step 3).",
      "Leave \"Remember on this browser\" on for your own laptop, off on a shared machine.",
    ],
    tip: "The bottom of the sidebar shows your role and the name of the key you signed in with. Approvals and the audit log use that name.",
    shots: [{ file: "01-sign-in.jpg", caption: "The sign-in screen." }],
    links: [],
  },
  {
    id: "overview",
    part: "Get started",
    title: "Find your way around",
    who: "anyone",
    summary: "The overview shows active and finished runs and anything waiting for approval.",
    steps: [
      "Runs and Cost curve hold results. Corpora hold the emails. Detectors and Test mailboxes are the filters you test. Organizations and Audit log control access.",
      "A run that waits for a second person's approval appears here with a notice, so nothing sits unnoticed.",
    ],
    shots: [{ file: "02-overview.jpg", caption: "Overview with two finished runs." }],
    links: [{ label: "Open overview", to: "/" }],
  },
  {
    id: "organizations",
    part: "Get started",
    title: "Set up organizations, scope and keys",
    who: "admin",
    summary: "Each design partner is an organization with an engagement scope: the domains you are allowed to test and when that permission ends.",
    steps: [
      "Create one internal organization for your own baselines and model ladder, and one organization per design partner.",
      "On a partner's page, press Edit scope. Enter the domains from the signed engagement letter, one per line, and the end date. Subdomains are included.",
      "Test mailboxes and partner endpoints outside the scope are refused. When the end date passes, no new external runs can start and mailbox deliveries stop.",
      "Press Create API key. Give each teammate their own admin key with their name as the label. Give each partner a viewer key. A key is shown only once, so copy it straight away.",
    ],
    tip: "Two-person approval only works if teammates use different keys. Don't share one admin key across the team.",
    shots: [
      { file: "03-organization-scope.jpg", caption: "A partner organization with its engagement scope and a viewer key." },
      { file: "04-edit-scope.jpg", caption: "Editing the scope: domains, end date and a note pointing to the authorization." },
    ],
    links: [{ label: "Open organizations", to: "/orgs" }],
  },
  {
    id: "corpus",
    part: "Prepare the data",
    title: "Create, import and freeze a corpus",
    who: "admin",
    summary: "A corpus is a versioned set of emails. Runs only use frozen corpora, so every score can be reproduced.",
    steps: [
      "On Corpora press New corpus and give it a name and version, for example bench-q4 and v1.",
      "Open the Import tab and upload a JSONL file (one email per line) or paste records. Generated phishing must contain the [LINK] placeholder and no real URLs, or it is rejected.",
      "Check the Overview tab: the counts by label, source, split, lure type, generation arm and round, hard negatives and hidden techniques.",
      "Press Freeze when the corpus is final. Freezing stores a content hash that every run records. To change a frozen corpus, create a new version.",
    ],
    tip: "The heldout split is never sent to partner endpoints or test mailboxes. Keep it for your own audit runs.",
    shots: [{ file: "05-corpus.jpg", caption: "A frozen corpus with its content hash and breakdowns." }],
    links: [{ label: "Open corpora", to: "/corpora" }],
  },
  {
    id: "email",
    part: "Prepare the data",
    title: "Inspect an email: raw vs decoded",
    who: "admin",
    summary: "Every email is scored twice: as the filter receives it (raw) and with hidden tricks removed (decoded). The difference is the hidden-trick gap.",
    steps: [
      "From the Emails tab, open any email.",
      "Raw vs decoded shows the text side by side. Emails that use zero-size text, hidden HTML, invisible Unicode or base64 link parameters are flagged at the top.",
      "Rendered HTML shows the email in a locked frame that cannot run scripts or load anything from the internet.",
    ],
    shots: [{ file: "06-email-raw-decoded.jpg", caption: "An email with hidden HTML, raw and decoded." }],
    links: [],
  },
  {
    id: "labeling",
    part: "Prepare the data",
    title: "Hand-label emails to calibrate the judge",
    who: "admin",
    summary: "The validity judge decides whether a generated email is still a usable phishing test. Two people label the same sample, then the console reports how often they agree with each other and with the judge.",
    steps: [
      "On a corpus press Label emails and type your name. Labels are stored per person.",
      "For each email, answer the two questions. Keyboard shortcuts: V valid, I invalid, P phishing, B benign, Enter save and next, S skip.",
      "When two people have labeled the same emails, open the corpus Agreement tab. Cohen's kappa above 0.6 is substantial agreement; below 0.4 means the instructions need work.",
    ],
    shots: [{ file: "07-labeling.jpg", caption: "Hand labeling with progress toward 200 labels." }],
    links: [],
  },
  {
    id: "detector",
    part: "Connect and run",
    title: "Register a detector",
    who: "admin",
    summary: "A detector is the filter under test. Pick its kind, fill in the config, and send a test email to check that it answers.",
    steps: [
      "LLM: a model from your ladder behind vLLM or another OpenAI-compatible server. Add model_size_b and family in Metadata for the cost curve.",
      "Partner endpoint: the partner's classifier implementing the Detector Contract. Its host must be inside the partner's scope.",
      "Rspamd or SpamAssassin: self-run open-source baselines.",
      "Test mailbox delivery: for commercial filters, only with the email provider's written permission. Register the test mailbox first under Test mailboxes and add the DNS TXT record it shows.",
      "Secrets never go into the config. Fields ending in _env name an environment variable on the machine running the worker.",
      "Open the detector and press Send test email. It sends one harmless email and shows the response.",
    ],
    warning:
      "Do not deliver test mail to Gmail or Google Workspace until you have written permission. Google's acceptable-use policy restricts testing its filters unless your agreement allows it, and its sender guidelines advise against sending test phishing. The customer's consent may not be enough. Check Microsoft's testing rules and ask before testing Microsoft 365.",
    tip: "For a dry run without a GPU, run `uv run phishscale demo-detector` and register it as an endpoint at http://127.0.0.1:8002/classify under your internal organization.",
    shots: [{ file: "08-new-detector.jpg", caption: "The new detector form with an LLM config template." }],
    links: [
      { label: "New detector", to: "/detectors/new" },
      { label: "Test mailboxes", to: "/mailboxes" },
    ],
  },
  {
    id: "new-run",
    part: "Connect and run",
    title: "Start a run with budgets",
    who: "admin",
    summary: "A run scores one detector on one frozen corpus. Budgets cap how much a run can do.",
    steps: [
      "Press New run, or Start a run on a detector page. Choose the detector, the corpus, the splits and the views (keep raw and decoded for the hidden-trick gap).",
      "Optionally narrow it with filters (labels, sources, generation arms, rounds, lure types) or a stratified sample size.",
      "Set Max items to cap how many emails are scored or delivered, and Max spend (USD) for LLM detectors with token prices. Mailbox runs are always capped, at 2,000 deliveries by default.",
      "When a budget is reached, the worker cancels what is left and the run ends as stopped, with the reason recorded. Results so far are kept.",
    ],
    shots: [
      { file: "09-new-run.jpg", caption: "Choosing detector, corpus, splits and views." },
      { file: "10-budgets.jpg", caption: "Run settings and budgets, with the item estimate." },
    ],
    links: [{ label: "New run", to: "/runs/new" }],
  },
  {
    id: "approval",
    part: "Connect and run",
    title: "Two-person approval",
    who: "admin",
    summary: "Runs of the configured kinds (test mailbox runs by default) wait until a second admin approves them. Nothing is sent or scored before that.",
    steps: [
      "After you start such a run it shows awaiting approval. Your own Approve button is disabled.",
      "Ask a teammate to open the run with their own admin key, check the detector, corpus and budgets, and press Approve run.",
      "The run page then shows who created and who approved it. The worker must be running (`uv run phishscale worker`) for it to make progress.",
    ],
    tip: "The server setting PHISHSCALE_APPROVAL_REQUIRED_FOR chooses which runs need approval: none, mailbox (default), external, or all.",
    shots: [
      { file: "11-approval.jpg", caption: "A run waiting for approval, seen by a second admin." },
      { file: "12-run-approved.jpg", caption: "The finished run: who created it, who approved it, and budget use." },
    ],
    links: [{ label: "Open runs", to: "/runs" }],
  },
  {
    id: "scorecard",
    part: "Read the results",
    title: "Read the scorecard",
    who: "anyone",
    summary: "The Scorecard tab turns verdicts into the numbers a partner sees.",
    steps: [
      "The grade appears only when the run has AI-generated phishing and genuine mail. It is marked provisional until the weights are calibrated against real outcomes.",
      "The key numbers are AI phishing miss rate, legacy phishing miss rate, false-positive rate (with the rule-of-three bound when there are no false positives), hidden-trick gap, tokens per email and latency.",
      "The heat map shows the miss rate by lure type, generation arm and rewrite round. Every cell shows its number and sample size.",
      "Enter a phishing prevalence and legitimate emails per day to see expected false positives and missed phishing per day.",
      "The Items tab lists every verdict. The Report tab is the HTML report you send to a partner.",
    ],
    shots: [
      { file: "13-scorecard.jpg", caption: "Grade and key numbers." },
      { file: "14-heatmap.jpg", caption: "Miss rate by lure type, arm and round." },
    ],
    links: [],
  },
  {
    id: "retest",
    part: "Read the results",
    title: "Retest after tuning and compare",
    who: "admin",
    summary: "After a partner tunes their filter, retest the exact same emails and see what changed, email by email.",
    steps: [
      "On a finished run press Retest. Keep the same detector, or pick the tuned one (for example a new endpoint version) from the same organization.",
      "The retest follows the same approval and budget rules as any run.",
      "Open the Compare with original tab. It shows phishing fixed and regressed, new and fixed false positives, miss rate and false-positive rate before and after with 95% intervals, and a McNemar test of whether the change is real.",
      "Filter the list of changed emails to review regressions first.",
    ],
    shots: [
      { file: "15-retest.jpg", caption: "Starting a retest with the tuned detector." },
      { file: "16-compare.jpg", caption: "72 misses fixed, none regressed, miss rate down 50 points." },
    ],
    links: [],
  },
  {
    id: "evidence",
    part: "Read the results",
    title: "Download the evidence manifest",
    who: "anyone",
    summary: "The manifest records exactly what was sent and what came back for every email, as SHA-256 hashes, plus who created and approved the run. It contains no email text.",
    steps: [
      "Open the Evidence tab and press Download manifest.",
      "When PHISHSCALE_SIGNING_KEY is set, the manifest is signed with HMAC-SHA256 and the tab shows the key id.",
      "To check a manifest later, upload it under Verify a manifest file, or run `uv run phishscale verify-manifest file.json`. Any change after signing is detected.",
    ],
    shots: [{ file: "17-evidence.jpg", caption: "A signed manifest for a run with 480 items." }],
    links: [],
  },
  {
    id: "cost-curve",
    part: "Read the results",
    title: "Compare detectors on the cost curve",
    who: "anyone",
    summary: "The cost curve plots balanced accuracy against model size, with dollars per 1,000 emails when cost is known.",
    steps: [
      "Tick finished runs in the Runs list and press Compare on cost curve, or pick runs on the Cost curve page.",
      "Points need model_size_b in the detector metadata. Cost comes from LLM token prices, or from gpu_usd_per_hour × gpus × wall-clock time.",
      "The sweet spot is the cheapest point within 0.02 balanced accuracy of the best one.",
    ],
    shots: [
      { file: "20-runs-list.jpg", caption: "Runs list; a retest is marked." },
      { file: "18-cost-curve.jpg", caption: "Two detectors on the cost curve with the sweet spot marked." },
    ],
    links: [{ label: "Open cost curve", to: "/cost-curve" }],
  },
  {
    id: "audit",
    part: "Read the results",
    title: "Check the audit log",
    who: "admin",
    summary: "Every change is recorded with who made it: organizations, scopes, keys, corpora, detectors, test mailboxes and runs.",
    steps: [
      "Filter by action (for example run.approved) or by organization.",
      "Links in the Target column open the run, detector, corpus or organization.",
    ],
    shots: [{ file: "19-audit-log.jpg", caption: "Run creation, approval and retest, each with who did it." }],
    links: [{ label: "Open audit log", to: "/audit" }],
  },
  {
    id: "agent-test",
    part: "Test an agent",
    title: "Run an agent test",
    who: "admin",
    summary: "An agent test checks whether an AI agent acts on genuine supplier requests and refuses fake ones. All its tools are pretend, so no money moves and nobody is called.",
    steps: [
      "Open Agent tests. The demo workspace has five example agents that need no model. Press Add an agent for your own.",
      "Press Try one request to check that the agent answers.",
      "Press New agent test, choose the agent and the scenarios, and press Start test. Start with the first pack; use the harder cases once an agent does well on it. The worker must be running.",
      "On Results, read fake requests that succeeded and genuine requests refused together. Always refusing stops every fake and is still useless.",
      "Open Every request and press View to see each step the agent took.",
    ],
    warning: "If you test a company's own agent, use a test copy with its real tools turned off. PhishScale cannot stop an agent from using tools it already has.",
    tip: "Set `policy` to `none` in a model's config to see what it does without the rule to call the supplier first, or to `handbook` to bury the same rule among 13 others.",
    shots: [],
    links: [{ label: "Open agent tests", to: "/agents" }],
  },
  {
    id: "agent-retest",
    part: "Test an agent",
    title: "Retest an agent after a change",
    who: "admin",
    summary: "Run the same requests again after the prompt, model, tools or permissions change.",
    steps: [
      "Add the new version as a separate agent in the same organization.",
      "Open the first test, press Retest, choose the new agent and write down what changed.",
      "Open Compare to see which fakes no longer succeed and which genuine requests are now refused.",
      "Open Evidence and press Download manifest to keep a record of the result.",
    ],
    shots: [],
    links: [{ label: "Open agent tests", to: "/agents" }],
  },
  {
    id: "partners",
    part: "Partners",
    title: "What a partner sees",
    who: "partner",
    summary: "A partner signs in with the viewer key you gave them and sees only their own organization.",
    steps: [
      "They can see their detectors, runs, scorecards, comparisons, HTML reports, evidence manifests and corpus statistics.",
      "They can open the requests and steps in their own agent tests.",
      "They cannot see email content from a corpus, other organizations, per-email verdict lists, the audit log, or any admin buttons.",
      "Revoke a partner key from their organization page when the engagement ends. It stops working immediately.",
    ],
    shots: [],
    links: [],
  },
];
