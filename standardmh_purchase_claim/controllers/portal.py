from odoo import http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal

MAX_FILE_SIZE = 20 * 1024 * 1024


class SupplierClaimPortal(CustomerPortal):
    """The supplier's claims: listed on its PO page, one page each with the reply form"""

    def _claim(self, claim_id, access_token=None):
        claim = self._document_check_access('purchase.supplier.claim', claim_id, access_token=access_token)
        if claim.state == 'draft':
            raise MissingError(request.env._("This claim is not submitted."))
        return claim

    @http.route('/my/claims/<int:claim_id>', type='http', auth='public', website=True)
    def portal_supplier_claim(self, claim_id, access_token=None, **kw):
        try:
            claim = self._claim(claim_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        values = self._get_page_view_values(claim, access_token, {
            'claim': claim,
            'page_name': 'supplier_claim',
            'reply_error': kw.get('reply_error'),
            'reply_success': kw.get('reply_success'),
            'can_reply': claim.state == 'submitted' and not request.env.user._is_public(),
        }, 'my_claims_history', False)
        return request.render('standardmh_purchase_claim.portal_supplier_claim_page', values)

    @http.route('/my/claims/<int:claim_id>/reply', type='http', auth='user', methods=['POST'], website=True)
    def portal_supplier_claim_reply(self, claim_id, access_token=None, **post):
        try:
            claim = self._claim(claim_id, access_token)
            user = request.env.user
            if user.share and user.commercial_partner_id != claim.partner_id.commercial_partner_id:
                raise AccessError(request.env._("This claim is not yours."))
        except (AccessError, MissingError):
            return request.redirect('/my')
        url = '/my/claims/%s?access_token=%s' % (claim.id, claim.access_token or '')
        if claim.state != 'submitted':
            # a second click or a page opened before the reply: the page shows the reply already given
            return request.redirect(url)
        try:
            files = []
            for upload in request.httprequest.files.getlist('reply_files'):
                if upload and upload.filename:
                    data = upload.read()
                    if len(data) > MAX_FILE_SIZE:
                        raise UserError(request.env._("%s is over 20 MB.", upload.filename))
                    files.append((upload.filename, data))
            response = post.get('response')
            if response not in ('accept', 'reject', 'propose'):
                raise UserError(request.env._("Choose Accept, Reject or Propose."))
            amount = float(post.get('amount') or 0) if response == 'propose' else 0.0
            claim.sudo()._register_reply(response, amount, (post.get('comment') or '').strip(), files, by_portal=True)
        except (UserError, ValueError) as error:
            return request.redirect('%s&reply_error=%s' % (url, str(error.args[0] if error.args else error)))
        return request.redirect('%s&reply_success=1' % url)
