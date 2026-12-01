// Attachments shown under a comment: image thumbnails (fetched as blobs, since
// the download route is JWT-auth'd — a bare <img src> would 401) and a
// click-to-download for every file. Mirrors the task Attachments UI, scoped to
// a comment via the /tasks/{id}/comments/{cid}/attachments routes.

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { comments as commentsApi, type AttachmentMeta } from "../lib/api";
import { ImageLightbox } from "./ImageLightbox";

function isImage(mime?: string): boolean {
  return !!mime && mime.startsWith("image/");
}

function isAudio(mime?: string): boolean {
  return !!mime && mime.startsWith("audio/");
}

function CommentThumb({
  taskId,
  commentId,
  att,
}: {
  taskId: string;
  commentId: string;
  att: AttachmentMeta;
}) {
  const { data } = useQuery({
    queryKey: ["commentAttachmentBlob", commentId, att.id],
    queryFn: () => commentsApi.attachmentBlob(taskId, commentId, att.id),
    staleTime: Infinity,
  });
  const url = useMemo(() => (data ? URL.createObjectURL(data) : null), [data]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  if (!url) return <div className="h-10 w-10 flex-shrink-0 animate-pulse rounded bg-gray-100" />;
  return (
    <img
      src={url}
      alt={att.filename}
      className="h-10 w-10 flex-shrink-0 rounded object-cover ring-1 ring-gray-200"
    />
  );
}

/** Inline audio player for a voice note — same authed-blob → object URL trick. */
function CommentAudio({
  taskId,
  commentId,
  att,
}: {
  taskId: string;
  commentId: string;
  att: AttachmentMeta;
}) {
  const { data } = useQuery({
    queryKey: ["commentAttachmentBlob", commentId, att.id],
    queryFn: () => commentsApi.attachmentBlob(taskId, commentId, att.id),
    staleTime: Infinity,
  });
  const url = useMemo(() => (data ? URL.createObjectURL(data) : null), [data]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  if (!url) return <div className="h-8 w-44 animate-pulse rounded bg-gray-100" />;
  return <audio controls src={url} className="h-8 max-w-[16rem]" />;
}

export function CommentAttachments({
  taskId,
  commentId,
  items,
}: {
  taskId: string;
  commentId: string;
  items: AttachmentMeta[];
}) {
  const [preview, setPreview] = useState<AttachmentMeta | null>(null);
  if (items.length === 0) return null;

  async function download(att: AttachmentMeta) {
    try {
      const blob = await commentsApi.attachmentBlob(taskId, commentId, att.id);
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

  return (
    <>
      <ul className="mt-2 flex flex-wrap gap-2">
        {items.map((att) => (
          <li key={att.id}>
            {isAudio(att.mime) ? (
              <CommentAudio taskId={taskId} commentId={commentId} att={att} />
            ) : isImage(att.mime) ? (
              // Image → open a fullscreen preview (not download), like a screenshot.
              <button
                type="button"
                onClick={() => setPreview(att)}
                title={att.filename}
                className="flex cursor-zoom-in items-center gap-2 rounded-md border border-gray-200 bg-white px-2 py-1 text-xs text-gray-600 hover:bg-gray-50"
              >
                <CommentThumb taskId={taskId} commentId={commentId} att={att} />
                <span className="max-w-[8rem] truncate">{att.filename}</span>
              </button>
            ) : (
              // Non-image file → download.
              <button
                type="button"
                onClick={() => download(att)}
                title={att.filename}
                className="flex items-center gap-2 rounded-md border border-gray-200 bg-white px-2 py-1 text-xs text-gray-600 hover:bg-gray-50"
              >
                <span className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded bg-gray-100 text-gray-400">
                  <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"
                    />
                  </svg>
                </span>
                <span className="max-w-[8rem] truncate">{att.filename}</span>
              </button>
            )}
          </li>
        ))}
      </ul>

      {preview && (
        <ImageLightbox
          queryKey={["commentAttachmentBlob", commentId, preview.id]}
          fetcher={() => commentsApi.attachmentBlob(taskId, commentId, preview.id)}
          filename={preview.filename}
          onClose={() => setPreview(null)}
        />
      )}
    </>
  );
}
