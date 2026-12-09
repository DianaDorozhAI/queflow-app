// Presentational roadmap / Gantt grid. Pure layout over the model built in
// lib/gantt.ts: a horizontally-scrollable plot with a sticky time header, a
// sticky left label column, a sprint band, weekend shading, a "today" marker,
// collapsible groups, milestone diamonds — and bars that can be dragged and
// resized to plan.
//
// Dragging writes `start_date` / `due_date` through `onReschedule`. The bar
// follows the pointer optimistically and snaps to whole days; if the write
// fails the page clears the pending state and the bar returns to where the
// server still has it.

import { useEffect, useMemo, useRef, useState } from "react";
import { clsx } from "clsx";
import type { Member, Priority, Sprint } from "../lib/api";
import { useT, useLang } from "../lib/i18n";
import { sprintStateClass } from "../lib/sprints";
import {
  addDays,
  axisTicks,
  monthSegments,
  snapToDays,
  sprintBands,
  toISODate,
  xForDate,
  type BarState,
  type GanttBar,
  type GanttGroup,
  type GroupBy,
  type Milestone,
  type ScaleMode,
  type TimeScale,
} from "../lib/gantt";

// ---- layout constants (px) ----
const LEFT = 240;
const SPRINT_H = 26;
const HEADER_H = 52;
const GROUP_H = 36;
const ROW_H = 38;
const BAR_H = 22;
const HANDLE_W = 6;

// ---- bar palette, shared with the page legend ----
export const BAR_STATE_ORDER: BarState[] = ["planned", "active", "done", "overdue"];

const barClass: Record<BarState, string> = {
  planned: "qf-gantt-bar-planned",
  active: "qf-gantt-bar-active",
  done: "bg-emerald-100 text-emerald-900 ring-1 ring-inset ring-emerald-300",
  overdue: "bg-rose-100 text-rose-900 ring-1 ring-inset ring-rose-300",
};

export function barStateClass(state: BarState): string {
  return barClass[state];
}

const priorityDot: Record<Priority, string> = {
  high: "bg-rose-500",
  medium: "bg-amber-400",
  low: "bg-gray-300",
};

/** What a pointer drag is doing to a bar. */
type DragMode = "move" | "start" | "end";

interface DragState {
  taskId: string;
  mode: DragMode;
  originX: number;
  /** Day offsets applied so far, snapped. */
  deltaStart: number;
  deltaEnd: number;
}

export interface RescheduleInput {
  taskId: string;
  start: Date;
  end: Date;
}

// ---------------------------------------------------------------------------
// Tiny avatar — mirrors AssigneeChip's deterministic hue, sized for dense rows.
// ---------------------------------------------------------------------------

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function avatarHue(id: string): number {
  let hash = 0;
  for (let i = 0; i < id.length; i++) hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  return hash % 360;
}

