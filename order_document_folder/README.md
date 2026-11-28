# Order Document Folders

One folder per sales order and purchase order in the **Documents** app, named after the order:

```
Documents
├── Sales Orders
│   └── S00012          files of the SO, its deliveries, invoices, payments
└── Purchase Orders
    └── P00012          files of the PO, its receipts, vendor bills, payments, landed costs
```

## What goes in the order's folder

A file uploaded (or received by email) on:

| Record | Its order |
| --- | --- |
| Sales / purchase order | itself |
| Transfer (receipt, delivery, return) | its purchase order, else its sales order (a dropship: the PO) |
| Middle step of a multi-step route (quality control, store, pick, pack, an MO's pickings) | the purchase order of the receipt it comes from, else the sales order of the delivery it goes to (through the move chain) |
| Invoice, credit note, vendor bill, refund | the order of its lines (several: the first) |
| Landed cost bill (freight, insurance, C&F) | the order of the receipts its landed cost is spread on |
| Payment | the order of the first invoice or bill it pays |
| Landed cost (`stock_landed_costs`, if installed) | the order of its receipts |

The document stays linked to that record (shown under the file in Documents). A vendor bill's
main attachment, which `documents_account` files in its journal's folder, goes to the order's
folder instead. Files of records with no order (an internal transfer outside any order's chain, a bill without a PO) are
left as they are.

The folder is made with the order's first file, or by its **Documents** button (Documents users
only), under *Sales Orders* / *Purchase Orders* (internal users: view; the order folders: edit).
The install files the attachments the orders and their documents already had.

Generated files kept in a field (the invoice PDF, `res_field`) are not filed.
