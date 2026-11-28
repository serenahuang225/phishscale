import { api } from "../../api/endpoints";
import { saveBlob } from "../../api/client";
import type { Run } from "../../api/types";
import { Button, Card, EmptyState, ErrorBox, Loading } from "../../components/ui";
import { shortId } from "../../format";
import { useAsync } from "../../hooks";

export function ReportTab({ run }: { run: Run }) {
  const hasResults = (run.progress?.by_status.done ?? 0) + (run.progress?.by_status.error ?? 0) > 0;
  const report = useAsync(() => api.runs.reportHtml(run.id), [run.id], { enabled: hasResults });

  if (!hasResults) return <EmptyState title="No report yet" body="The report is generated once the worker has scored some emails." />;

  return (
    <Card
      title="Scorecard report"
      hint="The same self-contained HTML you send to a partner."
      actions={
        <>
          <Button onClick={() => void report.reload()} loading={report.loading && !!report.data}>
            Regenerate
          </Button>
          <Button
            variant="primary"
            disabled={!report.data}
            onClick={() => report.data && saveBlob(new Blob([report.data], { type: "text/html" }), `phishscale-report-${shortId(run.id)}.html`)}
          >
            Download HTML
          </Button>
        </>
      }
    >
      {report.error ? (
        <ErrorBox error={report.error} onRetry={report.reload} />
      ) : !report.data ? (
        <Loading label="Rendering report…" />
      ) : (
        <iframe title="Scorecard report" sandbox="" srcDoc={report.data} className="email-frame" style={{ height: 1400 }} />
      )}
    </Card>
  );
}
