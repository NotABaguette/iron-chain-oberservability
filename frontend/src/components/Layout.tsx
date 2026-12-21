import { useState, type ReactNode } from 'react';
import { NavLink, Outlet, useSearchParams } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { logout, USE_MOCK } from '../api/client';
import type { Me } from '../api/types';
import { ROLE_LABEL } from '../fa';
import { globalSearch } from '../lib/params';
import { FreshnessStrip } from './Freshness';
import { PasswordDialog } from './PasswordDialog';
import { ProvenanceProvider } from './Provenance';

const MAIN_NAV = [
  { to: '/', label: 'نمای زنجیره', end: true },
  { to: '/prices', label: 'قیمت‌ها' },
  { to: '/fx', label: 'دلار' },
  { to: '/ratios', label: 'نسبت‌ها' },
  { to: '/margins', label: 'حاشیه سود' },
  { to: '/balance', label: 'تولید و مصرف' },
  { to: '/codal', label: 'کدال' },
  { to: '/global', label: 'قیمت‌های جهانی' },
  { to: '/quality', label: 'کیفیت داده' },
];

export const ADMIN_NAV = [
  { to: '/admin/mapping', label: 'صف نگاشت نام‌ها' },
  { to: '/admin/national', label: 'آمار ملی' },
  { to: '/admin/links', label: 'حلقه‌های زنجیره' },
  { to: '/admin/tariffs', label: 'تعرفه انرژی' },
  { to: '/admin/ratios', label: 'نسبت‌های رسمی' },
  { to: '/admin/prices', label: 'قیمت‌های دستی' },
  { to: '/admin/runs', label: 'اجرای جمع‌آورها' },
  { to: '/admin/data', label: 'داده‌ها و منابع' },
  { to: '/admin/users', label: 'کاربران' },
];

export function Layout({ me }: { me: Me }) {
  const [sp] = useSearchParams();
  const search = globalSearch(sp);
  const qc = useQueryClient();
  const [pw, setPw] = useState(false);
  const out = useMutation({
    mutationFn: logout,
    onSettled: () => {
      qc.setQueryData(['me'], null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' });
    },
  });
  return (
    <div className="shell">
      <aside className="sidebar" aria-label="ناوبری">
        <div className="brand">
          <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="6" fill="var(--accent)" />
            <path d="M7 22h18M9 22V12l7-4 7 4v10" stroke="var(--accent-ink)" strokeWidth="2.5" fill="none" strokeLinejoin="round" />
          </svg>
          <div>
            پایش زنجیره فولاد
            <small>سنگ آهن تا محصول نهایی</small>
          </div>
        </div>
        <nav className="nav">
          {MAIN_NAV.map((n) => (
            <NavLink key={n.to} to={{ pathname: n.to, search }} end={n.end}>
              {n.label}
            </NavLink>
          ))}
          {me.role === 'editor' && (
            <>
              <div className="nav-group">مدیریت داده</div>
              <div className="sub">
                {ADMIN_NAV.map((n) => (
                  <NavLink key={n.to} to={{ pathname: n.to, search }}>
                    {n.label}
                  </NavLink>
                ))}
              </div>
            </>
          )}
        </nav>
      </aside>
      <header className="header">
        {USE_MOCK && <span className="badge warn">داده نمونه (mock)</span>}
        <div className="spacer" />
        <div className="user-chip">
          <span>{me.username}</span>
          <span className="role-badge">{ROLE_LABEL[me.role] ?? me.role}</span>
          <button className="btn small" type="button" onClick={() => setPw(true)} aria-haspopup="dialog">
            تغییر رمز
          </button>
          <button className="btn small" onClick={() => out.mutate()} disabled={out.isPending}>
            خروج
          </button>
        </div>
      </header>
      <main className="main" id="main">
        <ProvenanceProvider>
          <Outlet />
        </ProvenanceProvider>
      </main>
      <PasswordDialog open={pw} onClose={() => setPw(false)} />
    </div>
  );
}

export function Page({ title, sub, children }: { title: string; sub?: ReactNode; children: ReactNode }) {
  return (
    <>
      <div className="page-head">
        <h1>{title}</h1>
        {sub && <span className="sub">{sub}</span>}
      </div>
      <FreshnessStrip />
      {children}
    </>
  );
}
