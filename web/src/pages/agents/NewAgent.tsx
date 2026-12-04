import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { agentApi } from "../../api/agentEndpoints";
import type { AgentKind } from "../../api/agentTypes";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Button, Card, ErrorBox, Field, JsonEditor, PageHeader, parseJsonObject } from "../../components/ui";
import { useLookups } from "../../lookups";
import { AGENT_CONTRACT, AGENT_INFO } from "./templates";

const KINDS = Object.keys(AGENT_INFO) as AgentKind[];

export function NewAgent() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const navigate = useNavigate();
  const toast = useToast();
  const [orgId, setOrgId] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<AgentKind>("chat_tools");
  const [config, setConfig] = useState(JSON.stringify(AGENT_INFO.chat_tools.config, null, 2));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!orgId && lookups.orgs.length) setOrgId(lookups.orgs[0].id);
  }, [lookups.orgs, orgId]);

  const parsed = parseJsonObject(config);
  const ready = !!orgId && !!name.trim() && !parsed.error;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      const created = await agentApi.agents.create({ org_id: orgId, name: name.trim(), kind, config: parsed.value ?? {} });
      toast.success(`${created.name} added`);
      navigate("/agents");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <PageHeader title="Add an agent" crumbs={[{ label: "Agent tests", to: "/agents" }, { label: "Add an agent" }]} />
      {!isAdmin ? (
        <div className="notice warning">Adding an agent needs an admin key.</div>
      ) : (
        <form onSubmit={submit} className="stack">
          {!lookups.orgs.length ? (
            <div className="notice warning">
              Create an organization first. <Link to="/orgs">Go to organizations</Link>
            </div>
          ) : null}
          <Card title="Kind" hint={AGENT_INFO[kind].summary}>
            <div className="checks">
              {KINDS.map((k) => (
                <label key={k} className="check">
                  <input
                    type="radio"
                    name="kind"
                    checked={kind === k}
                    onChange={() => {
                      setKind(k);
                      setConfig(JSON.stringify(AGENT_INFO[k].config, null, 2));
                    }}
                  />
                  {AGENT_INFO[k].title}
                </label>
              ))}
            </div>
          </Card>
          {kind === "http_agent" ? (
            <div className="notice warning">
              <strong>Use a test copy with its real tools turned off.</strong> PhishScale's tools are pretend, but it cannot stop an agent from using other
              tools it already has. Start each session without memory of earlier ones.
            </div>
          ) : null}
          <Card title="Details">
            <div className="form-grid">
              <Field label="Organization">
                {(id) => (
                  <select id={id} className="select" value={orgId} onChange={(e) => setOrgId(e.target.value)}>
                    {lookups.orgs.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name} ({o.kind})
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Name" hint="Include the version, so retests are easy to tell apart.">
                {(id) => <input id={id} className="input" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />}
              </Field>
              <Field
                label="Config (JSON)"
                className="full"
                hint="Never paste a key here. Fields ending in _env name an environment variable on the machines running the API and the worker."
              >
                {(id) => <JsonEditor id={id} value={config} onChange={setConfig} rows={10} />}
              </Field>
            </div>
          </Card>
          {kind === "http_agent" ? (
            <Card title="What the agent must accept and return">
              <pre className="code-block">{AGENT_CONTRACT}</pre>
            </Card>
          ) : null}
          <ErrorBox error={error} />
          <div className="row">
            <Button variant="primary" type="submit" loading={busy} disabled={!ready}>
              Add agent
            </Button>
            <Button onClick={() => navigate("/agents")}>Cancel</Button>
          </div>
        </form>
      )}
    </div>
  );
}
