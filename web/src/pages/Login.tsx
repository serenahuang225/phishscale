import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { Button, Card, ErrorBox, Field } from "../components/ui";

export function Login() {
  const { signIn } = useAuth();
  const [key, setKey] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(key, remember);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      <div className="login-card stack">
        <div className="brand">
          <div className="brand-mark" aria-hidden>
            P
          </div>
          <div>
            <div className="brand-name">PhishScale</div>
            <div className="brand-sub">Benchmark console</div>
          </div>
        </div>
        <Card title="Sign in with an API key" hint="Admin keys come from PHISHSCALE_ADMIN_KEYS. Partner keys are created under Organizations.">
          <form className="stack" onSubmit={submit}>
            <Field label="API key">
              {(id) => <input id={id} className="input mono" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} autoFocus />}
            </Field>
            <label className="check small">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              Remember on this browser
            </label>
            <ErrorBox error={error} />
            <Button variant="primary" type="submit" loading={busy} disabled={!key.trim()}>
              Sign in
            </Button>
          </form>
        </Card>
      </div>
    </div>
  );
}
