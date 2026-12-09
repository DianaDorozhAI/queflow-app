import { useId, useState } from "react";
import { useT } from "../lib/i18n";
import { Input } from "./ui/Input";
import { Select } from "./ui/Select";

export function ProjectField({ value, options, onChange }: {
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  const id = useId();
  const t = useT();
  const [adding, setAdding] = useState(false);
  const projects = value && !adding && !options.includes(value) ? [...options, value] : options;

  return (
    <div className="space-y-2">
      <Select id={id} label={t("board.filterProject")}
        value={adding ? "new" : value ? `project:${value}` : ""}
        onChange={(event) => {
          const option = event.target.value;
          setAdding(option === "new");
          onChange(option.startsWith("project:") ? option.slice("project:".length) : "");
        }}>
        <option value="">{t(options.length ? "project.unselected" : "project.noExisting")}</option>
        {projects.map((name) => <option key={name} value={`project:${name}`}>{name}</option>)}
        <option value="new">{t("project.new")}</option>
      </Select>
      {adding && <Input id={id + "-name"} label={t("project.name")}
        value={value} maxLength={120} onChange={(event) => onChange(event.target.value)} />}
    </div>
  );
}
