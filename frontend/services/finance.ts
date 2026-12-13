import { api, apiUpload } from "@/lib/api";

/** v2.38: the Boss's private Expenses section. */
export type EntryKind = "expense" | "income" | "transfer" | "bill" | "charge";
type Money = string | number;

export interface FinAccount { id: number; name: string; kind: "cash" | "bank" | "other"; kind_label: string; opening_balance: Money; note: string | null; is_active: boolean; balance: Money }
export interface FinCategory { id: number; name: string; kind: "expense" | "income" | "both"; is_active: boolean }
export interface FinParty { id: number; name: string; phone: string | null; note: string | null; opening_balance: Money; is_active: boolean; balance: Money }
interface Ref { id: number; name: string }

export interface FinEntry {
  id: number; kind: EntryKind; kind_label: string; entry_date: string; amount: Money;
  account: Ref | null; to_account: Ref | null; category: Ref | null; party: Ref | null;
  note: string | null; file_name: string | null; file_type: string | null; file_url: string | null;
  change?: Money; balance?: Money;
}

export interface FinSetup { accounts: FinAccount[]; categories: FinCategory[]; parties: FinParty[]; kinds: Record<EntryKind, string> }

export interface FinList {
  entries: FinEntry[]; totals: Record<EntryKind, Money>; net: Money;
  by_category: { name: string; expense: Money; income: Money }[];
  by_account: { name: string; expense: Money; income: Money }[];
  truncated: boolean;
}

export interface FinFilters { start?: string; end?: string; kind?: string; account_id?: number | null; category_id?: number | null; party_id?: number | null; q?: string }

function qs(p: object) {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const t = s.toString();
  return t ? `?${t}` : "";
}

export interface EntryInput {
  kind: EntryKind; entry_date: string; amount: string; account_id?: number | null; to_account_id?: number | null;
  category_id?: number | null; party_id?: number | null; note?: string; file?: File | null;
}

function entryForm(e: EntryInput): FormData {
  const f = new FormData();
  f.append("kind", e.kind);
  f.append("entry_date", e.entry_date);
  f.append("amount", e.amount);
  for (const k of ["account_id", "to_account_id", "category_id", "party_id"] as const) {
    const v = e[k];
    if (v) f.append(k, String(v));
  }
  if (e.note) f.append("note", e.note);
  if (e.file) f.append("file", e.file);
  return f;
}

export const financeService = {
  setup: () => api<FinSetup>("/expenses/setup"),
  entries: (f: FinFilters) => api<FinList>(`/expenses/entries${qs(f)}`),
  csvUrl: (f: FinFilters) => `/api/expenses/entries.csv${qs(f)}`,
  addEntry: (e: EntryInput) => apiUpload<FinEntry>("/expenses/entries", entryForm(e)),
  editEntry: (id: number, e: EntryInput) => apiUpload<FinEntry>(`/expenses/entries/${id}`, entryForm(e)),
  deleteEntry: (id: number) => api(`/expenses/entries/${id}`, { method: "DELETE" }),
  saveAccount: (id: number | null, body: Partial<{ name: string; kind: string; opening_balance: string; note: string | null; is_active: boolean }>) =>
    id ? api<FinAccount>(`/expenses/accounts/${id}`, { method: "PATCH", body }) : api<FinAccount>("/expenses/accounts", { method: "POST", body }),
  saveCategory: (id: number | null, body: Partial<{ name: string; kind: string; is_active: boolean }>) =>
    id ? api<FinCategory>(`/expenses/categories/${id}`, { method: "PATCH", body }) : api<FinCategory>("/expenses/categories", { method: "POST", body }),
  saveParty: (id: number | null, body: Partial<{ name: string; phone: string | null; note: string | null; opening_balance: string; is_active: boolean }>) =>
    id ? api<FinParty>(`/expenses/parties/${id}`, { method: "PATCH", body }) : api<FinParty>("/expenses/parties", { method: "POST", body }),
  ledger: (id: number) => api<{ party: FinParty; entries: FinEntry[] }>(`/expenses/parties/${id}/ledger`),
};

export function inr(v: Money | null | undefined): string {
  const n = Number(v ?? 0);
  return `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}
