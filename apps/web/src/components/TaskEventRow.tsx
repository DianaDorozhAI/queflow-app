// Shared renderer for one audit-log entry (TaskEvent).
// Used by both the Journal feed (with the task title, clickable) and the
// task drawer's «История» section (title omitted — same task).
//
// Renders: actor name + a small «агент»/«человек» badge (reusing the
// AssigneeChip agent-badge style; «Система» when the actor is null), a
// localized action sentence (by kind), an optional clickable task title, and
// a relative timestamp («5 мин назад» / «2 ч назад» / «вчера»).

import { clsx } from "clsx";
import { useT } from "../lib/i18n";
import type { TranslationKey } from "../locales/en";
import type { TaskEvent } from "../lib/api";

// ---------------------------------------------------------------------------
// Field-name & status localisation
// ---------------------------------------------------------------------------

// Common task field names → their i18n keys. Unknown fields fall back to the
// raw field id.
const FIELD_KEY_MAP: Record<string, TranslationKey> = {
  priority: "journal.field.priority",
  title: "journal.field.title",
  start_date: "journal.field.start_date",
  due_date: "journal.field.due_date",
  area_id: "journal.field.area_id",
  company_id: "journal.field.company_id",
  description: "journal.field.description",
  status: "journal.field.status",
  sprint_id: "sprint.field",
};

/** A translation function as returned by useT(). */
type TFn = ReturnType<typeof useT>;

function localizeField(t: TFn, field: string | null): string {
  if (!field) return "";
  const key = FIELD_KEY_MAP[field];
  return key ? t(key) : field;
}

// ---------------------------------------------------------------------------
// Relative time — «5 мин назад» / «2 ч назад» / «вчера» / absolute fallback
// ---------------------------------------------------------------------------

/** Formats an ISO timestamp relative to now, localized via t(). Falls back to
 *  a localized absolute date for anything older than ~a week or unparseable. */
export function useRelativeTime(): (iso: string) => string {
  const t = useT();
  return (iso: string): string => {
    const then = new Date(iso).getTime();
    if (Number.isNaN(then)) return iso;
    const diffMs = Date.now() - then;
    const sec = Math.round(diffMs / 1000);

    if (sec < 45) return t("journal.time.justNow");
    const min = Math.round(sec / 60);
    if (min < 60) return t("journal.time.minutesAgo", { n: min });
    const hr = Math.round(min / 60);
    if (hr < 24) return t("journal.time.hoursAgo", { n: hr });
    const day = Math.round(hr / 24);
    if (day === 1) return t("journal.time.yesterday");
    if (day < 7) return t("journal.time.daysAgo", { n: day });

    // Older → localized absolute date.
    try {
      return new Date(iso).toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
      });
    } catch {
      return iso;
    }
  };
}

// ---------------------------------------------------------------------------
// Actor badge — «агент» / «человек» / «Система»
// ---------------------------------------------------------------------------

