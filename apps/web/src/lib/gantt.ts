// Pure logic for the roadmap / Gantt view — no React, so it stays easy to
// reason about (and unit-test later).
//
// Where a bar comes from
// ----------------------
// A task carries a *planned* window: `start_date` → `due_date`. Either half may
// be missing, and the two cases are not the same:
//   • no start  → we fall back to `created_at` and mark the bar `inferredStart`,
//                 so the UI can draw it as a guess rather than as a plan;
//   • no end    → `updated_at` (last activity), marked `hasDue: false`.
// A task is "overdue" only when it has a real planned end in the past and isn't
// in a completed status — we never invent a deadline a task doesn't have.
//
// A *process* (the Epic-like container task) is a roadmap row: it uses its own
// dates when someone set them, otherwise the envelope of its children — and
// says which of the two it is (`derivedDates`), because a computed frame is not
// a commitment.

import type { Member, Priority, Sprint, Status, Task } from "./api";

const MS_PER_DAY = 86_400_000;

// ---------------------------------------------------------------------------
// Date helpers — everything works at local-midnight day granularity.
// ---------------------------------------------------------------------------

/** Parse a `YYYY-MM-DD` (due_date) or ISO timestamp (created_at) into a local
 *  midnight Date. Date-only strings are parsed by parts to dodge UTC shifting. */
export function toDay(value: string): Date {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const d = new Date(value);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

/** Local midnight of the current day. */
export function todayStart(): Date {
  const n = new Date();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate());
}

export function addDays(d: Date, n: number): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
}

/** Whole calendar days from `a` to `b` (b − a). */
export function daysBetween(a: Date, b: Date): number {
  return Math.round((b.getTime() - a.getTime()) / MS_PER_DAY);
}

export function isWeekend(d: Date): boolean {
  const day = d.getDay();
  return day === 0 || day === 6;
}

/** `YYYY-MM-DD` in local time — the wire format for `start_date` / `due_date`.
 *  Built by parts, never via toISOString(), which would shift the day in any
 *  timezone east or west of UTC. */
