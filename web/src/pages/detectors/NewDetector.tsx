import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import { DETECTOR_KINDS, type DetectorKind } from "../../api/types";
import { useAuth } from "../../auth";
import { useToast } from "../../components/toast";
import { Button, Card, ErrorBox, Field, JsonEditor, PageHeader, parseJsonObject } from "../../components/ui";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { CONFIG_TEMPLATES, CONTRACT_EXAMPLE, KIND_INFO, META_TEMPLATES, pretty } from "./templates";
import { TestingPermissionNotice } from "./TestingPermissionNotice";

export function NewDetector() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const navigate = useNavigate();
  const toast = useToast();
  const [orgId, setOrgId] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<DetectorKind>("llm");
  const [config, setConfig] = useState(pretty(CONFIG_TEMPLATES.llm));
  const [meta, setMeta] = useState(pretty(META_TEMPLATES.llm));
  const [targetId, setTargetId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const targets = useAsync(() => api.mailboxTargets.list(orgId || undefined), [orgId], { enabled: kind === "mailbox" });

  useEffect(() => {
    if (!orgId && lookups.orgs.length) setOrgId(lookups.orgs[0].id);
  }, [lookups.orgs, orgId]);

  function chooseKind(next: DetectorKind) {
    setKind(next);
    setConfig(pretty(CONFIG_TEMPLATES[next]));
    setMeta(pretty(META_TEMPLATES[next]));
  }

  const parsedConfig = parseJsonObject(config);
  const parsedMeta = parseJsonObject(meta);
  const canSubmit = !!orgId && !!name.trim() && !parsedConfig.error && !parsedMeta.error && (kind !== "mailbox" || !!targetId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.detectors.create({
        org_id: orgId,
        name: name.trim(),
        kind,
        config: parsedConfig.value ?? {},
        mailbox_target_id: kind === "mailbox" ? targetId : null,
        meta: parsedMeta.value ?? {},
      });
      await lookups.refresh();
      toast.success(`Detector ${created.name} registered`);
      navigate(`/detectors/${created.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (!isAdmin) {
    return (
      <div className="page">
        <PageHeader title="New detector" />
        <div className="notice warning">Registering detectors needs an admin key.</div>
      </div>
    );
  }

  return (
    <div className="page">
      <PageHeader title="New detector" crumbs={[{ label: "Detectors", to: "/detectors" }, { label: "New" }]} />
      {!lookups.orgs.length ? (
        <div className="notice warning">
          Create an organization first. Detectors belong to an organization. <Link to="/orgs">Go to organizations</Link>
        </div>
      ) : null}
      <form onSubmit={submit} className="stack">
        <Card title="Kind" hint={KIND_INFO[kind].summary}>
          <div className="checks">
            {DETECTOR_KINDS.map((k) => (
              <label key={k} className="check">
                <input type="radio" name="kind" checked={kind === k} onChange={() => chooseKind(k)} />
                {KIND_INFO[k].title}
              </label>
            ))}
          </div>
        </Card>
        {kind === "mailbox" ? <TestingPermissionNotice /> : null}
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
            <Field label="Name" hint="Shown in run lists and on the cost curve, e.g. qwen3-8b-nothink">
              {(id) => <input id={id} className="input" value={name} onChange={(e) => setName(e.target.value)} />}
            </Field>
            {kind === "mailbox" ? (
              <Field
                label="Test mailbox"
                className="full"
                hint={
                  <>
                    Only mailboxes with a verified domain can receive runs. <Link to="/mailboxes">Manage test mailboxes</Link>
                  </>
                }
              >
                {(id) => (
                  <select id={id} className="select" value={targetId} onChange={(e) => setTargetId(e.target.value)}>
                    <option value="">Choose a mailbox…</option>
                    {(targets.data ?? []).map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.address} {t.verified_at ? "(verified)" : "(not verified yet)"}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
            ) : null}
            <Field
              label="Config (JSON)"
              className="full"
              hint="Secrets are never stored. Fields ending in _env name an environment variable on the machine running the worker."
            >
              {(id) => <JsonEditor id={id} value={config} onChange={setConfig} rows={12} />}
            </Field>
            <Field label="Metadata (JSON)" className="full" hint="Used by the cost curve: model_size_b, family, reasoning, gpu_usd_per_hour, gpus.">
              {(id) => <JsonEditor id={id} value={meta} onChange={setMeta} rows={5} />}
            </Field>
          </div>
        </Card>
        {kind === "endpoint" ? (
          <Card title="Detector Contract" hint="What the partner's endpoint must accept and return">
            <pre className="code-block">{CONTRACT_EXAMPLE}</pre>
          </Card>
        ) : null}
        <ErrorBox error={error} />
        <div className="row">
          <Button variant="primary" type="submit" loading={busy} disabled={!canSubmit}>
            Register detector
          </Button>
          <Button onClick={() => navigate("/detectors")}>Cancel</Button>
        </div>
      </form>
    </div>
  );
}
