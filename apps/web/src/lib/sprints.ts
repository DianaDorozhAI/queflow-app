// Sprint presentation helpers — colours, capacity readings, formatting.
// No React and no fetching, so the arithmetic behind "34 of 32 h" is testable
// on its own.

import type { Sprint, SprintState } from "./api";
import { toDay, todayStart } from "./gantt";

export const SPRINT_STATE_ORDER: SprintState[] = ["active", "planned", "closed"];

const sprintTones = ["lilac", "lime"] as const;

/** Sprint colors stay the same across views, renames, and changes of state. */
export function sprintTone(id?: string | null) {
  if (!id) return undefined;
  let hash = 0;
  for (const char of id) hash = (Math.imul(31, hash) + char.charCodeAt(0)) >>> 0;
  return sprintTones[hash % sprintTones.length];
}

const stateClass: Record<SprintState, string> = {
  active: "bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-200",
  planned: "bg-gray-100 text-gray-600",
  closed: "bg-gray-100 text-gray-400",
};

export function sprintStateClass(state: SprintState): string {
  return stateClass[state] ?? stateClass.planned;
}

/** The sprint the UI should open on: the active one, else the one covering
 *  today, else the next planned, else the most recent. Null when there are
 *  none — the panel then says so rather than showing an empty frame. */
export function currentSprint(list: Sprint[]): Sprint | null {
  if (list.length === 0) return null;
  const active = list.find((s) => s.state === "active");
  if (active) return active;

  const today = todayStart();
  const covering = list.find(
    (s) => toDay(s.starts_on) <= today && today <= toDay(s.ends_on) && s.state !== "closed",
  );
  if (covering) return covering;

  const upcoming = list
    .filter((s) => s.state !== "closed" && toDay(s.starts_on) > today)
    .sort((a, b) => toDay(a.starts_on).getTime() - toDay(b.starts_on).getTime());
  if (upcoming.length > 0) return upcoming[0];

  return list[0];
}

/** Sprints a leftover task can be moved into when closing: open ones, nearest
 *  window first. A closed sprint is never offered — work would disappear. */
export function carryOverTargets(list: Sprint[], closing: Sprint): Sprint[] {
  return list
    .filter((s) => s.id !== closing.id && s.state !== "closed")
    .sort((a, b) => toDay(a.starts_on).getTime() - toDay(b.starts_on).getTime());
}

export interface CapacityReading {
  /** Estimated hours planned into the sprint. */
  planned: number;
  /** Stated capacity, or null when nobody set one. */
  capacity: number | null;
  /** planned / capacity as a percentage; null without a capacity. */
  percent: number | null;
  over: boolean;
  /** Tasks with no estimate — the reason a reading can be understated. */
  unestimated: number;
}

/** Capacity as it should be *read*, not as a single tidy number.
 *
 * Two honesty rules live here: with no capacity set there is no percentage at
 * all (rather than a division by zero rendered as 0 % or ∞), and unestimated
 * tasks are carried alongside so the UI can say the planned figure is a floor,
 * not the whole of it. */
export function capacityReading(sprint: Sprint): CapacityReading {
  const planned = Number(sprint.stats?.estimated_hours ?? 0);
  const capacityRaw = sprint.capacity_hours;
  const capacity = capacityRaw === null || capacityRaw === undefined ? null : Number(capacityRaw);
  const usable = capacity !== null && capacity > 0;
  return {
    planned,
    capacity,
    percent: usable ? Math.round((planned / (capacity as number)) * 100) : null,
    over: usable ? planned > (capacity as number) : false,
    unestimated: sprint.stats?.unestimated ?? 0,
  };
}

/** Hours for display: whole numbers stay whole, halves keep one decimal. */
export function formatHours(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const n = Number(value);
  if (Number.isNaN(n)) return "—";
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

/** "1 – 14 Sep" style window label in the caller's locale. */
export function formatWindow(sprint: Sprint, lang: string): string {
  const from = toDay(sprint.starts_on);
  const to = toDay(sprint.ends_on);
  const sameMonth = from.getMonth() === to.getMonth() && from.getFullYear() === to.getFullYear();
  const fmtDay = (d: Date) => d.toLocaleDateString(lang, { day: "numeric" });
  const fmtFull = (d: Date) => d.toLocaleDateString(lang, { day: "numeric", month: "short" });
  return sameMonth ? `${fmtDay(from)} – ${fmtFull(to)}` : `${fmtFull(from)} – ${fmtFull(to)}`;
}

/** Days left in the window, counting today. Negative once it is over; null for
 *  a sprint that hasn't started (the countdown would be misleading). */
export function daysLeft(sprint: Sprint): number | null {
  const today = todayStart();
  const from = toDay(sprint.starts_on);
  const to = toDay(sprint.ends_on);
  if (today < from) return null;
  return Math.round((to.getTime() - today.getTime()) / 86_400_000) + 1;
}
