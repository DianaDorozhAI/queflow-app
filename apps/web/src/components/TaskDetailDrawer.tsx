// Drawer that opens when a board card is clicked.
// Shows task details + AgentSession state badge + activity timeline.
// In edit mode it's a full Jira-like issue editor: title, description,
// priority, status, due_date, assignee, area, and the task-type's custom
// fields. Also supports soft-deleting the task (two-click confirm).
// Gracefully degrades when the backend does not yet return session/activities.

import { useEffect, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { Link } from "react-router-dom";
import {
  taskDetail,
  tasks,
  products,
  members,
  companies,
  comments as commentsApi,
  ApiError,
  type ActivityType,
  type SessionState,
  type Priority,
  type Field,
  type PatchTaskPayload,
  type Task,
  type Status,
  type Member,
} from "../lib/api";
import { qk } from "../lib/queryKeys";
import { crmPath } from "../lib/crm";
import { isEmbedded } from "../lib/embed";
import { sprints as sprintsApi } from "../lib/api";
import { areaPathLabel, flattenAreas } from "../lib/areaUtils";
import { sprintTone } from "../lib/sprints";
import { statusLabel, taskTypeLabel } from "../lib/statusLabels";
import { taskProject, taskProjects } from "../lib/projects";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import type { TranslationKey } from "../locales/en";
import { LoadingState, ErrorState, EmptyState } from "./ui/StateViews";
import { AssigneeChip } from "./AssigneeChip";
import { Attachments } from "./Attachments";
import { CommentComposer } from "./CommentComposer";
import { CommentAttachments } from "./CommentAttachments";
import { MentionTextarea } from "./MentionTextarea";
import { MentionText } from "../lib/mentions";
import { CopyableId } from "./CopyableId";
import { CreateTaskModal } from "./CreateTaskModal";
import { TaskEventRow } from "./TaskEventRow";
import { TaskFieldRenderer } from "./TaskFieldRenderer";
import { TaskAiWorkflow } from "./TaskAiWorkflow";
import { TaskGitHub } from "./TaskGitHub";
import { ProjectField } from "./ProjectField";
import { Button } from "./ui/Button";
import { Input } from "./ui/Input";
import { Select } from "./ui/Select";

// ---------------------------------------------------------------------------
// Session state badge
// ---------------------------------------------------------------------------

const sessionStateStyles: Record<SessionState, string> = {
  pending: "bg-gray-100 text-gray-500",
  active: "qf-drawer-agent",
  awaiting_input: "qf-drawer-warning",
  done: "bg-gray-100 text-gray-500",
  error: "bg-red-100 text-red-600",
  stale: "qf-drawer-warning",
};

const sessionStateDotColors: Record<SessionState, string> = {
  pending: "bg-gray-400",
  active: "qf-drawer-dot-agent",
  awaiting_input: "qf-drawer-dot-warning",
  done: "bg-gray-400",
  error: "bg-red-500",
  stale: "qf-drawer-dot-warning",
};

function SessionBadge({ state }: { state: SessionState }) {
  const t = useT();
  const labelKey = `session.${state}` as TranslationKey;

  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium",
        sessionStateStyles[state],
      )}
    >
      <span
        className={clsx("h-1.5 w-1.5 rounded-full", sessionStateDotColors[state])}
        aria-hidden="true"
      />
      {t(labelKey)}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Activity timeline
// ---------------------------------------------------------------------------

interface ActivityIconProps {
  type: ActivityType;
}

const activityIconPaths: Record<ActivityType, string> = {
  thought:
    "M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z",
  action:
    "M13 10V3L4 14h7v7l9-11h-7z",
  progress:
    "M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z",
  elicitation:
    "M8.228 9c.549-1.165 2.03-2 3.772-2 2.21 0 4 1.343 4 3 0 1.4-1.278 2.575-3.006 2.907-.542.104-.994.54-.994 1.093m0 3h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z",
  response:
    "M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z",
  blocker:
    "M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z",
  error:
    "M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z",
};

const activityIconColors: Record<ActivityType, string> = {
  thought: "qf-drawer-agent",
  action: "text-brand-600 bg-brand-50",
  progress: "qf-drawer-agent",
  elicitation: "qf-drawer-warning",
  response: "qf-drawer-agent",
  blocker: "text-red-500 bg-red-50",
  error: "text-red-600 bg-red-50",
};

function ActivityIcon({ type }: ActivityIconProps) {
  return (
    <span
      className={clsx(
        "flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full",
        activityIconColors[type],
      )}
      aria-hidden="true"
    >
      <svg className="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d={activityIconPaths[type]} />
      </svg>
    </span>
  );
}

