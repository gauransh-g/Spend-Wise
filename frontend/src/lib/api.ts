// Same origin in production; in development Vite proxies /api to the backend.
const BASE = `${import.meta.env.VITE_API_URL ?? ''}/api/v1`;

export type User = { id: string; email: string; full_name: string; currency: string; is_demo: boolean };
export type TxType = 'expense' | 'income';
export type Category = { id: string; name: string; icon: string; color: string };
export type Account = { id: string; name: string; account_type: string; balance: number };
export type Transaction = {
  id: string; account_id: string | null; category_id: string | null; category_name: string; amount: number;
  merchant: string; description: string | null; transaction_type: TxType; transaction_date: string;
};
export type TransactionInput = {
  merchant: string; amount: number; transaction_type: TxType; category_id?: string; description?: string; transaction_date?: string;
};
export type TransactionPage = { items: Transaction[]; total: number; income: number; expenses: number };
export type Summary = {
  month: number; year: number; income: number; expenses: number; savings: number; savings_rate: number | null; total_balance: number;
  category_breakdown: { category: string; amount: number; count: number }[]; trend: { month: string; income: number; expenses: number }[];
};
export type Insight = { title: string; description: string; severity: 'info' | 'warning' | 'success' };
export type Budget = {
  id: string; category_id: string; category_name: string; amount_limit: number; spent: number; percentage: number; projected: number;
};
export type Forecast = {
  method: 'regression' | 'average'; history_days: number; starting_balance: number; ending_balance: number; lowest_balance: number; lowest_date: string;
  backtest: { regression_mae: number; average_mae: number; holdout_days: number } | null;
  points: { date: string; balance: number; low: number; high: number; expenses: number; income: number }[];
};
export type Anomaly = {
  transaction_id: string; merchant: string; category: string; amount: number; date: string; typical: number; times_typical: number;
  severity: 'high' | 'medium';
};
export type Recurring = {
  merchant: string; category: string; type: TxType; amount: number; frequency: string; next_date: string; monthly_cost: number; occurrences: number;
};
export type Member = { id: string; name: string; user_id: string | null };
export type GroupSummary = { id: string; name: string; description: string | null; member_count: number; total_spent: number; my_balance: number };
export type Payment = { payer_id: string; payer_name: string; payee_id: string; payee_name: string; amount: number };
export type GroupDetail = {
  id: string; name: string; description: string | null; invite_code: string; my_member_id: string; is_owner: boolean; members: Member[];
  balances: Record<string, number>; suggested: Payment[];
  expenses: { id: string; paid_by: string; amount: number; description: string; created_at: string; splits: { member_id: string; amount_owed: number }[] }[];
  settlements: { id: string; payer_id: string; payee_id: string; amount: number; settled_at: string }[];
};
export type InvitePreview = { group_name: string; already_member: boolean; open_seats: Member[] };
export type Receipt = {
  id: string; filename: string | null; status: 'draft' | 'saved'; raw_text: string; created_at: string;
  parsed: {
    merchant: string; date: string; date_found: boolean; subtotal: number; tax: number; total: number; category: string;
    items: { name: string; quantity: number; unit_price: number; total_price: number }[]; warnings: string[];
  };
};
export type Proposal = { merchant: string; amount: number; transaction_type: TxType; category: string; transaction_date: string };
export type CopilotReply = { answer: string; engine: 'gemini' | 'rules'; proposal: Proposal | null };
type Session = { access_token: string; user: User };

const TOKEN = 'sw_token';
export const hasSession = () => !!localStorage.getItem(TOKEN);
export const logout = () => { localStorage.removeItem(TOKEN); localStorage.removeItem('sw_user'); };

function startSession(s: Session) {
  localStorage.setItem(TOKEN, s.access_token);
  return s.user;
}

function errorMessage(detail: unknown, status: number): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = String(detail[0].loc?.at(-1) ?? '').replaceAll('_', ' ');
    return `${field ? `${field[0].toUpperCase()}${field.slice(1)}: ` : ''}${detail[0].msg}`;
  }
  return `Something went wrong (error ${status}).`;
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {};
  const token = localStorage.getItem(TOKEN);
  if (token) headers.Authorization = `Bearer ${token}`;
  const isForm = body instanceof FormData || body instanceof URLSearchParams;
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json';
  let res: Response;
  try {
    res = await fetch(BASE + path, { method, headers, body: body === undefined ? undefined : isForm ? body as BodyInit : JSON.stringify(body) });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  if (!res.ok) {
    if (res.status === 401 && token) {
      logout();
      window.dispatchEvent(new Event('sw:auth-lost'));
    }
    throw new Error(errorMessage((await res.json().catch(() => null))?.detail, res.status));
  }
  return res;
}

const get = async <T,>(path: string): Promise<T> => (await request('GET', path)).json();

