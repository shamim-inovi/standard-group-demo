from datetime import date


def lc_documents_received(order):
    """The order's import LC, its documents received (the Port Discharge needs them)"""
    env = order.env
    env['purchase.supplier.pi'].sudo()._submit(
        order, {'pi_number': 'PI-%s' % order.name, 'pi_date': date.today(), 'amount': order.amount_total,
                'currency_id': order.currency_id.id}, [('pi.pdf', b'%PDF-1.4 test')], order.partner_id).action_accept()
    lc = env['purchase.import.lc'].create({'order_id': order.id})
    lc.write({'state': 'opened'})
    lc._do_docs_received(date.today())
    return lc
