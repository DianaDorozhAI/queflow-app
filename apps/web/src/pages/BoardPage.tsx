import { useState, useCallback } from "react";
import {
  DndContext,
  DragOverlay,
  PointerSensor,
  KeyboardSensor,
  useSensor,
  useSensors,
  useDroppable,
  closestCenter,
  KeyboardCode,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import {
  products,
  sprints as sprintsApi,
  tasks,
  ApiError,
  type Member,
  type Task,
  type Status,
} from "../lib/api";
import { currentSprint, sprintTone } from "../lib/sprints";
import { statusLabel } from "../lib/statusLabels";
import type { TranslationKey } from "../locales/en";
import { qk } from "../lib/queryKeys";
import { useAuth } from "../lib/auth";
import { useMembersMap } from "../lib/useMembersMap";
import { useLang, useT } from "../lib/i18n";
import { taskProject, taskProjects } from "../lib/projects";
import { WorkspaceHeader } from "../components/WorkspaceHeader";
import { TaskCard } from "../components/TaskCard";
import { CreateTaskModal } from "../components/CreateTaskModal";
import { CombineIntoProcessModal } from "../components/CombineIntoProcessModal";
import { TaskDetailDrawer } from "../components/TaskDetailDrawer";
import { ProjectContextDialog } from "../components/ProjectContextDialog";
import { Button } from "../components/ui/Button";
import { LoadingState, ErrorState, EmptyState } from "../components/ui/StateViews";
import { useNavigate, useSearchParams } from "react-router-dom";
import { addDays, todayStart, toDay } from "../lib/gantt";

const boardIcons = {
  backlog: "M5 7h14M5 12h14M5 17h9",
  todo: "M5 6h14v12H5zM5 10h14",
  in_progress: "M9 5v14l11-7z",
  awaiting_review: "M7 4h10M7 20h10M8 4v3l4 5-4 5v3m8-16v3l-4 5 4 5v3",
  review: "M4 12s3-6 8-6 8 6 8 6-3 6-8 6-8-6-8-6zM12 12h.01",
  done: "m5 12 4 4 10-10",
  board: "M4 5h16v14H4zM9.3 5v14M14.7 5v14",
  quadrant: "M4 5h16v14H4zM12 5v14M4 12h16",
  filter: "M4 6h16M7 12h10M10 18h4",
  chevron: "m7 10 5 5 5-5",
  add: "M12 5v14M5 12h14",
} as const;

function BoardIcon({ name }: { name: keyof typeof boardIcons }) {
  return (
    <svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={boardIcons[name]} />
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Sortable card wrapper
// ---------------------------------------------------------------------------
function SortableTaskCard({
  task,
  membersById,
  onCardClick,
  processProgress,
  sprintName,
  selected,
  onToggleSelect,
  done,
}: {
  task: Task;
  membersById: Map<string, Member>;
  onCardClick: (taskId: string) => void;
  processProgress?: { done: number; total: number };
  /** Sprint name for the card's tag (absent = backlog). */
  sprintName?: string;
  /** Whether this card is currently checked for «combine into process». */
  selected: boolean;
  /** Toggle this card's selection (only wired for non-process tasks). */
  onToggleSelect: (taskId: string) => void;
  /** Колонка «Готово» → зачёркнутый заголовок + галочка. */
  done?: boolean;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: task.id,
    data: { status: task.status },
  });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      onClick={() => { if (!isDragging) onCardClick(task.id); }}
      onKeyDown={(event) => {
        if (event.target !== event.currentTarget) return;
        if (event.key === "Enter" && !isDragging) {
          event.preventDefault();
          onCardClick(task.id);
          return;
        }
        listeners?.onKeyDown?.(event);
      }}
    >
      <TaskCard
        task={task}
        membersById={membersById}
        isDragging={isDragging}
        processProgress={processProgress}
        sprintName={sprintName}
        selectable
        selected={selected}
        onToggleSelect={onToggleSelect}
        done={done}
      />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Column
// ---------------------------------------------------------------------------

interface ColumnProps {
  status: Status;
  tasks: Task[];
  membersById: Map<string, Member>;
  onCreateClick: () => void;
  onCardClick: (taskId: string) => void;
  /** Sprint name per sprint id, for the card tag. */
  sprintNameById?: Map<string, string>;
  /** Готовая колонка свёрнута: карточки скрыты, сама колонка остаётся. */
  cardsHidden?: boolean;
  /** Переключить показ карточек готовой колонки. */
  onToggleHidden?: () => void;
  /** child-progress per process task id, for the «N/M» badge on process cards. */
  childCountByProcess: Map<string, { done: number; total: number }>;
  /** Set of task ids currently selected for «combine into process». */
  selectedIds: Set<string>;
  onToggleSelect: (taskId: string) => void;
}

function Column({ status, tasks: columnTasks, membersById, onCreateClick, onCardClick, childCountByProcess, sprintNameById, cardsHidden = false, onToggleHidden, selectedIds, onToggleSelect }: ColumnProps) {
  const t = useT();
  const laneLabel = statusLabel(status, t);
  const laneIcon = Object.prototype.hasOwnProperty.call(boardIcons, status.id) ? status.id as keyof typeof boardIcons : "todo";
  const isDoneColumn = status.id === "done" || status.category === "completed";
  const hideCards = isDoneColumn && cardsHidden;
  // Make the whole column a drop target (not just its cards) so a task can be
  // dropped onto an EMPTY column too — dnd-kit only registers sortable items as
  // droppables otherwise, so empty columns silently reject drops.
  const { setNodeRef: setDropRef, isOver } = useDroppable({
    id: status.id,
    data: { status: status.id },
  });

  return (
    <section className="qf-lane" data-state={status.id} data-category={status.category} aria-label={laneLabel}>
      <header className="qf-lane-heading">
        <div className="qf-lane-actions">
          <span className="qf-lane-icon"><BoardIcon name={laneIcon} /></span>
          <span className="qf-lane-count">{columnTasks.length}</span>
          <button type="button" onClick={onCreateClick} className="qf-lane-add"
            title={t("board.addTask", { status: laneLabel })} aria-label={t("board.addTask", { status: laneLabel })}>
            <BoardIcon name="add" />
          </button>
        </div>
        <h3>{laneLabel}</h3>
      </header>

      <SortableContext
        id={status.id}
        items={columnTasks.map((t) => t.id)}
        strategy={verticalListSortingStrategy}
      >
        <div
          ref={setDropRef}
          className="qf-lane-cards"
          data-drop-target={isOver || undefined}
        >
          {isDoneColumn && onToggleHidden && columnTasks.length > 0 && (
            <button type="button" className="qf-lane-visibility" onClick={onToggleHidden}
              aria-expanded={!cardsHidden}>
              {t(cardsHidden ? "board.showDone" : "board.hideDone")}
              <BoardIcon name="chevron" />
            </button>
          )}
          {hideCards ? (
            // Счётчик выше показывает, сколько тут лежит — скрытие не должно
            // выглядеть как «задачи пропали».
            <div className="qf-lane-empty">
              {t("board.doneHidden").replace("{n}", String(columnTasks.length))}
            </div>
          ) : columnTasks.length === 0 ? (
            <div className="qf-lane-empty">{t("board.noTasks")}</div>
          ) : (
            columnTasks.map((task) => (
              <SortableTaskCard
                key={task.id}
                task={task}
                membersById={membersById}
                onCardClick={onCardClick}
                processProgress={
                  task.type_key === "process" ? childCountByProcess.get(task.id) : undefined
                }
                sprintName={task.sprint_id ? sprintNameById?.get(task.sprint_id) : undefined}
                selected={selectedIds.has(task.id)}
                onToggleSelect={onToggleSelect}
                done={isDoneColumn}
              />
            ))
          )}
        </div>
      </SortableContext>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Eisenhower quadrant view
// ---------------------------------------------------------------------------

/** A task is "urgent" when it has a due_date that is today/overdue or falls
 *  within the next 3 days. Comparison is date-only (time-of-day ignored) so a
 *  task due later today still counts. No due_date ⇒ not urgent. */
function isUrgent(task: Task, today: Date): boolean {
  return task.due_date != null && toDay(task.due_date) <= addDays(today, 3);
}

/** A task is "important" when its priority is "high". */
function isImportant(task: Task): boolean {
  return task.priority === "high";
}

interface QuadrantPanelProps {
  titleKey: TranslationKey;
  urgent: boolean;
  important: boolean;
  tasks: Task[];
  membersById: Map<string, Member>;
  onCardClick: (taskId: string) => void;
  childCountByProcess: Map<string, { done: number; total: number }>;
  /** Sprint name per sprint id, for the card tag. */
  sprintNameById?: Map<string, string>;
}

function QuadrantPanel({
  titleKey,
  urgent,
  important,
  tasks: panelTasks,
  membersById,
  onCardClick,
  childCountByProcess,
  sprintNameById,
}: QuadrantPanelProps) {
  const t = useT();
  return (
    <section className="qf-quadrant-cell" data-urgent={urgent} data-important={important} aria-label={t(titleKey)}>
      <header className="qf-quadrant-heading">
        <div className="qf-quadrant-labels">
          <span>{t(important ? "quadrant.axisImportant" : "quadrant.axisNotImportant")}</span>
          <span>{t(urgent ? "quadrant.axisUrgent" : "quadrant.axisNotUrgent")}</span>
        </div>
        <h3>{t(titleKey)}</h3>
        <span className="qf-lane-count">{panelTasks.length}</span>
      </header>
      <div className="qf-quadrant-cards">
        {panelTasks.length === 0 ? (
          <div className="qf-lane-empty">{t("quadrant.empty")}</div>
        ) : (
          panelTasks.map((task) => (
            <div
              key={task.id}
              role="button"
              tabIndex={0}
              onClick={() => onCardClick(task.id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onCardClick(task.id);
                }
              }}
              className="cursor-pointer rounded-2xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500"
            >
              <TaskCard
                task={task}
                membersById={membersById}
                processProgress={
                  task.type_key === "process" ? childCountByProcess.get(task.id) : undefined
                }
                sprintName={task.sprint_id ? sprintNameById?.get(task.sprint_id) : undefined}
              />
            </div>
          ))
        )}
      </div>
    </section>
  );
}

interface QuadrantViewProps {
  tasks: Task[];
  membersById: Map<string, Member>;
  onCardClick: (taskId: string) => void;
  childCountByProcess: Map<string, { done: number; total: number }>;
  /** Sprint name per sprint id, for the card tag. */
  sprintNameById?: Map<string, string>;
}

function QuadrantView({ tasks: viewTasks, membersById, onCardClick, childCountByProcess, sprintNameById }: QuadrantViewProps) {
  const t = useT();
  const now = todayStart();

  // Partition once: important × urgent.
  const doNow: Task[] = []; // important + urgent
  const schedule: Task[] = []; // important + not urgent
  const delegate: Task[] = []; // not important + urgent
  const later: Task[] = []; // not important + not urgent
  for (const task of viewTasks) {
    const important = isImportant(task);
    const urgent = isUrgent(task, now);
    if (important && urgent) doNow.push(task);
    else if (important) schedule.push(task);
    else if (urgent) delegate.push(task);
    else later.push(task);
  }

  const sharedPanelProps = { membersById, onCardClick, childCountByProcess, sprintNameById };

  return (
    <section className="qf-quadrant" aria-labelledby="quadrant-title">
      <div className="qf-quadrant-intro">
        <h2 id="quadrant-title">{t("quadrant.title")}</h2>
        <p>{t("quadrant.criteria")}</p>
      </div>
      <div className="qf-quadrant-grid">
        <QuadrantPanel titleKey="quadrant.doNow" urgent important tasks={doNow} {...sharedPanelProps} />
        <QuadrantPanel titleKey="quadrant.schedule" urgent={false} important tasks={schedule} {...sharedPanelProps} />
        <QuadrantPanel titleKey="quadrant.delegate" urgent important={false} tasks={delegate} {...sharedPanelProps} />
        <QuadrantPanel titleKey="quadrant.later" urgent={false} important={false} tasks={later} {...sharedPanelProps} />
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// BoardPage
// ---------------------------------------------------------------------------
export function BoardPage() {
  const { member, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const membersById = useMembersMap();
  const t = useT();
  const { lang } = useLang();

  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [createStatus, setCreateStatus] = useState<string>();
  const [search, setSearch] = useState("");
  const openTaskForm = (status?: string) => {
    setCreateStatus(status);
    setCreateModalOpen(true);
  };
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [params, setParams] = useSearchParams();
  const selectedTaskId = params.get("task");
  const contextOpen = params.get("context") === "1";
  function setContextOpen(open: boolean, sourceTaskId?: string) {
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      if (open) next.set("context", "1");
      else next.delete("context");
      if (sourceTaskId) next.set("task", sourceTaskId);
      return next;
    }, { replace: !open });
  }
  function setSelectedTaskId(id: string | null) {
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      if (id) next.set("task", id);
      else next.delete("task");
      return next;
    }, { replace: id === null });
  }
  // Multi-select for «combine into process»: ids of checked (non-process) cards
  // on the board, plus whether the combine dialog is open.
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [combineModalOpen, setCombineModalOpen] = useState(false);
  // View toggle: "board" = kanban columns (default), "quadrant" = Eisenhower 2×2.
  const [view, setView] = useState<"board" | "quadrant">("board");
  const [filtersOpen, setFiltersOpen] = useState(false);
  // People filter: "all" | "mine" | "unassigned" | a specific member id.
  const [peopleFilter, setPeopleFilter] = useState<string>("all");
  // Process filter: "all" | "none" (no process) | a specific process task id.
  const [processFilter, setProcessFilter] = useState<string>("all");
  // Project filter: "all" | "none" (no project label) | "project:<name>".
  const [projectFilter, setProjectFilter] = useState<string>("all");
  // Sprint filter: "" = follow the active sprint (the default reading of the
  // board), "all" = every task, "none" = the backlog, or a specific sprint id.
  const [sprintFilter, setSprintFilter] = useState<string>("");
  // Скрыты ли карточки готовой колонки. Выбор запоминается: иначе его пришлось
  // бы ставить заново при каждом заходе на доску. Чтение в try — приватное
  // окно и запрет на хранилище не должны ронять доску.
  const [doneHidden, setDoneHidden] = useState<boolean>(() => {
    try {
      return localStorage.getItem("queflow_board_done_hidden") === "1";
    } catch {
      return false;
    }
  });

  const toggleDoneHidden = useCallback(() => {
    setDoneHidden((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("queflow_board_done_hidden", next ? "1" : "0");
      } catch {
        // хранилище недоступно — переключатель просто не переживёт перезагрузку
      }
      return next;
    });
  }, []);

  // We need a product to board against — take the first one.
  const productsQuery = useQuery({
    queryKey: qk.products(),
    queryFn: () => products.list(),
  });

  const product = productsQuery.data?.find(({ id }) => id === params.get("product")) ?? productsQuery.data?.[0];
  const productId = product?.id;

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

  const allTasks = tasksQuery.data ?? [];
  const projectOptions = taskProjects(allTasks);

  const sprintsQuery = useQuery({
    queryKey: productId ? qk.sprints(productId) : ["noop"],
    queryFn: () => sprintsApi.list({ product_id: productId }),
    enabled: !!productId,
  });
  const sprintList = sprintsQuery.data ?? [];
  const sprintNameById = new Map(sprintList.map((s) => [s.id, s.name]));
  // With no explicit choice the board follows the active sprint; when there is
  // none it shows everything rather than an empty board.
  const activeSprint = currentSprint(sprintList.filter((s) => s.state === "active"));
  const defaultSprintFilter = activeSprint?.id ?? "all";
  const effectiveSprintFilter = sprintFilter || defaultSprintFilter;
  const filterCount = [
    peopleFilter !== "all",
    processFilter !== "all",
    projectFilter !== "all",
    effectiveSprintFilter !== defaultSprintFilter,
  ].filter(Boolean).length;

  // Processes = tasks of type "process"; their children point back via parent_id.
  const processes = allTasks.filter((tk) => tk.type_key === "process");
  // child count + completed-child count per process, for the card progress badge.
  const completedStatusIds = new Set(
    (statusesQuery.data ?? [])
      .filter((s) => s.category === "completed")
      .map((s) => s.id),
  );
  const childCountByProcess = new Map<string, { done: number; total: number }>();
  for (const tk of allTasks) {
    if (tk.parent_id == null) continue;
    const acc = childCountByProcess.get(tk.parent_id) ?? { done: 0, total: 0 };
    acc.total += 1;
    if (completedStatusIds.has(tk.status)) acc.done += 1;
    childCountByProcess.set(tk.parent_id, acc);
  }

  // People + process filters applied client-side to the loaded tasks.
  const searchTerm = search.trim().toLocaleLowerCase();
  const visibleTasks = allTasks.filter((tk) => {
    if (searchTerm && ![tk.title, tk.description ?? "", tk.id].some((value) => value.toLocaleLowerCase().includes(searchTerm))) {
      return false;
    }
    // People filter
    const peopleOk =
      peopleFilter === "all"
        ? true
        : peopleFilter === "unassigned"
          ? tk.assignee_id == null
          : peopleFilter === "mine"
            ? member != null && tk.assignee_id === member.id
            : tk.assignee_id === peopleFilter;
    if (!peopleOk) return false;

    if (projectFilter !== "all") {
      const proj = taskProject(tk.custom_fields);
      if (projectFilter === "none" ? proj != null : proj !== projectFilter.slice("project:".length)) return false;
    }

    // Sprint filter. A process is kept whenever one of its tasks is in the
    // sprint, so a filtered board doesn't drop the row its cards belong to.
    if (effectiveSprintFilter !== "all") {
      const inSprint =
        effectiveSprintFilter === "none"
          ? tk.sprint_id == null
          : tk.sprint_id === effectiveSprintFilter;
      const isParentOfSprintTask =
        tk.type_key === "process" &&
        allTasks.some(
          (child) =>
            child.parent_id === tk.id &&
            (effectiveSprintFilter === "none"
              ? child.sprint_id == null
              : child.sprint_id === effectiveSprintFilter),
        );
      if (!inSprint && !isParentOfSprintTask) return false;
    }

    // Process filter
    if (processFilter === "all") return true;
    if (processFilter === "none") return tk.parent_id == null;
    return tk.parent_id === processFilter;
  });

  // Effective selection = checked ids that are still on screen AND still
  // non-process. Filters or a re-parent can leave stale ids in the Set; we
  // never act on or count those. Checkboxes only render in the Доска view, so
  // restrict to visible board cards.
  const selectableVisibleIds = new Set(
    visibleTasks.filter((tk) => tk.type_key !== "process").map((tk) => tk.id),
  );
  const effectiveSelectedIds = [...selectedIds].filter((id) => selectableVisibleIds.has(id));
  const selectedCount = effectiveSelectedIds.length;

  // Optimistic status patch
  const patchStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      tasks.patch(id, { status }),
    onMutate: async ({ id, status }) => {
      await queryClient.cancelQueries({ queryKey: qk.tasks(productId!) });
      const previous = queryClient.getQueryData<Task[]>(qk.tasks(productId!));
      queryClient.setQueryData<Task[]>(qk.tasks(productId!), (old) =>
        old ? old.map((t) => (t.id === id ? { ...t, status } : t)) : [],
      );
      return { previous };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.previous) {
        queryClient.setQueryData(qk.tasks(productId!), ctx.previous);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: qk.tasks(productId!) });
    },
  });

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
      keyboardCodes: {
        start: [KeyboardCode.Space],
        cancel: [KeyboardCode.Esc],
        end: [KeyboardCode.Space, KeyboardCode.Enter, KeyboardCode.Tab],
      },
    }),
  );

  // Toggle one task's membership in the selection set (immutable copy so React
  // re-renders). Stable identity → safe to pass through Column into every card.
  const toggleSelect = useCallback((taskId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(taskId)) next.delete(taskId);
      else next.add(taskId);
      return next;
    });
  }, []);

  const clearSelection = useCallback(() => setSelectedIds(new Set()), []);

  const handleDragStart = useCallback((event: DragStartEvent) => {
    setActiveTaskId(event.active.id as string);
  }, []);

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      setActiveTaskId(null);
      const { active, over } = event;
      if (!over || !productId) return;

      // Determine target column (status id) from drop target
      const overData = over.data.current as { status?: string; sortable?: { containerId: string } } | undefined;
      const targetStatus =
        overData?.status ??
        overData?.sortable?.containerId ??
        (over.id as string);

      if (!targetStatus) return;

      const task = tasksQuery.data?.find((t) => t.id === active.id);
      if (!task || task.status === targetStatus) return;

      patchStatus.mutate({ id: task.id, status: targetStatus });
    },
    [productId, tasksQuery.data, patchStatus],
  );

  // ---- Render states ----

  if (productsQuery.isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingState message={t("board.loadingWorkspace")} />
      </div>
    );
  }

  if (productsQuery.isError) {
    const err = productsQuery.error;
    const is401 = err instanceof ApiError && err.status === 401;
    if (is401) {
      logout();
      navigate("/auth");
      return null;
    }
    return (
      <div className="flex min-h-screen items-center justify-center">
        <ErrorState
          message={t("board.failedProducts")}
          onRetry={() => productsQuery.refetch()}
        />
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
      {/* Topbar */}
      <WorkspaceHeader action={
        <Button onClick={() => openTaskForm()} size="sm">{t("board.newTask")}</Button>
      } />

      {/* Board area */}
      <main className="qf-main min-w-0 flex-1">
        <section className="qf-board-intro" aria-label={t("nav.board")}>
          <div>
            {activeSprint && <p className="qf-sprint-tag mb-2" data-sprint-tone={sprintTone(activeSprint.id)}>{t("sprint.field")}</p>}
            <h1 className="qf-page-title">{activeSprint?.name ?? t("nav.board")}</h1>
          </div>
          <div className="qf-open-tasks">
            <strong>{allTasks.filter((task) => task.status !== "done" && !completedStatusIds.has(task.status)
              && (!activeSprint || task.sprint_id === activeSprint.id)).length}</strong>
            <span className="text-sm">{t("board.openTasks")}</span>
          </div>
        </section>
        {statusesQuery.isLoading || tasksQuery.isLoading ? (
          <LoadingState message={t("board.loadingBoard")} />
        ) : statusesQuery.isError || tasksQuery.isError ? (
          <ErrorState
            message={t("board.failedBoard")}
            onRetry={() => {
              statusesQuery.refetch();
              tasksQuery.refetch();
            }}
          />
        ) : !statusesQuery.data?.length ? (
          <EmptyState message={t("board.noStatuses")} />
        ) : (
          <>
            <div className="qf-board-toolbar">
              <div className="qf-board-toolbar-heading">
                <select className="qf-board-view" aria-label={t("board.view")} value={view}
                  onChange={(event) => setView(event.target.value === "quadrant" ? "quadrant" : "board")}>
                  <option value="board">{t("board.viewBoard")}</option>
                  <option value="quadrant">{t("board.viewQuadrant")}</option>
                </select>
                <div className="qf-board-search">
                  <Button type="button" size="sm" variant="secondary" onClick={() => setContextOpen(true)}>
                    {lang === "ru" ? "Контекст проекта" : "Project context"}
                  </Button>
                  <input type="search" value={search} onChange={(event) => setSearch(event.target.value)}
                    aria-label={t("board.search")} placeholder={t("board.search")} />
                  <button type="button" className="qf-filter-toggle" aria-expanded={filtersOpen}
                    aria-controls="board-filters" onClick={() => setFiltersOpen(!filtersOpen)}>
                    <BoardIcon name="filter" />
                    {t("board.filter")}
                    {filterCount > 0 && <span className="qf-filter-count">{filterCount}</span>}
                    <BoardIcon name="chevron" />
                  </button>
                </div>
              </div>

              <div id="board-filters" className="qf-filter-panel" hidden={!filtersOpen}>
                <label>
                  {t("drawer.fieldAssignee")}
                  <select value={peopleFilter} onChange={(event) => setPeopleFilter(event.target.value)}>
                    <option value="all">{t("board.filterAll")}</option>
                    <option value="mine">{t("board.filterMine")}</option>
                    <option value="unassigned">{t("board.filterUnassigned")}</option>
                    {[...membersById.values()].map((member) => (
                      <option key={member.id} value={member.id}>
                        {member.display_name} ({member.kind === "agent" ? t("assignee.kindAgent") : t("assignee.kindHuman")})
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  {t("board.filterProcess")}
                  <select value={processFilter} onChange={(event) => setProcessFilter(event.target.value)}>
                    <option value="all">{t("board.allProcesses")}</option>
                    <option value="none">{t("board.noProcess")}</option>
                    {processes.map((process) => <option key={process.id} value={process.id}>{process.title}</option>)}
                  </select>
                </label>

                <label>
                  {t("board.filterProject")}
                  <select value={projectFilter} onChange={(event) => setProjectFilter(event.target.value)}>
                    <option value="all">{t("board.allProjects")}</option>
                    {projectOptions.map((project) => <option key={project} value={`project:${project}`}>{project}</option>)}
                    <option value="none">{t("board.noProject")}</option>
                  </select>
                </label>

                {sprintList.length > 0 && (
                  <label>
                    {t("sprint.field")}
                    <select value={effectiveSprintFilter} onChange={(event) => setSprintFilter(event.target.value)}>
                      <option value="all">{t("sprint.filterAll")}</option>
                      <option value="none">{t("sprint.filterNone")}</option>
                      {sprintList.map((sprint) => <option key={sprint.id} value={sprint.id}>{sprint.name}</option>)}
                    </select>
                  </label>
                )}

                {filterCount > 0 && (
                  <button type="button" className="qf-filter-reset" onClick={() => {
                    setPeopleFilter("all");
                    setProcessFilter("all");
                    setProjectFilter("all");
                    setSprintFilter("");
                  }}>{t("board.filterReset")}</button>
                )}
              </div>
            </div>

            {view === "quadrant" ? (
              <QuadrantView
                tasks={visibleTasks}
                membersById={membersById}
                onCardClick={(id) => setSelectedTaskId(id)}
                childCountByProcess={childCountByProcess}
                sprintNameById={sprintNameById}
              />
            ) : (
              <>
              <DndContext
                sensors={sensors}
                collisionDetection={closestCenter}
                onDragStart={handleDragStart}
                onDragEnd={handleDragEnd}
                onDragCancel={() => setActiveTaskId(null)}
              >
                <div className="qf-board-lanes">
                  {statusesQuery.data.map((status) => {
                    const columnTasks = visibleTasks.filter(
                      (tk) => tk.status === status.id,
                    );
                    return (
                      <Column
                        key={status.id}
                        status={status}
                        tasks={columnTasks}
                        membersById={membersById}
                        onCreateClick={() => openTaskForm(status.id)}
                        onCardClick={(id) => setSelectedTaskId(id)}
                        childCountByProcess={childCountByProcess}
                        sprintNameById={sprintNameById}
                        cardsHidden={doneHidden}
                        onToggleHidden={toggleDoneHidden}
                        selectedIds={selectedIds}
                        onToggleSelect={toggleSelect}
                      />
                    );
                  })}
                </div>

                {/* Drag overlay — preview of the dragged card */}
                <DragOverlay>
                  {activeTaskId ? (
                    (() => {
                      const tk = tasksQuery.data?.find((t) => t.id === activeTaskId);
                      return tk ? (
                        <TaskCard
                          task={tk}
                          membersById={membersById}
                          processProgress={
                            tk.type_key === "process" ? childCountByProcess.get(tk.id) : undefined
                          }
                          sprintName={tk.sprint_id ? sprintNameById.get(tk.sprint_id) : undefined}
                        />
                      ) : null;
                    })()
                  ) : null}
                </DragOverlay>
              </DndContext>

              {/* Floating selection action bar — appears once ≥1 task is
                  checked. Bottom-center, above the board. */}
              {selectedCount > 0 && (
                <div className="pointer-events-none fixed inset-x-0 bottom-6 z-40 flex justify-center px-4">
                  <div className="pointer-events-auto flex items-center gap-3 rounded-full border border-gray-200 bg-white px-4 py-2 shadow-lg">
                    <span className="text-sm font-medium text-gray-700">
                      {t("combine.selected", { n: selectedCount })}
                    </span>
                    <Button size="sm" onClick={() => setCombineModalOpen(true)}>
                      {t("combine.combineButton")}
                    </Button>
                    <Button size="sm" variant="secondary" onClick={clearSelection}>
                      {t("combine.clearSelection")}
                    </Button>
                  </div>
                </div>
              )}
              </>
            )}
          </>
        )}
      </main>

      {/* Create task modal */}
      {productId && (
        <CreateTaskModal
          open={createModalOpen}
          onClose={() => setCreateModalOpen(false)}
          onCreated={setSelectedTaskId}
          defaultStatus={createStatus}
          productId={productId}
        />
      )}

      {/* Combine selected tasks into a (new or existing) process */}
      {productId && (
        <CombineIntoProcessModal
          open={combineModalOpen}
          onClose={() => setCombineModalOpen(false)}
          productId={productId}
          selectedTaskIds={effectiveSelectedIds}
          processes={processes}
          onCombined={clearSelection}
        />
      )}

      {/* Task detail drawer — opens on card click */}
      <TaskDetailDrawer
        taskId={selectedTaskId}
        onClose={() => setSelectedTaskId(null)}
        onOpenTask={(id) => setSelectedTaskId(id)}
        onOpenContext={() => setContextOpen(true)}
      />
      {product && contextOpen && <ProjectContextDialog productId={product.id}
        name={product.name} onClose={() => setContextOpen(false)}
        onOpenTask={(id) => setContextOpen(false, id)} />}
    </div>
  );
}
