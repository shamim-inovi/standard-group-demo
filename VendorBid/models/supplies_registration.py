from markupsafe import Markup

from odoo import models, fields, api
from odoo.exceptions import ValidationError
from ..utils import schemas
from ..utils import supplier_registration_utils as utils
from ..utils.mail_utils import get_smtp_server_email
from ..utils.common import get_set_password_url


class SuppliesRegistrationContact(models.Model):
    """
    Model for storing contact details related to a supplier's registration.
    These include primary, finance, authorized, and client reference contacts.
    """
    _name = 'supplies.contact'
    _description = 'Supplies Registration Contact'

    name = fields.Char(string='Name')
    email = fields.Char(string='Email')
    phone = fields.Char(string='Phone')
    address = fields.Char(string='Address')

    @api.model
    def cleanup_dangling_contacts(self):
        """
        Deletes contact records not linked to any registration record.
        Helps prevent orphaned contact data from accumulating.
        """
        all_registrations = self.env['supplies.registration'].search([])
        used_contact_ids = (
            all_registrations.mapped('primary_contact_id').ids +
            all_registrations.mapped('finance_contact_id').ids +
            all_registrations.mapped('client_ref_ids').ids
        )
        dangling_contacts = self.search([('id', 'not in', used_contact_ids)])
        dangling_contacts.unlink()


