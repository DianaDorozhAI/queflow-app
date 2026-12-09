import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import { AuthProvider, useAuth } from "./lib/auth";
import { LanguageProvider } from "./lib/i18n";
import { App } from "./App";
import { consumeUrlToken } from "./lib/embed";
import "./index.css";

// Embed support: adopt a host-supplied token (?qf_token=) before the app reads
// it, so an iframe host (e.g. RIQ's CRM section) skips the login screen.
consumeUrlToken();

function SessionQueries() {
  const [queryClient] = React.useState(() => new QueryClient({
    defaultOptions: {
      queries: {
        retry: (failureCount, error) => {
          // Don't retry on 401 (will be redirected to login)
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          if ((error as any)?.status === 401) return false;
          return failureCount < 2;
        },
        staleTime: 30_000,
      },
    },
  }));
  return (
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  );
}

function SessionApp() {
  const { member } = useAuth();
  const sessionKey = member ? `${member.workspace_id}:${member.id}` : "anonymous";
  return <SessionQueries key={sessionKey} />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <LanguageProvider>
      <BrowserRouter basename={import.meta.env.BASE_URL}>
        <AuthProvider>
          <SessionApp />
        </AuthProvider>
      </BrowserRouter>
    </LanguageProvider>
  </React.StrictMode>,
);
