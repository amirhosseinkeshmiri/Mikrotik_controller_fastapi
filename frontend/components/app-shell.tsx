"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

const links = [
  { href: "/", label: "Dashboard", icon: "▦" },
  { href: "/users", label: "Users", icon: "◎" },
];

function Navigation({ mobile = false, onNavigate }: { mobile?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="primary-nav" aria-label={mobile ? "Mobile navigation" : "Primary navigation"}>
      {links.map((link) => {
        const active = link.href === "/" ? pathname === "/" : pathname.startsWith(link.href);
        return (
          <Link key={link.href} href={link.href} className={active ? "active" : ""} aria-current={active ? "page" : undefined} onClick={onNavigate}>
            <span aria-hidden="true">{link.icon}</span>
            {link.label}
          </Link>
        );
      })}
    </nav>
  );
}

function Brand() {
  return (
    <Link href="/" className="brand" aria-label="MikroTik HotSpot Manager home">
      <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
      <span><strong>HotSpot</strong><small>Manager</small></span>
    </Link>
  );
}

export function AppShell({ children, onLogout }: { children: ReactNode; onLogout?: () => void }) {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Brand />
        <Navigation />
        <div className="sidebar-footer">
          <span className="connection-dot" aria-hidden="true" />
          <div><strong>Management console</strong><small>Router-aware administration</small></div>
          {onLogout && <button className="button button-ghost button-small" onClick={onLogout}>Sign out</button>}
        </div>
      </aside>

      <header className="mobile-header">
        <Brand />
        <button className="icon-button mobile-menu-button" aria-label={mobileOpen ? "Close navigation" : "Open navigation"} aria-expanded={mobileOpen} onClick={() => setMobileOpen((open) => !open)}>
          {mobileOpen ? "×" : "☰"}
        </button>
      </header>

      {mobileOpen && (
        <div className="mobile-nav-panel">
          <Navigation mobile onNavigate={() => setMobileOpen(false)} />
        </div>
      )}

      <main className="app-content">{children}</main>
    </div>
  );
}
