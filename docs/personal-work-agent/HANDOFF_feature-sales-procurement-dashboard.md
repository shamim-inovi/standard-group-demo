# Handoff: branch `feature/sales-procurement-dashboard` (8 Dec 2026)

What this branch did, how it was checked, and what to do when it is merged into `20.0`.
Personal clone (`standard-group-demo`), personal work agent. Merged into `20.0` as one commit on 8 Dec.

## 1. Summary

| Item | Result | Where |
|---|---|---|
| Fix List Part A, CRM-01..04, SAL-01..11 | **Already done** in commit `8c0365b` (4 Dec). Checked in the code and the 43 tests of `carton_estimation` and `bd_proforma_invoice` (pass). No code change. | none |
| Fix List Part A, PRC-01, 03..10, 12 | **Already done** in `8c0365b` (VendorBid 20.0.1.38.0). The 7 `TestProcurementRules` tests pass. No code change. | none |
| PRC-02 (portal shows Odoo's sample content) | **Done.** Footer, header contact and logo of StandardMH Group | new module `standardmh_website` 20.0.1.0.0 |
| PRC-11 (countdown to a deadline) | **Partly done.** The label "until the required date" is in place. Counting to a quotation deadline waits for Part B Q-02 (no deadline field). | none |
| FR-57 management dashboard | **Done.** Odoo's Dashboards app, *StandardMH > Management* | new module `standardmh_management_dashboard` 20.0.1.0.0, `tools/gen_management_dashboard.py` |

How the CRM and SAL rows map to the code:

| Row | Where |
|---|---|
| CRM-01 | The conversion cost and scrap credit give product cost = estimation cost (`test_conversion_cost`, `test_estimate_like_the_bom`) |
| CRM-02 | Insert into Product sets the Sales Price from the estimation or the offer (`carton_estimation/wizard/carton_estimation.py`) |
| CRM-03 | The labels are "Markup on Cost (%)" and "Margin on Price (%)", side by side |
| CRM-04 | Saving an estimation sets the lead's Expected Revenue in company currency |
| SAL-01 | The company is named "StandardMH Group" (`standard_group_demo/models/res_company.py`). Templates print `company.name` |
| SAL-02, 03 | The PI prints the bank, BIN, Bond, ERC, SWIFT, tenor, delivery date and place. The total quantity leaves out the delivery line |
| SAL-04, 05 | Deemed export lines are zero-rated. Maturity = acceptance + the term's days (`test_zero_rated_and_maturity`) |
| SAL-06 | A Master PI needs one customer and one delivery address (`test_master_pi_one_address`, `test_master_pi_one_customer`) |
| SAL-07..10 | The Mushok needs both BINs, shows BDT at the invoice rate, takes the vehicle from the delivery and the designation from the Job Position, and prints whole quantities |
| SAL-11 | Each invoice gets its own `MUSHOK/` number (`copy=False`, `test_mushok_per_invoice`) |

## 2. Why the branch touches no shared file

On 8 Dec the other developer's clone (`../standard-group-demo-work`, branch `feature/import-receipt`,
not pushed yet) had these commits and changes:

- `standard_group_demo` versions 20.0.2.62.0 (NEW-09) and 20.0.2.63.0 (NEW-03, with a migration).
  20.0.2.64.0 (claims, NEW-05) is still being worked on.
- The same `docs/standardmh/*` files, `README.md` and `standard_group_demo/tests/__init__.py`.

A trial merge showed conflicts in `README.md`, `docs/standardmh/01_Fix_List.md`,
`docs/standardmh/CLAUDE_TASKS.md` and `standard_group_demo/tests/__init__.py`. It also showed the
same version (20.0.2.63.0) used by both branches for different changes. So this branch:

- leaves `standard_group_demo`, the root `README.md` and the shared `docs/standardmh` files exactly
  as on `20.0` (commit `4b6782e`);
- adds only new files: `standardmh_website/`, `standardmh_management_dashboard/`,
  `tools/gen_management_dashboard.py` and `docs/personal-work-agent/`.

Checks after the change (8 Dec):

- `git merge` into the other developer's branch: **no conflict**;
- `git merge-tree` with `origin/20.0`: **clean**;
- the other developer's uncommitted files: **no file in common**;
- no field, model, view or method name in common (`sg_matures_soon`, `sg_low_balance`, `sg_cs_id`,
  `sg_price_vs_l1_pct`, `sg_is_l1`, `_sg_setup_website`, `sg.maturity.mixin`, the website views).

