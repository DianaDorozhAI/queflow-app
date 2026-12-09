import type { Status } from "./api";
import type { useT } from "./i18n";
import type { TranslationKey } from "../locales/en";

const defaultStatusNames = new Map<string, { name: string; label: TranslationKey }>([
  ["backlog", { name: "backlog", label: "board.statusBacklog" }],
  ["todo", { name: "to do", label: "board.statusTodo" }],
  ["in_progress", { name: "in progress", label: "board.statusInProgress" }],
  ["awaiting_review", { name: "awaiting review", label: "board.statusAwaitingReview" }],
  ["review", { name: "in review", label: "board.statusReview" }],
  ["done", { name: "done", label: "board.statusDone" }],
]);

export function statusLabel(status: Status, t: ReturnType<typeof useT>) {
  const standard = defaultStatusNames.get(status.id);
  return standard?.name === status.name.toLowerCase() ? t(standard.label) : status.name;
}

const exampleTaskTypeNames = new Map<string, { name: string; label: TranslationKey }>([
  ["bug", { name: "Bug", label: "task.typeBug" }],
  ["feature", { name: "Feature", label: "task.typeFeature" }],
  ["new_section", { name: "New section", label: "task.typeSection" }],
  ["refactor", { name: "Refactor / tech debt", label: "task.typeRefactor" }],
  ["milestone", { name: "Milestone", label: "timeline.legend.milestone" }],
  ["process", { name: "Process", label: "createTask.kindProcess" }],
]);

export function taskTypeLabel(key: string, name: string, t: ReturnType<typeof useT>) {
  const example = exampleTaskTypeNames.get(key);
  return example && (name === example.name || name === key) ? t(example.label) : name;
}
