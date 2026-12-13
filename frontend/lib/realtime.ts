"use client";

// Live updates over a single WebSocket per browser tab.
// Data is always loaded and saved through the normal API; this only pushes
// "something changed" events. If the connection is not available, screens fall
// back to checking every few seconds (see useRealtimeStatus).

import { useEffect, useState } from "react";

import type { Message } from "@/types";

export type RealtimeEvent =
  | { type: "hello"; user_id: number }
  | { type: "message.created"; task_id: number; message: Message }
  | { type: "message.updated"; task_id: number; message: Message }
  | { type: "read"; task_id: number; user_id: number; last_read_comment_id: number }
  | { type: "notification" }
  // v2.30: group chats
  | { type: "group.message"; group_id: number; message: import("@/services/groups").GroupMessage }
  | { type: "group.read"; group_id: number; user_id: number; last_read_id: number }
  | { type: "group.changed"; group_id: number };

export type RealtimeStatus = "connecting" | "live" | "offline";

type Listener = (ev: RealtimeEvent) => void;

class RealtimeClient {
  private ws: WebSocket | null = null;
  private listeners = new Set<Listener>();
  private statusListeners = new Set<(s: RealtimeStatus) => void>();
  private retry = 0;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private running = false;
  status: RealtimeStatus = "offline";

  private url(): string {
    const { protocol, hostname, port, host } = window.location;
    // Opening the app directly on this PC (http://localhost:3000): talk to the API port.
    if ((hostname === "localhost" || hostname === "127.0.0.1") && port === "3000") {
      return `ws://${hostname}:8000/api/ws`;
    }
    return `${protocol === "https:" ? "wss" : "ws"}://${host}/api/ws`;
  }

  private setStatus(s: RealtimeStatus) {
    this.status = s;
    this.statusListeners.forEach((l) => l(s));
  }

  start() {
    if (this.running || typeof window === "undefined") return;
    this.running = true;
    this.connect();
  }

  stop() {
    this.running = false;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.pingTimer) clearInterval(this.pingTimer);
    this.ws?.close();
    this.ws = null;
    this.setStatus("offline");
  }

  private connect() {
    if (!this.running) return;
    this.setStatus("connecting");
    let ws: WebSocket;
    try {
      ws = new WebSocket(this.url());
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.ws = ws;
    ws.onopen = () => {
      this.retry = 0;
      this.setStatus("live");
      if (this.pingTimer) clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => ws.readyState === WebSocket.OPEN && ws.send("ping"), 25_000);
    };
    ws.onmessage = (e) => {
      if (e.data === "pong") return;
      try {
        const ev = JSON.parse(e.data) as RealtimeEvent;
        this.listeners.forEach((l) => l(ev));
      } catch {
        /* ignore malformed frames */
      }
    };
    ws.onclose = (e) => {
      if (this.pingTimer) clearInterval(this.pingTimer);
      this.ws = null;
      this.setStatus("offline");
      if (e.code === 4401) {
        this.running = false; // logged out or session ended
        return;
      }
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect() {
    if (!this.running) return;
    const delay = Math.min(30_000, 1000 * 2 ** this.retry);
    this.retry += 1;
    this.reconnectTimer = setTimeout(() => this.connect(), delay);
  }

  subscribe(l: Listener): () => void {
    this.listeners.add(l);
    return () => {
      this.listeners.delete(l);
    };
  }

  onStatus(l: (s: RealtimeStatus) => void): () => void {
    this.statusListeners.add(l);
    return () => {
      this.statusListeners.delete(l);
    };
  }
}

export const realtime = new RealtimeClient();

/** Run `handler` for every live event while the component is mounted. */
export function useRealtime(handler: Listener, deps: unknown[]) {
  useEffect(() => {
    realtime.start();
    return realtime.subscribe(handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}

export function useRealtimeStatus(): RealtimeStatus {
  const [status, setStatus] = useState<RealtimeStatus>(realtime.status);
  useEffect(() => {
    realtime.start();
    setStatus(realtime.status);
    return realtime.onStatus(setStatus);
  }, []);
  return status;
}
