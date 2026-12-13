"use client";

import { ArrowLeftRight, Download, FileText, Minus, Pencil, Plus, Trash2, Users, Wallet } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Alert, Button, Card, Field, Modal, PageHeader, SelectField, Spinner, TextAreaField, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import {
  financeService, inr,
  type EntryInput, type EntryKind, type FinAccount, type FinCategory, type FinEntry, type FinFilters, type FinList,
  type FinParty, type FinSetup,
} from "@/services/finance";

type Tab = "entries" | "accounts" | "parties" | "categories";

const today = () => new Date().toLocaleDateString("en-CA");
const monthStart = () => { const d = new Date(); d.setDate(1); return d.toLocaleDateString("en-CA"); };

const KIND_TONE: Record<EntryKind, string> = {
  expense: "bg-red-100 text-red-700", income: "bg-emerald-100 text-emerald-700", transfer: "bg-sky-100 text-sky-700",
  bill: "bg-amber-100 text-amber-800", charge: "bg-purple-100 text-purple-700",
};

/** v2.38: the Boss's private Expenses section. */
export function ExpensesPage() {
  const [tab, setTab] = useState<Tab>("entries");
  const [setup, setSetup] = useState<FinSetup | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState<{ kind: EntryKind; party_id?: number } | null>(null);
  const [editing, setEditing] = useState<FinEntry | null>(null);
  const [tick, setTick] = useState(0);

  const loadSetup = useCallback(() => {
    financeService.setup().then(setSetup).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(loadSetup, [loadSetup]);
  const changed = () => { loadSetup(); setTick((t) => t + 1); };

  return (
    <>
      <PageHeader
        title="Expenses"
        subtitle="Private — only you can see this. Money accounts, income and expenses, and ledgers for parties."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setAdding({ kind: "expense" })}><Minus className="mr-1 h-4 w-4" />Expense</Button>
            <Button variant="secondary" onClick={() => setAdding({ kind: "income" })}><Plus className="mr-1 h-4 w-4" />Income</Button>
            <Button variant="secondary" onClick={() => setAdding({ kind: "transfer" })}><ArrowLeftRight className="mr-1 h-4 w-4" />Transfer</Button>
          </div>
        }
      />
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {setup && (
        <div className="mb-4 flex flex-wrap gap-2">
          {setup.accounts.filter((a) => a.is_active).map((a) => (
            <div key={a.id} className="rounded-xl border border-slate-200 bg-white px-4 py-2">
              <div className="text-xs text-slate-500">{a.name}</div>
              <div className={cx("text-lg font-semibold tabular-nums", Number(a.balance) < 0 ? "text-red-600" : "text-slate-900")}>{inr(a.balance)}</div>
            </div>
          ))}
        </div>
      )}
      <div className="mb-4 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
        {([["entries", "Entries"], ["accounts", "Accounts"], ["parties", "Parties / ledgers"], ["categories", "Categories"]] as [Tab, string][]).map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={cx("rounded-md px-3 py-1.5", tab === k ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>{l}</button>
        ))}
      </div>
      {!setup ? <Spinner /> : (
        <>
          {tab === "entries" && <EntriesTab setup={setup} tick={tick} onEdit={setEditing} onChanged={changed} />}
          {tab === "accounts" && <AccountsTab setup={setup} onChanged={changed} />}
          {tab === "parties" && <PartiesTab setup={setup} tick={tick} onChanged={changed} onAdd={(kind, party_id) => setAdding({ kind, party_id })} onEdit={setEditing} />}
          {tab === "categories" && <CategoriesTab setup={setup} onChanged={changed} />}
        </>
      )}
      {setup && (adding || editing) && (
        <EntryModal setup={setup} initial={adding ?? undefined} entry={editing ?? undefined}
          onClose={() => { setAdding(null); setEditing(null); }}
          onSaved={() => { setAdding(null); setEditing(null); changed(); }} />
      )}
    </>
  );
}

// ----------------------------------------------------------------------------- add / edit

