# StandardMH Group: Claude Code work plan (prepared 4 Dec 2026)

These files come from the 4 Dec 2026 review of the StandardMH Group prototype (Odoo 20 demo database `shamim-inovi-standard-group-demo`). Each one is input for Claude Code in this repo.

## Easiest way

In Claude Code, in this repo, say each time:

> Read docs/standardmh/CLAUDE_TASKS.md and do the next step.

Claude Code does one step, ticks it in `CLAUDE_TASKS.md`, and gives you a commit message. Review it, commit, start a new session (or `/clear`), and repeat. The ticks travel with git, so office and home stay in sync.

## Files

| File | What it is |
|---|---|
| `01_Fix_List.md` | Every issue found in the prototype. **Part A** = fix now. **Part B** = questions for the client (do not build). **Part C** = new features (build only when asked). |
| `02_Prompt_NEW-01_PO_Approval_Supplier_PI_Import_LC.md` | New feature: optional PO approval, supplier PI upload/amendment on the portal, import LC model (one per PO) with approval, bank submission, opened (shared with supplier), supplier documents, acceptance, maturity and payment. |
| `03_Prompt_NEW-09_Bond_Deduction_Check.md` | Check and fix where the bond licence is deducted on the import route. Client rule: deduct at Storage (into WH/Stock). |
| `05_Prompt_NEW-03_CF_Reports_Truck_Manifest.md` | New feature (client-confirmed): C&F reports as the core document checklist, truck manifest on dispatch, gate cross-check with mismatch report to C&F and procurement. |
| `04_Prompt_NEW-05_Damage_Short_Claim.md` | New feature: shortage/damage/quality claims to suppliers, with tolerance, portal reply and settlement. |

## Run order (one Claude Code session per step: start a new session or `/clear` between steps)

1. **Fix List, Part A, High priority only**
   > Read docs/standardmh/01_Fix_List.md. Implement Part A items with priority High only. Skip Part B and Part C.

   Test, then `git commit`.

2. **Fix List, Part A, the remaining Medium/Low items**
   > Read docs/standardmh/01_Fix_List.md. Implement the remaining Part A items (Medium and Low). Skip Part B and Part C.

   Items marked [config] are database settings: do them in the demo DB yourself if Claude Code cannot. Test, then commit.

3. **Bond deduction (NEW-09)**: small; do it before the import LC work.
   > Read docs/standardmh/03_Prompt_NEW-09_Bond_Deduction_Check.md and follow it.

   Claude Code reports its finding first. Check it, then let it fix. Test, then commit.

4. **PO approval, supplier PI, import LC (NEW-01)**
   > Read docs/standardmh/02_Prompt_NEW-01_PO_Approval_Supplier_PI_Import_LC.md and follow it.

   Claude Code gives a plan first. Check that it reuses the CS approval-step design from `deemed_vendor_portal`, then approve. Test the demo walk-through, then commit.

5. **Damage / short claim (NEW-05)**: optional before the client meeting; useful for the demo and for other deemed exporters.
   > Read docs/standardmh/04_Prompt_NEW-05_Damage_Short_Claim.md and follow it.

   Plan first, then build. Test, then commit.

After step 4: **C&F reports + truck manifest (NEW-03, file 05)**, then **claim (NEW-05, file 04)**. Both are client-confirmed; `CLAUDE_TASKS.md` has them as steps 5 and 6.

**Not now:** Part B (wait for the client's answers) and the Part C items NEW-04, NEW-07, NEW-08 (build only after the client confirms or the deal is signed; they are billable customization).

## Module map (where things live)

| Area | Module |
|---|---|
| Carton estimation (CRM) | `deemed_carton_estimation` |
| PI, Master PI, export LC, Mushok 6.3 | `deemed_proforma_lc` |
| Supplier portal, requisition, quotations, CS approval | `deemed_vendor_portal` |
| Import route, operation types, package | `deemed_export_business` |
| Bond licence | `deemed_bond_license` |
| Documents folder per order | `deemed_order_documents` |
| Sales price from cost + margin | `deemed_price_margin` |
| BIN, TIN, Taka in words | `deemed_bd_localization` |

## Other files from 4 Dec (not in this repo on purpose)

These are in the Claude chat of 4 Dec, and are client or commercial documents, not code:

- `StandardMH_Revised_Estimate_Inquiry_to_Payment.xlsx`: internal remaining-effort estimate.
- `StandardMH_Group_Commercial_Proposal_v2.0_draft.xlsx`: client-facing. Fill in the day rate and licence fee first.
- `INTERNAL_StandardMH_Prototype_Investment.xlsx`: internal only. Prototype effort since 13 Nov and the licence pricing guide.

Keep the pricing files out of this repository, because the modules are published on the Odoo Apps Store.

## Track your time

Every day spent on the steps above is pre-sales investment. Add it to the INTERNAL investment sheet: it sets the licence-fee floor.
