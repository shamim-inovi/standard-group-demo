from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager
from odoo import http, fields
from odoo.fields import Command
from odoo import _
from odoo.tools import groupby as groupbyelem
from operator import itemgetter
from odoo.http import request, route
from ..utils import controller_utils as utils
from ..utils import schemas
from ..utils import mail_utils
from ..utils.common import get_descendant_category_ids
from pydantic import ValidationError
from ..utils.mail_utils import get_smtp_server_email, get_reviewers, get_reviewer_emails
from odoo.exceptions import AccessDenied
import base64



# Requester self-registration (portal users who post RFPs) is not used for now: the page and its
# website link are off, reviewers create the RFPs. Set to True (and restore the navbar link in
# views/website_views.xml and the "Requesters" menu) to bring it back.
REQUESTER_REGISTRATION_ENABLED = False

class SuppliesPortal(CustomerPortal):

    def _prepare_portal_layout_values(self):
        """
        A vendor's quotations are under "My Quotations": remove Purchase's own "Requests for
        Quotation" card from a vendor's portal home, two quotation cards side by side confuse.
        Removed from the page, not only hidden: the portal shows a card with a counter again
        as soon as its count is not zero.
        """
        values = super()._prepare_portal_layout_values()
        purchase_rfq = request.env.ref('purchase.portal_rfq', raise_if_not_found=False)
        if purchase_rfq and request.env.user.partner_id.commercial_partner_id.supplier_rank > 0:
            if 'portal_cards' in values:
                values['portal_cards'] -= purchase_rfq
            if 'portal_hidden_cards' in values:
                values['portal_hidden_cards'] -= purchase_rfq
            for category, entries in values.get('portal_entries', {}).items():
                values['portal_entries'][category] = entries - purchase_rfq
        return values
    @http.route(['/my/supplies', '/my/supplies/page/<int:page>'], auth='user', website=True)
    def supplies_portal(self, page=1, sortby=None, search=None, search_in=None, groupby=None, **kw):
        """
        Render the list view of RFPs (Requests for Purchase) in the supplier portal.

        Provides pagination, sorting, searching, and grouping functionality for the supplier's RFPs.
        The view allows suppliers to filter RFPs by name or view all, sort them by date or name,
        and group them by required date or status.

        Args:
            page (int): Current page number for pagination. Default is 1.
            sortby (str): Sorting key ('date' or 'name'). Default is 'date'.
            search (str): Search query string.
            search_in (str): Field to search in ('all' or 'name'). Default is 'name'.
            groupby (str): Field to group RFPs by ('required_date' or 'state'). Default is 'state'.
            **kw: Additional keyword arguments (not used).

        Returns:
            werkzeug.wrappers.Response: Rendered HTML view of the RFP list page with sorting,
            searching, grouping, and pagination applied.
        """

        limit = 5
        searchbar_sortings = {
            'date': {'label': 'Newest', 'order': 'date_approve desc'},
            'name': {'label': 'Name', 'order': 'rfp_number'},
        }
        # a supplier only sees the RFPs open for bidding (all "Approved"): grouping by status
        # would show a single "Approved" group, so suppliers get no grouping by default
        is_supplier = request.env.user.partner_id.supplier_rank > 0
        groupby_list = {
            'none': {'input': '', 'label': _('None')},
            'required_date': {'input': 'required_date', 'label': _('Required Date')},
        }
        if not is_supplier:
            groupby_list['state'] = {'input': 'state', 'label': _('Status')}
        search_in = search_in or 'name'
        order = searchbar_sortings[sortby]['order'] if sortby else 'date_approve desc'
        if groupby not in groupby_list:
            groupby = 'none' if is_supplier else 'state'
        search_list = {
            'all': {'label': _('All'), 'input': 'all', 'domain': []},
            'name': {'label': _('Name'), 'input': 'rfp_number', 'domain': [('rfp_number', 'ilike', search)]},
        }
        sortby = sortby or 'date'
        search_domain = utils.get_rfp_general_search_domain(request.env)
        search_domain += search_list[search_in]['domain']
        rfp_count = request.env['supplies.rfp'].sudo().search_count(search_domain)
        pager = portal_pager(
            url="/my/supplies",
            url_args={'sortby': sortby, 'search_in': search_in, 'search': search, 'groupby': groupby},
            total=rfp_count,
            page=page,
            step=limit
        )
        rfps = request.env['supplies.rfp'].sudo().search(search_domain, order=order, limit=limit,
                                                         offset=pager['offset'])
        group_by_rfp = groupby_list[groupby]
        if group_by_rfp['input']:
            rfp_group_list = [{group_by_rfp['input']: i, 'rfps': list(j)} for i, j in
                              groupbyelem(rfps, itemgetter(group_by_rfp['input']))]
        else:
            rfp_group_list = [{'rfps': rfps}]

        return request.render(
            'VendorBid.portal_supplies_rfp_tree_view',
            {
                'rfps': rfps,
                'page_name': 'rfp_list',
                'pager': pager,
                'searchbar_sortings': searchbar_sortings,
                'searchbar_inputs': search_list,
                'sortby': sortby,
                'search_in': search_in,
                'search': search,
                'groupby': groupby,
                'searchbar_groupby': groupby_list,
                'default_url': '/my/supplies',
                'group_rfps': rfp_group_list
            }
        )

    def _quote_payment_terms(self, rfp):
        """The payment terms a vendor can pick on a quotation: the company's"""
        company = request.env.company
        return request.env['account.payment.term'].sudo().search(
            [('company_id', 'in', (False, company.id))], order='sequence, id')

    def _supplies_rfp_unavailable(self, rfp_number):
        """A requisition the vendor can no longer quote for: say so (with its quotations), or a 404
        when it does not exist or was never for this vendor"""
        rfp = request.env['supplies.rfp'].sudo().search([('rfp_number', '=', rfp_number)], limit=1)
        partner = request.env.user.partner_id.commercial_partner_id
        quotations = rfp.rfq_ids.filtered(lambda q: q.partner_id.commercial_partner_id == partner)
        domain = [d for d in utils.get_rfp_general_search_domain(request.env) if d[0] != 'state']
        if not rfp or not (quotations or rfp.filtered_domain(domain)):
            return request.not_found()
        return request.render('VendorBid.portal_supplies_rfp_unavailable', {
            'rfp': rfp,
            'quotations': quotations,
            'page_name': 'rfp_view',
        })

    @http.route('/my/supplies/<string:rfp_number>', auth='user', website=True)
    def supplies_portal_rfp(self, rfp_number, **kw):
        """
        Render the detailed view for a specific RFP and handle RFQ submission.

        This method is responsible for retrieving an RFP based on the provided `rfp_number`, displaying the
        details of the RFP, and allowing suppliers to submit an RFQ (Request for Quotation) via a form.
        Upon submission, the RFQ is validated and a Purchase Order (PO) is created, including handling taxes.
        If the submission is successful, an email is sent to the reviewer notifying them of the RFQ submission.

        Additionally, the method handles navigation between RFP records by providing links to the previous and
        next RFPs.

        Args:
            rfp_number (str): The unique identifier (number) of the RFP to display and interact with.
            **kw: Additional keyword arguments (not used explicitly).

        Returns:
            werkzeug.wrappers.Response: The rendered HTML page with RFP details, RFQ form, success/error messages,
            and navigation links to the previous and next RFP records.
        """
        search_domain = utils.get_rfp_general_search_domain(request.env)
        all_rfps = request.env['supplies.rfp'].sudo().search(search_domain)
        search_domain.append(('rfp_number', '=', rfp_number))
        rfp = request.env['supplies.rfp'].sudo().search(search_domain, limit=1)
        if not rfp:
            # no longer open for quotations (closed, accepted, deleted), or not for this vendor
            return self._supplies_rfp_unavailable(rfp_number)
        rfp_index = all_rfps.ids.index(rfp.id)
        prev_record = all_rfps[rfp_index - 1].rfp_number if rfp_index > 0 else False
        next_record = all_rfps[rfp_index + 1].rfp_number if rfp_index < len(all_rfps) - 1 else False
        success_list = []
        error_list = []
        page_contexts = {}

        if request.httprequest.method == 'POST':
            try:
                partner_id = request.env.user.partner_id
                if partner_id.supplier_rank < 1:
                    raise AttributeError('You are not a supplier.')
                rfq_schema = schemas.PurchaseOrderSchema(
                    **dict(
                        request.httprequest.form.items(),
                        rfp_id=rfp.id,
                        partner_id=partner_id.id,
                        user_id=rfp.review_by.id
                    )
                )
            except ValidationError as e:
                errors = e.errors()
                for error in errors:
                    error_list.append(error['msg'])
            except AttributeError as e:
                error_list.append(str(e))
            else:
                data = rfq_schema.model_dump(exclude_none=True)
                order_line = data.pop('order_line')
                # the vendor's currency, or another one it chose among those offered
                currencies, default_currency = request.env['purchase.order'].sudo()._vendor_quotation_currencies(partner_id)
                currency = currencies.filtered(lambda c: c.id == data.get('currency_id')) or default_currency
                data['currency_id'] = currency.id
                # the Incoterm picked, if it exists (else the vendor's default, from Odoo)
                incoterm = request.env['account.incoterms'].sudo().browse(data.pop('incoterm_id', 0)).exists()
                if incoterm:
                    data['incoterm_id'] = incoterm.id
                # payment terms among those offered (else the vendor's default, from Odoo; anything
                # else goes in the terms and conditions), the LC type and a usance LC's tenor
                term_id = data.pop('payment_term_id', None)
                term = self._quote_payment_terms(rfp).filtered(lambda t: t.id == term_id)
                if term:
                    data['payment_term_id'] = term.id
                if data.get('lc_type') not in ('sight', 'usance'):
                    data.pop('lc_type', None)
                if data.get('lc_type') != 'usance':
                    data.pop('lc_tenor_days', None)
                rfq = request.env['purchase.order'].sudo().create(data)
                for line in order_line:
                    line['order_id'] = rfq.id
                    # link tax_ids
                    tax_amount = line.pop('tax')
                    tax_id = False
                    if rfq._is_import():
                        # an import: no VAT on the quotation (nor in the stock's value)
                        tax_amount = 0
                        line['tax_ids'] = [Command.clear()]
                    if tax_amount:
                        if ac_tax := request.env['account.tax'].sudo().search([
                            ('amount', '=', tax_amount), ('type_tax_use', '=', 'purchase'),
                            ('price_include', '=', False), ('amount_type', '=', 'percent'),
                            ('company_id', 'in', (False, rfq.company_id.id)),
                        ], limit=1):
                            tax_id = ac_tax.id
                        else:
                            tax_data = {
                                "name": f"{tax_amount}%",
                                "amount": tax_amount,
                                "type_tax_use": "purchase",
                            }
                            ac_tax = request.env['account.tax'].sudo().create(tax_data)
                            tax_id = ac_tax.id
                    if tax_id:
                        line['tax_ids'] = [Command.set([tax_id])]
                    # create the PO line
                    request.env['purchase.order.line'].sudo().create(line)
                success_list.append('Quotation submitted successfully.')
                # send email to reviewer
                template = request.env.ref('VendorBid.email_template_model_purchase_order_rfq_submission').sudo()
                email_values = {
                    'email_from': mail_utils.get_smtp_server_email(request.env),
                    'email_to': rfp.create_uid.email or rfp.create_uid.login,
                    'subject': f'New Quotation Submission for {rfp.rfp_number}',
                }
                contexts = {'rfp_number': rfp.rfp_number, 'company_name': rfq.company_id.name}
                template.with_context(**contexts).send_mail(rfq.id, email_values=email_values)
                page_contexts['submitted_rfq'] = rfq

        if request.env.user.has_group('VendorBid.group_supplies_requester'):
            template_name = "portal_supplies_rfp_form_view_requester"
        else:
            template_name = "portal_supplies_rfp_form_view"
        currencies, default_currency = request.env['purchase.order'].sudo()._vendor_quotation_currencies(
            request.env.user.partner_id)
        page_contexts.setdefault('quote_currencies', currencies)
        page_contexts.setdefault('quote_currency', default_currency)
        page_contexts['quote_payment_terms'] = self._quote_payment_terms(rfp)
        page_contexts['quote_payment_term'] = request.env.user.partner_id.commercial_partner_id.sudo().with_company(
            request.env.company).property_supplier_payment_term_id
        page_contexts['quote_incoterms'] = request.env['account.incoterms'].sudo().search([])
        # preselected: the requisition's preferred one, else the vendor's usual one
        page_contexts['quote_incoterm'] = rfp.incoterm_id or \
            request.env.user.partner_id.commercial_partner_id.sudo().purchase_incoterm_id
        return request.render(
            f'VendorBid.{template_name}',
            {
                'rfp': rfp,
                'page_name': 'rfp_view',
                'success_list': success_list,
                'error_list': error_list,
                'prev_record': "/my/supplies/" + prev_record if prev_record else False,
                'next_record': "/my/supplies/" + next_record if next_record else False,
                **page_contexts
            }
        )

    @http.route(['/my/supplies/rfq', '/my/supplies/rfq/page/<int:page>'], auth='user', website=True)
    def supplies_portal_rfq(self, page=1, sortby=None, search=None, search_in=None, groupby=None, **kw):
        limit = 5
        searchbar_sortings = {
            'date': {'label': 'Newest', 'order': 'create_date desc'},
            'name': {'label': 'Name', 'order': 'name'},
            'state': {'label': 'Status', 'order': 'state desc'},
        }
        search_in = search_in or 'name'
        order = searchbar_sortings[sortby]['order'] if sortby else 'create_date desc'
        groupby = groupby or 'state'
        search_list = {
            'all': {'label': _('All'), 'input': 'all', 'domain': []},
            'name': {'label': _('Name'), 'input': 'name', 'domain': [('name', 'ilike', search)]},
        }
        sortby = sortby or 'date'
        search_domain = [('partner_id', '=', request.env.user.partner_id.id)]
        search_domain += search_list[search_in]['domain']
        rfq_count = request.env['purchase.order'].sudo().search_count(search_domain)
        pager = portal_pager(
            url="/my/supplies/rfq",
            url_args={'sortby': sortby, 'search_in': search_in, 'search': search, 'groupby': groupby},
            total=rfq_count,
            page=page,
            step=limit
        )
        rfqs = request.env['purchase.order'].sudo().search(search_domain, order=order, limit=limit,
                                                           offset=pager['offset'])

        return request.render(
            'VendorBid.portal_supplies_rfq_tree_view',
            {
                'rfqs': rfqs,
                'page_name': 'rfq_list',
                'pager': pager,
                'searchbar_sortings': searchbar_sortings,
                'searchbar_inputs': search_list,
                'sortby': sortby,
                'search_in': search_in,
                'search': search,
                'default_url': '/my/supplies/rfq',
            }
        )

    @http.route('/my/supplies/rfq/<string:rfq_ref>', auth='user', website=True)
    def supplies_portal_rfq_view(self, rfq_ref, **kw):
        """
        Render the RFQ detail view on the supplier portal.

        Looks up a specific Request for Quotation (RFQ) based on the reference (`rfq_ref`)
        and ensures it belongs to the currently logged-in supplier (partner).
        The view is rendered only if the RFQ is associated with the user's partner.

        Args:
            rfq_ref (str): The reference name of the RFQ to be displayed.
            **kw: Additional keyword arguments (not used).

        Returns:
            werkzeug.wrappers.Response: Rendered HTML view of the RFQ detail page.

        Raises:
            None explicitly, but returns an empty view if no matching RFQ is found.
        """
        rfq = request.env['purchase.order'].sudo().search(
            [
                ('name', '=', rfq_ref),
                ('partner_id', '=', request.env.user.partner_id.id)
            ]
        )
        return request.render(
            'VendorBid.portal_supplies_rfq_form_view',
            {
                'rfq': rfq,
                'page_name': 'rfq_detail'
            }
        )

    @http.route(['/my/profile'], auth='user', website=True)
    def portal_partner_profile(self, **kwargs):
        """
        Display the supplier profile page on the portal.

        This route is accessible only to authenticated users whose associated partner
        has a `supplier_rank` greater than zero (i.e., verified suppliers). If the user
        does not meet this criterion, access is denied.

        Returns:
            HTTP Response: Renders the `portal_partner_profile_view` template, passing the
            current partner record and a `page_name` for template context.

        Raises:
            AccessDenied: If the logged-in user's partner is not a supplier.
        """
        user = request.env.user
        is_partner = user.partner_id.supplier_rank > 0

        if not is_partner:
            # If the user is not part of the supplier group, raise an access denied error
            raise AccessDenied("You do not have the necessary permissions to access this page.")

        partner = request.env.user.partner_id
        today = fields.Date.context_today(partner)

        def validity(expiry):
            # (label, bootstrap colour) of a license or certificate valid until `expiry`
            if not expiry:
                return 'Not set', 'secondary'
            if expiry < today:
                return 'Expired', 'danger'
            if (expiry - today).days <= 60:
                return 'Expires soon', 'warning'
            return 'Valid', 'success'

        documents = [
            ('Trade License', partner.trade_license_doc),
            ('Certificate of Incorporation', partner.certificate_of_incorporation_doc),
            ('Certificate of Good Standing', partner.certificate_of_good_standing_doc),
            ('Establishment Card', partner.establishment_card_doc),
            ('VAT / Tax Certificate', partner.vat_tax_certificate_doc),
            ('Memorandum of Association', partner.memorandum_of_association_doc),
            ('Authorized Person ID', partner.identification_of_authorised_person_doc),
            ('Bank Letter', partner.bank_letter_doc),
            ('Financial Statements (2 years)', partner.past_2_years_financial_statement_doc),
            ('Other Certification', partner.other_certification_doc),
        ]
        documents = [(label, bool(value)) for label, value in documents]
        contacts = partner.child_ids.filtered(lambda c: c.function)
        bank = partner.bank_ids[:1]
        # profile completion: each piece of information counts the same
        checks = [
            ('Logo', partner.image_1920), ('Company category', partner.company_category_type),
            ('Product category', partner.product_category_id), ('Email', partner.email),
            ('Phone', partner.phone), ('Address', partner.street), ('TIN', partner.vat),
            ('Trade license number', partner.trade_license_number),
            ('Trade license dates', partner.commencement_date and partner.expiry_date),
            ('Bank account', bank.account_number), ('Bank branch', bank.branch_address),
            ('Certification', partner.certification_name and partner.certificate_number),
            ('Certification dates', partner.certification_award_date and partner.certification_expiry_date),
            ('Contacts', len(contacts) >= 2),
            ('Signatories', partner.signatory_name and partner.authorized_signatory_name),
            ('Company stamp', partner.company_stamp),
        ] + documents
        missing = [label for label, value in checks if not value]
        completion = round(100 * (len(checks) - len(missing)) / len(checks))
        return request.render('VendorBid.portal_partner_profile_view', {
            'partner': partner,
            'page_name': 'vendor_profile',
            'license_status': validity(partner.expiry_date),
            'certification_status': validity(partner.certification_expiry_date),
            'documents': documents,
            'documents_uploaded': sum(1 for _label, uploaded in documents if uploaded),
            'contacts': contacts,
            'bank': bank,
            'completion': completion,
            'missing': missing,
        })

    @http.route(['/my/supplies/request/rfp', '/my/supplies/request/rfp/<int:category_id>'], auth='user', website=True)
    def supplier_portal_request_for_bid(self, category_id=None, **kw):
        """
        Renders the supplier portal's Request for Proposal (RFP) form
        """

        categories = request.env['product.category'].sudo().search([])
        submitted = kw.get('submitted')

        return request.render('VendorBid.portal_request_rfp_form', {
            'product_category_ids': categories,
            'selected_category_id': category_id,
            'page_name': 'request_rfp',
            'success': True if submitted else False,
        })

    @http.route(['/my/supplies/category-products-html/'], type='jsonrpc', auth='none', methods=['POST'])
    def category_prods_html(self, **kwargs):
        """
        Returns the HTML for the products in a selected category.
        """
        param_category_id = kwargs.get('category_id')
        if not param_category_id:
            return utils.format_response('error', 'Invalid category ID')
        category_id = request.env['product.category'].sudo().search([('id', '=', param_category_id)], limit=1)
        descendant_cat_ids = get_descendant_category_ids(category_id)
        product_ids = request.env['product.product'].sudo().search([
            ('categ_id', 'in', descendant_cat_ids),
        ])
        html = utils.render_qweb_template(
            request.env,
            "VendorBid.portal_product_select_options",
            {"product_ids": product_ids},
        )
        return utils.format_response('success', '', data=html)

    @http.route('/my/supplies/request/rfq/submit', type='http', auth="user", website=True, csrf=True)
    def submit_rfp_form(self, **post):
        """
            Processes the supplier portal RFP form submission.

            - Validates required fields and submitted product lines.
            - Creates a new RFP record in the `supplies.rfp` model if validation passes.
            - Redirects to the RFP page on success or reloads form with errors on failure.

            Parameters:
                **post: Form data, including required date, selected category, and product lines.

            Returns:
                Redirects to success URL if submitted, otherwise re-renders the form with success/error messages.
        """
        error_list = []

        try:
            required_date = post.get('required_date')
            category_id = post.get('product_category_id')
            if not required_date:
                error_list.append("Required Date is mandatory.")
                raise ValueError("Missing required_date")

            # Get product line values
            products=post.get('product')
            product_ids = request.httprequest.form.getlist('product')
            descriptions = request.httprequest.form.getlist('description[]')
            quantities = request.httprequest.form.getlist('quantity[]')

            if not product_ids or not descriptions or not quantities:
                error_list.append("At least one product line must be added.")
                raise ValueError("Missing product lines")

            product_lines = []
            for i in range(len(product_ids)):
                if not product_ids[i]:
                    continue
                product_lines.append((0, 0, {
                    'product_id': int(product_ids[i]),
                    'description': descriptions[i],
                    'product_qty': float(quantities[i])
                }))

            if not product_lines:
                error_list.append("No valid product lines were submitted.")
                raise ValueError("No valid product lines")

            # Create RFP
            rfp = request.env['supplies.rfp'].sudo().create({
                'required_date': required_date,
                'product_category_id': category_id,
                'product_line_ids': product_lines,
                'state': 'draft'
            })
            # send email to reviewers
            reviewers = get_reviewers(request.env)
            email_values = {
                'email_from': get_smtp_server_email(request.env),
                'subject': 'New Requisition Submitted'
            }
            contexts = {
                'company_name': request.env.company.name,
                'requester_name': request.env.user.name,
                'requester_id': request.env.user.id,
                'rfp_number': rfp.rfp_number,
            }
            for reviewer in reviewers:
                template = request.env.ref('VendorBid.email_template_requester_submit_rfp').sudo()
                template.with_context(**contexts).send_mail(reviewer.id, email_values=email_values)

            # ✅ Redirect to success page (with URL param)
            return request.redirect('/my/supplies/request/rfq/thank-you')

        except Exception as e:
            error_list.append("Something went wrong while submitting the request. " + str(e))

        return request.render('VendorBid.portal_request_rfp_form', {
            'error_list': error_list,
            'product_category_ids': request.env['product.category'].sudo().search([]),
            'product_ids': [],
            'page_name': 'request_rfp',
            'selected_category_id': None
        })

    @http.route('/my/requester/registration', type='http', auth="public", website=True, csrf=True)
    def register_requester(self, **post):
        """
        Handles the supplies requester registration form.
        - GET: Displays the registration form.
        - POST: Creates a requester if the email is not already used.
        Redirects after submission to a thank-you page.
        """
        if not REQUESTER_REGISTRATION_ENABLED:
            return request.not_found()
        if request.httprequest.method == 'POST':
            name = post.get('name')
            email = post.get('email')
            phone = post.get('phone')
            reason = post.get('reason')
            image_file = post.get('image')

            # Check if requester with this email already exists
            existing = request.env['supplies.requester'].sudo().search([('email', '=', email)], limit=1)
            if existing:
                return request.redirect('/my/requester/registration?error=exists')

            # Process image if uploaded
            profile_picture = None
            if image_file and hasattr(image_file, 'read'):
                profile_picture = base64.b64encode(image_file.read()).decode()  # Odoo 20: base64 text

            # Create the requester
            requester = request.env['supplies.requester'].sudo().create({
                'name': name,
                'email': email,
                'phone': phone,
                'reason': reason,
                'profile_picture': profile_picture,
                'state': 'requested'
            })

            # send email to reviewers
            reviewers = get_reviewers(request.env)
            email_values = {
                'email_from': get_smtp_server_email(request.env),
                'subject': 'New Requester Registered'
            }
            contexts = {
                'company_name': request.env.company.name,
                'requester_name': requester.name,
                'requester_id': requester.id,
            }
            for reviewer in reviewers:
                template = request.env.ref('VendorBid.email_template_requester_registration').sudo()
                template.with_context(**contexts).send_mail(reviewer.id, email_values=email_values)

            # ✅ Redirect to a proper thank-you page
            return request.redirect('/my/requester/registration/thank-you')

        # GET Request (form display)
        error_list = []
        if request.params.get('error') == 'exists':
            error_list.append("Requester with this email already exists.")

        return request.render('VendorBid.portal_supplies_requester_registration_form_view', {
            'page_name': 'requester_registration',
            'error_list': error_list,
        })

    @http.route(['/my/account/edit'], type='http', auth='user', website=True, methods=['GET', 'POST'])
    def portal_partner_profile_edit(self, **kwargs):
        user = request.env.user
        is_partner = user.partner_id.supplier_rank > 0

        if not is_partner:
            raise AccessDenied("You do not have the necessary permissions to access this page.")

        partner = http.request.env.user.partner_id
        categories = request.env['product.category'].sudo().search([])
        partner_data = partner.read()[0]

        partner_data['product_category_id'] = partner.product_category_id.id if partner.product_category_id else ''

        if http.request.httprequest.method == 'GET':
            return http.request.render('VendorBid.portal_partner_profile_edit', {
                'partner': partner,
                'error': {},
                'values': partner_data,
                'categories': categories,
                'page_name': 'edit_details'
            })
        else:
            form_data = http.request.httprequest.form.to_dict()
            files = http.request.httprequest.files.to_dict()
            exclude_fields = ['csrf_token', 'submit']

            for ex_fld in exclude_fields:
                if ex_fld in form_data:
                    form_data.pop(ex_fld)

            # Track changes: Create a dictionary of only non-empty changed fields
            changed_data = {}
            for field, value in form_data.items():
                if value.strip() and str(partner_data.get(field, '')) != value:
                    changed_data[field] = value.strip()

            for field, file in files.items():
                if file:
                    changed_data[field] = file

            # Proceed only if there are changes
            if not changed_data:
                return http.request.redirect('/my/profile?message=no_data_change')

            try:
                # Validate only the changed fields
                edit_schema = schemas.EditProfileSchema(**changed_data)
            except ValidationError as e:
                errors = {error['loc'][0]: error['msg'] for error in e.errors()}
                error_html = utils.render_registration_error_html(request.env, e.errors())
                return http.request.render('VendorBid.portal_partner_profile_edit', {
                    'partner': partner,
                    'error': errors,
                    'values': form_data,
                    'categories': categories,
                    'page_name': 'edit_details',
                    'error_html': error_html,
                })

            # Process data if validation passes
            data = schemas.to_odoo_binary(edit_schema.model_dump(exclude_unset=True))
            requested = request.env['partner.edit.request'].sudo().search([
                ('partner_id', '=', partner.id),
                ('state', '=', 'pending')
            ], limit=1)

            if requested:
                return http.request.redirect('/my/profile?message=requested')

            reviewers = get_reviewers(request.env)
            email_values = {
                'email_from': get_smtp_server_email(request.env),
            }
            contexts = {
                'company_name': partner.name,
                'submission_date': fields.Date.today().strftime('%Y-%m-%d'),
            }
            data['partner_id'] = partner.id

            http.request.env['partner.edit.request'].sudo().create(data)
            for reviewer in reviewers:
                template = request.env.ref('VendorBid.email_template_partner_edit_request').sudo()
                template.with_context(**contexts).send_mail(reviewer.id, email_values=email_values)

            return http.request.redirect('/my/profile?message=success')

    @http.route('/my/supplies/request/rfq/thank-you', type='http', auth="user", website=True)
    def rfp_thank_you_page(self):
        return request.render('VendorBid.portal_rfp_thank_you', {
            'page_name': 'success',
        })

    @http.route('/my/requester/registration/thank-you', type='http', auth="public", website=True)
    def requester_thank_you_page(self):
        if not REQUESTER_REGISTRATION_ENABLED:
            return request.not_found()
        return request.render('VendorBid.portal_requester_thank_you', {
            'page_name': 'success',
        })
