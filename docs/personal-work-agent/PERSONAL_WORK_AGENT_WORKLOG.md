# Personal Work Agent: work log and manual

The work done by the personal work agent (the personal clone, `standard-group-demo`), one section
per day, newest first. Each section says what changed, then shows how to use it step by step,
with screenshots.

Screenshots are taken on a throw-away database: the StandardMH demo (`standard_group_demo`) plus
a few sample records added only for the pictures. They are in `img/<date>/`.

---

## 2026-12-08: Fix List check, supplier portal branding, management dashboard

Branch `feature/sales-procurement-dashboard`, merged into `20.0` as one commit.

### What changed

| # | Item | Result |
|---|---|---|
| 1 | Fix List Part A: CRM-01..04, SAL-01..11 | Already done on 4 Dec (commit `8c0365b`). Checked: 43 tests of `carton_estimation` and `bd_proforma_invoice` pass. No code change. |
| 2 | Fix List Part A: PRC-01, 03..10, 12 | Already done on 4 Dec (VendorBid 20.0.1.38.0). Checked: 7 tests pass. No code change. |
| 2 | PRC-02: the portal showed Odoo's sample content | **New module `standardmh_website`**: footer, header phone/email and logo of StandardMH Group |
| 2 | PRC-11: countdown to a quotation deadline | Partly done. The label "until the required date" is in place. The deadline waits for the client's answer (Q-02). |
| 3 | FR-57: one management dashboard | **New module `standardmh_management_dashboard`**: Dashboards > StandardMH > Management |

Only new files were added: the two modules, `tools/gen_management_dashboard.py` and this folder.
`standard_group_demo`, the root `README.md` and `docs/standardmh/` were left as they were, so the
other developer's work (NEW-09, NEW-03, the claims) merges without a conflict. Details:
[HANDOFF_feature-sales-procurement-dashboard.md](HANDOFF_feature-sales-procurement-dashboard.md).

### Step 0 (once, on Odoo.sh): install the two modules

A push updates the modules that are already installed. A **new** module must be installed once:

1. Open Odoo.sh > the production database > log in as admin.
2. Turn on developer mode (Settings > Activate the developer mode), then Apps > *Update Apps List*.
3. In Apps, remove the *Apps* filter and search **StandardMH**.
4. Click **Activate** on *StandardMH Website* and on *StandardMH Management Dashboard*.

![Apps: the StandardMH modules](img/2026-12-08/04_apps_standardmh_modules.png)

(Picture from the test database, where both are already installed. On Odoo.sh they show an
*Activate* button until installed.)

### Flow 1: the supplier portal (PRC-02)

**Step 1.** Open the website without logging in, as a supplier does.

![Portal home](img/2026-12-08/01_portal_home.png)

- Top left: the StandardMH Group logo, instead of "Your Logo".
- Top right: the company's phone (+880 2 5506 3300), instead of "+1 555-555-5556".

**Step 2.** Scroll to the footer.

![Portal footer](img/2026-12-08/02_portal_footer.png)

- *Supplier Portal*: Home, Become a Supplier (registration), Purchase Requisitions, My Account,
  Contact us.
- *About StandardMH Group*: a short company text, instead of Odoo's sample text.
- *Connect with us*: the company's address, email and phone.
- The copyright reads "StandardMH Group".

**Step 3.** To change what the website shows, change the company: Settings > Companies >
StandardMH Group, *General Information* tab (address, phone, email). The website follows. Nothing
on the website is typed by hand.

![Company contact](img/2026-12-08/03_company_contact.png)

A logo uploaded here (or on the website) replaces the StandardMH logo and is kept on updates.

### Flow 2: the management dashboard (FR-57)

**Who sees it:** Sales Managers, Purchase Managers and Procurement Managers.

**Step 1.** Open the **Dashboards** app. In the left menu, *STANDARDMH > Management* is at the top.

![Dashboard scorecards](img/2026-12-08/05_dashboard_scorecards.png)

**Step 2.** Read the 12 scorecards (amounts in BDT; LCs in USD are converted at today's rate):

| Scorecard | What it counts |
|---|---|
| Open Pipeline / Open Opportunities | Opportunities not yet won or lost: expected revenue and count |
| Open Export LCs | Confirmed sales orders with a back-to-back LC whose export status is not Paid |
| Export LCs Due in 30d | The same, with the maturity date today or in the next 30 days |
| Open Import LCs / Import LCs Due in 30d | Import LCs opened at the bank and not paid (opened, documents received, accepted), and those maturing in 30 days |
| Bond Items Low | Items of active bond licences under their Low Balance % |
| Supplier On-Time | Quantity received by the promised date (0 % in the picture: nothing received yet) |
| Price vs CS L1 | For orders confirmed after a Comparative Statement: how far the accepted landed cost is above the CS's lowest offer, on average |
| Orders to L1 | How many of those orders went to the lowest offer |
| Open Claims / Open Claims Value | 0 until the claim module is merged |

**Step 3.** *Sales Pipeline by Stage*: the chart shows expected revenue per CRM stage. Click
**Table** (top right of the card) for the numbers.

![Pipeline graph](img/2026-12-08/07_pipeline_graph.png)

![Pipeline table](img/2026-12-08/06_pipeline_table.png)

**Step 4.** Scroll down to the LCs and the bond licence.

![LCs and bond](img/2026-12-08/08_lcs_and_bond.png)

- *Export LCs Due in 30 Days*: order, customer, LC number, value, maturity, export status. The
  earliest maturity comes first.
- *Import LCs Due in 30 Days*: the same for import LCs (empty in the sample).
- *Bond Licence Balances*: each item of the active licences, the lowest remaining % first.
  *Low Balance* = TRUE under the item's threshold. In the sample, Fluting Medium Paper has 7 % left
  under a 10 % threshold.

**Step 5.** Click the expand icon (↗, top right of a card) to see it full screen. Click *Exit
fullscreen* to come back.

![Bond licence full screen](img/2026-12-08/09_bond_fullscreen.png)

**Step 6.** At the bottom are the suppliers.

![Suppliers](img/2026-12-08/10_suppliers.png)

- *Supplier On-Time %*: one bar per vendor.
- *Price vs CS (L1)*, per vendor: the orders compared in a CS, how many went to L1, and the
  average % above L1. In the sample, Klang Valley won one order at L1 and one 4.4 % above it,
  which averages 2.18 %.

**Notes**

- To change the dashboard, copy it in the Dashboards app and edit the copy. A module update
  rewrites the original. For a permanent change, edit `tools/gen_management_dashboard.py`, run
  it, and bump the module.
- *Share* (top right) sends a read-only link of the dashboard.

### Tests

| Run | Result |
|---|---|
| `carton_estimation` + `bd_proforma_invoice` | 43 tests, 0 failed |
| `VendorBid` TestProcurementRules | 7 tests, 0 failed |
| `standardmh_management_dashboard` | 6 tests, 0 failed |
| Full demo + `standardmh_website` + `standardmh_management_dashboard` | website and dashboard tests, 0 failed |
| Browser (headless Chrome) | portal and dashboard as in the pictures, no error |
