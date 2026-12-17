def migrate(cr, version):
    """The requisition's Vendor Questions smart button (vb_question_count, action_vb_view_questions)
    is a tab since 20.0.1.50.0: its old view removed before the update, which validates the
    requisition form (with the views inheriting it) before loading the new one"""
    cr.execute("""
        DELETE FROM ir_ui_view WHERE id IN (
            SELECT res_id FROM ir_model_data
             WHERE module = 'VendorBid' AND name = 'view_supplies_rfp_form_vb_questions' AND model = 'ir.ui.view')
    """)
    cr.execute("""
        DELETE FROM ir_model_data
         WHERE module = 'VendorBid' AND name = 'view_supplies_rfp_form_vb_questions' AND model = 'ir.ui.view'
    """)
