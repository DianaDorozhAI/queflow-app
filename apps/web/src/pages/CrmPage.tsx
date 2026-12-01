// CRM page — tabs: Pipeline (deals kanban) / Companies / Contacts
// Route: /crm

import { useState, useCallback, type FormEvent, type KeyboardEvent } from "react";
import { WorkspaceHeader } from "../components/WorkspaceHeader";
import {
  DndContext,
  DragOverlay,
  PointerSensor,
  KeyboardSensor,
  useSensor,
  useSensors,
  useDroppable,
  closestCenter,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import {
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  deals,
  companies,
  contacts,
  products,
  ApiError,
  type Deal,
  type DealStage,
  type Company,
  type Contact,
  type CreateCompanyPayload,
  type PatchCompanyPayload,
  type CreateContactPayload,
  type PatchContactPayload,
} from "../lib/api";
import { qk } from "../lib/queryKeys";
import { useAuth } from "../lib/auth";
import { crmPath, stageLabel, type CrmTab } from "../lib/crm";
import { crmCopy } from "../lib/crmCopy";
import { useLang, useT } from "../lib/i18n";
import { isEmbedded } from "../lib/embed";
import type { TranslationKey } from "../locales/en";
import { DealDrawer } from "../components/crm/DealDrawer";
import { DealFormDialog } from "../components/crm/DealFormDialog";
import { CrmImportDialog } from "../components/crm/CrmImportDialog";
import { PipelineStagesDialog } from "../components/crm/PipelineStagesDialog";
import { CompanyRelated } from "../components/crm/CompanyRelated";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { Modal } from "../components/ui/Modal";
import {
  LoadingState,
  ErrorState,
  EmptyState,
} from "../components/ui/StateViews";
import "./workspace-views.css";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatValue(value: number | undefined | null, currency: string | undefined | null): string {
  if (value === undefined || value === null) return "";
  return currency ? `${value} ${currency}` : String(value);
}

// ---------------------------------------------------------------------------
// Deal card (pipeline)
// ---------------------------------------------------------------------------

interface DealCardProps {
  deal: Deal;
  isDragging?: boolean;
}

function DealCard({ deal, isDragging }: DealCardProps) {
  const t = useT();
  return (
    <div className="qf-crm-deal" data-dragging={isDragging || undefined}>
      <p className="qf-crm-deal-title">{deal.title}</p>
      <p className="qf-crm-deal-company">
        {deal.company_name ?? t("crm.deal.noCompany")}
      </p>
      {(deal.value != null || deal.expected_close) && (
        <div className="qf-crm-deal-meta">
          {deal.value != null && <span>{formatValue(deal.value, deal.currency)}</span>}
          {deal.expected_close && <time dateTime={deal.expected_close}>{deal.expected_close}</time>}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Sortable deal card wrapper
// ---------------------------------------------------------------------------

function SortableDealCard({
  deal,
  onCardClick,
}: {
  deal: Deal;
  onCardClick: (id: string) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } =
    useSortable({ id: deal.id, data: { stage: deal.stage } });

  const style = { transform: CSS.Transform.toString(transform), transition };

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...attributes}
      className="qf-crm-sortable"
      {...listeners}
      onClick={() => { if (!isDragging) onCardClick(deal.id); }}
      onKeyDown={(event) => {
        if (event.key === "Enter" && !isDragging) {
          event.preventDefault();
          onCardClick(deal.id);
          return;
        }
        listeners?.onKeyDown?.(event);
      }}
    >
      <DealCard deal={deal} isDragging={isDragging} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Pipeline column
// ---------------------------------------------------------------------------

interface PipelineColumnProps {
  stage: DealStage;
  stageLabel: string;
  deals: Deal[];
  onCardClick: (id: string) => void;
}

function PipelineColumn({ stage, stageLabel, deals: colDeals, onCardClick }: PipelineColumnProps) {
  const t = useT();
  // Make the whole column a drop target (not just its cards) so a deal can be
  // dropped onto an EMPTY stage — dnd-kit only registers sortable items as
  // droppables otherwise, so empty columns silently reject drops.
  const { setNodeRef, isOver } = useDroppable({ id: stage, data: { stage } });

  return (
    <section className="qf-crm-stage" data-stage={stage}>
      <header className="qf-crm-stage-header">
        <h2>{stageLabel}</h2>
        <span className="qf-crm-count">{colDeals.length}</span>
      </header>

      <SortableContext
        id={stage}
        items={colDeals.map((d) => d.id)}
        strategy={verticalListSortingStrategy}
      >
        <div
          ref={setNodeRef}
          className="qf-crm-stage-list"
          data-drop-target={isOver || undefined}
        >
          {colDeals.length === 0 ? (
            <div className="qf-crm-stage-empty">
              {t("crm.pipeline.noDealsInStage")}
            </div>
          ) : (
            colDeals.map((deal) => (
              <SortableDealCard key={deal.id} deal={deal} onCardClick={onCardClick} />
            ))
          )}
        </div>
      </SortableContext>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Pipeline tab
// ---------------------------------------------------------------------------

interface PipelineTabProps {
  onDealClick: (id: string) => void;
  companyId?: string;
}

function PipelineTab({ onDealClick, companyId }: PipelineTabProps) {
  const t = useT();
  const { lang } = useLang();
  const copy = crmCopy[lang];
  const queryClient = useQueryClient();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [activeDealId, setActiveDealId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);

  const dealsQuery = useQuery({
    queryKey: qk.deals(),
    queryFn: () => deals.list(),
  });
  const stagesQuery = useQuery({ queryKey: qk.dealStages(), queryFn: deals.stages });

  const patchStage = useMutation({
    mutationFn: ({ id, stage }: { id: string; stage: DealStage }) =>
      deals.patch(id, { stage }),
    onMutate: async ({ id, stage }) => {
      await queryClient.cancelQueries({ queryKey: qk.deals() });
      const previous = queryClient.getQueryData<Deal[]>(qk.deals());
      queryClient.setQueryData<Deal[]>(qk.deals(), (old) =>
        old ? old.map((d) => (d.id === id ? { ...d, stage } : d)) : [],
      );
      return { previous };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.previous) queryClient.setQueryData(qk.deals(), ctx.previous);
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: qk.deals() });
    },
  });

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const handleDragStart = useCallback((event: DragStartEvent) => {
    setActiveDealId(event.active.id as string);
  }, []);

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      setActiveDealId(null);
      const { active, over } = event;
      if (!over) return;

      const overData = over.data.current as { stage?: string; sortable?: { containerId: string } } | undefined;
      const targetStage =
        overData?.stage ??
        overData?.sortable?.containerId ??
        (over.id as string);

      if (!targetStage || !stagesQuery.data?.some(({ id }) => id === targetStage)) return;

      const deal = dealsQuery.data?.find((d) => d.id === active.id);
      if (!deal || deal.stage === targetStage) return;

      patchStage.mutate({ id: deal.id, stage: targetStage });
    },
    [dealsQuery.data, patchStage, stagesQuery.data],
  );

  if (dealsQuery.isLoading || stagesQuery.isLoading) {
    return <LoadingState message={t("crm.pipeline.loading")} />;
  }

  if (dealsQuery.isError || stagesQuery.isError) {
    const err = dealsQuery.error ?? stagesQuery.error;
    if (err instanceof ApiError && err.status === 401) {
      logout();
      navigate("/auth");
      return null;
    }
    return (
      <ErrorState
        message={t("crm.pipeline.error")}
        onRetry={() => { dealsQuery.refetch(); stagesQuery.refetch(); }}
      />
    );
  }

  const allDeals = dealsQuery.data ?? [];
  const stages = stagesQuery.data ?? [];
  const visibleDeals = companyId ? allDeals.filter((deal) => deal.company_id === companyId) : allDeals;

  const activeDeal = allDeals.find((d) => d.id === activeDealId);

  return (
    <>
    <div className="qf-crm-directory-toolbar">
      <h2>{t("crm.tab.pipeline")} <span className="qf-crm-count">{visibleDeals.length}</span></h2>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="secondary" onClick={() => setSettingsOpen(true)}>{copy.stages}</Button>
        <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>{t("crm.pipeline.newDeal")}</Button>
      </div>
    </div>
    {patchStage.isError && <p role="alert" className="qf-view-note">{copy.stageError}</p>}
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
      onDragCancel={() => setActiveDealId(null)}
    >
      {visibleDeals.length === 0 && <p className="qf-view-note">{t("crm.pipeline.empty")}</p>}
      <div className="qf-crm-pipeline" aria-label={t("crm.tab.pipeline")} tabIndex={0} role="region">
        {stages.map((stage) => {
          const colDeals = visibleDeals.filter((d) => d.stage === stage.id);
          return (
            <PipelineColumn
              key={stage.id}
              stage={stage.id}
              stageLabel={stageLabel(stage, t)}
              deals={colDeals}
              onCardClick={onDealClick}
            />
          );
        })}
      </div>

      <DragOverlay>
        {activeDeal ? <DealCard deal={activeDeal} isDragging /> : null}
      </DragOverlay>
    </DndContext>
    {createOpen && <DealFormDialog stages={stages} companyId={companyId} onClose={() => setCreateOpen(false)} />}
    {settingsOpen && <PipelineStagesDialog stages={stages} allDeals={allDeals} onClose={() => setSettingsOpen(false)} />}
    </>
  );
}

// ---------------------------------------------------------------------------
// Company modal (create + edit)
// ---------------------------------------------------------------------------

interface CompanyModalProps {
  open: boolean;
  onClose: () => void;
  existing?: Company;
}

function CompanyModal({ open, onClose, existing }: CompanyModalProps) {
  const t = useT();
  const queryClient = useQueryClient();
  const isEdit = !!existing;

  const [name, setName] = useState(existing?.name ?? "");
  const [domain, setDomain] = useState(existing?.domain ?? "");
  const [notes, setNotes] = useState(existing?.notes ?? "");
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setName(existing?.name ?? "");
    setDomain(existing?.domain ?? "");
    setNotes(existing?.notes ?? "");
    setError(null);
  };

  const handleClose = () => { reset(); onClose(); };

  const mutation = useMutation({
    mutationFn: () => {
      if (isEdit) {
        const body: PatchCompanyPayload = {};
        if (name !== existing!.name) body.name = name;
        if (domain !== (existing!.domain ?? "")) body.domain = domain || null;
        if (notes !== (existing!.notes ?? "")) body.notes = notes || null;
        return companies.patch(existing!.id, body);
      }
      const body: CreateCompanyPayload = {
        name,
        domain: domain || undefined,
        notes: notes || undefined,
      };
      return companies.create(body);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.companies() });
      queryClient.invalidateQueries({ queryKey: qk.deals() });
      queryClient.invalidateQueries({ queryKey: ["deal"] });
      handleClose();
    },
    onError: (err) => {
      setError(
        err instanceof ApiError
          ? err.message
          : t(isEdit ? "crm.companies.updateFailed" : "crm.companies.createFailed"),
      );
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!name.trim()) { setError(t("crm.companies.nameRequired")); return; }
    mutation.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={t(isEdit ? "crm.companies.editTitle" : "crm.companies.createTitle")}
      footer={
        <>
          <Button variant="secondary" onClick={handleClose} disabled={mutation.isPending}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" form="company-form" loading={mutation.isPending} disabled={!name.trim()}>
            {t(isEdit ? "crm.companies.save" : "common.create")}
          </Button>
        </>
      }
    >
      <form id="company-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          label={t("crm.companies.name")}
          required
          value={name}
          placeholder={t("crm.companies.namePlaceholder")}
          onChange={(e) => setName(e.target.value)}
        />
        <Input
          label={t("crm.companies.domain")}
          value={domain}
          placeholder={t("crm.companies.domainPlaceholder")}
          onChange={(e) => setDomain(e.target.value)}
        />
        <Input
          label={t("crm.companies.notes")}
          value={notes}
          placeholder={t("crm.companies.notesPlaceholder")}
          onChange={(e) => setNotes(e.target.value)}
        />
        {error && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">
            {error}
          </p>
        )}
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------------------
// Companies tab
// ---------------------------------------------------------------------------

function CompaniesTab({ companyId }: { companyId?: string }) {
  const t = useT();
  const { lang } = useLang();
  const copy = crmCopy[lang];
  const queryClient = useQueryClient();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<Company | null>(null);
  const [importOpen, setImportOpen] = useState(false);

  const companiesQuery = useQuery({
    queryKey: qk.companies(),
    queryFn: () => companies.list(),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => companies.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.companies() });
      queryClient.invalidateQueries({ queryKey: qk.deals() });
      queryClient.invalidateQueries({ queryKey: ["deal"] });
    },
  });

  const handleDelete = (company: Company) => {
    if (!window.confirm(t("crm.companies.deleteConfirm"))) return;
    deleteMutation.mutate(company.id);
  };

  if (companiesQuery.isLoading) {
    return <LoadingState message={t("crm.companies.loading")} />;
  }

  if (companiesQuery.isError) {
    const err = companiesQuery.error;
    if (err instanceof ApiError && err.status === 401) {
      logout();
      navigate("/auth");
      return null;
    }
    return (
      <ErrorState
        message={t("crm.companies.error")}
        onRetry={() => companiesQuery.refetch()}
      />
    );
  }

  const list = (companiesQuery.data ?? []).filter((company) => !companyId || company.id === companyId);

  return (
    <>
      <div className="qf-crm-directory-toolbar">
        <h2>{t("crm.tab.companies")} <span className="qf-crm-count">{list.length}</span></h2>
        <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => setImportOpen(true)}>{copy.importCsv}</Button>
        <Button size="sm" onClick={() => setCreateOpen(true)}>
          {t("crm.companies.newCompany")}
        </Button>
        </div>
      </div>

      {list.length === 0 ? (
        <EmptyState
          message={t("crm.companies.empty")}
          action={{ label: t("crm.companies.newCompany"), onClick: () => setCreateOpen(true) }}
        />
      ) : (
        <div className="qf-crm-table-scroll" role="region" aria-label={t("crm.tab.companies")} tabIndex={0}>
          <table className="qf-crm-table">
            <thead>
              <tr>
                <th scope="col">
                  {t("crm.companies.name")}
                </th>
                <th scope="col">
                  {t("crm.companies.domain")}
                </th>
                <th scope="col">
                  {t("crm.companies.notes")}
                </th>
                <td />
              </tr>
            </thead>
            <tbody>
              {list.map((company) => (
                <tr
                  key={company.id}
                  onClick={() => setEditing(company)}
                >
                  <th scope="row">
                    <button type="button" className="qf-crm-record-name">{company.name}</button>
                  </th>
                  <td>{company.domain ?? "—"}</td>
                  <td className="qf-crm-record-notes" title={company.notes ?? undefined}>
                    {company.notes ?? "—"}
                  </td>
                  <td className="qf-crm-row-actions">
                    <Link to={crmPath("companies", company.id)} className="qf-crm-record-name me-3"
                      onClick={(event) => event.stopPropagation()}>{copy.companyLinks}</Link>
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); handleDelete(company); }}
                      className="qf-crm-delete"
                      aria-label={t("crm.companies.delete")}
                    >
                      {t("crm.companies.delete")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <CompanyModal open={createOpen} onClose={() => setCreateOpen(false)} />
      {importOpen && <CrmImportDialog kind="companies" onClose={() => setImportOpen(false)} />}
      {editing && (
        <CompanyModal
          open
          onClose={() => setEditing(null)}
          existing={editing}
        />
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Contact modal (create + edit)
// ---------------------------------------------------------------------------

interface ContactModalProps {
  open: boolean;
  onClose: () => void;
  existing?: Contact;
  companiesList: Company[];
  initialCompanyId?: string;
}

function ContactModal({ open, onClose, existing, companiesList, initialCompanyId }: ContactModalProps) {
  const t = useT();
  const queryClient = useQueryClient();
  const isEdit = !!existing;

  const [displayName, setDisplayName] = useState(existing?.display_name ?? "");
  const [companyId, setCompanyId] = useState(existing?.company_id ?? initialCompanyId ?? "");
  const [email, setEmail] = useState(existing?.email ?? "");
  const [phone, setPhone] = useState(existing?.phone ?? "");
  const [title, setTitle] = useState(existing?.title ?? "");
  const [notes, setNotes] = useState(existing?.notes ?? "");
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setDisplayName(existing?.display_name ?? "");
    setCompanyId(existing?.company_id ?? initialCompanyId ?? "");
    setEmail(existing?.email ?? "");
    setPhone(existing?.phone ?? "");
    setTitle(existing?.title ?? "");
    setNotes(existing?.notes ?? "");
    setError(null);
  };

  const handleClose = () => { reset(); onClose(); };

  const mutation = useMutation({
    mutationFn: () => {
      if (isEdit) {
        const body: PatchContactPayload = {};
        if (displayName !== existing!.display_name) body.display_name = displayName;
        if (companyId !== (existing!.company_id ?? "")) body.company_id = companyId || null;
        if (email !== (existing!.email ?? "")) body.email = email || null;
        if (phone !== (existing!.phone ?? "")) body.phone = phone || null;
        if (title !== (existing!.title ?? "")) body.title = title || null;
        if (notes !== (existing!.notes ?? "")) body.notes = notes || null;
        return contacts.patch(existing!.id, body);
      }
      const body: CreateContactPayload = {
        display_name: displayName,
        company_id: companyId || undefined,
        email: email || undefined,
        phone: phone || undefined,
        title: title || undefined,
        notes: notes || undefined,
      };
      return contacts.create(body);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.contacts() });
      handleClose();
    },
    onError: (err) => {
      setError(
        err instanceof ApiError
          ? err.message
          : t(isEdit ? "crm.contacts.updateFailed" : "crm.contacts.createFailed"),
      );
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!displayName.trim()) { setError(t("crm.contacts.nameRequired")); return; }
    mutation.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={t(isEdit ? "crm.contacts.editTitle" : "crm.contacts.createTitle")}
      footer={
        <>
          <Button variant="secondary" onClick={handleClose} disabled={mutation.isPending}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" form="contact-form" loading={mutation.isPending} disabled={!displayName.trim()}>
            {t(isEdit ? "crm.contacts.save" : "common.create")}
          </Button>
        </>
      }
    >
      <form id="contact-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Input
          label={t("crm.contacts.displayName")}
          required
          value={displayName}
          placeholder={t("crm.contacts.namePlaceholder")}
          onChange={(e) => setDisplayName(e.target.value)}
        />
        <Select
          label={t("crm.contacts.company")}
          value={companyId}
          onChange={(e) => setCompanyId(e.target.value)}
        >
          <option value="">{t("crm.contacts.noCompany")}</option>
          {companiesList.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </Select>
        <Input
          label={t("crm.contacts.email")}
          type="email"
          value={email}
          placeholder={t("crm.contacts.emailPlaceholder")}
          onChange={(e) => setEmail(e.target.value)}
        />
        <Input
          label={t("crm.contacts.phone")}
          value={phone}
          placeholder={t("crm.contacts.phonePlaceholder")}
          onChange={(e) => setPhone(e.target.value)}
        />
        <Input
          label={t("crm.contacts.title")}
          value={title}
          placeholder={t("crm.contacts.titlePlaceholder")}
          onChange={(e) => setTitle(e.target.value)}
        />
        <Input
          label={t("crm.contacts.notes")}
          value={notes}
          placeholder={t("crm.contacts.notesPlaceholder")}
          onChange={(e) => setNotes(e.target.value)}
        />
        {error && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">
            {error}
          </p>
        )}
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------------------
// Contacts tab
// ---------------------------------------------------------------------------

interface ContactsTabProps {
  companiesList: Company[];
  companyId?: string;
}

function ContactsTab({ companiesList, companyId }: ContactsTabProps) {
  const t = useT();
  const { lang } = useLang();
  const copy = crmCopy[lang];
  const queryClient = useQueryClient();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<Contact | null>(null);
  const [importOpen, setImportOpen] = useState(false);

  const contactsQuery = useQuery({
    queryKey: qk.contacts(),
    queryFn: () => contacts.list(),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => contacts.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.contacts() });
    },
  });

  const handleDelete = (contact: Contact) => {
    if (!window.confirm(t("crm.contacts.deleteConfirm"))) return;
    deleteMutation.mutate(contact.id);
  };

  const companiesById = new Map(companiesList.map((c) => [c.id, c]));

  if (contactsQuery.isLoading) {
    return <LoadingState message={t("crm.contacts.loading")} />;
  }

  if (contactsQuery.isError) {
    const err = contactsQuery.error;
    if (err instanceof ApiError && err.status === 401) {
      logout();
      navigate("/auth");
      return null;
    }
    return (
      <ErrorState
        message={t("crm.contacts.error")}
        onRetry={() => contactsQuery.refetch()}
      />
    );
  }

  const list = (contactsQuery.data ?? []).filter((contact) => !companyId || contact.company_id === companyId);

  return (
    <>
      <div className="qf-crm-directory-toolbar">
        <h2>{t("crm.tab.contacts")} <span className="qf-crm-count">{list.length}</span></h2>
        <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => setImportOpen(true)}>{copy.importCsv}</Button>
        <Button size="sm" onClick={() => setCreateOpen(true)}>
          {t("crm.contacts.newContact")}
        </Button>
        </div>
      </div>

      {list.length === 0 ? (
        <EmptyState
          message={t("crm.contacts.empty")}
          action={{ label: t("crm.contacts.newContact"), onClick: () => setCreateOpen(true) }}
        />
      ) : (
        <div className="qf-crm-table-scroll" role="region" aria-label={t("crm.tab.contacts")} tabIndex={0}>
          <table className="qf-crm-table">
            <thead>
              <tr>
                <th scope="col">
                  {t("crm.contacts.displayName")}
                </th>
                <th scope="col">
                  {t("crm.contacts.company")}
                </th>
                <th scope="col">
                  {t("crm.contacts.email")}
                </th>
                <th scope="col">
                  {t("crm.contacts.phone")}
                </th>
                <th scope="col">
                  {t("crm.contacts.title")}
                </th>
                <td />
              </tr>
            </thead>
            <tbody>
              {list.map((contact) => (
                <tr
                  key={contact.id}
                  onClick={() => setEditing(contact)}
                >
                  <th scope="row">
                    <button type="button" className="qf-crm-record-name">{contact.display_name}</button>
                  </th>
                  <td>
                    {contact.company_id && companiesById.has(contact.company_id) ? (
                      <Link to={crmPath("companies", contact.company_id)} className="qf-crm-record-name"
                        onClick={(event) => event.stopPropagation()}>{companiesById.get(contact.company_id)?.name}</Link>
                    ) : t("crm.contacts.noCompany")}
                  </td>
                  <td>{contact.email ?? "—"}</td>
                  <td>{contact.phone ?? "—"}</td>
                  <td>{contact.title ?? "—"}</td>
                  <td className="qf-crm-row-actions">
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); handleDelete(contact); }}
                      className="qf-crm-delete"
                      aria-label={t("crm.contacts.delete")}
                    >
                      {t("crm.contacts.delete")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {createOpen && <ContactModal open onClose={() => setCreateOpen(false)} companiesList={companiesList} initialCompanyId={companyId} />}
      {importOpen && <CrmImportDialog kind="contacts" onClose={() => setImportOpen(false)} />}
      {editing && (
        <ContactModal
          open
          onClose={() => setEditing(null)}
          existing={editing}
          companiesList={companiesList}
        />
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Tab type
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// CrmPage
// ---------------------------------------------------------------------------

export function CrmPage() {
  const t = useT();
  const { lang } = useLang();
  const copy = crmCopy[lang];

  const [search, setSearch] = useSearchParams();
  const tabParam = search.get("tab");
  const companyParam = search.get("company");
  const activeTab = tabParam === "companies" || tabParam === "contacts" ? tabParam : "pipeline";
  const setActiveTab = (next: CrmTab) => {
    setSearch((old) => {
      const params = new URLSearchParams(old);
      params.set("tab", next);
      return params;
    });
  };
  const [selectedDealId, setSelectedDealId] = useState<string | null>(null);
  const embedded = isEmbedded();

  // Fetch first product for CreateTaskModal inside DealDrawer
  const productsQuery = useQuery({
    queryKey: qk.products(),
    queryFn: () => products.list(),
  });
  const productId = productsQuery.data?.[0]?.id;

  // Companies list is needed by both Companies tab and Contacts tab
  const companiesQuery = useQuery({
    queryKey: qk.companies(),
    queryFn: () => companies.list(),
  });
  const companiesList = companiesQuery.data ?? [];
  const company = companiesList.find((item) => item.id === companyParam);

  const tabs: { key: CrmTab; label: TranslationKey }[] = [
    { key: "pipeline", label: "crm.tab.pipeline" },
    { key: "companies", label: "crm.tab.companies" },
    { key: "contacts", label: "crm.tab.contacts" },
  ];

  function onTabKeyDown(event: KeyboardEvent<HTMLElement>) {
    const current = tabs.findIndex(({ key }) => key === activeTab);
    let next: number;
    switch (event.key) {
      case "ArrowLeft":
        next = (current + tabs.length - 1) % tabs.length;
        break;
      case "ArrowRight":
        next = (current + 1) % tabs.length;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = tabs.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    const key = tabs[next].key;
    setActiveTab(key);
    event.currentTarget.querySelector<HTMLButtonElement>(`#crm-tab-${key}`)?.focus();
  }

  return (
    <div className="qf-shell flex flex-col">
      {/* Topbar — hidden when embedded in a host (e.g. RIQ provides the shell). */}
      {!embedded && (
        <WorkspaceHeader />
      )}

      <main className="qf-main qf-workspace-view flex-1">
        <div className="qf-section-banner"><h1 className="qf-page-title">CRM</h1></div>
        <div className="qf-view-toolbar">
          <div className="qf-view-switch" aria-label="CRM" role="tablist" onKeyDown={onTabKeyDown}>
            {tabs.map(({ key, label }) => (
              <button
                key={key}
                id={`crm-tab-${key}`}
                type="button"
                onClick={() => setActiveTab(key)}
                aria-selected={activeTab === key}
                aria-controls={`crm-panel-${key}`}
                tabIndex={activeTab === key ? 0 : -1}
                role="tab"
              >
                {t(label)}
              </button>
            ))}
          </div>
          {companiesList.length > 0 && <Select id="crm-company-filter" label={copy.company} value={company?.id ?? ""}
            onChange={(event) => {
              const next = event.target.value;
              setSearch((old) => {
                const params = new URLSearchParams(old);
                if (next) params.set("company", next);
                else params.delete("company");
                return params;
              });
            }}>
            <option value="">{copy.allCompanies}</option>
            {companiesList.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </Select>}
        </div>
        <div id="crm-panel-pipeline" aria-labelledby="crm-tab-pipeline" role="tabpanel" hidden={activeTab !== "pipeline"}>
          {activeTab === "pipeline" && <PipelineTab onDealClick={setSelectedDealId} companyId={company?.id} />}
        </div>
        <div id="crm-panel-companies" aria-labelledby="crm-tab-companies" role="tabpanel" hidden={activeTab !== "companies"}>
          {activeTab === "companies" && <>
            {company && <CompanyRelated key={company.id} company={company} productId={productId} />}
            <CompaniesTab companyId={company?.id} />
          </>}
        </div>
        <div id="crm-panel-contacts" aria-labelledby="crm-tab-contacts" role="tabpanel" hidden={activeTab !== "contacts"}>
          {activeTab === "contacts" && <ContactsTab companiesList={companiesList} companyId={company?.id} />}
        </div>
      </main>

      {/* Deal drawer */}
      <DealDrawer
        dealId={selectedDealId}
        onClose={() => setSelectedDealId(null)}
        productId={productId}
      />
    </div>
  );
}
