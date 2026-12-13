"use client";

import { CheckCircle2, Clapperboard, ExternalLink, ImageIcon, Send, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Lightbox } from "@/components/Lightbox";
import { Alert, Button, Card, Field, Modal, SelectField, Spinner, cx } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/taskMeta";
import { marketingService, type MkClientJobs, type MkJob } from "@/services/marketing";

/** v2.46: client-approved designs and videos for this client — ready to post and posted. */
export function CreativePanel({ clientId, onChanged }: { clientId: number; onChanged?: () => void }) {
  const [data, setData] = useState<MkClientJobs | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<MkJob | null>(null);
  const [posting, setPosting] = useState<MkJob | null>(null);
  const [show, setShow] = useState<"ready" | "posted" | "in_progress">("ready");

  const load = useCallback(() => {
    marketingService.clientJobs(clientId).then((d) => { setData(d); setError(null); }).catch((e) => setError(errorMessage(e)));
  }, [clientId]);
  useEffect(load, [load]);

  if (!data) return error ? <Alert>{error}</Alert> : <Spinner />;
  const list = data[show];
  const undo = async (j: MkJob) => {
    if (!window.confirm(`Undo "posted" for ${j.title}?`)) return;
    try { setData(await marketingService.unpost(clientId, j.id)); onChanged?.(); } catch (e) { setError(errorMessage(e)); }
  };

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {([["Client approved", data.counts.approved, "text-slate-900"], ["Posted", data.counts.posted, "text-emerald-700"],
          ["Left to post", data.counts.left, data.counts.left ? "text-amber-700" : "text-slate-900"],
          ["In progress", data.counts.in_progress, "text-sky-700"]] as const).map(([l, n, c]) => (
          <Card key={l} className="p-3">
            <div className="text-xs text-slate-500">{l}</div>
            <div className={cx("text-2xl font-bold tabular-nums", c)}>{n}</div>
          </Card>
        ))}
      </div>
      <div className="flex gap-1 rounded-lg bg-slate-100 p-1 sm:w-fit">
        {([["ready", `Ready to post (${data.counts.left})`], ["posted", `Posted (${data.counts.posted})`],
          ["in_progress", `In progress (${data.counts.in_progress})`]] as const).map(([v, l]) => (
          <button key={v} onClick={() => setShow(v)}
            className={cx("flex-1 rounded-md px-3 py-1.5 text-sm sm:flex-none", show === v ? "bg-white font-medium text-slate-900 shadow-xs" : "text-slate-600")}>{l}</button>
        ))}
      </div>
      {list.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
          {show === "ready" ? "Nothing waiting to be posted. Client-approved designs and videos appear here." : "Nothing here."}
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {list.map((j) => {
            const img = j.files.find((f) => f.content_type.startsWith("image/") && f.inline);
            const vid = j.files.find((f) => f.content_type.startsWith("video/") && f.inline);
            return (
              <Card key={j.id} className="overflow-hidden p-0">
                <button onClick={() => j.files.length && setView(j)} className="relative block aspect-square w-full bg-slate-100" aria-label="View">
                  {img ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={img.url} alt={j.title} className="h-full w-full object-cover" />
                  ) : vid ? (
                    // eslint-disable-next-line jsx-a11y/media-has-caption
                    <video src={vid.url} preload="metadata" muted className="h-full w-full object-cover" />
                  ) : (
                    <span className="flex h-full items-center justify-center text-slate-400">
                      {j.kind === "video" ? <Clapperboard className="h-10 w-10" /> : <ImageIcon className="h-10 w-10" />}
                    </span>
                  )}
                  {j.files.length > 1 && <span className="absolute right-2 top-2 rounded bg-black/60 px-1.5 py-0.5 text-[11px] text-white">{j.files.length} files</span>}
                  {vid && !img && <span className="absolute left-2 top-2 rounded bg-black/60 px-1.5 py-0.5 text-[11px] text-white">Video</span>}
                </button>
                <div className="space-y-1 p-3 text-sm">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate font-medium text-slate-900" title={j.title}>{j.title}</div>
                      <div className="text-xs text-slate-500">{j.category_label}{(j.posts ?? 1) > 1 ? ` (${j.posts} slides = ${j.posts} posts)` : ""} · {formatDate(j.job_date)} · {j.editor}</div>
                    </div>
                    <span className="shrink-0 text-[10px] font-mono text-slate-400">{j.code}</span>
                  </div>
                  {show === "in_progress" && <div className="text-xs text-sky-700">{j.status_label}</div>}
                  {(j.internal_rejections + j.client_rejections) > 0 && (
                    <div className="text-[11px] text-red-600">Sent back {j.internal_rejections}× by assignee, {j.client_rejections}× by client</div>
                  )}
                  {j.posted_on && (
                    <div className="flex items-center gap-1 text-xs text-emerald-700">
                      <CheckCircle2 className="h-3.5 w-3.5" />Posted {formatDate(j.posted_on)}{j.posted_platform ? ` · ${j.posted_platform}` : ""}
                      {j.posted_link && <a href={j.posted_link} target="_blank" rel="noreferrer" className="ml-1 inline-flex items-center hover:underline">open<ExternalLink className="ml-0.5 h-3 w-3" /></a>}
                    </div>
                  )}
                  {show === "ready" && data.can_post && (
                    <Button className="mt-1 w-full" onClick={() => setPosting(j)}><Send className="mr-1 h-4 w-4" />Mark posted</Button>
                  )}
                  {show === "posted" && data.can_post && (
                    <button onClick={() => void undo(j)} className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"><Undo2 className="h-3 w-3" />Undo posted</button>
                  )}
                </div>
              </Card>
            );
          })}
        </div>
      )}
      {show === "ready" && !data.can_post && data.counts.left > 0 && (
        <p className="text-xs text-slate-500">The client&apos;s Posts &amp; Reels handler (or the Boss) marks these posted.</p>
      )}
      {view && <Lightbox items={view.files} title={view.title} onClose={() => setView(null)} />}
      {posting && <PostDialog clientId={clientId} job={posting} platforms={data.platforms} onClose={() => setPosting(null)}
        onSaved={(d) => { setData(d); setPosting(null); onChanged?.(); }} />}
    </div>
  );
}

