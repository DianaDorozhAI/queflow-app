// Create / edit a sprint, and close one with an explicit carry-over choice.
//
// Closing is the interesting case: unfinished tasks have to go somewhere, and
// the dialog makes that a decision rather than a side effect — either into a
// named open sprint, or back to the backlog, with the count shown either way.

import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { sprints as sprintsApi, companies, ApiError, type Sprint, type SprintState } from "../lib/api";
import { crmCopy } from "../lib/crmCopy";
import { isEmbedded } from "../lib/embed";
import { qk } from "../lib/queryKeys";
import { useLang, useT } from "../lib/i18n";
import { carryOverTargets } from "../lib/sprints";
import { Modal } from "./ui/Modal";
import { Button } from "./ui/Button";
import { Input, Textarea } from "./ui/Input";
import { Select } from "./ui/Select";

export type SprintDialogMode = "create" | "edit" | "close";

interface Props {
  open: boolean;
  mode: SprintDialogMode;
  productId: string;
  /** The sprint being edited or closed; ignored in create mode. */
  sprint?: Sprint | null;
  initialCompanyId?: string;
  /** All sprints of the product — the carry-over picker reads from these. */
  allSprints: Sprint[];
  onClose: () => void;
  /** Called after a successful write, with the sprint that should stay selected. */
  onSaved?: (sprint: Sprint) => void;
}

const EDITABLE_STATES: SprintState[] = ["planned", "active"];

