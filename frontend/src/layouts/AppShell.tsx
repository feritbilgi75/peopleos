import { Fragment, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Outlet, useLocation, useNavigate } from "react-router";
import * as TT from "@radix-ui/react-tooltip";
import { Bell, ChevronDown, ChevronRight, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Search, X } from "lucide-react";
import { roleLabel, useAuth } from "@/app/auth";
import { breadcrumbs, groupOf, locate } from "@/app/breadcrumbs";
import { visibleNav, type NavGroup } from "@/app/navigation";
import { CommandPalette } from "@/components/ui/CommandPalette";
import { Kbd } from "@/components/ui/Kbd";
import { MenuContent, MenuItem, MenuLabel, MenuRoot, MenuSeparator, MenuTrigger, Tooltip } from "@/components/ui/Menu";
import { ErrorState } from "@/components/ui/States";
import { cn } from "@/lib/cn";
import { api, type ScopeStatus } from "@/services/api";
import { scopeLabel } from "@/components/ui/StatusPill";
import { relative } from "@/features/requests/labels";
import { GROUPS_KEY, isOpen, loadSaved, type Saved } from "./railGroups";

const COLLAPSE_KEY = "peopleos.rail.collapsed";

/** In-app inbox fed by the outbox worker (FR-WORKFLOW-005). Polls every 30 s. */
function Notifications() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notifications"], queryFn: api.notifications, refetchInterval: 30_000 });
  const read = useMutation({
    mutationFn: (ids?: number[]) => api.markRead(ids),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const unread = q.data?.unread ?? 0;
  return (
    <MenuRoot>
      <MenuTrigger asChild>
        <button aria-label={unread ? `Notifications, ${unread} unread${unread > 9 ? " (9+)" : ""}` : "Notifications"} className="relative grid size-9 place-items-center rounded-md text-muted hover:bg-sunken hover:text-ink">
          <Bell className="size-[18px]" aria-hidden />
          {unread > 0 && (
            <span aria-hidden className="absolute right-1 top-1 grid h-4 min-w-4 place-items-center rounded-full bg-accent px-1 t-micro text-white tabular">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </button>
      </MenuTrigger>
      <MenuContent>
        <div className="w-80">
          <div className="flex items-center justify-between px-2.5 py-2">
            <p className="t-body font-[560]">Notifications</p>
          </div>
          {unread > 0 && (
            // A menu may hold only menu items: the action is an item, not a loose button.
            <MenuItem className="h-8 t-small text-accent" onSelect={() => read.mutate(undefined)}>Mark all as read</MenuItem>
          )}
          {q.isError && <div className="p-2"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>}
          {q.data?.items.length === 0 &&<p className="px-2.5 pb-2 t-small text-muted">Nothing yet. Decisions on your requests and new tasks appear here.</p>}
          <div className="max-h-96 overflow-y-auto">
            {q.data?.items.map((n) => (
              <MenuItem
                key={n.id}
                className="h-auto"
                onSelect={() => {
                  if (!n.read) read.mutate([n.id]);
                  if (n.link) navigate(n.link);
                }}
              >
                <span className="flex min-w-0 flex-1 items-start gap-2 py-1.5">
                  <span aria-hidden className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", n.read ? "bg-transparent" : "bg-accent")} />
                  <span className="min-w-0">
                    <span className={cn("block truncate t-small", !n.read && "font-[600]")}>{n.title}</span>
                    <span className="block truncate t-small text-muted">{n.body}</span>
                    <span className="block t-micro font-normal text-subtle">{relative(n.created_at)}{n.read ? "" : ", unread"}</span>
                  </span>
                </span>
              </MenuItem>
            ))}
          </div>
        </div>
      </MenuContent>
    </MenuRoot>
  );
}

function initials(name: string) {
  return name.split(/\s+/).map((p) => p[0]).slice(0, 2).join("").toUpperCase();
}

function Rail({
  groups, collapsed, saved, scope, onToggle, onNavigate,
}: {
  groups: NavGroup[]; collapsed: boolean; saved: Saved; onToggle: (label: string) => void; onNavigate?: () => void;
  /** Build status of each module page, by route, from the platform catalogue. Marks only what is not built. */
  scope: Partial<Record<string, ScopeStatus>>;
}) {
  // One entry is current: the one `locate` names for this address (an exact menu entry, or the
  // parent of a sub-page). A prefix match would also mark /time while on /time/team.
  const current = locate(useLocation().pathname).nav;
  return (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-4 overflow-y-auto px-3 py-4">
      {groups.map((g) => {
        // The icon-only rail has no room for headings, so it lists everything.
        const open = collapsed || isOpen(g, groups, saved);
        return (
        <div key={g.label}>
          {!collapsed && !g.fixed && (
            <button
              type="button"
              aria-expanded={open}
              onClick={() => onToggle(g.label)}
              className="flex h-8 w-full items-center justify-between rounded-md px-2.5 t-small text-rail-ink/70 pointer-coarse:h-[44px] hover:text-rail-strong"
            >
              <span>{g.label}</span>
              <span className="flex items-center gap-1.5">
                {!open && <span className="tabular t-micro">{g.items.length}</span>}
                <ChevronDown aria-hidden className={cn("size-3.5", !open && "-rotate-90")} />
              </span>
            </button>
          )}
          {collapsed && <div aria-hidden className="mx-2.5 mb-2 h-px bg-rail-line" />}
          {open && <ul className={cn("flex flex-col gap-0.5", !g.fixed && !collapsed && "enter")}>
            {g.items.map((item) => {
              const link = (
                <Link
                  to={item.to}
                  aria-current={item.to === current ? "page" : undefined}
                  onClick={onNavigate}
                  className={cn(
                    "group relative flex h-9 items-center gap-3 rounded-md px-2.5 t-body text-rail-ink pointer-coarse:h-[44px] transition-colors duration-[var(--dur-fast)]",
                    "hover:bg-rail-active hover:text-rail-strong",
                    item.to === current && "bg-rail-active text-rail-strong",
                    collapsed && "justify-center px-0",
                  )}
                >
                  {item.to === current && <span aria-hidden className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-accent-rail" />}
                  <item.icon aria-hidden className="size-[18px] shrink-0" strokeWidth={1.75} />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                  {!collapsed && scope[item.to] && scope[item.to] !== "implemented" && (
                    <span className="ml-auto size-1.5 shrink-0 rounded-full bg-rail-ink/40" title={scopeLabel[scope[item.to]!]} />
                  )}
                </Link>
              );
              return <li key={item.to}>{collapsed ? <Tooltip content={item.label}>{link}</Tooltip> : link}</li>;
            })}
          </ul>}
        </div>
        );
      })}
    </nav>
  );
}

function Brand({ collapsed }: { collapsed: boolean }) {
  return (
    <Link to="/" className="flex h-[var(--topbar-height)] shrink-0 items-center gap-2.5 border-b border-rail-line px-4" aria-label={collapsed ? "PeopleOS home" : undefined}>
      <img src="/brand/peopleos-mark-dark.svg" alt="" className="size-7" />
      {!collapsed && (
        <span className="flex flex-col leading-tight">
          <span className="t-body font-[640] text-rail-strong [font-stretch:92%]">PeopleOS</span>
          <span className="t-micro font-normal text-rail-ink/75">Corvane Industries</span>
          <span className="sr-only">, home</span>
        </span>
      )}
    </Link>
  );
}

export function AppShell() {
  const { user, can, signOut } = useAuth();
  const groups = visibleNav(can);
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [saved, setSaved] = useState<Saved>(loadSaved);
  const closeRef = useRef<HTMLButtonElement>(null);
  const catalogue = useQuery({ queryKey: ["modules"], queryFn: api.modules, staleTime: 5 * 60_000 });
  const scope = Object.fromEntries((catalogue.data?.modules ?? []).map((m) => [`/modules/${m.key}`, m.status]));
  const crumbs = breadcrumbs(location.pathname);
  const active = groupOf(location.pathname);
  const section = location.pathname.split("/")[1] ?? "";
  // A page is never hidden inside a folded group: arriving in one opens it. Adjusted while
  // rendering, as React advises for state that follows a changed value.
  const [arrivedIn, setArrivedIn] = useState<string | undefined>();
  if (active !== arrivedIn) {
    setArrivedIn(active);
    if (active && saved[active] !== true) setSaved({ ...saved, [active]: true });
  }

  useEffect(() => {
    localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0");
  }, [collapsed]);
  useEffect(() => {
    localStorage.setItem(GROUPS_KEY, JSON.stringify(saved));
  }, [saved]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (!mobileOpen) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMobileOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  if (!user) return null;
  const toggle = (label: string) =>
    setSaved((s) => ({ ...s, [label]: !isOpen(groups.find((g) => g.label === label)!, groups, s) }));

  return (
    <TT.Provider>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[70] focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow-pop">
        Skip to content
      </a>
      <div className="flex min-h-dvh">
        {/* Desktop rail */}
        <aside
          className={cn(
            "sticky top-0 hidden h-dvh shrink-0 flex-col bg-rail md:flex",
            collapsed ? "w-[var(--rail-width-collapsed)]" : "w-[var(--rail-width)]",
          )}
        >
          <Brand collapsed={collapsed} />
          <Rail groups={groups} collapsed={collapsed} saved={saved} scope={scope} onToggle={toggle} />
          <div className="border-t border-rail-line p-3">
            <button
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
              aria-expanded={!collapsed}
              className={cn("flex h-9 w-full items-center gap-3 rounded-md px-2.5 t-small text-rail-ink hover:bg-rail-active hover:text-rail-strong", collapsed && "justify-center px-0")}
            >
              {collapsed ? <PanelLeftOpen className="size-[18px]" aria-hidden /> : <PanelLeftClose className="size-[18px]" aria-hidden />}
              {!collapsed && "Collapse"}
            </button>
          </div>
        </aside>

        {/* Mobile drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 md:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
            <button aria-label="Close navigation" className="absolute inset-0 bg-rail/40" onClick={() => setMobileOpen(false)} />
            <aside className="enter relative flex h-full w-[min(84vw,300px)] flex-col bg-rail">
              <div className="flex items-center justify-between border-b border-rail-line pr-2 [&>a]:border-b-0">
                <Brand collapsed={false} />
                <button ref={closeRef} onClick={() => setMobileOpen(false)} aria-label="Close navigation" className="grid size-11 place-items-center text-rail-ink">
                  <X className="size-5" aria-hidden />
                </button>
              </div>
              <Rail groups={groups} collapsed={false} saved={saved} scope={scope} onToggle={toggle} onNavigate={() => setMobileOpen(false)} />
            </aside>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex h-[var(--topbar-height)] items-center gap-3 border-b border-line bg-paper/95 px-4 backdrop-blur-sm md:px-8">
            <button onClick={() => setMobileOpen(true)} aria-label="Open navigation" className="grid size-10 place-items-center rounded-md text-muted hover:bg-sunken md:hidden">
              <Menu className="size-5" aria-hidden />
            </button>
            <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
              <ol className="flex items-center gap-1.5 t-small text-muted">
                <li className="hidden whitespace-nowrap lg:block">Corvane Industries</li>
                {crumbs.map((c, i) => (
                  <Fragment key={c.label}>
                    <li aria-hidden className={cn(i === 0 ? "hidden lg:block" : "hidden sm:block")}><ChevronRight className="size-3.5" /></li>
                    {c.to ? (
                      <li className="hidden min-w-0 sm:block"><Link to={c.to} className="block truncate hover:text-ink hover:underline">{c.label}</Link></li>
                    ) : (
                      <li className="truncate font-[550] text-ink" aria-current="page">{c.label}</li>
                    )}
                  </Fragment>
                ))}
              </ol>
            </nav>

            <button
              onClick={() => setPaletteOpen(true)}
              className="hidden h-9 w-64 items-center gap-2 rounded-md border border-line bg-surface px-3 t-small text-subtle hover:border-line-strong sm:flex"
            >
              <Search className="size-4" aria-hidden />
              <span className="flex-1 text-left">Go to…</span>
              <Kbd>⌘K</Kbd>
            </button>
            <button onClick={() => setPaletteOpen(true)} aria-label="Go to a page" className="grid size-10 place-items-center rounded-md text-muted hover:bg-sunken sm:hidden">
              <Search className="size-5" aria-hidden />
            </button>

            <Notifications />

            <MenuRoot>
              <MenuTrigger asChild>
                <button className="flex items-center gap-2 rounded-md p-1 hover:bg-sunken">
                  <span aria-hidden className="grid size-8 place-items-center rounded-full bg-rail t-micro text-rail-strong">
                    {initials(user.display_name)}
                  </span>
                  {/* The name is real text, not an aria-label: the initials are the only visible text and are hidden from readers. */}
                  <span className="sr-only">Account: {user.display_name}</span>
                </button>
              </MenuTrigger>
              <MenuContent>
                <MenuLabel>
                  <p className="t-body font-[560] text-ink">{user.display_name}</p>
                  <p className="t-small text-muted">{user.email}</p>
                  <p className="pt-1 t-small text-muted">{roleLabel[user.role] ?? user.role}</p>
                </MenuLabel>
                <MenuSeparator />
                {can("ess:use") ? (
                  <MenuItem onSelect={() => navigate("/me/profile")}>My profile</MenuItem>
                ) : user.employee_id && can("directory:read") ? (
                  <MenuItem onSelect={() => navigate(`/directory?employee=${user.employee_id}`)}>My profile</MenuItem>
                ) : null}
                <MenuItem
                  danger
                  onSelect={async () => {
                    await signOut();
                    navigate("/login", { replace: true });
                  }}
                >
                  <LogOut className="size-4" aria-hidden /> Sign out
                </MenuItem>
              </MenuContent>
            </MenuRoot>
          </header>

          <main id="main" className="mx-auto w-full max-w-[1180px] flex-1 px-4 py-6 md:px-8 md:py-8">
            {/* Entering another section of the app settles in softly; pages within a section keep their own state. */}
            <div key={section} className="enter">
              <Outlet />
            </div>
          </main>
        </div>
      </div>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} groups={groups} />
    </TT.Provider>
  );
}
