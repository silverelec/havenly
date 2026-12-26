'use client';

import Image from 'next/image';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useTheme } from './ThemeProvider';
import styles from './AppShell.module.css';

interface NavItem {
  href: string;
  icon: string;
  label: string;
  badge?: string;
}

const TOOLS: NavItem[] = [
  { href: '/',        icon: '/icons/scan.png',    label: 'Scan Neighbourhood' },
  { href: '/picks',   icon: '/icons/picks.png',   label: 'Our Picks',   badge: 'NEW' },
  { href: '/compare', icon: '/icons/compare.png', label: 'Compare Areas' },
];

const INFO: NavItem[] = [
  { href: '/about', icon: '/icons/about.png', label: 'About' },
];

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { theme, toggle } = useTheme();

  function isActive(href: string) {
    if (href === '/') return pathname === '/' || pathname.startsWith('/scan');
    return pathname.startsWith(href);
  }

  function pageTitle() {
    if (pathname.startsWith('/picks'))   return { title: 'Our Picks', sub: 'Top-rated BC neighbourhoods' };
    if (pathname.startsWith('/compare')) return { title: 'Compare Areas', sub: 'Side-by-side neighbourhood comparison' };
    if (pathname.startsWith('/about'))   return { title: 'About', sub: 'How Havenly works' };
    return { title: 'Scan Neighbourhood', sub: 'Enter a BC postal code to get started' };
  }

  const { title, sub } = pageTitle();

  return (
    <div className={styles.shell}>
      {/* Sidebar */}
      <aside className={styles.sidebar}>
        <div className={styles.logo}>
          <Image src="/icons/logo.png" alt="Havenly" width={38} height={38} className="icon" />
          <div>
            <div className={styles.logoText}>Havenly</div>
            <div className={styles.logoSub}>BC Neighbourhood Intelligence</div>
          </div>
        </div>

        <nav className={styles.nav}>
          <div className={styles.navLabel}>Tools</div>
          {TOOLS.map(item => (
            <Link
              key={item.href}
              href={item.href}
              className={`${styles.navItem} ${isActive(item.href) ? styles.navItemActive : ''}`}
            >
              <Image src={item.icon} alt="" width={22} height={22} className={`icon ${styles.navIcon}`} />
              <span className={styles.navLabel2}>{item.label}</span>
              {item.badge && <span className={styles.navBadge}>{item.badge}</span>}
            </Link>
          ))}

          <div className={styles.navLabel} style={{ marginTop: 16 }}>Info</div>
          {INFO.map(item => (
            <Link
              key={item.href}
              href={item.href}
              className={`${styles.navItem} ${isActive(item.href) ? styles.navItemActive : ''}`}
            >
              <Image src={item.icon} alt="" width={22} height={22} className={`icon ${styles.navIcon}`} />
              <span className={styles.navLabel2}>{item.label}</span>
            </Link>
          ))}
        </nav>
      </aside>

      {/* Main */}
      <div className={styles.main}>
        {/* Topbar */}
        <header className={styles.topbar}>
          <div>
            <div className={styles.topbarTitle}>{title}</div>
            <div className={styles.topbarSub}>{sub}</div>
          </div>
          <div className={styles.topbarRight}>
            <button className={styles.btnGhost} onClick={toggle} title="Toggle dark mode">
              <Image src="/icons/darkmode.png" alt="" width={16} height={16} className="icon" />
              {theme === 'dark' ? 'Light mode' : 'Dark mode'}
            </button>
          </div>
        </header>

        {/* Page content */}
        <main className={styles.content}>
          {children}
        </main>
      </div>
    </div>
  );
}
