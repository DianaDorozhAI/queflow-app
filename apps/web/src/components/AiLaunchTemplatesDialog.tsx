import { useState } from "react";
import { useMutation, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { aiError, type AiCopy } from "../lib/aiCopy";
import { managedAi, type AiLaunchTemplate, type AiLaunchTemplateInput, type AiProfile } from "../lib/api";
import { qk } from "../lib/queryKeys";
import { useT } from "../lib/i18n";
import { Button } from "./ui/Button";
import { Input } from "./ui/Input";
import { Modal } from "./ui/Modal";
import { Select } from "./ui/Select";

type Draft = AiLaunchTemplateInput & { id?: string };

interface Props {
  templates: UseQueryResult<AiLaunchTemplate[]>;
  profiles: AiProfile[];
  current: Pick<AiLaunchTemplateInput, "worker_id" | "reviewer_id">;
  copy: AiCopy;
  onClose: () => void;
}

export function AiLaunchTemplatesDialog({ templates, profiles, current, copy, onClose }: Props) {
  const t = useT();
  const client = useQueryClient();
  const [draft, setDraft] = useState<Draft>();
  const [remove, setRemove] = useState<AiLaunchTemplate>();
  const names = new Map(profiles.map((profile) => [profile.id, profile.name]));
  const save = useMutation({
    mutationFn: ({ id, ...fields }: Draft) => managedAi.saveTemplate(fields, id),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: qk.aiTemplates() });
      setDraft(undefined);
    },
  });
  const deletion = useMutation({
    mutationFn: managedAi.deleteTemplate,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: qk.aiTemplates() });
      setRemove(undefined);
    },
  });
  const busy = save.isPending || deletion.isPending;
  const close = () => { if (!busy) onClose(); };
  const canSave = draft && draft.name.trim() && names.has(draft.worker_id)
    && (!draft.reviewer_id || (names.has(draft.reviewer_id) && draft.worker_id !== draft.reviewer_id));

  return (
    <Modal open onClose={close} title={copy.templates} description={copy.templateHint}
      footer={<Button type="button" variant="secondary" disabled={busy} onClick={close}>{t("drawer.close")}</Button>}>
      {templates.isPending && <p role="status" className="text-sm text-gray-600">{copy.templatesLoading}</p>}
      {templates.isError && <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-red-700">
        <p>{aiError(copy, templates.error)}</p>
        <Button type="button" size="sm" variant="secondary" onClick={() => templates.refetch()}>{copy.retry}</Button>
      </div>}
      {templates.data?.length === 0 && !draft && <p className="mb-3 text-sm text-gray-600">{copy.noTemplates}</p>}
      <ul className="space-y-2">
        {templates.data?.map((template) => <li key={template.id}
          className="qf-profile-row flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0 break-words">
            <p className="text-sm font-semibold">{template.name}</p>
            <p className="text-xs text-gray-600">
              {names.get(template.worker_id) ?? copy.unavailableProfile}
              {" · "}{template.reviewer_id ? names.get(template.reviewer_id) ?? copy.unavailableProfile : copy.omitReview}
            </p>
          </div>
          <div className="flex flex-wrap gap-1">
            <Button type="button" size="sm" variant="ghost" disabled={busy}
              aria-label={`${copy.editTemplate} ${template.name}`} onClick={() => {
                save.reset();
                setRemove(undefined);
                setDraft(template);
              }}>{copy.edit}</Button>
            <Button type="button" size="sm" variant="ghost" disabled={busy}
              aria-label={`${copy.deleteTemplate} ${template.name}`} onClick={() => {
                deletion.reset();
                setDraft(undefined);
                setRemove(template);
              }}>{copy.deleteTemplate}</Button>
          </div>
        </li>)}
      </ul>
      {draft ? <form key={draft.id ?? "new"} className="qf-workflow-controls mt-4" onSubmit={(event) => {
        event.preventDefault();
        if (canSave) save.mutate({ ...draft, name: draft.name.trim() });
      }}>
        <h3 className="text-sm font-semibold">{draft.id ? copy.editTemplate : copy.newTemplate}</h3>
        <Input label={copy.templateName} required autoFocus maxLength={120} value={draft.name}
          onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
        <Select id="template-worker" label={copy.worker} value={draft.worker_id} required
          onChange={(event) => {
            const worker = event.target.value;
            setDraft({ ...draft, worker_id: worker, reviewer_id: worker === draft.reviewer_id ? null : draft.reviewer_id });
          }}>
          <option value="">{copy.select}</option>
          {profiles.map(({ id, name }) => <option value={id} key={id}>{name}</option>)}
        </Select>
        <Select id="template-reviewer" label={copy.reviewer} value={draft.reviewer_id ?? ""}
          onChange={(event) => setDraft({ ...draft, reviewer_id: event.target.value || null })}>
          <option value="">{copy.omitReview}</option>
          {profiles.filter(({ id }) => id !== draft.worker_id).map(({ id, name }) => (
            <option value={id} key={id}>{name}</option>
          ))}
        </Select>
        {save.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, save.error)}</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" size="sm" disabled={!canSave} loading={save.isPending}>{copy.save}</Button>
          <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={() => setDraft(undefined)}>{copy.cancel}</Button>
        </div>
      </form> : remove ? <div className="qf-workflow-controls mt-4">
        <p className="text-sm font-semibold">{copy.deleteTemplate} «{remove.name}»?</p>
        {deletion.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, deletion.error)}</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant="danger" loading={deletion.isPending}
            onClick={() => deletion.mutate(remove.id)}>{copy.deleteTemplate}</Button>
          <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={() => setRemove(undefined)}>{copy.cancel}</Button>
        </div>
      </div> : <Button type="button" className="mt-4" variant="secondary"
        disabled={profiles.length === 0} onClick={() => {
          save.reset();
          setDraft({ name: "", ...current });
        }}>{copy.newTemplate}</Button>}
    </Modal>
  );
}
