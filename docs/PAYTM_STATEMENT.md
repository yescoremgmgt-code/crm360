# Second account: Suraj Rai Chopra (Paytm UPI statement), v2.63

Payments come into two accounts:

| Account | Statement to upload | Shown in the CRM as |
|---|---|---|
| **YCE Industries** | AU Bank statement from net banking (.xls / .xlsx / CSV), as before | AU account number |
| **Suraj Rai Chopra** | **Paytm UPI statement**: Paytm app → **Balance & History** → **Download statement** → Excel | **Bandhan Bank XX0011**, bank "Bandhan Bank (Paytm)" |

Both are uploaded on the same **Bank reconciliation** page, with the same button.

## How the Paytm file is read
- The file has two sheets. The CRM reads **"Passbook Payment History"**; the Summary sheet supplies the account (`******0011`).
- Only **money received** lines are read: those with `+` in **Amount**, such as "Received from …". Money paid (`-`) is ignored.
- The **UPI Ref No.** is the reference the salesperson's proof is matched against, together with the same amount and dates within 3 days. Matched payments are **verified automatically** ("Bank confirmed ✓"), exactly as for the AU account.
- The payer's UPI ID (for example `abc@okhdfcbank on Google Pay`) is added to the line's description, so unclaimed money is easier to identify.
- A statement that overlaps an earlier one is fine: lines already read are skipped.
- Tested with `Paytm_UPI_Statement_12_Nov26_-_11_Dec26.xlsx`: **52 credits, ₹2,52,025**, the same as the Paytm summary.

## Important: upload BOTH accounts regularly
"Not found in bank" is only raised for days that **every** account's statements cover. If the Paytm statement is uploaded only once a month, payments are still matched and verified as soon as each statement arrives, but the "Not found" warnings wait until both accounts cover that day. Upload the Paytm statement **daily**, or at least every few days.
