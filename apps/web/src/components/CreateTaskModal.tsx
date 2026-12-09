import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  products,
  members,
  tasks,
  sprints as sprintsApi,
  companies,
  attachments,
  ApiError,
  type Priority,
} from "../lib/api";
import { qk } from "../lib/queryKeys";
import { isEmbedded } from "../lib/embed";
import { flattenAreas } from "../lib/areaUtils";
import { statusLabel, taskTypeLabel } from "../lib/statusLabels";
import { useT } from "../lib/i18n";
import type { TranslationKey } from "../locales/en";
import { Modal } from "./ui/Modal";
import { Button } from "./ui/Button";
import { Input, Textarea } from "./ui/Input";
import { Select } from "./ui/Select";
import { TaskFieldRenderer } from "./TaskFieldRenderer";
import { taskProject, taskProjects } from "../lib/projects";
import { ProjectField } from "./ProjectField";
import { AttachmentDropzone } from "./AttachmentDropzone";
import { LoadingState, ErrorState } from "./ui/StateViews";

// Map priority values to their translation keys (type-safe)
const priorityKeyMap: Record<Priority, TranslationKey> = {
  low: "priority.low",
  medium: "priority.medium",
  high: "priority.high",
};

/** The two things this modal can create. A "process" is a top-level container
 *  (type_key="process"); a "task" is everything else and may join a process. */
type CreateKind = "task" | "process";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreated?: (taskId: string) => void;
  productId: string;
  /** Optional default status to pre-select in the status picker (→ "backlog"). */
  defaultStatus?: string;
  /** Optional deal to link the created task to */
  dealId?: string;
  defaultCompanyId?: string;
  /** When set, the modal opens in «Задача» mode with «входит в процесс»
   *  pre-selected to this process; the kind toggle and the process field are
   *  locked. Used by the drawer's «+ Добавить подзадачу». */
  initialParentId?: string;
}

const PRIORITIES: Priority[] = ["low", "medium", "high"];

