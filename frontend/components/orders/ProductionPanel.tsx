"use client";

import { AlertTriangle, CheckCircle2, Clock, Factory, Layers, Lock, RotateCcw, Send, Trash2, ZoomIn } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState, type ClipboardEvent, type Dispatch, type SetStateAction } from "react";

import { ProtectedDesign } from "@/components/orders/DesignViewer";
import { Alert, Badge, Button, Card, cx, Field, Modal, SelectField, TextAreaField } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { Lightbox } from "@/components/Lightbox";
import { formatDateTime } from "@/lib/format";
import { formatDate } from "@/lib/taskMeta";
import { fmtQty, paperStockService, type PaperType } from "@/services/paperStock";
import {
  ordersService,
  vendorsService,
  type Order,
  type OrderFile,
  type ProcessRow,
  type ProcessUpdate,
  type ProductionOverview,
  type Vendor,
} from "@/services/orders";

const PRODUCTION_STAGES = ["plate", "production", "packaging", "dispatch", "completed"];

/** Blueprint stages 6–10: plate, then printing & paper, lamination, creasing, die cutting, pocklet & clipping. */
export function ProductionPanel({ order, onOrder }: { order: Order; onOrder: (o: Order) => void }) {
  const [data, setData] = useState<ProductionOverview | null>(null);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [error, setError] = useState<string | null>(null);
  const relevant = PRODUCTION_STAGES.includes(order.stage);

  const load = useCallback(() => {
    if (!relevant) return;
    ordersService.production(order.id).then(setData).catch((e) => setError(errorMessage(e)));
  }, [order.id, relevant]);
  useEffect(load, [load, order.stage, order.stage_status]);
  useEffect(() => {
    if (relevant) vendorsService.list().then(setVendors).catch(() => undefined);
  }, [relevant]);

  if (!relevant) return null;

  async function refreshOrder() {
    try {
      onOrder(await ordersService.get(order.id));
    } catch {
      /* the panel still shows the latest data */
    }
  }

  return (
    <div className="space-y-5">
      {error && <Alert>{error}</Alert>}
      {data?.can_resend_plate && (
        <ResendPlate order={order} onDone={(o) => { onOrder(o); load(); }} />
      )}
      {data && (
        <PlateCard
          order={order}
          data={data}
          vendors={vendors.filter((v) => v.services.includes("plate"))}
          onDone={(o) => {
            onOrder(o);
            load();
          }}
        />
      )}
      {data && data.processes.length > 0 && (
        <Card className="p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Factory className="h-4 w-4 text-slate-400" aria-hidden /> Production
            </h2>
            <span className="text-sm text-slate-500">
              {data.processes.filter((p) => p.finished && p.process !== "paper").length} of {data.processes.filter((p) => p.process !== "paper").length} steps finished
              {(() => {
                const rej = Number(data.processes.find((p) => p.process === "pocklet_clipping")?.quantity_rejected ?? 0);
                return rej > 0 ? <span className="ml-2 font-semibold text-red-700">· {rej.toLocaleString("en-IN")} rejected / damaged</span> : null;
              })()}
              {data.completed_at && <> · completed {formatDateTime(data.completed_at)}</>}
            </span>
          </div>
          <ol className="space-y-3">
            {data.processes.filter((p) => p.process !== "paper").map((p, i) => ( // v2.80: paper step hidden
              <ProcessCard
                key={p.process}
                index={i + 1}
                order={order}
                row={p}
                vendors={p.service ? vendors.filter((v) => v.services.includes(p.service!)
                  || (p.process === "paper" && v.services.includes("printing"))) : []}
                onSaved={(next) => {
                  setData(next);
                  void refreshOrder();
                }}
              />
            ))}
          </ol>
        </Card>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- plate

/** Today's date on this device (YYYY-MM-DD), used as the default "sent to vendor" date. */
function todayIso(): string {
  return new Date().toLocaleDateString("en-CA");
}

function PlateCard({ order, data, vendors, onDone }: { order: Order; data: ProductionOverview; vendors: Vendor[]; onDone: (o: Order) => void }) {
  const [vendor, setVendor] = useState(data.plate.vendor_id ? String(data.plate.vendor_id) : "");
  const [sentOn, setSentOn] = useState(data.plate.vendor_sent_on ?? todayIso()); // v2.32
  const [remarks, setRemarks] = useState("");
  const [plates, setPlates] = useState(""); // v2.112: no. of plates when marked sent by hand
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const base = (usePathname() ?? "").startsWith("/admin") ? "/admin" : "/employee"; // v2.78
  const current = data.plate.status ?? "pending";
  const idx = data.plate_statuses.findIndex((s) => s.key === current);

  async function go(status: string) {
    setBusy(status);
    setError(null);
    try {
      if (status === "sent" && !(Number(plates) >= 1)) throw new Error("Enter the number of plates.");
      onDone(await ordersService.setPlate(order.id, status, vendor ? Number(vendor) : null, remarks.trim(),
        vendor && status !== "pending" ? sentOn : null, status === "sent" ? Number(plates) : null));
      setRemarks("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <Card className="p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
          <Layers className="h-4 w-4 text-slate-400" aria-hidden /> Plate
        </h2>
        <Badge tone={current === "sent" ? "green" : current === "in_process" ? "blue" : "amber"}>{data.plate.status_label}</Badge>
      </div>
      <dl className="mb-3 grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
        {data.plate.vendor_name && <Item k="Plate vendor" v={data.plate.vendor_name} />}
        {data.plate.vendor_sent_on && <Item k="Sent to plate vendor on" v={formatDate(data.plate.vendor_sent_on)} />}
        {data.plate.plates ? <Item k="No. of plates" v={String(data.plate.plates)} /> : null}
        {data.plate.started_at && <Item k="Started" v={formatDateTime(data.plate.started_at)} />}
        {data.plate.sent_at && <Item k="Plate sent" v={formatDateTime(data.plate.sent_at)} />}
        {data.plate.by && <Item k="Updated by" v={data.plate.by.full_name} />}
        {data.plate.remarks && <Item k="Remarks" v={data.plate.remarks} wide />}
      </dl>
      {order.stage === "plate" && (order.approved_designs?.length ? (
        // v2.28: the approved design of each product
        <div className="mb-3 space-y-3">
          {order.approved_designs.map((d) => (
            <div key={`${d.item_id}-${d.version_id}`}>
              <div className="mb-1 text-xs font-medium text-slate-500">Approved design{order.approved_designs!.length > 1 ? ` — ${d.label}` : ""}
                {(d.files?.length ?? 0) > 1 ? ` · ${d.files!.length} files` : ""}</div>
              <div className="space-y-2">
                {(d.files?.length ? d.files : [null]).map((f, i) => (
                  <ProtectedDesign key={f?.id ?? i} orderId={order.id} versionId={d.version_id} fileId={f?.id} orderCode={order.order_code}
                    isPdf={f?.content_type === "application/pdf"} maxHeight={360} />
                ))}
              </div>
            </div>
          ))}
        </div>
      ) : order.approved_version_id ? (
        <div className="mb-3">
          <div className="mb-1 text-xs font-medium text-slate-500">Approved design</div>
          <ProtectedDesign orderId={order.id} versionId={order.approved_version_id} orderCode={order.order_code} maxHeight={360} />
        </div>
      ) : null)}
      {error && <div className="mb-2"><Alert>{error}</Alert></div>}
      {order.stage === "plate" && order.plate_info && <PlateInfoBox order={order} onDone={onDone} />}
      {order.stage === "plate" && ["final_copy_needed", "final_copy_review"].includes(order.stage_status) && (
        <FinalCopyBox order={order} onDone={onDone} />
      )}
      {order.can.plate_approve && <PlateApproval order={order} onDone={onDone} />}
      {order.stage === "plate" && ["awaiting_approval", "final_copy_review"].includes(order.stage_status) && !order.can.plate_approve && (
        <p className="text-sm text-amber-700">Waiting for Lallan Sir&apos;s approval of the final copy. After that the Designer In-charge sends the plate.</p>
      )}
      {order.stage === "plate" && order.stage_status === "ready_to_send" && !order.can.plate_email && (
        <p className="mb-2 text-sm text-emerald-700">Final copy approved — in the Designer In-charge&apos;s &quot;Ready to send plate&quot; list.</p>
      )}
      {/* v2.78: plates go out by e-mail; the manual form below is only for the Boss and Lallan Sir */}
      {order.can.plate_email && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3">
          <span className="text-sm text-emerald-900">{order.no_plate ? "Final copy approved — no plate: send the print file to the printer by e-mail."
            : "Final copy approved — send the CDR to the plate vendor by e-mail."}</span>
          <Link href={`${base}/plate-ready?order=${order.id}${order.no_plate ? "&direct=1" : ""}`}
            className="inline-flex items-center gap-1.5 rounded-lg bg-navy-700 px-3 py-2 text-sm font-medium text-white hover:bg-navy-800">
            <Send className="h-4 w-4" aria-hidden /> {order.no_plate ? "Send to printer by e-mail" : "Send plate by e-mail"}
          </Link>
        </div>
      )}
      {order.can.plate && (
        <div className="space-y-3 rounded-lg border border-slate-200 p-3">
          <p className="text-xs text-slate-500">Manual update (Boss / Lallan Sir only — for exceptions). Normally the plate goes by e-mail.</p>
          {vendors.length > 0 && (
            <SelectField
              label="Plate vendor (optional)"
              name="plate-vendor"
              value={vendor}
              onChange={setVendor}
              options={[{ value: "", label: "— In-house / none —" }, ...vendors.map((v) => ({ value: String(v.id), label: v.name }))]}
            />
          )}
          {vendor && (
            <Field label="Sent to plate vendor on" name="plate-sent-on" type="date" value={sentOn} max={todayIso()}
              onChange={(e) => setSentOn(e.target.value)} hint="Today by default. For an old job, choose the day it actually went to the vendor." />
          )}
          <TextAreaField label="Remarks" name="plate-remarks" value={remarks} onChange={(e) => setRemarks(e.target.value)} maxLength={2000} rows={2} />
          {current !== "sent" && (
            <Field label="No. of plates (needed to mark the plate sent)" name="plate-count" type="number" min={1} max={1000} step={1}
              inputMode="numeric" value={plates} onChange={(e) => setPlates(e.target.value)} hint="For the internal record and the Plates report." />
          )}
          <div className="flex flex-wrap justify-end gap-2">
            {current === "in_process" && vendor && sentOn !== (data.plate.vendor_sent_on ?? "") && (
              <Button variant="secondary" loading={busy === "in_process"} disabled={!!busy} onClick={() => go("in_process")}>Save sent date</Button>
            )}
            {data.plate_statuses.slice(Math.max(idx, 0) + 1).map((s) => (
              <Button key={s.key} variant={s.key === "sent" ? "primary" : "secondary"} loading={busy === s.key} disabled={!!busy} onClick={() => go(s.key)}>
                {s.key === "sent" ? "Mark plate sent → start printing" : `Mark ${s.label.toLowerCase()}`}
              </Button>
            ))}
          </div>
        </div>
      )}
      {!order.can.plate && !order.can.plate_email && order.stage === "plate"
        && !["awaiting_approval", "final_copy_needed", "final_copy_review", "ready_to_send"].includes(order.stage_status) && (
        <p className="text-sm text-slate-500">Approved — waiting for the Designer In-charge to send the plate. Printing opens after that.</p>
      )}
    </Card>
  );
}

/** v2.107: the plate e-mail failed or bounced after the order moved to Production — back to "Ready to send plate". */
function ResendPlate({ order, onDone }: { order: Order; onDone: (o: Order) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setErr(null);
    try {
      const o = await ordersService.plateResend(order.id, reason.trim());
      setOpen(false);
      setReason("");
      onDone(o);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
        <span className="text-sm text-amber-900">Plate e-mail failed or bounced? Production hasn&apos;t started yet, so it can go back to &quot;Ready to send plate&quot;.</span>
        <Button variant="secondary" onClick={() => setOpen(true)}><RotateCcw className="h-4 w-4" aria-hidden /> E-mail failed – send again</Button>
      </div>
      <Modal open={open} onClose={() => setOpen(false)} title={`Send the plate again — ${order.order_code}`}
        footer={<>
          <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          <Button loading={busy} disabled={reason.trim().length < 3} onClick={() => void go()}>Back to Ready to send plate</Button>
        </>}>
        <div className="space-y-3">
          <p className="text-sm text-slate-700">
            The order goes back to <b>Plate → Ready to send plate</b> (no new final copy approval). The plate vendor, sent date and the
            printer filled in by the e-mail are cleared. A linked order on the same plate comes back with it.
          </p>
          <Alert tone="amber">A bounce usually means the plate vendor&apos;s e-mail address is wrong. Check it in <b>Vendors</b> before sending again.</Alert>
          <TextAreaField label="Why? *" name="resend-reason" value={reason} rows={2} maxLength={500}
            onChange={(e) => setReason(e.target.value)} placeholder="e.g. Vendor e-mail bounced — address not found" />
          {err && <Alert>{err}</Alert>}
        </div>
      </Modal>
    </>
  );
}

/** v2.79: choose files, paste screenshots (Ctrl+V after clicking the box) or drag & drop images; previews with ✕. */
const FINAL_OK = /\.(jpe?g|png|webp|pdf)$/i;
let pasteCount = 0;

function FinalCopyPicker({ files, onChange }: { files: File[]; onChange: (f: File[]) => void }) {
  const [urls, setUrls] = useState<string[]>([]);
  const [drag, setDrag] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    const u = files.map((f) => (f.type.startsWith("image/") ? URL.createObjectURL(f) : ""));
    setUrls(u);
    return () => u.forEach((x) => x && URL.revokeObjectURL(x));
  }, [files]);

  function add(list: File[]) {
    const ok = list.filter((f) => FINAL_OK.test(f.name));
    setMsg(ok.length < list.length ? "Only JPG, PNG, WEBP or PDF files can be added." : null);
    if (ok.length) onChange([...files, ...ok].slice(0, 20));
  }

  function onPaste(e: ClipboardEvent<HTMLDivElement>) {
    const imgs: File[] = [];
    for (const item of Array.from(e.clipboardData.items) as DataTransferItem[]) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        const blob = item.getAsFile();
        if (!blob) continue;
        pasteCount += 1;
        const ext = blob.type === "image/jpeg" ? "jpg" : blob.type === "image/webp" ? "webp" : "png";
        imgs.push(new File([blob], `screenshot-${pasteCount}.${ext}`, { type: blob.type || "image/png" }));
      }
    }
    e.preventDefault();
    if (!imgs.length) { setMsg("Nothing to paste — take a screenshot first (Win + Shift + S), then Ctrl+V here."); return; }
    add(imgs);
  }

  return (
    <div className="space-y-2">
      <div
        tabIndex={0}
        role="button"
        aria-label="Paste or drop the final copy here"
        onPaste={onPaste}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); add(Array.from(e.dataTransfer.files) as File[]); }}
        className={cx("cursor-text rounded-lg border-2 border-dashed px-3 py-4 text-center text-sm outline-none",
          "focus:border-indigo-500 focus:bg-white", drag ? "border-indigo-500 bg-white" : "border-indigo-300 bg-indigo-50/40")}
      >
        <b>Click here, then press Ctrl+V</b> to paste a screenshot — or drag image files here.
        <span className="mt-0.5 block text-xs text-slate-500">Take the screenshot with Win + Shift + S. Paste as many as you need.</span>
      </div>
      <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-indigo-800 hover:underline">
        or choose files
        <input type="file" multiple accept=".jpg,.jpeg,.png,.webp,.pdf" className="hidden"
          onChange={(e) => { add(Array.from(e.target.files ?? []) as File[]); e.target.value = ""; }} />
      </label>
      {msg && <p className="text-xs text-amber-700">{msg}</p>}
      {files.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {files.map((f, i) => (
            <div key={`${f.name}-${i}`} className="relative overflow-hidden rounded-md bg-white ring-1 ring-slate-200">
              {urls[i]
                // eslint-disable-next-line @next/next/no-img-element
                ? <img src={urls[i]} alt={f.name} className="h-20 w-auto max-w-[160px] object-contain" />
                : <span className="block px-3 py-6 text-xs text-slate-700">{f.name}</span>}
              <button type="button" onClick={() => onChange(files.filter((_, k) => k !== i))} aria-label={`Remove ${f.name}`}
                className="absolute right-0.5 top-0.5 rounded-full bg-slate-900/70 px-1.5 text-xs leading-5 text-white hover:bg-red-600">✕</button>
              <span className="block max-w-[160px] truncate px-1 text-[10px] text-slate-500">{f.name}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** v2.66: Lallan Sir / the Boss approve the order for plate, or send it back to the salesperson. */
/** v2.76: the designer uploads the final copy (images); everyone on the order can see it. */
function FinalCopyBox({ order, onDone }: { order: Order; onDone: (o: Order) => void }) {
  const [files, setFiles] = useState<OrderFile[]>([]);
  const [picked, setPicked] = useState<File[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [tick, setTick] = useState(0); // v2.92: reload the images after one is removed
  const pairId = order.plate_info?.pair?.id ?? null; // v2.97: the linked order's shared final copy shows here too
  useEffect(() => {
    const ids = [order.id, ...(pairId ? [pairId] : [])];
    Promise.all(ids.map((i) => ordersService.files(i).catch(() => [] as OrderFile[])))
      .then((ls) => setFiles(ls.flat().filter((f) => f.category === "final_copy")))
      .catch(() => undefined);
  }, [order.id, order.stage_status, tick, pairId]);
  const removed = (o: Order) => { setTick((t) => t + 1); onDone(o); };
  const canUpload = !!order.can.final_copy_upload;
  const [view, setView] = useState<number | null>(null);
  const images = files.filter((f) => f.content_type.startsWith("image/"));
  async function upload() {
    if (!picked.length) { setErr("Paste or choose the final copy image(s)."); return; }
    setBusy(true);
    setErr(null);
    try {
      onDone(await ordersService.uploadFinalCopy(order.id, picked, note.trim()));
      setPicked([]);
      setNote("");
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="mb-3 space-y-2 rounded-lg border border-indigo-200 bg-indigo-50/60 p-3">
      <p className="text-sm font-medium text-indigo-900">
        Final copy {order.stage_status === "final_copy_needed" ? "— needed from the designer" : "— waiting for Lallan Sir's approval"}
      </p>
      {files.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {files.map((f) => f.content_type.startsWith("image/") ? (
            // v2.82: opens in the zoom lightbox (Approve / Send back inside for Lallan Sir)
            <div key={f.id} className="relative">
            <button type="button" onClick={() => setView(images.findIndex((x) => x.id === f.id))} title={`${f.original_filename} — click to open and zoom`}
              className="group relative block cursor-zoom-in overflow-hidden rounded-md bg-white ring-1 ring-indigo-200 hover:ring-2 hover:ring-indigo-400">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={ordersService.fileThumbUrl(f.id, 480)} alt={f.original_filename} loading="lazy" decoding="async" className="h-28 w-auto max-w-[220px] object-contain" />
              <span className="pointer-events-none absolute right-1 top-1 inline-flex items-center gap-0.5 rounded bg-black/55 px-1 py-0.5 text-[10px] text-white">
                <ZoomIn className="h-3 w-3" aria-hidden /> Zoom
              </span>
            </button>
            {f.can_delete && <RemoveFinal order={order} file={f} onDone={removed} />}
            </div>
          ) : (
            <div key={f.id} className="relative">
              <a href={ordersService.fileUrl(f.id)} target="_blank" rel="noreferrer" title={f.original_filename}
                className="block overflow-hidden rounded-md bg-white ring-1 ring-indigo-200">
                <span className="block px-3 py-4 pr-8 text-xs text-slate-700">{f.original_filename}</span>
              </a>
              {f.can_delete && <RemoveFinal order={order} file={f} onDone={removed} />}
            </div>
          ))}
        </div>
      )}
      {view !== null && images.length > 0 && (
        <Lightbox
          items={images.map((f) => ({ url: ordersService.fileViewUrl(f.id), name: f.original_filename, content_type: f.content_type }))}
          start={view}
          title={`Final copy — ${order.order_code}`}
          downloadUrl={(it) => {
            const f = images.find((x) => ordersService.fileViewUrl(x.id) === it.url);
            return f ? ordersService.fileUrl(f.id) : null;
          }}
          onClose={() => setView(null)}
          footer={order.can.plate_approve && order.stage_status === "final_copy_review"
            ? <FinalCopyDecision order={order} onDone={(o) => { setView(null); onDone(o); }} />
            : undefined}
        />
      )}
      {canUpload && (
        <div className="space-y-2">
          <FinalCopyPicker files={picked} onChange={setPicked} />
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} placeholder="Note for Lallan Sir (optional)"
            className="w-full rounded-md border border-slate-300 px-2 py-1 text-sm" />
          {err && <Alert>{err}</Alert>}
          <Button loading={busy} onClick={() => void upload()}>
            {order.stage_status === "final_copy_review" ? "Add / replace images & send again" : "Send final copy for approval"}
          </Button>
        </div>
      )}
    </div>
  );
}

/** v2.97: plate designer, linked order (one plate proof) and changes made after design approval. */
function PlateInfoBox({ order, onDone }: { order: Order; onDone: (o: Order) => void }) {
  const p = order.plate_info!;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="mb-3 space-y-2">
      <p className="text-xs text-slate-600">Plate designer: <b>{p.plate_designer ?? "—"}</b>
        {p.pair ? <> · <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-semibold text-indigo-700">One plate with {p.pair.order_code} ({p.pair.customer_name})</span></>
          : null}
      </p>
      {p.edited && (
        <div className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800">
          <b className="flex items-center gap-1.5"><AlertTriangle className="h-4 w-4" aria-hidden /> This order was edited after design approval — check carefully before making the plate proof.</b>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs">
            {p.edit_changes.map((c, i) => <li key={i}>{c.label}: <s>{c.old ?? "—"}</s> → <b>{c.new ?? "—"}</b> <span className="text-red-600/70">({c.by}, {formatDateTime(c.at)})</span></li>)}
          </ul>
          {p.can_ack && (
            <div className="mt-2 flex items-center gap-2">
              <Button variant="danger" loading={busy} onClick={async () => {
                setBusy(true); setErr(null);
                try { onDone(await ordersService.plateEditChecked(order.id)); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
              }}>I&apos;ve checked the changes</Button>
              {err && <span className="text-xs">{err}</span>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** v2.92 (Boss, 25 Dec 2026): take a wrong / extra final-copy image out before Lallan Sir approves (reason needed). */
function RemoveFinal({ order, file, onDone }: { order: Order; file: OrderFile; onDone: (o: Order) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    if (reason.trim().length < 3) { setErr("Write why (e.g. wrong image, extra copy)."); return; }
    setBusy(true);
    setErr(null);
    try {
      onDone(await ordersService.removeFinalCopy(file.order_id ?? order.id, file.id, reason.trim()));
      setOpen(false);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" onClick={() => { setOpen(true); setReason(""); setErr(null); }} title="Remove this image" aria-label={`Remove ${file.original_filename}`}
        className="absolute left-1 top-1 z-10 rounded bg-white/90 p-1 text-red-600 shadow ring-1 ring-red-200 hover:bg-red-50">
        <Trash2 className="h-3.5 w-3.5" aria-hidden />
      </button>
      {open && (
        <Modal open size="md" title="Remove this image?" onClose={() => setOpen(false)}
          footer={<>
            <Button variant="secondary" onClick={() => setOpen(false)} disabled={busy}>Keep it</Button>
            <Button variant="danger" loading={busy} onClick={() => void go()}>Remove image</Button>
          </>}>
          <p className="mb-2 text-sm text-slate-700"><b>{file.original_filename}</b> will be taken out of the final copy
            {order.stage_status === "final_copy_review" ? " and Lallan Sir will be told." : "."}</p>
          <TextAreaField label="Why?" value={reason} onChange={(e) => setReason(e.target.value)} rows={2} maxLength={500}
            placeholder="Wrong image / extra copy / old version" />
          {err && <div className="mt-2"><Alert>{err}</Alert></div>}
        </Modal>
      )}
    </>
  );
}

/** v2.82: Approve / Send back for Lallan Sir, inside the zoom lightbox. */
function FinalCopyDecision({ order, onDone }: { order: Order; onDone: (o: Order) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const act = async (kind: "approve" | "back") => {
    if (kind === "back" && text.trim().length < 5) { setErr("Write why it is going back (at least 5 letters)."); return; }
    setBusy(kind);
    setErr(null);
    try {
      onDone(kind === "approve" ? await ordersService.plateApprove(order.id, text.trim()) : await ordersService.plateSendBack(order.id, text.trim()));
    } catch (e) {
      setErr(errorMessage(e));
      setBusy("");
    }
  };
  return (
    <div className="mx-auto flex max-w-4xl flex-wrap items-center gap-2">
      <input value={text} onChange={(e) => setText(e.target.value)} maxLength={2000}
        placeholder="Remarks — needed only to send back (what to correct)"
        className="min-w-[220px] flex-1 rounded-lg border border-white/20 bg-white/10 px-3 py-2 text-sm text-white placeholder:text-white/50 focus:border-white/50 focus:outline-none" />
      <button type="button" disabled={!!busy} onClick={() => void act("back")}
        className="rounded-lg bg-white/15 px-4 py-2 text-sm font-medium text-white hover:bg-white/25 disabled:opacity-50">
        {busy === "back" ? "Sending back…" : "Send back to designer"}
      </button>
      <button type="button" disabled={!!busy} onClick={() => void act("approve")}
        className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50">
        {busy === "approve" ? "Approving…" : "Approve final copy"}
      </button>
      {err && <p className="w-full text-sm text-red-300">{err}</p>}
    </div>
  );
}

function PlateApproval({ order, onDone }: { order: Order; onDone: (o: Order) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const act = async (kind: "approve" | "back") => {
    if (kind === "back" && text.trim().length < 5) { setErr("Write why it is going back (at least 5 letters)."); return; }
    setBusy(kind);
    setErr(null);
    try {
      onDone(kind === "approve" ? await ordersService.plateApprove(order.id, text.trim()) : await ordersService.plateSendBack(order.id, text.trim()));
      setText("");
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  return (
    <div className="mb-3 space-y-3 rounded-lg border border-amber-300 bg-amber-50 p-3">
      <p className="text-sm font-medium text-amber-900">{order.stage_status === "final_copy_review" ? "Approve the final copy?" : "Approve this order for plate?"}</p>
      <p className="text-xs text-amber-800">Check the final copy above, the payment and the order details. After approval the job goes to the Designer In-charge&apos;s &quot;Ready to send plate&quot; list.</p>
      <TextAreaField label="Remarks (needed only to send back)" name="plate-approval" value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} rows={2} />
      {err && <Alert>{err}</Alert>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" loading={busy === "back"} disabled={!!busy} onClick={() => void act("back")}>
          {order.stage_status === "final_copy_review" ? "Send back to designer" : "Send back to salesperson"}</Button>
        <Button loading={busy === "approve"} disabled={!!busy} onClick={() => void act("approve")}>
          {order.stage_status === "final_copy_review" ? "Approve final copy" : "Approve for plate"}</Button>
      </div>
    </div>
  );
}

// ----------------------------------------------------------------------------- processes

const QTY_FIELDS: Record<string, [keyof ProcessRow, string][]> = {
  // v2.80 (Boss, 19 Dec 2026): no quantities on printing / lamination / creasing / die cutting;
  // pocket & clipping quantities come from its work list (who got how many files)
  paper: [["quantity_received", "Received quantity"]],
};
const DATE_FIELDS: [keyof ProcessRow, string][] = [
  ["started_on", "Start date"],
  ["sent_on", "Sent to vendor on"],
  ["completed_on", "Completed date"],
  ["received_on", "Received date"],
  ["expected_on", "Expected back on"],
];
const DETAILS: Record<string, [string, string][]> = {
  paper: [["paper_type", "Paper type"], ["required_qty", "Paper quantity"], ["gsm", "GSM"], ["size", "Size"], ["arranged_qty", "Arranged quantity"]],
  lamination: [["lamination_type", "Lamination type"]],
};

function ProcessCard({ index, order, row, vendors, onSaved }: {
  index: number;
  order: Order;
  row: ProcessRow;
  vendors: Vendor[];
  onSaved: (d: ProductionOverview) => void;
}) {
  const [open, setOpen] = useState(false);
  const skipped = row.status === "not_required";
  const tone = row.finished ? (skipped ? "slate" : "green") : row.status === "shortage" ? "red" : row.status === "pending" ? "amber" : "blue";

  return (
    <li className={cx("rounded-lg border p-3", row.finished ? "border-slate-200 bg-slate-50/60" : "border-slate-200")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={cx("flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold", row.finished ? "bg-emerald-600 text-white" : "bg-slate-200 text-slate-700")}>
          {row.finished && !skipped ? <CheckCircle2 className="h-4 w-4" aria-hidden /> : index}
        </span>
        <span className="font-semibold text-slate-900">{row.label}</span>
        <Badge tone={tone}>{row.status_label}</Badge>
        {row.blocked_by && !row.finished && (
          <span className="inline-flex items-center gap-1 text-xs text-slate-500">
            <Lock className="h-3 w-3" aria-hidden /> waits for {row.blocked_by}
          </span>
        )}
        <div className="ml-auto flex gap-2">
          {row.can_update && !skipped && (
            <Button variant={open ? "ghost" : "secondary"} onClick={() => setOpen(!open)}>
              {open ? "Close" : "Update"}
            </Button>
          )}
        </div>
      </div>
      <Summary row={row} />
      {row.process === "pocklet_clipping" && !skipped && (
        <PocketWorkers order={order} row={row} onSaved={onSaved} />
      )}
      {open && row.can_update && !skipped && (
        <ProcessForm order={order} row={row} vendors={vendors} onSaved={(d) => {
          onSaved(d);
          setOpen(false);
        }} />
      )}
      {(row.can_skip || (skipped && row.can_update)) && <SkipControls order={order} row={row} onSaved={onSaved} />}
    </li>
  );
}

/** v2.80: pocket & clipping split among several people (names typed — they have no CRM login). */
type Worker = { id?: string; name: string; files: number | string; start: string | null; end: string | null; rejected: number | string; note?: string | null };

function PocketWorkers({ order, row, onSaved }: { order: Order; row: ProcessRow; onSaved: (d: ProductionOverview) => void }) {
  const saved = ((row.details as unknown as { workers?: Worker[] }).workers ?? []);
  const [edit, setEdit] = useState(false);
  const [rows, setRows] = useState<Worker[]>(saved);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (!edit) setRows(saved); }, [row.details, edit]); // eslint-disable-line react-hooks/exhaustive-deps
  const list = edit ? rows : saved;
  const qty = Number(order.quantity || 0);
  const given = list.reduce((a, w) => a + (Number(w.files) || 0), 0);
  const finished = list.filter((w) => w.end).reduce((a, w) => a + (Number(w.files) || 0), 0);
  const rejected = list.reduce((a, w) => a + (Number(w.rejected) || 0), 0);
  const names = Array.from(new Set(saved.map((w) => w.name)));
  const set = (i: number, k: keyof Worker, v: string) => setRows((rs) => rs.map((w, j) => (j === i ? { ...w, [k]: v } : w)));

  async function save() {
    setBusy(true);
    setErr(null);
    try {
      onSaved(await ordersService.pocketWorkers(order.id, rows.map((w) => ({
        ...w, files: Number(w.files) || 0, rejected: Number(w.rejected) || 0, start: w.start || null, end: w.end || null,
      }))));
      setEdit(false);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (!list.length && !row.can_update) return null;
  const inp = "w-full rounded border border-slate-300 px-1.5 py-1 text-sm";
  return (
    <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50/60 p-3 pl-4 text-sm">
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="font-medium text-slate-800">Work list</span>
        <span className="text-xs text-slate-600">Order {qty.toLocaleString("en-IN")} · given {given.toLocaleString("en-IN")}
          {qty > 0 && <> · <b className={given > qty ? "text-red-700" : given < qty ? "text-amber-700" : "text-emerald-700"}>
            {given > qty ? `${(given - qty).toLocaleString("en-IN")} over the order quantity` : `${(qty - given).toLocaleString("en-IN")} left to give`}</b></>}
          {" "}· finished {finished.toLocaleString("en-IN")}
          {rejected > 0 && <> · <b className="text-red-700">{rejected.toLocaleString("en-IN")} rejected / damaged</b></>}
        </span>
        {row.can_update && !edit && (
          <Button variant="secondary" className="ml-auto !px-3 !py-1 text-xs" onClick={() => { setRows(saved); setEdit(true); }}>
            {saved.length ? "Edit work list" : "Give files to people"}
          </Button>
        )}
      </div>
      {list.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead className="text-xs text-slate-500">
              <tr><th className="py-1 pr-2">Name</th><th className="pr-2">Files given</th><th className="pr-2">Start date</th>
                <th className="pr-2">End date</th><th className="pr-2">Rejected / damaged</th><th className="pr-2">Note</th>{edit && <th />}</tr>
            </thead>
            <tbody>
              {list.map((w, i) => edit ? (
                <tr key={w.id ?? `n${i}`}>
                  <td className="py-1 pr-2"><input className={inp} list="pocket-names" value={w.name} onChange={(e) => set(i, "name", e.target.value)} maxLength={80} /></td>
                  <td className="pr-2"><input className={inp} type="number" min={1} value={w.files} onChange={(e) => set(i, "files", e.target.value)} /></td>
                  <td className="pr-2"><input className={inp} type="date" max={todayIso()} value={w.start ?? ""} onChange={(e) => set(i, "start", e.target.value)} /></td>
                  <td className="pr-2"><input className={inp} type="date" max={todayIso()} value={w.end ?? ""} onChange={(e) => set(i, "end", e.target.value)} /></td>
                  <td className="pr-2"><input className={inp} type="number" min={0} value={w.rejected} onChange={(e) => set(i, "rejected", e.target.value)} /></td>
                  <td className="pr-2"><input className={inp} value={w.note ?? ""} onChange={(e) => set(i, "note", e.target.value)} maxLength={200} /></td>
                  <td><button type="button" className="px-1 text-slate-400 hover:text-red-600" aria-label="Remove row"
                    onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>✕</button></td>
                </tr>
              ) : (
                <tr key={w.id ?? `v${i}`} className="border-t border-slate-200">
                  <td className="py-1 pr-2 font-medium text-slate-900">{w.name}</td>
                  <td className="pr-2 tabular-nums">{Number(w.files).toLocaleString("en-IN")}</td>
                  <td className="pr-2">{w.start ? formatDate(w.start) : "—"}</td>
                  <td className="pr-2">{w.end ? formatDate(w.end) : <span className="text-amber-700">working</span>}</td>
                  <td className={cx("pr-2 tabular-nums", Number(w.rejected) > 0 && "font-semibold text-red-700")}>{Number(w.rejected) || 0}</td>
                  <td className="pr-2 text-slate-600">{w.note ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <datalist id="pocket-names">{names.map((n) => <option key={n} value={n} />)}</datalist>
      {edit && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button variant="secondary" className="!px-3 !py-1 text-xs"
            onClick={() => setRows((rs) => [...rs, { name: "", files: qty > given ? qty - given : "", start: todayIso(), end: null, rejected: 0 }])}>
            + Add person
          </Button>
          <span className="flex-1" />
          <Button variant="secondary" disabled={busy} onClick={() => { setEdit(false); setErr(null); }}>Cancel</Button>
          <Button loading={busy} onClick={() => void save()}>Save work list</Button>
        </div>
      )}
      {err && <div className="mt-2"><Alert>{err}</Alert></div>}
      <p className="mt-1 text-xs text-slate-500">When everyone has finished, use <b>Update</b> → status Completed with the final end date.</p>
    </div>
  );
}

function Summary({ row }: { row: ProcessRow }) {
  const bits: [string, string][] = [];
  if (row.vendor_name) bits.push(["Vendor", row.vendor_name + (row.vendor_contact ? ` (${row.vendor_contact})` : "")]);
  if (row.assigned_to) bits.push(["Person / team", row.assigned_to]);
  for (const [k, label] of QTY_FIELDS[row.process] ?? []) {
    const v = row[k];
    if (v !== null && v !== undefined) bits.push([label, Number(v).toLocaleString("en-IN")]);
  }
  for (const [k, label] of DATE_FIELDS) {
    const v = row[k] as string | null;
    if (v) bits.push([label, formatDate(v)]);
  }
  for (const [k, label] of DETAILS[row.process] ?? []) if (row.details[k]) bits.push([label, row.details[k]]);
  if (bits.length === 0 && !row.remarks) return null;
  return (
    <div className="mt-2 pl-8 text-sm">
      {bits.length > 0 && (
        <dl className="flex flex-wrap gap-x-5 gap-y-1">
          {bits.map(([k, v]) => (
            <div key={k}>
              <dt className="inline text-slate-500">{k}: </dt>
              <dd className="inline text-slate-900">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      {row.remarks && <p className="mt-1 text-slate-700">“{row.remarks}”</p>}
      {row.updated_by && (
        <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-400">
          <Clock className="h-3 w-3" aria-hidden /> {row.updated_by.full_name}, {formatDateTime(row.updated_at)}
        </p>
      )}
    </div>
  );
}

function ProcessForm({ order, row, vendors, onSaved }: { order: Order; row: ProcessRow; vendors: Vendor[]; onSaved: (d: ProductionOverview) => void }) {
  const currentIdx = row.statuses.findIndex((s) => s.key === row.status);
  const choices = row.statuses.filter((s, i) => i >= currentIdx || (row.process === "paper" && (s.key === "shortage" || row.status === "shortage")));
  const [status, setStatus] = useState(row.status);
  const [vendor, setVendor] = useState(row.vendor_id ? String(row.vendor_id) : "");
  const [contact, setContact] = useState(row.vendor_contact ?? "");
  const [assigned, setAssigned] = useState(row.assigned_to ?? "");
  const [qty, setQty] = useState<Record<string, string>>(() =>
    Object.fromEntries((QTY_FIELDS[row.process] ?? []).map(([k]) => [k, row[k] === null ? "" : String(row[k])])),
  );
  const [dates, setDates] = useState<Record<string, string>>(() =>
    Object.fromEntries(DATE_FIELDS.map(([k]) => [k, (row[k] as string | null) ?? ""])),
  );
  const [details, setDetails] = useState<Record<string, string>>(() => ({ ...row.details }));
  const [remarks, setRemarks] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    const body: ProcessUpdate = {};
    if (status !== row.status) body.status = status;
    if (row.service && vendor !== (row.vendor_id ? String(row.vendor_id) : "")) body.vendor_id = vendor ? Number(vendor) : null;
    if (row.service && contact !== (row.vendor_contact ?? "")) body.vendor_contact = contact || null;
    if (!row.service && assigned !== (row.assigned_to ?? "")) body.assigned_to = assigned || null;
    for (const [k] of QTY_FIELDS[row.process] ?? []) {
      const before = row[k] === null ? "" : String(row[k]);
      if (qty[k as string] !== before) (body as Record<string, unknown>)[k as string] = qty[k as string] === "" ? null : Number(qty[k as string]);
    }
    for (const [k] of DATE_FIELDS) {
      const before = (row[k] as string | null) ?? "";
      if (dates[k as string] !== before) (body as Record<string, unknown>)[k as string] = dates[k as string] || null;
    }
    const changedDetails: Record<string, string | null> = {};
    // v2.33: Paper Arrangement only asks for paper type (from the list) and quantity
    const detailKeys = row.process === "paper" ? ["paper_type_id", "required_qty"] : (DETAILS[row.process] ?? []).map(([k]) => k);
    for (const k of detailKeys) if ((details[k] ?? "") !== (row.details[k] ?? "")) changedDetails[k] = details[k] || null;
    if (Object.keys(changedDetails).length) body.details = changedDetails;
    if (remarks.trim()) body.remarks = remarks.trim();
    try {
      onSaved(await ordersService.updateProcess(order.id, row.process, body));
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  // v2.80 (Boss, 19 Dec 2026): every step shows only Start date + Completed date (paper is hidden, kept as it was)
  const showDates = DATE_FIELDS.filter(([k]) =>
    row.process === "paper" ? k === "started_on" || k === "received_on" : k === "started_on" || k === "completed_on",
  );

  return (
    <div className="mt-3 space-y-3 rounded-lg border border-slate-200 bg-white p-3">
      {error && <Alert>{error}</Alert>}
      {row.blocked_by && (
        <Alert tone="amber">You can assign the vendor now; work can start after {row.blocked_by} is finished.</Alert>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField label="Status" name={`${row.process}-status`} value={status}
          onChange={(v) => {
            setStatus(v);
            // v2.32: reaching "vendor assigned" / "sent" fills today's date, which can be changed to the real day
            if ((v === "vendor_assigned" || v === "sent") && row.service && row.process !== "paper" && !dates.sent_on) {
              setDates((p) => ({ ...p, sent_on: todayIso() }));
            }
          }}
          options={choices.map((s) => ({ value: s.key, label: s.label }))} />
        {row.service ? (
          <SelectField
            label="Vendor"
            name={`${row.process}-vendor`}
            value={vendor}
            onChange={setVendor}
            options={[{ value: "", label: vendors.length ? "— Choose —" : "— No vendors listed for this service —" }, ...vendors.map((v) => ({ value: String(v.id), label: v.name }))]}
          />
        ) : (
          <Field label="Person / team" name={`${row.process}-assigned`} value={assigned} onChange={(e) => setAssigned(e.target.value)} maxLength={160} />
        )}
        {row.service && (
          <Field label="Vendor contact (optional)" name={`${row.process}-contact`} value={contact} onChange={(e) => setContact(e.target.value)} maxLength={160} hint="Filled from the vendor list if empty." />
        )}
        {(QTY_FIELDS[row.process] ?? []).map(([k, label]) => (
          <Field key={k as string} label={label} name={`${row.process}-${k as string}`} type="number" min={0} value={qty[k as string]} onChange={(e) => setQty((p) => ({ ...p, [k as string]: e.target.value }))} />
        ))}
        {row.process === "paper" ? (
          <PaperStockFields order={order} vendorId={vendor ? Number(vendor) : null} details={details} setDetails={setDetails} />
        ) : (DETAILS[row.process] ?? []).map(([k, label]) => (
          <Field key={k} label={label} name={`${row.process}-${k}`} value={details[k] ?? ""} onChange={(e) => setDetails((p) => ({ ...p, [k]: e.target.value }))} maxLength={120} />
        ))}
        {showDates.map(([k, label]) => (
          <Field key={k as string} label={row.process === "pocklet_clipping" && k === "completed_on" ? "Final end date" : label} name={`${row.process}-${k as string}`} type="date" value={dates[k as string]}
            max={k === "expected_on" ? undefined : todayIso()}
            hint={k === "sent_on" ? "Today by default. For an old job, choose the day it actually went to the vendor." : undefined}
            onChange={(e) => setDates((p) => ({ ...p, [k as string]: e.target.value }))} />
        ))}
      </div>
      <TextAreaField label="Remarks" name={`${row.process}-remarks`} value={remarks} onChange={(e) => setRemarks(e.target.value)} maxLength={2000} rows={2} hint="Dates fill in automatically when a status is reached, unless you set them." />
      <div className="flex justify-end">
        <Button onClick={save} loading={busy}>Save {row.label.toLowerCase()}</Button>
      </div>
    </div>
  );
}

function SkipControls({ order, row, onSaved }: { order: Order; row: ProcessRow; onSaved: (d: ProductionOverview) => void }) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(fn: () => Promise<ProductionOverview>) {
    setBusy(true);
    setError(null);
    try {
      onSaved(await fn());
      setAsking(false);
      setReason("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (row.status === "not_required") {
    return (
      <div className="mt-2 pl-8">
        {error && <Alert>{error}</Alert>}
        <Button variant="ghost" loading={busy} onClick={() => run(() => ordersService.reopenProcess(order.id, row.process))}>
          <RotateCcw className="h-4 w-4" aria-hidden /> It is needed after all
        </Button>
      </div>
    );
  }
  if (!["pending", "vendor_assigned", "shortage"].includes(row.status)) return null;
  return (
    <div className="mt-2 pl-8">
      {error && <Alert>{error}</Alert>}
      {asking ? (
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-56 flex-1">
            <Field label="Why is this step not needed?" name={`${row.process}-skip`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
          </div>
          <Button variant="secondary" onClick={() => setAsking(false)}>Back</Button>
          <Button loading={busy} disabled={reason.trim().length < 3} onClick={() => run(() => ordersService.skipProcess(order.id, row.process, reason.trim()))}>
            Mark not required
          </Button>
        </div>
      ) : (
        <button className="text-xs font-medium text-slate-500 hover:text-slate-800 hover:underline" onClick={() => setAsking(true)}>
          Not required for this order?
        </button>
      )}
    </div>
  );
}

function Item({ k, v, wide }: { k: string; v: string; wide?: boolean }) {
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-xs text-slate-500">{k}</dt>
      <dd className="text-slate-900">{v}</dd>
    </div>
  );
}


// ----------------------------------------------------------------------------- v2.33: paper from the vendor's stock

function PaperStockFields({ order, vendorId, details, setDetails }: {
  order: Order; vendorId: number | null; details: Record<string, string>;
  setDetails: Dispatch<SetStateAction<Record<string, string>>>;
}) {
  const [types, setTypes] = useState<PaperType[] | null>(null);
  const [avail, setAvail] = useState<number | null>(null);
  const typeId = details.paper_type_id ? Number(details.paper_type_id) : null;
  const need = details.required_qty ? Number(details.required_qty) : 0;

  useEffect(() => {
    paperStockService.types().then(setTypes).catch(() => setTypes([]));
  }, []);
  useEffect(() => {
    setAvail(null);
    if (!vendorId || !typeId) return;
    paperStockService.available(vendorId, typeId, order.id).then((r) => setAvail(r.available)).catch(() => undefined);
  }, [vendorId, typeId, order.id]);

  const asked = [order.paper_type, order.gsm && `${order.gsm} GSM`, order.paper_size].filter(Boolean).join(" · ");
  const after = avail !== null ? avail - (Number.isFinite(need) ? need : 0) : null;
  return (
    <>
      <div className="sm:col-span-2">
        <SelectField label="Paper type" name="paper-type" value={details.paper_type_id ?? ""}
          onChange={(v) => setDetails((p) => ({ ...p, paper_type_id: v }))}
          options={[{ value: "", label: types === null ? "Loading…" : types.length ? "— Choose paper —" : "— No paper types yet (add them in Paper Stock) —" },
            ...(types ?? []).map((t) => ({ value: String(t.id), label: t.name }))]} />
        {asked && <p className="mt-1 text-xs text-slate-500">Order says: {asked}</p>}
      </div>
      <Field label="Paper quantity" name="paper-qty" type="number" min={0} step="any" value={details.required_qty ?? ""}
        onChange={(e) => setDetails((p) => ({ ...p, required_qty: e.target.value }))}
        hint="Taken from the selected vendor's paper stock when you save." />
      <div className="self-end pb-2 text-sm">
        {!vendorId || !typeId ? <span className="text-slate-400">Choose the vendor and paper to see their stock.</span>
          : avail === null ? <span className="text-slate-400">Checking stock…</span> : (
            <span>
              Vendor has <b>{fmtQty(avail)}</b>
              {need > 0 && <> · after this order <b className={cx(after !== null && after < 0 ? "text-red-600" : "text-emerald-700")}>{fmtQty(after)}</b></>}
              {after !== null && after < 0 && <span className="block text-xs text-red-600">Not enough stock — it will go below zero and the Boss and Paper team will be told.</span>}
            </span>
          )}
      </div>
    </>
  );
}
