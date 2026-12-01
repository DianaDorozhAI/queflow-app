import { useQuery } from "@tanstack/react-query";
import { members as membersApi, type Member } from "./api";
import { qk } from "./queryKeys";

/**
 * Fetches workspace members and returns a stable id→Member map.
 * Backed by the shared TanStack Query cache so multiple callers
 * don't issue duplicate requests.
 */
export function useMembersMap(): Map<string, Member> {
  const { data } = useQuery({
    queryKey: qk.members(),
    queryFn: () => membersApi.list(),
    staleTime: 60_000,
  });

  if (!data) return new Map();
  return new Map(data.map((m) => [m.id, m]));
}
