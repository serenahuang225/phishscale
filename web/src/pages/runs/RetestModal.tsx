import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { Run } from "../../api/types";
import { Button, ErrorBox, Field, Modal } from "../../components/ui";
import { useToast } from "../../components/toast";
import { useLookups } from "../../lookups";
import { parseNumber, runTitle } from "./shared";

export function RetestModal({ run, open, onClose }: { run: Run; open: boolean; onClose: () => void }) {
  const lookups = useLookups();
  const navigate = useNavigate();
  const toast = useToast();
  const [detectorId, setDetectorId] = useState(run.detector_id);
  const [label, setLabel] = useState("");
  const [budgetItems, setBudgetItems] = useState("");
  const [budgetUsd, setBudgetUsd] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const options = lookups.detectors.filter((d) => d.org_id === run.org_id && (!d.archived || d.id === run.detector_id));
  const chosen = lookups.detector(detectorId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await api.runs.retest(run.id, {
        detector_id: detectorId,
        label: label.trim() || null,
        budget_items: parseNumber(budgetItems),
        budget_usd: parseNumber(budgetUsd),
      });
      toast.success(created.status === "awaiting_approval" ? "Retest created and waiting for approval." : "Retest queued.");
      onClose();
      navigate(`/runs/${created.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      title="Retest these emails"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" form="retest-form" loading={busy}>
            Start retest
          </Button>
        </>
      }
    >
      <form id="retest-form" className="stack" onSubmit={submit}>
        <p className="small muted">
          Re-runs the exact same emails and views as “{runTitle(run)}”, for example after the partner tunes their filter. The new run is linked to
          this one so you can compare them email by email.
        </p>
        <Field label="Detector" hint="Same organization only. Pick a new detector if the partner gave you a tuned endpoint or config.">
          {(id) => (
            <select id={id} className="select" value={detectorId} onChange={(e) => setDetectorId(e.target.value)}>
              {options.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} ({d.kind}){d.id === run.detector_id ? " · same as before" : ""}
                  {d.archived ? " · archived" : ""}
                </option>
              ))}
            </select>
          )}
        </Field>
        {chosen?.archived ? <div className="notice warning">This detector is archived, so the retest will be refused. Choose an active one.</div> : null}
        <Field label="Label" hint={`Defaults to “Retest of ${runTitle(run)}”.`}>
          {(id) => <input id={id} className="input" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} />}
        </Field>
        <div className="form-grid">
          <Field label="Max items" hint={run.budget_items ? `Defaults to ${run.budget_items.toLocaleString()}.` : "Defaults to no limit."}>
            {(id) => <input id={id} className="input" type="number" min={1} value={budgetItems} onChange={(e) => setBudgetItems(e.target.value)} />}
          </Field>
          <Field label="Max spend (USD)" hint={run.budget_usd ? `Defaults to $${run.budget_usd}.` : "Defaults to no limit."}>
            {(id) => <input id={id} className="input" type="number" min={0.01} step={0.01} value={budgetUsd} onChange={(e) => setBudgetUsd(e.target.value)} />}
          </Field>
        </div>
        <ErrorBox error={error} />
      </form>
    </Modal>
  );
}
