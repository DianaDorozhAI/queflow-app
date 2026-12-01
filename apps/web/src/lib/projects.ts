import type { Task } from "./api";

export function taskProject(customFields: Record<string, unknown> | null | undefined): string | null {
  const v = customFields?.project;
  return typeof v === "string" && v.trim() ? v.trim() : null;
}

export function taskProjects(tasks: Task[]) {
  const projects = new Set<string>();
  for (const task of tasks) {
    const name = taskProject(task.custom_fields);
    if (name) projects.add(name);
  }
  return [...projects].sort((a, b) => a.localeCompare(b));
}
