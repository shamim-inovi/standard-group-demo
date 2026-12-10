import hashlib

from odoo import models

# The StandardMH carton logo that standardmh_website 20.0.1.0.0 put on the company and its websites
# (removed since): replaced wherever it is still there
OLD_LOGO_SHA1 = '794166afb8821cd3bca739101096a448e8416826'


def _sha1(binary):
    return hashlib.sha1(bytes(binary)).hexdigest() if binary else False


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _sg_website_logo_is_placeholder(self, website, old_company_logo=None):
        """The website shows no logo of its own: none, Odoo's sample, the old StandardMH carton,
        or the company's logo before it changed"""
        if not website.logo:
            return True
        logo = bytes(website.logo)
        if logo == bytes(website._default_logo()) or _sha1(logo) == OLD_LOGO_SHA1:
            return True
        return bool(old_company_logo) and logo == old_company_logo

    def _sg_setup_website(self, old_logos=None):
        """Every update (views/website_templates.xml) and on a new company logo: the websites of
        the company show the company's logo (Settings > Companies), unless a website was given a
        logo of its own (Website > Configuration > Settings). The old StandardMH carton logo is
        taken off the company too (back to Odoo's default)."""
        old_logos = old_logos or {}
        for company in self.sudo():
            if company.logo and _sha1(company.logo) == OLD_LOGO_SHA1:
                company.with_context(sg_no_website_logo_sync=True).logo = company._get_logo().to_base64()
            for website in self.env['website'].sudo().search([('company_id', '=', company.id)]):
                if self._sg_website_logo_is_placeholder(website, old_logos.get(company.id)):
                    own = company.logo and not company.uses_default_logo
                    website.logo = (company.logo if own else website._default_logo()).to_base64()

    def write(self, vals):
        if 'logo' not in vals or self.env.context.get('sg_no_website_logo_sync'):
            return super().write(vals)
        old_logos = {company.id: bytes(company.logo) if company.logo else False for company in self.sudo()}
        res = super().write(vals)
        self._sg_setup_website(old_logos)
        return res
