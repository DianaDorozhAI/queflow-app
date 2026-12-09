import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { projectRules } from "../lib/api";
import { useLang } from "../lib/i18n";
import { matchesProjectRule } from "../lib/projectRuleSearch";
import { qk } from "../lib/queryKeys";
import { ProjectSources } from "./ProjectSources";
import { ProjectRuleStateButton, RuleTaskLinksDisclosure } from "./RuleTaskLinks";
import { Input } from "./ui/Input";
import { Modal } from "./ui/Modal";

export const contextCopy = {
  ru: {
    title: "Контекст проекта", subtitle: "Общие правила и источники для всей команды.",
    project: "Проект", noProject: "В рабочей области пока нет проекта.",
    rules: "Правила",
    archive: "Архив правил",
    noRules: "Правил пока нет. Сохраните решение из карточки задачи.",
    search: "Поиск по правилам", noMatches: "По этому запросу ничего не найдено.",
    sourceTask: "Открыть решение", linkedSource: "Открыть источник",
    checked: "Проверка по изменениям",
    loading: "Загружаем контекст…", error: "Не удалось загрузить список проектов.",
    rulesError: "Не удалось загрузить правила.",
    retry: "Повторить",
  },
  en: {
    title: "Project context", subtitle: "Rules and sources shared by the whole team.",
    project: "Project", noProject: "This workspace has no project yet.",
    rules: "Rules",
    archive: "Archived rules",
    noRules: "No rules yet. Save a decision from a task.",
    search: "Search rules", noMatches: "No rules match your search.",
    sourceTask: "Open decision", linkedSource: "Open source",
    checked: "Checked against code changes",
    loading: "Loading project context…", error: "Could not load the project list.",
    rulesError: "Could not load the rules.",
    retry: "Retry",
  },
};

type ContextProps = {
  productId: string;
  onOpenTask: (id: string) => void;
};

export function ProjectContextDialog({ productId, name, onClose, onOpenTask }: ContextProps & {
  name: string;
  onClose: () => void;
}) {
  const { lang } = useLang();
  return <Modal open onClose={onClose} title={contextCopy[lang].title} description={name}>
    <ProjectContextContent key={productId} productId={productId} onOpenTask={onOpenTask} />
  </Modal>;
}

export function ProjectContextContent({ productId, onOpenTask, fullPage = false }: ContextProps & { fullPage?: boolean }) {
  const { lang } = useLang();
  const copy = contextCopy[lang];
  const searchId = useId();
  const [search, setSearch] = useState("");
  const rules = useQuery({ queryKey: qk.projectRules(productId), queryFn: () => projectRules.list(productId) });
  const active = rules.data?.filter((item) => !item.is_archived) ?? [];
  const archived = rules.data?.filter((item) => item.is_archived) ?? [];
  const matching = active.filter((rule) => matchesProjectRule(rule, search));
  const Heading = fullPage ? "h2" : "h3";

  return <div className={fullPage ? "qf-project-context qf-project-context--page" : "qf-project-context"}>
        <ProjectSources productId={productId} rules={active} fullPage={fullPage} onOpenTask={onOpenTask} />
        <section>
          <Heading>{copy.rules} {rules.data && <span className="qf-rule-pill">{active.length}</span>}</Heading>
          {rules.isPending && <p role="status">{copy.loading}</p>}
          {rules.isError && <p role="alert">
            {copy.rulesError}{" "}
            <button type="button" className="qf-context-link" onClick={() => void rules.refetch()}>{copy.retry}</button>
          </p>}
          {active.length > 0 && <div className="mb-3">
            <Input id={searchId} label={copy.search} type="search" value={search}
              onChange={(event) => setSearch(event.target.value)} />
          </div>}
          {matching.length ? <ul className="space-y-2">
            {matching.map((rule) => <li key={rule.id} className="qf-context-entry">
              <p className="whitespace-pre-wrap break-words font-medium">{rule.text}</p>
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                {rule.check && <span className="qf-rule-pill">{copy.checked}</span>}
                {rule.check && <code className="break-all text-xs">{rule.check.path}</code>}
                {rule.source_task_id && rule.source_task_title && <button type="button"
                  className="qf-context-link" onClick={() => onOpenTask(rule.source_task_id!)}>
                  {copy.sourceTask}
                </button>}
                {rule.source_url && <a className="qf-context-link" href={rule.source_url}
                  target="_blank" rel="noreferrer">{copy.linkedSource}</a>}
                {rule.created_by_name && <span className="text-xs">{rule.created_by_name}</span>}
              </div>
              <RuleTaskLinksDisclosure rule={rule} productId={productId} onOpenTask={onOpenTask} />
              <ProjectRuleStateButton rule={rule} productId={productId} />
            </li>)}
          </ul> : rules.isSuccess && <p role="status">{active.length ? copy.noMatches : copy.noRules}</p>}
          {archived.length > 0 && <details className="mt-4">
            <summary className="qf-rule-disclosure">{copy.archive} · {archived.length}</summary>
            <ul className="mt-2 space-y-2">{archived.map((rule) => <li className="qf-context-entry" key={rule.id}>
              <p>{rule.text}</p>
              <ProjectRuleStateButton rule={rule} productId={productId} />
            </li>)}</ul>
          </details>}
        </section>
      </div>;
}
