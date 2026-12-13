"use client";

import { useEffect, useState } from "react";

import { Alert, Button, Card, Field } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { ratesService, type RateCard } from "@/services/rates";

/** v2.15: the Boss's rate card for file covers. Empty = not set (the calculator then asks for it). */
export function RateCardSettings({ canEdit }: { canEdit: boolean }) {
  const [card, setCard] = useState<RateCard | null>(null);
  const [v, setV] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  function fill(c: RateCard) {
    setCard(c);
    setV(Object.fromEntries(c.fields.map((f) => [f.key, f.value == null ? "" : String(Number(f.value))])));
  }
  useEffect(() => {
    ratesService.card().then(fill).catch((e) => setError(errorMessage(e)));
  }, []);

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      fill(await ratesService.saveCard(Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x.trim() || null]))));
      setSaved(true);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (!card) return error ? <Alert>{error}</Alert> : null;

  return (
    <Card className="p-5">
      <h2 className="text-base font-semibold text-slate-900">Rate card — file covers</h2>
      <p className="mb-4 text-sm text-slate-500">
        Rates before GST. {canEdit ? "Change a rate here and every new calculation uses it. Leave a box empty if it isn't decided yet." : "Only the Boss can change these."}
        {card.updated_at && <> Last changed {formatDateTime(card.updated_at)}.</>}
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        {card.fields.map((f) => (
          <Field key={f.key} label={`${f.label}${f.key === "margin_percent" ? "" : " (₹)"}`} name={`rate-${f.key}`} type="number"
            min={0} step="0.01" voice={false} value={v[f.key] ?? ""} disabled={!canEdit}
            onChange={(e) => setV((p) => ({ ...p, [f.key]: e.target.value }))}
            placeholder={f.value == null ? "Not set yet" : undefined} />
        ))}
      </div>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      {saved && <div className="mt-3"><Alert tone="green">Rate card saved.</Alert></div>}
      {canEdit && <Button className="mt-4" onClick={() => void save()} loading={busy}>Save rate card</Button>}
    </Card>
  );
}
