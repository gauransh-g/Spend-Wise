import { lazy, Suspense, useEffect, useState } from 'react';
import { ArrowLeftRight, BarChart2, LayoutDashboard, LogOut, Menu, MessageCircle, Moon, PiggyBank, Plus, ScanLine, Settings, Sun, Users } from 'lucide-react';
import LoginView from './components/LoginView';
import TransactionForm from './components/TransactionForm';
import { api, hasSession, logout, type User } from './lib/api';
import { message, setCurrency } from './lib/format';
import { Loading } from './lib/ui';
import { applyTheme, getStoredTheme } from './theme';

const DashboardView = lazy(() => import('./components/DashboardView'));
const TransactionsView = lazy(() => import('./components/TransactionsView'));
const GroupsView = lazy(() => import('./components/GroupsView'));
const BudgetsView = lazy(() => import('./components/BudgetsView'));
const AnalyticsView = lazy(() => import('./components/AnalyticsView'));
const ReceiptScannerView = lazy(() => import('./components/ReceiptScannerView'));
const CopilotView = lazy(() => import('./components/CopilotView'));
const SettingsView = lazy(() => import('./components/SettingsView'));

const NAV = [
  ['dashboard', 'Overview', LayoutDashboard], ['transactions', 'Transactions', ArrowLeftRight], ['receipts', 'Receipt scanner', ScanLine],
  ['budgets', 'Budgets', PiggyBank], ['groups', 'Groups & splits', Users], ['analytics', 'Analytics', BarChart2],
  ['copilot', 'Copilot', MessageCircle], ['settings', 'Settings', Settings],
] as const;

function readHash() {
  const [path, query] = location.hash.replace(/^#\/?/, '').split('?');
  return { tab: NAV.find(([id]) => id === path)?.[0] ?? 'dashboard', join: new URLSearchParams(query).get('join'), group: new URLSearchParams(query).get('id') };
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(hasSession);
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [route, setRoute] = useState(readHash);
  const [menu, setMenu] = useState(false);
  const [adding, setAdding] = useState(false);
  const [theme, setTheme] = useState(getStoredTheme);

  const signIn = (u: User) => { setCurrency(u.currency); setUser(u); };
  const signOut = () => { logout(); setUser(null); setMenu(false); location.hash = ''; };

  useEffect(() => {
    if (!hasSession()) return;
    api.me().then(u => { setCurrency(u.currency); setUser(u); setChecking(false); }, e => { if (hasSession()) setLoadError(message(e)); else setChecking(false); });
  }, [attempt]);
  useEffect(() => {
    const onHash = () => { setRoute(readHash()); setMenu(false); };
    const onLost = () => setUser(null);
    window.addEventListener('hashchange', onHash);
    window.addEventListener('sw:auth-lost', onLost);
    return () => { window.removeEventListener('hashchange', onHash); window.removeEventListener('sw:auth-lost', onLost); };
  }, []);

  if (checking) return <div className="splash"><Loading error={loadError} retry={() => { setLoadError(''); setAttempt(a => a + 1); }} /></div>;
  if (!user) return <LoginView onLogin={signIn} />;

  const view = {
    dashboard: () => <DashboardView user={user} />, transactions: () => <TransactionsView onAdd={() => setAdding(true)} />, groups: () => <GroupsView key={route.join} inviteCode={route.join} openId={route.group} />,
    budgets: () => <BudgetsView />, analytics: () => <AnalyticsView />, receipts: () => <ReceiptScannerView />, copilot: () => <CopilotView />,
    settings: () => <SettingsView user={user} onUser={signIn} onSignedOut={signOut} />,
  }[route.tab];

  return (
    <div className="app-shell" key={user.id + user.currency}>
      {menu && <button className="scrim" aria-label="Close menu" onClick={() => setMenu(false)} />}
      <aside className={`sidebar ${menu ? 'open' : ''}`}>
        <div className="sidebar-logo"><div className="sidebar-logo-icon">S</div><span className="sidebar-logo-text">SpendWise</span></div>
        <nav className="sidebar-nav" aria-label="Main">
          {NAV.map(([id, label, Icon]) => <a key={id} href={`#/${id}`} className={`nav-item ${route.tab === id ? 'active' : ''}`} aria-current={route.tab === id ? 'page' : undefined}><Icon className="nav-icon" size={17} />{label}</a>)}
        </nav>
        <div className="sidebar-user">
          <div className="sidebar-user-avatar">{user.full_name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase()}</div>
          <div className="sidebar-user-info"><div className="sidebar-user-name">{user.full_name}</div><div className="sidebar-user-email">{user.is_demo ? 'Demo account' : user.email}</div></div>
          <button className="icon-btn" aria-label="Sign out" title="Sign out" onClick={signOut}><LogOut size={16} /></button>
        </div>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <button className="icon-btn menu-btn" aria-label="Open menu" onClick={() => setMenu(true)}><Menu size={20} /></button>
          <span className="muted grow">{user.is_demo ? 'Demo: explore freely, this data is only yours' : ''}</span>
          <button className="topbar-icon-btn" aria-label={theme === 'dark' ? 'Use light mode' : 'Use dark mode'} onClick={() => { const next = theme === 'dark' ? 'light' : 'dark'; setTheme(next); applyTheme(next); }}>{theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}</button>
          <button className="btn btn-primary" onClick={() => setAdding(true)}><Plus size={15} /> Add</button>
        </header>
        <main className="page-content"><Suspense fallback={<Loading />}>{view()}</Suspense></main>
      </div>
      {adding && <TransactionForm onClose={() => setAdding(false)} />}
    </div>
  );
}
