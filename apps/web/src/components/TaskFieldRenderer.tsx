/**
 * Dynamically renders a single Field from a task_type's create_fields array.
 * Covers all types defined in the contract:
 *   text / long_text / dropdown / checkboxes / date / file_upload /
 *   instructions / area_picker / assignee_picker
 */
import type { Field, Member, ProductArea } from "../lib/api";
import { flattenAreas } from "../lib/areaUtils";
import { useT } from "../lib/i18n";
import type { TranslationKey } from "../locales/en";
import { Input, Textarea } from "./ui/Input";
import { Select } from "./ui/Select";

interface Props {
  field: Field;
  value: unknown;
  onChange: (key: string, value: unknown) => void;
  // Data for dynamic pickers
  areas?: ProductArea[];
  members?: Member[];
}

const templateLabels = new Map<string, TranslationKey>([
  ["Pick the exact place the bug occurred, attach a screenshot.", "field.template.bugHelp"],
  ["What happened", "field.template.whatHappened"],
  ["Severity", "field.template.severity"],
  ["Screenshot", "field.template.screenshot"],
  ["Steps to reproduce", "field.template.repro"],
  ["Expected behavior", "field.template.expected"],
  ["What to add", "field.template.whatToAdd"],
  ["How it should work", "field.template.howItWorks"],
  ["Target date", "field.template.targetDate"],
  ["Proposed name", "field.template.proposedName"],
  ["Why we need it", "field.template.rationale"],
  ["What & why", "field.template.whatAndWhy"],
  ["Risk areas touched", "field.template.risks"],
  ["Set the due date — that is what places the milestone on the timeline.", "field.template.milestoneHelp"],
  ["What has to be ready", "field.template.milestoneDescription"],
  ["Definition of done", "field.template.criteria"],
]);

const templateOptions = new Map<string, TranslationKey>([
  ["low", "priority.low"], ["medium", "priority.medium"], ["high", "priority.high"],
  ["data migration", "field.template.dataMigration"], ["auth", "field.template.auth"],
  ["public API", "field.template.publicApi"], ["performance", "field.template.performance"],
]);

export function TaskFieldRenderer({ field, value, onChange, areas = [], members = [] }: Props) {
  const { type, key, description, required, options = [], multiple } = field;
  const t = useT();
  const templateLabel = field.label && templateLabels.get(field.label);
  const label = templateLabel ? t(templateLabel) : field.label;
  const optionLabel = (option: string) => {
    const translation = templateLabel && templateOptions.get(option);
    return translation ? t(translation) : option;
  };

  // area_picker and assignee_picker don't use a free-form key — they map to top-level task fields
  if (type === "instructions") {
    return (
      <div className="rounded-md bg-blue-50 px-3 py-2 text-sm text-blue-700">
        {label ?? description ?? ""}
      </div>
    );
  }

  if (type === "area_picker") {
    const flat = flattenAreas(areas, t);
    return (
      <Select
        label={label ?? t("field.area")}
        required={required}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange("area_id", e.target.value || undefined)}
        placeholder={t("field.selectArea")}
      >
        {flat.map((a) => (
          <option key={a.id} value={a.id}>
            {"—".repeat(a.depth)} {a.label}
          </option>
        ))}
      </Select>
    );
  }

  if (type === "assignee_picker") {
    return (
      <Select
        label={label ?? t("field.assignee")}
        required={required}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange("assignee_id", e.target.value || undefined)}
        placeholder={t("field.selectAssignee")}
      >
        {members.map((m) => (
          <option key={m.id} value={m.id}>
            {m.display_name} ({m.kind === "agent" ? t("assignee.kindAgent") : t("assignee.kindHuman")})
          </option>
        ))}
      </Select>
    );
  }

  if (!key) {
    // Fields without a key don't store data (edge case guard)
    return null;
  }

  if (type === "text") {
    return (
      <Input
        label={label ?? key}
        required={required}
        type="text"
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(key, e.target.value)}
      />
    );
  }

  if (type === "long_text") {
    return (
      <Textarea
        label={label ?? key}
        required={required}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(key, e.target.value)}
      />
    );
  }

  if (type === "dropdown") {
    if (multiple) {
      // Multi-select rendered as checkboxes for accessibility
      const selected = Array.isArray(value) ? (value as string[]) : [];
      return (
        <fieldset>
          <legend className="mb-1 text-sm font-medium text-gray-700">
            {label ?? key}
            {required && <span className="ml-0.5 text-red-500">*</span>}
          </legend>
          <div className="flex flex-col gap-1.5">
            {options.map((opt) => (
              <label key={opt} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={selected.includes(opt)}
                  onChange={(e) => {
                    const next = e.target.checked
                      ? [...selected, opt]
                      : selected.filter((s) => s !== opt);
                    onChange(key, next);
                  }}
                  className="rounded border-gray-300 accent-brand-600"
                />
                {optionLabel(opt)}
              </label>
            ))}
          </div>
        </fieldset>
      );
    }
    return (
      <Select
        label={label ?? key}
        required={required}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(key, e.target.value || undefined)}
        placeholder={t("field.select")}
      >
        {options.map((opt) => (
          <option key={opt} value={opt}>
            {optionLabel(opt)}
          </option>
        ))}
      </Select>
    );
  }

  if (type === "checkboxes") {
    const selected = Array.isArray(value) ? (value as string[]) : [];
    return (
      <fieldset>
        <legend className="mb-1 text-sm font-medium text-gray-700">
          {label ?? key}
          {required && <span className="ml-0.5 text-red-500">*</span>}
        </legend>
        <div className="flex flex-col gap-1.5">
          {options.map((opt) => (
            <label key={opt} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={selected.includes(opt)}
                onChange={(e) => {
                  const next = e.target.checked
                    ? [...selected, opt]
                    : selected.filter((s) => s !== opt);
                  onChange(key, next);
                }}
                className="rounded border-gray-300 accent-brand-600"
              />
            {optionLabel(opt)}
            </label>
          ))}
        </div>
      </fieldset>
    );
  }

  if (type === "date") {
    return (
      <Input
        label={label ?? key}
        required={required}
        type="date"
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(key, e.target.value || undefined)}
      />
    );
  }

  if (type === "file_upload") {
    const selected = value instanceof File ? value : null;
    return (
      <div className="flex flex-col gap-1">
        <label className="text-sm font-medium text-gray-700">
          {label ?? key}
          {required && <span className="ml-0.5 text-red-500">*</span>}
        </label>
        <input
          type="file"
          accept={field.accept}
          onChange={(e) => onChange(key, e.target.files?.[0])}
          className="block w-full text-sm text-gray-600 file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-brand-50 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-brand-700 hover:file:bg-brand-100"
        />
        {selected && (
          <span className="text-xs text-gray-500">
            {selected.name} · {Math.round(selected.size / 1024)} KB
          </span>
        )}
      </div>
    );
  }

  return null;
}
