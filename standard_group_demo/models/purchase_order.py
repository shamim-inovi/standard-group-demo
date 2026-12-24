from odoo import api, models
from odoo.tools import format_amount, format_date


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    @api.model
    def _sg_receipt_type(self, partner, company, picking_type):
        """A foreign supplier (country not the company's) receives by the import route (Shipment
        on Board, data/pkg_import_route_data.xml) instead of the warehouse's Receipts, a local one
        by the Receipts. Any other operation type chosen stays."""
        # sudo: the user may not see the main company's operation types (another company)
        import_type = self.env.ref('standard_group_demo.pkg_picking_type_import_ship', raise_if_not_found=False)
        if not import_type or not partner or import_type.sudo().company_id != company:
            return picking_type
        country = partner.commercial_partner_id.country_id
        foreign = bool(country) and country != company.country_id
        receipts = import_type.sudo().warehouse_id.in_type_id.with_env(self.env)
        if foreign and picking_type == receipts:
            return import_type
        if not foreign and picking_type == import_type:
            return receipts
        return picking_type

    def _sg_set_receipt_type(self):
        for order in self.filtered(lambda o: o.state in ('draft', 'sent')):
            picking_type = self._sg_receipt_type(order.partner_id, order.company_id, order.picking_type_id)
            if picking_type != order.picking_type_id:
                order.picking_type_id = picking_type

    # ---- the supplier's PO page: status cards (views/portal_purchase_status_views.xml) ----------

    def _sg_portal_status_cards(self):
        """The cards above the supplier's PO page: order, Proforma Invoice, import LC, delivery,
        payment, claims. Each: title, icon, value, detail, tone (a Bootstrap colour, of the
        status tag too: 'success' done, 'info' in progress, 'warning' the supplier
        has to act, with `action`, 'danger' cancelled, 'secondary' not started), anchor (its section below), progress (0-100)."""
        self.ensure_one()
        order = self.sudo()
        env = self.env
        _ = env._

        def card(title, icon, value, detail='', tone='secondary', anchor=None, action=None, progress=None):
            return {'title': title, 'icon': icon, 'value': value, 'detail': detail, 'tone': tone,
                    'anchor': anchor, 'action': action, 'progress': progress}

        def amount(value, currency=None):
            return format_amount(env, value, currency or order.currency_id)

        confirmed = order.state == 'purchase'
        cards = []

        # the order
        if order.state in ('draft', 'sent'):
            cards.append(card(_("Order"), 'assignment', _("Request for Quotation"),
                              format_date(env, order.date_order), 'info'))
        elif order.state == 'to approve':
            cards.append(card(_("Order"), 'assignment', _("Being approved"),
                              _("We confirm it shortly"), 'info'))
        elif order.state == 'cancel':
            cards.append(card(_("Order"), 'assignment', _("Cancelled"), '', 'danger'))
        else:
            cards.append(card(_("Order"), 'assignment', _("Confirmed"),
                              _("On %(date)s, %(amount)s", date=format_date(env, order.date_approve or order.date_order),
                                amount=amount(order.amount_total)), 'success'))
        if not confirmed:
            return cards

        # the supplier's Proforma Invoice (needed for the LC)
        pi = order.supplier_pi_id
        pi_label = pi and _("%(number)s (v%(version)s)", number=pi.pi_number, version=pi.version)
        if not pi:
            cards.append(card(_("Proforma Invoice"), 'description', _("Not uploaded"),
                              _("Needed to open the LC") if order.lc_type else '',
                              'warning' if order.lc_type else 'secondary', 'supplier_pi',
                              _("upload your Proforma Invoice") if order.lc_type else None))
        elif pi.state == 'amendment_requested':
            cards.append(card(_("Proforma Invoice"), 'description', _("Amendment requested"), pi_label,
                              'warning', 'supplier_pi', _("upload the amended Proforma Invoice")))
        elif pi.state == 'accepted':
            cards.append(card(_("Proforma Invoice"), 'description', _("Accepted"), pi_label, 'success', 'supplier_pi'))
        else:
            cards.append(card(_("Proforma Invoice"), 'description', _("Under review"), pi_label, 'info', 'supplier_pi'))

        # the import LC: the supplier sees it from its opening on
        lc = order.import_lc_ids.filtered(lambda l: l.state != 'cancelled')[:1]
        if order.lc_type or lc:
            terms = order._lc_label() if order.lc_type else ''
            if not lc or lc.state in ('draft', 'to_approve', 'approved'):
                cards.append(card(_("Import LC"), 'payments', _("Not opened yet"), terms, 'secondary'))
            elif lc.state == 'submitted':
                cards.append(card(_("Import LC"), 'payments', _("At our bank"),
                                  _("Being opened (%s)", terms) if terms else _("Being opened"), 'info'))
            else:
                detail = _("LC %s", lc.lc_number) if lc.lc_number else terms
                if lc.state == 'opened' and not lc.document_ids.filtered('by_supplier'):
                    cards.append(card(_("Import LC"), 'payments', _("Opened"), detail, 'warning', 'import_lc',
                                      _("upload the shipping documents")))
                elif lc.state in ('opened', 'docs_received'):
                    cards.append(card(_("Import LC"), 'payments',
                                      _("Opened") if lc.state == 'opened' else _("Documents received"),
                                      detail, 'info', 'import_lc'))
                elif lc.state == 'accepted':
                    cards.append(card(_("Import LC"), 'payments', _("Accepted"),
                                      _("Matures on %s", format_date(env, lc.maturity_date)) if lc.maturity_date else detail,
                                      'success', 'import_lc'))
                else:
                    cards.append(card(_("Import LC"), 'payments', _("Paid"), detail, 'success', 'import_lc'))

        # the delivery: received against ordered, line by line (weighted by value)
        lines = order.order_line.filtered(lambda l: not l.display_type and l.product_id.type == 'consu' and l.product_qty)
        shipments = order._sg_shipments()
        if lines:
            # an import: received is at the factory's gate, not when shipped (the PO's own quantity)
            arrived = order._sg_arrived_quantities() if shipments else {l: l.qty_received for l in lines}
            weights = [(l.price_subtotal or 1.0, min(arrived[l] / l.product_qty, 1.0)) for l in lines]
            received = round(100 * sum(w * r for w, r in weights) / sum(w for w, r in weights))
            if received >= 100:
                cards.append(card(_("Delivery"), 'local_shipping', _("Received"), _("All goods received"),
                                  'success', progress=100))
            elif received:
                cards.append(card(_("Delivery"), 'local_shipping', _("%s %% received", received),
                                  _("Rest expected by %s", format_date(env, order.date_planned)) if order.date_planned else '',
                                  'info', progress=received))
            elif shipments and all(p.state == 'done' for p in shipments):
                shipped = max(p.sg_shipped_date or p.date_done.date() for p in shipments)
                cards.append(card(_("Delivery"), 'local_shipping', _("Shipped"),
                                  _("On %s, on its way to us", format_date(env, shipped)), 'info', 'sg_shipment', progress=0))
            else:
                cards.append(card(_("Delivery"), 'local_shipping', _("To ship"),
                                  _("Expected by %s", format_date(env, order.date_planned)) if order.date_planned else '',
                                  'info', 'sg_shipment' if shipments else None, progress=0))

        # payment: the posted bills
        bills = order.invoice_ids.filtered(lambda m: m.state == 'posted' and m.move_type == 'in_invoice')
        if not bills:
            cards.append(card(_("Payment"), 'attach_money', _("Not billed yet"), '', 'secondary'))
        else:
            due = sum(bills.mapped('amount_residual'))
            total = sum(bills.mapped('amount_total'))
            if all(b.payment_state in ('paid', 'in_payment') for b in bills):
                cards.append(card(_("Payment"), 'attach_money', _("Paid"), amount(total, bills[0].currency_id),
                                  'success', progress=100))
            else:
                dates = [d for d in bills.filtered(lambda b: b.amount_residual).mapped('invoice_date_due') if d]
                detail = _("%(amount)s due on %(date)s", amount=amount(due, bills[0].currency_id),
                           date=format_date(env, min(dates))) if dates else amount(due, bills[0].currency_id)
                paid = round(100 * (total - due) / total) if total else 0
                cards.append(card(_("Payment"), 'attach_money', _("Partly paid") if paid else _("Billed"),
                                  detail, 'info', progress=paid))

        # claims sent to the supplier
        claims = order.claim_ids.filtered(lambda c: c.state not in ('draft', 'cancelled'))
        waiting = claims.filtered(lambda c: c.state == 'submitted')
        if not claims:
            cards.append(card(_("Claims"), 'flag', _("None"), _("No shortage or damage"), 'success'))
        elif waiting:
            cards.append(card(_("Claims"), 'flag', _("%s to answer", len(waiting)),
                              amount(sum(waiting.mapped('amount_claimable')), waiting[0].currency_id),
                              'warning', 'supplier_claims',
                              _("reply to claim %s", ', '.join(waiting.mapped('name')))))
        else:
            open_claims = claims.filtered(lambda c: c.state == 'supplier_replied')
            cards.append(card(_("Claims"), 'flag',
                              _("%s under review", len(open_claims)) if open_claims else _("%s closed", len(claims)),
                              amount(sum(claims.mapped('amount_claimable')), claims[0].currency_id),
                              'info' if open_claims else 'secondary', 'supplier_claims'))
        return cards

    def _bond_applies(self):
        """Standard Group: the bond license covers what is bought against an LC (LC Type, local or
        foreign supplier); a usual purchase is not deducted"""
        return super()._bond_applies() and bool(self.lc_type)

    @api.onchange('partner_id')
    def _onchange_partner_id_sg_import(self):
        for order in self:
            order.picking_type_id = self._sg_receipt_type(order.partner_id, order.company_id, order.picking_type_id)

    @api.model
    def _sg_quoted_claim_tolerance(self, value):
        """The tolerance % posted by the vendor's portal form, between 0 and 100, or None"""
        try:
            tolerance = float(value)
        except (TypeError, ValueError):
            return None
        return tolerance if 0 <= tolerance <= 100 else None

    @api.model_create_multi
    def create(self, vals_list):
        # the vendor's quoted claim tolerance (the portal's quotation, controllers/portal.py)
        tolerance = self.env.context.get('sg_quoted_claim_tolerance')
        if tolerance is not None:
            for vals in vals_list:
                if vals.get('rfp_id') and 'claim_tolerance' not in vals:
                    vals['claim_tolerance'] = tolerance
        orders = super().create(vals_list)
        # the operation type given (the form's, after the partner onchange) stays
        for order, vals in zip(orders, vals_list):
            if 'picking_type_id' not in vals:
                order._sg_set_receipt_type()
        return orders

    def write(self, vals):
        res = super().write(vals)
        # an operation type chosen by hand (an air shipment straight to the factory) stays
        if 'partner_id' in vals and 'picking_type_id' not in vals:
            self._sg_set_receipt_type()
        return res


class StockRule(models.Model):
    _inherit = 'stock.rule'

    def _make_po_get_domain(self, company_id, values, partner):
        """The replenishment of a foreign supplier's products joins its draft PO on the import
        route (operation type set by _prepare_purchase_order)"""
        domain = super()._make_po_get_domain(company_id, values, partner)
        picking_type = self.env['purchase.order']._sg_receipt_type(partner, company_id, self.picking_type_id)
        if picking_type == self.picking_type_id:
            return domain
        return tuple(('picking_type_id', '=', picking_type.id) if isinstance(term, tuple) and term[:2] == ('picking_type_id', '=')
                     else term for term in domain)

    def _prepare_purchase_order(self, company_id, origins, values):
        """A replenishment PO to a foreign supplier: on the import route"""
        vals = super()._prepare_purchase_order(company_id, origins, values)
        partner = self.env['res.partner'].browse(vals['partner_id'])
        picking_type = self.env['purchase.order']._sg_receipt_type(
            partner, company_id, self.env['stock.picking.type'].browse(vals.get('picking_type_id')))
        vals['picking_type_id'] = picking_type.id
        return vals
