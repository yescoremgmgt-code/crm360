import type { Metadata } from "next";

export const metadata: Metadata = { title: "Privacy policy — Yes Print CRM 360" };

/** v2.95: public page (Google sign-in consent screen needs it). */
export default function PrivacyPage() {
  return (
    <main className="mx-auto max-w-3xl px-6 py-12 text-slate-800">
      <h1 className="text-2xl font-bold text-slate-900">Privacy policy — Yes Print CRM 360</h1>
      <p className="mt-1 text-sm text-slate-500">Last updated: 27 December 2026</p>

      <p className="mt-6">
        Yes Print CRM 360 (yescore.dpdns.org) is the private, internal business software of <b>YCE Industries Private Limited</b>,
        SCO 12 &amp; 13, Sai Market, Dhakoli, Zirakpur, Punjab, India. Only employees of YCE Industries with a login can use it.
        It is not offered to the public.
      </p>

      <h2 className="mt-8 text-lg font-semibold text-slate-900">What the software stores</h2>
      <p className="mt-2">Business records our staff enter: customers&apos; names, phone numbers and addresses, sales orders, designs,
        payment records, bills, tasks and employee records. These are used only to run our printing and marketing business.</p>

      <h2 className="mt-8 text-lg font-semibold text-slate-900">Google account access</h2>
      <p className="mt-2">The company connects one company Google account so the software can:</p>
      <ul className="mt-2 list-disc pl-6">
        <li><b>Send e-mail</b> (gmail.send) — e-mails our staff choose to send from the software, such as print files to our plate vendors.
          The software does not read, search or delete any e-mail.</li>
        <li><b>Upload files to Google Drive</b> (drive.file) — only files the software itself creates (large print files), so the e-mail can
          carry a link. It cannot see any other Drive files.</li>
        <li><b>Know which account is connected</b> (e-mail address), to show it in the settings.</li>
      </ul>
      <p className="mt-2">
        Data received from Google APIs is used only for these features and is not sold, shared with third parties, or used for advertising.
        The use of information received from Google APIs adheres to the{" "}
        <a className="text-blue-700 underline" href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">
          Google API Services User Data Policy</a>, including the Limited Use requirements. The access key is stored encrypted on our server.
        Access can be removed at any time from the software&apos;s settings or from the Google account&apos;s security page.
      </p>

      <h2 className="mt-8 text-lg font-semibold text-slate-900">Security and retention</h2>
      <p className="mt-2">Data is kept on our own server, reachable only over HTTPS with a staff login, and backed up. Records are kept as long
        as needed for the business and for tax law.</p>

      <h2 className="mt-8 text-lg font-semibold text-slate-900">Contact</h2>
      <p className="mt-2">YCE Industries Private Limited — e-mail <a className="text-blue-700 underline" href="mailto:yescoremgmgt@gmail.com">yescoremgmgt@gmail.com</a>,
        phone 8847037612.</p>
    </main>
  );
}