function MiniAvatar({ member, size = 18 }: { member?: Member; size?: number }) {
  if (!member) {
    return (
      <span
        className="flex flex-shrink-0 items-center justify-center rounded-full border border-dashed border-gray-300 text-[9px] text-gray-300"
        style={{ width: size, height: size }}
        aria-hidden="true"
      >
        ?
      </span>
    );
  }
  return (
    <span
      className="flex flex-shrink-0 items-center justify-center rounded-full font-semibold text-white"
      style={{ width: size, height: size, backgroundColor: `hsl(${avatarHue(member.id)} 55% 48%)`, fontSize: size * 0.45 }}
      title={member.display_name}
      aria-hidden="true"
    >
      {initials(member.display_name)}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Props
// ---------------------------------------------------------------------------

interface Props {
  groups: GanttGroup[];
  scale: TimeScale;
  mode: ScaleMode;
  today: Date;
  groupBy: GroupBy;
  membersById: Map<string, Member>;
  sprints?: Sprint[];
  milestones?: Milestone[];
  onBarClick: (taskId: string) => void;
  /** Persist a dragged / resized bar. Omit to keep the chart read-only. */
  onReschedule?: (input: RescheduleInput) => void;
}

export function GanttChart({
  groups,
  scale: dataScale,
  mode,
  today,
  groupBy,
  membersById,
  sprints = [],
  milestones = [],
  onBarClick,
  onReschedule,
}: Props) {
  const t = useT();
  const { lang } = useLang();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [drag, setDrag] = useState<DragState | null>(null);
  const [plotMinWidth, setPlotMinWidth] = useState(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  // Mirror of `drag` for the pointer handlers. The commit on pointerup reads
  // this instead of a state updater: doing side effects inside setState fires
  // them twice under React StrictMode, which sent two PATCHes per drag.
  const dragRef = useRef<DragState | null>(null);
  // Set while a pointer drag is in flight, so the click that follows the
  // release doesn't also open the task drawer.
  const draggedRef = useRef(false);

  useEffect(() => {
    const scroll = scrollRef.current;
    if (!scroll) return;
    const measure = () => setPlotMinWidth(Math.max(280, scroll.clientWidth - LEFT));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(scroll);
    return () => observer.disconnect();
  }, []);

  const scale = useMemo(() => {
    const visibleDays = Math.ceil(plotMinWidth / dataScale.pxPerDay);
    if (visibleDays <= dataScale.days) return dataScale;
    return { ...dataScale, days: visibleDays, width: visibleDays * dataScale.pxPerDay };
  }, [dataScale, plotMinWidth]);

  const months = useMemo(() => monthSegments(scale), [scale]);
  const ticks = useMemo(() => axisTicks(scale, mode), [scale, mode]);
  const bands = useMemo(() => sprintBands(scale, sprints), [scale, sprints]);

  const grouped = groupBy !== "none";
  const showProcessRow = groupBy === "roadmap";
  const todayX = xForDate(scale, today);
  const bandH = bands.length > 0 ? SPRINT_H : 0;

  // Body height must mirror exactly what we render below so the gridline
  // overlay lines up (collapsed groups contribute only their header).
  const bodyH = useMemo(() => {
    let h = 0;
    for (const g of groups) {
      if (grouped) h += GROUP_H;
      if (!collapsed.has(g.key)) h += g.bars.length * ROW_H;
    }
    return h;
  }, [groups, grouped, collapsed]);

  const fmt = (d: Date) => d.toLocaleDateString(lang, { day: "numeric", month: "short" });

  const toggle = (key: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  // --- drag plumbing --------------------------------------------------------
  // Listeners live on window so a fast pointer that leaves the bar still moves
  // it, and a release outside the chart still commits.
  useEffect(() => {
    if (!drag || !onReschedule) return;

    const bar = findBar(groups, drag.taskId);
    if (!bar) return;

    const onMove = (e: PointerEvent) => {
      const days = snapToDays(e.clientX - drag.originX, scale);
      draggedRef.current = true;
      const prev = dragRef.current;
      if (!prev) return;
      const next = { ...prev };
      if (prev.mode === "move") {
        next.deltaStart = days;
        next.deltaEnd = days;
      } else if (prev.mode === "start") {
        // Never let the start cross the end: the shortest bar is one day.
        next.deltaStart = Math.min(days, bar.span - 1);
      } else {
        next.deltaEnd = Math.max(days, -(bar.span - 1));
      }
      dragRef.current = next;
      setDrag(next);
    };

    const onUp = () => {
      const finished = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      if (finished && (finished.deltaStart !== 0 || finished.deltaEnd !== 0)) {
        onReschedule({
          taskId: finished.taskId,
          start: addDays(bar.start, finished.deltaStart),
          end: addDays(bar.end, finished.deltaEnd),
        });
      }
      // Let the click event that follows this release pass before re-arming.
      window.setTimeout(() => {
        draggedRef.current = false;
      }, 0);
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, [drag, groups, onReschedule, scale]);

  const startDrag = (taskId: string, mode: DragMode, clientX: number) => {
    if (!onReschedule) return;
    const next: DragState = { taskId, mode, originX: clientX, deltaStart: 0, deltaEnd: 0 };
    dragRef.current = next;
    setDrag(next);
  };

  const dragOffsets = (taskId: string) =>
    drag && drag.taskId === taskId
      ? { start: drag.deltaStart, end: drag.deltaEnd }
      : { start: 0, end: 0 };

  const handleBarClick = (taskId: string) => {
    if (draggedRef.current) return;
    onBarClick(taskId);
  };

  return (
    <div
      ref={scrollRef}
      role="region"
      aria-label={t("timeline.title")}
      tabIndex={0}
      className={clsx(
        "qf-gantt-scroll overflow-auto",
        drag && "select-none",
      )}
    >
      <div className="relative" style={{ width: LEFT + scale.width }}>
        {/* ---- gridline / weekend / today background (plot area only) ---- */}
        <div
          className="pointer-events-none absolute z-0"
          style={{ left: LEFT, top: HEADER_H + bandH, width: scale.width, height: bodyH }}
        >
          {mode === "day" &&
            ticks.map(
              (tk, i) =>
                tk.weekend && (
                  <div
                    key={`wk${i}`}
                    className="absolute top-0 h-full bg-gray-50"
                    style={{ left: tk.x, width: scale.pxPerDay }}
                  />
                ),
            )}
          {ticks.map((tk, i) => (
            <div key={`gl${i}`} className="qf-gantt-grid-line absolute top-0 h-full border-l" style={{ left: tk.x }} />
          ))}
        </div>

        {/* ---- today line (above bars) ---- */}
        <div
          className="pointer-events-none absolute z-10"
          style={{ left: LEFT + todayX, top: HEADER_H + bandH - 6, width: 0, height: bodyH + 6 }}
        >
          <div className="qf-gantt-today-line absolute top-0 h-full border-l" />
          <div className="qf-gantt-today-tag absolute -left-px -top-5 -translate-x-1/2 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold">
            {t("timeline.today")}
          </div>
        </div>

        {/* ---- header (sticky top) ---- */}
        <div className="sticky top-0 z-20 flex" style={{ height: HEADER_H }}>
          <div
            className="qf-gantt-label qf-gantt-axis sticky left-0 z-30 flex items-end border-b border-r px-4 pb-2 text-xs font-semibold"
            style={{ width: LEFT }}
          >
            {showProcessRow ? t("timeline.processOrTask") : t("timeline.task")}
          </div>
          <div className="qf-gantt-axis relative border-b" style={{ width: scale.width, height: HEADER_H }}>
            {/* month bands */}
            {months.map((m, i) => (
              <div
                key={`m${i}`}
                className="qf-gantt-axis-tick absolute top-0 flex h-7 items-center border-l px-2 text-xs font-semibold capitalize"
                style={{ left: m.x, width: m.width }}
              >
                <span className="truncate">
                  {m.date.toLocaleDateString(lang, { month: "short" })}
                  {(m.date.getMonth() === 0 || i === 0) && ` ’${String(m.date.getFullYear()).slice(2)}`}
                </span>
              </div>
            ))}
            {/* unit ticks */}
            {mode !== "month" &&
              ticks.map((tk, i) => (
                <div
                  key={`t${i}`}
                  className={clsx(
                    "qf-gantt-axis-tick absolute top-7 border-l pl-1 text-[11px] tabular-nums",
                    tk.weekend && "opacity-75",
                  )}
                  style={{ left: tk.x }}
                >
                  {tk.date.getDate()}
                </div>
              ))}
            {/* milestones — a point in time, drawn once above the plot */}
            {milestones.map((ms) => {
              const x = xForDate(scale, ms.day);
              return (
                <button
                  key={ms.task.id}
                  type="button"
                  onClick={() => onBarClick(ms.task.id)}
                  className="absolute top-9 -translate-x-1/2 rounded-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
                  style={{ left: x }}
                  title={`${ms.task.title} · ${fmt(ms.day)}`}
                >
                  <span
                    className={clsx(
                      "block h-3 w-3 rotate-45 rounded-[2px]",
                      ms.missed ? "bg-rose-500" : "bg-amber-400",
                    )}
                  />
                </button>
              );
            })}
          </div>
        </div>

        {/* ---- sprint band ---- */}
        {bands.length > 0 && (
          <div className="sticky z-20 flex" style={{ top: HEADER_H, height: SPRINT_H }}>
            <div
              className="qf-gantt-label qf-gantt-axis sticky left-0 z-30 flex items-center border-b border-r px-4 text-xs"
              style={{ width: LEFT }}
            >
              {t("timeline.sprints")}
            </div>
            <div className="qf-gantt-axis relative border-b" style={{ width: scale.width, height: SPRINT_H }}>
              {bands.map((band) => (
                <div
                  key={band.sprint.id}
                  className={clsx(
                    "qf-gantt-sprint absolute top-1 flex h-[18px] items-center justify-center overflow-hidden rounded-full px-2 text-[11px] font-medium",
                    sprintStateClass(band.sprint.state),
                  )}
                  data-state={band.sprint.state}
                  style={{ left: band.x, width: Math.max(band.width - 2, 8) }}
                  title={`${band.sprint.name} · ${band.sprint.starts_on} → ${band.sprint.ends_on}`}
                >
                  <span className="truncate">{band.sprint.name}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* ---- body ---- */}
        {groups.map((g) => {
          const isCollapsed = collapsed.has(g.key);
          const frame = showProcessRow ? g.process : undefined;
          const env = frame ? barGeometry(frame, scale) : envelope(g.bars, scale);
          const pct = g.total > 0 ? Math.round((g.done / g.total) * 100) : 0;
          return (
            <div key={g.key}>
              {grouped && (
                <div className="flex" style={{ height: GROUP_H }}>
                  <button
                    type="button"
                    onClick={() => toggle(g.key)}
                    aria-expanded={!isCollapsed}
                    className="qf-gantt-label qf-gantt-group sticky left-0 z-10 flex items-center gap-2 border-b border-r px-4 text-left"
                    style={{ width: LEFT }}
                  >
                    <svg
                      className={clsx("h-3 w-3 flex-shrink-0 text-gray-400 transition-transform", isCollapsed && "-rotate-90")}
                      viewBox="0 0 20 20"
                      fill="currentColor"
                    >
                      <path
                        fillRule="evenodd"
                        d="M5.23 7.21a.75.75 0 011.06.02L10 11.17l3.71-3.94a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
                        clipRule="evenodd"
                      />
                    </svg>
                    {groupBy === "assignee" && <MiniAvatar member={g.member} size={18} />}
                    <span className="truncate text-sm font-semibold">{g.label}</span>
                    <span className="qf-gantt-count">{g.total}</span>
                    {g.overdue > 0 && (
                      <span className="flex-shrink-0 rounded-full bg-rose-100 px-1.5 text-xs font-medium text-rose-600">
                        {g.overdue}
                      </span>
                    )}
                  </button>
                  <div className="qf-gantt-group relative border-b" style={{ width: scale.width }}>
                    {env && (
                      <div
                        className={clsx(
                          "absolute top-1/2 -translate-y-1/2 overflow-hidden rounded-md",
                          frame
                            ? g.derivedDates
                              // Dates nobody set: an outline, not a filled bar —
                              // a computed frame is not a commitment.
                              ? "qf-gantt-inferred h-4 border border-dashed"
                              : "qf-gantt-frame h-4"
                            : "qf-gantt-frame h-2 rounded-full",
                        )}
                        style={{ left: env.x, width: env.width }}
                        title={
                          frame
                            ? `${fmt(frame.start)} → ${fmt(frame.end)}${g.derivedDates ? ` · ${t("timeline.derivedDates")}` : ""}`
                            : `${fmt(env.start)} → ${fmt(env.end)}`
                        }
                      >
                        {frame && !g.derivedDates && pct > 0 && (
                          <div className="qf-gantt-progress h-full" style={{ width: `${pct}%` }} />
                        )}
                      </div>
                    )}
                    <div className="absolute right-2 top-1/2 -translate-y-1/2 text-[10px] font-medium text-gray-400">
                      {g.done}/{g.total}
                    </div>
                  </div>
                </div>
              )}

              {!isCollapsed &&
                g.bars.map((bar) => (
                  <TaskRow
                    key={bar.task.id}
                    bar={bar}
                    scale={scale}
                    groupBy={groupBy}
                    member={bar.task.assignee_id ? membersById.get(bar.task.assignee_id) : undefined}
                    offsets={dragOffsets(bar.task.id)}
                    draggable={Boolean(onReschedule)}
                    onStartDrag={startDrag}
                    onClick={() => handleBarClick(bar.task.id)}
                    label={`${bar.task.title} · ${fmt(bar.start)} → ${fmt(bar.end)}${bar.hasDue ? "" : ` · ${t("timeline.noDue")}`}${bar.inferredStart ? ` · ${t("timeline.noStart")}` : ""}`}
                  />
                ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// One task row: sticky label cell + a positioned bar.
// ---------------------------------------------------------------------------

function TaskRow({
  bar,
  scale,
  groupBy,
  member,
  offsets,
  draggable,
  onStartDrag,
  onClick,
  label,
}: {
  bar: GanttBar;
  scale: TimeScale;
  groupBy: GroupBy;
  member?: Member;
  offsets: { start: number; end: number };
  draggable: boolean;
  onStartDrag: (taskId: string, mode: DragMode, clientX: number) => void;
  onClick: () => void;
  label: string;
}) {
  const start = addDays(bar.start, offsets.start);
  const end = addDays(bar.end, offsets.end);
  const x = xForDate(scale, start);
  const spanDays = Math.max(Math.round((end.getTime() - start.getTime()) / 86_400_000) + 1, 1);
  const width = Math.max(spanDays * scale.pxPerDay - 1, 6);
  const insideLabel = width > 60;
  const dragging = offsets.start !== 0 || offsets.end !== 0;

  const grab = (mode: DragMode) => (e: React.PointerEvent) => {
    if (!draggable) return;
    e.stopPropagation();
    e.preventDefault();
    onStartDrag(bar.task.id, mode, e.clientX);
  };

  return (
    <div className="group flex" style={{ height: ROW_H }}>
      {/* label cell */}
      <div
        className="qf-gantt-label qf-gantt-task sticky left-0 z-10 flex items-center gap-2 border-b border-r px-4"
        style={{ width: LEFT }}
      >
        <span className={clsx("h-2 w-2 flex-shrink-0 rounded-full", priorityDot[bar.task.priority])} title={bar.task.priority} />
        <span className="flex-1 truncate text-sm text-gray-700" title={bar.task.title}>
          {bar.task.title}
        </span>
        {groupBy !== "assignee" && <MiniAvatar member={member} size={18} />}
      </div>

      {/* plot cell */}
      <div className="relative border-b border-gray-100" style={{ width: scale.width }}>
        <div
          className={clsx(
            "qf-gantt-bar absolute top-1/2 flex -translate-y-1/2 items-center rounded-full shadow-xs transition-shadow",
            dragging && "shadow-md ring-2 ring-brand-400",
            // A start nobody stated is drawn as a dashed outline: the bar is a
            // guess from the creation date, not a plan.
            bar.inferredStart ? "qf-gantt-inferred border border-dashed" : barStateClass(bar.state),
          )}
          style={{ left: x, width, height: BAR_H }}
        >
          {draggable && (
            <span
              onPointerDown={grab("start")}
              className="absolute left-0 top-0 h-full cursor-ew-resize rounded-l-md hover:bg-black/10"
              style={{ width: HANDLE_W }}
              aria-hidden="true"
            />
          )}
          <button
            type="button"
            onPointerDown={grab("move")}
            onClick={onClick}
            className={clsx(
              "h-full w-full overflow-hidden px-2 text-left text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500",
              draggable && "cursor-grab active:cursor-grabbing",
              bar.inferredStart && "text-gray-600",
            )}
            title={label}
          >
            {insideLabel && <span className="truncate">{bar.task.title}</span>}
          </button>
          {draggable && (
            <span
              onPointerDown={grab("end")}
              className="absolute right-0 top-0 h-full cursor-ew-resize rounded-r-md hover:bg-black/10"
              style={{ width: HANDLE_W }}
              aria-hidden="true"
            />
          )}
        </div>
        {!insideLabel && (
          <span
            className="pointer-events-none absolute top-1/2 -translate-y-1/2 whitespace-nowrap text-xs text-gray-500"
            style={{ left: x + width + 6 }}
          >
            {bar.task.title}
          </span>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Geometry helpers
// ---------------------------------------------------------------------------

function findBar(groups: GanttGroup[], taskId: string): GanttBar | null {
  for (const g of groups) {
    for (const b of g.bars) if (b.task.id === taskId) return b;
    if (g.process && g.process.task.id === taskId) return g.process;
  }
  return null;
}

function barGeometry(bar: GanttBar, scale: TimeScale): { x: number; width: number; start: Date; end: Date } {
  const x = xForDate(scale, bar.start);
  const width = Math.max(bar.span * scale.pxPerDay - 1, 4);
  return { x, width, start: bar.start, end: bar.end };
}

/** Group envelope — earliest start to latest end across the group's bars. */
function envelope(bars: GanttBar[], scale: TimeScale): { x: number; width: number; start: Date; end: Date } | null {
  if (bars.length === 0) return null;
  let start = bars[0].start;
  let end = addDays(bars[0].start, bars[0].span);
  for (const b of bars) {
    if (b.start < start) start = b.start;
    const e = addDays(b.start, b.span);
    if (e > end) end = e;
  }
  const x = xForDate(scale, start);
  const width = Math.max((end.getTime() - start.getTime()) / 86_400_000 * scale.pxPerDay - 1, 4);
  return { x, width, start, end: addDays(end, -1) };
}

/** Wire format for a dragged bar — exported so the page writes the same dates
 *  the chart drew (built by parts, never via toISOString). */
export function rescheduleToPayload(input: RescheduleInput): { start_date: string; due_date: string } {
  return { start_date: toISODate(input.start), due_date: toISODate(input.end) };
}
