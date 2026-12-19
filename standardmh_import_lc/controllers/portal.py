from odoo import http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal

MAX_FILE_SIZE = 20 * 1024 * 1024


class ImportLcPortal(CustomerPortal):
    """The supplier's PO page (Our Orders): its Proforma Invoice uploads and the import LC's
    shipping documents"""

    def _supplier_order(self, order_id, access_token=None):
        """The order the logged-in supplier may upload to: its own (portal rule), or any for an
        internal user"""
        order = self._document_check_access('purchase.order', order_id, access_token=access_token)
        user = request.env.user
        if user._is_public():
            raise AccessError(request.env._("Log in to upload."))
        if user.share and user.commercial_partner_id != order.partner_id.commercial_partner_id:
            raise AccessError(request.env._("This order is not yours."))
        return order

    def _uploaded_files(self, field):
        files = []
        for upload in request.httprequest.files.getlist(field):
            if not upload or not upload.filename:
                continue
            data = upload.read()
            if len(data) > MAX_FILE_SIZE:
                raise UserError(request.env._("%s is over 20 MB.", upload.filename))
            files.append((upload.filename, data))
        return files

    def _back(self, order, anchor, **params):
        url = order.sudo().get_portal_url()
        query = '&'.join(f'{k}={v}' for k, v in params.items())
        sep = '&' if '?' in url else '?'
        return request.redirect(f"{url}{sep}{query}#{anchor}" if query else f"{url}#{anchor}")

    @http.route('/my/purchase/<int:order_id>/supplier_pi', type='http', auth='user', methods=['POST'], website=True)
    def portal_supplier_pi_upload(self, order_id, access_token=None, **post):
        try:
            order = self._supplier_order(order_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        try:
            files = self._uploaded_files('pi_files')
            if not files:
                raise UserError(request.env._("Attach the PI file."))
            if not post.get('pi_number') or not post.get('pi_date') or not post.get('amount'):
                raise UserError(request.env._("The PI number, date and amount are required."))
            currency = request.env['res.currency'].sudo().browse(int(post.get('currency_id') or 0)).exists() \
                or order.currency_id
            request.env['purchase.supplier.pi']._submit(order, {
                'pi_number': post['pi_number'].strip(),
                'pi_date': post['pi_date'],
                'amount': float(post['amount']),
                'currency_id': currency.id,
                'supplier_note': (post.get('supplier_note') or '').strip() or False,
            }, files, request.env.user.partner_id)
        except (UserError, ValueError) as error:
            return self._back(order, 'supplier_pi', pi_error=str(error.args[0] if error.args else error))
        return self._back(order, 'supplier_pi', pi_success=1)

    @http.route('/my/purchase/<int:order_id>/lc_document', type='http', auth='user', methods=['POST'], website=True)
    def portal_lc_document_upload(self, order_id, access_token=None, **post):
        try:
            order = self._supplier_order(order_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        try:
            lc = order.sudo().import_lc_id
            if not lc or lc.state not in lc._portal_states():
                raise UserError(request.env._("The LC of this order is not opened yet."))
            files = self._uploaded_files('document_file')
            if not files:
                raise UserError(request.env._("Attach the document."))
            doc_type = request.env['purchase.import.lc.document.type'].sudo().browse(
                int(post.get('type_id') or 0)).exists()
            for name, data in files:
                lc._portal_upload_document(doc_type, name, data, (post.get('note') or '').strip(),
                                           request.env.user.partner_id)
        except (UserError, ValueError) as error:
            return self._back(order, 'import_lc', doc_error=str(error.args[0] if error.args else error))
        return self._back(order, 'import_lc', doc_success=1)

    @http.route('/my/purchase/<int:order_id>/lc_file/<string:kind>/<int:record_id>', type='http', auth='user',
                website=True)
    def portal_lc_file(self, order_id, kind, record_id, access_token=None, **kw):
        """A file of the order's PI or import LC, downloaded by its supplier"""
        try:
            order = self._supplier_order(order_id, access_token).sudo()
        except (AccessError, MissingError):
            return request.redirect('/my')
        if kind == 'pi':
            attachment = order.supplier_pi_ids.attachment_ids.filtered(lambda a: a.id == record_id)
        else:
            # only what the page shows the supplier: its own uploads and the LC copy (not the
            # company's papers or the bank's documents)
            lcs = order.import_lc_ids.filtered(lambda lc: lc.state in lc._portal_states())
            document = (lcs.document_ids.filtered('by_supplier') | lcs.lc_copy_ids).filtered(
                lambda d: d.id == record_id)
            attachment = document._attachments()
        if not attachment:
            return request.not_found()
        stream = request.env['ir.binary']._get_stream_from(attachment[:1])
        if kind != 'pi':
            stream.download_name = document.file_name or stream.download_name
        return stream.get_response(as_attachment=True)
