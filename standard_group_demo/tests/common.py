from datetime import date

from odoo.fields import Command


def lc_accepted(order):
    """The order's import LC, its documents received and accepted (the Customs Assessment
    needs it)"""
    env = order.env
    env['purchase.supplier.pi'].sudo()._submit(
        order, {'pi_number': 'PI-%s' % order.name, 'pi_date': date.today(), 'amount': order.amount_total,
                'currency_id': order.currency_id.id}, [('pi.pdf', b'%PDF-1.4 test')], order.partner_id).action_accept()
    lc = env['purchase.import.lc'].create({'order_id': order.id})
    lc.write({'state': 'opened'})
    lc._do_docs_received(date.today())
    lc.state = 'accepted'  # not _do_accept: no bill nor payment here
    return lc


def customs_documents(picking):
    """What an import step cannot be validated without: the mandatory documents of a Customs
    Assessment uploaded, a truck on a Customs Release & Dispatch (nothing on another step)"""
    if picking._sg_is_customs():
        for document in picking._sg_missing_documents():
            picking._sg_upload_document(document, 'document.pdf', b'%PDF-1.4 test')
    if picking._sg_truck_missing():
        picking.sg_truck_ids = [Command.create({'name': 'CTG-TA-11-9999'})]
