// Attachments section for the task drawer: image thumbnails (fetched as blobs,
// since the download route is JWT-auth'd — a bare <img src> would 401), a
// download action per file, and an inline upload control.

import { useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { attachments as attApi, ApiError, type AttachmentMeta } from "../lib/api";
import { qk } from "../lib/queryKeys";
import { useT } from "../lib/i18n";
import { ImageLightbox } from "./ImageLightbox";

function isImage(mime?: string): boolean {
  return !!mime && mime.startsWith("image/");
}

function formatSize(bytes?: number): string {
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Image thumbnail: fetch the bytes with auth, render an object URL, revoke it
 * on unmount. */
function Thumb({ taskId, att }: { taskId: string; att: AttachmentMeta }) {
  const { data } = useQuery({
    queryKey: ["attachmentBlob", taskId, att.id],
    queryFn: () => attApi.blob(taskId, att.id),
    staleTime: Infinity,
  });
  const url = useMemo(() => (data ? URL.createObjectURL(data) : null), [data]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );

  if (!url) return <div className="h-12 w-12 flex-shrink-0 animate-pulse rounded bg-gray-100" />;
  return (
    <img
      src={url}
      alt={att.filename}
      className="h-12 w-12 flex-shrink-0 rounded object-cover ring-1 ring-gray-200"
    />
  );
}

function FileIcon() {
  return (
    <div className="flex h-12 w-12 flex-shrink-0 items-center justify-center rounded bg-gray-100 text-gray-400">
      <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={2}
          d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"
        />
      </svg>
    </div>
  );
}

export function Attachments({ taskId, productId, items }: { taskId: string; productId: string; items: AttachmentMeta[] }) {
  const t = useT();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const [preview, setPreview] = useState<AttachmentMeta | null>(null);

  async function handleDownload(att: AttachmentMeta) {
    try {
      const blob = await attApi.blob(taskId, att.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = att.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      // best-effort download; ignore
    }
  }

  // Загрузка одного/нескольких файлов (последовательно). Источник — кнопка
  // «Прикрепить файл», вставка из буфера (Ctrl+V) или перетаскивание.
  async function uploadFiles(files: File[]) {
    const list = files.filter((f) => f instanceof File && f.size > 0);
    if (!list.length) return;
    setError(null);
    setUploading(true);
    try {
      for (const file of list) {
        await attApi.upload(taskId, file);
      }
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.taskDetail(taskId) }),
        queryClient.invalidateQueries({ queryKey: qk.taskAttachments(taskId) }),
        queryClient.invalidateQueries({ queryKey: qk.contextAttachments(productId) }),
      ]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("common.uploadFailed"));
    } finally {
      setUploading(false);
    }
  }

  async function handleUpload(e: ChangeEvent<HTMLInputElement>) {
    if (e.target.files) await uploadFiles(Array.from(e.target.files));
    if (inputRef.current) inputRef.current.value = "";
  }

  // Diana 2026-06-30: вставка скрина из буфера (Ctrl+V) прямо в ОТКРЫТОЙ задаче
  // — раньше paste/drag были только в форме создания (AttachmentDropzone).
  // Слушаем на document пока карточка открыта; берём только файловые элементы.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const its = e.clipboardData?.items;
      if (!its) return;
      const pasted: File[] = [];
      for (const it of its) {
        if (it.kind === "file") {
          const f = it.getAsFile();
          if (f) pasted.push(f);
        }
      }
      if (pasted.length) {
        e.preventDefault();
        void uploadFiles(pasted);
      }
    };
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskId]);

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        if (e.dataTransfer?.files) void uploadFiles(Array.from(e.dataTransfer.files));
      }}
      className={drag ? "rounded-lg ring-2 ring-brand-400 ring-offset-2" : ""}
    >
      <div className="mb-3 flex items-center justify-between">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-gray-400">
          {t("drawer.attachments")}
        </h4>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
          className="text-xs font-medium text-brand-600 hover:text-brand-700 disabled:opacity-50"
        >
          {uploading ? t("drawer.uploading") : `+ ${t("drawer.addFile")}`}
        </button>
        <input ref={inputRef} type="file" className="hidden" onChange={handleUpload} />
      </div>

      {error && (
        <p className="mb-2 rounded bg-red-50 px-2 py-1 text-xs text-red-600" role="alert">
          {error}
        </p>
      )}

      {items.length === 0 ? (
        <p className="text-sm text-gray-400">{t("drawer.noAttachments")}</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {items.map((att) => (
            <li key={att.id} className="flex items-center gap-3">
              {isImage(att.mime) ? (
                <button
                  type="button"
                  onClick={() => setPreview(att)}
                  title={att.filename}
                  className="flex-shrink-0 cursor-zoom-in rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                >
                  <Thumb taskId={taskId} att={att} />
                </button>
              ) : (
                <FileIcon />
              )}
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-gray-700">{att.filename}</p>
                <p className="text-xs text-gray-400">{formatSize(att.size_bytes)}</p>
              </div>
              <button
                type="button"
                onClick={() => handleDownload(att)}
                className="flex-shrink-0 text-xs font-medium text-brand-600 hover:text-brand-700"
              >
                {t("drawer.download")}
              </button>
            </li>
          ))}
        </ul>
      )}

      {preview && (
        <ImageLightbox
          queryKey={["attachmentBlob", taskId, preview.id]}
          fetcher={() => attApi.blob(taskId, preview.id)}
          filename={preview.filename}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}
