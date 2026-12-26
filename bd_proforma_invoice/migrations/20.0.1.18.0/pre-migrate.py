def migrate(cr, version):
    """The buyer's answer is asked for an LC, not for an order any more: the dialogs left open
    (temporary records) have no LC"""
    cr.execute("DELETE FROM sale_export_stage_wizard")
