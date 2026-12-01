import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { sprints, tasks, type Company } from "../../lib/api";
import { crmPath } from "../../lib/crm";
import { crmCopy } from "../../lib/crmCopy";
import { useLang, useT } from "../../lib/i18n";
import { qk } from "../../lib/queryKeys";
import { CreateTaskModal } from "../CreateTaskModal";
import { SprintModal } from "../SprintModal";
import { Button } from "../ui/Button";

export function CompanyRelated({ company, productId }: { company: Company; productId?: string }) {
  const { lang } = useLang();
  const copy = crmCopy[lang];
  const t = useT();
  const [dialog, setDialog] = useState<"task" | "sprint">();
  const tasksQuery = useQuery({ queryKey: qk.companyTasks(company.id), queryFn: () => tasks.list({ company_id: company.id }) });
  const sprintsQuery = useQuery({ queryKey: qk.companySprints(company.id), queryFn: () => sprints.list({ company_id: company.id }) });
  const taskLinks = tasksQuery.data?.map((task) => ({ id: task.id, name: task.title, url: `/board?task=${task.id}` }));
  const sprintLinks = sprintsQuery.data?.map((sprint) => ({
    id: sprint.id, name: sprint.name, url: `/timeline?sprint=${sprint.id}&product=${sprint.product_id}`,
  }));

  return (
    <section className="qf-panel qf-crm-related" aria-label={copy.companyLinks}>
      <header className="qf-crm-directory-toolbar">
        <h2>{company.name}</h2>
        <nav className="flex flex-wrap gap-3 text-sm" aria-label={copy.companyLinks}>
          <Link className="qf-crm-record-name" to={crmPath("contacts", company.id)}>{t("crm.tab.contacts")}</Link>
          <Link className="qf-crm-record-name" to={crmPath("pipeline", company.id)}>{t("crm.tab.pipeline")}</Link>
        </nav>
      </header>
      <div className="grid gap-3 sm:grid-cols-2">
        {([
          { title: copy.tasks, items: taskLinks, query: tasksQuery, add: copy.newTask, kind: "task" },
          { title: copy.sprints, items: sprintLinks, query: sprintsQuery, add: copy.newSprint, kind: "sprint" },
        ] as const).map(({ title, items, query, add, kind }) => <section key={kind} className="qf-crm-related-list">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">{title}</h3>
            {productId && <Button type="button" size="sm" variant="secondary" onClick={() => setDialog(kind)}>{add}</Button>}
          </div>
          {query.isError && <p className="text-sm text-red-700">{copy.loadError}</p>}
          {items?.length === 0 && <p className="text-sm text-gray-600">{copy.noLinks}</p>}
          {!!items?.length && <ul className="space-y-2 text-sm">{items.map((item) => (
            <li key={item.id}><Link to={item.url} className="qf-crm-record-name break-words">{item.name}</Link></li>
          ))}</ul>}
        </section>)}
      </div>
      {productId && dialog === "task" && <CreateTaskModal open productId={productId} defaultCompanyId={company.id}
        onClose={() => setDialog(undefined)} />}
      {productId && dialog === "sprint" && <SprintModal open mode="create" productId={productId} allSprints={[]}
        initialCompanyId={company.id} onClose={() => setDialog(undefined)} />}
    </section>
  );
}
