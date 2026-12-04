import { HashRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import { Layout } from "./components/Layout";
import { ToastProvider } from "./components/toast";
import { Loading } from "./components/ui";
import { LookupProvider } from "./lookups";
import { CorporaList } from "./pages/corpora/CorporaList";
import { CorpusDetail } from "./pages/corpora/CorpusDetail";
import { EmailPage } from "./pages/corpora/EmailPage";
import { LabelPage } from "./pages/corpora/LabelPage";
import { DetectorDetail } from "./pages/detectors/DetectorDetail";
import { DetectorsList } from "./pages/detectors/DetectorsList";
import { MailboxTargets } from "./pages/detectors/MailboxTargets";
import { NewDetector } from "./pages/detectors/NewDetector";
import { AgentRunDetail } from "./pages/agents/AgentRunDetail";
import { AgentsPage } from "./pages/agents/AgentsPage";
import { NewAgent } from "./pages/agents/NewAgent";
import { AuditLog } from "./pages/AuditLog";
import { Guide } from "./pages/Guide";
import { Login } from "./pages/Login";
import { OrgDetail } from "./pages/orgs/OrgDetail";
import { OrgsList } from "./pages/orgs/OrgsList";
import { Overview } from "./pages/Overview";
import { CostCurvePage } from "./pages/runs/CostCurvePage";
import { NewRun } from "./pages/runs/NewRun";
import { RunDetail } from "./pages/runs/RunDetail";
import { RunsList } from "./pages/runs/RunsList";

function Gate() {
  const { status } = useAuth();
  if (status === "checking") return <Loading label="Checking your key…" />;
  if (status === "signed_out") return <Login />;
  return (
    <LookupProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Overview />} />
          <Route path="runs" element={<RunsList />} />
          <Route path="runs/new" element={<NewRun />} />
          <Route path="runs/:runId" element={<RunDetail />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="agents/new" element={<NewAgent />} />
          <Route path="agents/runs/:runId" element={<AgentRunDetail />} />
          <Route path="cost-curve" element={<CostCurvePage />} />
          <Route path="corpora" element={<CorporaList />} />
          <Route path="corpora/:corpusId" element={<CorpusDetail />} />
          <Route path="corpora/:corpusId/emails/:emailId" element={<EmailPage />} />
          <Route path="corpora/:corpusId/label" element={<LabelPage />} />
          <Route path="detectors" element={<DetectorsList />} />
          <Route path="detectors/new" element={<NewDetector />} />
          <Route path="detectors/:detectorId" element={<DetectorDetail />} />
          <Route path="mailboxes" element={<MailboxTargets />} />
          <Route path="orgs" element={<OrgsList />} />
          <Route path="orgs/:orgId" element={<OrgDetail />} />
          <Route path="audit" element={<AuditLog />} />
          <Route path="guide" element={<Guide />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </LookupProvider>
  );
}

export function App() {
  return (
    <HashRouter>
      <ToastProvider>
        <AuthProvider>
          <Gate />
        </AuthProvider>
      </ToastProvider>
    </HashRouter>
  );
}
