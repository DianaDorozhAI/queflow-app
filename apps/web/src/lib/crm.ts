import type { DealStageOption } from "./api";
import type { useT } from "./i18n";
import type { TranslationKey } from "../locales/en";

export type CrmTab = "pipeline" | "companies" | "contacts";

export function crmPath(tab: CrmTab, companyId?: string | null) {
  const search = new URLSearchParams({ tab });
  if (companyId) search.set("company", companyId);
  return `/crm?${search}`;
}

export function stageLabel(stage: DealStageOption, t: ReturnType<typeof useT>) {
  return stage.name ?? t(`crm.stage.${stage.id}` as TranslationKey);
}
