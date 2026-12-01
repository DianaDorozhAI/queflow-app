import { useId } from "react";
import { useT } from "../lib/i18n";
import { Input } from "./ui/Input";

export function ProjectField({ value, options, onChange }: {
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  const id = useId();
  const t = useT();
  return (
    <>
      <Input
        id={id}
        label={t("board.filterProject")}
        placeholder={t("board.noProject")}
        list={options.length > 0 ? `${id}-options` : undefined}
        value={value}
        maxLength={120}
        onChange={(event) => onChange(event.target.value)}
      />
      {options.length > 0 && (
        <datalist id={`${id}-options`}>
          {options.map((project) => <option key={project} value={project} />)}
        </datalist>
      )}
    </>
  );
}
