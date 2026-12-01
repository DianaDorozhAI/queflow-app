// Fullscreen image preview. Reuses the SAME react-query blob cache as the
// thumbnail (so opening is instant, no re-fetch), shows the image large, and
// closes on backdrop click or Esc — so a screenshot opens in place instead of
// downloading. Shared by task attachments and comment attachments.

import { useEffect, useMemo } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";

export function ImageLightbox({
  queryKey,
  fetcher,
  filename,
  onClose,
}: {
  /** Same key the thumbnail used, so the blob is already cached. */
  queryKey: unknown[];
  fetcher: () => Promise<Blob>;
  filename: string;
  onClose: () => void;
}) {
  const { data } = useQuery({ queryKey, queryFn: fetcher, staleTime: Infinity });
  const url = useMemo(() => (data ? URL.createObjectURL(data) : null), [data]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );

  // Esc closes the preview.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Portal to <body> so the overlay escapes the drawer's stacking context and
  // truly covers the whole screen (drawer included).
  return createPortal(
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-6"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={filename}
    >
      <button
        type="button"
        onClick={onClose}
        aria-label="Close"
        className="absolute right-4 top-4 rounded-full bg-white/10 p-2 text-white hover:bg-white/20"
      >
        <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
        </svg>
      </button>
      {url ? (
        // Stop propagation so clicking the image itself doesn't close the overlay.
        <img
          src={url}
          alt={filename}
          className="max-h-full max-w-full rounded-lg object-contain shadow-2xl"
          onClick={(e) => e.stopPropagation()}
        />
      ) : (
        <div className="h-24 w-24 animate-pulse rounded bg-white/20" />
      )}
    </div>,
    document.body,
  );
}
