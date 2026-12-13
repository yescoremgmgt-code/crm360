"use client";

import { Timer } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Button, Card, Field } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { orderReportsService, type StageTargets } from "@/services/orderReports";

/** Boss sets how many hours an order may stay in each stage before it is flagged as delayed. */
export function OrderTargetsCard() {
  const [data, setData] = useState<StageTargets | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "green" | "red"; text: string } | null>(null);

  useEffect(() => {
    orderReportsService
      .targets()
      .then((d) => {
        setData(d);
        setValues(Object.fromEntries(Object.entries(d.hours).map(([k, v]) => [k, String(v)])));
      })
      .catch((e) => setMsg({ tone: "red", text: errorMessage(e) }));
  }, []);

  async function save() {
    setBusy(true);
    setMsg(null);
    try {
      const hours = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, Math.max(0, Math.floor(Number(v) || 0))]));
      const r = await orderReportsService.saveTargets(hours);
      setValues(Object.fromEntries(Object.entries(r.hours).map(([k, v]) => [k, String(v)])));
      setMsg({ tone: "green", text: "Stage targets saved." });
    } catch (e) {
      setMsg({ tone: "red", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-5">
      <h2 className="mb-1 flex items-center gap-2 text-base font-semibold text-slate-900">
        <Timer className="h-4 w-4 text-slate-400" aria-hidden /> Sales order stage targets
      </h2>
      <p className="mb-4 text-sm text-slate-500">
        Hours an order may stay in each stage. Past that, it shows as delayed and management plus the people handling it
        get one alert. 0 means no target. The 30-minute customer call has its own alert.
      </p>
      {msg && <div className="mb-3"><Alert tone={msg.tone}>{msg.text}</Alert></div>}
      {data && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            {Object.keys(data.hours).map((k) => (
              <Field
                key={k}
                label={`${data.labels[k]} (hours)`}
                name={`target-${k}`}
                type="number"
                min={0}
                max={2000}
                inputMode="numeric"
                value={values[k] ?? ""}
                hint={`Default ${data.defaults[k]}`}
                onChange={(e) => setValues({ ...values, [k]: e.target.value })}
              />
            ))}
          </div>
          <div className="mt-4 flex justify-end">
            <Button loading={busy} onClick={save}>Save targets</Button>
          </div>
        </>
      )}
    </Card>
  );
}
