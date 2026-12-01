import type { Member } from "../lib/api";
import { useT } from "../lib/i18n";

/** Derives up to two initials from a display name. */
function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

interface Props {
  memberId: string | undefined;
  membersById: Map<string, Member>;
}

export function AssigneeChip({ memberId, membersById }: Props) {
  const t = useT();

  if (!memberId) {
    return (
      <span className="flex items-center gap-1 text-xs text-gray-400">
        <span className="flex h-5 w-5 items-center justify-center rounded-full border border-dashed border-gray-300 text-[9px] text-gray-300">
          ?
        </span>
        {t("assignee.unassigned")}
      </span>
    );
  }

  const member = membersById.get(memberId);
  const name = member?.display_name ?? memberId.slice(0, 8) + "…";

  return (
    <span className="flex items-center gap-1 text-xs text-gray-500" title={name}>
      {/* Avatar chip */}
      <span
        className="qf-assignee-avatar flex h-5 w-5 flex-shrink-0 items-center justify-center rounded-full text-[9px] font-semibold"
        data-kind={member?.kind}
        aria-hidden="true"
      >
        {initials(name)}
      </span>
      <span className="max-w-[7rem] truncate">{name}</span>
      {member?.kind === "agent" && (
        <span className="qf-assignee-kind rounded px-1 py-px text-[9px] font-medium">
          {t("assignee.kindAgent")}
        </span>
      )}
    </span>
  );
}
