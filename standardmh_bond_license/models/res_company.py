from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    bond_limit_action = fields.Selection(
        [('warn', 'Warn'), ('block', 'Block')], string='Bond Limit Action', default='warn', required=True,
        help="When a purchase order goes over a bond license's remaining balance on confirmation: "
             "warn (the buyer confirms, logged in the chatter) or block.")
    bond_responsible_id = fields.Many2one(
        'res.users', string='Bond Responsible',
        help="Gets the bond license activities (low balance, expiry, receipt without license). "
             "Empty: the first Bond Manager of the company.")

    def _bond_responsible_user(self):
        """Who gets the bond license activities"""
        self.ensure_one()
        if self.bond_responsible_id:
            return self.bond_responsible_id
        managers = self.env.ref('standardmh_bond_license.group_bond_manager').sudo().all_user_ids
        managers = managers.filtered(lambda u: self in u.company_ids and not u.share)
        return managers.sorted('id')[:1] or self.env.user
