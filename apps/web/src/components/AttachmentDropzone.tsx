import { useEffect, useRef, useState } from "react";
import { useT } from "../lib/i18n";

/** Universal attachment picker for the create-task form: drag-and-drop a file,
 *  paste a screenshot from the clipboard (Ctrl+V), or click to browse. Works
 *  for ANY task type (not just the «Баг» screenshot field). The picked files
 *  live in the parent's state and are uploaded after the task is created
 *  (see CreateTaskModal.onSuccess → attachments.upload). */
interface Props {
  files: File[];
  onChange: (files: File[]) => void;
}

const fmtSize = (b: number): string =>
  b < 1024 ? `${b} B` : b < 1024 * 1024 ? `${(b / 1024).toFixed(0)} KB` : `${(b / (1024 * 1024)).toFixed(1)} MB`;

export function AttachmentDropzone({ files, onChange }: Props) {
  const t = useT();
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const add = (incoming: FileList | File[]) => {
    const list = Array.from(incoming).filter((f): f is File => f instanceof File && f.size > 0);
    if (list.length) onChange([...files, ...list]);
  };
  const removeAt = (i: number) => onChange(files.filter((_, idx) => idx !== i));

  // Paste from the clipboard (e.g. a screenshot) while the dropzone is mounted.
  // Listens on document so the user doesn't have to focus the zone first; only
  // acts on clipboard items that are actual files (ignores plain text).
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      const pasted: File[] = [];
      for (const it of items) {
        if (it.kind === "file") {
          const f = it.getAsFile();
          if (f) pasted.push(f);
        }
      }
      if (pasted.length) {
        e.preventDefault();
        add(pasted);
      }
    };
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
  }, [files]);

  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium text-gray-700">{t("createTask.attachments")}</span>
      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          if (e.dataTransfer?.files) add(e.dataTransfer.files);
        }}
        className={
          "flex cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed px-3 py-4 text-center text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 " +
          (drag
            ? "border-brand-500 bg-brand-50 text-brand-700"
            : "border-gray-300 text-gray-500 hover:border-brand-400 hover:bg-gray-50")
        }
      >
        <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth={2}
            d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
          />
        </svg>
        <span>{t("createTask.attachHint")}</span>
      </div>

      {files.length > 0 && (
        <ul className="flex flex-col gap-1">
          {files.map((f, i) => (
            <li
              key={`${f.name}-${i}`}
              className="flex items-center justify-between gap-2 rounded-md bg-gray-50 px-2 py-1 text-xs text-gray-600"
            >
              <span className="truncate">
                {f.name} <span className="text-gray-400">({fmtSize(f.size)})</span>
              </span>
              <button
                type="button"
                onClick={() => removeAt(i)}
                className="shrink-0 text-gray-400 transition-colors hover:text-red-600"
                aria-label={t("createTask.attachRemove")}
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}

      <input
        ref={inputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => {
          if (e.target.files) add(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}