function ActorBadge({ kind }: { kind: TaskEvent["actor_kind"] }) {
  const t = useT();
  if (kind === null) return null;
  const isAgent = kind === "agent";
  return (
    <span
      className={clsx(
        "rounded px-1 py-px text-[9px] font-medium",
        // Agent badge reuses the AssigneeChip purple style; human gets a
        // neutral slate tone.
        isAgent ? "bg-purple-50 text-purple-600" : "bg-slate-100 text-slate-600",
      )}
    >
      {isAgent ? t("assignee.kindAgent") : t("assignee.kindHuman")}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Action sentence (by kind)
// ---------------------------------------------------------------------------

/** Id → localized name maps so id-valued fields read as names, not raw UUIDs. */
export interface ValueMaps {
  statusNames?: Record<string, string>;
  areaNames?: Record<string, string>;
  companyNames?: Record<string, string>;
  sprintNames?: Record<string, string>;
}

/** Builds the localized action sentence for an event. Status / area / company
 *  values are stored as ids; the maps resolve them to names (e.g. «В работе»,
 *  an area label, a company name) instead of raw UUIDs. */
function useActionSentence(): (event: TaskEvent, maps?: ValueMaps) => string {
  const t = useT();
  return (event: TaskEvent, maps?: ValueMaps): string => {
    const resolve = (field: string | null, v: string | null): string => {
      if (!v) return "—";
      if (field === "status") return maps?.statusNames?.[v] ?? v;
      if (field === "area_id") return maps?.areaNames?.[v] ?? v;
      if (field === "company_id") return maps?.companyNames?.[v] ?? v;
      if (field === "sprint_id") return maps?.sprintNames?.[v] ?? v;
      return v;
    };
    switch (event.kind) {
      case "created":
        return t("journal.action.created");
      case "project_rule_created":
        return t("journal.action.ruleCreated");
      case "status_changed":
        return t("journal.action.statusChanged", {
          value: resolve("status", event.new_value),
        });
      case "completed":
        return t("journal.action.completed");
      case "reopened":
        return t("journal.action.reopened");
      case "field_changed":
        return t("journal.action.fieldChanged", {
          field: localizeField(t, event.field),
          old: resolve(event.field, event.old_value),
          new: resolve(event.field, event.new_value),
        });
      case "assigned":
        return t("journal.action.assigned");
      case "unassigned":
        return t("journal.action.unassigned");
      case "deleted":
        return t("journal.action.deleted");
      default:
        return event.kind;
    }
  };
}

// ---------------------------------------------------------------------------
// Event dot — small colored marker on the timeline rail
// ---------------------------------------------------------------------------

const dotColor: Record<TaskEvent["kind"], string> = {
  created: "bg-blue-500",
  project_rule_created: "bg-brand-500",
  status_changed: "bg-indigo-500",
  completed: "bg-green-500",
  reopened: "bg-amber-500",
  field_changed: "bg-gray-400",
  assigned: "bg-brand-500",
  unassigned: "bg-gray-400",
  deleted: "bg-red-500",
};

// ---------------------------------------------------------------------------
// Row
// ---------------------------------------------------------------------------

interface Props extends ValueMaps {
  event: TaskEvent;
  /** When true, render the (clickable) task title. Omit inside a single-task
   *  view (the drawer's «История»), where the title is redundant. */
  showTaskTitle?: boolean;
  /** Click handler for the task title (e.g. navigate to the board). */
  onTaskClick?: (taskId: string) => void;
}

export function TaskEventRow({
  event,
  showTaskTitle = false,
  onTaskClick,
  ...valueMaps
}: Props) {
  const relative = useRelativeTime();
  const sentence = useActionSentence();
  const isCompleted = event.kind === "completed";

  const actorName = event.actor_name; // null → «Система» handled below.

  return (
    <li className="flex items-start gap-3">
      {/* Timeline marker */}
      <span className="mt-1.5 flex flex-shrink-0 flex-col items-center">
        <span
          className={clsx("qf-event-dot h-2 w-2 rounded-full", dotColor[event.kind])}
          aria-hidden="true"
        />
      </span>

      {/* Body */}
      <div
        className={clsx(
          "min-w-0 flex-1 rounded-md px-2 py-1.5",
          isCompleted && "bg-green-50 ring-1 ring-green-100",
        )}
      >
        <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-sm leading-snug">
          <ActorName name={actorName} />
          <ActorBadge kind={event.actor_kind} />
          <span className={clsx("text-gray-600", isCompleted && "font-medium text-green-700")}>
            {sentence(event, valueMaps)}
          </span>
        </div>

        {/* Task title (Journal feed only) */}
        {showTaskTitle && (
          <div className="mt-0.5">
            {onTaskClick ? (
              <button
                type="button"
                onClick={() => onTaskClick(event.task_id)}
                className="max-w-full truncate text-left text-xs font-medium text-brand-600 hover:text-brand-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                title={event.task_title}
              >
                {event.task_title}
              </button>
            ) : (
              <span className="text-xs font-medium text-gray-700">{event.task_title}</span>
            )}
          </div>
        )}

        {/* Relative timestamp */}
        <time
          className="mt-0.5 block text-xs text-gray-400"
          dateTime={event.created_at}
          title={event.created_at}
        >
          {relative(event.created_at)}
        </time>
      </div>
    </li>
  );
}

/** Renders the actor display name, or a localized «Система» when null. */
function ActorName({ name }: { name: string | null }) {
  const t = useT();
  return (
    <span className="font-semibold text-gray-900">
      {name ?? t("journal.system")}
    </span>
  );
}
