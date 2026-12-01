// A textarea with @-mention autocomplete over workspace members. Controlled by
// the parent (value in, onChange out) and reports the ids of members currently
// @-tagged in the text (picked from the menu and still present in the body).
// Reused by the comment composer and the task-description editor.

import { useRef, useState, type ChangeEvent, type KeyboardEvent } from "react";
import type { Member } from "../lib/api";
import { useT } from "../lib/i18n";

interface Props {
  value: string;
  /** Fires on every edit with the new text and the ids of members mentioned in it. */
  onChange: (value: string, mentionedIds: string[]) => void;
  members: Member[];
  placeholder?: string;
  rows?: number;
  className?: string;
  /** Called on Ctrl/Cmd+Enter while the mention menu is closed (e.g. to submit). */
  onSubmit?: () => void;
  /** Files pasted into the textarea (e.g. a screenshot); when omitted, paste is default. */
  onPasteFiles?: (files: File[]) => void;
}

const DEFAULT_TEXTAREA_CLASS =
  "block w-full resize-y rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500";

export function MentionTextarea({
  value,
  onChange,
  members,
  placeholder,
  rows = 2,
  className,
  onSubmit,
  onPasteFiles,
}: Props) {
  const t = useT();
  const taRef = useRef<HTMLTextAreaElement>(null);
  // Members picked from the @-menu (id → display_name). The reported mention
  // ids are these filtered to the ones whose «@name» is still in the text.
  const [picked, setPicked] = useState<Map<string, string>>(new Map());

  const [menuOpen, setMenuOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [atPos, setAtPos] = useState(0);
  const [activeIdx, setActiveIdx] = useState(0);

  const matches = menuOpen
    ? members
        .filter((m) => m.display_name.toLowerCase().includes(query.toLowerCase()))
        .slice(0, 6)
    : [];

  function mentionsIn(text: string): string[] {
    return [...picked.entries()].filter(([, name]) => text.includes(`@${name}`)).map(([id]) => id);
  }

  // Decide whether the caret sits inside an «@query» token (query = the run
  // after «@» with no whitespace) and open/close the menu accordingly.
  function syncMentionMenu(text: string, caret: number) {
    const before = text.slice(0, caret);
    const at = before.lastIndexOf("@");
    if (at === -1) {
      setMenuOpen(false);
      return;
    }
    const startsWord = at === 0 || /\s/.test(before[at - 1]);
    const q = before.slice(at + 1);
    if (!startsWord || /\s/.test(q)) {
      setMenuOpen(false);
      return;
    }
    setAtPos(at);
    setQuery(q);
    setActiveIdx(0);
    setMenuOpen(true);
  }

  function handleChange(e: ChangeEvent<HTMLTextAreaElement>) {
    const next = e.target.value;
    onChange(next, mentionsIn(next));
    syncMentionMenu(next, e.target.selectionStart ?? next.length);
  }

  function pick(member: Member) {
    const ta = taRef.current;
    const caret = ta?.selectionStart ?? value.length;
    const before = value.slice(0, atPos);
    const after = value.slice(caret);
    const insert = `@${member.display_name} `;
    const next = before + insert + after;
    const nextPicked = new Map(picked).set(member.id, member.display_name);
    setPicked(nextPicked);
    onChange(
      next,
      [...nextPicked.entries()].filter(([, name]) => next.includes(`@${name}`)).map(([id]) => id),
    );
    setMenuOpen(false);
    requestAnimationFrame(() => {
      const pos = before.length + insert.length;
      ta?.focus();
      ta?.setSelectionRange(pos, pos);
    });
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (menuOpen && matches.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIdx((i) => (i + 1) % matches.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIdx((i) => (i - 1 + matches.length) % matches.length);
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        pick(matches[activeIdx]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setMenuOpen(false);
        return;
      }
    }
    if (onSubmit && (e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      onSubmit();
    }
  }

  return (
    <div className="relative">
      <textarea
        ref={taRef}
        value={value}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        onPaste={(e) => {
          if (!onPasteFiles) return;
          const items = e.clipboardData?.items;
          if (!items) return;
          const files: File[] = [];
          for (const it of items) {
            if (it.kind === "file") {
              const f = it.getAsFile();
              if (f) files.push(f);
            }
          }
          if (files.length) {
            e.preventDefault();
            onPasteFiles(files);
          }
        }}
        rows={rows}
        placeholder={placeholder}
        className={className ?? DEFAULT_TEXTAREA_CLASS}
      />

      {menuOpen && matches.length > 0 && (
        <ul className="absolute left-0 top-full z-20 mt-1 max-h-56 w-64 overflow-auto rounded-lg border border-gray-200 bg-white py-1 shadow-lg">
          {matches.map((m, i) => (
            <li key={m.id}>
              <button
                type="button"
                onMouseDown={(e) => {
                  // mousedown (not click) so the textarea doesn't blur first.
                  e.preventDefault();
                  pick(m);
                }}
                onMouseEnter={() => setActiveIdx(i)}
                className={
                  "flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm " +
                  (i === activeIdx
                    ? "bg-brand-50 text-brand-700"
                    : "text-gray-700 hover:bg-gray-50")
                }
              >
                <span className="truncate">{m.display_name}</span>
                <span className="ml-auto text-xs text-gray-400">
                  {m.kind === "agent" ? t("assignee.kindAgent") : t("assignee.kindHuman")}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
