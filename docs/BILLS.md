# GST bills (v2.7)

CoreTeam 360 makes GST tax invoices for Yes Print and the other businesses (YCE Network, Yes To Pharma, topfivebestrated.com, Other).

## Set up (Boss, once per business)
Go to **Settings → Billing businesses → Set up** and enter:
- legal name, trade name, address, state, GSTIN, PAN, phone and email;
- bank details and UPI ID;
- the **bill number prefix** (e.g. `YP`), default HSN/SAC and GST %;
- the terms printed on the bill.

A business can't be billed until this is saved. Untick "Bills can be made" to pause a business.

## Making a bill
- **From an order:** click **Make bill** on the order page, or on the dashboard under *Orders without a bill*.
  - The customer, GSTIN, address and product line are filled in. Enter the rate, discount, GST % and HSN.
  - Allowed for the order's salesperson, management and the Boss, once management has approved the order.
- **Without an order** (other businesses, extra work): **Bills → New bill**.
- **GST type:** the customer's state is taken from their GSTIN (first two digits), or from the chosen state.
  - Same state as the seller (Punjab 03 for YCE) → CGST + SGST, half each.
  - Any other state → IGST.
- The total is rounded to the rupee, with the round-off shown. The amount is written in words (lakh / crore).
- **Numbers:** `PREFIX/2026-27/0001`, counted per business per financial year (April–March). A number is never reused.
- **Dates:** a bill can be dated up to 30 days back (the Boss has no limit), never in the future.
- **Packaging:** saving a bill from an order fills Packaging → bill number, bill date and billed quantity, which feed bill matching.

## After saving
- **Print / Save PDF:** prints an A4 tax invoice (choose "Save as PDF" in the print window).
- A saved bill **can't be edited**; the database refuses it. If something is wrong, the Boss or management clicks **Cancel bill** and gives a reason.
  - The bill stays on record, marked CANCELLED, and its number is not reused.
  - The order's packaging bill fields are cleared, unless packaging is already complete.
  - A new bill can then be made.
- Bills can't be deleted.
- **Who sees bills:**
  - The Boss and management see all bills.
  - A salesperson sees the bills for their own orders and the bills they made.
- The Boss is notified of every new bill. The bill's maker is notified if it is cancelled.

## Not included
- e-Invoice (IRN / QR from the GST portal) and e-Way bills. These need a GSP account, which is a paid service.
- Payment tracking against bills.
