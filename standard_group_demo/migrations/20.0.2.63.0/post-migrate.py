from odoo import SUPERUSER_ID, api

IMPORT_TYPES = ('pkg_picking_type_import_ship', 'pkg_picking_type_import_discharge', 'pkg_picking_type_import_customs',
                'pkg_picking_type_import_release', 'pkg_picking_type_import_gate')


def migrate(cr, version):
    """NEW-03: every import document optional until the client says which are mandatory (fix list
    Q-15); the C&F reports are added by the data (_sg_seed_cf_reports). Once: later edits stay."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    for name in IMPORT_TYPES:
        picking_type = env.ref('standard_group_demo.%s' % name, raise_if_not_found=False)
        if picking_type:
            picking_type.sg_document_ids.filtered(lambda d: not d.optional).optional = True
