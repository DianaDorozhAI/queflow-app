import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError, deals, type Deal, type DealStageOption } from "../../lib/api";
import { stageLabel } from "../../lib/crm";
import { crmCopy } from "../../lib/crmCopy";
import { useLang, useT } from "../../lib/i18n";
import { qk } from "../../lib/queryKeys";
import { Button } from "../ui/Button";
import { Input } from "../ui/Input";
import { Modal } from "../ui/Modal";
import { Select } from "../ui/Select";

type Action = { kind: "add" } | { kind: "edit" | "remove"; stage: DealStageOption };

export function PipelineStagesDialog({ stages, allDeals, onClose }: {
  stages: DealStageOption[];
  allDeals: Deal[];
  onClose: () => void;
}) {
  const { lang } = useLang();
  const t = useT();
  const copy = crmCopy[lang];
  const client = useQueryClient();
  const [action, setAction] = useState<Action>();
  const [name, setName] = useState("");
  const [place, setPlace] = useState("");
  const mutation = useMutation({
    mutationFn: (selected: Action) => {
      if (selected.kind === "add") return deals.addStage(name.trim(), place || null);
      if (selected.kind === "edit") return deals.renameStage(selected.stage.id, name.trim());
      return deals.removeStage(selected.stage.id, place);
    },
    onSuccess: (saved) => {
      client.setQueryData(qk.dealStages(), saved);
      client.invalidateQueries({ queryKey: qk.deals() });
      client.invalidateQueries({ queryKey: ["deal"] });
      setAction(undefined);
    },
  });
  const selectedStage = action && "stage" in action ? action.stage : undefined;
  const error = mutation.error instanceof ApiError ? mutation.error.message : null;
  const stageHasDeals = selectedStage && allDeals.some((deal) => deal.stage === selectedStage.id);
  const requiresTarget = error === "stage_has_deals" || Boolean(stageHasDeals);
  const removing = action?.kind === "remove";
  const close = () => { if (!mutation.isPending) onClose(); };
  const start = (next: Action) => {
    mutation.reset();
    setAction(next);
    setName(next.kind === "edit" ? stageLabel(next.stage, t) : "");
    setPlace("");
  };

  return (
    <Modal open onClose={close} title={copy.stages}
      footer={<Button type="button" variant="secondary" disabled={mutation.isPending} onClick={close}>
        {t("drawer.close")}
      </Button>}>
      <ul className="space-y-2">
        {stages.map((stage) => <li className="qf-crm-stage-setting" key={stage.id}>
          <span className="min-w-0 break-words font-medium">{stageLabel(stage, t)}</span>
          <div className="flex flex-wrap gap-1">
            <Button type="button" variant="ghost" size="sm" disabled={mutation.isPending}
              onClick={() => start({ kind: "edit", stage })}>{copy.editStage}</Button>
            <Button type="button" variant="ghost" size="sm" disabled={mutation.isPending || stages.length === 1}
              title={stages.length === 1 ? copy.stageLast : undefined}
              onClick={() => start({ kind: "remove", stage })}>{copy.deleteStage}</Button>
          </div>
        </li>)}
      </ul>
      {action ? <form className="qf-crm-stage-form space-y-3" onSubmit={(event) => {
        event.preventDefault();
        mutation.mutate(action);
      }}>
        <h3 className="font-semibold">{action.kind === "add" ? copy.addStage : removing ? copy.deleteStage : copy.editStage}
          {removing && selectedStage && <span className="font-normal"> · {stageLabel(selectedStage, t)}</span>}
        </h3>
        {removing ? <Select label={copy.moveDeals} value={place} required={requiresTarget}
          onChange={(event) => setPlace(event.target.value)}>
          <option value="">{requiresTarget ? "—" : copy.moveOptional}</option>
          {stages.filter((stage) => stage.id !== selectedStage?.id).map((stage) => (
            <option key={stage.id} value={stage.id}>{stageLabel(stage, t)}</option>
          ))}
        </Select> : <Input label={copy.stageName} required value={name} maxLength={80}
          onChange={(event) => setName(event.target.value)} />}
        {action.kind === "add" && <Select label={copy.placeAfter} value={place} onChange={(event) => setPlace(event.target.value)}>
          <option value="">{copy.lastPosition}</option>
          {stages.map((stage) => <option key={stage.id} value={stage.id}>{stageLabel(stage, t)}</option>)}
        </Select>}
        {mutation.isError && <p role="alert" className="text-sm text-red-700">
          {error === "stage_has_deals" ? copy.stageHasDeals : error === "last_stage" ? copy.stageLast
            : error === "too_many_stages" ? copy.stageLimit : copy.stageError}
        </p>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" size="sm" variant={removing ? "danger" : "primary"} loading={mutation.isPending}
            disabled={removing ? requiresTarget && !place : !name.trim()}>
            {removing ? copy.deleteStage : t("common.save")}
          </Button>
          <Button type="button" size="sm" variant="secondary" disabled={mutation.isPending}
            onClick={() => setAction(undefined)}>{t("common.cancel")}</Button>
        </div>
      </form> : <Button type="button" variant="secondary" className="mt-4"
        disabled={stages.length >= 24} onClick={() => start({ kind: "add" })}>{copy.addStage}</Button>}
    </Modal>
  );
}