The other developer's work was only read, never changed.

## 3. After the merge into 20.0

1. **Install the two new modules.** On an existing database, a new module is not installed by an
   update. Do one of these:
   - on Odoo.sh: Apps > *StandardMH Website* and *StandardMH Management Dashboard* > Install;
   - or, together with the other developer, add `'standardmh_website'` and
     `'standardmh_management_dashboard'` to `standard_group_demo`'s `depends`, with the **next free**
     version (after their 20.0.2.64.0).
2. **Mark the fix list** (`docs/standardmh/01_Fix_List.md`, from the other developer's copy):
   - CRM-01..04, SAL-01..11, PRC-01, PRC-03..10, PRC-12: `✅ done 2026-12-04`
   - PRC-02: `✅ done 2026-12-08` (standardmh_website)
   - PRC-11: `⏸ partly`: the label is done, the deadline waits for Q-02
   - FR-57: `✅ done 2026-12-08` (standardmh_management_dashboard)

   In `CLAUDE_TASKS.md` add a log line for each.
3. **Wire the claims KPI** once `standardmh_purchase_claim` is merged. In
   `tools/gen_management_dashboard.py`:
   - add a pivot on `purchase.supplier.claim`, domain `state in (submitted, supplier_replied)`,
     measures `__count` and `amount_claimable:sum_currency`;
   - replace the two `=0` KPIs (Open Claims, Open Claims Value) with values from that pivot;
   - add `standardmh_purchase_claim` to the dashboard module's depends;
   - run the script, then bump the module.
4. Add a line on each module to `CLAUDE.md` (the project notes), and a section to the root
   `README.md`. These were left out to avoid the conflicts above.

## 4. Manual and screenshots

See [PERSONAL_WORK_AGENT_WORKLOG.md](PERSONAL_WORK_AGENT_WORKLOG.md), section 2026-12-08: how to install,
the portal flow and the dashboard flow, step by step with screenshots.

## 5. Files

```
standardmh_website/                       PRC-02
  __manifest__.py                         depends website, VendorBid
  views/website_templates.xml             footer (inherits website.footer_custom), header contact
                                          (inherits website.header_text_element), logo function
  models/res_company.py                   _sg_setup_website: the logo while Odoo's sample is there
  static/img/standardmh_logo.png
  tests/test_website.py                   home page without sample text, logo, uploaded logo kept
standardmh_management_dashboard/          FR-57
  __manifest__.py                         depends spreadsheet_dashboard, crm, purchase_stock,
                                          bd_proforma_invoice, standardmh_import_lc,
                                          standardmh_bond_license, VendorBid
  data/dashboard.xml                      Dashboards > StandardMH > Management, managers only
  data/files/management_dashboard.json    generated: do not edit
  models/maturity.py                      sg_matures_soon (sale.order, purchase.import.lc)
  models/bond_license_line.py             sg_low_balance
  models/purchase_order.py                sg_cs_id, sg_landed_amount, sg_cs_l1_amount,
                                          sg_price_vs_l1_pct, sg_is_l1 (stored on confirmation)
  tests/test_dashboard.py                 fields exist, pivots and lists run, KPIs, 30 days,
                                          low balance, price vs CS
tools/gen_management_dashboard.py         writes the JSON: edit this, then run it
```

## 6. Tests run (all on throw-away databases, dropped afterwards)

- `carton_estimation` + `bd_proforma_invoice`: 43 tests, 0 failed.
- `VendorBid` `TestProcurementRules`: 7 tests, 0 failed.
- `standardmh_management_dashboard` alone: 6 tests, 0 failed.
- `standard_group_demo` + `standardmh_website` + `standardmh_management_dashboard` (full demo):
  the website and dashboard tests, 0 failed.
- Browser (headless Chrome): the portal and the dashboard as shown above. No error notification.

The local `standard_group-20` was not upgraded. `-u standard_group_demo` failed there before any
change of this branch: that database still lacks the column of `bd_proforma_invoice` 20.0.1.13.0
(`buyer_received_qty`). Upgrade it with `-u bd_proforma_invoice,standard_group_demo` first, then
install the two modules.
