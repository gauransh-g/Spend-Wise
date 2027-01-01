import { useState } from 'react';
import { MessageCircle, ScanLine, TrendingUp, Users } from 'lucide-react';
import { api, type User } from '../lib/api';
import { message } from '../lib/format';
import { ActionForm, Field } from '../lib/ui';

const FEATURES = [
  [ScanLine, 'Scan receipts', 'Photos and PDFs become itemised expenses you can check before saving'],
  [TrendingUp, 'See what’s coming', 'A 30-day balance forecast built from your bills and spending habits'],
  [Users, 'Split fairly', 'Equal or custom shares, settled in as few payments as possible'],
  [MessageCircle, 'Just ask', 'Questions in plain English, answered from your own data'],
] as const;

export default function LoginView({ onLogin }: { onLogin: (u: User) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [form, setForm] = useState({ email: '', password: '', full_name: '' });
  const [demo, setDemo] = useState<{ busy: boolean; error: string }>({ busy: false, error: '' });
  const set = (patch: Partial<typeof form>) => setForm(f => ({ ...f, ...patch }));
  const isNew = mode === 'register';

  const startDemo = async () => {
    setDemo({ busy: true, error: '' });
    try { onLogin(await api.demo()); } catch (e) { setDemo({ busy: false, error: message(e) }); }
  };

  return (
    <div className="login">
      <div className="login-brand">
        <div className="row"><div className="sidebar-logo-icon">S</div><strong>SpendWise</strong></div>
        <h1>Know where your money goes, and where it’s heading</h1>
        <div className="stack">{FEATURES.map(([Icon, title, text]) => <div key={title} className="row"><Icon size={20} aria-hidden /><div><strong>{title}</strong><div>{text}</div></div></div>)}</div>
      </div>
      <main className="login-form">
        <div>
          <h2>{isNew ? 'Create your account' : 'Sign in'}</h2>
          <button className="btn btn-primary full" disabled={demo.busy} onClick={startDemo}>{demo.busy ? <><span className="spinner small" /> Preparing your demo…</> : 'Try the demo, no sign-up'}</button>
          <p className="hint center">A private copy with five months of sample data</p>
          {demo.error && <div className="notice bad" role="alert">{demo.error}</div>}
          <div className="divider">or</div>
          <ActionForm key={mode} submit={isNew ? 'Create account' : 'Sign in'} onSubmit={async () => onLogin(isNew ? await api.register(form) : await api.login(form.email, form.password))}>
            {isNew && <Field label="Name"><input className="form-input" required maxLength={100} autoComplete="name" value={form.full_name} onChange={e => set({ full_name: e.target.value })} /></Field>}
            <Field label="Email"><input className="form-input" type="email" required autoComplete="email" value={form.email} onChange={e => set({ email: e.target.value })} /></Field>
            <Field label="Password" hint={isNew ? 'At least 8 characters' : undefined}>
              <input className="form-input" type="password" required minLength={isNew ? 8 : undefined} maxLength={72} autoComplete={isNew ? 'new-password' : 'current-password'} value={form.password} onChange={e => set({ password: e.target.value })} />
            </Field>
          </ActionForm>
          <button className="link" onClick={() => setMode(isNew ? 'login' : 'register')}>{isNew ? 'Already have an account? Sign in' : 'New here? Create an account'}</button>
        </div>
      </main>
    </div>
  );
}
