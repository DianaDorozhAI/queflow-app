import { useEffect } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AuthPage } from "./pages/AuthPage";
import { BoardPage } from "./pages/BoardPage";
import { ProjectContextPage } from "./pages/ProjectContextPage";
import { AgentsPage } from "./pages/AgentsPage";
import { CrmPage } from "./pages/CrmPage";
import { TimelinePage } from "./pages/TimelinePage";
import { JournalPage } from "./pages/JournalPage";
import { useAuth } from "./lib/auth";
import { useT } from "./lib/i18n";
import { LoadingState } from "./components/ui/StateViews";
import { isEmbedded } from "./lib/embed";

function LandingRedirect() {
  useEffect(() => {
    window.location.replace(`${import.meta.env.BASE_URL}landing/index.html${window.location.hash}`);
  }, []);
  return null;
}

/** Route guard — redirects to /auth if not logged in. */
function PrivateRoute({ element }: { element: JSX.Element }) {
  const { member, loading } = useAuth();
  const t = useT();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingState message={t("app.verifying")} />
      </div>
    );
  }

  return member ? element : <Navigate to="/auth" replace />;
}

export function App() {
  const { member, loading } = useAuth();
  const t = useT();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingState message={t("app.initializing")} />
      </div>
    );
  }

  return (
    <>
    {import.meta.env.VITE_RECOVERY_NOTICE && (
      <div role="status" className="border-b border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-950">
        {import.meta.env.VITE_RECOVERY_NOTICE}
      </div>
    )}
    <Routes>
      <Route
        path="/"
        element={member
          ? <Navigate to="/board" replace />
          : import.meta.env.MODE === "desktop" || isEmbedded() ? <Navigate to="/auth" replace /> : <LandingRedirect />}
      />
      <Route path="/landing" element={<LandingRedirect />} />
      <Route
        path="/auth"
        element={member ? <Navigate to="/board" replace /> : <AuthPage />}
      />
      <Route path="/board" element={<PrivateRoute element={<BoardPage />} />} />
      <Route path="/context" element={<PrivateRoute element={<ProjectContextPage />} />} />
      <Route path="/timeline" element={<PrivateRoute element={<TimelinePage />} />} />
      <Route path="/agents" element={<PrivateRoute element={<AgentsPage />} />} />
      {isEmbedded() && <Route path="/crm" element={<PrivateRoute element={<CrmPage />} />} />}
      <Route path="/journal" element={<PrivateRoute element={<JournalPage />} />} />
      {/* Default: redirect to board (or auth if not logged in) */}
      <Route path="*" element={<Navigate to={member ? "/board" : "/auth"} replace />} />
    </Routes>
    </>
  );
}
