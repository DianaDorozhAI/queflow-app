// Roadmap / Gantt page — route: /timeline
//
// Three readings of the same work, switched at the top:
//   • Processes — the roadmap: one row per process, its tasks nested inside;
//   • Sprint    — only what is planned into the selected sprint;
//   • Tasks     — every task on one flat timeline.
// A sprint band sits above the axis in every view, milestones are diamonds, and
// bars can be dragged and resized to plan (the write goes straight to the task).

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { WorkspaceHeader } from "../components/WorkspaceHeader";
import {
  products,
  sprints as sprintsApi,
  tasks,
  ApiError,
  type Priority,
  type Sprint,
  type Status,
  type Task,
} from "../lib/api";
import { qk } from "../lib/queryKeys";
import { useAuth } from "../lib/auth";
import { useMembersMap } from "../lib/useMembersMap";
import { useT } from "../lib/i18n";
import { isEmbedded } from "../lib/embed";
import { currentSprint } from "../lib/sprints";
import type { TranslationKey } from "../locales/en";
import {
  buildBar,
  buildGroups,
  buildMilestones,
  buildScale,
  isMilestone,
  todayStart,
  type GroupBy,
  type GroupContext,
  type ScaleMode,
} from "../lib/gantt";
import {
  GanttChart,
  BAR_STATE_ORDER,
  barStateClass,
  rescheduleToPayload,
  type RescheduleInput,
} from "../components/GanttChart";
import { SprintPanel } from "../components/SprintPanel";
import { SprintModal, type SprintDialogMode } from "../components/SprintModal";
import { TaskDetailDrawer } from "../components/TaskDetailDrawer";
import { Button } from "../components/ui/Button";
import { LoadingState, ErrorState, EmptyState } from "../components/ui/StateViews";
import "./workspace-views.css";

/** What the timeline is showing. "sprint" narrows the task set; the other two
 *  differ only in how rows are grouped. */
type ViewMode = "roadmap" | "sprint" | "tasks";

// ---------------------------------------------------------------------------
// View and scale selectors.
// ---------------------------------------------------------------------------

interface TimelineOption<T extends string> {
  key: T;
  label: string;
}

