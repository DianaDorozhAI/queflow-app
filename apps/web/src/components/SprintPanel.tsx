// The active sprint at a glance: goal, window, capacity, and the burndown.
//
// Every number here is allowed to say "not known". Capacity with nothing set
// shows no bar (not a full one); tasks without an estimate are counted next to
// the hours rather than folded in as zeros; and the curve stops at today,
// because the rest of the window hasn't happened.

import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { clsx } from "clsx";
import { Link } from "react-router-dom";
import { companies, sprints as sprintsApi, type Sprint } from "../lib/api";
import { crmPath } from "../lib/crm";
import { isEmbedded } from "../lib/embed";
import { qk } from "../lib/queryKeys";
import { useT, useLang } from "../lib/i18n";
import { capacityReading, daysLeft, formatHours, formatWindow, sprintStateClass, sprintTone } from "../lib/sprints";
import { Button } from "./ui/Button";

interface Props {
  sprint: Sprint;
  /** Opens the edit dialog. */
  onEdit: () => void;
  /** Opens the close dialog (carry-over target picker). */
  onClose: () => void;
}

export function SprintPanel({ sprint, onEdit, onClose }: Props) {
  const t = useT();
  const { lang } = useLang();
  const companiesQuery = useQuery({
    queryKey: qk.companies(), queryFn: companies.list, enabled: isEmbedded() && !!sprint.company_id,
  });
  const company = companiesQuery.data?.find((item) => item.id === sprint.company_id);

  const burndownQuery = useQuery({
    queryKey: qk.sprintBurndown(sprint.id),
    queryFn: () => sprintsApi.burndown(sprint.id),
  });

  const capacity = useMemo(() => capacityReading(sprint), [sprint]);
  const left = daysLeft(sprint);
  const stats = sprint.stats;
  const openTasks = stats ? stats.tasks - stats.done : 0;

  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      {/* --- summary --- */}
      <div className="qf-sprint-card">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <h2 className="qf-sprint-card-title qf-sprint-tag" data-sprint-tone={sprintTone(sprint.id)}>{sprint.name}</h2>
          <span className={clsx("rounded-full px-2 py-0.5 text-[11px] font-medium", sprintStateClass(sprint.state))}>
            {t(`sprint.state.${sprint.state}` as never)}
          </span>
          <span className="ml-auto text-xs text-gray-600">{formatWindow(sprint, lang)}</span>
        </div>
        {company && <Link className="qf-crm-record-name mb-2 inline-flex text-sm"
          to={crmPath("companies", company.id)}>{company.name}</Link>}

        {sprint.goal ? (
          <p className="mb-3 text-sm leading-relaxed text-gray-600">{sprint.goal}</p>
        ) : (
          <p className="mb-3 text-xs italic text-gray-400">{t("sprint.noGoal")}</p>
        )}

        {/* Capacity — only drawn when someone stated one. */}
        <div className="mb-1 flex flex-wrap items-center justify-between gap-1 text-xs">
          <span className="text-gray-500">{t("sprint.capacity")}</span>
          {capacity.capacity === null ? (
            <span className="text-gray-400">{t("sprint.capacityUnset")}</span>
          ) : (
            <span className={capacity.over ? "text-amber-600" : "text-gray-500"}>
              {t("sprint.capacityValue")
                .replace("{planned}", formatHours(capacity.planned))
                .replace("{capacity}", formatHours(capacity.capacity))}
              {capacity.over ? ` · ${t("sprint.overloaded")}` : ""}
            </span>
          )}
        </div>
        {capacity.capacity !== null && (
          <div className="h-2 overflow-hidden rounded-full bg-gray-100">
            <div
              className={clsx("h-full", capacity.over ? "bg-amber-400" : "qf-gantt-progress")}
              style={{ width: `${Math.min(capacity.percent ?? 0, 100)}%` }}
            />
          </div>
        )}

        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-gray-500">
          <span>
            {t("sprint.tasks")} <span className="font-medium text-gray-800">{stats?.tasks ?? 0}</span>
          </span>
          <span>
            {t("sprint.done")} <span className="font-medium text-emerald-600">{stats?.done ?? 0}</span>
          </span>
          {(stats?.unestimated ?? 0) > 0 && (
            <span title={t("sprint.unestimatedHint")}>
              {t("sprint.unestimated")}{" "}
              <span className="font-medium text-gray-800">{stats?.unestimated}</span>
            </span>
          )}
          {left !== null && (
            <span className={left < 0 ? "text-rose-600" : undefined}>
              {left >= 0
                ? t("sprint.daysLeft").replace("{n}", String(left))
                : t("sprint.overrun").replace("{n}", String(Math.abs(left)))}
            </span>
          )}
        </div>

        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="ghost" onClick={onEdit}>
            {t("sprint.edit")}
          </Button>
          {sprint.state !== "closed" && (
            <Button size="sm" variant="ghost" onClick={onClose}>
              {openTasks > 0
                ? t("sprint.closeWithCarry").replace("{n}", String(openTasks))
                : t("sprint.close")}
            </Button>
          )}
        </div>
      </div>

      {/* --- burndown --- */}
      <div className="qf-sprint-card">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="qf-sprint-chart-heading">{t("sprint.burndown")}</h2>
          {burndownQuery.data && burndownQuery.data.unestimated > 0 && (
            <span className="text-[11px] text-gray-400" title={t("sprint.unestimatedHint")}>
              {t("sprint.notInCurve").replace("{n}", String(burndownQuery.data.unestimated))}
            </span>
          )}
        </div>

        {burndownQuery.isLoading ? (
          <div className="h-24 animate-pulse rounded bg-gray-100" />
        ) : burndownQuery.isError ? (
          <p className="text-xs text-rose-600">{t("sprint.burndownError")}</p>
        ) : (
          <Burndown data={burndownQuery.data!} />
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Burndown chart — a plain SVG; no chart library for two polylines.
// ---------------------------------------------------------------------------

function Burndown({ data }: { data: NonNullable<Awaited<ReturnType<typeof sprintsApi.burndown>>> }) {
  const t = useT();
  const total = Number(data.total_hours);

  if (data.points.length === 0 || total <= 0) {
    return <p className="py-6 text-center text-xs text-gray-400">{t("sprint.burndownEmpty")}</p>;
  }

  const W = 240;
  const H = 96;
  const padL = 8;
  const padB = 10;
  const span = Math.max(data.points.length - 1, 1);
  const x = (i: number) => padL + (i * (W - padL * 2)) / span;
  const y = (hours: number) => H - padB - (hours / total) * (H - padB - 8);

  const actual = data.points.map((p, i) => `${x(i)},${y(Number(p.remaining_hours))}`).join(" ");
  const ideal = data.points.map((p, i) => `${x(i)},${y(Number(p.ideal_hours))}`).join(" ");
  const last = data.points[data.points.length - 1];
  const behind = Number(last.remaining_hours) - Number(last.ideal_hours);

  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-24 w-full" role="img" aria-label={t("sprint.burndown")}>
        <line x1={padL} y1={H - padB} x2={W - padL} y2={H - padB} stroke="#e5e7eb" />
        <polyline points={ideal} fill="none" stroke="#d1d5db" strokeDasharray="4 4" />
        <polyline points={actual} fill="none" stroke="var(--qf-ink)" strokeWidth="2" />
        <circle cx={x(data.points.length - 1)} cy={y(Number(last.remaining_hours))} r="3" fill="var(--qf-ink)" />
      </svg>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-gray-500">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-0 w-3.5 border-t-2 border-dashed border-gray-300" />
          {t("sprint.ideal")}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-0 w-3.5 border-t-2 border-current text-gray-900" />
          {t("sprint.actual")}
        </span>
        {Math.abs(behind) >= 0.5 && (
          <span className={behind > 0 ? "text-amber-600" : "text-emerald-600"}>
            {behind > 0
              ? t("sprint.behind").replace("{n}", formatHours(behind))
              : t("sprint.ahead").replace("{n}", formatHours(Math.abs(behind)))}
          </span>
        )}
        {data.truncated_at && <span className="text-gray-400">{t("sprint.upToToday")}</span>}
      </div>
    </div>
  );
}
