from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class SalePiSendWizard(models.TransientModel):
    """Which PI version to email: then the email composer, with that version's PDF"""
    _name = 'sale.pi.send.wizard'
    _description = "Send Proforma Invoice"

    order_id = fields.Many2one('sale.order', required=True, ondelete='cascade')
    version_id = fields.Many2one('sale.order.pi.version', string="PI Version", required=True,
                                 domain="[('order_id', '=', order_id)]")
    version_note = fields.Char(related='version_id.note')
    version_date = fields.Datetime(related='version_id.create_date', string="Issued On")
    currency_id = fields.Many2one(related='version_id.currency_id')
    version_amount = fields.Monetary(related='version_id.amount_total', string="Total")
    latest = fields.Boolean(compute='_compute_latest')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        order = self.env['sale.order'].browse(res.get('order_id'))
        if order and 'version_id' in fields_list:
            res['version_id'] = order._latest_pi_version().id
        return res

    @api.depends('version_id')
    def _compute_latest(self):
        for wizard in self:
            wizard.latest = wizard.version_id == wizard.order_id._latest_pi_version()

    def _body(self):
        version, order = self.version_id, self.order_id
        ref = Markup(' (%s)') % order.client_order_ref if order.client_order_ref else ''
        return Markup(
            '<p>%s</p><p>%s <strong>%s</strong> %s%s, %s <strong>%s</strong>.</p><p>%s</p><p>%s</p>') % (
            self.env._("Dear %s,", order.partner_id.name),
            self.env._("Please find attached our Proforma Invoice"), version.display_name,
            self.env._("for your order"), ref, self.env._("amounting to"),
            version.currency_id.format(version.amount_total),
            self.env._("Kindly open the back-to-back LC as per the terms of the PI."),
            self.env._("Do not hesitate to contact us if you have any questions."))

    def action_continue(self):
        self.ensure_one()
        version = self.version_id
        if not version.attachment_id:
            raise UserError(self.env._("This PI version has no PDF."))
        order = self.order_id
        # the attachment sent is a copy (the version keeps its own)
        attachment = version.attachment_id.copy({'res_model': 'mail.compose.message', 'res_id': 0})
        ctx = {
            'default_model': 'sale.order',
            'default_res_ids': order.ids,
            'default_composition_mode': 'comment',
            'default_email_layout_xmlid': 'mail.mail_notification_layout_with_responsible_signature',
        }
        composer = self.env['mail.compose.message'].with_context(ctx).create({
            'model': 'sale.order',
            'res_ids': str(order.ids),
            'composition_mode': 'comment',
            'message_type': 'comment',
            'subject': self.env._("Proforma Invoice %(pi)s - %(company)s", pi=version.display_name,
                                  company=order.company_id.name),
            'body': self._body(),
            'partner_ids': [Command.set(order.partner_id.ids)],
            'attachment_ids': [Command.set(attachment.ids)],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Send Proforma Invoice"),
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'res_id': composer.id,
            'target': 'new',
            'context': ctx,
        }
