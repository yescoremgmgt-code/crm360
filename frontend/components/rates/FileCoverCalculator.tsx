"use client";

import { Calculator } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { Alert, Button, cx, Field } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { ratesService, type FileCoverRate, type Fitting, type Lamination, type RateMeta, type Sides } from "@/services/rates";

const inr = (n: string | number | undefined) =>
  n === undefined ? "—" : "₹" + Number(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export interface CalcStart {
  quantity?: string;
  sides?: Sides | null;
  lamination?: Lamination | null;
  fitting?: Fitting | null;
}

/** v2.15: file cover rate calculator — one exact rate per file (before GST). */
export function FileCoverCalculator({ start, onUse, useLabel = "Use this rate" }: {
  start?: CalcStart;
  /** When given, shows a button that hands the result back (e.g. into a sales order product). */
  onUse?: (r: FileCoverRate) => void;
  useLabel?: string;
}) {
  const [meta, setMeta] = useState<RateMeta | null>(null);
  const [qty, setQty] = useState(start?.quantity ?? "");
  const [sides, setSides] = useState<Sides | null>(start?.sides ?? null);
  const [lam, setLam] = useState<Lamination | null>(start?.lamination ?? null);
  const [fit, setFit] = useState<Fitting | null>(start?.fitting ?? null);
  const [r, setR] = useState<FileCoverRate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    ratesService.meta().then(setMeta).catch((e) => setError(errorMessage(e)));
  }, []);
  useEffect(() => setR(null), [qty, sides, lam, fit]);

  async function calc() {
    setBusy(true);
    setError(null);
    try {
      setR(await ratesService.fileCover({ quantity: qty ? Number(qty) : null, sides, lamination: lam, fitting: fit }));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (!meta) return error ? <Alert>{error}</Alert> : null;

  return (
    <div className="space-y-4">
      <Field label="Quantity (file covers) *" name="rc-qty" type="number" min={1} voice={false} value={qty}
        onChange={(e) => setQty(e.target.value)} placeholder="e.g. 1000" />
      <Choice label="Printing *" value={sides} options={meta.sides} onChange={setSides} />
      <Choice label="Lamination *" value={lam} options={meta.laminations} onChange={setLam} />
      <Choice label="Pocket / clip *" value={fit} options={meta.fittings} onChange={setFit} />

      <Button onClick={() => void calc()} loading={busy} disabled={!qty || !sides || !lam || !fit}>
        <Calculator className="mr-1 h-4 w-4" aria-hidden /> Calculate rate
      </Button>
      {error && <Alert>{error}</Alert>}

      {r && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4">
          <p className="text-sm text-slate-600">{r.summary}</p>
          <p className="mt-1 text-3xl font-bold tabular-nums text-slate-900">
            {inr(r.rate)} <span className="text-base font-medium text-slate-600">per file</span>
          </p>
          <p className="text-sm text-slate-700">Total {inr(r.total)} <span className="text-slate-500">· before GST</span></p>

          {r.lines && (
            <div className="mt-3 rounded-lg bg-white p-3 text-sm ring-1 ring-slate-200">
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Cost breakup <span className="font-normal normal-case">(Boss / management only)</span>
              </p>
              <table className="w-full">
                <tbody>
                  {r.lines.map((l) => (
                    <tr key={l.key} className="align-top">
                      <td className="py-0.5 pr-2 text-slate-800">{l.label}<div className="text-xs text-slate-500">{l.how}</div></td>
                      <td className="py-0.5 text-right tabular-nums">{inr(l.amount)}</td>
                    </tr>
                  ))}
                  <tr className="border-t border-slate-200 font-medium"><td className="pt-1">Total cost</td><td className="pt-1 text-right tabular-nums">{inr(r.cost)}</td></tr>
                  <tr><td>+ Margin {Number(r.margin_percent)}%</td><td className="text-right tabular-nums">{inr(r.selling)}</td></tr>
                </tbody>
              </table>
              <p className="mt-1 text-xs text-slate-500">
                {r.sheets_18x25?.toLocaleString("en-IN")} sheets of 18×25 = {Number(r.full_sheets).toLocaleString("en-IN")} sheets of 25×36.
                Rate rounded up to the paisa.
              </p>
            </div>
          )}
          {onUse && (
            <Button className="mt-3" onClick={() => onUse(r)}>{useLabel}</Button>
          )}
        </div>
      )}
    </div>
  );
}

function Choice<K extends string>({ label, value, options, onChange }: {
  label: string; value: K | null; options: Record<K, string>; onChange: (v: K) => void;
}) {
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-medium text-slate-700">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {(Object.entries(options) as [K, string][]).map(([k, l]) => (
          <Pill key={k} active={value === k} onClick={() => onChange(k)}>{l}</Pill>
        ))}
      </div>
    </fieldset>
  );
}

function Pill({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick}
      className={cx("rounded-full px-3 py-1.5 text-sm ring-1",
        active ? "bg-navy-800 text-white ring-navy-800" : "bg-white text-slate-700 ring-slate-300 hover:bg-slate-50")}>
      {children}
    </button>
  );
}
