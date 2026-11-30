import logging

from markupsafe import Markup

from odoo import fields, models
from odoo.tools import is_html_empty

_logger = logging.getLogger(__name__)

# Default credit limit of a customer: 50 lakh BDT, about 41,000 USD (at 122 BDT per USD), in
# the company currency (another currency: converted from BDT)
SG_DEFAULT_CREDIT_LIMIT = {'BDT': 5_000_000, 'USD': 41_000}

SG_TERMS = Markup("""<h4>Terms &amp; Conditions</h4>
<ol>
<li><strong>Price:</strong> as quoted, valid for 15 days. Ex-factory, Factory 1 (Savar), unless
the quotation says delivered. VAT and other taxes as per the law of Bangladesh.</li>
<li><strong>Payment:</strong> by irrevocable back-to-back L/C (deemed export) or as per the
payment terms of this document. Goods stay the property of Standard Group until paid in full.</li>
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
