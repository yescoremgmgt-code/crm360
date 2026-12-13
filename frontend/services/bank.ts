import { api, apiUpload } from "@/lib/api";

type Money = string | number;

export interface BankStatementRow {
  id: number;
  account_no: string;
  account_tail: string;
  bank: string | null;
  period_from: string | null;
  period_to: string | null;
  filename: string;
  lines_read: number;
  lines_new: number;
  credits_total: Money;
  matched: number;
  flagged: number;
  uploaded_at: string;
  uploaded_by: string | null;
}

export interface ReconPayment {
  payment_id: number;
  order_id: number;
  order_code: string;
  customer_name: string;
  salesperson: string | null;
  amount: Money;
  mode: string;
  reference: string | null;
  paid_on: string;
  bank_status: "matched" | "not_found" | "no_reference" | null;
  checkpoint: string;
  status: string;
}

export interface UnclaimedLine {
  id: number;
  txn_date: string;
  amount: Money;
  ref_no: string | null;
  kind: string;
  narration: string;
  account_tail: string;
}

export interface BankOverview {
  statements: BankStatementRow[];
  covered_until: string | null;
  uploaded_today: boolean;
  flagged: ReconPayment[];
  unclaimed: UnclaimedLine[];
  unclaimed_total: Money;
}

export interface UploadResult {
  statement: BankStatementRow;
  matched: ReconPayment[];
  flagged: ReconPayment[];
}

export const bankService = {
  overview: () => api<BankOverview>("/bank/overview"),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<UploadResult>("/bank/statements", form);
  },
};
