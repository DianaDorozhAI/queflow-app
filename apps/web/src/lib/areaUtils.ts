import type { ProductArea } from "./api";

/** Flatten a nested area tree into a list for `<select>` rendering, with indented labels. */
export interface FlatArea {
  id: string;
  label: string;
  depth: number;
}

export function flattenAreas(areas: ProductArea[], depth = 0): FlatArea[] {
  return areas.flatMap((area) => [
    { id: area.id, label: area.name, depth },
    ...flattenAreas(area.children, depth + 1),
  ]);
}
