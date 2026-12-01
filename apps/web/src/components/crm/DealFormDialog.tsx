import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { companies, contacts, deals, type Deal, type DealStageOption } from "../../lib/api";
import { stageLabel } from "../../lib/crm";
import { crmCopy } from "../../lib/crmCopy";
import { useLang, useT } from "../../lib/i18n";
import { qk } from "../../lib/queryKeys";
import { Button } from "../ui/Button";
import { Input, Textarea } from "../ui/Input";
import { Modal } from "../ui/Modal";
import { Select } from "../ui/Select";

export function DealFormDialog({ deal, stages, companyId, onClose }: {
  deal?: Deal;
  stages: DealStageOption[];
  companyId?: string;
  onClose: () => void;
}) {
  const { lang } = useLang();
  const copy = crmCopy[lang];
  const t = useT();
  const client = useQueryClient();
  const companyQuery = useQuery({ queryKey: qk.companies(), queryFn: companies.list });
  const contactQuery = useQuery({ queryKey: qk.contacts(), queryFn: () => contacts.list() });
  const [title, setTitle] = useState(deal?.title ?? "");
  const [company, setCompany] = useState(deal?.company_id ?? companyId ?? "");
  const [contact, setContact] = useState(deal?.contact_id ?? "");
  const [stage, setStage] = useState(deal?.stage ?? stages[0]?.id ?? "");
  const [notes, setNotes] = useState(deal?.notes ?? "");
  const [value, setValue] = useState(deal?.value?.toString() ?? "");
  const [currency, setCurrency] = useState(deal?.currency ?? "");
  const [date, setDate] = useState(deal?.expected_close ?? "");
  const availableContacts = contactQuery.data?.filter((item) => !company || item.company_id === company || item.id === contact);
  const mutation = useMutation({
    mutationFn: () => {
      const body = {
        title: title.trim(), company_id: company || null, contact_id: contact || null,
        stage, notes: notes.trim() || null, value: value === "" ? null : Number(value),
        currency: currency.trim() || null, expected_close: date || null,
      };
      return deal ? deals.patch(deal.id, body) : deals.create(body);
    },
    onSuccess: (saved) => {
      client.setQueryData(qk.deal(saved.id), saved);
      client.invalidateQueries({ queryKey: qk.deals() });
      onClose();
    },
  });
  const close = () => { if (!mutation.isPending) onClose(); };

  return (
    <Modal open onClose={close} title={deal ? copy.dealEdit : t("crm.pipeline.newDeal")}
      footer={<>
        <Button type="button" variant="secondary" disabled={mutation.isPending} onClick={close}>{t("common.cancel")}</Button>
        <Button type="submit" form="crm-deal-form" loading={mutation.isPending}
          disabled={!title.trim() || !stage || !companyQuery.isSuccess || !contactQuery.isSuccess}>{t("common.save")}</Button>
      </>}>
      <form id="crm-deal-form" className="space-y-4" onSubmit={(event) => { event.preventDefault(); mutation.mutate(); }}>
        <Input label={copy.dealTitle} value={title} required maxLength={500} data-modal-autofocus
          onChange={(event) => setTitle(event.target.value)} />
        <Select label={t("crm.drawer.stage")} value={stage} required onChange={(event) => setStage(event.target.value)}>
          {stages.map((item) => <option key={item.id} value={item.id}>{stageLabel(item, t)}</option>)}
        </Select>
        <div className="grid gap-3 sm:grid-cols-2">
          <Select label={copy.company} value={company} onChange={(event) => {
            const next = event.target.value;
            setCompany(next);
            if (next && contactQuery.data?.find((item) => item.id === contact)?.company_id !== next) setContact("");
          }}>
            <option value="">{copy.noCompany}</option>
            {companyQuery.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </Select>
          <Select label={copy.dealContact} value={contact} onChange={(event) => {
            const next = event.target.value;
            setContact(next);
            const parent = contactQuery.data?.find((item) => item.id === next)?.company_id;
            if (parent) setCompany(parent);
          }}>
            <option value="">{copy.noContact}</option>
            {availableContacts?.map((item) => <option key={item.id} value={item.id}>{item.display_name}</option>)}
          </Select>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label={t("crm.drawer.value")} type="number" step="0.01" value={value}
            onChange={(event) => setValue(event.target.value)} />
          <Input label={copy.dealCurrency} value={currency} maxLength={8}
            onChange={(event) => setCurrency(event.target.value)} />
        </div>
        <Input label={t("crm.drawer.expectedClose")} type="date" value={date} onChange={(event) => setDate(event.target.value)} />
        <Textarea label={copy.dealNotes} value={notes} onChange={(event) => setNotes(event.target.value)} />
        {(companyQuery.isError || contactQuery.isError || mutation.isError) && (
          <p role="alert" className="text-sm text-red-700">{mutation.isError ? copy.stageError : copy.loadError}</p>
        )}
      </form>
    </Modal>
  );
}
