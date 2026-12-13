"use client";

import { Pencil, Pin, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Alert, Badge, Button, Card, Field, Modal, PageHeader, Spinner, TextAreaField } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { notificationsService } from "@/services/notifications";
import type { Announcement } from "@/types";

type Draft = { title: string; body: string; is_pinned: boolean; expires: string; notify: boolean };

/** <input type="datetime-local"> value (local time) -> ISO string with offset. */
function toIso(local: string): string | null {
  if (!local) return null;
  return new Date(local).toISOString();
}

function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function AnnouncementsPage() {
  const { data, loading, error, reload } = useAsync(() => notificationsService.announcements(true));
  const [editing, setEditing] = useState<Announcement | "new" | null>(null);
  const [draft, setDraft] = useState<Draft>({ title: "", body: "", is_pinned: false, expires: "", notify: true });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  function open(a: Announcement | "new") {
    setFormError(null);
    setDraft(
      a === "new"
        ? { title: "", body: "", is_pinned: false, expires: "", notify: true }
        : { title: a.title, body: a.body, is_pinned: a.is_pinned, expires: toLocalInput(a.expires_at), notify: false },
    );
    setEditing(a);
  }

  async function save() {
    setSaving(true);
    setFormError(null);
    try {
      const common = { title: draft.title.trim(), body: draft.body.trim(), is_pinned: draft.is_pinned, expires_at: toIso(draft.expires) };
      if (editing === "new") await notificationsService.createAnnouncement({ ...common, notify_team: draft.notify });
      else if (editing) await notificationsService.updateAnnouncement(editing.id, common);
      setEditing(null);
      void reload();
    } catch (e) {
      setFormError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }

  async function remove(a: Announcement) {
    if (!window.confirm(`Remove “${a.title}”? The team will no longer see it.`)) return;
    try {
      await notificationsService.deleteAnnouncement(a.id);
      void reload();
    } catch (e) {
      setFormError(errorMessage(e));
    }
  }

  return (
    <>
      <PageHeader
        title="Announcements"
        subtitle="Messages for the whole team, shown on everyone’s dashboard"
        actions={
          <Button onClick={() => open("new")}>
            <Plus className="h-4 w-4" aria-hidden /> New announcement
          </Button>
        }
      />
      {(error || (formError && !editing)) && <Alert>{error ?? formError}</Alert>}

      {loading && !data ? (
        <Spinner />
      ) : data && data.length === 0 ? (
        <Card className="px-6 py-12 text-center text-sm text-slate-500">No announcements yet.</Card>
      ) : (
        <div className="space-y-3">
          {data?.map((a) => (
            <Card key={a.id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {a.is_pinned && <Pin className="h-4 w-4 text-amber-500" aria-label="Pinned" />}
                    <h2 className="font-semibold text-slate-900">{a.title}</h2>
                    {a.is_active ? <Badge tone="green">Visible</Badge> : <Badge tone="slate">Expired</Badge>}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    Posted {formatDateTime(a.published_at)}
                    {a.expires_at && ` · ${a.is_active ? "expires" : "expired"} ${formatDateTime(a.expires_at)}`}
                  </p>
                </div>
                <div className="flex gap-1">
                  <Button variant="ghost" onClick={() => open(a)} aria-label="Edit">
                    <Pencil className="h-4 w-4" />
                  </Button>
                  <Button variant="ghost" onClick={() => void remove(a)} aria-label="Remove" className="text-red-600">
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
              <p className="mt-3 whitespace-pre-wrap text-sm text-slate-700">{a.body}</p>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={!!editing}
        size="lg"
        title={editing === "new" ? "New announcement" : "Edit announcement"}
        onClose={() => setEditing(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Cancel
            </Button>
            <Button loading={saving} disabled={draft.title.trim().length < 3 || !draft.body.trim()} onClick={() => void save()}>
              {editing === "new" ? "Publish" : "Save"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {formError && <Alert>{formError}</Alert>}
          <Field label="Title" name="ann_title" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} maxLength={200} placeholder="e.g. Office closed on Monday for Diwali" autoFocus />
          <TextAreaField label="Message" name="ann_body" value={draft.body} onChange={(e) => setDraft({ ...draft, body: e.target.value })} rows={6} maxLength={10000} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Hide automatically after (optional)"
              name="ann_expires"
              type="datetime-local"
              value={draft.expires}
              onChange={(e) => setDraft({ ...draft, expires: e.target.value })}
            />
            <div className="space-y-2 pt-6 text-sm text-slate-700">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={draft.is_pinned} onChange={(e) => setDraft({ ...draft, is_pinned: e.target.checked })} />
                Pin to the top
              </label>
              {editing === "new" && (
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={draft.notify} onChange={(e) => setDraft({ ...draft, notify: e.target.checked })} />
                  Notify the team
                </label>
              )}
            </div>
          </div>
        </div>
      </Modal>
    </>
  );
}
