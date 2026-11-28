from collections import defaultdict

from markupsafe import Markup, escape

from odoo import fields, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def _bond_applies(self):
        """Whether this order's goods come under the bond license (deducted at their receipt,
        checked at confirmation, committed until then). Every order here; a module that knows
        how the goods are paid narrows it (standard_group_demo: an order against an LC)."""
        self.ensure_one()
        return True

    def button_confirm(self):
        """Check the bond licenses' balance: this order + the confirmed orders not received yet
        against the remaining quantity. Over it: a warning to confirm (logged), or blocked.
        Context `bond_limit_confirmed`: already confirmed by the user. Context
        `bond_limit_no_wizard` (confirmed from another flow): log the warning, no wizard."""
        if self.env.context.get('bond_limit_confirmed'):
            return super().button_confirm()
        over = {}
        for order in self.filtered(lambda o: o.state in ('draft', 'sent')):
            issues = order._bond_limit_issues()
            if issues:
                over[order] = issues
        if not over:
            return super().button_confirm()
        if any(order.company_id.bond_limit_action == 'block' for order in over):
            raise UserError("\n\n".join(order._bond_issues_text(issues) for order, issues in over.items()))
        if self.env.context.get('bond_limit_no_wizard'):
            for order, issues in over.items():
                order._bond_log_confirmation(issues)
            return super().button_confirm()
        wizard = self.env['bond.limit.warning.wizard'].create({
            'order_ids': [fields.Command.set(self.ids)],
            'line_ids': [fields.Command.create({**issue, 'order_id': order.id})
                         for order, issues in over.items() for issue in issues],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Bond License Limit"),
            'res_model': 'bond.limit.warning.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _bond_limit_issues(self):
        """The license items this order goes over, with the numbers (in the license unit)"""
        self.ensure_one()
        if not self._bond_applies():
            return []
        Line = self.env['bond.license.line']
        today = fields.Date.context_today(self)
        ordered = defaultdict(float)
        for po_line in self.order_line.filtered(lambda l: l.product_id and not l.display_type):
            item = Line._find_for_product(po_line.product_id, today, self.company_id)[0]
            if item:
                ordered[item] += item._to_license_uom(po_line.product_qty, po_line.uom_id)
        issues = []
        for item, qty in ordered.items():
            item.invalidate_recordset(['committed_qty'])  # not stored: never from an old cache
            committed = item.committed_qty
            if item.uom_id.compare(qty + committed, item.remaining_qty) > 0:
                issues.append({
                    'item_id': item.id,
                    'permitted_qty': item.permitted_qty,
                    'used_qty': item.used_qty,
                    'committed_qty': committed,
                    'order_qty': qty,
                    'shortfall_qty': qty + committed - item.remaining_qty,
                })
        return issues

    def _bond_issues_text(self, issues):
        lines = [self.env._("%s goes over the bond license balance:", self.name)]
        for issue in issues:
            item = self.env['bond.license.line'].sudo().browse(issue['item_id'])
            lines.append(self.env._(
                "- %(license)s / %(item)s (%(uom)s): permitted %(permitted)s, used %(used)s, committed "
                "%(committed)s, this order %(order)s, short by %(short)s",
                license=item.license_id.name, item=item.name, uom=item.uom_id.name,
                permitted=_num(issue['permitted_qty']), used=_num(issue['used_qty']),
                committed=_num(issue['committed_qty']), order=_num(issue['order_qty']),
                short=_num(issue['shortfall_qty'])))
        return "\n".join(lines)

    def _bond_log_confirmation(self, issues):
        body = Markup("<p>%s</p><ul>%s</ul>") % (
            self.env._("Confirmed over the bond license balance by %s:", self.env.user.name),
            Markup("").join(Markup("<li>%s</li>") % escape(text)
                            for text in self._bond_issues_text(issues).split("\n")[1:]),
        )
        self.message_post(body=body, message_type='comment', subtype_xmlid='mail.mt_note')


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    bond_balance = fields.Char(
        string='Bond License', compute='_compute_bond_balance', compute_sudo=True,
        help="The bond license item of this product today, and its balance")

    def _compute_bond_balance(self):
        Line = self.env['bond.license.line']
        today = fields.Date.context_today(self)
        for po_line in self:
            item = Line._find_for_product(po_line.product_id, today, po_line.company_id)[0] \
                if po_line.product_id and po_line.company_id and po_line.order_id._bond_applies() else False
            po_line.bond_balance = item._balance_label() if item else False

    def _bond_to_deduct(self):
        """Ordered and not deducted yet, in the product's unit: the license is deducted at the
        receipt, or later on an import route (customs release), not when the goods leave the vendor"""
        self.ensure_one()
        ordered = self.uom_id._compute_quantity(self.product_qty, self.product_id.uom_id, round=False)
        deductions = self.env['bond.license.deduction'].sudo().search([
            ('purchase_id', '=', self.order_id.id), ('product_id', '=', self.product_id.id),
            ('type', 'in', ('receipt', 'return')), ('move_id', '!=', False)])
        deducted = sum(d.qty_product_uom for d in deductions
                       if (d.move_id._bond_purchase_line() or d.move_id.origin_returned_move_id.purchase_line_id) == self)
        return ordered - deducted


def _num(value):
    return '{:,.2f}'.format(value)
