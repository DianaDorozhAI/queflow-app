import type { ProductArea } from "./api";
import type { useT } from "./i18n";
import type { TranslationKey } from "../locales/en";

/** Flatten a nested area tree into a list for `<select>` rendering, with indented labels. */
export interface FlatArea {
  id: string;
  label: string;
  depth: number;
}

const demoLabels = new Map<string, TranslationKey>([
  ["Analytics", "field.area.analytics"], ["Dashboard", "field.area.dashboard"],
  ["KPI cards", "field.area.kpiCards"], ["Revenue chart", "field.area.revenueChart"],
  ["Reports", "field.area.reports"], ["Export panel", "field.area.exportPanel"],
  ["Inventory", "field.area.inventory"], ["Stock", "field.area.stock"],
  ["Balance table", "field.area.balanceTable"], ["Settings", "field.area.settings"],
  ["Team & roles", "field.area.team"],
]);

export function flattenAreas(areas: ProductArea[], t: ReturnType<typeof useT>, depth = 0): FlatArea[] {
  return areas.flatMap((area) => [
    { id: area.id, label: areaPathLabel(area.name, t), depth },
    ...flattenAreas(area.children, t, depth + 1),
  ]);
}

export function areaPathLabel(path: string, t: ReturnType<typeof useT>) {
  return path.split(" / ").map((name) => {
    const label = demoLabels.get(name);
    return label ? t(label) : name;
  }).join(" / ");
}