export function CreateTaskModal({
  open,
  onClose,
  onCreated,
  productId,
  defaultStatus,
  dealId,
  defaultCompanyId,
  initialParentId,
}: Props) {
  const queryClient = useQueryClient();
  const t = useT();

  // «Что создаём?» — Задача (default) | Процесс. A pre-selected parent forces
  // Задача mode (a process can't itself belong to a process).
  const [kind, setKind] = useState<CreateKind>("task");
  const [selectedTypeKey, setSelectedTypeKey] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState<Priority>("medium");
  const [status, setStatus] = useState<string>(defaultStatus ?? "backlog");
  const [areaId, setAreaId] = useState<string | undefined>();
  const [assigneeId, setAssigneeId] = useState<string | undefined>();
  const [dueDate, setDueDate] = useState<string | undefined>();
  const [startDate, setStartDate] = useState<string | undefined>();
  const [sprintId, setSprintId] = useState<string | undefined>();
  const [estimate, setEstimate] = useState<string>("");
  const [parentId, setParentId] = useState<string | undefined>();
  const [companyId, setCompanyId] = useState(defaultCompanyId);
  const [customFields, setCustomFields] = useState<Record<string, unknown>>({});
  const [files, setFiles] = useState<Record<string, File>>({});
  // Universal attachments (drag-drop / paste / browse) for ANY task type —
  // uploaded after the task is created, alongside any type-specific file fields.
  const [attachFiles, setAttachFiles] = useState<File[]>([]);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // When opened with a pre-selected process, lock to Задача mode and pre-fill
  // the «входит в процесс» picker. Re-applied whenever the modal (re)opens.
  const lockedToProcess = !!initialParentId;
  useEffect(() => {
    if (!open) return;
    // Start each open from the requested default status (a board column may
    // pass its own status; otherwise "backlog").
    setStatus(defaultStatus ?? "backlog");
    if (initialParentId) {
      setKind("task");
      setParentId(initialParentId);
    }
  }, [open, initialParentId, defaultStatus]);

  const isProcessKind = kind === "process";

  // Fetch task types
  const typesQuery = useQuery({
    queryKey: qk.taskTypes(productId),
    queryFn: () => products.taskTypes(productId),
    enabled: open && !!productId,
  });

  // Fetch existing tasks so we can offer the process ("epic") this task joins.
  // Reuses the board's task query → React Query dedupes against BoardPage.
  const tasksQuery = useQuery({
    queryKey: qk.tasks(productId),
    queryFn: () => tasks.list({ product_id: productId }),
    enabled: open && !!productId,
  });

  // Sprints of the product, so a task can be planned into one at creation.
  const sprintsQuery = useQuery({
    queryKey: qk.sprints(productId),
    queryFn: () => sprintsApi.list({ product_id: productId }),
    enabled: open && !!productId,
  });
  // Closed sprints are not offered — planning new work into one would hide it.
  const sprintOptions = (sprintsQuery.data ?? []).filter((sp) => sp.state !== "closed");

  // Fetch areas
  const areasQuery = useQuery({
    queryKey: qk.areas(productId),
    queryFn: () => products.areas(productId),
    enabled: open && !!productId,
  });

  // Fetch the product's workflow statuses for the «Статус» picker. Reuses
  // qk.statuses(productId) → React Query dedupes against the board / drawer.
  const statusesQuery = useQuery({
    queryKey: qk.statuses(productId),
    queryFn: () => products.statuses(productId),
    enabled: open && !!productId,
  });

  // Fetch members for assignee picker
  const membersQuery = useQuery({
    queryKey: qk.members(),
    queryFn: () => members.list(),
    enabled: open,
  });

  // Fetch CRM companies (synced RIQ clients) for the «Client / DB» picker.
  // Reuses qk.companies() → React Query dedupes against CrmPage / cards.
  const companiesQuery = useQuery({
    queryKey: qk.companies(),
    queryFn: () => companies.list(),
    enabled: open && isEmbedded(),
  });

  // In Задача mode the user picks a concrete type; «process» is excluded — a
  // process is chosen via the top toggle, not the type list.
  const selectableTypes = (typesQuery.data ?? []).filter((tp) => tp.key !== "process");
  const selectedType = selectableTypes.find((tp) => tp.key === selectedTypeKey);
  const processes = (tasksQuery.data ?? []).filter((tk) => tk.type_key === "process");
  const flatAreas = flattenAreas(areasQuery.data ?? [], t);
  // File-type fields store their File in `files`, not `customFields` (a File
  // can't be JSON-serialized into the create body — it's uploaded after).
  const fileFieldKeys = new Set(
    (selectedType?.create_fields ?? [])
      .filter((f) => f.type === "file_upload" && f.key)
      .map((f) => f.key as string),
  );

  const createMutation = useMutation({
    mutationFn: () => {
      const fields = { ...customFields };
      const project = taskProject(fields);
      if (project) fields.project = project;
      else delete fields.project;
      return tasks.create({
        product_id: productId,
        // A process is always created with type_key="process"; otherwise the
        // chosen task type.
        type_key: isProcessKind ? "process" : selectedTypeKey,
        title,
        // Description is a first-class field for processes; for tasks the
        // description (if any) flows through the type's own create_fields, so
        // only send it explicitly in process mode.
        description: isProcessKind ? description || undefined : undefined,
        // Chosen workflow status (defaults to backlog); no longer forced.
        status,
        priority,
        area_id: areaId,
        assignee_id: assigneeId,
        due_date: dueDate,
        // Planning fields. Left empty they stay null: the roadmap then
        // marks the bar as having no planned start instead of inventing one.
        start_date: startDate ?? null,
        sprint_id: sprintId ?? null,
        estimate_hours: estimate.trim() || null,
        // A process can't itself belong to a process; only standalone tasks
        // carry a parent. Null clears it per the PATCH/POST contract.
        parent_id: isProcessKind ? null : parentId ?? null,
        // Optional CRM client/company link; omit when none chosen. Processes
        // are not linked to a client.
        company_id: isEmbedded() && !isProcessKind ? companyId : undefined,
        // A process's only required custom field is «Цель процесса» (goal);
        // the simplified form has no dedicated goal input, so seed it from the
        // description (fallback to the name). Editable later in the drawer.
        custom_fields: isProcessKind ? { ...fields, goal: description.trim() || title.trim() } : fields,
        deal_id: dealId,
      });
    },
    onSuccess: async (task) => {
      // Upload any selected files to the freshly-created task. Processes have
      // no file fields, so `files` is empty in that mode.
      const pending = [
        ...Object.values(files).filter((f): f is File => f instanceof File),
        ...attachFiles,
      ];
      try {
        for (const f of pending) {
          await attachments.upload(task.id, f);
        }
      } catch (err) {
        queryClient.invalidateQueries({ queryKey: qk.tasks(productId) });
        setSubmitError(
          err instanceof ApiError
            ? `${t("createTask.attachFailed")}: ${err.message}`
            : t("createTask.attachFailed"),
        );
        return; // task exists; keep modal open so the attach error is visible
      }
      queryClient.invalidateQueries({ queryKey: qk.tasks(productId) });
      if (pending.length) void queryClient.invalidateQueries({ queryKey: qk.contextAttachments(productId) });
      // If this was a subtask, refresh its process's children list too.
      if (parentId) {
        queryClient.invalidateQueries({ queryKey: qk.processChildren(parentId) });
      }
      // Created from a deal's «New task» → refresh that deal's linked-tasks list.
      if (dealId) {
        queryClient.invalidateQueries({ queryKey: qk.dealTasks(dealId) });
      }
      if (companyId) queryClient.invalidateQueries({ queryKey: qk.companyTasks(companyId) });
      void queryClient.invalidateQueries({ queryKey: ["events"] });
      handleClose();
      onCreated?.(task.id);
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setSubmitError(err.message);
      } else {
        setSubmitError(t("createTask.failedCreate"));
      }
    },
  });

  const handleFieldChange = (key: string, value: unknown) => {
    if (key === "area_id") {
      setAreaId(value as string | undefined);
    } else if (key === "assignee_id") {
      setAssigneeId(value as string | undefined);
    } else if (fileFieldKeys.has(key)) {
      setFiles((prev) => {
        const next = { ...prev };
        if (value instanceof File) next[key] = value;
        else delete next[key];
        return next;
      });
    } else {
      setCustomFields((prev) => ({ ...prev, [key]: value }));
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    // In Задача mode a concrete type is required; in Процесс mode the type is
    // fixed ("process") so we skip that check.
    if (!isProcessKind && !selectedTypeKey) {
      setSubmitError(t("createTask.selectTypeError"));
      return;
    }
    if (!title.trim()) {
      setSubmitError(t("createTask.titleRequired"));
      return;
    }
    createMutation.mutate();
  };

  const handleClose = () => {
    setKind("task");
    setSelectedTypeKey("");
    setTitle("");
    setDescription("");
    setPriority("medium");
    setStatus(defaultStatus ?? "backlog");
    setAreaId(undefined);
    setAssigneeId(undefined);
    setDueDate(undefined);
    setParentId(undefined);
    setCompanyId(defaultCompanyId);
    setCustomFields({});
    setFiles({});
    setAttachFiles([]);
    setSubmitError(null);
    onClose();
  };

  // Switch between Задача / Процесс, resetting type-specific transient state so
  // a half-filled task form doesn't bleed into the process form (or vice versa).
  const switchKind = (next: CreateKind) => {
    if (lockedToProcess) return; // locked when adding a subtask
    setKind(next);
    setSelectedTypeKey("");
    setCustomFields({});
    setFiles({});
    setAttachFiles([]);
    setSubmitError(null);
    if (next === "process") setParentId(undefined);
  };

  // Loading state for required data
  const isLoading = typesQuery.isLoading || areasQuery.isLoading || membersQuery.isLoading;
  const isError = typesQuery.isError || areasQuery.isError || membersQuery.isError;

  // Shared metadata block (area / assignee / priority) used by both forms.
  const renderAreaSelect = () => (
    <Select
      label={t("createTask.area")}
      value={areaId ?? ""}
      onChange={(e) => setAreaId(e.target.value || undefined)}
    >
      <option value="">{t("createTask.noArea")}</option>
      {flatAreas.map((a) => (
        <option key={a.id} value={a.id}>
          {"—".repeat(a.depth)} {a.label}
        </option>
      ))}
    </Select>
  );

  const renderAssigneeSelect = () => (
    <Select
      label={t("createTask.assignee")}
      value={assigneeId ?? ""}
      onChange={(e) => setAssigneeId(e.target.value || undefined)}
    >
      <option value="">{t("createTask.unassigned")}</option>
      {(membersQuery.data ?? []).map((m) => (
        <option key={m.id} value={m.id}>
          {m.display_name} (
          {m.kind === "agent" ? t("assignee.kindAgent") : t("assignee.kindHuman")})
        </option>
      ))}
    </Select>
  );

  const renderPrioritySelect = () => (
    <Select
      label={t("createTask.priority")}
      value={priority}
      onChange={(e) => setPriority(e.target.value as Priority)}
    >
      {PRIORITIES.map((p) => (
        <option key={p} value={p}>
          {t(priorityKeyMap[p])}
        </option>
      ))}
    </Select>
  );

  // Status picker — lets the reporter file straight into any workflow column
  // (e.g. «На проверке») instead of always landing in «Бэклог».
  const renderStatusSelect = () => (
    <Select
      label={t("createTask.status")}
      value={status}
      onChange={(e) => setStatus(e.target.value)}
    >
      {(statusesQuery.data ?? []).map((s) => (
        <option key={s.id} value={s.id}>
          {statusLabel(s, t)}
        </option>
      ))}
    </Select>
  );

  const bodyContent = () => {
    if (isLoading) return <LoadingState message={t("createTask.loadingForm")} />;
    if (isError) {
      return (
        <ErrorState
          message={t("createTask.failedForm")}
          onRetry={() => {
            typesQuery.refetch();
            areasQuery.refetch();
            membersQuery.refetch();
          }}
        />
      );
    }

    const taskTypes = typesQuery.data ?? [];
    if (taskTypes.length === 0) {
      return (
        <p className="py-8 text-center text-sm text-gray-400">
          {t("createTask.noTypes")}
        </p>
      );
    }

    return (
      <form id="create-task-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        {/* «Что создаём?» — prominent Задача / Процесс toggle. */}
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-medium text-gray-700">{t("createTask.kindQuestion")}</span>
          <div
            className="flex items-center overflow-hidden rounded-lg border border-gray-300"
            role="group"
            aria-label={t("createTask.kindQuestion")}
          >
            {([
              ["task", t("createTask.kindTask")],
              ["process", t("createTask.kindProcess")],
            ] as const).map(([value, label]) => (
              <button
                key={value}
                type="button"
                onClick={() => switchKind(value)}
                disabled={lockedToProcess && value !== "task"}
                aria-pressed={kind === value}
                className={
                  kind === value
                    ? "flex-1 px-3 py-2 text-sm font-semibold bg-brand-600 text-white"
                    : "flex-1 px-3 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
                }
              >
                {label}
              </button>
            ))}
          </div>
          {isProcessKind && (
            <p className="text-xs text-gray-500">{t("createTask.kindProcessHint")}</p>
          )}
        </div>

        {isProcessKind ? (
          /* ── PROCESS form — simplified: name / area / assignee / priority / description ── */
          <>
            <Input
              label={t("createTask.processNameField")}
              required
              type="text"
              placeholder={t("createTask.processNamePlaceholder")}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />

            <ProjectField value={taskProject(customFields) ?? ""} options={taskProjects(tasksQuery.data ?? [])}
              onChange={(value) => handleFieldChange("project", value)} />
            {renderAreaSelect()}
            {renderAssigneeSelect()}
            {renderPrioritySelect()}
            {renderStatusSelect()}

            <Textarea
              label={t("createTask.description")}
              placeholder={t("createTask.descriptionPlaceholder")}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={3}
            />

            <AttachmentDropzone files={attachFiles} onChange={setAttachFiles} />
          </>
        ) : (
          /* ── TASK form — type picker (process excluded) + dynamic fields ── */
          <>
            <Select
              label={t("createTask.taskType")}
              required
              value={selectedTypeKey}
              onChange={(e) => {
                setSelectedTypeKey(e.target.value);
                setCustomFields({});
                setFiles({});
              }}
              placeholder={t("createTask.selectType")}
            >
              {selectableTypes.map((tp) => (
                <option key={tp.key} value={tp.key}>
                  {taskTypeLabel(tp.key, tp.name, t)}
                </option>
              ))}
            </Select>

            {selectedType && (
              <>
                {/* Core title field */}
                <Input
                  label={t("createTask.titleField")}
                  required
                  type="text"
                  placeholder={t("createTask.titlePlaceholder")}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />

                <ProjectField
                  value={typeof customFields.project === "string" ? customFields.project : ""}
                  options={taskProjects(tasksQuery.data ?? [])}
                  onChange={(value) => handleFieldChange("project", value)}
                />

                {/* Dynamic create_fields from the task type */}
                {selectedType.create_fields.map((field, idx) => (
                  <TaskFieldRenderer
                    key={field.key ?? field.type + idx}
                    field={field}
                    value={
                      field.type === "area_picker"
                        ? areaId
                        : field.type === "assignee_picker"
                          ? assigneeId
                          : field.type === "file_upload"
                            ? field.key
                              ? files[field.key]
                              : undefined
                            : field.key
                              ? customFields[field.key]
                              : undefined
                    }
                    onChange={handleFieldChange}
                    areas={areasQuery.data ?? []}
                    members={membersQuery.data ?? []}
                  />
                ))}

                {/* Client / DB — universal CRM company link, independent of the
                    task type's configured fields (clients are dynamic synced data). */}
                {isEmbedded() && <Select
                  label={t("task.client")}
                  value={companyId ?? ""}
                  onChange={(e) => setCompanyId(e.target.value || undefined)}
                >
                  <option value="">{t("task.noClient")}</option>
                  {(companiesQuery.data ?? []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>}

                {/* Shared metadata */}
                {renderPrioritySelect()}
                {renderStatusSelect()}

                <div className="grid grid-cols-2 gap-3">
                  <Input
                    label={t("sprint.startDate")}
                    type="date"
                    value={startDate ?? ""}
                    onChange={(e) => setStartDate(e.target.value || undefined)}
                  />
                  <Input
                    label={t("createTask.dueDate")}
                    type="date"
                    value={dueDate ?? ""}
                    onChange={(e) => setDueDate(e.target.value || undefined)}
                  />
                </div>

                {sprintOptions.length > 0 && (
                  <Select
                    label={t("sprint.field")}
                    value={sprintId ?? ""}
                    onChange={(e) => setSprintId(e.target.value || undefined)}
                  >
                    <option value="">{t("sprint.fieldNone")}</option>
                    {sprintOptions.map((sp) => (
                      <option key={sp.id} value={sp.id}>
                        {sp.name}
                      </option>
                    ))}
                  </Select>
                )}

                <Input
                  label={t("sprint.estimate")}
                  type="number"
                  min="0"
                  step="0.5"
                  value={estimate}
                  onChange={(e) => setEstimate(e.target.value)}
                  placeholder={t("sprint.estimateHint")}
                />

                {/* Process membership. Locked (read-only) when adding a subtask
                    from a process's detail view. */}
                <Select
                  label={t("process.inProcess")}
                  value={parentId ?? ""}
                  onChange={(e) => setParentId(e.target.value || undefined)}
                  disabled={lockedToProcess}
                >
                  <option value="">{t("process.none")}</option>
                  {processes.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title}
                    </option>
                  ))}
                </Select>

                <AttachmentDropzone files={attachFiles} onChange={setAttachFiles} />
              </>
            )}
          </>
        )}

        {submitError && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">
            {submitError}
          </p>
        )}
      </form>
    );
  };

  // Submit is enabled once the minimum required fields are present: a title
  // always, plus a chosen type in Задача mode (the type is fixed in Процесс mode).
  const canSubmit = isProcessKind ? !!title.trim() : !!selectedTypeKey && !!title.trim();

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={isProcessKind ? t("createTask.titleProcess") : t("createTask.title")}
      footer={
        <>
          <Button variant="secondary" onClick={handleClose} disabled={createMutation.isPending}>
            {t("createTask.cancel")}
          </Button>
          <Button
            type="submit"
            form="create-task-form"
            loading={createMutation.isPending}
            disabled={!canSubmit}
          >
            {isProcessKind ? t("createTask.createProcess") : t("createTask.create")}
          </Button>
        </>
      }
    >
      {bodyContent()}
    </Modal>
  );
}
