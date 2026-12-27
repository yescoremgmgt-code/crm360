import type { Metadata } from "next";

export const metadata: Metadata = { title: "Terms of use — Yes Print CRM 360" };

/** v2.95: public page (Google sign-in consent screen needs it). */
export default function TermsPage() {
  return (
    <main className="mx-auto max-w-3xl px-6 py-12 text-slate-800">
      <h1 className="text-2xl font-bold text-slate-900">Terms of use — Yes Print CRM 360</h1>
      <p className="mt-1 text-sm text-slate-500">Last updated: 27 December 2026</p>
      <p className="mt-6">
        Yes Print CRM 360 (yescore.dpdns.org) is internal software of <b>YCE Industries Private Limited</b>, SCO 12 &amp; 13, Sai Market,
        Dhakoli, Zirakpur, Punjab, India. It may be used only by employees and people authorised by YCE Industries, with their own login,
        for the company&apos;s work.
      </p>
      <ul className="mt-4 list-disc space-y-1 pl-6">
        <li>Keep your login private; everything done with it is recorded under your name.</li>
        <li>Business and customer information in the software is confidential and belongs to YCE Industries.</li>
        <li>Do not copy, share or remove company data except as your work requires.</li>
        <li>The company may change, suspend or remove access at any time.</li>
      </ul>
      <p className="mt-6">How data is handled is described in the <a className="text-blue-700 underline" href="/privacy">privacy policy</a>.
        Questions: <a className="text-blue-700 underline" href="mailto:yescoremgmgt@gmail.com">yescoremgmgt@gmail.com</a>.</p>
    </main>
  );
}