/** Change something, then tell every mounted view to reload. */
async function change<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await request(method, path, body);
  const data = res.status === 204 ? undefined : await res.json();
  window.dispatchEvent(new Event('sw:data-changed'));
  return data as T;
}

const session = async (path: string, body?: unknown) => startSession(await (await request('POST', path, body)).json());
const form = (fields: Record<string, string | File>) => {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) f.append(k, v);
  return f;
};

export const api = {
  login: (email: string, password: string) => session('/auth/token', new URLSearchParams({ username: email, password })),
  register: (data: { email: string; password: string; full_name: string }) => session('/auth/register', data),
  demo: () => session('/auth/demo'),
  me: () => get<User>('/auth/me'),
  updateMe: async (data: Partial<Pick<User, 'full_name' | 'currency'>>): Promise<User> => (await request('PATCH', '/auth/me', data)).json(),
  changePassword: (current_password: string, new_password: string) => session('/auth/change-password', { current_password, new_password }),
  deleteAccount: (password: string) => request('POST', '/auth/delete-account', { password }),

  accounts: () => get<Account[]>('/transactions/accounts'),
  updateAccount: (a: Account) => change<Account>('PATCH', `/transactions/accounts/${a.id}`, a),
  categories: () => get<Category[]>('/transactions/categories'),
  summary: (month: number, year: number) => get<Summary>(`/transactions/summary/monthly?month=${month}&year=${year}`),
  transactions: (params: Record<string, string | number>) =>
    get<TransactionPage>(`/transactions/?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '').map(([k, v]) => [k, String(v)]))}`),
  saveTransaction: (data: TransactionInput, id?: string) => change<Transaction>(id ? 'PUT' : 'POST', `/transactions/${id ?? ''}`, data),
  deleteTransaction: (id: string) => change<void>('DELETE', `/transactions/${id}`),
  importCsv: (file: File) => change<{ imported: number; skipped: number; errors: string[] }>('POST', '/transactions/import/csv', form({ file })),
  exportCsv: async () => {
    const url = URL.createObjectURL(await (await request('GET', '/transactions/export/csv')).blob());
    const a = Object.assign(document.createElement('a'), { href: url, download: 'spendwise-transactions.csv' });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  budgets: () => get<Budget[]>('/intelligence/budgets'),
  setBudget: (category_id: string, amount_limit: number) => change<Budget[]>('PUT', '/intelligence/budgets', { category_id, amount_limit }),
  deleteBudget: (id: string) => change<void>('DELETE', `/intelligence/budgets/${id}`),
  insights: () => get<Insight[]>('/intelligence/insights'),
  forecast: (days: number) => get<Forecast>(`/intelligence/forecast?days=${days}`),
  anomalies: () => get<Anomaly[]>('/intelligence/anomalies'),
  recurring: () => get<Recurring[]>('/intelligence/recurring'),

  groups: () => get<GroupSummary[]>('/groups/'),
  group: (id: string) => get<GroupDetail>(`/groups/${id}`),
  createGroup: (data: { name: string; description?: string; member_names: string[] }) => change<GroupDetail>('POST', '/groups/', data),
  deleteGroup: (id: string) => change<void>('DELETE', `/groups/${id}`),
  addMember: (id: string, name: string) => change<GroupDetail>('POST', `/groups/${id}/members`, { name }),
  addGroupExpense: (id: string, data: { paid_by: string; amount: number; description: string; splits: { member_id: string; amount_owed: number }[] }) =>
    change<GroupDetail>('POST', `/groups/${id}/expenses`, data),
  deleteGroupExpense: (id: string, expenseId: string) => change<GroupDetail>('DELETE', `/groups/${id}/expenses/${expenseId}`),
  settle: (id: string, p: Payment) => change<GroupDetail>('POST', `/groups/${id}/settlements`, { payer_id: p.payer_id, payee_id: p.payee_id, amount: p.amount }),
  previewInvite: (code: string) => get<InvitePreview>(`/groups/invite/${encodeURIComponent(code)}`),
  joinGroup: (invite_code: string, member_id?: string) => change<GroupDetail>('POST', '/groups/join', { invite_code, member_id }),

  receipts: () => get<Receipt[]>('/receipts/'),
  scanReceipt: (input: { file?: File; text?: string }) =>
    change<Receipt>('POST', '/receipts/scan', form(input.text ? { raw_text: input.text } : { file: input.file! })),
  confirmReceipt: (id: string, data: TransactionInput) => change<Transaction>('POST', `/receipts/${id}/confirm`, data),
  deleteReceipt: (id: string) => change<void>('DELETE', `/receipts/${id}`),

  copilotStatus: () => get<{ engine: 'gemini' | 'rules' }>('/copilot/status'),
  askCopilot: async (query: string, history: { role: 'user' | 'assistant'; text: string }[]): Promise<CopilotReply> =>
    (await request('POST', '/copilot/query', { query, history })).json(),
};
