"use client";

import { BellOff, BellRing } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, Button, Card } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { orderReportsService, type OrderWarnings } from "@/services/orderReports";

/** v2.32: Boss switch to pause every order warning while old jobs are being entered. */
export function OrderWarningsCard() {
  const [data, setData] = useState<OrderWarnings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    orderReportsService.warnings().then(setData).catch((e) => setError(errorMessage(e)));
  }, []);

  async function toggle() {
    if (!data) return;
    const pause = !data.paused;
    if (!window.confirm(pause
      ? "Pause all order warnings? No delay alerts and no overdue colours until you resume. Dates are still recorded."
      : "Resume order warnings? Clocks restart from now, so there won't be a flood of old alerts.")) return;
    setBusy(true);
    setError(null);
    try {
      setData(await orderReportsService.setWarnings(pause));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-5">
      <h2 className="mb-1 flex items-center gap-2 text-base font-semibold text-slate-900">
        {data?.paused ? <BellOff className="h-4 w-4 text-amber-600" aria-hidden /> : <BellRing className="h-4 w-4 text-slate-400" aria-hidden />}
        Order warnings
      </h2>
      <p className="mb-3 text-sm text-slate-500">
        Pause while you enter old jobs. While paused there are no stage delay alerts (any stage) and no late or overdue
        colours on the pipeline, the Vendors Board or the Designers Board. Dates and stage times are still saved, and paused
        time is left out of on-time and turnaround figures. On resume, clocks start fresh from that moment.
      </p>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {data && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3">
          <div className="text-sm">
            {data.paused ? (
              <><b className="text-amber-700">Paused</b>{data.paused_at && <> since {formatDateTime(data.paused_at)}</>}{data.paused_by && <> by {data.paused_by}</>}</>
            ) : (
              <><b className="text-emerald-700">On</b>{data.resumed_at && <> · resumed {formatDateTime(data.resumed_at)}</>}</>
            )}
          </div>
          <Button variant={data.paused ? "primary" : "secondary"} loading={busy} onClick={toggle}>
            {data.paused ? "Resume warnings" : "Pause warnings"}
          </Button>
        </div>
      )}
      <p className="mt-2 text-xs text-slate-500">
        After resuming, a vendor job whose &quot;sent to vendor&quot; date was entered more than 3 days in the past counts as an old job and never warns.
      </p>
    </Card>
  );
}
