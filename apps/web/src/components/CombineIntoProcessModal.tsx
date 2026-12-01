import { useEffect, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { tasks, ApiError, type Task } from "../lib/api";
import { qk } from "../lib/queryKeys";
import { useT } from "../lib/i18n";
import { Modal } from "./ui/Modal";
import { Button } from "./ui/Button";
import { Input } from "./ui/Input";
import { Select } from "./ui/Select";

/** The two ways to combine selected tasks: spin up a brand-new process, or
 *  attach them to a process that already exists. */
type CombineMode = "new" | "existing";

interface Props {
  open: boolean;
  onClose: () => void;
  productId: string;
  /** Ids of the (non-process) tasks selected on the board. */
  selectedTaskIds: string[];
  /** Existing processes (tasks with type_key="process") from the board query. */
  processes: Task[];
  /** Called once every task has been re-parented, so the board can clear its
   *  selection (and the modal is closed by the parent). */
  onCombined: () => void;
}

export function CombineIntoProcessModal({
  open,
  onClose,
  productId,
  selectedTaskIds,
  processes,
  onCombined,
}: Props) {
  const queryClient = useQueryClient();
  const t = useT();

  const [mode, setMode] = useState<CombineMode>("new");
  const [name, setName] = useState("");
  const [processId, setProcessId] = useState("");
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Reset transient state each time the modal (re)opens so a previous attempt
  // doesn't bleed into the next. Default to «existing» only when at least one
  // process exists; otherwise «new» is the sole sensible option.
  useEffect(() => {
    if (!open) return;
    setMode(processes.length > 0 ? "existing" : "new");
    setName("");
    setProcessId(processes[0]?.id ?? "");
    setSubmitError(null);
    setSubmitting(false);
    // Reset only when the modal OPENS — not when `processes` gets a fresh array
    // reference on a background refetch, which would wipe the user's typed name
    // mid-edit. Initial mode/processId are captured from `processes` at open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const count = selectedTaskIds.length;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitError(null);

    if (mode === "new" && !name.trim()) {
      setSubmitError(t("combine.nameRequired"));
      return;
    }
    if (mode === "existing" && !processId) {
      setSubmitError(t("combine.processRequired"));
      return;
    }

    setSubmitting(true);
    try {
      // Resolve the target process id: create one first in «new» mode.
      let targetProcessId: string;
      if (mode === "new") {
        const newProcess = await tasks.create({
          product_id: productId,
          type_key: "process",
          title: name.trim(),
          // The "process" task type has a required «Цель процесса» (goal) field.
          // Quick-combine has no goal input, so seed it from the process name
          // (editable later in the process's detail drawer).
          custom_fields: { goal: name.trim() },
        });
        targetProcessId = newProcess.id;
      } else {
        targetProcessId = processId;
      }

      // Re-parent every selected task into the target process. Await all so an
      // error surfaces in the modal rather than silently half-completing.
      await Promise.all(
        selectedTaskIds.map((id) => tasks.patch(id, { parent_id: targetProcessId })),
      );

      // Refresh the board's task list (badges + filters) and the process's
      // children list (drawer «Подзадачи»).
      queryClient.invalidateQueries({ queryKey: qk.tasks(productId) });
      queryClient.invalidateQueries({ queryKey: qk.processChildren(targetProcessId) });

      onCombined();
      onClose();
    } catch (err) {
      setSubmitError(
        err instanceof ApiError ? `${t("combine.failed")} ${err.message}` : t("combine.failed"),
      );
    } finally {
      setSubmitting(false);
    }
  };

  const canSubmit =
    count > 0 && (mode === "new" ? !!name.trim() : !!processId);

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t("combine.title")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={submitting}>
            {t("combine.cancel")}
          </Button>
          <Button
            type="submit"
            form="combine-into-process-form"
            loading={submitting}
            disabled={!canSubmit}
          >
            {mode === "new" ? t("combine.createAndCombine") : t("combine.addToProcess")}
          </Button>
        </>
      }
    >
      <form id="combine-into-process-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        <p className="text-sm text-gray-600">{t("combine.selected", { n: count })}</p>

        {/* Segmented choice: new vs existing process. */}
        <div
          className="flex items-center overflow-hidden rounded-lg border border-gray-300"
          role="group"
          aria-label={t("combine.title")}
        >
          {([
            ["new", t("combine.modeNew")],
            ["existing", t("combine.modeExisting")],
          ] as const).map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => {
                setMode(value);
                setSubmitError(null);
              }}
              // «Existing» is disabled when there are no processes to pick.
              disabled={value === "existing" && processes.length === 0}
              aria-pressed={mode === value}
              className={
                mode === value
                  ? "flex-1 px-3 py-2 text-sm font-semibold bg-brand-600 text-white"
                  : "flex-1 px-3 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
              }
            >
              {label}
            </button>
          ))}
        </div>

        {mode === "new" ? (
          <Input
            label={t("combine.processName")}
            required
            type="text"
            placeholder={t("combine.processNamePlaceholder")}
            value={name}
            onChange={(e) => setName(e.target.value)}
            data-modal-autofocus
          />
        ) : processes.length === 0 ? (
          <p className="rounded-md bg-gray-50 px-3 py-2 text-sm text-gray-500">
            {t("combine.noProcesses")}
          </p>
        ) : (
          <Select
            label={t("combine.chooseProcess")}
            required
            value={processId}
            onChange={(e) => setProcessId(e.target.value)}
            placeholder={t("combine.selectProcess")}
          >
            {processes.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </Select>
        )}

        {submitError && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">
            {submitError}
          </p>
        )}
      </form>
    </Modal>
  );
}
