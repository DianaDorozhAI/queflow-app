// Renders a comment body with every «@DisplayName» highlighted. Mentions are
// not persisted (see the API's CommentCreate), so the highlight is derived from
// the current member list: we look for the literal «@{display_name}» for each
// known member. Longest names win, so «@Влада (Database)» beats a shorter prefix.

import type { ReactNode } from "react";

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function MentionText({ text, names }: { text: string; names: string[] }): ReactNode {
  const clean = names.filter((n) => n.trim().length > 0);
  if (clean.length === 0) return text;
  const alternation = clean
    .slice()
    .sort((a, b) => b.length - a.length)
    .map(escapeRegExp)
    .join("|");
  // Capturing group so split() keeps the mentions: odd indices are matches.
  const parts = text.split(new RegExp(`(@(?:${alternation}))`, "g"));
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <span key={i} className="rounded bg-brand-50 px-0.5 font-medium text-brand-700">
            {part}
          </span>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}