function TimelineSelect<T extends string>({
  options,
  value,
  onChange,
  label,
  calendar = false,
}: {
  options: TimelineOption<T>[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  calendar?: boolean;
}) {
  return (
    <span className="qf-timeline-control" data-calendar={calendar}>
      {calendar && <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3.5" y="5" width="17" height="15" rx="2" />
        <path d="M7.5 3.5v3m9-3v3m-13 3.5h17" />
      </svg>}
      <select className="qf-timeline-select" aria-label={label} value={value}
        onChange={(event) => {
          const option = options.find((item) => item.key === event.target.value);
          if (option) onChange(option.key);
        }}>
        {options.map((opt) => <option key={opt.key} value={opt.key}>{opt.label}</option>)}
      </select>
    </span>
  );
}

// ---------------------------------------------------------------------------
// Summary metrics
// ---------------------------------------------------------------------------

function TimelineMetric({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="qf-timeline-metric" data-tone={tone}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

// ---------------------------------------------------------------------------
// TimelinePage
// ---------------------------------------------------------------------------

export function TimelinePage() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const membersById = useMembersMap();
  const t = useT();
  const embedded = isEmbedded();

  const [search] = useSearchParams();
  const linkedSprint = search.get("sprint");
  const linkedProduct = search.get("product");
  const [view, setView] = useState<ViewMode>(linkedSprint ? "sprint" : "roadmap");
  const [mode, setMode] = useState<ScaleMode>("week");
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [sprintId, setSprintId] = useState<string | null>(linkedSprint);
  const [dialog, setDialog] = useState<SprintDialogMode | null>(null);
  const [rescheduleError, setRescheduleError] = useState<string | null>(null);

  const today = useMemo(() => todayStart(), []);

  const productsQuery = useQuery({
    queryKey: qk.products(),
    queryFn: () => products.list(),
  });
  const productId = productsQuery.data?.find((product) => product.id === linkedProduct)?.id ?? productsQuery.data?.[0]?.id;

  const statusesQuery = useQuery({
    queryKey: productId ? qk.statuses(productId) : ["noop"],
    queryFn: () => products.statuses(productId!),
    enabled: !!productId,
  });

  const tasksQuery = useQuery({
    queryKey: productId ? qk.tasks(productId) : ["noop"],
    queryFn: () => tasks.list({ product_id: productId }),
    enabled: !!productId,
  });

  const sprintsQuery = useQuery({
    queryKey: productId ? qk.sprints(productId) : ["noop"],
    queryFn: () => sprintsApi.list({ product_id: productId }),
    enabled: !!productId,
  });

  const sprintList = useMemo<Sprint[]>(() => sprintsQuery.data ?? [], [sprintsQuery.data]);
  // The chosen sprint, falling back to the active one (or the nearest window).
  const selectedSprint = useMemo(
    () => sprintList.find((s) => s.id === sprintId) ?? currentSprint(sprintList),
    [sprintList, sprintId],
  );

  // Dragging a bar writes the planned window. Optimistic on the task list so
  // the bar doesn't jump back for a round-trip; a failure restores the server's
  // dates and says so, rather than leaving a moved bar that was never saved.
  const rescheduleMutation = useMutation({
    mutationFn: ({ taskId, start, end }: RescheduleInput) =>
      tasks.patch(taskId, rescheduleToPayload({ taskId, start, end })),
    onMutate: async ({ taskId, start, end }: RescheduleInput) => {
      if (!productId) return;
      const key = qk.tasks(productId);
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<Task[]>(key);
      const payload = rescheduleToPayload({ taskId, start, end });
      queryClient.setQueryData<Task[]>(key, (old) =>
        (old ?? []).map((task) =>
          task.id === taskId
            ? { ...task, start_date: payload.start_date, due_date: payload.due_date }
            : task,
        ),
      );
      return { previous, key };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.previous && ctx.key) queryClient.setQueryData(ctx.key, ctx.previous);
      setRescheduleError(err instanceof ApiError ? err.message : t("timeline.rescheduleFailed"));
    },
    onSuccess: () => setRescheduleError(null),
    onSettled: () => {
      if (productId) queryClient.invalidateQueries({ queryKey: qk.tasks(productId) });
      if (selectedSprint) {
        queryClient.invalidateQueries({ queryKey: qk.sprintBurndown(selectedSprint.id) });
      }
    },
  });

  const statusList = useMemo<Status[]>(() => statusesQuery.data ?? [], [statusesQuery.data]);
  const statusesById = useMemo(() => new Map(statusList.map((s) => [s.id, s])), [statusList]);

  const allTasks = useMemo<Task[]>(() => tasksQuery.data ?? [], [tasksQuery.data]);

  // Sprint view narrows the set; the other views show everything. A process is
  // kept whenever any of its tasks is in the sprint, so the roadmap row it
  // belongs to doesn't disappear from under its own children.
  const visibleTasks = useMemo(() => {
    if (view !== "sprint" || !selectedSprint) return allTasks;
    const inSprint = allTasks.filter((task) => task.sprint_id === selectedSprint.id);
    const parents = new Set(inSprint.map((task) => task.parent_id).filter(Boolean) as string[]);
    return allTasks.filter(
      (task) => task.sprint_id === selectedSprint.id || (task.type_key === "process" && parents.has(task.id)),
    );
  }, [allTasks, view, selectedSprint]);

  const milestones = useMemo(
    () => buildMilestones(visibleTasks, statusesById, today),
    [visibleTasks, statusesById, today],
  );

  // Milestones are points, not stretches — they are drawn on the axis, so they
  // must not also occupy a bar row.
  const bars = useMemo(
    () =>
      visibleTasks
        .filter((task) => !isMilestone(task))
        .map((task) => buildBar(task, statusesById, today)),
    [visibleTasks, statusesById, today],
  );

  const groupBy: GroupBy = view === "tasks" ? "none" : "roadmap";

  const groupCtx = useMemo<GroupContext>(
    () => ({
      membersById,
      statuses: statusList,
      labels: {
        unassigned: t("assignee.unassigned"),
        noArea: t("timeline.noArea"),
        noProcess: t("timeline.noProcess"),
        priority: {
          low: t("priority.low"),
          medium: t("priority.medium"),
          high: t("priority.high"),
        } as Record<Priority, string>,
      },
    }),
    [membersById, statusList, t],
  );

  const groups = useMemo(() => buildGroups(bars, groupBy, groupCtx), [bars, groupBy, groupCtx]);
  const scale = useMemo(
    () => buildScale(bars, mode, today, { sprints: sprintList, milestones }),
    [bars, mode, today, sprintList, milestones],
  );

  const summary = useMemo(() => {
    let active = 0;
    let done = 0;
    let overdue = 0;
    let unplanned = 0;
    for (const b of bars) {
      if (b.state === "active") active++;
      else if (b.state === "done") done++;
      else if (b.state === "overdue") overdue++;
      // Only real tasks count here. A process without dates gets its frame
      // from its children, not from a creation date, and the chart says so on
      // the row itself — counting it here would misdescribe it.
      if (b.inferredStart && b.task.type_key !== "process") unplanned++;
    }
    return { total: bars.length, active, done, overdue, unplanned };
  }, [bars]);

  // A milestone with no date can't be placed on the axis; say so instead of
  // dropping it silently.
  const undatedMilestones = useMemo(
    () => visibleTasks.filter((task) => isMilestone(task) && !task.due_date).length,
    [visibleTasks],
  );

  const viewOptions: TimelineOption<ViewMode>[] = [
    { key: "roadmap", label: t("timeline.view.roadmap") },
    { key: "sprint", label: t("timeline.view.sprint") },
    { key: "tasks", label: t("timeline.view.tasks") },
  ];

  const scaleOptions: TimelineOption<ScaleMode>[] = [
    { key: "day", label: t("timeline.scale.day") },
    { key: "week", label: t("timeline.scale.week") },
    { key: "fortnight", label: t("timeline.scale.fortnight") },
    { key: "month", label: t("timeline.scale.month") },
  ];

  const legend: { state: (typeof BAR_STATE_ORDER)[number]; key: TranslationKey }[] = [
    { state: "planned", key: "timeline.legend.planned" },
    { state: "active", key: "timeline.legend.active" },
    { state: "done", key: "timeline.legend.done" },
    { state: "overdue", key: "timeline.legend.overdue" },
  ];

  // ---- render ----

  if (productsQuery.isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingState message={t("board.loadingWorkspace")} />
      </div>
    );
  }

  if (productsQuery.isError) {
    const err = productsQuery.error;
    if (err instanceof ApiError && err.status === 401) {
      logout();
      navigate("/auth");
      return null;
    }
    return (
      <div className="flex min-h-screen items-center justify-center">
        <ErrorState message={t("board.failedProducts")} onRetry={() => productsQuery.refetch()} />
      </div>
    );
  }

  if (!productsQuery.data?.length) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <EmptyState message={t("board.noProducts")} />
      </div>
    );
  }

  return (
    <div className="qf-shell flex flex-col">
      {/* Topbar — hidden when embedded in a host (e.g. RIQ provides the shell). */}
      {!embedded && (
        <WorkspaceHeader />
      )}

      <main className="qf-main qf-workspace-view qf-roadmap flex-1">
        <div className="qf-section-banner">
          <h1 className="qf-page-title">{t("timeline.title")}</h1>
        </div>
        <dl className="qf-timeline-metrics">
          <TimelineMetric label={t("timeline.summary.total")} value={summary.total} tone="total" />
          <TimelineMetric label={t("timeline.summary.active")} value={summary.active} tone="active" />
          <TimelineMetric label={t("timeline.summary.done")} value={summary.done} tone="done" />
          <TimelineMetric label={t("timeline.summary.overdue")} value={summary.overdue} tone="overdue" />
        </dl>

        <div className="qf-view-toolbar qf-timeline-toolbar">
          <TimelineSelect options={viewOptions} value={view} onChange={setView} label={t("timeline.view")} />

          {view === "sprint" && sprintList.length > 0 && (
            <select
              value={selectedSprint?.id ?? ""}
              onChange={(e) => setSprintId(e.target.value)}
              className="qf-view-select"
              aria-label={t("timeline.view.sprint")}
            >
              {sprintList.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} · {t(`sprint.state.${s.state}` as never)}
                </option>
              ))}
            </select>
          )}

          <TimelineSelect options={scaleOptions} value={mode} onChange={setMode} label={t("timeline.scale")} calendar />

          <Button size="sm" className="qf-view-primary" onClick={() => setDialog("create")}>
            {t("sprint.new")}
          </Button>
        </div>

        {/* Sprint panel — the window the roadmap is being planned against. */}
        {sprintsQuery.isError ? (
          <p className="mb-3 text-xs text-rose-600">{t("sprint.loadFailed")}</p>
        ) : selectedSprint ? (
          <div className="mb-4">
            <SprintPanel
              sprint={selectedSprint}
              onEdit={() => {
                setSprintId(selectedSprint.id);
                setDialog("edit");
              }}
              onClose={() => {
                setSprintId(selectedSprint.id);
                setDialog("close");
              }}
            />
          </div>
        ) : (
          !sprintsQuery.isLoading && (
            <p className="qf-view-note">{t("sprint.none")}</p>
          )
        )}

        {rescheduleError && (
          <p className="mb-2 text-xs text-rose-600">{rescheduleError}</p>
        )}

        {/* Chart / states */}
        {statusesQuery.isLoading || tasksQuery.isLoading ? (
          <LoadingState message={t("timeline.loading")} />
        ) : statusesQuery.isError || tasksQuery.isError ? (
          <ErrorState
            message={t("timeline.error")}
            onRetry={() => {
              statusesQuery.refetch();
              tasksQuery.refetch();
            }}
          />
        ) : bars.length === 0 ? (
          <EmptyState
            message={view === "sprint" ? t("timeline.emptySprint") : t("timeline.empty")}
          />
        ) : (
          <div className="qf-timeline-chart">
            <GanttChart
              groups={groups}
              scale={scale}
              mode={mode}
              today={today}
              groupBy={groupBy}
              membersById={membersById}
              sprints={sprintList}
              milestones={milestones}
              onBarClick={(id) => setSelectedTaskId(id)}
              onReschedule={(input) => rescheduleMutation.mutate(input)}
            />

            {/* Legend + what the chart is not showing */}
            <div className="qf-timeline-legend">
              {legend.map((l) => (
                <span key={l.state} className="flex items-center gap-1.5">
                  <span className={`h-2.5 w-4 rounded-full ${barStateClass(l.state)}`} />
                  {t(l.key)}
                </span>
              ))}
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-4 rounded-sm border border-dashed border-gray-400 bg-white" />
                {t("timeline.legend.inferred")}
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rotate-45 rounded-[2px] bg-amber-400" />
                {t("timeline.legend.milestone")}
              </span>
              <span className="qf-timeline-drag-hint">{t("timeline.dragHint")}</span>
            </div>

            {(summary.unplanned > 0 || undatedMilestones > 0) && (
              <p className="qf-timeline-chart-note">
                {summary.unplanned > 0 &&
                  t("timeline.unplannedNote").replace("{n}", String(summary.unplanned))}
                {summary.unplanned > 0 && undatedMilestones > 0 && " · "}
                {undatedMilestones > 0 &&
                  t("timeline.undatedMilestones").replace("{n}", String(undatedMilestones))}
              </p>
            )}
          </div>
        )}
      </main>

      {/* Task detail drawer — opens on bar click */}
      <TaskDetailDrawer taskId={selectedTaskId} onClose={() => setSelectedTaskId(null)}
        onOpenTask={setSelectedTaskId} onOpenContext={selectedTaskId ? () => {
          const params = new URLSearchParams({ task: selectedTaskId, context: "1" });
          if (productId) params.set("product", productId);
          navigate(`/board?${params}`);
        } : undefined} />

      {/* Sprint create / edit / close */}
      {productId && (
        <SprintModal
          open={dialog !== null}
          mode={dialog ?? "create"}
          productId={productId}
          sprint={dialog === "create" ? null : selectedSprint}
          allSprints={sprintList}
          onClose={() => setDialog(null)}
          onSaved={(saved) => setSprintId(saved.id)}
        />
      )}
    </div>
  );
}
