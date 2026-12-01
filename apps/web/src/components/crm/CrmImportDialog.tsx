import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError, crmImport, type CrmImportKind, type CrmImportReport } from "../../lib/api";
import { crmCopy } from "../../lib/crmCopy";
import { useLang, useT } from "../../lib/i18n";
import { qk } from "../../lib/queryKeys";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";

const templates = {
  ru: {
    companies: "Название;Домен;Заметки\r\nПример;example.com;\r\n",
    contacts: "Имя;Компания;Email;Телефон;Должность;Заметки\r\nАнна Пример;example.com;anna@example.com;;;\r\n",
  },
  en: {
    companies: "Name,Domain,Notes\r\nExample,example.com,\r\n",
    contacts: "Name,Company,Email,Phone,Title,Notes\r\nAnna Example,example.com,anna@example.com,,,\r\n",
  },
};

export function CrmImportDialog({ kind, onClose }: { kind: CrmImportKind; onClose: () => void }) {
  const { lang } = useLang();
  const t = useT();
  const copy = crmCopy[lang];
  const client = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<CrmImportReport>();
  const [completed, setCompleted] = useState(false);
  const isContact = kind === "contacts";
  const mutation = useMutation({
    mutationFn: ({ file, preview }: { file: File; preview: boolean }) => crmImport(kind, file, preview),
    onSuccess: (result, { preview }) => {
      setReport(result);
      setCompleted(!preview);
      if (!preview) client.invalidateQueries({ queryKey: isContact ? qk.contacts() : qk.companies() });
    },
  });
  const errorLabel = (reason: string | null) => reason && Object.hasOwn(copy.importErrors, reason)
    ? copy.importErrors[reason as keyof typeof copy.importErrors]
    : copy.invalidRow;
  const close = () => { if (!mutation.isPending) onClose(); };

  return (
    <Modal open onClose={close} title={isContact ? copy.contactImport : copy.companyImport}
      description={isContact ? copy.contactInstructions : copy.companyInstructions}
      footer={<>
        <Button type="button" variant="secondary" onClick={close} disabled={mutation.isPending}>
          {completed ? t("drawer.close") : t("common.cancel")}
        </Button>
        {!completed && <Button type="button" loading={mutation.isPending} disabled={!file || !report?.ready}
          onClick={() => { if (file) mutation.mutate({ file, preview: false }); }}>
          {copy.importAction}
        </Button>}
      </>}>
      <div className="space-y-4">
        {!completed && <div className="qf-crm-import-field">
          <input id="crm-csv-file" type="file" className="sr-only" accept=".csv,text/csv" data-modal-autofocus
            disabled={mutation.isPending} onChange={(event) => {
              const next = event.target.files?.[0];
              if (!next) return;
              event.target.value = "";
              setFile(next);
              setReport(undefined);
              mutation.mutate({ file: next, preview: true });
            }} />
          <label htmlFor="crm-csv-file">{copy.upload}</label>
          {file && <span className="break-all text-xs text-gray-600">{file.name}</span>}
          <a className="qf-crm-record-name"
            href={`data:text/csv;charset=utf-8,${encodeURIComponent("\ufeff" + templates[lang][kind])}`}
            download={`queflow-${kind}.csv`}>{copy.template}</a>
        </div>}
        {mutation.isError && <p role="alert" className="text-sm text-red-700">
          {errorLabel(mutation.error instanceof ApiError ? mutation.error.message : null)}
        </p>}
        {report && <>
          <p role="status" className="flex flex-wrap gap-2 text-sm">
            <span className="qf-workflow-state">{completed ? copy.imported : copy.ready} · {report.ready}</span>
            <span className="qf-crm-count">{copy.duplicate} · {report.duplicates}</span>
            <span className="qf-crm-count">{copy.invalid} · {report.invalid}</span>
          </p>
          <div className="qf-crm-import-preview" role="region" aria-label={copy.preview} tabIndex={0}>
            <table className="qf-crm-table">
              <thead><tr>
                <th scope="col">{copy.row}</th>
                <th scope="col">{t(isContact ? "crm.contacts.displayName" : "crm.companies.name")}</th>
                <th scope="col">{copy.status}</th>
              </tr></thead>
              <tbody>{report.rows.map((row) => <tr key={row.line}>
                <td>{row.line}</td>
                <td className="break-words">{row.name || "—"}{row.company && <p className="text-xs text-gray-600">{row.company}</p>}</td>
                <td>{row.status === "ready" ? (completed ? copy.imported : copy.ok)
                  : row.status === "duplicate" ? copy.skipped : errorLabel(row.reason)}</td>
              </tr>)}</tbody>
            </table>
          </div>
        </>}
      </div>
    </Modal>
  );
}
