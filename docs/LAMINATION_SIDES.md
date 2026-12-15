# Lamination sides and product details as points (v2.65)

## Lamination: Single side / Double side
- **Where:** the product form on **sales orders and estimates** now has **Lamination sides** next to **Lamination**.
- **When it shows:** as soon as a lamination type is chosen (Gloss, Matt, Velvet, Spot UV…). It is hidden for "None" or blank.
- **It is required.** It starts at "Choose…", and the order or estimate can't be saved until the salesperson picks **Single side** or **Double side**.
- **Where it appears:**
  - the order page and the estimate page;
  - the customer PDF and the estimate PDF, as "Gloss lamination (Double side)";
  - the order timeline.
- **Older orders** keep showing the lamination type only. Editing one asks for the sides.
- **Imported old orders** are not forced to have it.
- **Not changed:** the rate calculator.

## Product details as points
On the order page and the estimate page, each product's details are now listed one per line, with a label:
- Size
- Paper / GSM / Paper size
- Printing (colours, sides)
- Lamination (type, sides)
- File cover
- Finishing
- Details

Empty lines are skipped.

## Database
Migration `0049_lamination_sides` adds `lamination_sides` to `sales_orders`, `order_items` and `estimate_items`. `update-vps.ps1` runs it automatically.
