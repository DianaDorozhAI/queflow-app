// Drawer that opens when a deal card is clicked.
// Shows all deal fields (stage editable), linked tasks, and a "New task" button.

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  contacts,
  deals,
  tasks,
  ApiError,
  type Deal,
  type DealStage,
} from "../../lib/api";
import { qk } from "../../lib/queryKeys";
import { crmPath, stageLabel } from "../../lib/crm";
import { crmCopy } from "../../lib/crmCopy";
import { useLang, useT } from "../../lib/i18n";
import { LoadingState, ErrorState, EmptyState } from "../ui/StateViews";
import { Select } from "../ui/Select";
import { Button } from "../ui/Button";
import { CreateTaskModal } from "../CreateTaskModal";
import { DealFormDialog } from "./DealFormDialog";

// ---------------------------------------------------------------------------
// Task status chip
// ---------------------------------------------------------------------------

function TaskStatusChip({ status }: { status: string }) {
  return (
    <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-600">
      {status}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Linked tasks list
// ---------------------------------------------------------------------------

interface LinkedTasksProps {
  dealId: string;
  productId?: string;
  onNewTask: () => void;
}

function LinkedTasks({ dealId, productId, onNewTask }: LinkedTasksProps) {
  const t = useT();

  const tasksQuery = useQuery({
    queryKey: qk.dealTasks(dealId),
    queryFn: () => tasks.list({ deal_id: dealId }),
  });

  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-gray-400">
          {t("crm.drawer.linkedTasks")}
        </h4>
        {productId && (
          <Button size="sm" variant="ghost" onClick={onNewTask}>
            {t("crm.drawer.newTask")}
          </Button>
        )}
      </div>

      {tasksQuery.isLoading && (
        <LoadingState message={t("crm.drawer.loadingTasks")} />
      )}

      {tasksQuery.isError && (
        <ErrorState
          message={t("crm.drawer.failedTasks")}
          onRetry={() => tasksQuery.refetch()}
        />
      )}

      {tasksQuery.isSuccess && tasksQuery.data.length === 0 && (
        <EmptyState message={t("crm.drawer.noTasks")} />
      )}

      {tasksQuery.isSuccess && tasksQuery.data.length > 0 && (
        <ul className="flex flex-col gap-2">
          {tasksQuery.data.map((task) => (
            <li
              key={task.id}
              className="flex items-center justify-between rounded-lg border border-gray-100 bg-gray-50 px-3 py-2"
            >
              <span className="truncate text-sm text-gray-800">{task.title}</span>
              <TaskStatusChip status={task.status} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// DealDrawer
// ---------------------------------------------------------------------------

interface Props {
  dealId: string | null;
  onClose: () => void;
  /** productId needed to open CreateTaskModal — passed from CrmPage */
  productId?: string;
}

export function DealDrawer({ dealId, onClose, productId }: Props) {
  const isOpen = dealId !== null;
  const t = useT();
  const { lang } = useLang();
  const copy = crmCopy[lang];
  const queryClient = useQueryClient();
  const [createTaskOpen, setCreateTaskOpen] = useState(false);
  const [editing, setEditing] = useState(false);

  const dealQuery = useQuery({
    queryKey: qk.deal(dealId ?? ""),
    queryFn: () => deals.get(dealId!),
    enabled: !!dealId,
  });
  const stages = useQuery({ queryKey: qk.dealStages(), queryFn: deals.stages, enabled: isOpen }).data ?? [];
  const contactQuery = useQuery({
    queryKey: qk.contacts(), queryFn: () => contacts.list(), enabled: !!dealQuery.data?.contact_id,
  });
  const contact = contactQuery.data?.find((item) => item.id === dealQuery.data?.contact_id);

  const patchStageMutation = useMutation({
    mutationFn: (stage: DealStage) => deals.patch(dealId!, { stage }),
    onMutate: async (stage) => {
      await queryClient.cancelQueries({ queryKey: ["deal", dealId!] });
      const previous = queryClient.getQueryData<Deal>(["deal", dealId!]);
      queryClient.setQueryData<Deal>(["deal", dealId!], (old) =>
        old ? { ...old, stage } : old,
      );
      // Also update the deals list so the pipeline column reflects immediately
      queryClient.setQueryData<Deal[]>(qk.deals(), (old) =>
        old ? old.map((d) => (d.id === dealId ? { ...d, stage } : d)) : old,
      );
      return { previous };
    },
    onError: (_err, _stage, ctx) => {
      if (ctx?.previous) {
        queryClient.setQueryData(["deal", dealId!], ctx.previous);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["deal", dealId!] });
      queryClient.invalidateQueries({ queryKey: qk.deals() });
    },
  });

  if (!isOpen) return null;

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 z-40 bg-black/30"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Drawer panel */}
      <div
        className="fixed right-0 top-0 z-50 flex h-full w-full max-w-md flex-col bg-white shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-label={t("crm.drawer.title")}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-gray-200 px-5 py-4">
          <h2 className="text-base font-semibold text-gray-900">
            {t("crm.drawer.title")}
          </h2>
          <button
            onClick={onClose}
            className="rounded-md p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            aria-label={t("crm.drawer.close")}
          >
            <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {dealQuery.isLoading && (
            <LoadingState message={t("crm.drawer.loading")} />
          )}

          {dealQuery.isError && (
            <ErrorState
              message={
                dealQuery.error instanceof ApiError
                  ? dealQuery.error.message
                  : t("crm.drawer.error")
              }
              onRetry={() => dealQuery.refetch()}
            />
          )}

          {dealQuery.isSuccess && (() => {
            const deal = dealQuery.data;
            return (
              <div className="flex flex-col gap-5">
                {/* Title */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-lg font-semibold text-gray-900">{deal.title}</h3>
                  {stages.length > 0 && <Button type="button" size="sm" variant="secondary"
                    onClick={() => setEditing(true)}>{copy.dealEdit}</Button>}
                </div>

                {/* Stage — editable */}
                <div className="flex flex-col gap-1.5">
                    <Select
                      label={t("crm.drawer.stage")}
                      value={deal.stage}
                      disabled={patchStageMutation.isPending || stages.length === 0}
                      onChange={(e) => patchStageMutation.mutate(e.target.value)}
                    >
                      {stages.map((s) => (
                        <option key={s.id} value={s.id}>
                          {stageLabel(s, t)}
                        </option>
                      ))}
                    </Select>
                    {patchStageMutation.isPending && (
                      <span className="text-xs text-gray-400">
                        {t("crm.drawer.saving")}
                      </span>
                    )}
                    {patchStageMutation.isError && <p role="alert" className="text-sm text-red-700">{copy.stageError}</p>}
                </div>

                {/* Meta fields */}
                <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
                  {deal.company_id && deal.company_name && (
                    <>
                      <dt className="text-xs font-medium text-gray-500">{t("crm.drawer.company")}</dt>
                      <dd className="text-sm"><Link className="qf-crm-record-name"
                        to={crmPath("companies", deal.company_id)} onClick={onClose}>{deal.company_name}</Link></dd>
                    </>
                  )}
                  {contact && <>
                    <dt className="text-xs font-medium text-gray-500">{t("crm.drawer.contact")}</dt>
                    <dd className="text-sm"><Link className="qf-crm-record-name"
                      to={crmPath("contacts", contact.company_id)} onClick={onClose}>{contact.display_name}</Link></dd>
                  </>}
                  {(deal.value !== undefined && deal.value !== null) && (
                    <>
                      <dt className="text-xs font-medium text-gray-500">{t("crm.drawer.value")}</dt>
                      <dd className="text-sm text-gray-800">
                        {deal.currency ? `${deal.value} ${deal.currency}` : String(deal.value)}
                      </dd>
                    </>
                  )}
                  {deal.expected_close && (
                    <>
                      <dt className="text-xs font-medium text-gray-500">{t("crm.drawer.expectedClose")}</dt>
                      <dd className="text-sm text-gray-800">{deal.expected_close}</dd>
                    </>
                  )}
                </dl>

                {/* Notes */}
                {deal.notes && (
                  <div>
                    <span className="mb-1 block text-xs font-medium text-gray-500">
                      {t("crm.drawer.notes")}
                    </span>
                    <p className="whitespace-pre-wrap text-sm text-gray-700">{deal.notes}</p>
                  </div>
                )}

                {/* Linked tasks */}
                <LinkedTasks
                  dealId={deal.id}
                  productId={productId}
                  onNewTask={() => setCreateTaskOpen(true)}
                />
              </div>
            );
          })()}
        </div>
      </div>

      {/* New task modal — prefilled with this deal */}
      {productId && createTaskOpen && (
        <CreateTaskModal
          open
          onClose={() => setCreateTaskOpen(false)}
          productId={productId}
          dealId={dealId ?? undefined}
          defaultCompanyId={dealQuery.data?.company_id ?? undefined}
        />
      )}
      {editing && dealQuery.data && <DealFormDialog deal={dealQuery.data} stages={stages}
        onClose={() => setEditing(false)} />}
    </>
  );
}
