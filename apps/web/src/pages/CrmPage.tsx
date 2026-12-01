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
import { useNavigate } from "react-router-dom";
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
import { useT } from "../lib/i18n";
import { isEmbedded } from "../lib/embed";
import type { TranslationKey } from "../locales/en";
import { DealDrawer } from "../components/crm/DealDrawer";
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
// Constants
// ---------------------------------------------------------------------------

const DEAL_STAGES: DealStage[] = ["lead", "qualified", "proposal", "won", "lost"];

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
}

function PipelineTab({ onDealClick }: PipelineTabProps) {
  const t = useT();
  const queryClient = useQueryClient();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [activeDealId, setActiveDealId] = useState<string | null>(null);

  const dealsQuery = useQuery({
    queryKey: qk.deals(),
    queryFn: () => deals.list(),
  });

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

      if (!targetStage || !DEAL_STAGES.includes(targetStage as DealStage)) return;

      const deal = dealsQuery.data?.find((d) => d.id === active.id);
      if (!deal || deal.stage === targetStage) return;

      patchStage.mutate({ id: deal.id, stage: targetStage as DealStage });
    },
    [dealsQuery.data, patchStage],
  );

  if (dealsQuery.isLoading) {
    return <LoadingState message={t("crm.pipeline.loading")} />;
  }

  if (dealsQuery.isError) {
    const err = dealsQuery.error;
    if (err instanceof ApiError && err.status === 401) {
      logout();
      navigate("/auth");
      return null;
    }
    return (
      <ErrorState
        message={t("crm.pipeline.error")}
        onRetry={() => dealsQuery.refetch()}
      />
    );
  }

  const allDeals = dealsQuery.data ?? [];

  const activeDeal = allDeals.find((d) => d.id === activeDealId);

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
      onDragCancel={() => setActiveDealId(null)}
    >
      {allDeals.length === 0 && <p className="qf-view-note">{t("crm.pipeline.empty")}</p>}
      <div className="qf-crm-pipeline" aria-label={t("crm.tab.pipeline")} tabIndex={0} role="region">
        {DEAL_STAGES.map((stage) => {
          const colDeals = allDeals.filter((d) => d.stage === stage);
          return (
            <PipelineColumn
              key={stage}
              stage={stage}
              stageLabel={t(`crm.stage.${stage}` as TranslationKey)}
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
        if (domain !== (existing!.domain ?? "")) body.domain = domain || undefined;
        if (notes !== (existing!.notes ?? "")) body.notes = notes || undefined;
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

function CompaniesTab() {
  const t = useT();
  const queryClient = useQueryClient();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<Company | null>(null);

  const companiesQuery = useQuery({
    queryKey: qk.companies(),
    queryFn: () => companies.list(),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => companies.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: qk.companies() });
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

  const list = companiesQuery.data ?? [];

  return (
    <>
      <div className="qf-crm-directory-toolbar">
        <h2>{t("crm.tab.companies")} <span className="qf-crm-count">{list.length}</span></h2>
        <Button size="sm" onClick={() => setCreateOpen(true)}>
          {t("crm.companies.newCompany")}
        </Button>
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
}

function ContactModal({ open, onClose, existing, companiesList }: ContactModalProps) {
  const t = useT();
  const queryClient = useQueryClient();
  const isEdit = !!existing;

  const [displayName, setDisplayName] = useState(existing?.display_name ?? "");
  const [companyId, setCompanyId] = useState(existing?.company_id ?? "");
  const [email, setEmail] = useState(existing?.email ?? "");
  const [phone, setPhone] = useState(existing?.phone ?? "");
  const [title, setTitle] = useState(existing?.title ?? "");
  const [notes, setNotes] = useState(existing?.notes ?? "");
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setDisplayName(existing?.display_name ?? "");
    setCompanyId(existing?.company_id ?? "");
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
        if (companyId !== (existing!.company_id ?? "")) body.company_id = companyId || undefined;
        if (email !== (existing!.email ?? "")) body.email = email || undefined;
        if (phone !== (existing!.phone ?? "")) body.phone = phone || undefined;
        if (title !== (existing!.title ?? "")) body.title = title || undefined;
        if (notes !== (existing!.notes ?? "")) body.notes = notes || undefined;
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
          placeholder={t("crm.contacts.selectCompany")}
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
}

function ContactsTab({ companiesList }: ContactsTabProps) {
  const t = useT();
  const queryClient = useQueryClient();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<Contact | null>(null);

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

  const list = contactsQuery.data ?? [];

  return (
    <>
      <div className="qf-crm-directory-toolbar">
        <h2>{t("crm.tab.contacts")} <span className="qf-crm-count">{list.length}</span></h2>
        <Button size="sm" onClick={() => setCreateOpen(true)}>
          {t("crm.contacts.newContact")}
        </Button>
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
                    {contact.company_id ? (companiesById.get(contact.company_id)?.name ?? "—") : t("crm.contacts.noCompany")}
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

      <ContactModal open={createOpen} onClose={() => setCreateOpen(false)} companiesList={companiesList} />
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

type Tab = "pipeline" | "companies" | "contacts";

// ---------------------------------------------------------------------------
// CrmPage
// ---------------------------------------------------------------------------

export function CrmPage() {
  const t = useT();

  const [activeTab, setActiveTab] = useState<Tab>("pipeline");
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

  const tabs: { key: Tab; label: TranslationKey }[] = [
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
        </div>
        <div id="crm-panel-pipeline" aria-labelledby="crm-tab-pipeline" role="tabpanel" hidden={activeTab !== "pipeline"}>
          {activeTab === "pipeline" && <PipelineTab onDealClick={setSelectedDealId} />}
        </div>
        <div id="crm-panel-companies" aria-labelledby="crm-tab-companies" role="tabpanel" hidden={activeTab !== "companies"}>
          {activeTab === "companies" && <CompaniesTab />}
        </div>
        <div id="crm-panel-contacts" aria-labelledby="crm-tab-contacts" role="tabpanel" hidden={activeTab !== "contacts"}>
          {activeTab === "contacts" && <ContactsTab companiesList={companiesList} />}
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
