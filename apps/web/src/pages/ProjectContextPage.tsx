import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ProjectContextContent, contextCopy } from "../components/ProjectContextDialog";
import { WorkspaceHeader } from "../components/WorkspaceHeader";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/StateViews";
import { products } from "../lib/api";
import { useLang } from "../lib/i18n";
import { qk } from "../lib/queryKeys";

export function ProjectContextPage() {
  const { lang } = useLang();
  const copy = contextCopy[lang];
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const query = useQuery({ queryKey: qk.products(), queryFn: () => products.list() });
  const projects = query.data ?? [];
  const project = projects.find(({ id }) => id === params.get("project")) ?? projects[0];

  return <div className="qf-shell flex flex-col">
    <WorkspaceHeader />
    <main className="qf-main flex-1">
      <div className="mx-auto max-w-5xl">
        <div className="qf-section-banner flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="qf-page-title">{copy.title}</h1>
            <p className="text-sm">{copy.subtitle}</p>
          </div>
          {project && projects.length > 1 && <label className="flex min-w-0 flex-col gap-1 text-sm font-medium">
            {copy.project}
            <select className="qf-control min-w-0 max-w-full border border-gray-300 bg-white px-3 py-2"
              value={project.id} onChange={(event) => setParams({ project: event.target.value })}>
              {projects.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>}
        </div>
        {query.isPending ? <LoadingState message={copy.loading} /> :
          query.isError ? <ErrorState message={copy.error} onRetry={() => query.refetch()} /> :
          project ? <ProjectContextContent key={project.id} productId={project.id} fullPage
            onOpenTask={(id) => navigate(`/board?${new URLSearchParams({ task: id, product: project.id })}`)} /> :
          <EmptyState message={copy.noProject} />}
      </div>
    </main>
  </div>;
}
