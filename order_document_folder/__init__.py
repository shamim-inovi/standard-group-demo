from . import models


def _file_existing_attachments(env):
    """File the attachments the orders and their documents had before the install"""
    env['ir.attachment']._order_documents_file_existing()
