import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { aiError, type AiCopy } from "../lib/aiCopy";
import { attachments, projectRules, projectRuleLimit, type ProjectRule, type Task } from "../lib/api";
import { matchesProjectRule } from "../lib/projectRuleSearch";
import { qk } from "../lib/queryKeys";
import { Button } from "./ui/Button";
import { Input, Textarea } from "./ui/Input";
import { Modal } from "./ui/Modal";
import { Select } from "./ui/Select";

interface Props {
  task: Task;
  copy: AiCopy;
  selectable: boolean;
  selected: string[];
  onSelect: (ids: string[]) => void;
  onOpenTask?: (id: string) => void;
  onOpenContext?: () => void;
  draft: string | null;
  onDraftChange: (draft: string | null) => void;
}

export function TaskProjectRules({
  task, copy, selectable, selected, onSelect, onOpenTask, onOpenContext, draft, onDraftChange,
}: Props) {
  const titleId = useId();
  const client = useQueryClient();
  const queryKey = qk.projectRules(task.product_id);
  const [url, setUrl] = useState("");
  const [fileId, setFileId] = useState("");
  const [checkTimezone, setCheckTimezone] = useState(false);
  const [path, setPath] = useState("");
  const [zone, setZone] = useState("Europe/Moscow");
  const [pickerOpen, setPickerOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [bulk, setBulk] = useState(false);
  const lines = draft?.split(/\r?\n/).map((line) => line.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, "").trim())
    .filter(Boolean) ?? [];
  const validDraft = bulk
    ? lines.length > 0 && lines.length <= 40 && lines.every((line) => line.length <= 1200)
    : !!draft?.trim() && draft.length <= 1200 && (!checkTimezone || (!!path.trim() && !!zone.trim()));
  const rules = useQuery({ queryKey, queryFn: () => projectRules.list(task.product_id) });
  const linkedKey = qk.taskLinkedRules(task.id);
  const linkedQuery = useQuery({ queryKey: linkedKey, queryFn: () => projectRules.linked(task.id) });
  const files = useQuery({
    queryKey: qk.taskAttachments(task.id), queryFn: () => attachments.list(task.id), enabled: draft !== null,
  });
  const linkedIds = new Set(linkedQuery.data);
  const active = rules.data?.filter((item) => !item.is_archived) ?? [];
  const archived = rules.data?.filter((item) => item.is_archived) ?? [];
  const selectedRules = active.filter((item) => linkedIds.has(item.id) || selected.includes(item.id));
  const matchingRules = active.filter((item) => matchesProjectRule(item, search));
  const matchingArchived = archived.filter((item) => matchesProjectRule(item, search));
  const save = useMutation({
    mutationFn: async () => {
      const source = { source_url: url.trim() || null, source_attachment_id: fileId || undefined };
      if (bulk) {
        await projectRules.import(task.id, { ...source, texts: lines });
      } else {
        await projectRules.save(task.id, {
          ...source, text: draft!.trim(),
          check: checkTimezone ? { kind: "report_timezone", path: path.trim(), timezone: zone.trim() } : undefined,
        });
      }
    },
    onSuccess: () => {
      onDraftChange(null);
      setUrl("");
      setFileId("");
      setCheckTimezone(false);
      setBulk(false);
      setPath("");
      setZone("Europe/Moscow");
      void client.invalidateQueries({ queryKey });
      void client.invalidateQueries({ queryKey: qk.taskEvents(task.id) });
      void client.invalidateQueries({ queryKey: ["events"] });
    },
  });
  const update = useMutation({
    mutationFn: (rule: ProjectRule) => projectRules.archive(task.product_id, rule.id, !rule.is_archived),
    onSuccess: (rule) => {
      client.setQueryData<ProjectRule[]>(queryKey, (items) =>
        items?.map((item) => item.id === rule.id ? rule : item),
      );
      if (rule.is_archived) onSelect(selected.filter((id) => id !== rule.id));
      void client.invalidateQueries({ queryKey });
      void client.invalidateQueries({ queryKey: ["task-linked-rules"] });
    },
  });
  const unlink = useMutation({
    mutationFn: (id: string) => projectRules.setLinked(task.id, id, false),
    onSuccess: (_, id) => {
      onSelect(selected.filter((item) => item !== id));
      void client.invalidateQueries({ queryKey: linkedKey });
    },
  });

  function close() {
    if (save.isPending) return;
    save.reset();
    onDraftChange(null);
    setUrl("");
    setFileId("");
    setCheckTimezone(false);
    setBulk(false);
    setPath("");
    setZone("Europe/Moscow");
  }

  function closePicker() {
    setPickerOpen(false);
    setSearch("");
  }

  function ruleRow(rule: ProjectRule) {
    const checked = selected.includes(rule.id);
    const linked = linkedIds.has(rule.id) && !rule.is_archived;
    return (
      <li key={rule.id} className="space-y-1 rounded-lg border border-gray-200 bg-white p-2.5">
        {selectable && !linked && !rule.is_archived ? (
          <label className="flex items-start gap-2 text-sm text-gray-800">
            <input type="checkbox" className="mt-1 shrink-0 accent-brand-600"
              checked={checked} disabled={update.isPending || (!checked && selectedRules.length >= projectRuleLimit)}
              onChange={(event) => onSelect(event.target.checked
                ? [...selected, rule.id]
                : selected.filter((id) => id !== rule.id))}
            />
            <span className="min-w-0 whitespace-pre-wrap break-words">{rule.text}</span>
          </label>
        ) : <p className="whitespace-pre-wrap break-words text-sm text-gray-800">{rule.text}</p>}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-600">
          {linked && <>
            <span className="qf-rule-pill">{copy.projectRules.linked}</span>
            <button type="button" className="qf-context-link" disabled={unlink.isPending}
              onClick={() => unlink.mutate(rule.id)}>{copy.projectRules.unlink}</button>
          </>}
          {rule.check && <span className="qf-rule-pill">{copy.projectRules.checkActive}</span>}
          {rule.source_task_title && (onOpenTask && rule.source_task_id && rule.source_task_id !== task.id ? (
            <button type="button" className="text-left text-brand-700 underline"
              onClick={() => {
                closePicker();
                onOpenTask(rule.source_task_id!);
              }}>
              {copy.projectRules.sourceTask} {rule.source_task_title}
            </button>
          ) : <span>{copy.projectRules.sourceTask} {rule.source_task_title}</span>)}
          {rule.source_url && <a className="text-brand-700 underline" href={rule.source_url}
            target="_blank" rel="noreferrer">{copy.projectRules.openSource}</a>}
          {rule.created_by_name && <span>{copy.projectRules.recordedBy} {rule.created_by_name}</span>}
          <button type="button" className="text-brand-700 underline disabled:opacity-50"
            disabled={update.isPending} onClick={() => update.mutate(rule)}>
            {rule.is_archived ? copy.projectRules.restore : copy.projectRules.archive}
          </button>
        </div>
      </li>
    );
  }

  return (
    <section className="space-y-2 border-t border-gray-200 pt-3" aria-labelledby={titleId}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 id={titleId} className="text-sm font-semibold text-gray-900">{copy.projectRules.title}</h4>
        <div className="flex flex-wrap gap-2">
          {onOpenContext && <Button type="button" size="sm" variant="ghost" onClick={onOpenContext}>
            {copy.projectRules.context}
          </Button>}
          <Button type="button" size="sm" variant="secondary" onClick={() => onDraftChange("")}>
            {copy.projectRules.add}
          </Button>
        </div>
      </div>
      {rules.isPending && <p role="status" className="text-sm text-gray-600">{copy.projectRules.loading}</p>}
      {rules.isError && <p role="alert" className="text-sm text-red-700">{copy.projectRules.loadError}</p>}
      {rules.isSuccess && active.length === 0 && <p className="text-sm text-gray-600">{copy.projectRules.empty}</p>}
      {(active.length > 0 || archived.length > 0) && <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-gray-600">
          {selectable && copy.projectRules.summary
            .replace("{selected}", String(selectedRules.length)).replace("{total}", String(active.length))}
        </p>
        <Button type="button" size="sm" variant="secondary" onClick={() => setPickerOpen(true)}>
          {selectable ? copy.projectRules.choose : copy.projectRules.browse}
        </Button>
      </div>}
      {selectedRules.length > 0 && <ul className="space-y-2">
        {selectedRules.filter((rule) => selectable || linkedIds.has(rule.id)).map(ruleRow)}
      </ul>}
      {(linkedQuery.isError || unlink.isError) && <p role="alert" className="text-sm text-red-700">
        {aiError(copy, unlink.error ?? linkedQuery.error)}
      </p>}
      {!pickerOpen && update.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, update.error)}</p>}
      {pickerOpen && <Modal open onClose={closePicker} title={copy.projectRules.title}
        description={selectable ? copy.projectRules.select : undefined}>
        <div className="space-y-3">
          <Input id={titleId + "-search"} type="search" label={copy.projectRules.search}
            value={search} onChange={(event) => setSearch(event.target.value)} data-modal-autofocus />
          {matchingRules.length > 0 && <ul className="space-y-2">{matchingRules.map(ruleRow)}</ul>}
          {matchingRules.length === 0 && matchingArchived.length === 0 && <p role="status" className="text-sm text-gray-600">
            {copy.projectRules.noMatches}
          </p>}
          {matchingArchived.length > 0 && <details open={search.trim() ? true : undefined}>
            <summary className="cursor-pointer text-sm text-gray-700">
              {copy.projectRules.archived} ({matchingArchived.length})
            </summary>
            <ul className="mt-2 space-y-2">{matchingArchived.map(ruleRow)}</ul>
          </details>}
          {update.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, update.error)}</p>}
        </div>
      </Modal>}
      {draft !== null && <Modal open onClose={close} title={bulk ? copy.projectRules.bulkTitle : copy.projectRules.add}
        description={copy.projectRules.sourceTask + " " + task.title}
        footer={<>
          <Button type="button" variant="secondary" disabled={save.isPending} onClick={close}>{copy.cancel}</Button>
          <Button type="submit" form={titleId + "-form"} loading={save.isPending}
            disabled={!validDraft}>{copy.save}</Button>
        </>}>
        <form id={titleId + "-form"} className="space-y-3" onSubmit={(event) => {
          event.preventDefault();
          if (!save.isPending && validDraft) save.mutate();
        }}>
          <Button type="button" size="sm" variant="secondary" onClick={() => setBulk(!bulk)}>
            {bulk ? copy.projectRules.single : copy.projectRules.bulk}
          </Button>
          <Textarea label={bulk ? copy.projectRules.bulkText : copy.projectRules.text} value={draft} required
            maxLength={bulk ? 48_080 : 1200}
            data-modal-autofocus onChange={(event) => onDraftChange(event.target.value)} />
          {bulk && <p className="text-xs text-gray-600">{copy.projectRules.bulkHint}</p>}
          <Input label={copy.projectRules.url} type="url" maxLength={2083} value={url}
            aria-describedby={titleId + "-source-hint"}
            onChange={(event) => setUrl(event.target.value)} />
          <p id={titleId + "-source-hint"} className="text-xs text-gray-600">{copy.projectRules.sourceHint}</p>
          {!!files.data?.length && <Select label={copy.projectRules.sourceFile} value={fileId}
            onChange={(event) => setFileId(event.target.value)}>
            <option value="">{copy.projectRules.anyFile}</option>
            {files.data.map((file) => <option key={file.id} value={file.id}>{file.filename}</option>)}
          </Select>}
          {!bulk && <details className="space-y-2 rounded-xl bg-gray-50 p-3">
            <summary className="cursor-pointer text-sm font-medium">{copy.projectRules.checkOptions}</summary>
            <label className="flex items-center gap-2 text-sm text-gray-800">
              <input type="checkbox" className="accent-brand-600" checked={checkTimezone}
                onChange={(event) => setCheckTimezone(event.target.checked)} />
              {copy.projectRules.checkTimezone}
            </label>
            {checkTimezone && <div className="space-y-2">
            <p className="text-xs text-gray-600">{copy.projectRules.checkHint}</p>
            <Input id={titleId + "-rule-path"} label={copy.projectRules.checkPath} value={path}
              placeholder="reports/daily-sales.json" maxLength={240} required
              onChange={(event) => setPath(event.target.value)} />
            <Input id={titleId + "-rule-zone"} label={copy.projectRules.checkZone} value={zone}
              placeholder="Europe/Moscow" maxLength={80} required
              onChange={(event) => setZone(event.target.value)} />
            </div>}
          </details>}
          {save.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, save.error)}</p>}
        </form>
      </Modal>}
    </section>
  );
}
