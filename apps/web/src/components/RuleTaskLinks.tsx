import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { aiCopy, aiError } from "../lib/aiCopy";
import { projectRules, type ProjectRule } from "../lib/api";
import { useLang } from "../lib/i18n";
import { qk } from "../lib/queryKeys";
import { Button } from "./ui/Button";

const labels = {
  ru: {
    manage: "Задачи правила", search: "Название или номер задачи",
    add: "Добавить", remove: "Убрать", linked: "Привязано",
    added: "Правило добавлено к задаче.", removed: "Правило убрано из задачи.",
    empty: "Правило пока не привязано к задачам.", noMatches: "Задачи не найдены.",
    error: "Не удалось найти задачи.", loading: "Ищем задачи…",
    open: "Открыть задачу",
    archive: "Убрать из проекта", restore: "Восстановить", cancel: "Отмена",
    confirm: "Правило уйдёт в архив. Связи с задачами будут удалены.",
  },
  en: {
    manage: "Rule tasks", search: "Task title or ID",
    add: "Add", remove: "Remove", linked: "Linked",
    added: "Rule added to task.", removed: "Rule removed from task.",
    empty: "This rule has no linked tasks yet.", noMatches: "No tasks found.",
    error: "Could not find tasks.", loading: "Searching tasks…",
    open: "Open task",
    archive: "Remove from project", restore: "Restore", cancel: "Cancel",
    confirm: "The rule will be archived. Its task links will be removed.",
  },
};

type Props = { productId: string; rule: ProjectRule };

export function RuleTaskLinks({ rule, productId, onOpenTask }: Props & { onOpenTask: (id: string) => void }) {
  const { lang } = useLang();
  const copy = labels[lang];
  const client = useQueryClient();
  const [query, setQuery] = useState("");
  const [term, setTerm] = useState("");
  const queryKey = ["rule-task-search", productId, rule.id] as const;
  const typed = query.trim();
  useEffect(() => {
    const timer = window.setTimeout(() => setTerm(typed), 180);
    return () => window.clearTimeout(timer);
  }, [typed]);
  const results = useQuery({
    queryKey: [...queryKey, term], queryFn: () => projectRules.searchTasks(productId, rule.id, term),
  });
  const mutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => projectRules.setLinked(id, rule.id, enabled),
    onSuccess: async (_, { id, enabled }) => {
      client.setQueryData<string[]>(qk.taskLinkedRules(id), (ids) => enabled
        ? [...new Set([...(ids ?? []), rule.id])] : (ids ?? []).filter((item) => item !== rule.id));
      await Promise.all([
        client.invalidateQueries({ queryKey }),
        client.invalidateQueries({ queryKey: qk.taskLinkedRules(id) }),
      ]);
    },
  });
  const loading = typed !== term || results.isPending;

  return <div className="qf-rule-tasks">
    <label className="qf-source-field">
      {copy.search}
      <input type="search" maxLength={120} value={query} placeholder="#1234abcd"
        onChange={(event) => { setQuery(event.target.value); mutation.reset(); }} />
    </label>
    {loading ? <p role="status">{copy.loading}</p> : results.isError ? <p role="alert">{copy.error}</p> :
      results.data?.length ? <ul>
        {results.data.map((task) => <li key={task.id}>
          <button type="button" className="qf-rule-task-name" title={copy.open} onClick={() => onOpenTask(task.id)}>
            <span>{task.title}</span>
            <small><code>#{task.id.slice(0, 8)}</code>{task.linked && ` · ${copy.linked}`}</small>
          </button>
          <Button size="sm" type="button" variant={task.linked ? "secondary" : "primary"}
            className={task.linked ? undefined : "qf-source-action"} disabled={mutation.isPending}
            aria-label={`${task.linked ? copy.remove : copy.add} · ${task.title}`}
            onClick={() => mutation.mutate({ id: task.id, enabled: !task.linked })}>
            {task.linked ? copy.remove : copy.add}
          </Button>
        </li>)}
      </ul> : <p role="status">{term ? copy.noMatches : copy.empty}</p>}
    {mutation.isError && <p role="alert">{aiError(aiCopy[lang], mutation.error)}</p>}
    {mutation.isSuccess && <p role="status">{mutation.variables.enabled ? copy.added : copy.removed}</p>}
  </div>;
}

export function ProjectRuleStateButton({ rule, productId }: Props) {
  const { lang } = useLang();
  const copy = labels[lang];
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const mutation = useMutation({
    mutationFn: () => projectRules.archive(productId, rule.id, !rule.is_archived),
    onSuccess: (updated) => {
      client.setQueryData<ProjectRule[]>(qk.projectRules(productId), (rules) =>
        rules?.map((item) => item.id === rule.id ? updated : item));
      void client.invalidateQueries({ queryKey: qk.projectRules(productId) });
      void client.invalidateQueries({ queryKey: ["task-linked-rules"] });
      void client.invalidateQueries({ queryKey: ["rule-task-search", productId, rule.id] });
    },
  });

  return <div className="qf-rule-state">
    {confirm && <p>{copy.confirm}</p>}
    <div className="flex flex-wrap gap-2">
      <Button size="sm" type="button" variant={confirm ? "danger" : "secondary"}
        loading={mutation.isPending} onClick={() => rule.is_archived || confirm ? mutation.mutate() : setConfirm(true)}>
        {rule.is_archived ? copy.restore : copy.archive}
      </Button>
      {confirm && <Button size="sm" type="button" variant="secondary" disabled={mutation.isPending}
        onClick={() => { setConfirm(false); mutation.reset(); }}>{copy.cancel}</Button>}
    </div>
    {mutation.isError && <p role="alert">{aiError(aiCopy[lang], mutation.error)}</p>}
  </div>;
}

export function RuleTaskLinksDisclosure(props: Props & { onOpenTask: (id: string) => void }) {
  const { lang } = useLang();
  const [open, setOpen] = useState(false);
  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary className="qf-rule-disclosure">{labels[lang].manage}</summary>
    {open && <RuleTaskLinks {...props} />}
  </details>;
}
