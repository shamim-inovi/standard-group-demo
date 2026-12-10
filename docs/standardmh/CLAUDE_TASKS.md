# Claude Code: StandardMH task runner

You are working in the `deemed-export-business` repo (Odoo 20, branch `20.0`). The user asks you to "do the next step". Follow this file.

## In the standard-group-demo repo

This file was copied from the store repo (`deemed-export-business`). Here the modules are:
`deemed_vendor_portal` = `VendorBid`; `deemed_proforma_lc` and `deemed_bd_localization` =
`bd_proforma_invoice`; `deemed_export_business` = `standard_group_demo`; `deemed_bond_license` =
`standardmh_bond_license`; NEW-01 = `standardmh_import_lc`; `deemed_carton_estimation` =
`carton_estimation`; `deemed_order_documents` = `order_document_folder`; `deemed_price_margin` =
`sale_price_margin`. Import work (IMP rows, NEW-09, NEW-03, NEW-05) is done on branch
`feature/import-receipt` and committed there, not merged into `20.0`. CRM, sales, PI, Mushak and
the CS/portal code belong to the other developer: leave them alone.

## Rules

1. Read `docs/standardmh/00_README_Run_Order.md` once for context (module map, background).
2. Find the **first unchecked step** in the checklist below and do **only that step**. Never start the next step in the same session.
3. Each step points to a source file. Read it fully and follow it. Where it says "plan first" or "report first", stop and wait for the user's OK before changing code.
4. Do not build anything from Fix List Part B or Part C unless a step below says so.
5. Change only the custom modules in this repo. Never edit Odoo core. Do not touch `docs/` except this checklist.
6. When the step is done:
   - run the tests of the modules you changed (and any you can run without a database setup); say plainly which tests you could not run;
   - bump the version in each changed module's `__manifest__.py`, and update its README if behaviour changed;
   - tick the step in the checklist below, with the date and a one-line summary of what changed;
   - in `01_Fix_List.md`, append ` ✅ done YYYY-MM-DD` to the ID cell of every row you finished (e.g. `| CRM-01 ✅ done 2026-12-05 |`), and `⏸ partly` where only part is done, with a short reason in the Expected behaviour cell. For Part C items, mark the NEW-xx row the same way;
   - show the user the list of changed files and a suggested commit message;
   - **do not commit or push.** The user reviews and commits.
7. If something in a source file conflicts with the code you find, or is unclear, ask. Do not guess.
8. Items marked **[config]** are database settings, not code. List them for the user at the end of the step, as a short "do this in the database" checklist.

## Checklist

- [ ] **Step 1: Fix List, Part A, High priority only.**
      Source: `docs/standardmh/01_Fix_List.md`, Part A, rows with priority **High**.
      Make a short plan grouped by module, then implement.
- [ ] **Step 2: Fix List, Part A, Medium and Low.**
      Source: `docs/standardmh/01_Fix_List.md`, the remaining Part A rows.
- [x] **Step 3: Bond deduction check (NEW-09).** ✅ 2026-12-08: deducted at Storage, not at customs release.
      Source: `docs/standardmh/03_Prompt_NEW-09_Bond_Deduction_Check.md`.
      Report your finding first, then fix after the user's OK.
- [x] **Step 4: PO approval, supplier PI, import LC (NEW-01).** ✅ 2026-12-04: `standardmh_import_lc` (see `HANDOFF_NEW-01.md`).
      Source: `docs/standardmh/02_Prompt_NEW-01_PO_Approval_Supplier_PI_Import_LC.md`.
      Plan first; it must reuse the CS approval-step design in `deemed_vendor_portal`.
- [x] **Step 5: C&F reports, truck manifest, gate cross-check (NEW-03).** ✅ 2026-12-08
      Source: `docs/standardmh/05_Prompt_NEW-03_CF_Reports_Truck_Manifest.md`.
      Plan first. Confirmed by the client.
- [x] **Step 6: Damage / short claim (NEW-05).** ✅ 2026-12-08
      Source: `docs/standardmh/04_Prompt_NEW-05_Damage_Short_Claim.md`.
      Plan first. Confirmed by the client. Use the gate mismatch data from Step 5 as a claim source, in addition to QC failure.

## Log

(Add one line per finished step: date, step, summary, modules changed.)

- 2026-12-08, Step 1/2 (import part): IMP-01 to IMP-09 were already done on 2026-12-04 (commit
  8c0365b: VendorBid, standard_group_demo, standardmh_bond_license); checked in the code and
  marked in `01_Fix_List.md`. The CRM/SAL/PRC rows were not checked here.
- 2026-12-08, Step 3 (NEW-09): the bond license was deducted at Customs Release & Dispatch (the
  only flagged type; On Sea and Road Transit are transit, the later steps carry no PO line). Now
  `bond_deduct` is the company's choice of step, the receipt defers to a later flagged step (moves
  or push rules), a flagged step skips goods deducted earlier, returns after Storage give the
  balance back (standardmh_bond_license 20.0.1.4.0); the demo flags the warehouse's Storage and
  unflags Customs Release (standard_group_demo 20.0.2.62.0). Tests: 27 bond + 5 demo pass.
- 2026-12-08, Step 5 (NEW-03): C&F reports as core document lines (all import documents optional
  until Q-15), C&F Agent on the PO, truck manifest on Customs Release & Dispatch, Check Truck at
  the Gate Entry (OK / mismatch: PDF on the gate entry, email to the C&F agent, buyer and
  Procurement Managers), gate validated with the trucks' quantities (backorder for the rest),
  Trucks column and "Shipments with mismatch" filter (standard_group_demo 20.0.2.63.0).
  Tests: 7 truck tests + bond/import tests pass (41); screens checked in headless Chrome.
- 2026-12-08, Step 6 (NEW-05): new module standardmh_purchase_claim 20.0.1.0.0 (claims CLM/,
  tolerance company/vendor/PO, shortage from a receipt closed short, damage/quality from a failed
  check, manual; portal reply; credit note / replacement / rejection; return to supplier);
  standard_group_demo 20.0.2.64.0 (gate truck mismatch as a claim source, WH/Rejected failure
  location, menu); standardmh_bond_license 20.0.1.4.1 (a return gives back only what was
  deducted). Not done: tolerance on the VendorBid portal quotation. Tests pass.
- 2026-12-10, Step 4 (NEW-01): ticked; built 2026-12-04 (standardmh_import_lc 20.0.1.0.0,
  HANDOFF_NEW-01.md). standardmh_import_lc 20.0.1.0.3: the tests deactivate the demo approval
  steps only after the test user is a Procurement Manager (the setUpClass access error with
  standard_group_demo installed).
- 2026-12-10, NEW-05 rest: the vendor quotes its claim tolerance % on the portal quotation
  (setting "Vendors Quote Their Tolerance", standardmh_purchase_claim 20.0.1.1.0), prefilled with
  its own or the company's, copied to the PO, shown on its quotation page and in the requisition's
  quotation list (standard_group_demo 20.0.2.66.0: VendorBid glue, demo setting on).
