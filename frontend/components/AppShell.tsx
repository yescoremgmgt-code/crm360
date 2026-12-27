"use client";

import { KeyRound, Loader2, LogOut, Menu, Search, SlidersHorizontal, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { useAuth } from "@/components/AuthProvider";
import { ChatBubble } from "@/components/ChatBubble";
import { FinalCopyAlert } from "@/components/FinalCopyAlert";
import { VersionWatcher } from "@/components/VersionWatcher";
import { applyMenuPrefs, MenuCustomizer, useMenuPrefs, type MenuPrefs } from "@/components/MenuCustomizer";
import { NotificationBell } from "@/components/NotificationBell";
import { PushPrompt } from "@/components/PushCard";
import { InstallAppButton } from "@/components/PwaSupport";
import { syncPush } from "@/lib/push";
import { ThemeToggle } from "@/components/Theme";
import { Avatar, cx } from "@/components/ui";
import { findNavItem, navForUser, type NavItem } from "@/lib/nav";
import { useRealtime } from "@/lib/realtime";
import { conversationsService } from "@/services/conversations";
import { groupsService } from "@/services/groups";

/** v2.30: unread group messages (red when it includes a high-priority group). */
function useUnreadGroups(): number {
  const [n, setN] = useState(0);
  const load = useCallback(() => {
    groupsService.unread().then((r) => setN(r.unread)).catch(() => undefined);
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 60_000);
    return () => clearInterval(t);
  }, [load]);
  useRealtime((ev) => {
    if (ev.type === "group.message" || ev.type === "group.read" || ev.type === "group.changed") load();
  }, [load]);
  return n;
}

/** Unread conversation messages for the signed-in user, kept up to date live. */
function useUnreadMessages(): number {
  const [n, setN] = useState(0);
  const load = useCallback(() => {
    conversationsService.unreadCount().then((r) => setN(r.unread)).catch(() => undefined);
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 60_000);
    return () => clearInterval(t);
  }, [load]);
  useRealtime((ev) => {
    if (ev.type === "message.created" || ev.type === "read" || ev.type === "notification") load();
  }, [load]);
  return n;
}

function Brand() {
  return (
    <div className="flex items-center gap-3 px-5 py-5">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/brand/logo-square.png" alt="Yes Print" width={44} height={44} className="h-11 w-11 shrink-0 rounded-xl shadow-sm" />
      <div className="min-w-0">
        <div className="text-base font-semibold leading-tight tracking-tight text-white">Yes Print CRM 360</div>
        <div className="mt-0.5 text-[11px] leading-tight text-navy-200">Company Management &amp; Task Accountability</div>
      </div>
    </div>
  );
}

function SidebarNav({ items, all, prefs, onNavigate }: {
  items: NavItem[]; all: NavItem[]; prefs: MenuPrefs | null; onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const [customizing, setCustomizing] = useState(false); // v2.59
  const unread = useUnreadMessages();
  const groupUnread = useUnreadGroups();
  const active = findNavItem(items, pathname);
  const { logout } = useAuth();
  // v2.64: on phones a tap used to close the menu at once while the next page was still loading, so it
  // looked like nothing happened. Now the tapped item shows a spinner and the menu closes when the page opens.
  const [pending, setPending] = useState<string | null>(null);
  useEffect(() => setPending(null), [pathname]);
  const navRef = useRef(onNavigate);
  navRef.current = onNavigate;
  useEffect(() => {
    if (!pending) return;
    const t = setTimeout(() => { setPending(null); navRef.current?.(); }, 10_000); // never stay stuck
    return () => clearTimeout(t);
  }, [pending]);

  // v2.80: menu search — filters what this person may open (hidden-by-choice items included)
  const router = useRouter();
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const shown = needle
    ? all.filter((i) => i.label.toLowerCase().includes(needle) || i.href.toLowerCase().includes(needle.replace(/\s+/g, "-")))
        .sort((a, b) => Number(!a.label.toLowerCase().startsWith(needle)) - Number(!b.label.toLowerCase().startsWith(needle)))
    : items;

  return (
    <nav className="flex flex-1 flex-col gap-0.5 overflow-y-auto px-3 pb-4">
      <div className="relative mb-2">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-navy-300" aria-hidden />
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setQ("");
            if (e.key === "Enter" && shown[0]) {
              e.preventDefault();
              const href = shown[0].href;
              setQ("");
              if (pathname === href) onNavigate?.();
              else { setPending(href); router.push(href); }
            }
          }}
          placeholder="Search menu…"
          aria-label="Search the menu"
          className="w-full rounded-lg border border-white/10 bg-white/5 py-1.5 pl-8 pr-2 text-sm text-white placeholder:text-navy-300 focus:border-white/30 focus:outline-none"
        />
      </div>
      {needle && shown.length === 0 && <p className="px-3 py-2 text-xs text-navy-300">Nothing in the menu matches “{q.trim()}”.</p>}
      {shown.map((item) => {
        const Icon = item.icon;
        const isActive = active?.href === item.href;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; // opening in a new tab
              setQ("");
              if (isActive && pathname === item.href) onNavigate?.();
              else setPending(item.href);
            }}
            className={cx(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
              isActive ? "bg-white/10 font-medium text-white" : "text-navy-100 hover:bg-white/5 hover:text-white",
            )}
          >
            {pending === item.href ? (
              <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden />
            ) : (
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
            )}
            <span className="flex-1 truncate">{item.label}</span>
            {item.badge === "unread" && unread > 0 && (
              <span className="min-w-5 rounded-full bg-sky-500 px-1.5 py-0.5 text-center text-[10px] font-semibold text-white">{unread > 99 ? "99+" : unread}</span>
            )}
            {item.badge === "groups" && groupUnread > 0 && (
              <span className="min-w-5 rounded-full bg-red-500 px-1.5 py-0.5 text-center text-[10px] font-semibold text-white">{groupUnread > 99 ? "99+" : groupUnread}</span>
            )}
            {item.phase && (
              <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-medium text-navy-200" title={`Arrives in Phase ${item.phase}`}>
                Soon
              </span>
            )}
          </Link>
        );
      })}
      <button
        onClick={() => setCustomizing(true)}
        className="mt-2 flex items-center gap-3 rounded-lg px-3 py-2 text-left text-sm text-navy-200 hover:bg-white/5 hover:text-white"
      >
        <SlidersHorizontal className="h-4 w-4" aria-hidden />
        Customize menu
      </button>
      <button
        onClick={() => void logout()}
        className="flex items-center gap-3 rounded-lg px-3 py-2 text-left text-sm text-navy-100 hover:bg-white/5 hover:text-white"
      >
        <LogOut className="h-4 w-4" aria-hidden />
        Logout
      </button>
      {customizing && <MenuCustomizer items={all} prefs={prefs} onClose={() => setCustomizing(false)} />}
    </nav>
  );
}

