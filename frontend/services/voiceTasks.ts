import { api } from "@/lib/api";

export interface VoiceSettings {
  enabled: boolean;
  ai_enabled: boolean;
  title_language: "english" | "same";
  ai_configured: boolean;
  ai_available: boolean;
}

export type TidyResult =
  | { ok: true; title: string; description: string; milestones: string[]; ms: number }
  | { ok: false; reason: string };

export const voiceTasksService = {
  get: () => api<VoiceSettings>("/settings/voice-tasks"),
  set: (body: Partial<Pick<VoiceSettings, "enabled" | "ai_enabled" | "title_language">>) =>
    api<VoiceSettings>("/settings/voice-tasks", { method: "PUT", body }),
  tidy: (text: string) => api<TidyResult>("/voice-tasks/tidy", { method: "POST", body: { text } }),
  test: () => api<TidyResult & { sample: string }>("/settings/voice-tasks/test", { method: "POST" }),
};
