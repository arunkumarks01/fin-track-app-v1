"use client";

import {
  CandlestickChart,
  ChevronsLeft,
  ChevronsRight,
  Gauge,
  GraduationCap,
  LayoutDashboard,
  LineChart,
  ListFilter,
  Moon,
  Settings,
  Wallet,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar";

type NavItem = { href: string; label: string; icon: typeof LayoutDashboard };

// Only pages that exist. New items appear when their phase lands — never placeholders.
const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Markets",
    items: [
      { href: "/", label: "Dashboard", icon: LayoutDashboard },
      { href: "/stocks", label: "Stocks", icon: LineChart },
      { href: "/charts", label: "Charts", icon: CandlestickChart },
    ],
  },
  {
    label: "Opportunities",
    items: [
      { href: "/candidates", label: "Candidates", icon: ListFilter },
      { href: "/btst", label: "BTST", icon: Moon },
      { href: "/options", label: "Options", icon: Workflow },
    ],
  },
  {
    label: "Trading",
    items: [{ href: "/positions", label: "Positions", icon: Wallet }],
  },
  {
    label: "Research",
    items: [
      { href: "/backtest", label: "Backtest", icon: Gauge },
      { href: "/learn", label: "Learn", icon: GraduationCap },
    ],
  },
  {
    label: "Settings",
    items: [{ href: "/settings", label: "Settings", icon: Settings }],
  },
];

function isActive(path: string, href: string): boolean {
  return href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
}

/** A visible collapse / expand control (also: the top-bar button, Ctrl/⌘+B, the sidebar edge). */
function CollapseButton() {
  const { state, toggleSidebar, isMobile } = useSidebar();
  if (isMobile) return null; // on phones the menu is a slide-out sheet with its own close
  const collapsed = state === "collapsed";
  const label = collapsed ? "Expand menu" : "Collapse menu";
  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <SidebarMenuButton onClick={toggleSidebar} tooltip={label} aria-label={label}>
          {collapsed ? <ChevronsRight aria-hidden /> : <ChevronsLeft aria-hidden />}
          <span>{label}</span>
        </SidebarMenuButton>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

export function AppSidebar() {
  const path = usePathname();
  const items = (list: NavItem[]) =>
    list.map((n) => (
      <SidebarMenuItem key={n.href}>
        <SidebarMenuButton asChild isActive={isActive(path, n.href)} tooltip={n.label}>
          <Link href={n.href}>
            <n.icon aria-hidden />
            <span>{n.label}</span>
          </Link>
        </SidebarMenuButton>
      </SidebarMenuItem>
    ));
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild>
              <Link href="/">
                <span className="flex aspect-square size-8 items-center justify-center rounded-lg bg-sidebar-primary text-sidebar-primary-foreground">
                  <Gauge className="size-4" aria-hidden />
                </span>
                <span className="grid leading-tight">
                  <span className="font-semibold">FinTrack</span>
                  <span className="text-sm text-sidebar-foreground/60">v2 · research</span>
                </span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        {NAV_GROUPS.map((group) => (
          <SidebarGroup key={group.label}>
            <SidebarGroupLabel>{group.label}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>{items(group.items)}</SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter>
        <p className="px-2 text-sm text-sidebar-foreground/60 group-data-[collapsible=icon]:hidden">
          Phase 5–6 · paper sandbox + backtest. Paper only.
        </p>
        <CollapseButton />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
