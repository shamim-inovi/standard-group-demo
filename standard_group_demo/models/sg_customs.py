from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class StockPicking(models.Model):
    """The customs clearance of an import (Customs Assessment) waits for the C&F Agent, the import
    LC accepted and the mandatory documents: Validate opens a dialog that takes them. The Port
    Discharge (the shipping line's and the port's work) only warns."""
    _inherit = 'stock.picking'

    sg_customs_warning = fields.Char(compute='_compute_sg_customs_warning')

    def _sg_before_customs_types(self):
        types = self.env['stock.picking.type']
        for name in ('discharge', 'customs'):
            types |= self.env.ref('standard_group_demo.pkg_picking_type_import_%s' % name, raise_if_not_found=False) or types
        return types

    def _sg_is_customs(self):
        self.ensure_one()
        customs = self.env.ref('standard_group_demo.pkg_picking_type_import_customs', raise_if_not_found=False)
        return bool(customs) and self.picking_type_id == customs

    def _sg_customs_orders(self):
        """The purchase orders of the goods (sudo: the stock user may not read them)"""
        self.ensure_one()
        picking = self.sudo()
        return picking._grn_moves().purchase_line_id.order_id or picking._sg_import_order()

    def _sg_customs_lcs(self):
        """The orders' import LCs still to accept, opened by the bank already"""
        return self._sg_customs_orders().import_lc_ids.filtered(lambda lc: lc.state in ('opened', 'docs_received'))

    def _sg_customs_lc_missing(self):
        """What of the import LCs is missing: (what the acceptance settles, what it cannot)"""
        to_accept, blocking = [], []
        for order in self._sg_customs_orders():
            lc = order.import_lc_ids.filtered(lambda l: l.state != 'cancelled')[:1]
            if not lc:
                if order.lc_type:
                    blocking.append(self.env._("%s: bought against an LC, no import LC yet", order.name))
            elif lc.state == 'opened':
                to_accept.append(self.env._("%(order)s: the documents of the import LC %(lc)s are not received, "
                                            "nor accepted", order=order.name, lc=lc.name))
            elif lc.state == 'docs_received':
                to_accept.append(self.env._("%(order)s: the documents of the import LC %(lc)s are received, "
                                            "not accepted yet", order=order.name, lc=lc.name))
            elif lc.state not in ('accepted', 'paid'):
                blocking.append(self.env._("%(order)s: the import LC %(lc)s is not opened by the bank yet",
                                           order=order.name, lc=lc.name))
        return to_accept, blocking

    def _sg_missing_documents(self):
        """The mandatory documents (not Optional on the operation type) without a file: a document
        is there when its Upload Document activity was done with a file (Done alone is not enough)"""
        self.ensure_one()
        picking = self.sudo()
        done = picking.env['mail.activity'].with_context(active_test=False).search([
            ('res_model', '=', 'stock.picking'), ('res_id', '=', picking.id), ('date_done', '!=', False),
        ]).filtered('attachment_ids')
        order = picking._sg_customs_orders()[:1]
        return picking.picking_type_id._sg_documents(order).filtered(
            lambda document: not document.optional and not any(document._sg_is_activity(a) for a in done))

    def _sg_customs_missing(self):
        """What the customs clearance still needs (a list of texts)"""
        self.ensure_one()
        missing = [self.env._("%s: no C&F Agent (purchase order, LC & Import tab)", order.name)
                   for order in self._sg_customs_orders() if not order.sg_cf_agent_id]
        for texts in self._sg_customs_lc_missing():
            missing += texts
        if self._sg_is_customs():
            missing += [self.env._("%s: not uploaded", document.name) for document in self._sg_missing_documents()]
        return missing

    @api.depends('picking_type_id', 'state')
    def _compute_sg_customs_warning(self):
        types = self._sg_before_customs_types()
        for picking in self:
            missing = picking._sg_customs_missing() if picking.id and picking.picking_type_id in types \
                and picking.state not in ('done', 'cancel') else []
            picking.sg_customs_warning = self.env._("Needed before the Customs Assessment is validated: %s",
                                                    '; '.join(missing)) if missing else False

    def _sg_check_customs(self):
        for picking in self.filtered(lambda p: p._sg_is_customs()):
            missing = picking._sg_customs_missing()
            if missing:
                raise UserError(self.env._("%(picking)s cannot be validated, the customs clearance needs:\n%(missing)s",
                                           picking=picking.name, missing='\n'.join('- %s' % m for m in missing)))

    def _action_done(self):
        self._sg_check_customs()  # every way to validate
        return super()._action_done()

    def button_validate(self):
        """One Customs Assessment: the dialog that takes what is missing; several: the message"""
        if len(self) == 1 and self._sg_is_customs() and self._sg_customs_missing():
            return self._sg_open_customs_wizard()
        self._sg_check_customs()
        return super().button_validate()

    def _sg_open_customs_wizard(self):
        self.ensure_one()
        to_accept, blocking = self._sg_customs_lc_missing()
        lcs = self._sg_customs_lcs()
        is_manager = self.env.user.has_group('VendorBid.group_supplies_approver')
        if to_accept and not is_manager:
            blocking += [self.env._("%s (a Procurement Manager accepts it)", text) for text in to_accept]
        accept = bool(to_accept) and is_manager
        info = []
        for lc in lcs if accept else ():
            text = self.env._("%(lc)s of %(order)s, LC No. %(number)s, %(amount)s.", lc=lc.name, order=lc.order_id.name,
                              number=lc.lc_number or '-', amount=lc.currency_id.format(lc.amount))
            if lc.lc_type == 'sight':
                text += ' ' + self.env._("At sight: accepting it posts the vendor bill and records the payment of the "
                                         "balance, %s.", lc.currency_id.format(lc.remaining_amount))
            else:
                text += ' ' + self.env._("Usance: the vendor bill falls due at the maturity.")
            info.append(text)
        wizard = self.env['sg.customs.wizard'].create({
            'picking_id': self.id,
            'needs_cf_agent': any(not order.sg_cf_agent_id for order in self._sg_customs_orders()),
            'accept_lc': accept,
            'needs_docs_received': accept and 'opened' in lcs.mapped('state'),
            'lc_info': '\n'.join(info),
            'blocking': '\n'.join(blocking),
            'line_ids': [Command.create({'requirement_id': document.id}) for document in self._sg_missing_documents()],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Customs Clearance: %s", self.name),
            'res_model': wizard._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _sg_upload_document(self, document, file_name, data):
        """The file of a document the transfer asks for: attached, its Upload Document activity done
        (one made when there is none open)"""
        self.ensure_one()
        picking = self.sudo()
        attachment = picking.env['ir.attachment'].create({
            'name': file_name or document.name, 'raw': data, 'res_model': 'stock.picking', 'res_id': picking.id})
        activity = picking.activity_ids.filtered(document._sg_is_activity)[:1] or picking.activity_schedule(
            'mail.mail_activity_data_upload_document', summary=self.env._("Upload: %s", document.name),
            user_id=self.env.uid)
        activity.action_feedback(attachment_ids=attachment.ids)


class SgDocumentRequirement(models.Model):
    _inherit = 'sg.document.requirement'

    def _sg_is_activity(self, activity):
        """An Upload Document activity made for this document (its summary: "Upload...: name")"""
        self.ensure_one()
        return activity.activity_type_id == self.env.ref('mail.mail_activity_data_upload_document', raise_if_not_found=False) \
            and (activity.summary or '').strip().lower().endswith(': %s' % self.name.strip().lower())


class SgCustomsWizard(models.TransientModel):
    _name = 'sg.customs.wizard'
    _description = 'Customs Clearance: What Is Missing'

    picking_id = fields.Many2one('stock.picking', required=True, readonly=True, ondelete='cascade')
    needs_cf_agent = fields.Boolean(readonly=True)
    cf_agent_id = fields.Many2one(
        'res.partner', string='C&F Agent', domain=lambda self: self.env['purchase.order']._sg_cf_agent_domain(),
        help="Set on the purchase order")
    accept_lc = fields.Boolean(readonly=True)
    needs_docs_received = fields.Boolean(readonly=True)
    lc_info = fields.Text(readonly=True)
    docs_received_date = fields.Date(string='Documents Received', default=fields.Date.context_today)
    discrepancy_note = fields.Text(string='Discrepancies')
    acceptance_date = fields.Date(string='Accepted On', default=fields.Date.context_today)
    blocking = fields.Text(readonly=True)
    line_ids = fields.One2many('sg.customs.wizard.line', 'wizard_id', string='Documents')

    def _save(self):
        """The C&F agent and the files given: kept, whatever else is missing"""
        self.ensure_one()
        if self.cf_agent_id:
            self.picking_id._sg_customs_orders().filtered(lambda o: not o.sg_cf_agent_id).sg_cf_agent_id = self.cf_agent_id
        missing = self.picking_id._sg_missing_documents()
        for line in self.line_ids.filtered(lambda l: l.file and l.requirement_id in missing):
            self.picking_id._sg_upload_document(line.requirement_id, line.file_name, bytes(line.file))

    def _accept_lcs(self):
        """The LC's own steps (Documents Received, Accept), with the user's rights"""
        lcs = self.picking_id._sg_customs_lcs()
        if not lcs:
            return
        if not self.env.user.has_group('VendorBid.group_supplies_approver'):
            raise UserError(self.env._("A Procurement Manager accepts the import LC."))
        if self.needs_docs_received and self.docs_received_date and self.acceptance_date \
                and self.docs_received_date > self.acceptance_date:
            raise UserError(self.env._("The LC's documents are received before they are accepted: check the dates."))
        for lc in lcs.with_env(self.env):
            if lc.state == 'opened':
                lc._do_docs_received(self.docs_received_date, self.discrepancy_note)
            lc._do_accept(self.acceptance_date)

    def action_save(self):
        self._save()
        return {'type': 'ir.actions.act_window_close'}

    def action_validate(self):
        self._save()
        if self.accept_lc:
            self._accept_lcs()
        self.picking_id._sg_check_customs()  # still missing: refused, nothing kept
        return self.picking_id.button_validate()


class SgCustomsWizardLine(models.TransientModel):
    _name = 'sg.customs.wizard.line'
    _description = 'Customs Document to Upload'

    wizard_id = fields.Many2one('sg.customs.wizard', required=True, ondelete='cascade')
    requirement_id = fields.Many2one('sg.document.requirement', required=True, ondelete='cascade')
    name = fields.Char(related='requirement_id.name', string='Document')
    file = fields.Binary()
    file_name = fields.Char()
