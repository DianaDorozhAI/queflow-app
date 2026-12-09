import { clsx } from "clsx";
import { useQuery } from "@tanstack/react-query";
import type { Member, Priority, Task } from "../lib/api";
import { products, companies } from "../lib/api";
import { qk } from "../lib/queryKeys";
import { useT } from "../lib/i18n";
import type { TranslationKey } from "../locales/en";
import { AssigneeChip } from "./AssigneeChip";
import { taskProject } from "../lib/projects";
import { sprintTone } from "../lib/sprints";
import { taskTypeLabel } from "../lib/statusLabels";
import { areaPathLabel } from "../lib/areaUtils";
import { CopyableId } from "./CopyableId";

// Map priority values to their translation keys (type-safe)
const priorityKeyMap: Record<Priority, TranslationKey> = {
  low: "priority.low",
  medium: "priority.medium",
  high: "priority.high",
};

interface Props {
  task: Task;
  membersById?: Map<string, Member>;
  /** When true the card is being dragged (styled as placeholder) */
  isDragging?: boolean;
  /** Present only for process cards: completed / total child-task counts. */
  processProgress?: { done: number; total: number };
  /** Name of the sprint this task is planned into. Absent = backlog, and the
   *  card then shows no sprint tag at all rather than an empty one. */
  sprintName?: string;
  /** Multi-select (board «combine into process») — when true a checkbox is
   *  rendered in the card's top-left corner. Non-process tasks only. */
  selectable?: boolean;
  /** Whether this card is currently selected. */
  selected?: boolean;
  /** Toggle selection. The handler stops event propagation upstream so the
   *  checkbox neither starts a drag nor opens the detail drawer. */
  onToggleSelect?: (taskId: string) => void;
  /** Когда true — задача «Готово»: зачёркнутый заголовок + зелёная галочка.
   *  Если не передан — определяем по ключу статуса (`done`). */
  done?: boolean;
}

export function TaskCard({
  task,
  membersById = new Map(),
  isDragging = false,
  processProgress,
  sprintName,
  selectable = false,
  selected = false,
  onToggleSelect,
  done,
}: Props) {
  const isDone = done ?? task.status === "done";
  const project = taskProject(task.custom_fields as Record<string, unknown> | undefined);
  const t = useT();
  const areaPath = task.area_path ? areaPathLabel(task.area_path, t) : "";
  // Localized task-type NAME (e.g. "Баг") instead of the raw key ("bug").
  // React Query dedupes this across every card of the same product → 1 fetch.
  const { data: types } = useQuery({
    queryKey: qk.taskTypes(task.product_id),
    queryFn: () => products.taskTypes(task.product_id),
    enabled: !!task.product_id,
    staleTime: 5 * 60 * 1000,
  });
  const typeName = taskTypeLabel(task.type_key, types?.find((tt) => tt.key === task.type_key)?.name ?? task.type_key, t);

  // Resolve the linked CRM client/company name (only fetched when some card
  // actually has a company_id). React Query dedupes via qk.companies() across
  // every card → a single shared fetch.
  const { data: companyList } = useQuery({
    queryKey: qk.companies(),
    queryFn: () => companies.list(),
    enabled: !!task.company_id,
    staleTime: 5 * 60 * 1000,
  });
  const clientName = task.company_id
    ? companyList?.find((c) => c.id === task.company_id)?.name
    : undefined;

  // Process cards read as containers: a left accent rail + a stack icon.
  const isProcess = task.type_key === "process";
  // The multi-select checkbox is only offered for non-process tasks (a process
  // can't be nested inside a process).
  const showCheckbox = selectable && !isProcess;

  return (
    <div
      data-sprint-tone={sprintTone(task.sprint_id)}
      data-selected={selected || undefined}
      data-process={isProcess || undefined}
      className={clsx(
        "qf-board-card",
        isDragging ? "opacity-40 shadow-none ring-2 ring-brand-400" : selectable && "cursor-grab active:cursor-grabbing",
      )}
    >
      {showCheckbox && (
        // Top-left selection checkbox. It sits ABOVE the drag-listener layer and
        // stops pointerdown/click/keydown from bubbling so it never starts a
        // card drag (dnd-kit's PointerSensor listens on pointerdown) and never
        // opens the detail drawer (the wrapper's onClick).
        <input
          type="checkbox"
          checked={selected}
          onChange={() => onToggleSelect?.(task.id)}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => e.stopPropagation()}
          aria-label={t("combine.selectTask")}
          className="qf-task-check"
        />
      )}
      <p
        className={clsx(
          "qf-card-title",
          showCheckbox && "qf-card-title-selectable",
          isDone && "qf-card-title-done",
        )}
      >
        {isDone ? (
          <svg
            className="mt-0.5 h-3.5 w-3.5 flex-shrink-0 qf-card-marker"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 13l4 4L19 7" />
          </svg>
        ) : isProcess ? (
          <svg
            className="mt-0.5 h-3.5 w-3.5 flex-shrink-0 qf-card-marker"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" />
          </svg>
        ) : null}
        <span className="line-clamp-3" title={task.title}>{task.title}</span>
      </p>

      <div className="qf-card-tags">
        {sprintName && <span className="qf-sprint-tag" title={sprintName}>{sprintName}</span>}
        <span className="qf-priority-tag" data-priority={task.priority}>
          {t(priorityKeyMap[task.priority] ?? "priority.medium")}
        </span>
        <span className="qf-card-type">{typeName}</span>
        {isProcess && processProgress && (
          <span title={t("process.progress", {
            done: processProgress.done,
            total: processProgress.total,
          })}>
            {processProgress.done}/{processProgress.total}
          </span>
        )}
      </div>
      {(project || task.area_path || clientName) && (
        <div className="qf-card-context">
          {project && <span title={`${t("board.filterProject")} · ${project}`}>{project}</span>}
          {areaPath && <span title={areaPath}>{areaPath}</span>}
          {clientName && <span title={`${t("task.client")}: ${clientName}`}>{clientName}</span>}
        </div>
      )}
      <div className="qf-card-footer">
        <AssigneeChip memberId={task.assignee_id} membersById={membersById} />
        <CopyableId id={task.id} className="flex-shrink-0" />
      </div>
    </div>
  );
}