function PostDialog({ clientId, job, platforms, onClose, onSaved }: {
  clientId: number; job: MkJob; platforms: string[]; onClose: () => void; onSaved: (d: MkClientJobs) => void;
}) {
  const today = new Date().toLocaleDateString("en-CA");
  const [date, setDate] = useState(today);
  const [platform, setPlatform] = useState(platforms[0] ?? "");
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    setBusy(true); setError(null);
    try { onSaved(await marketingService.markPosted(clientId, job.id, { posted_on: date, platform: platform || null, link: link || null })); }
    catch (e) { setError(errorMessage(e)); setBusy(false); }
  };
  return (
    <Modal open title={`Mark posted — ${job.title}`} onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={() => void go()}>Mark posted</Button></>}>
      <div className="space-y-3">
        {error && <Alert>{error}</Alert>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Posted on" name="po-date" type="date" max={today} value={date} onChange={(e) => setDate(e.target.value)} />
          <SelectField label="Platform" name="po-plat" value={platform} onChange={setPlatform}
            options={[{ value: "", label: "—" }, ...platforms.map((p) => ({ value: p, label: p }))]} />
        </div>
        <Field label="Post link (optional)" name="po-link" value={link} onChange={(e) => setLink(e.target.value)} maxLength={500} placeholder="https://instagram.com/p/…" />
        <p className="text-xs text-slate-500">It also counts in the client&apos;s monthly plan as work done.</p>
      </div>
    </Modal>
  );
}
