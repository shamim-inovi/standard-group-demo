from odoo import SUPERUSER_ID, api

from odoo.addons.standard_group_demo.models.stock_picking_type import SG_MANDATORY_DOCUMENTS


def migrate(cr, version):
    """The Bill of Entry and the Customs Assessment Notice mandatory at the Customs Assessment, once
    (a later change on the operation type stays); their open activities no longer say optional"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    customs = env.ref('standard_group_demo.pkg_picking_type_import_customs', raise_if_not_found=False)
    if not customs:
        return
    documents = customs.sg_document_ids.filtered(lambda d: d.name.strip().lower() in SG_MANDATORY_DOCUMENTS)
    documents.optional = False
    pickings = env['stock.picking'].search([('picking_type_id', '=', customs.id), ('state', 'not in', ('done', 'cancel'))])
    for activity in pickings.activity_ids:
        document = documents.filtered(lambda d: d._sg_is_activity(activity))[:1]
        if document:
            activity.summary = env._("Upload: %s", document.name)
