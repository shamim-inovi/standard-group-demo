{
    'name': "Standard Group Demo",
    'summary': "Demo configuration and data for the Standard Group business case",
    'description': """
Loads the Standard Group business case on top of the standard apps.
Everything is loaded as regular data (not demo data), so it also loads on an
Odoo.sh production build.
    """,
    'author': "Shamim Hossen",
    'category': 'Hidden',
    'version': '20.0.2.92.0',
    'license': 'LGPL-3',
    'depends': [
        'contacts',
        'product',
        'uom',
        'stock',
        'sale_management',
        'purchase',
        'purchase_stock',  # buying raw materials from their vendor
        'mrp',
        'stock_landed_costs',  # transport added to the stock value of a receipt
        'accountant',
        'l10n_bd',  # Bangladesh chart of accounts, company in BDT
        'VendorBid',  # vendor registration and RFP bidding on the portal (in this repo)
        'carton_estimation',  # quotation Estimation button: carton cost from size, ply, GSM (in this repo)
        'sale_price_margin',  # Action > Update Sales Price: cost + margin % (in this repo)
        'bd_proforma_invoice',  # Proforma Invoice for local back-to-back LC (in this repo)
        'standardmh_bond_license',  # customs bond license: raw material receipts deducted (in this repo)
        'standardmh_import_lc',  # PO approval, supplier PI, import LC (in this repo)
        'quality_control',  # quality checks at WH/Quality Control (3-step receipt)
        'order_document_folder',  # a Documents folder per SO / PO with its files (in this repo)
        'standardmh_purchase_claim',  # shortage / damage / quality claims to suppliers (in this repo)
        'standardmh_portal_dashboard',  # the supplier's / customer's numbers on the portal (in this repo)
    ],
    'data': [
        'security/ir.access.csv',
        'data/pkg_company_data.xml',
        # the procurement demo mode: Demo Quotations on open requisitions (install only)
        'data/pkg_procurement_demo_data.xml',
        'data/pkg_uom_data.xml',
        'data/pkg_vendor_data.xml',
        # paper reels (liner and fluting) bought by the mill's reel, stocked in kg, one lot per reel
        'data/pkg_paper_reel_data.xml',
        # starch, ink and stitching wire: bought by bag/drum/coil, stocked in kg, by lot
        'data/pkg_consumable_data.xml',
        # foreign suppliers (China, Singapore, Malaysia, Thailand), bought from in USD
        'data/pkg_vendor_foreign_data.xml',
        # import route: on sea, Chattogram port, customs, road, then WH/Input (foreign suppliers)
        'data/pkg_import_route_data.xml',
        # what an import step did not receive, without backorder: off the road, to Missing Goods
        'data/pkg_import_missing_data.xml',
        # one account for those goods and the supplier's credit note for them (a setting)
        'data/pkg_shortage_account_data.xml',
        'views/sg_shortage_account_views.xml',
        # the shortage claim's result: lost stock value, settled amount, net loss (BDT), links
        'views/sg_claim_result_views.xml',
        # quality checks at WH/Quality Control: reels (condition, moisture, GSM, deckle, strength), consumables
        'data/pkg_quality_data.xml',
        # quality checks list: Actions > Pass, several checks at once
        'views/quality_check_views.xml',
        # reordering rules (min/max in kg, Buy) for every raw material
        'data/pkg_orderpoint_data.xml',
        # landed cost services (transport, sea freight, marine insurance, C&F, import duty)
        'data/pkg_landed_cost_data.xml',
        # their vendors: shipping lines, insurers, C&F agents, transporters
        'data/pkg_vendor_landed_cost_data.xml',
        # work centers: corrugator, printer-slotter, stitcher, bundling, each with an alternative (work orders on)
        'data/pkg_workcenter_data.xml',
        # Carton Box: 2 variants (3 ply 300x200x200, Standard and Heavy), one BoM each (per 100), pricelist
        'data/pkg_carton_data.xml',
        # pricelists: Standard Group Price List (regular), Special Price List (5 % off)
        'data/pkg_pricelist_data.xml',
        # the quotation's carton Estimation: the carton and reel products and attributes
        'data/pkg_carton_estimation_data.xml',
        'data/pkg_crm_data.xml',
        # the procurement team (VendorBid): an officer, two managers for maker-checker
        'data/pkg_user_data.xml',
        'data/pkg_cs_approval_data.xml',
        'data/pkg_import_lc_data.xml',
        'data/pkg_user_signature_data.xml',
        # the bond license 2026-27: liner, fluting, starch (after the users: its groups)
        'data/pkg_bond_license_data.xml',
        # deemed export: registrations, advising bank, LC 120 days term, a local garment buyer
        'data/pkg_deemed_export_data.xml',
        # Goods Receipt Note: the receipts' Print button
        'report/grn_report.xml',
        # the truck manifest and the gate's check: mismatch report (PDF), the trucks' views
        'report/gate_mismatch_report.xml',
        'views/sg_import_truck_views.xml',
        'views/sg_customs_views.xml',
        # Validate on a Customs Release & Dispatch: the truck's form; its number on the Gate Entry
        'views/sg_release_truck_views.xml',
        # a receipt's missing lot numbers, made by the system (at Validate, or its button)
        'views/sg_receipt_lot_views.xml',
        # C&F reports (core documents), C&F agents, the gate mismatch email (after the report)
        'data/pkg_cf_data.xml',
        # the trucks' transport agency and charge: Pay Transport (bill, landed cost, payment)
        'data/pkg_transport_data.xml',
        'views/sg_transport_views.xml',
        # the import's C&F agent: Pay C&F Agent (bill, landed cost, payment)
        'views/sg_cnf_payment_views.xml',
        # claims (NEW-05): rejected location for failed checks, the claims in the Procurement menu
        'data/pkg_claim_data.xml',
        # operation types: the documents to upload (an activity for each, on every transfer)
        'views/stock_picking_type_views.xml',
        # lot numbers per variant: Lot Code on products and attribute values
        'views/product_lot_code_views.xml',
        # the vendor's claim tolerance % on its portal quotation (claims setting), copied to the PO
        'views/vendorbid_claim_tolerance_views.xml',
        # the supplier's PO page: status cards (order, PI, LC, delivery, payment, claims)
        'views/portal_shipment_views.xml',
        'views/portal_purchase_status_views.xml',
    ],
    'assets': {
        # the supplier's PO page: its sections as cards (views/portal_purchase_status_views.xml)
        'web.assets_frontend': ['standard_group_demo/static/src/scss/portal_purchase.scss'],
    },
    'post_init_hook': 'post_init_hook',
}
