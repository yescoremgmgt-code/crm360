"use client";

import { Download, FileVideo, FolderOpen, Search } from "lucide-react";
import { useEffect, useState } from "react";

import { formatSize } from "@/components/AttachmentsSection";
import { Alert, Button, Modal, Spinner, cx } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { DriveShare } from "@/types";

/** v2.21: My Drive files in a task chat — the picker, and the card shown in a message. */
export interface PickedDriveFile { id: number; name: string; size_bytes: number; content_type: string; created_at?: string }

export function DrivePicker({ taskId, picked, onClose, onPick, source, note }: {
  taskId?: number; picked: PickedDriveFile[]; onClose: () => void; onPick: (files: PickedDriveFile[]) => void;
  source?: string; note?: string; // v2.30: group chats use their own picker
}) {
  const [q, setQ] = useState("");
  const [files, setFiles] = useState<PickedDriveFile[] | null>(null);
  const [sel, setSel] = useState<PickedDriveFile[]>(picked);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      api<PickedDriveFile[]>(`${source ?? `/tasks/${taskId}/drive-picker`}${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`)
        .then(setFiles).catch((e) => setError(errorMessage(e)));
    }, 250);
    return () => clearTimeout(t);
  }, [taskId, source, q]);

  const toggle = (f: PickedDriveFile) =>
    setSel((s) => (s.some((x) => x.id === f.id) ? s.filter((x) => x.id !== f.id) : s.length >= 10 ? s : [...s, f]));

  return (
    <Modal open title="Share from My Drive" onClose={onClose}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={sel.length === 0} onClick={() => onPick(sel)}>Add {sel.length || ""} {sel.length === 1 ? "file" : "files"}</Button></>}>
      <p className="mb-3 text-sm text-slate-600">
        {note ?? "Everyone in this task's chat will be able to open and download these files. The file isn't copied, and the rest of your Drive stays private."}
      </p>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <div className="relative mb-3">
        <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search your Drive" aria-label="Search your Drive"
          className="w-full rounded-lg border border-slate-300 py-2 pl-8 pr-3 text-sm" />
      </div>
      {!files ? <Spinner /> : files.length === 0 ? (
        <p className="py-4 text-center text-sm text-slate-500">{q ? "No files match." : "Your Drive is empty. Upload the file in My Drive first."}</p>
      ) : (
        <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-200">
          {files.map((f) => {
            const on = sel.some((x) => x.id === f.id);
            return (
              <li key={f.id}>
                <label className={cx("flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-slate-50", on && "bg-navy-50")}>
                  <input type="checkbox" checked={on} onChange={() => toggle(f)} />
                  <span className="min-w-0 flex-1 truncate" title={f.name}>{f.name}</span>
                  <span className="shrink-0 text-xs text-slate-500">{formatSize(f.size_bytes)}</span>
                </label>
              </li>
            );
          })}
        </ul>
      )}
      {sel.length >= 10 && <p className="mt-2 text-xs text-amber-700">Up to 10 files per message.</p>}
    </Modal>
  );
}

export function DriveShareCard({ taskId, file, mine }: { taskId: number; file: DriveShare; mine: boolean }) {
  const [open, setOpen] = useState(false);
  const url = `/api/tasks/${taskId}/drive-files/${file.id}/content`;
  const kind = file.content_type.startsWith("video/") ? "video" : file.content_type.startsWith("audio/") ? "audio"
    : file.content_type.startsWith("image/") ? "image" : "file";
  const box = cx("w-full max-w-xs rounded-lg px-2.5 py-2 text-xs", mine ? "bg-white/10" : "bg-white ring-1 ring-slate-200");

  if (!file.available) {
    return (
      <div className={box}>
        <p className="flex items-center gap-1.5 truncate opacity-70"><FolderOpen className="h-3.5 w-3.5 shrink-0" aria-hidden /> {file.name}</p>
        <p className="mt-0.5 italic opacity-60">File removed by owner</p>
      </div>
    );
  }
  return (
    <div className={box}>
      <p className="flex items-center gap-1.5">
        {kind === "video" ? <FileVideo className="h-3.5 w-3.5 shrink-0" aria-hidden /> : <FolderOpen className="h-3.5 w-3.5 shrink-0" aria-hidden />}
        <span className="truncate font-medium" title={file.name}>{file.name}</span>
      </p>
      <p className="mt-0.5 opacity-70">{formatSize(file.size_bytes)} · from My Drive</p>
      {open && file.playable && (
        <div className="mt-2 overflow-hidden rounded-md bg-black/5">
          {kind === "video" ? (
            <video src={`${url}?inline=true`} controls preload="metadata" className="max-h-72 w-full bg-black" />
          ) : kind === "audio" ? (
            <audio src={`${url}?inline=true`} controls preload="metadata" className="w-full" />
          ) : kind === "image" ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={`${url}?inline=true`} alt={file.name} className="max-h-72 w-full object-contain" />
          ) : (
            <a href={`${url}?inline=true`} target="_blank" rel="noreferrer" className="block p-2 underline">Open in a new tab</a>
          )}
        </div>
      )}
      <div className="mt-1.5 flex gap-3">
        {file.playable && (
          <button type="button" onClick={() => setOpen((o) => !o)} className="font-medium underline underline-offset-2">
            {open ? "Hide" : kind === "video" || kind === "audio" ? "Play" : "View"}
          </button>
        )}
        <a href={url} className="inline-flex items-center gap-1 font-medium underline underline-offset-2">
          <Download className="h-3 w-3" aria-hidden /> Download
        </a>
      </div>
    </div>
  );
}
