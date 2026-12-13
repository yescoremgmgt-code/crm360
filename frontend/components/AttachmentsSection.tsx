"use client";

import { Download, FileImage, FileSpreadsheet, FileText, Paperclip, Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { Alert, Badge, Button, Card, cx, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { tasksService } from "@/services/tasks";
import type { Attachment, AttachmentCategory, Task } from "@/types";

export const ACCEPT = ".pdf,.png,.jpg,.jpeg,.gif,.webp,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.csv,.txt";
export const MAX_MB = 15;

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function FileIcon({ type }: { type: string }) {
  const Icon = type.startsWith("image/") ? FileImage : type.includes("sheet") || type.includes("excel") || type === "text/csv" ? FileSpreadsheet : FileText;
  return <Icon className="h-5 w-5 shrink-0 text-navy-400" aria-hidden />;
}

export function AttachmentsSection({ task, isAdmin, onChanged }: { task: Task; isAdmin: boolean; onChanged: () => void }) {
  const { user } = useAuth();
  const [items, setItems] = useState<Attachment[] | null>(null);
  const [category, setCategory] = useState<AttachmentCategory>("general");
  const [uploading, setUploading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const closed = task.status === "completed" || task.status === "cancelled";
  const canUpload = !task.archived_at && (isAdmin || !closed);

  const load = useCallback(() => {
    tasksService.attachments(task.id).then(setItems).catch((e) => setError(errorMessage(e)));
  }, [task.id]);
  useEffect(load, [load]);

  async function uploadFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setError(null);
    const problems: string[] = [];
    for (const file of Array.from(files)) {
      if (file.size > MAX_MB * 1024 * 1024) {
        problems.push(`${file.name}: larger than ${MAX_MB} MB`);
        continue;
      }
      setUploading(file.name);
      try {
        await tasksService.upload(task.id, file, category);
      } catch (e) {
        problems.push(`${file.name}: ${errorMessage(e)}`);
      }
    }
    setUploading(null);
    if (input.current) input.current.value = "";
    if (problems.length) setError(problems.join(" · "));
    load();
    onChanged();
  }

  async function remove(a: Attachment) {
    if (!window.confirm(`Remove ${a.original_filename}? It stays in the audit history.`)) return;
    try {
      await tasksService.deleteAttachment(a.id);
      load();
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Paperclip className="h-4 w-4 text-slate-400" aria-hidden /> Attachments
        </h2>
        {canUpload && (
          <div className="flex items-center gap-2">
            <select
              aria-label="File type"
              value={category}
              onChange={(e) => setCategory(e.target.value as AttachmentCategory)}
              className="rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm text-slate-700"
            >
              <option value="general">General file</option>
              <option value="result">Result evidence</option>
            </select>
            <Button variant="secondary" loading={!!uploading} onClick={() => input.current?.click()}>
              <Upload className="h-4 w-4" aria-hidden /> Upload
            </Button>
            <input ref={input} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => void uploadFiles(e.target.files)} />
          </div>
        )}
      </div>
      {uploading && <p className="mt-2 text-xs text-slate-500">Uploading {uploading}…</p>}
      {error && (
        <div className="mt-3">
          <Alert>{error}</Alert>
        </div>
      )}

      {!items ? (
        <Spinner />
      ) : items.length === 0 ? (
        <p className="mt-2 text-sm text-slate-500">
          No files yet.{canUpload ? ` PDF, images, Word, Excel, PowerPoint, CSV or TXT up to ${MAX_MB} MB.` : ""}
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-slate-100">
          {items.map((a) => (
            <li key={a.id} className="flex items-center gap-3 py-2.5">
              <FileIcon type={a.content_type} />
              <div className="min-w-0 flex-1">
                <a href={a.download_url} className="block truncate text-sm font-medium text-slate-900 hover:text-navy-700 hover:underline">
                  {a.original_filename}
                </a>
                <div className="flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
                  <span>{formatSize(a.size_bytes)}</span>
                  <span>·</span>
                  <span>
                    {a.uploaded_by.full_name}, {timeAgo(a.created_at)}
                  </span>
                  {a.category === "result" && <Badge tone="green">Result evidence</Badge>}
                </div>
              </div>
              <a href={a.download_url} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100" title="Download" aria-label={`Download ${a.original_filename}`}>
                <Download className="h-4 w-4" />
              </a>
              {(isAdmin || (canUpload && a.uploaded_by.id === user?.id)) && (
                <button onClick={() => void remove(a)} className={cx("rounded-md p-1.5 text-red-500 hover:bg-red-50")} title="Remove" aria-label={`Remove ${a.original_filename}`}>
                  <Trash2 className="h-4 w-4" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
