import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Send } from 'lucide-react';
import { api, type Proposal } from '../lib/api';
import { longDate, message, money } from '../lib/format';
import { ActionForm, PageHeader, useLoad, useToast } from '../lib/ui';

type Message = { role: 'user' | 'assistant'; text: string; proposal?: Proposal | null; done?: 'saved' | 'dismissed'; error?: boolean };
const PROMPTS = ['How much did I spend on food last month?', 'Who owes me money?', 'What subscriptions do I have?', 'What will my balance be in 30 days?', 'Any unusual spending?', 'Spent 450 on Swiggy yesterday'];

/** Renders **bold** and "- " lists as elements, so a reply can never inject HTML. */
function RichText({ text }: { text: string }) {
  const bold = (line: string): ReactNode[] => line.split(/\*\*(.+?)\*\*/g).map((part, i) => i % 2 ? <strong key={i}>{part}</strong> : part);
  return <>{text.split('\n').map((line, i) => /^[-*] /.test(line) ? <div key={i} className="bullet">{bold(line.slice(2))}</div> : <div key={i}>{line ? bold(line) : ' '}</div>)}</>;
}

export default function CopilotView() {
  const toast = useToast();
  const engine = useLoad(api.copilotStatus).data?.engine;
  const { data: categories = [] } = useLoad(api.categories);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (messages.length) end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, [messages, busy]);

  const ask = async (query: string) => {
    query = query.trim();
    if (!query || busy) return;
    const history = messages.filter(m => !m.error).slice(-8).map(({ role, text }) => ({ role, text }));
    setMessages(m => [...m, { role: 'user', text: query }]);
    setInput('');
    setBusy(true);
    try {
      const r = await api.askCopilot(query, history);
      setMessages(m => [...m, { role: 'assistant', text: r.answer, proposal: r.proposal }]);
    } catch (e) {
      setMessages(m => [...m, { role: 'assistant', text: message(e), error: true }]);
    } finally { setBusy(false); }
  };
  const resolve = (i: number, done: Message['done']) => setMessages(m => m.map((x, j) => j === i ? { ...x, done } : x));

  return (
    <div className="copilot">
      <PageHeader title="Copilot" subtitle={engine === 'gemini' ? 'Answers come from your data. Your questions and the figures needed to answer them are sent to Google Gemini.' : 'Ask about your money in plain English'}>
        {!!messages.length && <button className="btn btn-secondary" disabled={busy} onClick={() => setMessages([])}>Clear</button>}
      </PageHeader>
      <div className="copilot-chat-container">
        <div className="copilot-messages" aria-live="polite">
          {!messages.length && <div className="prompts">{PROMPTS.map(p => <button key={p} className="btn btn-secondary" onClick={() => ask(p)}>{p}</button>)}</div>}
          {messages.map((m, i) => (
            <div key={i} className={`chat-msg ${m.role === 'user' ? 'user' : 'ai'}`}>
              <div className={`chat-bubble ${m.error ? 'bad' : ''}`}><RichText text={m.text} /></div>
              {m.proposal && (
                <div className="card proposal">
                  <div className="row between"><strong>{m.proposal.merchant}</strong><strong>{m.proposal.transaction_type === 'income' ? '+' : '−'}{money(m.proposal.amount)}</strong></div>
                  <div className="hint">{m.proposal.category} · {longDate(m.proposal.transaction_date)}</div>
                  {m.done ? <div className="hint">{m.done === 'saved' ? '✓ Saved' : 'Not saved'}</div> : (
                    <ActionForm submit="Save transaction" onCancel={() => resolve(i, 'dismissed')} onSubmit={async () => {
                      const { category, ...tx } = m.proposal!;
                      await api.saveTransaction({ ...tx, category_id: categories.find(c => c.name === category)?.id });
                      resolve(i, 'saved');
                      toast('Transaction saved');
                    }} />
                  )}
                </div>
              )}
            </div>
          ))}
          {busy && <div className="chat-msg ai"><div className="chat-bubble"><span className="spinner small" /> Looking at your data…</div></div>}
          <div ref={end} />
        </div>
        <form className="copilot-input-bar" onSubmit={e => { e.preventDefault(); ask(input); }}>
          <input className="copilot-input" aria-label="Ask the copilot" maxLength={500} placeholder="Ask a question, or say “spent 200 on lunch”" value={input} onChange={e => setInput(e.target.value)} />
          <button className="copilot-send-btn" aria-label="Send" disabled={!input.trim() || busy}><Send size={16} /></button>
        </form>
      </div>
    </div>
  );
}