class SuppliesRegistration(models.Model):
    """
    A supplier's registration from the website, reviewed, approved and finalized into a vendor.
    Kept (not transient), with a chatter: who approved, finalized, rejected it and when, and the
    fields edited (tracked).
    """
    _name = 'supplies.registration'
    _description = 'Supplies Registration'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    # -------------------------
    # Registration State
    # -------------------------
    state = fields.Selection(
        [
            ('submitted', 'Submitted'),
            ('rejected', 'Rejected'),
            ('blacklisted', 'Blacklisted'),
            ('approved', 'Approved'),
            ('finalized', 'Finalized'),
        ],
        default='submitted',
        string='Application State',
        tracking=True,
    )

    # -------------------------
    # Company Information
    # -------------------------
    name = fields.Char(string='Company Name', required=True, tracking=True)
    company_category_type = fields.Selection(
        [
            ('LLC', 'LLC'),
            ('PLC', 'PLC'),
            ('Limited', 'Limited'),
            ('Partnership', 'Partnership'),
            ('Sole Proprietorship', 'Sole Proprietorship'),
            ('Others', 'Others'),
        ],
        tracking=True,
    )
    product_category_id = fields.Many2one("product.category", string="Product Category", tracking=True)
    image_1920 = fields.Binary(string='Logo')
    company_stamp = fields.Binary(string='Company Stamp')
    email = fields.Char(string='Email', required=True, tracking=True)
    street = fields.Char(string='Address Line 1', required=True, tracking=True)
    street2 = fields.Char(string='Address Line 2', tracking=True)
    country_id = fields.Many2one('res.country', string='Country', tracking=True)
    trade_license_number = fields.Char(string='Trade License Number', tracking=True)
    vat = fields.Char(string='Tax Identification Number', tracking=True)
    commencement_date = fields.Date(string='Commencement Date', tracking=True)

    # -------------------------
    # Contact Information
    # -------------------------
    primary_contact_id = fields.Many2one('supplies.contact', string='Primary Contact', required=True, tracking=True)
    finance_contact_id = fields.Many2one('supplies.contact', string='Finance Contact', required=True, tracking=True)
    client_ref_ids = fields.Many2many('supplies.contact', string='Client References')

    expiry_date = fields.Date(string='Expiry Date', tracking=True)

    # -------------------------
    # Bank Information
    # -------------------------
    bank_name = fields.Char(string='Bank Name', required=True, tracking=True)
    swift_code = fields.Char(string='Bank SWIFT Code', tracking=True)
    iban = fields.Char(string='IBAN', tracking=True)
    branch_address = fields.Char(string='Branch Address', required=True, tracking=True)
    acc_holder_name = fields.Char(string='Account Name', tracking=True)
    acc_number = fields.Char(string='Account Number', required=True, tracking=True)

    # -------------------------
    # Certification
    # -------------------------
    certification_name = fields.Char(string='Certification', tracking=True)
    certificate_number = fields.Char(string='Certificate Number', tracking=True)
    certifying_body = fields.Char(string='Certifying Body', tracking=True)
    certification_award_date = fields.Date(string='Certification Award Date', tracking=True)
    certification_expiry_date = fields.Date(string='Certification Expiry Date', tracking=True)

    # -------------------------
    # Supporting Documents
    # -------------------------
    trade_license_doc = fields.Binary(string='Trade License / Business Registration')
    certificate_of_incorporation_doc = fields.Binary(string='Certificate of Incorporation')
    certificate_of_good_standing_doc = fields.Binary(string='Certificate of Good Standing')
    establishment_card_doc = fields.Binary(string='Establishment Card')
    vat_tax_certificate_doc = fields.Binary(string='VAT / Tax Certificate')
    memorandum_of_association_doc = fields.Binary(string='Memorandum of Association')
    identification_of_authorised_person_doc = fields.Binary(string='Identification of Authorised Person')
    bank_letter_doc = fields.Binary(string='Bank Letter indicating Bank Account Information')
    past_2_years_financial_statement_doc = fields.Binary(string='Past 2 Years of Financial Statement')
    other_certification_doc = fields.Binary(string='Other Certification / Accreditation')

    # -------------------------
    # Signature and Comments
    # -------------------------
    signatory_name = fields.Char(string='Signatory', tracking=True)
    authorized_signatory_name = fields.Char(string='Authorized Signatory', tracking=True)
    comments = fields.Text(string='Comments')

    # -------------------------
    # Actions
    # -------------------------
    @api.model_create_multi
    def create(self, vals_list):
        # a note naming who submitted it, instead of "created" (the website creates it as superuser)
        registrations = super(SuppliesRegistration, self.with_context(mail_create_nolog=True)).create(vals_list)
        for registration in registrations:
            registration.message_post(body=self.env._(
                "Registration submitted from the website by %(email)s.", email=registration.email))
        return registrations

    def action_approve(self):
        """
        Approve the registration if it's in the 'submitted' state.
        """
        if self.state == 'submitted':
            return self.write({'state': 'approved'})
        raise ValidationError('Invalid state change. Can only approve submitted applications.')

    def action_finalize(self):
        """
        Finalize the registration process:
        - Validates for duplicate emails/TIN
        - Validates schemas
        - Creates res.partner and res.users
        - Sends confirmation email
        - Moves state to 'finalized'
        """
        if self.state != 'approved':
            raise ValidationError('Invalid state change. Can only finalize approved applications.')

        # Duplicate Check
        existing_company = self.env['res.partner'].sudo().search(
            ['|', ('email', '=', self.email), ('vat', '!=', False), ('vat', '=', self.vat)]
        )
        if existing_company:
            raise ValidationError('Company with the same email or TIN already exists.')

        # Schema Validation
        company_schema = schemas.CompanySchema.model_validate(self)
        bank_ids_schema = schemas.BankAccountSchema.model_validate(self)
        user_schema = schemas.UserSchema.model_validate(self)

        # Prepare partner data
        company_data = schemas.to_odoo_binary(company_schema.model_dump())
        bank_data = bank_ids_schema.model_dump()
        child_ids = utils.get_child_contacts(self)

        # Create the vendor, then its contacts and bank account one by one: res.partner and
        # res.partner.bank refuse sudo x2many commands (Odoo 20 runs them as the requesting user, a
        # Procurement Manager who cannot create contacts), so no child_ids / bank_ids commands here
        # no_vat_validation: the TIN is kept as given (Odoo checks it against the vendor's country,
        # and a foreign vendor's TIN may not follow that country's format), for now
        Partner = self.env['res.partner'].sudo().with_context(no_vat_validation=True)
        company = Partner.create(company_data)
        for command in child_ids:
            if command[0] == 0:  # a new contact
                Partner.create({**command[2], 'parent_id': company.id})
            elif command[0] == 4:  # an existing contact with that email, now the vendor's
                Partner.browse(command[1]).write({'parent_id': company.id})
            elif command[0] == 1:  # its details from the registration
                Partner.browse(command[1]).write(command[2])
        self.env['res.partner.bank'].sudo().create({**bank_data, 'partner_id': company.id})

        # Create the portal user
        user_data = user_schema.model_dump(
            partner_id=company.id,
            company_id=self.env.company.id,
            group_ids=[(6, 0, self.env.ref('base.group_portal').ids)]
        )
        user = self.env['res.users'].sudo().create(user_data)

        # Send confirmation email
        email_values = {
            'email_from': get_smtp_server_email(self.env),
            'email_to': self.email,
            'subject': 'Supplier Registration Confirmation',
        }
        context = {
            'email': self.email,
            'set_password_url': get_set_password_url(user),
        }
        self.env.ref(
            'VendorBid.email_template_model_supplies_vendor_registration_confirmation'
        ).with_context(**context).send_mail(self.id, email_values=email_values)

        self.write({'state': 'finalized'})
        self.message_post(body=Markup(self.env._(
            "Vendor %(vendor)s created, with its portal user %(login)s (set-password email sent).")) % {
            'vendor': company._get_html_link(), 'login': user.login})
        return True

    def action_blacklist(self):
        """
        Open wizard to blacklist the registration.
        """
        wizard = self.env['supplies.blacklist.wizard'].create({
            'email': self.email,
            'registration_id': self.id,
        })
        return {
            'name': 'Blacklist',
            'type': 'ir.actions.act_window',
            'res_model': 'supplies.blacklist.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_reject(self):
        """
        Open wizard to reject the registration.
        """
        wizard = self.env['supplies.reject.application.wizard'].create({
            'registration_id': self.id,
        })
        return {
            'name': 'Reject Application',
            'type': 'ir.actions.act_window',
            'res_model': 'supplies.reject.application.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }
