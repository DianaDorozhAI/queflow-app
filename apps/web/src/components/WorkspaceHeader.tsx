import type { ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { LangSwitcher, useT } from "../lib/i18n";
import { Button } from "./ui/Button";
import { WorkspaceBrand } from "./WorkspaceBrand";

const pages = [
  ["/board", "nav.board"],
  ["/timeline", "nav.timeline"],
  ["/journal", "nav.journal"],
  ["/agents", "nav.agents"],
  ["/crm", "nav.crm"],
] as const;

export function WorkspaceHeader({ action }: { action?: ReactNode }) {
  const { member, logout } = useAuth();
  const t = useT();
  const navigate = useNavigate();

  return (
    <header className="qf-header">
      <Link to="/board" className="rounded-md focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500">
        <WorkspaceBrand />
      </Link>
      <nav className="qf-navigation" aria-label={t("nav.workspaceNavigation")}>
        {pages.map(([href, label]) => <NavLink key={href} to={href} end>{t(label)}</NavLink>)}
      </nav>
      <div className="flex items-center gap-2">
        {action}
        <LangSwitcher />
        {member && <span className="hidden max-w-[9rem] truncate text-xs text-gray-500 xl:inline" title={member.display_name}>{member.display_name}</span>}
        <Button type="button" size="sm" variant="ghost" onClick={() => { logout(); navigate("/auth"); }}>
          {t("nav.signOut")}
        </Button>
      </div>
    </header>
  );
}
