"use client";

import { Bell, Download, FileText, Paperclip, Pencil, Plus, Trash2, Wallet } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { EntryModal } from "@/components/ads/EntryModal";
import { Alert, Button, Card, Field, Modal, Spinner, TextAreaField, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import type { AdEntry, EntryKind } from "@/services/adAccounts";
import { inr, marketingService, type MkFunds } from "@/services/marketing";

/** v2.44: the client's ad funds (merged Ad Accounts). Payments add; campaign spend and our fee come off. */
export function FundsPanel({ clientId, onChanged }: { clientId: number; onChanged?: () => void }) {
  const [data, setData] = useState<MkFunds | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState<EntryKind | null>(null);
  const [editing, setEditing] = useState<AdEntry | null>(null);
  const [deleting, setDeleting] = useState<AdEntry | null>(null);
  const [settings, setSettings] = useState(false);

  const load = useCallback(() => {
    marketingService.funds(clientId).then((d) => { setData(d); setError(null); }).catch((e) => setError(errorMessage(e)));
  }, [clientId]);
  useEffect(load, [load]);
  const changed = () => { load(); onChanged?.(); };

  if (!data) return error ? <Alert>{error}</Alert> : <Spinner />;
  const bal = Number(data.client.balance);
  // v2.102: the big figure is what the client still owes for ads actually spent (spend − payments − opening);
  // our fee is billed separately, so it isn't in it
  const owe = Number(data.client.to_collect ?? -bal);
  const opts = { kinds: { spend: "Ad spend", payment: "Payment received", fee: "Our fee" }, platforms: data.options.platforms, modes: data.options.modes, people: [] };
  const client = { id: data.client.id, name: data.client.name, default_fee: data.settings.default_fee };
  const save = (form: FormData, entry?: AdEntry) => entry ? marketingService.fundsEdit(clientId, entry.id, form) : marketingService.fundsAdd(clientId, form);

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      <Card className={cx("p-4", owe > 0 ? "border-red-200 bg-red-50/60" : "")}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-slate-500"><Wallet className="h-3.5 w-3.5" />{owe > 0 ? "To collect from client" : owe < 0 ? "Advance with us" : "Ad funds"}</div>
            <div className={cx("text-3xl font-bold tabular-nums", owe > 0 ? "text-red-600" : owe < 0 ? "text-emerald-700" : "text-slate-800")}>
              {owe === 0 ? "Settled" : inr(Math.abs(owe))}
            </div>
            <div className="text-sm text-slate-600">
              {owe > 0 ? "Ads spent more than the client has paid" : owe < 0 ? "Client has paid more than the ads spent so far" : "Payments match the ad spend"}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              Ad spend {inr(data.client.total_spend)} − Received {inr(data.client.total_paid)}
              {Number(data.settings.opening_balance) !== 0 && <> − Opening {inr(data.settings.opening_balance)}</>}
              {Number(data.client.total_fee) > 0 && <> · Our fee {inr(data.client.total_fee)} (billed separately)</>}
            </div>
            {/* v2.44.1: the opening balance is always shown, with a direct Change button for the Boss */}
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
              <span className="text-slate-600">Opening balance: <b className={cx("tabular-nums", Number(data.settings.opening_balance) < 0 ? "text-red-600" : "text-slate-800")}>
                {Number(data.settings.opening_balance) < 0 ? "− " : ""}{inr(Math.abs(Number(data.settings.opening_balance)))}</b></span>
              {data.is_boss ? (
                <button onClick={() => setSettings(true)} className="inline-flex items-center gap-0.5 rounded border border-slate-300 bg-white px-1.5 py-0.5 font-medium text-navy-700 hover:bg-slate-50">
                  <Pencil className="h-3 w-3" />Change
                </button>
              ) : <span className="text-slate-400">(only the Boss can change it)</span>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setAdding("payment")}><Plus className="mr-1 h-4 w-4" />Payment received</Button>
            <Button variant="secondary" onClick={() => setAdding("fee")}><Plus className="mr-1 h-4 w-4" />Our fee</Button>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-slate-200/70 pt-2 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1"><Bell className="h-3.5 w-3.5" />Warn below {inr(data.settings.alert_below)}</span>
          {data.settings.default_fee && <span>Usual fee {inr(data.settings.default_fee)}</span>}
          <button onClick={() => setSettings(true)} className="font-medium text-navy-700 hover:underline">Change</button>
          <span className="flex-1" />
          <a href={marketingService.fundsPdfUrl(clientId)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:underline"><FileText className="h-3.5 w-3.5" />Statement</a>
          <a href={marketingService.fundsPdfUrl(clientId, true)} className="inline-flex items-center gap-1 hover:underline"><Download className="h-3.5 w-3.5" />PDF</a>
        </div>
      </Card>

      <Card className="p-0">
        <div className="border-b border-slate-100 px-4 py-2.5 text-sm font-semibold text-slate-900">Passbook</div>
        {data.entries.length === 0 && Number(data.settings.opening_balance) === 0 ? <p className="p-6 text-center text-sm text-slate-500">No entries yet. Record the client's payment; campaign spend comes off automatically.</p> : (
          <>
          {data.entries.length === 0 && <p className="px-4 pt-3 text-xs text-slate-500">No entries yet — the balance is only the opening balance.</p>}
          <ul className="divide-y divide-slate-100">
            {data.entries.map((e) => {
              const plus = e.kind === "payment";
              const rb = Number(e.running_balance ?? 0);
              return (
                <li key={e.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
                  <span className="w-16 shrink-0 text-xs text-slate-500">{formatDate(e.entry_date)}</span>
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-slate-800">
                      {e.kind === "spend" ? `Ad spend — ${e.platform_label ?? ""}` : e.kind === "payment" ? "Payment received" : (e.description || "Our fee")}
                      {e.from_campaign && <span className="ml-1.5 rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-semibold text-sky-800">from campaign</span>}
                    </div>
                    <div className="text-xs text-slate-500">
                      {[e.campaign, e.mode_label, e.reference, e.note && !e.from_campaign ? e.note : null, e.added_by].filter(Boolean).join(" · ")}
                      {e.file_url && <a href={e.file_url} target="_blank" rel="noreferrer" className="ml-1 inline-flex items-center gap-0.5 text-navy-700 hover:underline"><Paperclip className="h-3 w-3" />proof</a>}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className={cx("font-semibold tabular-nums", plus ? "text-emerald-700" : "text-slate-800")}>{plus ? "+" : "−"} {inr(e.amount)}</div>
                    <div className={cx("text-[11px] tabular-nums", rb < 0 ? "text-red-600" : "text-slate-500")}>Bal {rb < 0 ? "− " : ""}{inr(Math.abs(rb))}</div>
                  </div>
                  {e.can_edit ? (
                    <div className="flex gap-0.5">
                      <button onClick={() => setEditing(e)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Edit"><Pencil className="h-3.5 w-3.5" /></button>
                      <button onClick={() => setDeleting(e)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-red-600" aria-label="Delete"><Trash2 className="h-3.5 w-3.5" /></button>
                    </div>
                  ) : <span className="w-[52px]" title="Change it on the campaign" />}
                </li>
              );
            })}
            {Number(data.settings.opening_balance) !== 0 && (
              <li className="flex items-center gap-3 bg-slate-50 px-4 py-2.5 text-sm">
                <span className="w-16 shrink-0 text-xs text-slate-500">Start</span>
                <span className="flex-1 font-medium text-slate-700">Opening balance</span>
                <span className={cx("font-semibold tabular-nums", Number(data.settings.opening_balance) < 0 ? "text-red-600" : "text-slate-800")}>
                  {Number(data.settings.opening_balance) < 0 ? "− " : ""}{inr(Math.abs(Number(data.settings.opening_balance)))}
                </span>
                {data.is_boss ? <button onClick={() => setSettings(true)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Change opening balance"><Pencil className="h-3.5 w-3.5" /></button>
                  : <span className="w-[22px]" />}
              </li>
            )}
          </ul>
          </>
        )}
      </Card>

      {adding && <EntryModal opts={opts} client={client} kind={adding} kinds={["payment", "fee"]} save={save}
        onClose={() => setAdding(null)} onSaved={() => { setAdding(null); changed(); }} />}
      {editing && <EntryModal opts={opts} client={client} entry={editing} kinds={["payment", "fee"]} save={save}
        onClose={() => setEditing(null)} onSaved={() => { setEditing(null); changed(); }} />}
      {deleting && <DeleteEntry clientId={clientId} entry={deleting} onClose={() => setDeleting(null)} onDone={() => { setDeleting(null); changed(); }} />}
      {settings && <FundsSettings clientId={clientId} data={data} onClose={() => setSettings(false)} onSaved={() => { setSettings(false); changed(); }} />}
    </div>
  );
}

function DeleteEntry({ clientId, entry, onClose, onDone }: { clientId: number; entry: AdEntry; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    setBusy(true); setError(null);
    try { await marketingService.fundsDelete(clientId, entry.id, reason.trim()); onDone(); } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title={`Delete ${entry.kind_label.toLowerCase()} of ${inr(entry.amount)}?`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant="danger" loading={busy} disabled={reason.trim().length < 3} onClick={() => void go()}>Delete</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <TextAreaField label="Why? *" name="fd-reason" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
        <p className="text-xs text-slate-500">The entry stays in the history.</p>
      </div>
    </Modal>
  );
}

function FundsSettings({ clientId, data, onClose, onSaved }: { clientId: number; data: MkFunds; onClose: () => void; onSaved: () => void }) {
  const [alertBelow, setAlertBelow] = useState(String(Number(data.settings.alert_below)));
  const [fee, setFee] = useState(data.settings.default_fee ? String(Number(data.settings.default_fee)) : "");
  const [opening, setOpening] = useState(String(Number(data.settings.opening_balance)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    setBusy(true); setError(null);
    try {
      await marketingService.fundsSettings(clientId, { alert_below: alertBelow || "0", default_fee: fee || null, ...(data.is_boss ? { opening_balance: opening || "0" } : {}) });
      onSaved();
    } catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title="Funds settings" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={() => void go()}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <Field label="Warn when the balance goes below (₹)" name="fs-alert" type="number" step="0.01" value={alertBelow} onChange={(e) => setAlertBelow(e.target.value)}
          hint="The Boss and the Ads person get a notification. 0 = warn only when it goes into minus." />
        <Field label="Opening balance (₹)" name="fs-open" type="number" step="0.01" value={opening} disabled={!data.is_boss}
          onChange={(e) => setOpening(e.target.value)}
          hint={data.is_boss ? "Set 0 if the client had nothing with us at the start. Plus = client's money with us; minus = they owed us."
            : "Only the Boss can change the opening balance."} />
        <Field label="Usual monthly fee (₹, optional)" name="fs-fee" type="number" min={0} step="0.01" value={fee} onChange={(e) => setFee(e.target.value)} />
      </div>
    </Modal>
  );
}
