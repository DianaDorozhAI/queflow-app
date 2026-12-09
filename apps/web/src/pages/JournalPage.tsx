// Activity Journal — /journal
// A chronological, workspace-scoped feed of everything that happened across the
// product (task created / status changed / completed / fields changed /
// assigned / deleted) by humans AND agents. Newest-first vertical timeline.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { events, products, companies, sprints, ApiError } from "../lib/api";
import { qk } from "../lib/queryKeys";
import { statusLabel } from "../lib/statusLabels";
import { flattenAreas } from "../lib/areaUtils";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import { LoadingState, ErrorState, EmptyState } from "../components/ui/StateViews";
import { TaskEventRow } from "../components/TaskEventRow";
import { WorkspaceHeader } from "../components/WorkspaceHeader";

// How many events to pull for the feed. The backend caps at 50/req by default;
// this is the first (and only) page — pagination can be layered on later.
const FEED_LIMIT = 50;
const FEED_OFFSET = 0;

export function JournalPage() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const t = useT();

  const eventsQuery = useQuery({
    queryKey: qk.events(FEED_LIMIT, FEED_OFFSET),
    queryFn: () => events.list({ limit: FEED_LIMIT, offset: FEED_OFFSET }),
  });

  // Status id → localized name, so status events read «В работе» not «in_progress».
  const productsQuery = useQuery({
    queryKey: qk.products(),
    queryFn: () => products.list(),
  });
  const productId = productsQuery.data?.[0]?.id;
  const statusesQuery = useQuery({
    queryKey: productId ? qk.statuses(productId) : ["noop-statuses"],
    queryFn: () => products.statuses(productId!),
    enabled: !!productId,
  });
  const statusNames: Record<string, string> = {};
  for (const s of statusesQuery.data ?? []) statusNames[s.id] = statusLabel(s, t);

  const sprintsQuery = useQuery({
    queryKey: productId ? qk.sprints(productId) : ["noop-sprints"],
    queryFn: () => sprints.list({ product_id: productId! }),
    enabled: !!productId,
  });
  const sprintNames = Object.fromEntries((sprintsQuery.data ?? []).map((s) => [s.id, s.name]));

  // Id → name maps so area/company field changes in the feed read as names,
  // not raw UUIDs. Companies are workspace-global; areas come from the product.
  const areasQuery = useQuery({
    queryKey: productId ? qk.areas(productId) : ["noop-areas"],
    queryFn: () => products.areas(productId!),
    enabled: !!productId,
  });
  const areaNames: Record<string, string> = {};
  for (const a of flattenAreas(areasQuery.data ?? [], t)) areaNames[a.id] = a.label;

  const companiesQuery = useQuery({
    queryKey: qk.companies(),
    queryFn: () => companies.list(),
  });
  const companyNames: Record<string, string> = {};
  for (const c of companiesQuery.data ?? []) companyNames[c.id] = c.name;

  const handleTaskClick = (taskId: string) => {
    navigate(`/board?task=${encodeURIComponent(taskId)}`);
  };

  const renderBody = () => {
    if (eventsQuery.isLoading) {
      return <LoadingState message={t("journal.loading")} />;
    }

    if (eventsQuery.isError) {
      const err = eventsQuery.error;
      if (err instanceof ApiError && err.status === 401) {
        logout();
        navigate("/auth");
        return null;
      }
      return (
        <ErrorState
          message={t("journal.failed")}
          onRetry={() => eventsQuery.refetch()}
        />
      );
    }

    const feed = eventsQuery.data ?? [];

    if (feed.length === 0) {
      return <EmptyState message={t("journal.empty")} />;
    }

    return (
      <ol className="qf-journal-list">
        {feed.map((event) => (
          <TaskEventRow
            key={event.id}
            event={event}
            showTaskTitle
            onTaskClick={handleTaskClick}
            statusNames={statusNames}
            areaNames={areaNames}
            companyNames={companyNames}
            sprintNames={sprintNames}
          />
        ))}
      </ol>
    );
  };

  return (
    <div className="qf-shell flex flex-col">
      {/* Topbar */}
      <WorkspaceHeader />

      {/* Main */}
      <main className="qf-main flex-1">
        <div className="mx-auto max-w-4xl">
          <div className="qf-section-banner">
            <h1 className="qf-page-title">{t("journal.title")}</h1>
            <p className="text-sm text-gray-500">{t("journal.subtitle")}</p>
          </div>

          {renderBody()}
        </div>
      </main>
    </div>
  );
}
