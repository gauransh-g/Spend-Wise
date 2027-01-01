import { useState } from 'react';
import { ArrowLeft, Link as LinkIcon, Plus, Trash2, UserPlus, X } from 'lucide-react';
import { api, type GroupDetail, type Payment } from '../lib/api';
import { money, shortDate } from '../lib/format';
import { ActionForm, Confirm, Empty, Field, Loading, Modal, PageHeader, useLoad, useToast } from '../lib/ui';
import { Owed } from './DashboardView';

const show = (id?: string) => { location.hash = id ? `#/groups?id=${id}` : '#/groups'; };

export default function GroupsView({ inviteCode, openId }: { inviteCode: string | null; openId: string | null }) {
  const { data: groups, error, reload } = useLoad(api.groups);
  const [dialog, setDialog] = useState<'create' | 'join' | null>(inviteCode ? 'join' : null);
  const open = (g: GroupDetail) => { setDialog(null); show(g.id); };

  if (openId) return <GroupPage id={openId} onBack={() => show()} />;
  return (
    <>
      <PageHeader title="Groups & splits" subtitle="Share costs and settle up with the fewest payments">
        <button className="btn btn-secondary" onClick={() => setDialog('join')}>Join with a code</button>
        <button className="btn btn-primary" onClick={() => setDialog('create')}><Plus size={15} /> New group</button>
      </PageHeader>
      {!groups ? <Loading error={error} retry={reload} /> : groups.length ? (
        <div className="groups-grid">
          {groups.map(g => (
            <button key={g.id} className="group-card" onClick={() => show(g.id)}>
              <div className="group-card-title">{g.name}</div>
              <div className="hint">{g.description || `${g.member_count} members`}</div>
              <div className="row between" style={{ marginTop: 16 }}><span><span className="hint">Total spent</span><br /><strong>{money(g.total_spent)}</strong></span><Owed amount={g.my_balance} /></div>
            </button>
          ))}
        </div>
      ) : <div className="card"><Empty icon="👥" title="No groups yet">Create one for a trip, a flat or a dinner. Friends don't need an account to be included.</Empty></div>}
      {dialog === 'create' && <CreateGroup onClose={() => setDialog(null)} onDone={open} />}
      {dialog === 'join' && <JoinGroup initial={inviteCode ?? ''} onClose={() => { setDialog(null); if (inviteCode) show(); }} onDone={open} />}
    </>
  );
}

function CreateGroup({ onClose, onDone }: { onClose: () => void; onDone: (g: GroupDetail) => void }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [members, setMembers] = useState(['', '']);
  return (
    <Modal title="New group" onClose={onClose}>
      <ActionForm submit="Create group" onCancel={onClose}
        onSubmit={async () => onDone(await api.createGroup({ name, description: description || undefined, member_names: members.map(m => m.trim()).filter(Boolean) }))}>
        <Field label="Name"><input className="form-input" required autoFocus maxLength={100} placeholder="e.g. Goa Trip" value={name} onChange={e => setName(e.target.value)} /></Field>
        <Field label="Description (optional)"><input className="form-input" maxLength={500} value={description} onChange={e => setDescription(e.target.value)} /></Field>
        <div className="form-label">Other members (you're already included)</div>
        <div className="stack tight">
          {members.map((m, i) => (
            <div key={i} className="row">
              <input className="form-input" aria-label={`Member ${i + 1}`} maxLength={100} placeholder="Name" value={m} onChange={e => setMembers(ms => ms.map((x, j) => j === i ? e.target.value : x))} />
              <button type="button" className="icon-btn" aria-label={`Remove member ${i + 1}`} onClick={() => setMembers(ms => ms.filter((_, j) => j !== i))}><X size={15} /></button>
            </div>
          ))}
          <button type="button" className="btn btn-secondary" onClick={() => setMembers(ms => [...ms, ''])}><UserPlus size={14} /> Add another</button>
        </div>
      </ActionForm>
    </Modal>
  );
}

function JoinGroup({ initial, onClose, onDone }: { initial: string; onClose: () => void; onDone: (g: GroupDetail) => void }) {
  const [code, setCode] = useState(initial);
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof api.previewInvite>> | null>(null);
  const [seat, setSeat] = useState('');
  return (
    <Modal title={preview ? `Join ${preview.group_name}` : 'Join a group'} onClose={onClose}>
      {!preview ? (
        <ActionForm key="code" submit="Continue" onCancel={onClose} onSubmit={async () => setPreview(await api.previewInvite(code.trim()))}>
          <Field label="Invite code"><input className="form-input" required autoFocus value={code} onChange={e => setCode(e.target.value)} /></Field>
        </ActionForm>
      ) : preview.already_member ? <p>You're already in this group.</p> : (
        <ActionForm key="seat" submit="Join group" onCancel={onClose} onSubmit={async () => onDone(await api.joinGroup(code.trim(), seat || undefined))}>
          <Field label="Which member are you?" hint="Picking your name links you to the expenses already added for you.">
            <select className="form-select" value={seat} onChange={e => setSeat(e.target.value)}>
              <option value="">I'm not listed, add me</option>{preview.open_seats.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select>
          </Field>
        </ActionForm>
      )}
    </Modal>
  );
}

function GroupPage({ id, onBack }: { id: string; onBack: () => void }) {
  const toast = useToast();
  const { data: g, error, reload } = useLoad(() => api.group(id), id);
  const [dialog, setDialog] = useState<'expense' | 'member' | 'delete' | null>(null);
  const [settling, setSettling] = useState<Payment | null>(null);
  const [removing, setRemoving] = useState<GroupDetail['expenses'][number] | null>(null);
  const [name, setName] = useState('');
  if (!g) return <><button className="btn btn-secondary" onClick={onBack}><ArrowLeft size={14} /> Groups</button><Loading error={error} retry={reload} /></>;
  const names = Object.fromEntries(g.members.map(m => [m.id, m.id === g.my_member_id ? 'You' : m.name]));

  const copyInvite = async () => {
    const link = `${location.origin}/#/groups?join=${g.invite_code}`;
    try { await navigator.clipboard.writeText(link); toast('Invite link copied'); } catch { prompt('Copy this invite link:', link); }
  };

  return (
    <>
      <button className="btn btn-secondary" style={{ marginBottom: 14 }} onClick={onBack}><ArrowLeft size={14} /> Groups</button>
      <PageHeader title={g.name} subtitle={g.description || `${g.members.length} members`}>
        <button className="btn btn-secondary" onClick={copyInvite}><LinkIcon size={14} /> Invite</button>
        {g.is_owner && <button className="btn btn-secondary" aria-label="Delete group" onClick={() => setDialog('delete')}><Trash2 size={14} /></button>}
        <button className="btn btn-primary" onClick={() => setDialog('expense')}><Plus size={15} /> Add expense</button>
      </PageHeader>

      <div className="dashboard-grid">
        <section className="card">
          <div className="card-header"><h2 className="card-title">Members</h2><button className="card-action" onClick={() => setDialog('member')}>Add</button></div>
          {g.members.map(m => {
            const b = g.balances[m.id];
            return (
              <div key={m.id} className="list-row"><div className="grow"><strong>{names[m.id]}</strong>{!m.user_id && <span className="hint"> · not joined yet</span>}</div>
                {b ? <span><span className="muted">{b > 0 ? 'gets back' : 'owes'}</span> <strong className={b > 0 ? 'good' : 'bad'}>{money(Math.abs(b))}</strong></span> : <span className="muted">settled</span>}
              </div>
            );
          })}
        </section>
        <section className="card">
          <div className="card-header"><h2 className="card-title">To settle up</h2></div>
          {g.suggested.length ? g.suggested.map(p => (
            <div key={p.payer_id + p.payee_id} className="list-row">
              <div className="grow">{names[p.payer_id]} → {names[p.payee_id]}</div><strong>{money(p.amount)}</strong>
              <button className="btn btn-primary small" onClick={() => setSettling(p)}>Mark paid</button>
            </div>
          )) : <Empty icon="✅" title="All settled up" />}
        </section>
      </div>

      <section className="card">
        <div className="card-header"><h2 className="card-title">Activity</h2></div>
        {!g.expenses.length && !g.settlements.length && <Empty icon="🧾" title="No expenses yet" />}
        {[...g.expenses.map(e => ({ at: e.created_at, e })), ...g.settlements.map(s => ({ at: s.settled_at, s }))].sort((a, b) => b.at.localeCompare(a.at)).map(row => 'e' in row ? (
          <div key={row.e.id} className="list-row">
            <div className="grow"><strong>{row.e.description}</strong><div className="hint">{names[row.e.paid_by]} paid · {shortDate(row.at)} · {row.e.splits.map(s => `${names[s.member_id]} ${money(s.amount_owed)}`).join(', ')}</div></div>
            <strong>{money(row.e.amount)}</strong>
            <button className="icon-btn" aria-label={`Delete ${row.e.description}`} onClick={() => setRemoving(row.e)}><Trash2 size={14} /></button>
          </div>
        ) : (
          <div key={row.s.id} className="list-row"><div className="grow">{names[row.s.payer_id]} paid {names[row.s.payee_id]}<div className="hint">Settlement · {shortDate(row.at)}</div></div><strong className="good">{money(row.s.amount)}</strong></div>
        ))}
      </section>

      {dialog === 'expense' && <AddExpense group={g} names={names} onClose={() => setDialog(null)} />}
      {dialog === 'member' && (
        <Modal title="Add a member" onClose={() => setDialog(null)}>
          <ActionForm submit="Add" onCancel={() => setDialog(null)} onSubmit={async () => { await api.addMember(id, name); setName(''); setDialog(null); }}>
            <Field label="Name" hint="They can link their own account later with the invite link."><input className="form-input" required autoFocus maxLength={100} value={name} onChange={e => setName(e.target.value)} /></Field>
          </ActionForm>
        </Modal>
      )}
      {dialog === 'delete' && <Confirm title={`Delete ${g.name}?`} text="This removes the group and its expenses for every member." submit="Delete group"
        onConfirm={async () => { await api.deleteGroup(id); onBack(); }} onClose={() => setDialog(null)} />}
      {removing && <Confirm title="Delete this expense?" text={`${removing.description}, ${money(removing.amount)}. Everyone's balance will change.`} submit="Delete"
        onConfirm={() => api.deleteGroupExpense(id, removing.id)} onClose={() => setRemoving(null)} />}
      {settling && (
        <Modal title="Record this payment?" onClose={() => setSettling(null)}>
          <ActionForm submit="Record payment" onCancel={() => setSettling(null)} onSubmit={async () => { await api.settle(id, settling); setSettling(null); toast('Payment recorded'); }}>
            <p>{names[settling.payer_id]} paid {names[settling.payee_id]} <strong>{money(settling.amount)}</strong>.</p><p className="hint">SpendWise only keeps the record. It doesn't move any money.</p>
          </ActionForm>
        </Modal>
      )}
    </>
  );
}

function AddExpense({ group, names, onClose }: { group: GroupDetail; names: Record<string, string>; onClose: () => void }) {
  const [description, setDescription] = useState('');
  const [amount, setAmount] = useState('');
  const [paidBy, setPaidBy] = useState(group.my_member_id);
  const [custom, setCustom] = useState(false);
  const [shares, setShares] = useState<Record<string, string>>({});
  const left = Math.round(Number(amount) * 100) - group.members.reduce((a, m) => a + Math.round(Number(shares[m.id] || 0) * 100), 0);
  const splits = custom ? group.members.map(m => ({ member_id: m.id, amount_owed: Number(shares[m.id] || 0) })).filter(s => s.amount_owed > 0) : [];

  return (
    <Modal title="Add expense" onClose={onClose}>
      <ActionForm submit="Add expense" onCancel={onClose} disabled={custom && left !== 0}
        onSubmit={async () => { await api.addGroupExpense(group.id, { description, amount: Number(amount), paid_by: paidBy, splits }); onClose(); }}>
        <Field label="What was it for?"><input className="form-input" required autoFocus maxLength={200} placeholder="e.g. Dinner" value={description} onChange={e => setDescription(e.target.value)} /></Field>
        <div className="form-row">
          <Field label="Amount"><input className="form-input" required type="number" inputMode="decimal" min="0.01" step="0.01" value={amount} onChange={e => setAmount(e.target.value)} /></Field>
          <Field label="Paid by"><select className="form-select" value={paidBy} onChange={e => setPaidBy(e.target.value)}>{group.members.map(m => <option key={m.id} value={m.id}>{names[m.id]}</option>)}</select></Field>
        </div>
        <div className="card-tabs block">
          <button type="button" aria-pressed={!custom} className={`card-tab ${custom ? '' : 'active'}`} onClick={() => setCustom(false)}>Split equally</button>
          <button type="button" aria-pressed={custom} className={`card-tab ${custom ? 'active' : ''}`} onClick={() => setCustom(true)}>Custom amounts</button>
        </div>
        {custom ? (
          <div className="stack tight">
            {group.members.map(m => (
              <label key={m.id} className="row between"><span>{names[m.id]}</span>
                <input className="form-input" style={{ maxWidth: 140 }} type="number" inputMode="decimal" min="0" step="0.01" placeholder="0" value={shares[m.id] ?? ''} onChange={e => setShares(s => ({ ...s, [m.id]: e.target.value }))} /></label>
            ))}
            <div className={`hint ${left ? 'bad' : ''}`}>{left ? `${money(Math.abs(left) / 100)} ${left > 0 ? 'left to assign' : 'too much assigned'}` : 'Adds up to the total'}</div>
          </div>
        ) : Number(amount) > 0 && <div className="notice">About {money(Math.round(Number(amount) / group.members.length * 100) / 100)} each, between {group.members.length} people</div>}
      </ActionForm>
    </Modal>
  );
}
