import { useState, type ChangeEvent } from "react";
import { saveBlob } from "../../api/client";
import { api } from "../../api/endpoints";
import type { Manifest, ManifestVerify, Run } from "../../api/types";
import { Badge, Button, Card, ErrorBox, KeyValue, Loading } from "../../components/ui";
import { useToast } from "../../components/toast";
import { date, shortId } from "../../format";
import { useAction, useAsync } from "../../hooks";

type EvidenceRun = Pick<Run, "id" | "status" | "created_by_name" | "approved_by_name" | "approved_at" | "approval_required">;

export function EvidenceTab({ run, load, hint, note }: { run: EvidenceRun; load?: () => Promise<Manifest>; hint?: string; note?: string }) {
  const toast = useToast();
  const fetchManifest = load ?? (() => api.runs.manifest(run.id));
  const manifest = useAsync(fetchManifest, [run.id, run.status]);
  const [result, setResult] = useState<(ManifestVerify & { file: string }) | null>(null);

  const download = useAction(async () => {
    const doc = manifest.data ?? (await fetchManifest());
    saveBlob(new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" }), `phishscale-manifest-${shortId(run.id)}.json`);
  });

  const verify = useAction(async (file: File) => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(await file.text());
    } catch {
      setResult({ valid: false, message: "This file is not valid JSON.", file: file.name });
      return;
    }
    const outcome = await api.verifyManifest(parsed);
    setResult({ ...outcome, file: file.name });
    if (outcome.valid) toast.success("Manifest signature is valid.");
  });

  function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) void verify.run(file);
  }

  const items = manifest.data?.manifest.items.length ?? 0;
  const signature = manifest.data?.signature ?? null;

  return (
    <div className="stack" style={{ gap: 16 }}>
      <Card
        title="Evidence manifest"
        hint={hint ?? "A record of exactly what was sent to the detector and what came back, as SHA-256 hashes. It contains no email text."}
        actions={
          <Button variant="primary" onClick={() => void download.run()} loading={download.busy} disabled={!manifest.data && !!manifest.error}>
            Download manifest
          </Button>
        }
      >
        {manifest.error ? (
          <ErrorBox error={manifest.error} onRetry={manifest.reload} />
        ) : !manifest.data ? (
          <Loading label="Building manifest…" />
        ) : (
          <div className="stack">
            {signature ? (
              <div className="notice success">
                <div className="row">
                  <Badge tone="success" dot>
                    signed
                  </Badge>
                  <span>
                    {signature.alg} with key <code>{signature.key_id}</code>
                  </span>
                </div>
              </div>
            ) : (
              <div className="notice warning">
                <strong>Unsigned.</strong> Set <code>PHISHSCALE_SIGNING_KEY</code> on the server to sign manifests, so anyone holding the key can prove a
                manifest was not edited after the run.
              </div>
            )}
            <KeyValue
              items={[
                ["Items recorded", items.toLocaleString()],
                ["Generated", date(String(manifest.data.manifest.generated_at ?? ""))],
                ["Format", <code>{String(manifest.data.manifest.format ?? "")}</code>],
                ["Created by", run.created_by_name ?? "—"],
                ["Approved by", run.approved_by_name ? `${run.approved_by_name} · ${date(run.approved_at)}` : run.approval_required ? "not yet approved" : "approval not required"],
              ]}
            />
            <p className="small muted">
              {note ??
                "Each item lists the email's content hash, the hash of the exact payload sent (after link sanitizing or decoding), when it was sent, and a hash of the detector's raw verdict."}{" "}
              Partners can keep the manifest with their report and verify it later.
            </p>
          </div>
        )}
        <ErrorBox error={download.error} />
      </Card>

      <Card title="Verify a manifest file" hint="Checks the signature against this server's signing key.">
        <div className="stack">
          <input type="file" accept="application/json,.json" aria-label="Manifest file to verify" onChange={onFile} disabled={verify.busy} />
          {verify.busy ? <Loading label="Verifying…" /> : null}
          <ErrorBox error={verify.error} />
          {result ? (
            <div className={result.valid ? "notice success" : "notice warning"}>
              <div className="row">
                <Badge tone={result.valid ? "success" : "danger"} dot>
                  {result.valid ? "valid" : "not valid"}
                </Badge>
                <span className="mono small">{result.file}</span>
              </div>
              <div className="small" style={{ marginTop: 6 }}>
                {result.message}
              </div>
            </div>
          ) : null}
        </div>
      </Card>
    </div>
  );
}
