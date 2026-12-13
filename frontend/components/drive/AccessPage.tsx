"use client";

import { HardDrive } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, Card, PageHeader, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { bytes, driveService, type AccessRow } from "@/services/driveVault";

/** v2.17: the Boss decides who uses My Drive and the Password Vault, and each person's storage limit. */
export function AccessPage() {
  const [rows, setRows] = useState<AccessRow[] | null>(null);
  const [free, setFree] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);

  useEffect(() => {
    driveService.people().then(setRows).catch((e) => setError(errorMessage(e)));
    driveService.me().then((m) => setFree(m.disk_free_bytes)).catch(() => undefined);
  }, []);

  async function change(r: AccessRow, body: { drive_enabled?: boolean; vault_enabled?: boolean; ads_enabled?: boolean; marketing_enabled?: boolean; drive_quota_mb?: number }) {
    setError(null);
    try {
      const out = await driveService.setAccess(r.id, body);
      setRows((p) => p?.map((x) => (x.id === r.id ? { ...x, ...out } : x)) ?? null);
      setSaved(r.id);
      setTimeout(() => setSaved(null), 1500);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  if (error && !rows) return <Alert>{error}</Alert>;
  if (!rows) return <Spinner />;
  const total = rows.reduce((s, r) => s + r.used_bytes, 0);

  return (
    <>
      <PageHeader title="Feature access"
        subtitle="Switch My Drive, the Password Vault and Marketing (with client funds) on or off for each person, and set their storage limit. Switching off hides the feature; their files, logins and records are kept." />
      <p className="mb-3 text-sm text-slate-600">
        All drives together: <b>{bytes(total)}</b>
        {free !== null && <> · free space on the office PC: <b className={free < 20 * 1024 ** 3 ? "text-red-600" : ""}>{bytes(free)}</b></>}
      </p>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="px-4 py-2">Person</th>
              <th className="px-4 py-2">My Drive</th>
              <th className="px-4 py-2">Storage limit</th>
              <th className="px-4 py-2">Used</th>
              <th className="px-4 py-2">Password Vault</th>
              <th className="px-4 py-2">Marketing</th>
              <th className="px-4 py-2" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="px-4 py-2">
                  <p className="font-medium text-slate-900">{r.full_name}</p>
                  <p className="text-xs text-slate-500">{r.is_boss ? "Boss — always has all" : r.designation}</p>
                </td>
                <td className="px-4 py-2">
                  <input type="checkbox" checked={r.drive_enabled} disabled={r.is_boss} onChange={(e) => void change(r, { drive_enabled: e.target.checked })} aria-label={`My Drive for ${r.full_name}`} />
                </td>
                <td className="px-4 py-2">
                  <select value={r.drive_quota_mb} onChange={(e) => void change(r, { drive_quota_mb: Number(e.target.value) })}
                    className="rounded-md border border-slate-300 px-2 py-1 text-sm">
                    {[...new Set([1024, 2048, 5120, 10240, 20480, 51200, 102400, r.drive_quota_mb])].sort((a, b) => a - b).map((mb) => (
                      <option key={mb} value={mb}>{mb >= 1024 ? `${mb / 1024} GB` : `${mb} MB`}</option>
                    ))}
                  </select>
                </td>
                <td className="px-4 py-2 tabular-nums">
                  {bytes(r.used_bytes)}
                  <span className="block text-xs text-slate-500">{r.files} file{r.files === 1 ? "" : "s"}</span>
                </td>
                <td className="px-4 py-2">
                  <input type="checkbox" checked={r.vault_enabled} disabled={r.is_boss} onChange={(e) => void change(r, { vault_enabled: e.target.checked })} aria-label={`Password Vault for ${r.full_name}`} />
                  <span className="ml-2 text-xs text-slate-500">{r.vault_logins} saved</span>
                </td>
                <td className="px-4 py-2">
                  <input type="checkbox" checked={!!r.marketing_enabled} disabled={r.is_boss} onChange={(e) => void change(r, { marketing_enabled: e.target.checked })} aria-label={`Marketing for ${r.full_name}`} />
                </td>
                <td className="px-4 py-2 text-right">
                  {saved === r.id && <span className="mr-2 text-xs text-emerald-700">Saved</span>}
                  {r.files > 0 && !r.is_boss && (
                    <Link href={`/admin/drive?owner=${r.id}`} className="inline-flex items-center gap-1 text-navy-700 hover:underline">
                      <HardDrive className="h-4 w-4" aria-hidden /> Open drive
                    </Link>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <p className="mt-3 text-xs text-slate-500">
        Saved logins are encrypted with a key made from SECRET_KEY in backend\.env on the office PC. Keep a safe copy of that
        file — without it the saved passwords can&apos;t be read, even from a backup.
      </p>
    </>
  );
}
