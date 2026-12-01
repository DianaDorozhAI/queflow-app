/** Reusable views for the four explicit UI states: loading / error / empty / success */
import { useT } from "../../lib/i18n";

interface LoadingProps {
  message?: string;
}

export function LoadingState({ message }: LoadingProps) {
  const t = useT();
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16 text-gray-400" role="status" aria-live="polite">
      <span className="h-6 w-6 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden="true" />
      <p className="text-sm">{message ?? t("state.loading")}</p>
    </div>
  );
}

interface ErrorProps {
  message: string;
  onRetry?: () => void;
}

export function ErrorState({ message, onRetry }: ErrorProps) {
  const t = useT();
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16 text-red-500" role="alert">
      <svg className="h-8 w-8" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 9v3m0 3h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
      </svg>
      <p className="text-sm font-medium">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="text-xs text-brand-600 underline hover:text-brand-700"
        >
          {t("state.tryAgain")}
        </button>
      )}
    </div>
  );
}

interface EmptyProps {
  message: string;
  action?: { label: string; onClick: () => void };
}

export function EmptyState({ message, action }: EmptyProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16 text-gray-400">
      <svg className="h-8 w-8" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
      </svg>
      <p className="text-sm">{message}</p>
      {action && (
        <button
          onClick={action.onClick}
          className="text-xs text-brand-600 underline hover:text-brand-700"
        >
          {action.label}
        </button>
      )}
    </div>
  );
}
