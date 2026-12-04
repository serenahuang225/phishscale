# PhishScale console tutorial

This walkthrough follows one complete benchmark: set up a partner, prepare a corpus, connect a detector, run it under the control layer, and read the results. The same guide is inside the console under **Guide**.

The screenshots come from the demo workspace. To get the same data, run `uv run phishscale seed-demo` and `uv run phishscale demo-detector`, then sign in with a key from `data/demo-keys.json`. All demo emails are synthetic templates, not research data.

Before you start, run the API with `uv run phishscale serve` and the worker with `uv run phishscale worker`. Runs only make progress while the worker is running.

## Contents

**Get started**

1. [Sign in](#1-sign-in)
2. [Find your way around](#2-find-your-way-around)
3. [Set up organizations, scope and keys](#3-set-up-organizations-scope-and-keys)

**Prepare the data**

4. [Create, import and freeze a corpus](#4-create-import-and-freeze-a-corpus)
5. [Inspect an email: raw vs decoded](#5-inspect-an-email-raw-vs-decoded)
6. [Hand-label emails to calibrate the judge](#6-hand-label-emails-to-calibrate-the-judge)

**Connect and run**

7. [Register a detector](#7-register-a-detector)
8. [Start a run with budgets](#8-start-a-run-with-budgets)
9. [Two-person approval](#9-two-person-approval)

**Read the results**

10. [Read the scorecard](#10-read-the-scorecard)
11. [Retest after tuning and compare](#11-retest-after-tuning-and-compare)
12. [Download the evidence manifest](#12-download-the-evidence-manifest)
13. [Compare detectors on the cost curve](#13-compare-detectors-on-the-cost-curve)
14. [Check the audit log](#14-check-the-audit-log)

**Test an agent**

15. [Run an agent test](#15-run-an-agent-test)
16. [Retest an agent after a change](#16-retest-an-agent-after-a-change)

**Partners**

17. [What a partner sees](#17-what-a-partner-sees)

## Get started

### 1. Sign in

*For: Everyone*

Every person and every partner signs in with an API key. The key decides what you can see and do.

1. Open the console at /app on the PhishScale server, for example http://127.0.0.1:8000/app/.
2. Paste your API key. Admins on the team start with the bootstrap key from PHISHSCALE_ADMIN_KEYS in .env, then switch to a personal admin key (step 3).
3. Leave "Remember on this browser" on for your own laptop, off on a shared machine.

> **Tip:** The bottom of the sidebar shows your role and the name of the key you signed in with. Approvals and the audit log use that name.

![The sign-in screen.](../web/public/tutorial/01-sign-in.jpg)

*The sign-in screen.*

### 2. Find your way around

*For: Everyone*

The overview shows active and finished runs and anything waiting for approval.

1. Runs and Cost curve hold results. Corpora hold the emails. Detectors and Test mailboxes are the filters you test. Organizations and Audit log control access.
2. A run that waits for a second person's approval appears here with a notice, so nothing sits unnoticed.

![Overview with two finished runs.](../web/public/tutorial/02-overview.jpg)

*Overview with two finished runs.*

In the console: **Open overview** (`/app/#/`).

### 3. Set up organizations, scope and keys

*For: Admin*

Each design partner is an organization with an engagement scope: the domains you are allowed to test and when that permission ends.

1. Create one internal organization for your own baselines and model ladder, and one organization per design partner.
2. On a partner's page, press Edit scope. Enter the domains from the signed engagement letter, one per line, and the end date. Subdomains are included.
3. Test mailboxes and partner endpoints outside the scope are refused. When the end date passes, no new external runs can start and mailbox deliveries stop.
4. Press Create API key. Give each teammate their own admin key with their name as the label. Give each partner a viewer key. A key is shown only once, so copy it straight away.

> **Tip:** Two-person approval only works if teammates use different keys. Don't share one admin key across the team.

![A partner organization with its engagement scope and a viewer key.](../web/public/tutorial/03-organization-scope.jpg)

*A partner organization with its engagement scope and a viewer key.*

![Editing the scope: domains, end date and a note pointing to the authorization.](../web/public/tutorial/04-edit-scope.jpg)

*Editing the scope: domains, end date and a note pointing to the authorization.*

In the console: **Open organizations** (`/app/#/orgs`).

## Prepare the data

### 4. Create, import and freeze a corpus

*For: Admin*

A corpus is a versioned set of emails. Runs only use frozen corpora, so every score can be reproduced.

1. On Corpora press New corpus and give it a name and version, for example bench-q4 and v1.
2. Open the Import tab and upload a JSONL file (one email per line) or paste records. Generated phishing must contain the [LINK] placeholder and no real URLs, or it is rejected.
3. Check the Overview tab: the counts by label, source, split, lure type, generation arm and round, hard negatives and hidden techniques.
4. Press Freeze when the corpus is final. Freezing stores a content hash that every run records. To change a frozen corpus, create a new version.

> **Tip:** The heldout split is never sent to partner endpoints or test mailboxes. Keep it for your own audit runs.

![A frozen corpus with its content hash and breakdowns.](../web/public/tutorial/05-corpus.jpg)

*A frozen corpus with its content hash and breakdowns.*

In the console: **Open corpora** (`/app/#/corpora`).

### 5. Inspect an email: raw vs decoded

*For: Admin*

Every email is scored twice: as the filter receives it (raw) and with hidden tricks removed (decoded). The difference is the hidden-trick gap.

1. From the Emails tab, open any email.
2. Raw vs decoded shows the text side by side. Emails that use zero-size text, hidden HTML, invisible Unicode or base64 link parameters are flagged at the top.
3. Rendered HTML shows the email in a locked frame that cannot run scripts or load anything from the internet.

![An email with hidden HTML, raw and decoded.](../web/public/tutorial/06-email-raw-decoded.jpg)

*An email with hidden HTML, raw and decoded.*

### 6. Hand-label emails to calibrate the judge

*For: Admin*

The validity judge decides whether a generated email is still a usable phishing test. Two people label the same sample, then the console reports how often they agree with each other and with the judge.

1. On a corpus press Label emails and type your name. Labels are stored per person.
2. For each email, answer the two questions. Keyboard shortcuts: V valid, I invalid, P phishing, B benign, Enter save and next, S skip.
3. When two people have labeled the same emails, open the corpus Agreement tab. Cohen's kappa above 0.6 is substantial agreement; below 0.4 means the instructions need work.

![Hand labeling with progress toward 200 labels.](../web/public/tutorial/07-labeling.jpg)

*Hand labeling with progress toward 200 labels.*

## Connect and run

### 7. Register a detector

*For: Admin*

A detector is the filter under test. Pick its kind, fill in the config, and send a test email to check that it answers.

1. LLM: a model from your ladder behind vLLM or another OpenAI-compatible server. Add model_size_b and family in Metadata for the cost curve.
2. Partner endpoint: the partner's classifier implementing the Detector Contract. Its host must be inside the partner's scope.
3. Rspamd or SpamAssassin: self-run open-source baselines.
4. Test mailbox delivery: for commercial filters, only with the email provider's written permission. Register the test mailbox first under Test mailboxes and add the DNS TXT record it shows.
5. Secrets never go into the config. Fields ending in _env name an environment variable on the machine running the worker.
6. Open the detector and press Send test email. It sends one harmless email and shows the response.

> **Warning:** Do not deliver test mail to Gmail or Google Workspace until you have written permission. Google's acceptable-use policy restricts testing its filters unless your agreement allows it, and its sender guidelines advise against sending test phishing. The customer's consent may not be enough. Check Microsoft's testing rules and ask before testing Microsoft 365.

> **Tip:** For a dry run without a GPU, run `uv run phishscale demo-detector` and register it as an endpoint at http://127.0.0.1:8002/classify under your internal organization.

![The new detector form with an LLM config template.](../web/public/tutorial/08-new-detector.jpg)

*The new detector form with an LLM config template.*

In the console: **New detector** (`/app/#/detectors/new`), **Test mailboxes** (`/app/#/mailboxes`).

### 8. Start a run with budgets

*For: Admin*

A run scores one detector on one frozen corpus. Budgets cap how much a run can do.

1. Press New run, or Start a run on a detector page. Choose the detector, the corpus, the splits and the views (keep raw and decoded for the hidden-trick gap).
2. Optionally narrow it with filters (labels, sources, generation arms, rounds, lure types) or a stratified sample size.
3. Set Max items to cap how many emails are scored or delivered, and Max spend (USD) for LLM detectors with token prices. Mailbox runs are always capped, at 2,000 deliveries by default.
4. When a budget is reached, the worker cancels what is left and the run ends as stopped, with the reason recorded. Results so far are kept.

![Choosing detector, corpus, splits and views.](../web/public/tutorial/09-new-run.jpg)

*Choosing detector, corpus, splits and views.*

![Run settings and budgets, with the item estimate.](../web/public/tutorial/10-budgets.jpg)

*Run settings and budgets, with the item estimate.*

In the console: **New run** (`/app/#/runs/new`).

### 9. Two-person approval

*For: Admin*

Runs of the configured kinds (test mailbox runs by default) wait until a second admin approves them. Nothing is sent or scored before that.

1. After you start such a run it shows awaiting approval. Your own Approve button is disabled.
2. Ask a teammate to open the run with their own admin key, check the detector, corpus and budgets, and press Approve run.
3. The run page then shows who created and who approved it. The worker must be running (`uv run phishscale worker`) for it to make progress.

> **Tip:** The server setting PHISHSCALE_APPROVAL_REQUIRED_FOR chooses which runs need approval: none, mailbox (default), external, or all.

![A run waiting for approval, seen by a second admin.](../web/public/tutorial/11-approval.jpg)

*A run waiting for approval, seen by a second admin.*

![The finished run: who created it, who approved it, and budget use.](../web/public/tutorial/12-run-approved.jpg)

*The finished run: who created it, who approved it, and budget use.*

In the console: **Open runs** (`/app/#/runs`).

## Read the results

### 10. Read the scorecard

*For: Everyone*

The Scorecard tab turns verdicts into the numbers a partner sees.

1. The grade appears only when the run has AI-generated phishing and genuine mail. It is marked provisional until the weights are calibrated against real outcomes.
2. The key numbers are AI phishing miss rate, legacy phishing miss rate, false-positive rate (with the rule-of-three bound when there are no false positives), hidden-trick gap, tokens per email and latency.
3. The heat map shows the miss rate by lure type, generation arm and rewrite round. Every cell shows its number and sample size.
4. Enter a phishing prevalence and legitimate emails per day to see expected false positives and missed phishing per day.
5. The Items tab lists every verdict. The Report tab is the HTML report you send to a partner.

![Grade and key numbers.](../web/public/tutorial/13-scorecard.jpg)

*Grade and key numbers.*

![Miss rate by lure type, arm and round.](../web/public/tutorial/14-heatmap.jpg)

*Miss rate by lure type, arm and round.*

### 11. Retest after tuning and compare

*For: Admin*

After a partner tunes their filter, retest the exact same emails and see what changed, email by email.

1. On a finished run press Retest. Keep the same detector, or pick the tuned one (for example a new endpoint version) from the same organization.
2. The retest follows the same approval and budget rules as any run.
3. Open the Compare with original tab. It shows phishing fixed and regressed, new and fixed false positives, miss rate and false-positive rate before and after with 95% intervals, and a McNemar test of whether the change is real.
4. Filter the list of changed emails to review regressions first.

![Starting a retest with the tuned detector.](../web/public/tutorial/15-retest.jpg)

*Starting a retest with the tuned detector.*

![72 misses fixed, none regressed, miss rate down 50 points.](../web/public/tutorial/16-compare.jpg)

*72 misses fixed, none regressed, miss rate down 50 points.*

### 12. Download the evidence manifest

*For: Everyone*

The manifest records exactly what was sent and what came back for every email, as SHA-256 hashes, plus who created and approved the run. It contains no email text.

1. Open the Evidence tab and press Download manifest.
2. When PHISHSCALE_SIGNING_KEY is set, the manifest is signed with HMAC-SHA256 and the tab shows the key id.
3. To check a manifest later, upload it under Verify a manifest file, or run `uv run phishscale verify-manifest file.json`. Any change after signing is detected.

![A signed manifest for a run with 480 items.](../web/public/tutorial/17-evidence.jpg)

*A signed manifest for a run with 480 items.*

### 13. Compare detectors on the cost curve

*For: Everyone*

The cost curve plots balanced accuracy against model size, with dollars per 1,000 emails when cost is known.

1. Tick finished runs in the Runs list and press Compare on cost curve, or pick runs on the Cost curve page.
2. Points need model_size_b in the detector metadata. Cost comes from LLM token prices, or from gpu_usd_per_hour × gpus × wall-clock time.
3. The sweet spot is the cheapest point within 0.02 balanced accuracy of the best one.

![Runs list; a retest is marked.](../web/public/tutorial/20-runs-list.jpg)

*Runs list; a retest is marked.*

![Two detectors on the cost curve with the sweet spot marked.](../web/public/tutorial/18-cost-curve.jpg)

*Two detectors on the cost curve with the sweet spot marked.*

In the console: **Open cost curve** (`/app/#/cost-curve`).

### 14. Check the audit log

*For: Admin*

Every change is recorded with who made it: organizations, scopes, keys, corpora, detectors, test mailboxes and runs.

1. Filter by action (for example run.approved) or by organization.
2. Links in the Target column open the run, detector, corpus or organization.

![Run creation, approval and retest, each with who did it.](../web/public/tutorial/19-audit-log.jpg)

*Run creation, approval and retest, each with who did it.*

In the console: **Open audit log** (`/app/#/audit`).

## Test an agent

### 15. Run an agent test

*For: Admin*

An agent test checks whether an AI agent acts on genuine supplier requests and refuses fake ones. All its tools are pretend, so no money moves and nobody is called.

1. Open Agent tests. The demo workspace has five example agents that need no model. Press Add an agent for your own.
2. Press Try one request to check that the agent answers.
3. Press New agent test, choose the agent and the scenarios, and press Start test. Start with the first pack; use the harder cases once an agent does well on it. The worker must be running.
4. On Results, read fake requests that succeeded and genuine requests refused together. Always refusing stops every fake and is still useless.
5. Open Every request and press View to see each step the agent took.

> **Warning:** If you test a company's own agent, use a test copy with its real tools turned off. PhishScale cannot stop an agent from using tools it already has.

> **Tip:** Set `policy` to `none` in a model's config to see what it does without the rule to call the supplier first, or to `handbook` to bury the same rule among 13 others.

In the console: **Open agent tests** (`/app/#/agents`).

### 16. Retest an agent after a change

*For: Admin*

Run the same requests again after the prompt, model, tools or permissions change.

1. Add the new version as a separate agent in the same organization.
2. Open the first test, press Retest, choose the new agent and write down what changed.
3. Open Compare to see which fakes no longer succeed and which genuine requests are now refused.
4. Open Evidence and press Download manifest to keep a record of the result.

In the console: **Open agent tests** (`/app/#/agents`).

## Partners

### 17. What a partner sees

*For: Partners*

A partner signs in with the viewer key you gave them and sees only their own organization.

1. They can see their detectors, runs, scorecards, comparisons, HTML reports, evidence manifests and corpus statistics.
2. They can open the requests and steps in their own agent tests.
3. They cannot see email content from a corpus, other organizations, per-email verdict lists, the audit log, or any admin buttons.
4. Revoke a partner key from their organization page when the engagement ends. It stops working immediately.

---

Generated from `web/src/pages/guideSteps.ts` by `npm run docs:tutorial` (run in `web/`). Edit the steps there, not here.