function EntryModal({ setup, initial, entry, onClose, onSaved }: {
  setup: FinSetup; initial?: { kind: EntryKind; party_id?: number }; entry?: FinEntry; onClose: () => void; onSaved: () => void;
}) {
  const cash = setup.accounts.find((a) => a.kind === "cash" && a.is_active) ?? setup.accounts.find((a) => a.is_active);
  const [kind, setKind] = useState<EntryKind>(entry?.kind ?? initial?.kind ?? "expense");
  const [date, setDate] = useState(entry?.entry_date ?? today());
  const [amount, setAmount] = useState(entry ? String(Number(entry.amount)) : "");
  const [account, setAccount] = useState(String(entry?.account?.id ?? cash?.id ?? ""));
  const [toAccount, setToAccount] = useState(String(entry?.to_account?.id ?? ""));
  const [category, setCategory] = useState(String(entry?.category?.id ?? ""));
  const [party, setParty] = useState(String(entry?.party?.id ?? initial?.party_id ?? ""));
  const [note, setNote] = useState(entry?.note ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const accounts = setup.accounts.filter((a) => a.is_active || String(a.id) === account || String(a.id) === toAccount);
  const cats = setup.categories.filter((c) => (c.is_active || String(c.id) === category)
    && (c.kind === "both" || c.kind === kind || (kind !== "income" && kind !== "transfer" && c.kind === "expense")));
  const parties = setup.parties.filter((p) => p.is_active || String(p.id) === party);
  const ledgerOnly = kind === "bill" || kind === "charge";

  const save = async () => {
    setBusy(true); setError(null);
    const body: EntryInput = {
      kind, entry_date: date, amount, note, file,
      account_id: ledgerOnly ? null : Number(account) || null,
      to_account_id: kind === "transfer" ? Number(toAccount) || null : null,
      category_id: kind === "transfer" ? null : Number(category) || null,
      party_id: kind === "transfer" ? null : Number(party) || null,
    };
    try {
      if (entry) await financeService.editEntry(entry.id, body); else await financeService.addEntry(body);
      onSaved();
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };

  const ready = Number(amount) > 0 && date && (ledgerOnly ? !!party : !!account) && (kind !== "transfer" || (toAccount && toAccount !== account));
  return (
    <Modal open title={entry ? "Edit entry" : "New entry"} onClose={onClose}
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!ready} onClick={save}>Save</Button>
      </>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <div className="grid grid-cols-3 gap-1 rounded-lg border border-slate-200 p-0.5 text-sm sm:grid-cols-5">
          {(Object.keys(setup.kinds) as EntryKind[]).map((k) => (
            <button key={k} type="button" onClick={() => setKind(k)}
              className={cx("rounded-md px-2 py-1.5 text-xs", kind === k ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}>
              {k === "bill" ? "Bill" : k === "charge" ? "They owe" : setup.kinds[k]}
            </button>
          ))}
        </div>
        <p className="text-xs text-slate-500">
          {kind === "expense" && "Money paid out of an account. Link a party to record it in their ledger as a payment to them."}
          {kind === "income" && "Money received into an account. Link a party to record it in their ledger as money from them."}
          {kind === "transfer" && "Money moved between your accounts (e.g. cash withdrawn from the bank). Not an expense."}
          {kind === "bill" && "A bill from a party — you owe them this. No money moves yet."}
          {kind === "charge" && "A party owes you this (e.g. an advance given). No money moves here."}
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Amount (₹)" name="fe-amount" type="number" min={0} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <Field label="Date" name="fe-date" type="date" max={today()} value={date} onChange={(e) => setDate(e.target.value)} />
          {!ledgerOnly && (
            <SelectField label={kind === "transfer" ? "From account" : kind === "income" ? "Into account" : "Paid from"} name="fe-acc" value={account}
              onChange={setAccount} options={[{ value: "", label: "— Choose —" }, ...accounts.map((a) => ({ value: String(a.id), label: a.name }))]} />
          )}
          {kind === "transfer" && (
            <SelectField label="To account" name="fe-to" value={toAccount} onChange={setToAccount}
              options={[{ value: "", label: "— Choose —" }, ...accounts.filter((a) => String(a.id) !== account).map((a) => ({ value: String(a.id), label: a.name }))]} />
          )}
          {kind !== "transfer" && (
            <SelectField label="Category (optional)" name="fe-cat" value={category} onChange={setCategory}
              options={[{ value: "", label: cats.length ? "— None —" : "— No categories yet —" }, ...cats.map((c) => ({ value: String(c.id), label: c.name }))]} />
          )}
          {kind !== "transfer" && (
            <SelectField label={ledgerOnly ? "Party / person" : "Party / person (optional)"} name="fe-party" value={party} onChange={setParty}
              options={[{ value: "", label: parties.length ? "— None —" : "— No parties yet —" }, ...parties.map((p) => ({ value: String(p.id), label: p.name }))]} />
          )}
        </div>
        <TextAreaField label="Note (optional)" name="fe-note" value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={500} />
        <div>
          <label className="mb-1 block text-sm font-medium text-slate-700">Bill / receipt (optional)</label>
          <input type="file" accept="image/*,application/pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-sm" />
          {entry?.file_name && !file && <p className="mt-1 text-xs text-slate-500">Current: {entry.file_name} (choose a file to replace it)</p>}
        </div>
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- entries

function EntriesTab({ setup, tick, onEdit, onChanged }: { setup: FinSetup; tick: number; onEdit: (e: FinEntry) => void; onChanged: () => void }) {
  const [f, setF] = useState<FinFilters>({ start: monthStart(), end: today() });
  const [data, setData] = useState<FinList | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setData(null);
    financeService.entries(f).then(setData).catch((e) => setError(errorMessage(e)));
  }, [f, tick]);

  const del = async (e: FinEntry) => {
    if (!window.confirm(`Delete this ${e.kind_label.toLowerCase()} of ${inr(e.amount)}?`)) return;
    try { await financeService.deleteEntry(e.id); onChanged(); } catch (x) { setError(errorMessage(x)); }
  };
  const sel = "rounded-lg border border-slate-300 px-2 py-1.5 text-sm";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs text-slate-600">From<input type="date" value={f.start ?? ""} onChange={(e) => setF({ ...f, start: e.target.value })} className={cx(sel, "ml-1")} /></label>
        <label className="text-xs text-slate-600">To<input type="date" value={f.end ?? ""} onChange={(e) => setF({ ...f, end: e.target.value })} className={cx(sel, "ml-1")} /></label>
        <select value={f.kind ?? ""} onChange={(e) => setF({ ...f, kind: e.target.value || undefined })} className={sel}>
          <option value="">All types</option>{(Object.keys(setup.kinds) as EntryKind[]).map((k) => <option key={k} value={k}>{setup.kinds[k]}</option>)}
        </select>
        <select value={f.account_id ?? ""} onChange={(e) => setF({ ...f, account_id: e.target.value ? Number(e.target.value) : null })} className={sel}>
          <option value="">All accounts</option>{setup.accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
        <select value={f.category_id ?? ""} onChange={(e) => setF({ ...f, category_id: e.target.value ? Number(e.target.value) : null })} className={sel}>
          <option value="">All categories</option>{setup.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <select value={f.party_id ?? ""} onChange={(e) => setF({ ...f, party_id: e.target.value ? Number(e.target.value) : null })} className={sel}>
          <option value="">All parties</option>{setup.parties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <input value={f.q ?? ""} onChange={(e) => setF({ ...f, q: e.target.value })} placeholder="Search note" className={sel} />
        <a href={financeService.csvUrl(f)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
          <Download className="h-4 w-4" aria-hidden />Excel (CSV)
        </a>
      </div>
      {error && <Alert>{error}</Alert>}
      {!data ? <Spinner /> : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Expenses" value={inr(data.totals.expense)} tone="text-red-600" />
            <Stat label="Income" value={inr(data.totals.income)} tone="text-emerald-700" />
            <Stat label="Net (income − expenses)" value={inr(data.net)} tone={Number(data.net) < 0 ? "text-red-600" : "text-slate-900"} />
            <Stat label="Transfers" value={inr(data.totals.transfer)} tone="text-sky-700" />
          </div>
          {data.by_category.length > 0 && (
            <Card className="p-4">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">By category</h3>
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Category</th><th className="text-right">Expenses</th><th className="text-right">Income</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {data.by_category.map((c) => (
                    <tr key={c.name}><td className="py-1.5">{c.name}</td><td className="text-right tabular-nums">{Number(c.expense) ? inr(c.expense) : "—"}</td><td className="text-right tabular-nums">{Number(c.income) ? inr(c.income) : "—"}</td></tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
          <Card className="overflow-x-auto p-0">
            {data.entries.length === 0 ? <p className="p-8 text-center text-sm text-slate-500">No entries in this period.</p> : (
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500">
                  <tr><th className="px-3 py-2">Date</th><th>Type</th><th>Account</th><th>Category</th><th>Party</th><th>Note</th><th className="pr-3 text-right">Amount</th><th /></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.entries.map((e) => (
                    <tr key={e.id} className="align-top">
                      <td className="whitespace-nowrap px-3 py-2">{formatDate(e.entry_date)}</td>
                      <td><span className={cx("rounded px-1.5 py-0.5 text-[11px] font-semibold", KIND_TONE[e.kind])}>{e.kind_label}</span></td>
                      <td className="whitespace-nowrap">{e.account?.name ?? "—"}{e.to_account && <> → {e.to_account.name}</>}</td>
                      <td>{e.category?.name ?? "—"}</td>
                      <td>{e.party?.name ?? "—"}</td>
                      <td className="max-w-[240px] text-slate-600">
                        {e.note}
                        {e.file_url && <a href={e.file_url} target="_blank" rel="noreferrer" className="ml-1 inline-flex items-center gap-0.5 text-xs text-navy-700 hover:underline"><FileText className="h-3 w-3" />bill</a>}
                      </td>
                      <td className={cx("whitespace-nowrap pr-3 text-right font-medium tabular-nums", e.kind === "expense" ? "text-red-600" : e.kind === "income" ? "text-emerald-700" : "")}>
                        {e.kind === "expense" ? "−" : e.kind === "income" ? "+" : ""}{inr(e.amount)}
                      </td>
                      <td className="whitespace-nowrap pr-2 text-right">
                        <button onClick={() => onEdit(e)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-3.5 w-3.5" /></button>
                        <button onClick={() => del(e)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-red-600" aria-label="Delete"><Trash2 className="h-3.5 w-3.5" /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {data.truncated && <p className="p-3 text-xs text-amber-700">Showing the latest 2,000 entries — narrow the dates to see older ones.</p>}
          </Card>
        </>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <Card className="p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={cx("text-lg font-semibold tabular-nums", tone)}>{value}</div>
    </Card>
  );
}

// ----------------------------------------------------------------------------- accounts

function AccountsTab({ setup, onChanged }: { setup: FinSetup; onChanged: () => void }) {
  const [edit, setEdit] = useState<FinAccount | "new" | null>(null);
  return (
    <>
      <div className="mb-3 flex justify-end"><Button onClick={() => setEdit("new")}><Plus className="mr-1 h-4 w-4" />Add account</Button></div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {setup.accounts.map((a) => (
          <Card key={a.id} className={cx("p-4", !a.is_active && "opacity-50")}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="flex items-center gap-2 font-semibold text-slate-900"><Wallet className="h-4 w-4 text-slate-400" />{a.name}</div>
                <div className="text-xs text-slate-500">{a.kind_label}{!a.is_active && " · hidden"}{a.note ? ` · ${a.note}` : ""}</div>
              </div>
              <button onClick={() => setEdit(a)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-4 w-4" /></button>
            </div>
            <div className={cx("mt-2 text-2xl font-semibold tabular-nums", Number(a.balance) < 0 ? "text-red-600" : "text-slate-900")}>{inr(a.balance)}</div>
            <div className="text-xs text-slate-500">Opening balance {inr(a.opening_balance)}</div>
          </Card>
        ))}
      </div>
      {edit && <AccountModal a={edit === "new" ? null : edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); onChanged(); }} />}
    </>
  );
}

function AccountModal({ a, onClose, onSaved }: { a: FinAccount | null; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(a?.name ?? "");
  const [kind, setKind] = useState<string>(a?.kind ?? "bank");
  const [opening, setOpening] = useState(a ? String(Number(a.opening_balance)) : "0");
  const [note, setNote] = useState(a?.note ?? "");
  const [active, setActive] = useState(a?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true); setError(null);
    try { await financeService.saveAccount(a?.id ?? null, { name, kind, opening_balance: opening || "0", note: note || null, is_active: active }); onSaved(); }
    catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title={a ? "Edit account" : "New account"} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={name.trim().length < 2} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <Field label="Name" name="fa-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="e.g. HDFC Current" />
        <SelectField label="Type" name="fa-kind" value={kind} onChange={setKind} options={[{ value: "bank", label: "Bank" }, { value: "cash", label: "Cash" }, { value: "other", label: "Other (wallet, card…)" }]} />
        <Field label="Opening balance (₹)" name="fa-open" type="number" step="0.01" value={opening} onChange={(e) => setOpening(e.target.value)}
          hint="What the account had when you started recording here." />
        <Field label="Note (optional)" name="fa-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
        {a && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!active} onChange={(e) => setActive(!e.target.checked)} />Hide this account (old entries stay)</label>}
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- parties / ledgers

function PartiesTab({ setup, tick, onChanged, onAdd, onEdit }: {
  setup: FinSetup; tick: number; onChanged: () => void; onAdd: (k: EntryKind, partyId: number) => void; onEdit: (e: FinEntry) => void;
}) {
  const [edit, setEdit] = useState<FinParty | "new" | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const shown = useMemo(() => setup.parties.filter((p) => !q.trim() || p.name.toLowerCase().includes(q.trim().toLowerCase())), [setup.parties, q]);
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search parties" className="w-full max-w-xs rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        <Button onClick={() => setEdit("new")}><Plus className="mr-1 h-4 w-4" />Add party / person</Button>
      </div>
      {shown.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
          No parties yet. Add one only when you want a ledger for them (a landlord, a supplier, a staff advance…).
        </div>
      ) : (
        <Card className="divide-y divide-slate-100 p-0">
          {shown.map((p) => {
            const b = Number(p.balance);
            return (
              <div key={p.id} className={cx("flex flex-wrap items-center gap-3 px-4 py-2.5", !p.is_active && "opacity-50")}>
                <Users className="h-4 w-4 text-slate-400" />
                <button onClick={() => setOpen(p.id)} className="min-w-0 flex-1 text-left">
                  <div className="font-medium text-slate-900 hover:underline">{p.name}</div>
                  <div className="text-xs text-slate-500">{[p.phone, p.note].filter(Boolean).join(" · ")}</div>
                </button>
                <div className={cx("text-right text-sm font-semibold tabular-nums", b > 0 ? "text-red-600" : b < 0 ? "text-emerald-700" : "text-slate-400")}>
                  {b > 0 ? `You owe ${inr(b)}` : b < 0 ? `They owe you ${inr(-b)}` : "Settled"}
                </div>
                <button onClick={() => setEdit(p)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-4 w-4" /></button>
              </div>
            );
          })}
        </Card>
      )}
      {edit && <PartyModal p={edit === "new" ? null : edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); onChanged(); }} />}
      {open && <LedgerModal partyId={open} tick={tick} onClose={() => setOpen(null)} onAdd={(k) => onAdd(k, open)} onEdit={onEdit} />}
    </>
  );
}

function PartyModal({ p, onClose, onSaved }: { p: FinParty | null; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(p?.name ?? "");
  const [phone, setPhone] = useState(p?.phone ?? "");
  const [note, setNote] = useState(p?.note ?? "");
  const [opening, setOpening] = useState(p ? String(Number(p.opening_balance)) : "0");
  const [active, setActive] = useState(p?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true); setError(null);
    try { await financeService.saveParty(p?.id ?? null, { name, phone: phone || null, note: note || null, opening_balance: opening || "0", is_active: active }); onSaved(); }
    catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title={p ? "Edit party / person" : "New party / person"} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={name.trim().length < 2} onClick={save}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <Field label="Name" name="fp-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
        <Field label="Phone (optional)" name="fp-phone" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={20} />
        <Field label="Note (optional)" name="fp-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
        <Field label="Opening balance (₹)" name="fp-open" type="number" step="0.01" value={opening} onChange={(e) => setOpening(e.target.value)}
          hint="Plus = you owe them. Minus = they owe you." />
        {p && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!active} onChange={(e) => setActive(!e.target.checked)} />Hide this party (old entries stay)</label>}
      </div>
    </Modal>
  );
}

function LedgerModal({ partyId, tick, onClose, onAdd, onEdit }: {
  partyId: number; tick: number; onClose: () => void; onAdd: (k: EntryKind) => void; onEdit: (e: FinEntry) => void;
}) {
  const [data, setData] = useState<{ party: FinParty; entries: FinEntry[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { financeService.ledger(partyId).then(setData).catch((e) => setError(errorMessage(e))); }, [partyId, tick]);
  const b = Number(data?.party.balance ?? 0);
  return (
    <Modal open size="lg" title={data ? `${data.party.name} — ledger` : "Ledger"} onClose={onClose}
      footer={<div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={() => onAdd("bill")}>Bill (you owe them)</Button>
        <Button variant="secondary" onClick={() => onAdd("charge")}>They owe you</Button>
        <Button variant="secondary" onClick={() => onAdd("income")}>Received from them</Button>
        <Button onClick={() => onAdd("expense")}>Paid to them</Button>
      </div>}>
      {error && <Alert>{error}</Alert>}
      {!data ? <Spinner /> : (
        <div className="space-y-3">
          <div className={cx("rounded-lg px-3 py-2 text-sm font-semibold", b > 0 ? "bg-red-50 text-red-700" : b < 0 ? "bg-emerald-50 text-emerald-700" : "bg-slate-50 text-slate-600")}>
            {b > 0 ? `You owe ${inr(b)}` : b < 0 ? `They owe you ${inr(-b)}` : "Settled — nothing owed either way"}
            <span className="ml-2 font-normal text-slate-500">(opening {inr(data.party.opening_balance)})</span>
          </div>
          {data.entries.length === 0 ? <p className="py-6 text-center text-sm text-slate-500">No entries yet.</p> : (
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate-500"><tr><th className="py-1">Date</th><th>What</th><th>Note</th><th className="text-right">Change</th><th className="text-right">Balance</th><th /></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.entries.map((e) => (
                  <tr key={e.id} className="align-top">
                    <td className="whitespace-nowrap py-1.5">{formatDate(e.entry_date)}</td>
                    <td>{e.kind === "expense" ? "Paid to them" : e.kind === "income" ? "Received from them" : e.kind_label}{e.account && <span className="text-xs text-slate-500"> · {e.account.name}</span>}</td>
                    <td className="text-slate-600">{e.note}</td>
                    <td className={cx("text-right tabular-nums", Number(e.change) > 0 ? "text-red-600" : "text-emerald-700")}>{Number(e.change) > 0 ? "+" : "−"}{inr(Math.abs(Number(e.change)))}</td>
                    <td className="text-right tabular-nums">{inr(e.balance)}</td>
                    <td className="text-right"><button onClick={() => onEdit(e)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-3.5 w-3.5" /></button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="text-xs text-slate-500">Balance: plus = you owe them, minus = they owe you.</p>
        </div>
      )}
    </Modal>
  );
}

// ----------------------------------------------------------------------------- categories

function CategoriesTab({ setup, onChanged }: { setup: FinSetup; onChanged: () => void }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState("expense");
  const [edit, setEdit] = useState<{ id: number; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); onChanged(); return true; } catch (e) { setError(errorMessage(e)); return false; }
  };
  const label = (k: FinCategory["kind"]) => (k === "both" ? "Expense & income" : k === "income" ? "Income" : "Expense");
  return (
    <Card className="max-w-2xl p-4">
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <form className="mb-3 flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => financeService.saveCategory(null, { name, kind }))) setName(""); }}>
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="New category, e.g. Rent" className="min-w-[180px] flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        <select value={kind} onChange={(e) => setKind(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-2 text-sm">
          <option value="expense">Expense</option><option value="income">Income</option><option value="both">Both</option>
        </select>
        <Button type="submit" disabled={name.trim().length < 2}><Plus className="mr-1 h-4 w-4" />Add</Button>
      </form>
      {setup.categories.length === 0 ? <p className="py-4 text-center text-sm text-slate-500">No categories yet.</p> : (
        <ul className="divide-y divide-slate-100">
          {setup.categories.map((c) => (
            <li key={c.id} className={cx("flex items-center gap-2 py-2 text-sm", !c.is_active && "opacity-50")}>
              {edit?.id === c.id ? (
                <form className="flex flex-1 gap-2" onSubmit={async (e) => { e.preventDefault(); if (await run(() => financeService.saveCategory(c.id, { name: edit.name }))) setEdit(null); }}>
                  <input autoFocus value={edit.name} onChange={(e) => setEdit({ id: c.id, name: e.target.value })} maxLength={80} className="flex-1 rounded border border-slate-300 px-2 py-1" />
                  <Button type="submit">Save</Button>
                </form>
              ) : (
                <>
                  <span className="flex-1">{c.name}</span>
                  <span className="text-xs text-slate-500">{label(c.kind)}</span>
                  <button onClick={() => setEdit({ id: c.id, name: c.name })} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Rename"><Pencil className="h-3.5 w-3.5" /></button>
                  <button onClick={() => run(() => financeService.saveCategory(c.id, { is_active: !c.is_active }))} className="text-xs text-navy-700 hover:underline">{c.is_active ? "Hide" : "Show"}</button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
