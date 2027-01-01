let currency = 'INR';
export const setCurrency = (code: string) => { currency = code; };

export function money(n: number, compact = false) {
  return new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', {
    style: 'currency', currency,
    ...(compact ? { notation: 'compact', maximumFractionDigits: 2 } : { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 }),
  }).format(n);
}

/** Date-only strings are read as local days; `new Date("2026-01-05")` would mean UTC midnight. */
export const toDate = (s: string) => new Date(s.length === 10 ? `${s}T00:00:00` : s);
export const shortDate = (s: string) => toDate(s).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
export const longDate = (s: string) => toDate(s).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
export const todayISO = () => new Date().toLocaleDateString('en-CA');
export const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.');

export const CATEGORY_ICON: Record<string, string> = {
  Food: '🍽️', Shopping: '🛍️', Transport: '🚗', Entertainment: '🎬', Bills: '⚡', Healthcare: '💊', Income: '💼', Other: '📦', Uncategorized: '📦',
};
