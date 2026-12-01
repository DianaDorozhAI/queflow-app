// Shows the raw API key exactly once after issue/rotation.
// The raw key lives only in component state (passed in as a prop) — never
// stored, never logged.

import { useState } from "react";
import { Modal } from "./ui/Modal";
import { Button } from "./ui/Button";
import { useT } from "../lib/i18n";

interface Props {
  open: boolean;
  onClose: () => void;
  /** The raw key — held only in parent component state, discarded on close. */
  rawKey: string;
  prefix: string;
}

export function RawKeyModal({ open, onClose, rawKey, prefix }: Props) {
  const [copied, setCopied] = useState(false);
  const t = useT();

  const handleCopy = () => {
    navigator.clipboard.writeText(rawKey).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t("rawKey.title")}
      footer={
        <Button onClick={onClose}>{t("rawKey.done")}</Button>
      }
    >
      <div className="flex flex-col gap-4">
        {/* Warning banner */}
        <div className="flex items-start gap-2 rounded-lg bg-amber-50 border border-amber-200 px-4 py-3">
          <svg
            className="mt-0.5 h-4 w-4 flex-shrink-0 text-amber-600"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M12 9v3m0 3h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"
            />
          </svg>
          <p className="text-sm text-amber-800">
            <strong>{t("rawKey.warningBold")}</strong>{" "}
            {t("rawKey.warning")}
          </p>
        </div>

        {/* Key prefix label */}
        <p className="text-xs text-gray-500">
          {t("rawKey.prefix")} <code className="rounded bg-gray-100 px-1 py-0.5">{prefix}</code>
        </p>

        {/* Key display */}
        <div className="flex items-center gap-2">
          <code className="flex-1 break-all rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-xs font-mono text-gray-800">
            {rawKey}
          </code>
          <Button
            variant="secondary"
            size="sm"
            onClick={handleCopy}
            className="flex-shrink-0"
          >
            {copied ? t("rawKey.copied") : t("rawKey.copy")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
