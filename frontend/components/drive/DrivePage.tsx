"use client";

import {
  ArrowLeft, Download, Eye, File as FileIcon, FileImage, FileVideo, Folder, FolderInput, FolderPlus, Pencil, RotateCcw,
  Search, Trash2, Upload, X,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { Alert, Button, Card, Modal, PageHeader, SelectField, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bytes, driveService, type DriveFile, type DriveFolder, type DriveListing } from "@/services/driveVault";

interface Uploading { key: string; name: string; size: number; sent: number; error?: string; done?: boolean; ctrl: AbortController }

/** v2.17: My Drive. With ?owner=<id> the Boss views someone else's drive (read-only). */
export function DrivePage({ base }: { base: string }) {
  const params = useSearchParams();
  const ownerParam = Number(params.get("owner")) || null;
  const [folderId, setFolderId] = useState<number | null>(null);
  const [trash, setTrash] = useState(false);
  const [q, setQ] = useState("");
  const [data, setData] = useState<DriveListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ups, setUps] = useState<Uploading[]>([]);
  const [rename, setRename] = useState<{ kind: "file" | "folder"; id: number; name: string } | null>(null);
  const [move, setMove] = useState<{ kind: "file" | "folder"; id: number; name: string } | null>(null);
  const [moveTo, setMoveTo] = useState("");
  const [folders, setFolders] = useState<{ id: number; path: string }[]>([]);
  const [newFolder, setNewFolder] = useState<string | null>(null);
  const [preview, setPreview] = useState<DriveFile | null>(null);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    driveService.list({ folder_id: trash || q.trim() ? null : folderId, owner_id: ownerParam, q: q.trim() || undefined, trash })
      .then((d) => { setData(d); setError(null); })
      .catch((e) => setError(errorMessage(e)));
  }, [folderId, ownerParam, q, trash]);
  useEffect(() => {
    const t = setTimeout(load, q ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, q]);

  const own = data?.own ?? !ownerParam;

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      load();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  function startUploads(files: FileList | File[]) {
    const list = Array.from(files);
    const target = folderId;
    for (const f of list) {
      const u: Uploading = { key: `${Date.now()}-${Math.random()}`, name: f.name, size: f.size, sent: 0, ctrl: new AbortController() };
      setUps((p) => [...p, u]);
      driveService.upload(f, target, (sent) => setUps((p) => p.map((x) => (x.key === u.key ? { ...x, sent } : x))), u.ctrl.signal)
        .then(() => {
          setUps((p) => p.map((x) => (x.key === u.key ? { ...x, sent: x.size, done: true } : x)));
          load();
          setTimeout(() => setUps((p) => p.filter((x) => x.key !== u.key)), 4000);
        })
        .catch((e) => setUps((p) => p.map((x) => (x.key === u.key ? { ...x, error: errorMessage(e) } : x))));
    }
  }

  // Warn before leaving while an upload is running
  useEffect(() => {
    const busy = ups.some((u) => !u.done && !u.error);
    const h = (e: BeforeUnloadEvent) => { if (busy) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [ups]);

  if (error && !data) return <Alert>{error}</Alert>;
  if (!data) return <Spinner />;

  const u = data.usage;
  const pct = u.quota_bytes > 0 ? Math.min(100, Math.round((u.used_bytes / u.quota_bytes) * 100)) : 100;

  return (
    <div
      onDragOver={(e) => { if (own && !trash) { e.preventDefault(); setDragging(true); } }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => { e.preventDefault(); setDragging(false); if (own && !trash && e.dataTransfer.files.length) startUploads(e.dataTransfer.files); }}
    >
      <PageHeader
        title={own ? "My Drive" : `${data.owner.full_name}'s drive`}
        subtitle={own ? "Your own files — available wherever you log in." : "View only. Opening someone's drive is recorded in the Activity Log."}
        actions={own && !trash ? (
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => setNewFolder("")}><FolderPlus className="mr-1 h-4 w-4" aria-hidden /> New folder</Button>
            <Button onClick={() => input.current?.click()}><Upload className="mr-1 h-4 w-4" aria-hidden /> Upload</Button>
            <input ref={input} type="file" multiple hidden onChange={(e) => { if (e.target.files) startUploads(e.target.files); e.target.value = ""; }} />
          </div>
        ) : undefined}
      />

      {!own && (
        <Link href={`${base}/drive-vault`} className="mb-3 inline-flex items-center gap-1 text-sm text-navy-700 hover:underline">
          <ArrowLeft className="h-4 w-4" aria-hidden /> Drive &amp; Vault access
        </Link>
      )}

      <Card className="mb-4 p-4">
        <div className="mb-1 flex flex-wrap justify-between gap-2 text-sm">
          <span className="text-slate-700"><b>{bytes(u.used_bytes)}</b> of {bytes(u.quota_bytes)} used</span>
          {u.trash_bytes > 0 && <span className="text-slate-500">{bytes(u.trash_bytes)} in Trash (still counts until emptied)</span>}
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-slate-100">
          <div className={`h-full ${pct > 90 ? "bg-red-500" : pct > 75 ? "bg-amber-500" : "bg-navy-700"}`} style={{ width: `${pct}%` }} />
        </div>
      </Card>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative min-w-[14rem] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search files and folders"
            className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm" />
        </div>
        <Button variant={trash ? "primary" : "secondary"} onClick={() => { setTrash(!trash); setQ(""); }}>
          <Trash2 className="mr-1 h-4 w-4" aria-hidden /> {trash ? "Back to files" : "Trash"}
        </Button>
        {trash && own && (data.files.length > 0 || data.folders.length > 0) && (
          <Button variant="danger" onClick={() => { if (confirm("Delete everything in Trash for good? This can't be undone.")) void act(() => driveService.emptyTrash()); }}>
            Empty Trash
          </Button>
        )}
      </div>

      {!trash && !q && (
        <nav className="mb-3 flex flex-wrap items-center gap-1 text-sm">
          <button type="button" className="text-navy-700 hover:underline" onClick={() => setFolderId(null)}>{own ? "My Drive" : data.owner.full_name}</button>
          {data.breadcrumb.map((c) => (
            <span key={c.id} className="flex items-center gap-1">
              <span className="text-slate-400">/</span>
              <button type="button" className="text-navy-700 hover:underline" onClick={() => setFolderId(c.id)}>{c.name}</button>
            </span>
          ))}
        </nav>
      )}
      {trash && <p className="mb-3 text-sm text-slate-500">Items in Trash are deleted for good after {data.trash_days} days.</p>}
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}

      {ups.length > 0 && (
        <Card className="mb-4 divide-y divide-slate-100">
          {ups.map((x) => (
            <div key={x.key} className="flex items-center gap-3 p-3 text-sm">
              <Upload className="h-4 w-4 text-slate-400" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium text-slate-800">{x.name}</p>
                {x.error ? <p className="text-red-600">{x.error}</p> : (
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
                    <div className="h-full bg-navy-700 transition-all" style={{ width: `${x.size ? Math.round((x.sent / x.size) * 100) : 100}%` }} />
                  </div>
                )}
              </div>
              <span className="w-32 text-right text-xs text-slate-500">
                {x.done ? "Done" : x.error ? "" : `${bytes(x.sent)} / ${bytes(x.size)}`}
              </span>
              {!x.done && (
                <button type="button" title="Cancel" onClick={() => { x.ctrl.abort(); setUps((p) => p.filter((y) => y.key !== x.key)); }}>
                  <X className="h-4 w-4 text-slate-400" aria-hidden />
                </button>
              )}
            </div>
          ))}
        </Card>
      )}

      <Card className={`overflow-hidden ${dragging ? "ring-2 ring-navy-500" : ""}`}>
        {data.folders.length === 0 && data.files.length === 0 ? (
          <p className="p-10 text-center text-sm text-slate-500">
            {trash ? "Trash is empty." : q ? "Nothing found." : own ? "Empty. Upload files or drag them here." : "Nothing here."}
          </p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {data.folders.map((f) => (
              <Row key={`d${f.id}`} icon={<Folder className="h-5 w-5 text-amber-500" aria-hidden />} name={f.name}
                sub={trash && f.deleted_at ? `Deleted ${formatDateTime(f.deleted_at)}` : "Folder"}
                onOpen={trash ? undefined : () => { setQ(""); setFolderId(f.id); }}
                actions={own ? (trash ? (
                  <>
                    <IconBtn label="Restore" onClick={() => void act(() => driveService.restore({ folder_id: f.id }))}><RotateCcw className="h-4 w-4" /></IconBtn>
                    <IconBtn label="Delete for good" danger onClick={() => { if (confirm(`Delete "${f.name}" and everything in it for good?`)) void act(() => driveService.deleteForever({ folder_id: f.id })); }}><Trash2 className="h-4 w-4" /></IconBtn>
                  </>
                ) : (
                  <>
                    <IconBtn label="Rename" onClick={() => setRename({ kind: "folder", id: f.id, name: f.name })}><Pencil className="h-4 w-4" /></IconBtn>
                    <IconBtn label="Move" onClick={() => openMove("folder", f)}><FolderInput className="h-4 w-4" /></IconBtn>
                    <IconBtn label="Move to Trash" danger onClick={() => void act(() => driveService.trash({ folder_id: f.id }))}><Trash2 className="h-4 w-4" /></IconBtn>
                  </>
                )) : null}
              />
            ))}
            {data.files.map((f) => (
              <Row key={`f${f.id}`} icon={fileIcon(f)} name={f.name}
                sub={`${bytes(f.size_bytes)} · ${trash && f.deleted_at ? `deleted ${formatDateTime(f.deleted_at)}` : formatDateTime(f.updated_at)}`}
                onOpen={!trash && f.preview ? () => setPreview(f) : undefined}
                actions={
                  <>
                    {!trash && f.preview && <IconBtn label="Preview" onClick={() => setPreview(f)}><Eye className="h-4 w-4" /></IconBtn>}
                    {!trash && <a href={driveService.fileUrl(f.id)} download title="Download" className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"><Download className="h-4 w-4" /></a>}
                    {own && (trash ? (
                      <>
                        <IconBtn label="Restore" onClick={() => void act(() => driveService.restore({ file_id: f.id }))}><RotateCcw className="h-4 w-4" /></IconBtn>
                        <IconBtn label="Delete for good" danger onClick={() => { if (confirm(`Delete "${f.name}" for good?`)) void act(() => driveService.deleteForever({ file_id: f.id })); }}><Trash2 className="h-4 w-4" /></IconBtn>
                      </>
                    ) : (
                      <>
                        <IconBtn label="Rename" onClick={() => setRename({ kind: "file", id: f.id, name: f.name })}><Pencil className="h-4 w-4" /></IconBtn>
                        <IconBtn label="Move" onClick={() => openMove("file", f)}><FolderInput className="h-4 w-4" /></IconBtn>
                        <IconBtn label="Move to Trash" danger onClick={() => void act(() => driveService.trash({ file_id: f.id }))}><Trash2 className="h-4 w-4" /></IconBtn>
                      </>
                    ))}
                  </>
                }
              />
            ))}
          </ul>
        )}
      </Card>

      {newFolder !== null && (
        <Modal open title="New folder" onClose={() => setNewFolder(null)}
          footer={<>
            <Button variant="ghost" onClick={() => setNewFolder(null)}>Cancel</Button>
            <Button disabled={!newFolder.trim()} onClick={() => void act(async () => { await driveService.newFolder(newFolder.trim(), folderId); setNewFolder(null); })}>Create</Button>
          </>}>
          <input autoFocus value={newFolder} onChange={(e) => setNewFolder(e.target.value)} maxLength={120}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" placeholder="Folder name" />
        </Modal>
      )}
      {rename && (
        <Modal open title={`Rename ${rename.kind}`} onClose={() => setRename(null)}
          footer={<>
            <Button variant="ghost" onClick={() => setRename(null)}>Cancel</Button>
            <Button disabled={!rename.name.trim()} onClick={() => void act(async () => {
              if (rename.kind === "file") await driveService.renameFile(rename.id, rename.name.trim());
              else await driveService.renameFolder(rename.id, rename.name.trim());
              setRename(null);
            })}>Save</Button>
          </>}>
          <input autoFocus value={rename.name} onChange={(e) => setRename({ ...rename, name: e.target.value })} maxLength={255}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
        </Modal>
      )}
      {move && (
        <Modal open title={`Move "${move.name}"`} onClose={() => setMove(null)}
          footer={<>
            <Button variant="ghost" onClick={() => setMove(null)}>Cancel</Button>
            <Button onClick={() => void act(async () => {
              const t = moveTo ? Number(moveTo) : null;
              if (move.kind === "file") await driveService.moveFile(move.id, t);
              else await driveService.moveFolder(move.id, t);
              setMove(null);
            })}>Move here</Button>
          </>}>
          <SelectField label="Move to" name="move-to" value={moveTo} onChange={setMoveTo}
            options={[{ value: "", label: "My Drive (top)" }, ...folders.filter((f) => !(move.kind === "folder" && f.id === move.id))
              .map((f) => ({ value: String(f.id), label: f.path }))]} />
        </Modal>
      )}
      {preview && (
        <Modal open title={preview.name} onClose={() => setPreview(null)}
          footer={<a href={driveService.fileUrl(preview.id)} download><Button><Download className="mr-1 h-4 w-4" aria-hidden /> Download</Button></a>}>
          <PreviewBody f={preview} />
        </Modal>
      )}
    </div>
  );

  function openMove(kind: "file" | "folder", item: DriveFile | DriveFolder) {
    setMoveTo("");
    setMove({ kind, id: item.id, name: item.name });
    driveService.allFolders().then(setFolders).catch(() => setFolders([]));
  }
}

function PreviewBody({ f }: { f: DriveFile }) {
  const src = driveService.fileUrl(f.id, true);
  if (f.content_type.startsWith("image/")) return <img src={src} alt={f.name} className="max-h-[70vh] w-full object-contain" />;
  if (f.content_type.startsWith("video/")) return <video src={src} controls className="max-h-[70vh] w-full" />;
  if (f.content_type.startsWith("audio/")) return <audio src={src} controls className="w-full" />;
  if (f.content_type === "application/pdf") {
    return <p className="text-sm text-slate-600">PDFs open in a new tab: <a className="text-navy-700 underline" href={src} target="_blank" rel="noreferrer">open {f.name}</a>.</p>;
  }
  return <p className="text-sm text-slate-600">No preview for this file. Download it to open.</p>;
}

function fileIcon(f: DriveFile) {
  if (f.content_type.startsWith("image/")) return <FileImage className="h-5 w-5 text-emerald-600" aria-hidden />;
  if (f.content_type.startsWith("video/")) return <FileVideo className="h-5 w-5 text-purple-600" aria-hidden />;
  return <FileIcon className="h-5 w-5 text-slate-400" aria-hidden />;
}

function Row({ icon, name, sub, onOpen, actions }: { icon: ReactNode; name: string; sub: string; onOpen?: () => void; actions: ReactNode }) {
  return (
    <li className="flex items-center gap-3 px-4 py-2.5 hover:bg-slate-50">
      {icon}
      <button type="button" disabled={!onOpen} onClick={onOpen} className="min-w-0 flex-1 text-left disabled:cursor-default">
        <p className="truncate text-sm font-medium text-slate-900">{name}</p>
        <p className="truncate text-xs text-slate-500">{sub}</p>
      </button>
      <div className="flex shrink-0 items-center gap-0.5">{actions}</div>
    </li>
  );
}

function IconBtn({ label, onClick, danger, children }: { label: string; onClick: () => void; danger?: boolean; children: ReactNode }) {
  return (
    <button type="button" title={label} aria-label={label} onClick={onClick}
      className={`rounded-md p-1.5 ${danger ? "text-red-600 hover:bg-red-50" : "text-slate-500 hover:bg-slate-100"}`}>
      {children}
    </button>
  );
}
