// Comment composer for the task drawer: a MentionTextarea (@-mentions over
// members) plus inline file attachments (click / paste / drag). On submit it
// hands the parent { body, mentionedIds, files }; the parent creates the
// comment then uploads the files to it.

import { useRef, useState } from "react";
import type { Member } from "../lib/api";
import { useT } from "../lib/i18n";
import { Button } from "./ui/Button";
import { MentionTextarea } from "./MentionTextarea";

interface Props {
  members: Member[];
  submitting: boolean;
  onSubmit: (data: {
    body: string;
    mentionedIds: string[];
    files: File[];
    commentId: string | null;
  }) => Promise<{ commentId: string; failedFiles: File[] }>;
}

const fmtSize = (b: number): string =>
  b < 1024
    ? `${b} B`
    : b < 1024 * 1024
      ? `${(b / 1024).toFixed(0)} KB`
      : `${(b / (1024 * 1024)).toFixed(1)} MB`;

export function CommentComposer({ members, submitting, onSubmit }: Props) {
  const t = useT();
  const fileRef = useRef<HTMLInputElement>(null);

  const sending = useRef(false);
  const [postedCommentId, setPostedCommentId] = useState<string | null>(null);
  const [body, setBody] = useState("");
  const [mentionedIds, setMentionedIds] = useState<string[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  // Bumped on submit to remount MentionTextarea → clears its picked-mentions map.
  const [resetKey, setResetKey] = useState(0);

  // Voice recording (MediaRecorder). A finished recording is dropped into the
  // same `files` list as picked attachments, so it uploads through the existing
  // path — no separate plumbing.
  const [recording, setRecording] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  async function startRecording() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (e) => {
        if (e.data.size) chunksRef.current.push(e.data);
      };
      rec.onstop = () => {
        stream.getTracks().forEach((tk) => tk.stop());
        const type = rec.mimeType || "audio/webm";
        const ext = type.includes("ogg") ? "ogg" : "webm";
        const stamp = new Date().toISOString().replace(/[:.]/g, "-");
        addFiles([new File(chunksRef.current, `voice-${stamp}.${ext}`, { type })]);
      };
      rec.start();
      recorderRef.current = rec;
      setRecording(true);
    } catch {
      // mic denied / unavailable — leave recording off
    }
  }

  function stopRecording() {
    recorderRef.current?.stop();
    recorderRef.current = null;
    setRecording(false);
  }

  function addFiles(incoming: FileList | File[]) {
    if (sending.current || postedCommentId) return;
    const list = Array.from(incoming).filter((f): f is File => f instanceof File && f.size > 0);
    if (list.length) setFiles((prev) => [...prev, ...list]);
  }

  function resetDraft() {
    setBody("");
    setMentionedIds([]);
    setFiles([]);
    setPostedCommentId(null);
    setResetKey((k) => k + 1);
  }

  function removeFile(index: number) {
    const remaining = files.filter((_, i) => i !== index);
    if (postedCommentId && remaining.length === 0) resetDraft();
    else setFiles(remaining);
  }

  async function submit() {
    const text = body.trim();
    if (sending.current || recording || (!text && files.length === 0)) return;
    const hasAudio = files.some((f) => f.type.startsWith("audio/"));
    sending.current = true;
    try {
      const result = await onSubmit({
        body: text || (hasAudio ? "🎤" : "📎"),
        mentionedIds,
        files,
        commentId: postedCommentId,
      });
      if (result.failedFiles.length > 0) {
        setPostedCommentId(result.commentId);
        setFiles(result.failedFiles);
      } else {
        resetDraft();
      }
    } catch {
      // The parent displays the error. Keep the editable draft for another try.
    } finally {
      sending.current = false;
    }
  }

  return (
    <div
      className={"mt-3 rounded-lg " + (drag ? "ring-2 ring-brand-400 ring-offset-2" : "")}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        if (e.dataTransfer?.files) addFiles(e.dataTransfer.files);
      }}
    >
      <fieldset disabled={submitting || !!postedCommentId}>
        <MentionTextarea
          key={resetKey}
          value={body}
          onChange={(value, ids) => {
            setBody(value);
            setMentionedIds(ids);
          }}
          members={members}
          placeholder={t("comments.placeholder")}
          onSubmit={submit}
          onPasteFiles={addFiles}
        />
      </fieldset>
      {postedCommentId && <p role="status" className="mt-2 text-xs text-gray-600">{t("comments.attachmentsPending")}</p>}

      {/* Pending attachment chips */}
      {files.length > 0 && (
        <ul className="mt-2 flex flex-col gap-1">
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
                onClick={() => removeFile(i)}
                disabled={submitting}
                className="shrink-0 text-gray-400 transition-colors hover:text-red-600"
                aria-label={t("createTask.attachRemove")}
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-2 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={submitting || !!postedCommentId}
            className="text-xs font-medium text-brand-600 hover:text-brand-700"
          >
            {`+ ${t("drawer.addFile")}`}
          </button>
          <input
            ref={fileRef}
            type="file"
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files) addFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={recording ? stopRecording : startRecording}
            disabled={submitting || !!postedCommentId}
            className={
              recording
                ? "text-xs font-medium text-red-600"
                : "text-xs font-medium text-brand-600 hover:text-brand-700"
            }
          >
            {recording ? `⏹ ${t("comments.stopRecording")}` : `🎤 ${t("comments.record")}`}
          </button>
        </div>
        <Button
          size="sm"
          loading={submitting}
          disabled={submitting || recording || (!body.trim() && files.length === 0)}
          onClick={submit}
        >
          {t(postedCommentId ? "comments.retryAttachments" : "comments.send")}
        </Button>
      </div>
      <p className="mt-1 text-xs text-gray-400">{t("comments.hint")}</p>
    </div>
  );
}