export function toISODate(d: Date): string {
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${mm}-${dd}`;
}

// ---------------------------------------------------------------------------
// Status category
// ---------------------------------------------------------------------------

/** Resolve a status id to its workflow category, falling back to a heuristic
 *  for the default workflow when the product config omits `category`. */
export function statusCategory(statusId: string, statusesById: Map<string, Status>): string {
  const cat = statusesById.get(statusId)?.category;
  if (cat) return cat;
  if (statusId === "done") return "completed";
  if (statusId === "in_progress" || statusId === "review" || statusId === "awaiting_review")
    return "started";
  if (statusId === "backlog") return "backlog";
  return "unstarted";
}

// ---------------------------------------------------------------------------
// Bars
// ---------------------------------------------------------------------------

export type BarState = "planned" | "active" | "done" | "overdue";

export interface GanttBar {
  task: Task;
  start: Date;
  /** Inclusive last day of the bar. */
  end: Date;
  /** Whole-day duration, always ≥ 1. */
  span: number;
  state: BarState;
  /** True when `end` came from a real planned date (due_date / target_date). */
  hasDue: boolean;
  /** True when `start` was inferred from created_at, not planned by anyone. */
  inferredStart: boolean;
}

/** A planned end taken from `due_date`, else a `target_date`-style custom field. */
function plannedEnd(task: Task): Date | null {
  if (task.due_date) return toDay(task.due_date);
  const td = task.custom_fields?.["target_date"];
  if (typeof td === "string" && /^\d{4}-\d{2}-\d{2}/.test(td)) return toDay(td);
  return null;
}

/** A planned start — only from `start_date`; there is no honest substitute. */
function plannedStart(task: Task): Date | null {
  return task.start_date ? toDay(task.start_date) : null;
}

export function buildBar(task: Task, statusesById: Map<string, Status>, today: Date): GanttBar {
  const planStart = plannedStart(task);
  const start = planStart ?? toDay(task.created_at);
  const planned = plannedEnd(task);
  let end = planned ?? toDay(task.updated_at);
  if (end < start) end = start;

  const span = Math.max(daysBetween(start, end) + 1, 1);

  const category = statusCategory(task.status, statusesById);
  let state: BarState;
  if (category === "completed") state = "done";
  else if (planned && planned < today) state = "overdue";
  else if (category === "started") state = "active";
  else state = "planned";

  return {
    task,
    start,
    end,
    span,
    state,
    hasDue: planned !== null,
    inferredStart: planStart === null,
  };
}

/** True for the task type that marks a point in time rather than a stretch of
 *  work — drawn as a diamond on its due date, not as a bar. */
export function isMilestone(task: Task): boolean {
  return task.type_key === "milestone";
}

export interface Milestone {
  task: Task;
  day: Date;
  /** Past its date and not in a completed status. */
  missed: boolean;
}

/** Milestones that can actually be placed — one without a date has nothing to
 *  point at, so it is left out here and listed by the page instead. */
export function buildMilestones(
  tasks: Task[],
  statusesById: Map<string, Status>,
  today: Date,
): Milestone[] {
  const out: Milestone[] = [];
  for (const task of tasks) {
    if (!isMilestone(task)) continue;
    const end = plannedEnd(task);
    if (!end) continue;
    const done = statusCategory(task.status, statusesById) === "completed";
    out.push({ task, day: end, missed: !done && end < today });
  }
  return out.sort((a, b) => a.day.getTime() - b.day.getTime());
}

// ---------------------------------------------------------------------------
// Grouping
// ---------------------------------------------------------------------------

export type GroupBy = "roadmap" | "none" | "assignee" | "area" | "status" | "priority";

export interface GanttGroup {
  key: string;
  label: string;
  /** Optional member behind the group (assignee mode) — lets the UI draw an avatar. */
  member?: Member;
  /** The process task this row stands for (roadmap mode) — its own bar. */
  process?: GanttBar;
  /** True when the process bar was computed from its children rather than set. */
  derivedDates?: boolean;
  bars: GanttBar[];
  total: number;
  done: number;
  overdue: number;
}

export interface GroupContext {
  membersById: Map<string, Member>;
  /** Ordered status list — drives group order in `status` mode. */
  statuses: Status[];
  labels: {
    unassigned: string;
    noArea: string;
    noProcess: string;
    priority: Record<Priority, string>;
  };
}

const UNASSIGNED = " unassigned";
const NO_AREA = " noarea";
const NO_PROCESS = " noprocess";
const PRIORITY_ORDER: Priority[] = ["high", "medium", "low"];

/** Top-level segment of an `area_path` like "Analytics / Dashboard / KPI". */
export function topArea(areaPath: string | undefined): string | null {
  if (!areaPath) return null;
  const head = areaPath.split(" / ")[0]?.trim();
  return head || null;
}

function barSorter(a: GanttBar, b: GanttBar): number {
  const byStart = a.start.getTime() - b.start.getTime();
  if (byStart !== 0) return byStart;
  const bySpan = b.span - a.span;
  if (bySpan !== 0) return bySpan;
  return a.task.title.localeCompare(b.task.title);
}

/** Bucket bars into ordered groups for the chosen dimension. */
export function buildGroups(bars: GanttBar[], groupBy: GroupBy, ctx: GroupContext): GanttGroup[] {
  if (groupBy === "roadmap") return buildRoadmap(bars, ctx);

  if (groupBy === "none") {
    const sorted = [...bars].sort(barSorter);
    return [makeGroup("all", "", sorted, undefined)];
  }

  const buckets = new Map<string, GanttBar[]>();
  const push = (key: string, bar: GanttBar) => {
    const arr = buckets.get(key);
    if (arr) arr.push(bar);
    else buckets.set(key, [bar]);
  };

  for (const bar of bars) {
    const t = bar.task;
    if (groupBy === "assignee") push(t.assignee_id ?? UNASSIGNED, bar);
    else if (groupBy === "area") push(topArea(t.area_path) ?? NO_AREA, bar);
    else if (groupBy === "status") push(t.status, bar);
    else push(t.priority, bar);
  }

  const groups: GanttGroup[] = [];
  for (const [key, list] of buckets) {
    list.sort(barSorter);
    groups.push(makeGroup(key, groupLabel(key, groupBy, ctx), list, groupMember(key, groupBy, ctx)));
  }

  groups.sort(
    (a, b) =>
      groupOrder(a.key, groupBy, ctx) - groupOrder(b.key, groupBy, ctx) ||
      a.label.localeCompare(b.label),
  );
  return groups;
}

/** Roadmap mode: one row per process, its tasks nested underneath.
 *
 * A process row carries its own bar. When the process has no dates of its own
 * the bar is the envelope of its children and is flagged `derivedDates`, so the
 * chart can draw it as an outline — a frame nobody committed to is not a plan.
 * Tasks belonging to no process land in a trailing group; they are not dropped,
 * and they are not silently folded into someone else's row.
 */
function buildRoadmap(bars: GanttBar[], ctx: GroupContext): GanttGroup[] {
  const processBars = new Map<string, GanttBar>();
  const children = new Map<string, GanttBar[]>();
  const loose: GanttBar[] = [];

  for (const bar of bars) {
    if (bar.task.type_key === "process") processBars.set(bar.task.id, bar);
  }
  for (const bar of bars) {
    const t = bar.task;
    if (t.type_key === "process") continue;
    const parent = t.parent_id;
    // A parent we can't see (filtered out, or deleted) must not swallow the
    // task — it goes to the trailing group instead of vanishing.
    if (parent && processBars.has(parent)) {
      const arr = children.get(parent);
      if (arr) arr.push(bar);
      else children.set(parent, [bar]);
    } else {
      loose.push(bar);
    }
  }

  const groups: GanttGroup[] = [];
  for (const [id, processBar] of processBars) {
    const kids = (children.get(id) ?? []).sort(barSorter);
    const hasOwnDates = Boolean(processBar.task.start_date || processBar.task.due_date);
    const frame = hasOwnDates ? processBar : envelopeBar(processBar, kids);
    const group = makeGroup(id, processBar.task.title, kids, undefined);
    group.process = frame;
    group.derivedDates = !hasOwnDates && kids.length > 0;
    groups.push(group);
  }

  groups.sort((a, b) => {
    const at = a.process?.start.getTime() ?? 0;
    const bt = b.process?.start.getTime() ?? 0;
    return at - bt || a.label.localeCompare(b.label);
  });

  if (loose.length > 0) {
    groups.push(makeGroup(NO_PROCESS, ctx.labels.noProcess, loose.sort(barSorter), undefined));
  }
  return groups;
}

/** A process bar stretched over its children (used when it has no own dates). */
function envelopeBar(processBar: GanttBar, kids: GanttBar[]): GanttBar {
  if (kids.length === 0) return processBar;
  let start = kids[0].start;
  let end = kids[0].end;
  for (const k of kids) {
    if (k.start < start) start = k.start;
    if (k.end > end) end = k.end;
  }
  return {
    ...processBar,
    start,
    end,
    span: Math.max(daysBetween(start, end) + 1, 1),
    inferredStart: true,
  };
}

function makeGroup(
  key: string,
  label: string,
  bars: GanttBar[],
  member: Member | undefined,
): GanttGroup {
  let done = 0;
  let overdue = 0;
  for (const b of bars) {
    if (b.state === "done") done++;
    else if (b.state === "overdue") overdue++;
  }
  return { key, label, member, bars, total: bars.length, done, overdue };
}

function groupMember(key: string, groupBy: GroupBy, ctx: GroupContext): Member | undefined {
  if (groupBy !== "assignee" || key === UNASSIGNED) return undefined;
  return ctx.membersById.get(key);
}

function groupLabel(key: string, groupBy: GroupBy, ctx: GroupContext): string {
  switch (groupBy) {
    case "assignee":
      return key === UNASSIGNED ? ctx.labels.unassigned : ctx.membersById.get(key)?.display_name ?? key;
    case "area":
      return key === NO_AREA ? ctx.labels.noArea : key;
    case "status":
      return ctx.statuses.find((s) => s.id === key)?.name ?? key;
    case "priority":
      return ctx.labels.priority[key as Priority] ?? key;
    default:
      return key;
  }
}

/** Sort index so groups read in a sensible order (special buckets last). */
function groupOrder(key: string, groupBy: GroupBy, ctx: GroupContext): number {
  switch (groupBy) {
    case "assignee":
      return key === UNASSIGNED ? Number.MAX_SAFE_INTEGER : 0;
    case "area":
      return key === NO_AREA ? Number.MAX_SAFE_INTEGER : 0;
    case "status": {
      const idx = ctx.statuses.findIndex((s) => s.id === key);
      return idx === -1 ? Number.MAX_SAFE_INTEGER : idx;
    }
    case "priority": {
      const idx = PRIORITY_ORDER.indexOf(key as Priority);
      return idx === -1 ? Number.MAX_SAFE_INTEGER : idx;
    }
    default:
      return 0;
  }
}

// ---------------------------------------------------------------------------
// Time scale + axis ticks
// ---------------------------------------------------------------------------

export type ScaleMode = "day" | "week" | "fortnight" | "month";

export const PX_PER_DAY: Record<ScaleMode, number> = { day: 44, week: 20, fortnight: 12, month: 6 };

export interface TimeScale {
  /** Domain start (local midnight), a few days before the earliest bar. */
  start: Date;
  /** Total day count across the domain. */
  days: number;
  pxPerDay: number;
  /** Total pixel width of the plotted area. */
  width: number;
}

/** The domain spans every bar, plus the sprint windows and milestones so a
 *  sprint planned beyond the current work still has room on the axis. */
export function buildScale(
  bars: GanttBar[],
  mode: ScaleMode,
  today: Date,
  extras: { sprints?: Sprint[]; milestones?: Milestone[] } = {},
): TimeScale {
  let min = today;
  let max = today;
  for (const b of bars) {
    if (b.start < min) min = b.start;
    const e = addDays(b.start, b.span); // exclusive end
    if (e > max) max = e;
  }
  for (const s of extras.sprints ?? []) {
    const from = toDay(s.starts_on);
    const to = addDays(toDay(s.ends_on), 1);
    if (from < min) min = from;
    if (to > max) max = to;
  }
  for (const m of extras.milestones ?? []) {
    if (m.day < min) min = m.day;
    const after = addDays(m.day, 1);
    if (after > max) max = after;
  }
  const start = addDays(min, -2);
  const end = addDays(max, 3);
  const days = Math.max(daysBetween(start, end), 1);
  const pxPerDay = PX_PER_DAY[mode];
  return { start, days, pxPerDay, width: days * pxPerDay };
}

/** Pixel offset (from domain start) of a given day. */
export function xForDate(scale: TimeScale, d: Date): number {
  return daysBetween(scale.start, d) * scale.pxPerDay;
}

/** A horizontal drag in pixels, converted to whole days. Dragging snaps to the
 *  day grid at every zoom level — a bar never lands between two days. */
export function snapToDays(dx: number, scale: TimeScale): number {
  return Math.round(dx / scale.pxPerDay);
}

export interface SprintBand {
  sprint: Sprint;
  x: number;
  width: number;
}

/** Sprint windows placed on the scale, for the band above the axis. */
export function sprintBands(scale: TimeScale, list: Sprint[]): SprintBand[] {
  return list
    .map((sprint) => {
      const from = toDay(sprint.starts_on);
      const to = addDays(toDay(sprint.ends_on), 1); // inclusive last day
      const x = xForDate(scale, from);
      const width = Math.max(daysBetween(from, to) * scale.pxPerDay, 2);
      return { sprint, x, width };
    })
    .sort((a, b) => a.x - b.x);
}

export interface MonthSegment {
  date: Date;
  x: number;
  width: number;
}

/** Calendar-month bands spanning the domain — drives the top header row. */
export function monthSegments(scale: TimeScale): MonthSegment[] {
  const domEnd = addDays(scale.start, scale.days);
  const out: MonthSegment[] = [];
  let cur = new Date(scale.start.getFullYear(), scale.start.getMonth(), 1);
  while (cur < domEnd) {
    const next = new Date(cur.getFullYear(), cur.getMonth() + 1, 1);
    const segStart = cur < scale.start ? scale.start : cur;
    const segEnd = next > domEnd ? domEnd : next;
    out.push({
      date: cur,
      x: daysBetween(scale.start, segStart) * scale.pxPerDay,
      width: daysBetween(segStart, segEnd) * scale.pxPerDay,
    });
    cur = next;
  }
  return out;
}

export interface AxisTick {
  date: Date;
  x: number;
  weekend: boolean;
}

/** Bottom-row ticks / gridlines, granularity following the active scale. */
export function axisTicks(scale: TimeScale, mode: ScaleMode): AxisTick[] {
  const out: AxisTick[] = [];
  const tick = (d: Date) => out.push({ date: d, x: xForDate(scale, d), weekend: isWeekend(d) });

  if (mode === "day") {
    for (let i = 0; i <= scale.days; i++) tick(addDays(scale.start, i));
  } else if (mode === "week" || mode === "fortnight") {
    // Start from the first Monday on/after the domain start.
    let d = new Date(scale.start);
    const shift = (8 - d.getDay()) % 7; // 0 if Monday
    d = addDays(d, shift);
    const interval = mode === "week" ? 7 : 14;
    for (; daysBetween(scale.start, d) <= scale.days; d = addDays(d, interval)) tick(d);
  } else {
    for (const seg of monthSegments(scale)) tick(seg.date);
  }
  return out;
}
