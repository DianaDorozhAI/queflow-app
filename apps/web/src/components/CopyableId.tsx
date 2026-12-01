import { useState } from "react";
import { clsx } from "clsx";

// Diana 2026-06-27: «у каждой задачи/процесса свой номер, который можно
// скопировать». Показывает короткий #<8 символов>, клик копирует ПОЛНЫЙ id в
// буфер обмена + даёт визуальный фидбек (галочка). stopPropagation на click и
// pointerdown — чтобы внутри карточки доски кнопка не начинала drag (dnd-kit
// слушает pointerdown) и не открывала detail-drawer (onClick карточки).

interface Props {
  id: string;
  className?: string;
}

export function CopyableId({ id, className }: Props) {
  const [copied, setCopied] = useState(false);

  const copy = (e: React.MouseEvent) => {
    e.stopPropagation();
    e.preventDefault();
    navigator.clipboard
      ?.writeText(id)
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1200);
      })
      .catch(() => {
        /* clipboard может быть недоступен (http / нет прав) — молча игнорируем */
      });
  };

  return (
    <button
      type="button"
      onClick={copy}
      onPointerDown={(e) => e.stopPropagation()}
      title={copied ? "Скопировано" : `Скопировать ID: ${id}`}
      aria-label={`Скопировать ID: ${id}`}
      className={clsx(
        "inline-flex items-center gap-1 font-mono text-xs transition-colors select-none",
        copied ? "text-green-600" : "text-gray-400 hover:text-gray-600",
        className,
      )}
    >
      #{id.slice(0, 8)}
      {copied ? (
        <svg className="h-3 w-3 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 13l4 4L19 7" />
        </svg>
      ) : (
        <svg className="h-3 w-3 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
        </svg>
      )}
    </button>
  );
}
