import { useState } from 'react';
import { api, logout, type Account, type User } from '../lib/api';
import { ActionForm, Field, Loading, Modal, PageHeader, useLoad, useToast } from '../lib/ui';

export default function SettingsView({ user, onUser, onSignedOut }: { user: User; onUser: (u: User) => void; onSignedOut: () => void }) {
  const toast = useToast();
  const { data: accounts, error, reload } = useLoad(api.accounts);
  const [profile, setProfile] = useState({ full_name: user.full_name, currency: user.currency });
  const [pw, setPw] = useState({ current: '', next: '', confirm: '' });
  const [deleting, setDeleting] = useState(false);
  const [password, setPassword] = useState('');

  return (
    <div className="stack narrow">
      <PageHeader title="Settings" subtitle={user.is_demo ? 'Demo account: it and its data are deleted after a day' : user.email} />
      <section className="card">
        <h2 className="card-title">Profile</h2>
        <ActionForm submit="Save" onSubmit={async () => { onUser(await api.updateMe(profile)); toast('Profile saved'); }}>
          <div className="form-row">
            <Field label="Name"><input className="form-input" required maxLength={100} value={profile.full_name} onChange={e => setProfile({ ...profile, full_name: e.target.value })} /></Field>
            <Field label="Currency" hint="Changes the symbol only. Amounts aren't converted.">
              <select className="form-select" value={profile.currency} onChange={e => setProfile({ ...profile, currency: e.target.value })}>
                <option value="INR">Indian rupee (₹)</option><option value="USD">US dollar ($)</option><option value="EUR">Euro (€)</option><option value="GBP">British pound (£)</option>
              </select>
            </Field>
          </div>
        </ActionForm>
      </section>
      <section className="card">
        <h2 className="card-title">Account balance</h2>
        {accounts ? accounts.map(a => <BalanceForm key={a.id + a.balance} account={a} />) : <Loading error={error} retry={reload} />}
      </section>
      {!user.is_demo && (
        <section className="card">
          <h2 className="card-title">Password</h2>
          <ActionForm submit="Change password" onSubmit={async () => {
            if (pw.next !== pw.confirm) throw new Error("The new passwords don't match.");
            await api.changePassword(pw.current, pw.next);
            setPw({ current: '', next: '', confirm: '' });
            toast('Password changed. Other devices have been signed out.');
          }}>
            <Field label="Current password"><input className="form-input" type="password" required autoComplete="current-password" value={pw.current} onChange={e => setPw({ ...pw, current: e.target.value })} /></Field>
            <div className="form-row">
              <Field label="New password" hint="At least 8 characters"><input className="form-input" type="password" required minLength={8} maxLength={72} autoComplete="new-password" value={pw.next} onChange={e => setPw({ ...pw, next: e.target.value })} /></Field>
              <Field label="Repeat new password"><input className="form-input" type="password" required autoComplete="new-password" value={pw.confirm} onChange={e => setPw({ ...pw, confirm: e.target.value })} /></Field>
            </div>
          </ActionForm>
        </section>
      )}
      <section className="card row between wrap">
        <div><h2 className="card-title">Delete account</h2><p className="hint">Permanently removes your account, transactions, budgets and receipts.</p></div>
        <button className="btn btn-danger" onClick={() => setDeleting(true)}>Delete account</button>
      </section>
      {deleting && (
        <Modal title="Delete your account?" onClose={() => setDeleting(false)}>
          <ActionForm submit="Delete everything" danger onCancel={() => setDeleting(false)} onSubmit={async () => { await api.deleteAccount(password); logout(); onSignedOut(); }}>
            <p>This can't be undone. In groups you share with others, your name and past expenses stay so their balances remain correct.</p>
            {!user.is_demo && <Field label="Your password"><input className="form-input" type="password" required autoFocus autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} /></Field>}
          </ActionForm>
        </Modal>
      )}
    </div>
  );
}

function BalanceForm({ account }: { account: Account }) {
  const toast = useToast();
  const [form, setForm] = useState({ name: account.name, balance: String(account.balance) });
  return (
    <ActionForm submit="Update" onSubmit={async () => { await api.updateAccount({ ...account, name: form.name, balance: Number(form.balance) }); toast('Account updated'); }}>
      <div className="form-row">
        <Field label="Account name"><input className="form-input" required maxLength={100} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Current balance" hint="Set this to match your bank. Transactions adjust it from here."><input className="form-input" type="number" required step="0.01" value={form.balance} onChange={e => setForm({ ...form, balance: e.target.value })} /></Field>
      </div>
    </ActionForm>
  );
}
