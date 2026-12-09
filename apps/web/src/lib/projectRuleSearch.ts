import type { ProjectRule } from "./api";

export function matchesProjectRule(rule: ProjectRule, query: string) {
  const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const content = [rule.text, rule.source_task_title, rule.source_url, rule.check?.path]
    .filter(Boolean).join(" ").toLowerCase();
  return terms.every((term) => content.includes(term));
}
