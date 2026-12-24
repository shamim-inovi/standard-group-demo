from datetime import timedelta

from odoo import api, fields, models

# the C&F agent's reports per import step (client-confirmed, 4 Dec 2026): the core documents
SG_CF_REPORTS = {
    'standard_group_demo.pkg_picking_type_import_ship': ('Vessel Report',),
    'standard_group_demo.pkg_picking_type_import_discharge': ('Berthing Report',),
    'standard_group_demo.pkg_picking_type_import_customs': ('Clearance Report',),
    'standard_group_demo.pkg_picking_type_import_release': ('Delivery Report', 'Truck Report'),
}

# the documents the customs clearance cannot do without: Optional unticked on their line (the duty
# challan stays optional: goods under the bond license pay no duty)
SG_MANDATORY_DOCUMENTS = ('bill of entry', 'customs assessment notice')

# documents asked only for some Incoterms: who insures, who ships (by the first words of the name)
SG_DOCUMENT_INCOTERMS = {
    'marine insurance': ('CFR', 'CPT', 'FOB', 'FCA', 'EXW', 'FAS'),
}


class SgDocumentRequirement(models.Model):
    """A document an operation type asks for: an Upload Document activity on its transfers"""
    _name = 'sg.document.requirement'
    _description = 'Document to Upload on an Operation Type'
    _order = 'picking_type_id, core desc, sequence, id'

    picking_type_id = fields.Many2one('stock.picking.type', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Document', required=True)
    incoterm_ids = fields.Many2many(
        'account.incoterms', string='Only for Incoterms',
        help="Asked only when the purchase order has one of these Incoterms (e.g. the marine insurance in "
             "CFR or FOB, where the buyer insures). Empty: always.")
    core = fields.Boolean(help="A core document (the C&F agent's reports): shown first and marked in the activity")
    optional = fields.Boolean(help="Asked, but the transfer can go on without it (the activity says optional). Not optional: the "
                                   "Customs Assessment is validated only once its file is uploaded.")
    date_reference = fields.Selection([
        ('start', "Step start (the previous step done)"),
        ('scheduled', "Transfer's scheduled date (ETA)"),
        ('order', "Purchase order confirmation"),
    ], string='Due From', default='start', required=True)
    days = fields.Integer(string='Days', default=2, help="Due this many days after the reference date")

    def _applies(self, order):
        self.ensure_one()
        return not self.incoterm_ids or (order and order.incoterm_id in self.incoterm_ids)

    def _deadline(self, picking, order):
        self.ensure_one()
        if self.date_reference == 'scheduled' and picking.scheduled_date:
            start = picking.scheduled_date.date()
        elif self.date_reference == 'order' and order and order.date_approve:
            start = order.date_approve.date()
        else:
            start = fields.Date.context_today(picking)
        return start + timedelta(days=self.days)


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    sg_document_names = fields.Text(
        string='Documents to Upload (list)',
        help="Superseded by the document lines (Documents to Upload): the lines are made from it once.")
    sg_document_ids = fields.One2many('sg.document.requirement', 'picking_type_id', string='Documents to Upload')

    def _sg_documents(self, order):
        """The documents asked on a transfer of this type for this purchase order"""
        self.ensure_one()
        return self.sg_document_ids.filtered(lambda d: d._applies(order))

    @api.model
    def _sg_convert_document_names(self):
        """The document lists (text, one per line) as document lines, once per operation type: the
        marine insurance only for the Incoterms where the buyer insures"""
        Incoterm = self.env['account.incoterms'].sudo()
        for picking_type in self.sudo().with_context(active_test=False).search(
                [('sg_document_names', '!=', False), ('sg_document_ids', '=', False)]):
            lines = []
            for sequence, name in enumerate(n.strip() for n in picking_type.sg_document_names.splitlines()):
                if not name:
                    continue
                # the others optional until the client says which are mandatory (fix list Q-15)
                vals = {'name': name, 'sequence': sequence, 'optional': name.lower() not in SG_MANDATORY_DOCUMENTS}
                for prefix, codes in SG_DOCUMENT_INCOTERMS.items():
                    if name.lower().startswith(prefix):
                        vals['incoterm_ids'] = [fields.Command.set(Incoterm.search([('code', 'in', codes)]).ids)]
                lines.append(fields.Command.create(vals))
            picking_type.sg_document_ids = lines

    @api.model
    def _sg_seed_cf_reports(self):
        """Every update: the C&F agent's reports on their import steps, core and first; added when
        missing (by name), so a line edited in Odoo stays as it is"""
        Requirement = self.env['sg.document.requirement'].sudo()
        for xmlid, names in SG_CF_REPORTS.items():
            picking_type = self.env.ref(xmlid, raise_if_not_found=False)
            if not picking_type:
                continue
            first = min(picking_type.sg_document_ids.mapped('sequence') or [10]) - len(names)
            for index, name in enumerate(names):
                line = picking_type.sg_document_ids.filtered(lambda d: d.name.strip().lower() == name.lower())
                if line:
                    line.filtered(lambda d: not d.core).core = True
                else:
                    Requirement.create({'picking_type_id': picking_type.id, 'name': name, 'core': True,
                                        'optional': True, 'sequence': first + index})
