"use client";

import { Monitor, Moon, Sun } from "lucide-react";

import { useTheme, type ThemeChoice } from "@/components/Theme";
import { Card } from "@/components/ui";

const OPTIONS: { value: ThemeChoice; label: string; Icon: typeof Sun }[] = [
  { value: "light", label: "Light", Icon: Sun },
  { value: "dark", label: "Dark", Icon: Moon },
  { value: "system", label: "Match device", Icon: Monitor },
];

export function AppearanceCard() {
  const [theme, setTheme] = useTheme();
  return (
    <Card className="p-5">
      <h2 className="text-base font-semibold text-slate-900">Appearance</h2>
      <p className="mb-4 text-sm text-slate-500">Saved on this browser only.</p>
      <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Theme">
        {OPTIONS.map(({ value, label, Icon }) => (
          <button
            key={value}
            role="radio"
            aria-checked={theme === value}
            onClick={() => setTheme(value)}
            className={
              "flex flex-col items-center gap-1.5 rounded-lg border px-3 py-3 text-sm font-medium " +
              (theme === value
                ? "border-navy-800 bg-navy-50 text-navy-900"
                : "border-slate-200 text-slate-600 hover:bg-slate-50")
            }
          >
            <Icon className="h-5 w-5" aria-hidden />
            {label}
          </button>
        ))}
      </div>
    </Card>
  );
}