function formatTimestamp(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

// ---------------------------------------------------------------------------
// Process children list (for process / "epic" tasks)
// ---------------------------------------------------------------------------

function ChildStatusChip({ status }: { status?: Status }) {
  const isDone = status?.category === "completed";
  return (
    <span
      className={clsx(
        "inline-flex flex-shrink-0 items-center rounded-full px-2 py-0.5 text-xs font-medium",
        isDone ? "qf-drawer-agent" : "bg-gray-100 text-gray-500",
      )}
    >
      {status?.name ?? "—"}
    </span>
  );
}

function ProcessChildren({
  children,
  statuses,
  members: memberList,
  isLoading,
  isError,
  onRetry,
  onOpenTask,
  onAddSubtask,
  onRemoveChild,
  removingId,
}: {
  children: Task[];
  statuses: Status[];
  members: Member[];
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
  onOpenTask?: (taskId: string) => void;
  onAddSubtask: () => void;
  onRemoveChild: (childId: string) => void;
  /** id of the child whose «Убрать из процесса» request is in flight. */
  removingId: string | null;
}) {
  const t = useT();
  const statusById = new Map(statuses.map((s) => [s.id, s]));
  const memberById = new Map(memberList.map((m) => [m.id, m]));
  // N/M done — completed children over total (category === "completed").
  const total = children.length;
  const done = children.filter(
    (c) => statusById.get(c.status)?.category === "completed",
  ).length;

  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-2">
        <h4 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-gray-400">
          {t("process.subtasks")}
          {total > 0 && (
            <span className="rounded-full bg-gray-100 px-1.5 py-0.5 text-xs font-medium normal-case text-gray-500">
              {t("process.doneCount", { done, total })}
            </span>
          )}
        </h4>
        <Button variant="secondary" size="sm" onClick={onAddSubtask}>
          + {t("process.addSubtask")}
        </Button>
      </div>

      {isLoading ? (
        <LoadingState message={t("process.loadingSubtasks")} />
      ) : isError ? (
        <ErrorState message={t("process.failedSubtasks")} onRetry={onRetry} />
      ) : children.length === 0 ? (
        <EmptyState message={t("process.noSubtasks")} />
      ) : (
        <ul className="flex flex-col gap-1.5">
          {children.map((child) => {
            const assignee = child.assignee_id ? memberById.get(child.assignee_id) : undefined;
            return (
              <li
                key={child.id}
                className="flex items-center gap-2 rounded-md border border-gray-200 px-3 py-2"
              >
                <button
                  type="button"
                  onClick={() => onOpenTask?.(child.id)}
                  disabled={!onOpenTask}
                  className={clsx(
                    "flex min-w-0 flex-1 flex-col items-start gap-0.5 text-left",
                    onOpenTask
                      ? "rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                      : "cursor-default",
                  )}
                >
                  <span className="w-full truncate text-sm text-gray-700">{child.title}</span>
                  <span className="truncate text-xs text-gray-400">
                    {assignee?.display_name ?? t("process.unassigned")}
                  </span>
                </button>
                <ChildStatusChip status={statusById.get(child.status)} />
                <button
                  type="button"
                  onClick={() => onRemoveChild(child.id)}
                  disabled={removingId === child.id}
                  title={t("process.removeFromProcess")}
                  aria-label={t("process.removeFromProcess")}
                  className="flex-shrink-0 rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-red-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-50"
                >
                  <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Priority helpers
// ---------------------------------------------------------------------------

const PRIORITIES: Priority[] = ["low", "medium", "high"];

const priorityKeyMap: Record<Priority, TranslationKey> = {
  low: "priority.low",
  medium: "priority.medium",
  high: "priority.high",
};

// Custom-field types that hold data the drawer can PATCH back as JSON.
// We deliberately skip the structural pickers (area_picker / assignee_picker —
// handled by the dedicated Area / Assignee selects below), `instructions`
// (no data), and `file_upload` (binary — uploaded via the Attachments UI, not
// PATCHed as JSON).
const DATA_FIELD_TYPES = new Set<Field["type"]>([
  "text",
  "long_text",
  "dropdown",
  "checkboxes",
  "date",
]);

// ---------------------------------------------------------------------------
// Drawer
// ---------------------------------------------------------------------------

interface Props {
  taskId: string | null;
  onClose: () => void;
  /** Open another task in the drawer (used by the «Задачи процесса» child rows).
   *  Reuses the board's open mechanism (setSelectedTaskId). */
  onOpenTask?: (taskId: string) => void;
  onOpenContext?: () => void;
}

export function TaskDetailDrawer({ taskId, onClose, onOpenTask, onOpenContext }: Props) {
  const isOpen = taskId !== null;
  const t = useT();
  const queryClient = useQueryClient();
  const { member: me } = useAuth();

  // ── edit-mode state ───────────────────────────────────────────────────────
  const [editMode, setEditMode] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  // Members newly @-tagged in the description during this edit (notified on save).
  const [editDescMentions, setEditDescMentions] = useState<string[]>([]);
  const [editPriority, setEditPriority] = useState<Priority>("medium");
  const [editStatus, setEditStatus] = useState("");
  const [editDueDate, setEditDueDate] = useState("");
  const [editAssigneeId, setEditAssigneeId] = useState("");
  const [editAreaId, setEditAreaId] = useState("");
  const [editParentId, setEditParentId] = useState("");
  const [editSprintId, setEditSprintId] = useState("");
  const [editStartDate, setEditStartDate] = useState("");
  const [editEstimate, setEditEstimate] = useState("");
  const [editCompanyId, setEditCompanyId] = useState("");
  const [editCustomFields, setEditCustomFields] = useState<Record<string, unknown>>({});
  const [saveError, setSaveError] = useState<string | null>(null);

  // ── delete confirm state ──────────────────────────────────────────────────
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  // ── process-children state (only meaningful when the task is a process) ─────
  // «+ Добавить подзадачу» modal + the id of the child whose «Убрать из
  // процесса» request is in flight. Declared up here so the reset effect below
  // can clear them when a different task is opened.
  const [addSubtaskOpen, setAddSubtaskOpen] = useState(false);
  const [removingChildId, setRemovingChildId] = useState<string | null>(null);

  // Reset transient UI state whenever a different task is opened (the drawer is
  // never unmounted between tasks — taskId just toggles), so edit/delete state
  // never bleeds from one task into another.
  useEffect(() => {
    setEditMode(false);
    setSaveError(null);
    setConfirmDelete(false);
    setDeleteError(null);
    setAddSubtaskOpen(false);
    setRemovingChildId(null);
  }, [taskId]);

  // ── task detail query ─────────────────────────────────────────────────────
  const detailQuery = useQuery({
    queryKey: qk.taskDetail(taskId ?? ""),
    queryFn: () => taskDetail.get(taskId!),
    enabled: !!taskId,
  });

  // ── ancillary queries for view-mode localisation & edit pickers ────────────
  const productId = detailQuery.data?.task.product_id ?? "";

  const statusesQuery = useQuery({
    queryKey: qk.statuses(productId),
    queryFn: () => products.statuses(productId),
    enabled: !!productId,
  });
  // Status id → localized name, for the «История» log (so a status event reads
  // «В работе», not the raw «in_progress»).
  const statusNames: Record<string, string> = {};
  for (const s of statusesQuery.data ?? []) statusNames[s.id] = statusLabel(s, t);

  const taskTypesQuery = useQuery({
    queryKey: qk.taskTypes(productId),
    queryFn: () => products.taskTypes(productId),
    enabled: !!productId,
  });

  const areasQuery = useQuery({
    queryKey: qk.areas(productId),
    queryFn: () => products.areas(productId),
    enabled: !!productId,
  });

  const membersQuery = useQuery({
    queryKey: qk.members(),
    queryFn: () => members.list(),
    enabled: isOpen,
  });

  // CRM companies (synced RIQ clients) for the «Client / DB» picker + view-mode
  // name resolution. Dedupes against CrmPage / board cards via qk.companies().
  const companiesQuery = useQuery({
    queryKey: qk.companies(),
    queryFn: () => companies.list(),
    enabled: isOpen && isEmbedded(),
  });

  // All product tasks — to offer the «входит в процесс» picker for a normal
  // task (the list of processes it can join). A process's own children are
  // fetched separately via childrenQuery below. Dedupes against the board query.
  const allTasksQuery = useQuery({
    queryKey: qk.tasks(productId),
    queryFn: () => tasks.list({ product_id: productId }),
    enabled: !!productId,
  });

  // Per-task audit log («История») — every change to THIS task, newest-first.
  const eventsQuery = useQuery({
    queryKey: qk.taskEvents(taskId ?? ""),
    queryFn: () => tasks.events(taskId!),
    enabled: !!taskId,
  });

  // ── comments (discussion thread — separate from description/activity) ─────
  const commentsQuery = useQuery({
    queryKey: qk.taskComments(taskId ?? ""),
    queryFn: () => commentsApi.list(taskId!),
    enabled: !!taskId,
    // Live thread: while the drawer is open, poll so an agent's reply (or a
    // teammate's message) appears without a manual refresh. A disabled query
    // (drawer closed → taskId null) doesn't poll. Deploy-safe on serverless —
    // no long-lived connection (chosen over WebSocket for exactly that reason).
    refetchInterval: 4000,
    refetchOnWindowFocus: true,
  });

  const addCommentMutation = useMutation({
    mutationFn: async ({ taskId, body, mentionedIds, files, commentId }: {
      taskId: string;
      body: string;
      mentionedIds: string[];
      files: File[];
      commentId: string | null;
    }) => {
      const id = commentId ?? (await commentsApi.create(taskId, body, mentionedIds)).id;
      const failedFiles: File[] = [];
      for (const file of files) {
        try {
          await commentsApi.uploadAttachment(taskId, id, file);
        } catch {
          failedFiles.push(file);
        }
      }
      return { commentId: id, failedFiles };
    },
    onSuccess: (_result, { taskId }) => {
      void queryClient.invalidateQueries({ queryKey: qk.taskComments(taskId) });
    },
  });

  const removeCommentMutation = useMutation({
    mutationFn: (commentId: string) => commentsApi.delete(taskId!, commentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.taskComments(taskId!) });
    },
  });

  // Data-only custom fields for the current task type (skip pickers/instructions/files).
  const currentType = taskTypesQuery.data?.find(
    (tt) => tt.key === detailQuery.data?.task.type_key,
  );
  const dataFields = (currentType?.create_fields ?? []).filter(
    (f) => DATA_FIELD_TYPES.has(f.type) && f.key,
  );

  // ── process grouping ──────────────────────────────────────────────────────
  const currentTask = detailQuery.data?.task;
  const isProcess = currentTask?.type_key === "process";
  // Candidate processes to join — exclude self (a process can't be its own parent).
  const processOptions = (allTasksQuery.data ?? []).filter(
    (tk) => tk.type_key === "process" && tk.id !== currentTask?.id,
  );
  const resolvedParentName = processOptions.find((process) => process.id === currentTask?.parent_id)?.title;

  // Sprints of this task's product, for the "Sprint" picker.
  const sprintsQuery = useQuery({
    queryKey: currentTask ? qk.sprints(currentTask.product_id) : ["noop"],
    queryFn: () => sprintsApi.list({ product_id: currentTask!.product_id }),
    enabled: !!currentTask,
  });
  const sprintOptions = sprintsQuery.data ?? [];

  // Children of THIS process — fetched directly via GET /tasks?parent_id=…
  // (only when the opened task is a process). Kept on its own query key so the
  // «+ Добавить подзадачу» / «Убрать из процесса» flows can refetch in isolation.
  const childrenQuery = useQuery({
    queryKey: qk.processChildren(currentTask?.id ?? ""),
    queryFn: () => tasks.list({ parent_id: currentTask!.id }),
    enabled: !!currentTask && isProcess,
  });
  const childTasks = childrenQuery.data ?? [];

  // «Убрать из процесса» — clears a child's parent_id, then refetches the list.
  const removeChildMutation = useMutation({
    mutationFn: (childId: string) => tasks.patch(childId, { parent_id: null }),
    onMutate: (childId) => setRemovingChildId(childId),
    onSuccess: () => {
      if (currentTask) {
        queryClient.invalidateQueries({ queryKey: qk.processChildren(currentTask.id) });
      }
      // The removed task's own detail + the board both change (badge counts).
      queryClient.invalidateQueries({ queryKey: qk.tasks(productId) });
    },
    onSettled: () => setRemovingChildId(null),
  });

  // ── patch mutation ────────────────────────────────────────────────────────
  const patchMutation = useMutation({
    mutationFn: () => {
      const body: PatchTaskPayload = {
        title: editTitle,
        description: editDescription || undefined,
        priority: editPriority,
        status: editStatus || undefined,
        // Null explicitly clears the due date; undefined would be stripped by
        // JSON.stringify and silently keep the old value.
        due_date: editDueDate || null,
        assignee_id: editAssigneeId || null,
        area_id: editAreaId || null,
        // CRM client/company link — universal field. Null clears.
        company_id: isEmbedded() ? editCompanyId || null : undefined,
        // Planning fields. Empty means "not set" and is sent as null — the
        // roadmap distinguishes that from a date, and capacity math counts an
        // unestimated task separately rather than as zero hours.
        sprint_id: editSprintId || null,
        start_date: editStartDate || null,
        estimate_hours: editEstimate.trim() || null,
      };
      // Process membership is editable only for non-process tasks. Null clears.
      if (!isProcess) {
        body.parent_id = editParentId || null;
      }
      const project = taskProject(editCustomFields);
      if (dataFields.length > 0 || project !== taskProject(currentTask?.custom_fields)) {
        const fields = { ...editCustomFields };
        if (project) fields.project = project;
        else delete fields.project;
        body.custom_fields = fields;
      }
      // Ping members newly @-tagged in the description (backend dedups against
      // the old description so re-saving doesn't re-notify).
      if (editDescMentions.length > 0) {
        body.mentioned_member_ids = editDescMentions;
      }
      return tasks.patch(taskId!, body);
    },
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: qk.taskDetail(taskId!) });
      queryClient.invalidateQueries({ queryKey: qk.tasks(productId) });
      if (currentTask?.company_id) queryClient.invalidateQueries({ queryKey: qk.companyTasks(currentTask.company_id) });
      if (saved.company_id && saved.company_id !== currentTask?.company_id) {
        queryClient.invalidateQueries({ queryKey: qk.companyTasks(saved.company_id) });
      }
      if (saved.deal_id) queryClient.invalidateQueries({ queryKey: qk.dealTasks(saved.deal_id) });
      // Refresh the audit log («История») — the edit produced new events.
      queryClient.invalidateQueries({ queryKey: qk.taskEvents(taskId!) });
      setEditMode(false);
      setSaveError(null);
    },
    onError: (err) => {
      setSaveError(err instanceof ApiError ? err.message : t("drawer.failedTask"));
    },
  });

  // ── delete mutation ───────────────────────────────────────────────────────
  const deleteMutation = useMutation({
    mutationFn: () => tasks.delete(taskId!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.tasks(productId) });
      if (currentTask?.company_id) queryClient.invalidateQueries({ queryKey: qk.companyTasks(currentTask.company_id) });
      if (currentTask?.deal_id) queryClient.invalidateQueries({ queryKey: qk.dealTasks(currentTask.deal_id) });
      setConfirmDelete(false);
      setDeleteError(null);
      onClose();
    },
    onError: (err) => {
      setDeleteError(err instanceof ApiError ? err.message : t("drawer.failedDelete"));
    },
  });

  // ── enter / exit edit mode ────────────────────────────────────────────────
  function enterEdit() {
    const task = detailQuery.data?.task;
    if (!task) return;
    setEditTitle(task.title);
    setEditDescription(task.description ?? "");
    setEditDescMentions([]); // only newly-tagged members count for notification
    setEditPriority(task.priority);
    setEditStatus(task.status);
    setEditDueDate(task.due_date ?? "");
    setEditAssigneeId(task.assignee_id ?? "");
    setEditAreaId(task.area_id ?? "");
    setEditParentId(task.parent_id ?? "");
    setEditSprintId(task.sprint_id ?? "");
    setEditStartDate(task.start_date ?? "");
    setEditEstimate(task.estimate_hours ?? "");
    setEditCompanyId(task.company_id ?? "");
    setEditCustomFields({ ...(task.custom_fields ?? {}) });
    setSaveError(null);
    setEditMode(true);
  }

  function cancelEdit() {
    setEditMode(false);
    setSaveError(null);
  }

  // Update a single custom field; area_id/assignee_id routed by TaskFieldRenderer
  // are ignored here (those are owned by the dedicated selects), but data fields
  // (text/long_text/dropdown/checkboxes/date) flow through.
  const handleCustomFieldChange = (key: string, value: unknown) => {
    if (key === "area_id" || key === "assignee_id") return;
    setEditCustomFields((prev) => ({ ...prev, [key]: value }));
  };

  if (!isOpen) return null;

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 z-40 bg-black/30"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Drawer panel */}
      <div
        className="qf-task-drawer fixed z-50 flex flex-col shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-label={t("drawer.title")}
      >
        {/* Header */}
        <div className="qf-drawer-header">
          <h2 className="text-base font-semibold text-gray-900">{t("drawer.title")}</h2>
          <button
            onClick={onClose}
            className="qf-drawer-close"
            aria-label={t("drawer.close")}
          >
            <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Body */}
        <div className="qf-drawer-body">
          {detailQuery.isLoading && <LoadingState message={t("drawer.loadingTask")} />}

          {detailQuery.isError && (
            <ErrorState
              message={
                detailQuery.error instanceof ApiError
                  ? detailQuery.error.message
                  : t("drawer.failedTask")
              }
              onRetry={() => detailQuery.refetch()}
            />
          )}

          {detailQuery.isSuccess && (() => {
            const { task, session, activities, attachments: attachmentItems } = detailQuery.data;

            // Resolve display names for view mode
            const resolvedTypeName = taskTypeLabel(
              task.type_key,
              taskTypesQuery.data?.find((tt) => tt.key === task.type_key)?.name ?? task.type_key,
              t,
            );
            const taskStatus = statusesQuery.data?.find((s) => s.id === task.status);
            const resolvedStatusName = taskStatus ? statusLabel(taskStatus, t) : task.status;
            const sprint = sprintOptions.find((s) => s.id === task.sprint_id);
            const sprintNames = Object.fromEntries(sprintOptions.map((option) => [option.id, option.name]));
            const project = taskProject(task.custom_fields);
            const resolvedPriorityLabel = t(priorityKeyMap[task.priority]);
            const resolvedAssigneeName = task.assignee_id
              ? membersQuery.data?.find((m) => m.id === task.assignee_id)?.display_name ??
                task.assignee_id
              : t("drawer.unassigned");
            const flatAreas = flattenAreas(areasQuery.data ?? [], t);
            // Id → name maps so the «История» log reads area/company changes as
            // names, not raw UUIDs.
            const areaNames = Object.fromEntries(flatAreas.map((a) => [a.id, a.label]));
            const companyNames = Object.fromEntries(
              (companiesQuery.data ?? []).map((c) => [c.id, c.name]),
            );
            const resolvedAreaName =
              task.area_path ? areaPathLabel(task.area_path, t) :
              (task.area_id
                ? flatAreas.find((a) => a.id === task.area_id)?.label ?? task.area_id
                : t("drawer.noArea"));
            const resolvedClientName = companiesQuery.data?.find((c) => c.id === task.company_id)?.name;
            const resolvedReporterName = task.reporter_id
              ? membersQuery.data?.find((m) => m.id === task.reporter_id)?.display_name ??
                task.reporter_id
              : "—";
            const membersById = new Map((membersQuery.data ?? []).map((m) => [m.id, m]));
            // Display names drive the @-mention highlighting in comment bodies.
            const memberNames = (membersQuery.data ?? []).map((m) => m.display_name);

            return (
              <div className="flex flex-col gap-5">
                {/* Task title + meta + edit button */}
                <div className={editMode ? "qf-task-details" : "qf-task-hero"} data-sprint-tone={sprintTone(task.sprint_id)}>
                  {editMode ? (
                    /* ── EDIT MODE ────────────────────────────────────────── */
                    <div className="flex flex-col gap-4">
                      <Input
                        label={t("drawer.fieldTitle")}
                        required
                        type="text"
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                      />

                      <div className="flex flex-col gap-1">
                        <label className="text-sm font-medium text-gray-700">
                          {t("drawer.fieldDescription")}
                        </label>
                        <MentionTextarea
                          value={editDescription}
                          onChange={(v, ids) => {
                            setEditDescription(v);
                            setEditDescMentions(ids);
                          }}
                          members={membersQuery.data ?? []}
                          rows={4}
                          className="block min-h-[80px] w-full resize-y rounded-2xl border border-gray-300 bg-white px-3 py-2 text-sm placeholder:text-gray-400 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500"
                        />
                      </div>

                      <Select
                        label={t("drawer.fieldStatus")}
                        value={editStatus}
                        onChange={(e) => setEditStatus(e.target.value)}
                      >
                        {(statusesQuery.data ?? []).map((s) => (
                          <option key={s.id} value={s.id}>
                            {statusLabel(s, t)}
                          </option>
                        ))}
                      </Select>

                      <Select
                        label={t("drawer.fieldPriority")}
                        value={editPriority}
                        onChange={(e) => setEditPriority(e.target.value as Priority)}
                      >
                        {PRIORITIES.map((p) => (
                          <option key={p} value={p}>
                            {t(priorityKeyMap[p])}
                          </option>
                        ))}
                      </Select>

                      {/* Assignee — workspace members + an explicit unassigned option */}
                      <Select
                        label={t("drawer.fieldAssignee")}
                        value={editAssigneeId}
                        onChange={(e) => setEditAssigneeId(e.target.value)}
                      >
                        <option value="">{t("drawer.unassigned")}</option>
                        {(membersQuery.data ?? []).map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.display_name} (
                            {m.kind === "agent" ? t("assignee.kindAgent") : t("assignee.kindHuman")})
                          </option>
                        ))}
                      </Select>

                      {/* Area — flattened area tree + an explicit no-area option */}
                      <Select
                        label={t("drawer.fieldArea")}
                        value={editAreaId}
                        onChange={(e) => setEditAreaId(e.target.value)}
                      >
                        <option value="">{t("drawer.noArea")}</option>
                        {flatAreas.map((a) => (
                          <option key={a.id} value={a.id}>
                            {"—".repeat(a.depth)} {a.label}
                          </option>
                        ))}
                      </Select>

                      {/* Client / DB — universal CRM company link. Null clears. */}
                      {isEmbedded() && <Select
                        label={t("task.client")}
                        value={editCompanyId}
                        onChange={(e) => setEditCompanyId(e.target.value)}
                      >
                        <option value="">{t("task.noClient")}</option>
                        {(companiesQuery.data ?? []).map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </Select>}

                      <ProjectField
                        value={typeof editCustomFields.project === "string" ? editCustomFields.project : ""}
                        options={taskProjects(allTasksQuery.data ?? [])}
                        onChange={(value) => handleCustomFieldChange("project", value)}
                      />

                      {/* Process membership — only for non-process tasks. */}
                      {!isProcess && (
                        <Select
                          label={t("process.inProcess")}
                          value={editParentId}
                          onChange={(e) => setEditParentId(e.target.value)}
                        >
                          <option value="">{t("process.none")}</option>
                          {processOptions.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.title}
                            </option>
                          ))}
                        </Select>
                      )}

                      <Select
                        label={t("sprint.field")}
                        value={editSprintId}
                        onChange={(e) => setEditSprintId(e.target.value)}
                      >
                        <option value="">{t("sprint.fieldNone")}</option>
                        {sprintOptions.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </Select>

                      <div className="grid grid-cols-2 gap-3">
                        <Input
                          label={t("sprint.startDate")}
                          type="date"
                          value={editStartDate}
                          onChange={(e) => setEditStartDate(e.target.value)}
                        />
                        <Input
                          label={t("drawer.fieldDueDate")}
                          type="date"
                          value={editDueDate}
                          onChange={(e) => setEditDueDate(e.target.value)}
                        />
                      </div>

                      <Input
                        label={t("sprint.estimate")}
                        type="number"
                        min="0"
                        step="0.5"
                        value={editEstimate}
                        onChange={(e) => setEditEstimate(e.target.value)}
                        placeholder={t("sprint.estimateHint")}
                      />

                      {/* Task-type custom data fields, pre-filled from custom_fields */}
                      {dataFields.map((field, idx) => (
                        <TaskFieldRenderer
                          key={field.key ?? field.type + idx}
                          field={field}
                          value={field.key ? editCustomFields[field.key] : undefined}
                          onChange={handleCustomFieldChange}
                          areas={areasQuery.data ?? []}
                          members={membersQuery.data ?? []}
                        />
                      ))}

                      {saveError && (
                        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">
                          {saveError}
                        </p>
                      )}

                      <div className="flex gap-2">
                        <Button
                          variant="primary"
                          size="sm"
                          loading={patchMutation.isPending}
                          disabled={!editTitle.trim()}
                          onClick={() => patchMutation.mutate()}
                        >
                          {patchMutation.isPending ? t("drawer.saving") : t("drawer.save")}
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={patchMutation.isPending}
                          onClick={cancelEdit}
                        >
                          {t("drawer.cancel")}
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="qf-task-hero-top">
                        <div className="qf-card-tags">
                          {sprint && <span className="qf-sprint-tag">{sprint.name}</span>}
                          <span>{resolvedStatusName}</span>
                        </div>
                        <Button variant="secondary" size="sm" onClick={enterEdit}>
                          {t("drawer.edit")}
                        </Button>
                      </div>
                      <h3>{task.title}</h3>
                      <div className="qf-card-tags">
                        <span className="qf-priority-tag" data-priority={task.priority}>{resolvedPriorityLabel}</span>
                        <span>{resolvedTypeName}</span>
                        {project && <span title={t("board.filterProject")}>{project}</span>}
                        <CopyableId id={task.id} />
                      </div>
                    </>
                  )}
                </div>

                {!editMode && (
                  <section className="qf-task-details" aria-label={t("drawer.details")}>
                    {task.description && (
                      <>
                        <h4>{t("drawer.fieldDescription")}</h4>
                        <p>{task.description}</p>
                      </>
                    )}
                    <dl>
                      <div><dt>{t("drawer.fieldAssignee")}</dt><dd>{resolvedAssigneeName}</dd></div>
                      <div><dt>{t("drawer.reporter")}</dt><dd>{resolvedReporterName}</dd></div>
                      {task.due_date && (
                        <div><dt>{t("createTask.dueDate")}</dt><dd><time dateTime={task.due_date}>{task.due_date}</time></dd></div>
                      )}
                      {(task.area_id || task.area_path) && <div><dt>{t("drawer.fieldArea")}</dt><dd>{resolvedAreaName}</dd></div>}
                      {task.company_id && resolvedClientName && <div>
                        <dt>{t("task.client")}</dt>
                        <dd><Link className="qf-crm-record-name" to={crmPath("companies", task.company_id)}>{resolvedClientName}</Link></dd>
                      </div>}
                      {!isProcess && task.parent_id && (
                        <div>
                          <dt>{t("process.inProcess")}</dt>
                          <dd>{onOpenTask && resolvedParentName ? <button type="button"
                            className="qf-context-link text-left" onClick={() => onOpenTask(task.parent_id!)}>
                            {resolvedParentName}
                          </button> : resolvedParentName ?? "—"}</dd>
                        </div>
                      )}
                    </dl>
                  </section>
                )}

                {!editMode && <TaskGitHub key={`github-${task.id}`} taskId={task.id} productId={task.product_id}
                  onOpenTask={onOpenTask} />}
                {!editMode && <TaskAiWorkflow key={task.id} task={task} onOpenTask={onOpenTask}
                  onOpenContext={onOpenContext} />}

                {/* Process children — only for process ("epic") tasks. */}
                {isProcess && (
                  <ProcessChildren
                    children={childTasks}
                    statuses={statusesQuery.data ?? []}
                    members={membersQuery.data ?? []}
                    isLoading={childrenQuery.isLoading}
                    isError={childrenQuery.isError}
                    onRetry={() => childrenQuery.refetch()}
                    onOpenTask={onOpenTask}
                    onAddSubtask={() => setAddSubtaskOpen(true)}
                    onRemoveChild={(childId) => removeChildMutation.mutate(childId)}
                    removingId={removingChildId}
                  />
                )}

                {/* Attachments (screenshots agents can read via vision) */}
                <Attachments taskId={task.id} productId={task.product_id} items={attachmentItems} />

                {/* Comment thread — discussion lives here, not in the description */}
                <div>
                  <h4 className="mb-3 text-xs font-semibold uppercase tracking-wide text-gray-400">
                    {t("comments.title")}
                  </h4>

                  {/* When the task is assigned to an agent, tell the human the
                      agent participates in this very thread (reads it + can
                      reply via the agent API / MCP `post_message`). */}
                  {(() => {
                    const assignee = task.assignee_id
                      ? membersById.get(task.assignee_id)
                      : undefined;
                    if (assignee?.kind !== "agent") return null;
                    return (
                      <p className="-mt-2 mb-3 flex items-center gap-1 text-xs text-purple-600">
                        <span aria-hidden="true">💬</span>
                        {t("comments.agentInThread", { name: assignee.display_name })}
                      </p>
                    );
                  })()}

                  {commentsQuery.isLoading ? (
                    <LoadingState message={t("state.loading")} />
                  ) : commentsQuery.isError ? (
                    <ErrorState
                      message={t("comments.failedLoad")}
                      onRetry={() => commentsQuery.refetch()}
                    />
                  ) : (
                    <>
                      {(commentsQuery.data ?? []).length === 0 ? (
                        <EmptyState message={t("comments.empty")} />
                      ) : (
                        <ol className="flex flex-col gap-2">
                          {(commentsQuery.data ?? []).map((c) => {
                            // Agent-authored messages get an accent bubble so the
                            // thread reads as a human ↔ agent conversation, not a
                            // flat comment list.
                            const isAgentMsg = c.author_id
                              ? membersById.get(c.author_id)?.kind === "agent"
                              : false;
                            return (
                            <li
                              key={c.id}
                              className={clsx(
                                "rounded-lg px-3 py-2",
                                isAgentMsg
                                  ? "border-l-2 border-brand-400 qf-drawer-agent"
                                  : "bg-gray-50",
                              )}
                            >
                              <div className="flex items-center justify-between gap-2">
                                {c.author_id ? (
                                  <AssigneeChip memberId={c.author_id} membersById={membersById} />
                                ) : (
                                  <span className="text-xs text-gray-400">—</span>
                                )}
                                <div className="flex items-center gap-1">
                                  <span className="text-xs text-gray-400">
                                    {formatTimestamp(c.created_at)}
                                  </span>
                                  {me && c.author_id === me.id && (
                                    <button
                                      onClick={() => removeCommentMutation.mutate(c.id)}
                                      disabled={removeCommentMutation.isPending}
                                      title={t("comments.delete")}
                                      aria-label={t("comments.delete")}
                                      className="rounded p-0.5 text-gray-300 hover:bg-gray-200 hover:text-gray-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                                    >
                                      <svg className="h-3 w-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                                      </svg>
                                    </button>
                                  )}
                                </div>
                              </div>
                              <p className="mt-1 whitespace-pre-wrap break-words text-sm text-gray-700">
                                <MentionText text={c.body} names={memberNames} />
                              </p>
                              <CommentAttachments
                                taskId={task.id}
                                commentId={c.id}
                                items={c.attachments ?? []}
                              />
                            </li>
                            );
                          })}
                        </ol>
                      )}

                      <>
                        <CommentComposer
                          key={taskId ?? ""}
                          members={membersQuery.data ?? []}
                          submitting={addCommentMutation.isPending && addCommentMutation.variables?.taskId === taskId}
                          onSubmit={(data) => addCommentMutation.mutateAsync({ ...data, taskId: taskId! })}
                        />
                        {addCommentMutation.isError && addCommentMutation.variables?.taskId === taskId && (
                          <p className="mt-1 text-xs text-red-600">{t("comments.failedPost")}</p>
                        )}
                      </>
                    </>
                  )}
                </div>

                {/* Agent session badge (only when there is a session) */}
                {session && (
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-gray-500">{t("drawer.agentSession")}</span>
                    <SessionBadge state={session.state} />
                  </div>
                )}

                {/* Activity timeline */}
                <div>
                  <h4 className="mb-3 text-xs font-semibold uppercase tracking-wide text-gray-400">
                    {t("drawer.activity")}
                  </h4>

                  {activities.length === 0 ? (
                    <EmptyState message={t("drawer.noActivity")} />
                  ) : (
                    <ol className="flex flex-col gap-3">
                      {activities.map((activity, idx) => (
                        <li key={idx} className="flex items-start gap-3">
                          <ActivityIcon type={activity.type} />
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="text-xs font-semibold text-gray-700">
                                {t(`activity.${activity.type}` as TranslationKey)}
                              </span>
                              <span className="text-xs text-gray-400">
                                {formatTimestamp(activity.created_at)}
                              </span>
                            </div>
                            {activity.body && (
                              <p className="mt-0.5 text-sm text-gray-600 whitespace-pre-wrap break-words">
                                {activity.body}
                              </p>
                            )}
                          </div>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>

                {/* История — per-task audit log (created / status / fields /
                    assignment / deletion), by humans AND agents. */}
                <div>
                  <h4 className="mb-3 text-xs font-semibold uppercase tracking-wide text-gray-400">
                    {t("journal.history")}
                  </h4>

                  {eventsQuery.isLoading ? (
                    <LoadingState message={t("journal.loading")} />
                  ) : eventsQuery.isError ? (
                    <ErrorState
                      message={t("journal.failed")}
                      onRetry={() => eventsQuery.refetch()}
                    />
                  ) : (eventsQuery.data ?? []).length === 0 ? (
                    <EmptyState message={t("journal.empty")} />
                  ) : (
                    <ol className="flex flex-col gap-3 border-l border-gray-200 pl-3">
                      {(eventsQuery.data ?? []).map((event) => (
                        <TaskEventRow
                          key={event.id}
                          event={event}
                          statusNames={statusNames}
                          areaNames={areaNames}
                          companyNames={companyNames}
                          sprintNames={sprintNames}
                        />
                      ))}
                    </ol>
                  )}
                </div>

                {/* Danger zone — soft-delete with a two-click confirm */}
                {!editMode && (
                  <div className="border-t border-gray-200 pt-4">
                    {deleteError && (
                      <p className="mb-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">
                        {deleteError}
                      </p>
                    )}
                    {confirmDelete ? (
                      <div className="flex items-center gap-2">
                        <Button
                          variant="danger"
                          size="sm"
                          loading={deleteMutation.isPending}
                          onClick={() => deleteMutation.mutate()}
                        >
                          {deleteMutation.isPending ? t("drawer.deleting") : t("drawer.deleteConfirm")}
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={deleteMutation.isPending}
                          onClick={() => {
                            setConfirmDelete(false);
                            setDeleteError(null);
                          }}
                        >
                          {t("drawer.cancel")}
                        </Button>
                      </div>
                    ) : (
                      <Button
                        variant="danger"
                        size="sm"
                        onClick={() => setConfirmDelete(true)}
                      >
                        {t("drawer.deleteTask")}
                      </Button>
                    )}
                  </div>
                )}
              </div>
            );
          })()}
        </div>
      </div>

      {/* «+ Добавить подзадачу» — a normal task pre-bound to THIS process via
          initialParentId. On success CreateTaskModal invalidates the process's
          children query, so the list below refetches automatically. */}
      {isProcess && currentTask && productId && (
        <CreateTaskModal
          open={addSubtaskOpen}
          onClose={() => setAddSubtaskOpen(false)}
          productId={productId}
          initialParentId={currentTask.id}
        />
      )}
    </>
  );
}
