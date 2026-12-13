"use client";

import type { RefObject } from "react";
import { CheckCheck, CornerUpLeft, FolderOpen, History, Loader2, MessageSquare, Paperclip, Pencil, Search, Send, Trash2, Wifi, WifiOff, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { VoiceBox } from "@/components/VoiceBox";
import { ACCEPT, formatSize, MAX_MB } from "@/components/AttachmentsSection";
import { useAuth } from "@/components/AuthProvider";
import { DrivePicker, DriveShareCard, type PickedDriveFile } from "@/components/ChatDriveFiles";
import { VoiceButton } from "@/components/VoiceButton";
import { Alert, Avatar, Button, Card, cx, Modal } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime, timeAgo } from "@/lib/format";
import { useRealtime, useRealtimeStatus } from "@/lib/realtime";
import { appendText, useDictation } from "@/lib/useDictation";
import { conversationsService } from "@/services/conversations";
import { tasksService } from "@/services/tasks";
import type { Attachment, Message, ReadState, Revision, SearchHit, Task } from "@/types";

const EDIT_WINDOW_MS = 24 * 3600 * 1000;
const POLL_MS = 6000;

function dayLabel(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return "Today";
  if (d.toDateString() === yesterday.toDateString()) return "Yesterday";
  return d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

function timeOnly(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

export function Conversation({ task, isAdmin }: { task: Task; isAdmin: boolean }) {
  const { user } = useAuth();
  const status = useRealtimeStatus();
  const [messages, setMessages] = useState<Message[]>([]);
  const [reads, setReads] = useState<ReadState[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [files, setFiles] = useState<Attachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [driveFiles, setDriveFiles] = useState<PickedDriveFile[]>([]); // v2.21
  const [picking, setPicking] = useState(false);
  const [sending, setSending] = useState(false);
  const [editing, setEditing] = useState<Message | null>(null);
  const [history, setHistory] = useState<{ msg: Message; items: Revision[] } | null>(null);

  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [highlight, setHighlight] = useState<number | null>(null);

  const listRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const lastReadSent = useRef(0);
  const stickToBottom = useRef(true);

  const readOnly = !!task.archived_at;
  const lastId = messages.length ? messages[messages.length - 1].id : 0;

  // ------------------------------------------------------------------ loading

  const merge = useCallback((incoming: Message[]) => {
    setMessages((prev) => {
      const map = new Map(prev.map((m) => [m.id, m]));
      incoming.forEach((m) => map.set(m.id, m));
      return [...map.values()].sort((a, b) => a.id - b.id);
    });
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    conversationsService
      .thread(task.id)
      .then((t) => {
        if (!active) return;
        setMessages(t.items);
        setReads(t.reads);
        setHasMore(t.has_more);
      })
      .catch((e) => active && setError(errorMessage(e)))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [task.id]);

  async function loadOlder() {
    if (!messages.length) return;
    setLoadingOlder(true);
    const el = listRef.current;
    const prevHeight = el?.scrollHeight ?? 0;
    try {
      const t = await conversationsService.thread(task.id, { before_id: messages[0].id });
      stickToBottom.current = false;
      merge(t.items);
      setHasMore(t.has_more);
      requestAnimationFrame(() => {
        if (el) el.scrollTop = el.scrollHeight - prevHeight;
      });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoadingOlder(false);
    }
  }

  // Fallback: check for new messages every few seconds when live updates are off.
  useEffect(() => {
    if (status === "live" || loading) return;
    const t = setInterval(() => {
      conversationsService
        .thread(task.id, { after_id: lastId })
        .then((th) => {
          if (th.items.length) merge(th.items);
          setReads(th.reads);
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => clearInterval(t);
  }, [status, loading, task.id, lastId, merge]);

  // Live events
  useRealtime(
    (ev) => {
      if ("task_id" in ev && ev.task_id !== task.id) return;
      if (ev.type === "message.created" || ev.type === "message.updated") merge([ev.message]);
      if (ev.type === "read") {
        setReads((prev) => {
          const others = prev.filter((r) => r.user.id !== ev.user_id);
          const existing = prev.find((r) => r.user.id === ev.user_id);
          if (!existing) {
            // Name not known yet: refresh the read list once.
            conversationsService.thread(task.id, { after_id: lastId }).then((t) => setReads(t.reads)).catch(() => undefined);
            return prev;
          }
          return [...others, { ...existing, last_read_comment_id: ev.last_read_comment_id, read_at: new Date().toISOString() }];
        });
      }
    },
    [task.id, merge, lastId],
  );

  // Auto-scroll to the newest message when already near the bottom.
  useEffect(() => {
    const el = listRef.current;
    if (!el) return;
    if (stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages.length, loading]);

  function onScroll() {
    const el = listRef.current;
    if (!el) return;
    stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  }

  // Mark as read while the conversation is on screen.
  useEffect(() => {
    if (!lastId || lastId <= lastReadSent.current) return;
    if (typeof document !== "undefined" && document.visibilityState !== "visible") return;
    lastReadSent.current = lastId;
    conversationsService.markRead(task.id, lastId).catch(() => undefined);
  }, [lastId, task.id]);

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === "visible" && lastId > lastReadSent.current) {
        lastReadSent.current = lastId;
        conversationsService.markRead(task.id, lastId).catch(() => undefined);
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [lastId, task.id]);

  // ------------------------------------------------------------------ actions

  async function attach(list: FileList | null) {
    if (!list?.length) return;
    setUploading(true);
    setError(null);
    const problems: string[] = [];
    for (const f of Array.from(list)) {
      if (f.size > MAX_MB * 1024 * 1024) {
        problems.push(`${f.name}: larger than ${MAX_MB} MB`);
        continue;
      }
      try {
        const a = await tasksService.upload(task.id, f, "message");
        setFiles((prev) => [...prev, a]);
      } catch (e) {
        problems.push(`${f.name}: ${errorMessage(e)}`);
      }
    }
    if (fileRef.current) fileRef.current.value = "";
    setUploading(false);
    if (problems.length) setError(problems.join(" · "));
  }

  async function send() {
    const body = text.trim() || (driveFiles.length ? "📁 Shared from My Drive" : files.length ? "📎 Attachment" : "");
    if (!body) return;
    setSending(true);
    setError(null);
    try {
      if (editing) {
        merge([await conversationsService.edit(editing.id, body)]);
        setEditing(null);
      } else {
        const m = await conversationsService.send(task.id, body, replyTo?.id, files.map((f) => f.id), driveFiles.map((f) => f.id));
        stickToBottom.current = true;
        merge([m]);
        lastReadSent.current = Math.max(lastReadSent.current, m.id);
        setReplyTo(null);
        setFiles([]);
        setDriveFiles([]);
      }
      setText("");
      inputRef.current?.focus();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSending(false);
    }
  }

  // Voice typing: spoken words are added to the message box; "send message" / "मैसेज भेजो" sends it.
  const [voiceSend, setVoiceSend] = useState(false);
  const dictation = useDictation({
    onFinal: (said) => setText((t) => appendText(t, said)),
    onCommand: (cmd) => {
      if (cmd === "send") setVoiceSend(true);
      if (cmd === "clear") setText("");
    },
  });
  useEffect(() => {
    if (!voiceSend) return;
    setVoiceSend(false);
    if (!sending) void send();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [voiceSend]);

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
    if (e.key === "Escape") {
      setEditing(null);
      setReplyTo(null);
    }
  }

  async function remove(m: Message) {
    if (!window.confirm("Delete this message? It will show as “message deleted”; the text is kept in the audit trail.")) return;
    try {
      merge([await conversationsService.remove(m.id)]);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function showHistory(m: Message) {
    try {
      setHistory({ msg: m, items: await conversationsService.revisions(m.id) });
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  function jumpTo(id: number) {
    const el = document.getElementById(`msg-${id}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      setHighlight(id);
      setTimeout(() => setHighlight(null), 2500);
      return true;
    }
    return false;
  }

  useEffect(() => {
    if (!searchOpen || query.trim().length < 2) {
      setHits(null);
      return;
    }
    const t = setTimeout(() => {
      conversationsService.search(task.id, query.trim()).then(setHits).catch(() => setHits([]));
    }, 300);
    return () => clearTimeout(t);
  }, [query, searchOpen, task.id]);

  // ------------------------------------------------------------------ read receipts

  const seenBy = useMemo(() => {
    // For my latest message: who else has read it.
    if (!user) return null;
    const mine = [...messages].reverse().find((m) => m.author.id === user.id && !m.deleted_at);
    if (!mine) return null;
    const names = reads.filter((r) => r.user.id !== user.id && (r.last_read_comment_id ?? 0) >= mine.id).map((r) => r.user.full_name);
    return { id: mine.id, names };
  }, [messages, reads, user]);

  // ------------------------------------------------------------------ render

  return (
    <Card className="flex flex-col">
      <div id="conversation" className="flex items-center justify-between gap-2 border-b border-slate-100 px-5 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <MessageSquare className="h-4 w-4 text-slate-400" aria-hidden /> Conversation
          <span className="font-normal text-slate-400">· {task.task_code}</span>
        </h2>
        <div className="flex items-center gap-2">
          <span
            className={cx("inline-flex items-center gap-1 text-[11px]", status === "live" ? "text-emerald-600" : "text-slate-400")}
            title={status === "live" ? "New messages appear instantly" : "Checking for new messages every few seconds"}
          >
            {status === "live" ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
            {status === "live" ? "Live" : "Auto-refresh"}
          </span>
          <button onClick={() => setSearchOpen((o) => !o)} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Search messages" title="Search messages">
            <Search className="h-4 w-4" />
          </button>
        </div>
      </div>

      {searchOpen && (
        <div className="border-b border-slate-100 px-5 py-3">
          <VoiceBox
            render={(ref, pad) => (
              <input
                ref={ref as RefObject<HTMLInputElement>}
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search this conversation…"
                className={`w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-navy-500 focus:outline-none focus:ring-2 focus:ring-navy-100 ${pad}`}
              />
            )}
          />
          {hits && (
            <ul className="mt-2 max-h-48 space-y-1 overflow-y-auto">
              {hits.length === 0 ? (
                <li className="text-xs text-slate-500">No messages found.</li>
              ) : (
                hits.map((h) => (
                  <li key={h.id}>
                    <button
                      onClick={() => {
                        if (!jumpTo(h.id)) setError("That message is further back — click “Load earlier messages” and search again.");
                      }}
                      className="w-full rounded-md px-2 py-1.5 text-left text-xs hover:bg-slate-50"
                    >
                      <span className="font-medium text-slate-800">{h.author.full_name}</span>{" "}
                      <span className="text-slate-400">{timeAgo(h.created_at)}</span>
                      <span className="block truncate text-slate-600">{h.snippet}</span>
                    </button>
                  </li>
                ))
              )}
            </ul>
          )}
        </div>
      )}

      {error && (
        <div className="px-5 pt-3">
          <Alert>{error}</Alert>
        </div>
      )}

      <div ref={listRef} onScroll={onScroll} className="max-h-[560px] min-h-48 flex-1 overflow-y-auto px-3 py-3 sm:px-5">
        {loading ? (
          <div className="flex justify-center py-10 text-slate-400">
            <Loader2 className="h-5 w-5 animate-spin" />
          </div>
        ) : messages.length === 0 ? (
          <p className="py-10 text-center text-sm text-slate-500">No messages yet. Questions and updates about this task go here.</p>
        ) : (
          <>
            {hasMore && (
              <div className="mb-3 text-center">
                <Button variant="ghost" loading={loadingOlder} onClick={() => void loadOlder()}>
                  Load earlier messages
                </Button>
              </div>
            )}
            {messages.map((m, i) => {
              const mine = m.author.id === user?.id;
              const prev = messages[i - 1];
              const newDay = !prev || new Date(prev.created_at).toDateString() !== new Date(m.created_at).toDateString();
              const grouped = !newDay && prev && prev.author.id === m.author.id && new Date(m.created_at).getTime() - new Date(prev.created_at).getTime() < 5 * 60_000;
              const canEdit = mine && !m.deleted_at && !readOnly && Date.now() - new Date(m.created_at).getTime() < EDIT_WINDOW_MS;
              const canDelete = !m.deleted_at && !readOnly && (mine || isAdmin);
              return (
                <div key={m.id}>
                  {newDay && (
                    <div className="my-3 flex items-center gap-3 text-[11px] font-medium uppercase tracking-wide text-slate-400">
                      <span className="h-px flex-1 bg-slate-200" />
                      {dayLabel(m.created_at)}
                      <span className="h-px flex-1 bg-slate-200" />
                    </div>
                  )}
                  <div id={`msg-${m.id}`} className={cx("group flex gap-2", mine ? "flex-row-reverse" : "flex-row", grouped ? "mt-1" : "mt-3")}>
                    <div className="w-8 shrink-0">{!grouped && <Avatar name={m.author.full_name} color={m.author.avatar_color} size="sm" />}</div>
                    <div className={cx("flex max-w-[85%] flex-col sm:max-w-[75%]", mine ? "items-end" : "items-start")}>
                      {!grouped && (
                        <div className={cx("mb-0.5 flex items-baseline gap-2 text-xs", mine && "flex-row-reverse")}>
                          <span className="font-semibold text-slate-800">{mine ? "You" : m.author.full_name}</span>
                          <span className="text-slate-400">{m.author.role === "admin" ? "Boss" : m.author.designation ?? "Employee"}</span>
                        </div>
                      )}
                      <div
                        className={cx(
                          "rounded-2xl px-3.5 py-2 text-sm transition-shadow",
                          m.deleted_at ? "border border-dashed border-slate-300 bg-white italic text-slate-400" : mine ? "bg-navy-900 text-white" : "bg-slate-100 text-slate-900",
                          highlight === m.id && "ring-4 ring-amber-300",
                        )}
                      >
                        {m.parent && !m.deleted_at && (
                          <button
                            onClick={() => jumpTo(m.parent!.id)}
                            className={cx("mb-1.5 block w-full rounded-lg border-l-2 px-2 py-1 text-left text-xs", mine ? "border-white/50 bg-white/10 text-white/80" : "border-navy-400 bg-white text-slate-600")}
                          >
                            <span className="font-medium">{m.parent.author_name}</span>
                            <span className="block truncate">{m.parent.snippet ?? "message deleted"}</span>
                          </button>
                        )}
                        {m.deleted_at ? "message deleted" : <p className="whitespace-pre-wrap break-words">{m.body}</p>}
                        {m.attachments.length > 0 && (
                          <ul className="mt-1.5 space-y-1">
                            {m.attachments.map((a) => (
                              <li key={a.id}>
                                <a href={a.download_url} className={cx("inline-flex max-w-full items-center gap-1.5 rounded-md px-2 py-1 text-xs underline-offset-2 hover:underline", mine ? "bg-white/10" : "bg-white")}>
                                  <Paperclip className="h-3.5 w-3.5 shrink-0" aria-hidden />
                                  <span className="truncate">{a.original_filename}</span>
                                  <span className="opacity-60">{formatSize(a.size_bytes)}</span>
                                </a>
                              </li>
                            ))}
                          </ul>
                        )}
                        {!m.deleted_at && (m.drive_files?.length ?? 0) > 0 && (
                          <div className="mt-1.5 space-y-1.5">
                            {m.drive_files!.map((f) => <DriveShareCard key={f.id} taskId={task.id} file={f} mine={mine} />)}
                          </div>
                        )}
                      </div>
                      <div className={cx("mt-0.5 flex items-center gap-2 text-[11px] text-slate-400", mine && "flex-row-reverse")}>
                        <time dateTime={m.created_at} title={formatDateTime(m.created_at)}>
                          {timeOnly(m.created_at)}
                        </time>
                        {m.edited_at && !m.deleted_at && <span>edited</span>}
                        {seenBy && seenBy.id === m.id && (
                          <span className={cx("inline-flex items-center gap-0.5", seenBy.names.length > 0 && "text-sky-600")}>
                            <CheckCheck className="h-3.5 w-3.5" aria-hidden />
                            {seenBy.names.length ? `Seen by ${seenBy.names.join(", ")}` : "Delivered"}
                          </span>
                        )}
                        <span className="inline-flex items-center gap-1 sm:hidden sm:group-hover:inline-flex sm:group-focus-within:inline-flex">
                          {!m.deleted_at && !readOnly && (
                            <MsgBtn label="Reply" icon={CornerUpLeft} onClick={() => { setReplyTo(m); setEditing(null); inputRef.current?.focus(); }} />
                          )}
                          {canEdit && <MsgBtn label="Edit" icon={Pencil} onClick={() => { setEditing(m); setReplyTo(null); setText(m.body ?? ""); inputRef.current?.focus(); }} />}
                          {canDelete && <MsgBtn label="Delete" icon={Trash2} onClick={() => void remove(m)} />}
                          {isAdmin && (m.edited_at || m.deleted_at) && <MsgBtn label="Edit history" icon={History} onClick={() => void showHistory(m)} />}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </>
        )}
      </div>

      {readOnly ? (
        <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">This task is archived; its conversation is read-only.</p>
      ) : (
        <div className="border-t border-slate-100 px-3 py-3 sm:px-5">
          {(replyTo || editing) && (
            <div className="mb-2 flex items-center justify-between rounded-lg bg-slate-50 px-3 py-1.5 text-xs text-slate-600">
              <span className="truncate">
                {editing ? "Editing your message" : <>Replying to <strong>{replyTo!.author.full_name}</strong>: {replyTo!.body?.slice(0, 80)}</>}
              </span>
              <button onClick={() => { setReplyTo(null); if (editing) { setEditing(null); setText(""); } }} aria-label="Cancel" className="ml-2 text-slate-400 hover:text-slate-700">
                <X className="h-4 w-4" />
              </button>
            </div>
          )}
          {driveFiles.length > 0 && (
            <ul className="mb-2 flex flex-wrap gap-1.5">
              {driveFiles.map((f) => (
                <li key={`d${f.id}`} className="inline-flex items-center gap-1 rounded-md bg-navy-50 px-2 py-1 text-xs text-navy-900">
                  <FolderOpen className="h-3 w-3" aria-hidden /> {f.name} <span className="opacity-60">{formatSize(f.size_bytes)}</span>
                  <button onClick={() => setDriveFiles((all) => all.filter((x) => x.id !== f.id))} aria-label={`Remove ${f.name}`} className="text-slate-400 hover:text-red-600">
                    <X className="h-3 w-3" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {files.length > 0 && (
            <ul className="mb-2 flex flex-wrap gap-1.5">
              {files.map((f) => (
                <li key={f.id} className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-700">
                  <Paperclip className="h-3 w-3" aria-hidden /> {f.original_filename}
                  <button onClick={() => setFiles((all) => all.filter((x) => x.id !== f.id))} aria-label={`Remove ${f.original_filename}`} className="text-slate-400 hover:text-red-600">
                    <X className="h-3 w-3" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {dictation.error && (
            <div className="mb-2 flex items-start justify-between gap-2 rounded-md bg-amber-50 px-2.5 py-1.5 text-xs text-amber-800">
              <span>{dictation.error}</span>
              <button onClick={dictation.clearError} aria-label="Dismiss" className="text-amber-700 hover:text-amber-900">
                <X className="h-3 w-3" />
              </button>
            </div>
          )}
          {dictation.listening && (
            <p className="mb-1.5 flex items-center gap-2 text-xs text-slate-500" aria-live="polite">
              <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-red-500" aria-hidden />
              {dictation.interim ? <span className="italic text-slate-600">{dictation.interim}</span> : "Listening…"}
            </p>
          )}
          <div className="flex items-end gap-2">
            {!editing && (
              <>
                <button
                  onClick={() => fileRef.current?.click()}
                  disabled={uploading}
                  className="mb-1 rounded-md p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-50"
                  aria-label="Attach files"
                  title="Attach files"
                >
                  {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Paperclip className="h-4 w-4" />}
                </button>
                <input ref={fileRef} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => void attach(e.target.files)} />
                {(isAdmin || user?.drive_enabled) && (
                  <button
                    onClick={() => setPicking(true)}
                    className="mb-1 rounded-md p-2 text-slate-500 hover:bg-slate-100"
                    aria-label="Share from My Drive"
                    title="Share from My Drive (big files, videos)"
                  >
                    <FolderOpen className="h-4 w-4" />
                  </button>
                )}
              </>
            )}
            <VoiceButton
              supported={dictation.supported}
              listening={dictation.listening}
              lang={dictation.lang}
              onToggle={dictation.toggle}
              onLang={dictation.setLang}
              disabled={sending}
            />
            <textarea
              ref={inputRef}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              maxLength={10000}
              placeholder={
                dictation.listening
                  ? "Listening… speak, then say “send message” (or “मैसेज भेजो”)"
                  : "Write a message…  (Enter to send, Shift+Enter for a new line)"
              }
              className="max-h-40 min-h-10 flex-1 resize-y rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-navy-500 focus:outline-none focus:ring-2 focus:ring-navy-100"
            />
            <Button onClick={() => void send()} loading={sending} disabled={uploading || (!text.trim() && files.length === 0 && driveFiles.length === 0)} aria-label="Send">
              <Send className="h-4 w-4" aria-hidden />
              <span className="hidden sm:inline">{editing ? "Save" : "Send"}</span>
            </Button>
          </div>
        </div>
      )}

      <Modal open={!!history} title="Message history (audit trail)" onClose={() => setHistory(null)}>
        {history && (
          <ol className="space-y-3 text-sm">
            {history.items.map((r, i) => (
              <li key={i} className="rounded-lg border border-slate-200 p-3">
                <div className="text-xs text-slate-500">
                  {r.action === "edit" ? "Edited" : "Deleted"} by {r.changed_by.full_name} · {formatDateTime(r.changed_at)}
                </div>
                <div className="mt-1 text-xs font-medium text-slate-500">Text before this change:</div>
                <p className="mt-0.5 whitespace-pre-wrap text-slate-800">{r.previous_body}</p>
              </li>
            ))}
            {!history.msg.deleted_at && (
              <li className="rounded-lg bg-slate-50 p-3">
                <div className="text-xs font-medium text-slate-500">Current text:</div>
                <p className="mt-0.5 whitespace-pre-wrap text-slate-800">{history.msg.body}</p>
              </li>
            )}
          </ol>
        )}
      </Modal>
      {picking && (
        <DrivePicker taskId={task.id} picked={driveFiles} onClose={() => setPicking(false)}
          onPick={(f) => { setDriveFiles(f); setPicking(false); inputRef.current?.focus(); }} />
      )}
    </Card>
  );
}

function MsgBtn({ label, icon: Icon, onClick }: { label: string; icon: typeof Send; onClick: () => void }) {
  return (
    <button onClick={onClick} className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label={label} title={label}>
      <Icon className="h-3.5 w-3.5" />
    </button>
  );
}
