import base64
import logging

from markupsafe import Markup

from odoo import fields, models
from odoo.tools import file_open, is_html_empty

_logger = logging.getLogger(__name__)

# Default credit limit of a customer: 50 lakh BDT, about 41,000 USD (at 122 BDT per USD), in
# the company currency (another currency: converted from BDT)
SG_DEFAULT_CREDIT_LIMIT = {'BDT': 5_000_000, 'USD': 41_000}

SG_TERMS = Markup("""<h4>Terms &amp; Conditions</h4>
<ol>
<li><strong>Price:</strong> as quoted, valid for 15 days. Ex-factory, Factory 1 (Savar), unless
the quotation says delivered. VAT and other taxes as per the law of Bangladesh.</li>
<li><strong>Payment:</strong> by irrevocable back-to-back L/C (deemed export) or as per the
payment terms of this document. Goods stay the property of StandardMH Group until paid in full.</li>
<li><strong>Specification:</strong> as per the approved sample, drawing or Proforma Invoice
(size, ply, liner/fluting GSM, print). A change after approval is a new order.</li>
<li><strong>Quantity:</strong> a tolerance of &#177;10&#160;% on the ordered quantity is
accepted and invoiced as delivered.</li>
<li><strong>Delivery:</strong> the lead time runs from the approval of the artwork and the
receipt of the L/C or advance. Partial deliveries are allowed.</li>
<li><strong>Claims:</strong> quality or quantity claims in writing within 7 days of delivery,
with the cartons kept for inspection. Our liability is limited to replacing or crediting the
cartons found defective.</li>
<li><strong>Force majeure:</strong> we are not liable for delays caused by events beyond our
control (strikes, hartal, port congestion, fire, flood, power failure, government action).</li>
<li><strong>Jurisdiction:</strong> the courts of Dhaka, Bangladesh.</li>
</ol>""")


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _sg_ensure_bd_chart(self):
        """The Bangladesh chart of accounts, and so the BDT currency, on every update
        (pkg_company_data.xml). When account is installed with this module, Odoo defers loading
        a chart it guessed (the generic one, in USD) to the end of the install: it would replace
        the Bangladesh one, so it is dropped. A company on another chart switches to the
        Bangladesh one while it has no journal items (Odoo refuses after)."""
        registry = self.env.registry
        if hasattr(registry, '_auto_install_template'):
            del registry._auto_install_template
        bdt = self.env.ref('base.BDT')
        for company in self.sudo():
            if company.chart_template == 'bd' and company.currency_id == bdt:
                continue
            if company.root_id._existing_accounting():
                _logger.warning("%s has journal items: its chart of accounts (%s, %s) stays",
                                company.name, company.chart_template, company.currency_id.name)
                continue
            self.env['account.chart.template'].try_loading('bd', company)
            if company.currency_id != bdt:
                company.currency_id = bdt
            # the default credit limit was in the old currency: filled again in BDT
            company.account_credit_limit = 0
            from ..hooks import ensure_usd_rate
            ensure_usd_rate(self.env, company)

    def _sg_setup_sales_settings(self):
        """Sales/Invoicing settings, run on every update (pkg_company_data.xml): Default Terms &
        Conditions on (a note, on quotations and invoices) and Sales Credit Limit on. The terms
        and the default limit are only filled when empty: a change made in Odoo stays."""
        self.env['ir.config_parameter'].sudo().set_bool('account.use_invoice_terms', True)
        bdt = self.env.ref('base.BDT')
        for company in self.sudo():
            vals = {'account_use_credit_limit': True}
            if is_html_empty(company.invoice_terms):
                vals.update(terms_type='plain', invoice_terms=SG_TERMS)
            if not company.account_credit_limit:
                currency = company.currency_id
                limit = SG_DEFAULT_CREDIT_LIMIT.get(currency.name) or currency.round(bdt._convert(
                    SG_DEFAULT_CREDIT_LIMIT['BDT'], currency, company, fields.Date.context_today(self)))
                vals['account_credit_limit'] = limit
            company.write(vals)

    def _sg_setup_export_data(self):
        """The deemed export demo (pkg_deemed_export_data.xml, every update): the company's name
        (StandardMH Group), BIN, Bond License, ERC and advising bank (with its SWIFT), each only
        when empty (a change made in Odoo stays). Fictitious numbers."""
        for company in self.sudo():
            if company.name in ('Standard Group', 'My Company', 'YourCompany'):
                company.name = "StandardMH Group"
            # the warehouse after the company's name (a new database names the company here,
            # after the import data has named the warehouse)
            for warehouse in self.env['stock.warehouse'].sudo().search([('company_id', '=', company.id)]):
                if warehouse.name in ('My Company', 'YourCompany', 'Standard Group'):
                    warehouse.name = company.name
            company._sg_rename_texts()
            vals = {}
            for fname, value in (('vat', '000245871-0101'), ('bd_bond_license', 'BL/CTG/2026/0457'),
                                 ('bd_erc', 'RA-0098765'), ('bd_tin', '583912746305')):
                if not company[fname]:
                    vals[fname] = value
            if vals:
                company.write(vals)
            if not company.lc_advising_bank_id:
                # the demo's account (an account of the company's own is chosen as it is)
                company.lc_advising_bank_id = self.env['res.partner.bank'].search(
                    [('partner_id', '=', company.partner_id.id)], limit=1) or self.env['res.partner.bank'].create({
                        'partner_id': company.partner_id.id,
                        'bank_name': 'Dutch-Bangla Bank PLC',
                        'branch_name': 'Mohakhali Branch',
                        'account_number': '1101100047712',
                        'routing_number': '090263195',
                        'bank_bic': 'DBBLBDDH',
                        'holder_name': company.name,
                    })

    def _sg_rename_texts(self):
        """The old name "Standard Group" in texts kept in the database (the terms on quotations
        and invoices, the users' email signatures, the website's name, the products' purchase
        descriptions) replaced by the company's name: the reports and templates print the
        company's name already."""
        old = 'Standard Group'
        for company in self.sudo():
            new = company.name
            if old in new:
                continue
            if company.invoice_terms and old in str(company.invoice_terms):
                company.invoice_terms = Markup(str(company.invoice_terms).replace(old, new))
            users = self.env['res.users'].sudo().with_context(active_test=False).search(
                [('company_ids', 'in', company.id), ('signature', 'ilike', old)])
            for user in users:
                user.signature = Markup(str(user.signature).replace(old, new))
            if 'website' in self.env:
                for website in self.env['website'].sudo().search([('company_id', '=', company.id)]):
                    if old in (website.name or '') or website.name in ('My Website', 'Website'):
                        website.name = (website.name or '').replace(old, new) if old in (website.name or '') else new
            products = self.env['product.template'].sudo().with_context(active_test=False).search(
                [('description_purchase', 'ilike', old)])
            for product in products:
                product.description_purchase = product.description_purchase.replace(old, new)

    def _sg_setup_import_data(self):
        """Every update (pkg_import_route_data.xml): the warehouse named after the company (not
        "My Company"), the landed costs numbered LDC/ (LC is the Letter of Credit here), no
        purchased raw material planned with another product's BoM in the MPS, and the bond license
        deducted when the goods are stored into WH/Stock (StandardMH's rule: the Storage step,
        neither the receipt nor the import's customs release)"""
        for company in self.sudo():
            for warehouse in self.env['stock.warehouse'].sudo().search([('company_id', '=', company.id)]):
                if warehouse.name in ('My Company', 'YourCompany', 'Standard Group'):
                    warehouse.name = company.name
                if warehouse.store_type_id and not warehouse.store_type_id.bond_deduct:
                    warehouse.store_type_id.bond_deduct = True
        for sequence in self.env['ir.sequence'].sudo().search([('code', '=', 'stock.landed.cost')]):
            if (sequence.prefix or '').startswith('LC/'):
                sequence.prefix = 'LDC/' + sequence.prefix[3:]
        if 'mrp.production.schedule' in self.env:
            schedules = self.env['mrp.production.schedule'].sudo().search([('bom_id', '!=', False)])
            wrong = schedules.filtered(lambda s: s.bom_id.product_tmpl_id != s.product_id.product_tmpl_id)
            if wrong:
                _logger.info("MPS: BoM of another product cleared on %s", ', '.join(wrong.product_id.mapped('display_name')))
                wrong.bom_id = False

    # the company's papers for the import LCs (standardmh_import_lc): a sample PDF each, marked
    # SAMPLE, while no real file is uploaded (Company Papers smart button on the company)
    SG_SAMPLE_PAPERS = {
        'standardmh_import_lc.lc_document_type_company_irc': 'irc',
        'standardmh_import_lc.lc_document_type_company_erc': 'erc',
        'standardmh_import_lc.lc_document_type_company_bin': 'bin',
        'standardmh_import_lc.lc_document_type_company_tin': 'tin',
        'standardmh_import_lc.lc_document_type_company_bond_license': 'bond_license',
    }

    def _sg_setup_company_papers(self):
        """On every update: each company paper without a file gets the sample PDF; a paper with a
        file (a real one uploaded, or the sample already) is left as it is"""
        Paper = self.env['res.company.lc.document'].sudo()
        for company in self:
            for xmlid, key in self.SG_SAMPLE_PAPERS.items():
                doc_type = self.env.ref(xmlid, raise_if_not_found=False)
                if not doc_type:
                    continue
                paper = Paper.search([('company_id', '=', company.id), ('type_id', '=', doc_type.id)], limit=1)
                if paper and paper.file:
                    continue
                with file_open(f'standard_group_demo/static/demo/company_papers/sample_{key}.pdf', 'rb') as pdf:
                    data = base64.b64encode(pdf.read()).decode()
                vals = {'file': data, 'file_name': f"SAMPLE - {doc_type.name}.pdf",
                        'note': self.env._("Sample for the demo: replace it with the real paper")}
                if paper:
                    paper.write(vals)
                else:
                    Paper.create(dict(vals, company_id=company.id, type_id=doc_type.id))
