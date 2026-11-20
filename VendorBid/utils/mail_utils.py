from odoo.api import Environment
from .common import get_descendant_category_ids

def get_smtp_server_email(env: Environment):
    """
    The sender of VendorBid's emails: the login of the first outgoing mail server when it is an
    email address, else Odoo's default sender (the company's alias domain, e.g.
    notifications@<domain>, as on Odoo.sh), else the company's email. Never empty: an empty
    sender makes Odoo refuse the email when no alias domain is set.
    """
    mail_server = env['ir.mail_server'].sudo().search([], order='sequence', limit=1)
    if mail_server.smtp_user and '@' in mail_server.smtp_user:
        return mail_server.smtp_user
    # a request without a user (auth='none') has no company: take the main one
    company = env.company or env['res.company'].sudo().search([], limit=1)
    return (
        env['ir.mail_server'].sudo().with_company(company)._get_default_from_address()
        or company.sudo().email_formatted
        or None
    )

def get_approver_emails(env: Environment) -> str:
    group = env.ref('VendorBid.group_supplies_approver')
    approvers = env['res.users'].sudo().search([('all_group_ids', 'in', group.id)])
    # the user's email address: a login is not always one (e.g. "admin")
    email_list = [user.email or user.login for user in approvers]
    return ','.join(email_list)

def get_reviewers(env: Environment) -> str:
    group = env.ref('VendorBid.group_supplies_reviewer')
    reviewers = env['res.users'].sudo().search([('all_group_ids', 'in', group.id)])
    return reviewers

def get_supplier_users(env: Environment, rfp_product_category_id):
    """The vendors' portal users whose product category covers the RFP's."""
    def partner_is_in_category(partner):
        category_tree = get_descendant_category_ids(partner.product_category_id) if partner.product_category_id else []
        return rfp_product_category_id.id in category_tree
    
    suppliers = env['res.users'].search([]).filtered(
        lambda u: u.partner_id and u.partner_id.supplier_rank >= 1 and partner_is_in_category(u.partner_id)
    )
    return suppliers

def get_reviewer_emails(env: Environment) -> str:
    group = env.ref('VendorBid.group_supplies_reviewer')
    reviewers = env['res.users'].sudo().search([('all_group_ids', 'in', group.id)])
    email_list = [user.email or user.login for user in reviewers]
    return ','.join(email_list)