export function SprintModal({ open, mode, productId, sprint, initialCompanyId, allSprints, onClose, onSaved }: Props) {
  const t = useT();
  const { lang } = useLang();
  const copy = crmCopy[lang];
  const queryClient = useQueryClient();
  const companyQuery = useQuery({ queryKey: qk.companies(), queryFn: companies.list, enabled: isEmbedded() && open && mode !== "close" });

  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [startsOn, setStartsOn] = useState("");
  const [endsOn, setEndsOn] = useState("");
  const [capacity, setCapacity] = useState("");
  const [state, setState] = useState<SprintState>("planned");
  const [carryTo, setCarryTo] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Reset each time the dialog opens so a previous attempt never bleeds in.
  useEffect(() => {
    if (!open) return;
    setError(null);
    if (mode === "create") {
      const today = new Date();
      const in14 = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 13);
      const iso = (d: Date) =>
        `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      setName("");
      setGoal("");
      setCompanyId(initialCompanyId ?? "");
      setStartsOn(iso(today));
      setEndsOn(iso(in14));
      setCapacity("");
      setState("planned");
    } else if (sprint) {
      setName(sprint.name);
      setGoal(sprint.goal ?? "");
      setCompanyId(sprint.company_id ?? "");
      setStartsOn(sprint.starts_on);
      setEndsOn(sprint.ends_on);
      setCapacity(sprint.capacity_hours ?? "");
      setState(sprint.state);
      setCarryTo("");
    }
  }, [open, mode, sprint, initialCompanyId]);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: qk.sprints(productId) });
    if (companyId) queryClient.invalidateQueries({ queryKey: qk.companySprints(companyId) });
    if (sprint?.company_id && sprint.company_id !== companyId) {
      queryClient.invalidateQueries({ queryKey: qk.companySprints(sprint.company_id) });
    }
    queryClient.invalidateQueries({ queryKey: ["tasks"] });
    if (sprint) queryClient.invalidateQueries({ queryKey: qk.sprintBurndown(sprint.id) });
  };

  const saveMutation = useMutation({
    mutationFn: async (): Promise<Sprint> => {
      // Capacity left blank stays null — "not set", never 0.
      const capacityValue = capacity.trim() === "" ? null : capacity.trim();
      if (mode === "create") {
        return sprintsApi.create({
          product_id: productId,
          company_id: companyId || null,
          name: name.trim(),
          goal: goal.trim() || null,
          starts_on: startsOn,
          ends_on: endsOn,
          capacity_hours: capacityValue,
          state,
        });
      }
      return sprintsApi.patch(sprint!.id, {
        company_id: companyId !== (sprint?.company_id ?? "") ? companyId || null : undefined,
        name: name.trim(),
        goal: goal.trim() || null,
        starts_on: startsOn,
        ends_on: endsOn,
        capacity_hours: capacityValue,
        state,
      });
    },
    onSuccess: (saved) => {
      invalidate();
      onSaved?.(saved);
      onClose();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : t("sprint.saveFailed")),
  });

  const closeMutation = useMutation({
    mutationFn: () => sprintsApi.close(sprint!.id, carryTo || null),
    onSuccess: (result) => {
      invalidate();
      onSaved?.(result.sprint);
      onClose();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : t("sprint.closeFailed")),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (mode === "close") {
      closeMutation.mutate();
      return;
    }
    if (!name.trim()) {
      setError(t("sprint.nameRequired"));
      return;
    }
    if (endsOn < startsOn) {
      setError(t("sprint.windowInvalid"));
      return;
    }
    saveMutation.mutate();
  };

  const busy = saveMutation.isPending || closeMutation.isPending;
  const openTasks = sprint?.stats ? sprint.stats.tasks - sprint.stats.done : 0;
  const targets = sprint ? carryOverTargets(allSprints, sprint) : [];

  const title =
    mode === "create" ? t("sprint.newTitle") : mode === "edit" ? t("sprint.editTitle") : t("sprint.closeTitle");

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            {t("common.cancel")}
          </Button>
          <Button onClick={submit} disabled={busy}>
            {busy
              ? t("common.saving")
              : mode === "close"
                ? t("sprint.confirmClose")
                : t("common.save")}
          </Button>
        </>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-4">
        {mode === "close" ? (
          <>
            <p className="text-sm text-gray-600">
              {openTasks > 0
                ? t("sprint.closeExplain").replace("{n}", String(openTasks))
                : t("sprint.closeExplainEmpty")}
            </p>
            {openTasks > 0 && (
              <Select
                label={t("sprint.carryTo")}
                value={carryTo}
                onChange={(e) => setCarryTo(e.target.value)}
              >
                <option value="">{t("sprint.carryToBacklog")}</option>
                {targets.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </Select>
            )}
            {openTasks > 0 && targets.length === 0 && (
              <p className="text-xs text-gray-500">{t("sprint.noOpenTargets")}</p>
            )}
            <p className="text-xs text-gray-400">{t("sprint.closeKeepsDone")}</p>
          </>
        ) : (
          <>
            <Input
              label={t("sprint.name")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="S-32"
              required
            />
            {isEmbedded() && <Select label={copy.company} value={companyId} disabled={!companyQuery.isSuccess}
              onChange={(event) => setCompanyId(event.target.value)}>
              <option value="">{copy.noCompany}</option>
              {companyQuery.data?.map((company) => <option key={company.id} value={company.id}>{company.name}</option>)}
            </Select>}
            <Textarea
              label={t("sprint.goal")}
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              rows={2}
              placeholder={t("sprint.goalPlaceholder")}
            />
            <div className="grid grid-cols-2 gap-3">
              <Input
                label={t("sprint.startsOn")}
                type="date"
                value={startsOn}
                onChange={(e) => setStartsOn(e.target.value)}
                required
              />
              <Input
                label={t("sprint.endsOn")}
                type="date"
                value={endsOn}
                onChange={(e) => setEndsOn(e.target.value)}
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Input
                label={t("sprint.capacityHours")}
                type="number"
                min="0"
                step="0.5"
                value={capacity}
                onChange={(e) => setCapacity(e.target.value)}
                placeholder={t("sprint.capacityPlaceholder")}
              />
              <Select
                label={t("sprint.stateLabel")}
                value={state}
                onChange={(e) => setState(e.target.value as SprintState)}
              >
                {(mode === "edit" && sprint?.state === "closed" ? [...EDITABLE_STATES, "closed" as const] : EDITABLE_STATES).map((s) => (
                  <option key={s} value={s}>
                    {t(`sprint.state.${s}` as never)}
                  </option>
                ))}
              </Select>
            </div>
            <p className="text-xs text-gray-400">{t("sprint.capacityHint")}</p>
          </>
        )}

        {error && <p className="text-sm text-rose-600">{error}</p>}
      </form>
    </Modal>
  );
}
