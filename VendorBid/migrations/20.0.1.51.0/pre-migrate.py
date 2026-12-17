def migrate(cr, version):
    """The requisition's Vendor Questions tab (vb_question_message_ids) is gone in 20.0.1.51.0: the
    questions are in the requisition's chatter. Its view removed before the update, which
    validates the requisition form (with the views inheriting it) before deleting old records"""
    cr.execute("""
        DELETE FROM ir_ui_view WHERE id IN (
            SELECT res_id FROM ir_model_data
             WHERE module = 'VendorBid' AND name = 'view_supplies_rfp_form_vb_questions' AND model = 'ir.ui.view')
    """)
    cr.execute("""
        DELETE FROM ir_model_data
         WHERE module = 'VendorBid' AND name = 'view_supplies_rfp_form_vb_questions' AND model = 'ir.ui.view'
    """)
