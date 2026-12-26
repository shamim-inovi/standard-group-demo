{
    'name': 'Supplier Claims (Shortage, Damage, Quality)',
    'version': '20.0.1.4.0',
    'summary': 'Claims to suppliers above a tolerance: from a receipt shortage, a failed quality check or by hand',
    'description': """
Supplier claims (CLM/YYYY/####) for a deemed exporter's purchases:

- claim tolerance % (company default, vendor, PO): a shortage within it is not claimed; optionally
  quoted by the vendor (setting), copied to the PO;
- claims from a receipt closed short (no backorder), a failed quality check on a lot (its failure
  location), or by hand from the PO; one open claim per lot;
- submitted to the supplier (PDF by email, the PO's portal page), the supplier accepts, rejects or
  proposes an amount on the portal, once (or the buyer records the reply);
- settled by a vendor credit note, a replacement RFQ, or rejected; rejected goods returned to the
  supplier as a real vendor return;
- claim count and claim % of purchases per supplier.
""",
    'category': 'Inventory/Purchase',
    'author': 'Inovi',
    'license': 'LGPL-3',
    'depends': ['purchase_stock', 'quality_control', 'portal'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence_data.xml',
        'report/claim_report.xml',
        'data/mail_template_data.xml',
        'wizard/wizard_views.xml',
        'views/claim_views.xml',
        'views/purchase_views.xml',
        'views/res_config_settings_views.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
}
