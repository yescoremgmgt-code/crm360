"use client";

import { useState } from "react";

import { Alert, Button, Field, Modal, SelectField, TextAreaField, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { adsService, type AdClient, type AdEntry, type AdOptions, type EntryKind } from "@/services/adAccounts";

const todayIso = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const monthName = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "numeric" });

/** v2.18: add or edit one passbook entry — ad spend, payment received or our fee. */
export function EntryModal({ opts, client, entry, kind: startKind, onClose, onSaved, save: saveFn, kinds }: {
  opts: AdOptions; client: Pick<AdClient, "id" | "name" | "default_fee">; entry?: AdEntry; kind?: EntryKind; onClose: () => void; onSaved: () => void;
  /** v2.44: Marketing funds save through their own API and offer only payment / fee for new entries */
  save?: (form: FormData, entry?: AdEntry) => Promise<unknown>; kinds?: EntryKind[];
}) {
  const [kind, setKind] = useState<EntryKind>(entry?.kind ?? startKind ?? "spend");
  const [f, setF] = useState({
    entry_date: entry?.entry_date ?? todayIso(), period_to: entry?.period_to ?? "",
    platform: entry?.platform ?? "meta", campaign: entry?.campaign ?? "",
    amount: entry ? String(Number(entry.amount)) : (startKind === "fee" && client.default_fee ? String(Number(client.default_fee)) : ""),
    mode: entry?.mode ?? "upi", reference: entry?.reference ?? "", description: entry?.description ?? "", note: entry?.note ?? "",
  });
  const [file, setFile] = useState<File | null>(null);
  const [removeFile, setRemoveFile] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (v: string) => setF((p) => ({ ...p, [k]: v }));

  function pickKind(k: EntryKind) {
    setKind(k);
    if (!entry && k === "fee" && !f.amount && client.default_fee) set("amount")(String(Number(client.default_fee)));
  }

  async function save() {
    setError(null);
    if (!f.amount || Number(f.amount) <= 0) { setError("Enter the amount."); return; }
    const form = new FormData();
    form.append("kind", kind);
    form.append("entry_date", f.entry_date);
    form.append("amount", f.amount);
    form.append("note", f.note);
    if (kind === "spend") {
      form.append("platform", f.platform);
      form.append("campaign", f.campaign);
      form.append("period_to", f.period_to);
    } else if (kind === "payment") {
      form.append("mode", f.mode);
      form.append("reference", f.reference);
    } else {
      form.append("description", f.description || `Management fee — ${monthName(f.entry_date)}`);
    }
    if (file) form.append("file", file);
    if (removeFile) form.append("remove_file", "true");
    setBusy(true);
    try {
      if (saveFn) await saveFn(form, entry);
      else if (entry) await adsService.editEntry(entry.id, form);
      else await adsService.addEntry(client.id, form);
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const tabs: [EntryKind, string][] = ([["spend", "Ad spend"], ["payment", "Payment received"], ["fee", "Our fee"]] as [EntryKind, string][])
    .filter(([k]) => !kinds || kinds.includes(k) || entry?.kind === k);

  return (
    <Modal open title={entry ? "Edit entry" : `Add entry — ${client.name}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={() => void save()}>Save</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <div className="flex gap-1 rounded-lg bg-slate-100 p-1">
          {tabs.map(([k, label]) => (
            <button key={k} type="button" onClick={() => pickKind(k)}
              className={cx("flex-1 rounded-md px-2 py-1.5 text-sm", kind === k ? "bg-white font-medium text-slate-900 shadow-xs" : "text-slate-600")}>
              {label}
            </button>
          ))}
        </div>

        {kind === "spend" && (
          <>
            <SelectField label="Platform" name="platform" value={f.platform} onChange={set("platform")}
              options={Object.entries(opts.platforms).map(([value, label]) => ({ value, label }))} />
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Date (or from)" name="entry_date" type="date" voice={false} max={todayIso()} value={f.entry_date} onChange={(e) => set("entry_date")(e.target.value)} />
              <Field label="To (optional, for a period)" name="period_to" type="date" voice={false} min={f.entry_date} max={todayIso()} value={f.period_to} onChange={(e) => set("period_to")(e.target.value)} />
            </div>
            <Field label="Campaign (optional)" name="campaign" value={f.campaign} onChange={(e) => set("campaign")(e.target.value)} placeholder="e.g. Implant leads – Mohali" />
          </>
        )}
        {kind === "payment" && (
          <>
            <Field label="Date received" name="entry_date" type="date" voice={false} max={todayIso()} value={f.entry_date} onChange={(e) => set("entry_date")(e.target.value)} />
            <div className="grid gap-3 sm:grid-cols-2">
              <SelectField label="Paid by" name="mode" value={f.mode} onChange={set("mode")}
                options={Object.entries(opts.modes).map(([value, label]) => ({ value, label }))} />
              <Field label="Reference / UTR (optional)" name="reference" voice={false} value={f.reference} onChange={(e) => set("reference")(e.target.value)} />
            </div>
          </>
        )}
        {kind === "fee" && (
          <>
            <Field label="Date" name="entry_date" type="date" voice={false} max={todayIso()} value={f.entry_date} onChange={(e) => set("entry_date")(e.target.value)} />
            <Field label="Fee for" name="description" value={f.description} onChange={(e) => set("description")(e.target.value)}
              placeholder={`Management fee — ${monthName(f.entry_date)}`} />
          </>
        )}

        <Field label="Amount (₹)" name="amount" type="number" min={0} step="0.01" voice={false} value={f.amount}
          onChange={(e) => set("amount")(e.target.value)}
          hint={kind === "fee" && client.default_fee ? `Usual monthly fee: ₹${Number(client.default_fee).toLocaleString("en-IN")}` : undefined} />
        <TextAreaField label="Note (optional)" name="note" rows={2} value={f.note} onChange={(e) => set("note")(e.target.value)} />

        <div>
          <p className="mb-1.5 text-sm font-medium text-slate-700">
            {kind === "spend" ? "Billing screenshot (optional)" : kind === "payment" ? "Payment screenshot (optional)" : "Attachment (optional)"}
          </p>
          {entry?.file_name && !removeFile && !file && (
            <p className="mb-1 text-xs text-slate-600">
              Attached: <a href={entry.file_url ?? "#"} target="_blank" rel="noreferrer" className="text-navy-700 underline">{entry.file_name}</a>
              <button type="button" className="ml-2 text-red-600 underline" onClick={() => setRemoveFile(true)}>Remove</button>
            </p>
          )}
          <input type="file" accept="image/png,image/jpeg,image/webp,application/pdf"
            onChange={(e) => { setFile(e.target.files?.[0] ?? null); setRemoveFile(false); }} className="text-sm" />
          <p className="mt-1 text-xs text-slate-500">Photo (JPG/PNG) or PDF.</p>
        </div>
      </div>
    </Modal>
  );
}