export function AppShell({ nav: fullNav, children }: { nav: NavItem[]; children: ReactNode }) {
  const { user } = useAuth();
  // The Boss sees every item; employees only see order screens their work roles allow.
  const allowed = user?.role === "admin" ? fullNav : navForUser(fullNav, user?.work_roles, (user?.assign_scope ?? "none") !== "none",
    { drive: user?.drive_enabled, vault: user?.vault_enabled, ads: user?.ads_enabled, marketing: user?.marketing_enabled });
  // v2.59: the user's own order and hidden items
  const prefs = useMenuPrefs(user?.id);
  const nav = applyMenuPrefs(allowed, prefs);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const pathname = usePathname();

  useEffect(() => setDrawerOpen(false), [pathname]);
  // Keep this phone registered for push notifications (no prompt; only if already allowed).
  const userId = user?.id;
  useEffect(() => {
    if (userId) void syncPush();
  }, [userId]);

  return (
    <div className="flex min-h-screen">
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen print:!hidden w-64 shrink-0 flex-col bg-navy-950 lg:flex">
        <Brand />
        <SidebarNav items={nav} all={allowed} prefs={prefs} />
      </aside>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setDrawerOpen(false)} />
          <aside className="relative flex h-full w-72 flex-col bg-navy-950">
            <button
              onClick={() => setDrawerOpen(false)}
              className="absolute right-3 top-4 rounded-md p-1 text-navy-200 hover:bg-white/10"
              aria-label="Close menu"
            >
              <X className="h-5 w-5" />
            </button>
            <Brand />
            <SidebarNav items={nav} all={allowed} prefs={prefs} onNavigate={() => setDrawerOpen(false)} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex print:hidden h-14 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setDrawerOpen(true)}
              className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="flex items-center gap-2 text-sm font-semibold text-navy-900 lg:hidden">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/brand/logo-square.png" alt="" width={28} height={28} className="h-7 w-7 rounded-md" />
              Yes Print CRM 360
            </span>
          </div>
          {user && (
            <div className="flex items-center gap-3">
              <InstallAppButton />
              <ThemeToggle />
              <NotificationBell allHref={user.role === "admin" ? "/admin/notifications" : "/employee/notifications"} />
              <div className="hidden text-right sm:block">
                <div className="text-sm font-medium text-slate-900">{user.full_name}</div>
                <div className="text-xs text-slate-500">
                  {user.role === "admin" ? "Admin" : user.designation ?? "Employee"}
                </div>
              </div>
              <Avatar name={user.full_name} color={user.avatar_color} size="sm" />
              <Link
                href="/change-password"
                className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-700"
                title="Change password"
                aria-label="Change password"
              >
                <KeyRound className="h-4 w-4" />
              </Link>
            </div>
          )}
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8 print:max-w-none print:p-0">
          <VersionWatcher />
          <PushPrompt />
          {children}
        </main>
        <ChatBubble />
        <FinalCopyAlert />
      </div>
    </div>
  );
}
