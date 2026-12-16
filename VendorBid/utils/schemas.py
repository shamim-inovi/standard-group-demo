from pydantic import (
    BaseModel, Field, field_validator,
    model_validator, EmailStr, conbytes, ConfigDict, Base64Str,
    Base64Bytes, StringConstraints
)
from typing import List, Optional, Annotated
from collections import defaultdict
from datetime import date, datetime
import re
import base64

from odoo.tools.binary import BinaryValue


def to_odoo_binary(data: dict) -> dict:
    """Odoo 20 binary fields take base64 text (or a BinaryValue), no longer bytes: turn the
    base64 bytes the schemas produce into text before writing them to a record."""
    return {
        key: value.decode() if isinstance(value, (bytes, bytearray)) else value
        for key, value in data.items()
    }


def from_odoo_binary(value):
    """Odoo 20 reads a binary field as a BinaryValue: give the schemas base64 bytes, as in 18."""
    return value.to_base64().encode() if isinstance(value, BinaryValue) else value

DOC_MAX_SIZE = 1 * 1024 * 1024 # 1 MB
DOC_MIMETYPES = ['application/pdf', 'image/jpeg', 'image/png']
TRADE_LIC_TYPE = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9]{8,20}$")]
TINType = Annotated[str, StringConstraints(pattern=r"^\d{16}$")]

class ContactSchema(BaseModel):
    name: str
    email: EmailStr
    phone: str
    address: str


class ContactOutSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
    name: str
    email: EmailStr
    phone: str
    street: str = Field(alias='address')
    # Odoo 20 has no company_type: is_company is computed (a partner with a VAT is a company)
    type: str = 'contact'

    def model_dump(self, **kwargs):
        data = super().model_dump()
        data['function'] = kwargs.get('function')
        return data


class ClientContactSchema(BaseModel):
    name: str = None
    email: EmailStr = None
    phone: str = None
    address: str = None
    
    @model_validator(mode='before')
    @classmethod
    def check_name_required(cls, values):
        name = values.get('name')
        email = values.get('email')
        phone = values.get('phone')
        address = values.get('address')

        if (email or phone or address) and not name:
            raise ValueError("If email, phone, or address is provided, name must also be provided.")
        return values


class ClientContactOutSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
    name: str
    email: EmailStr | bool
    phone: str | bool
    street: str | bool = Field(alias='address')


class SupplierRegistrationSchema(BaseModel):
    name: str = Field(alias='company_name')
    company_category_type: str
    email: EmailStr
    image_1920: Base64Bytes
    street: str
    street2: str = None
    country_id: Optional[int] = None
    product_category_id : int
    trade_license_number: Optional[TRADE_LIC_TYPE] = None
    vat: Optional[TINType] = None
    commencement_date: Optional[date] = None
    primary_contact_id: ContactSchema
    finance_contact_id: Optional[ContactSchema] = None
    expiry_date: Optional[date] = None
    # Bank info
    bank_name: str
    swift_code: str = None
    iban: str = None
    branch_address: str
    acc_holder_name: str = None
    acc_number: str
    # certification
    certification_name: str = None
    certificate_number: str = None
    certifying_body: str = None
    certification_award_date: Optional[date] = None
    certification_expiry_date: Optional[date] = None
    # client references
    client_ref_ids: List[ClientContactSchema] = []
    # docs
    trade_license_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    certificate_of_incorporation_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    certificate_of_good_standing_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    establishment_card_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    vat_tax_certificate_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    memorandum_of_association_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    identification_of_authorised_person_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    bank_letter_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    past_2_years_financial_statement_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    other_certification_doc: conbytes(max_length=DOC_MAX_SIZE) = None # type: ignore
    company_stamp: conbytes(max_length=DOC_MAX_SIZE) # type: ignore
    #signatory
    signatory_name: str
    authorized_signatory_name: str

    @model_validator(mode='before')
    @classmethod
    def preprocess_data(cls, values):
        groups_types = {'contact', 'client'}
        group_collections = defaultdict(dict)
        for key in values.keys():
            match = re.match(r"([a-zA-Z]+)_(\d+)_(.+)", key)
            if match:
                group, index, field = match.groups()
                if group in groups_types:
                    group_collections[f"{group}_{index}"][field] = values[key]
        grouped_data = dict(group_collections)
        contact_mapping = {
            'contact_1': 'primary_contact_id',
            'contact_2': 'finance_contact_id',
        }
        for key in contact_mapping.keys():
            if key in grouped_data:
                values[contact_mapping[key]] = grouped_data[key]
        client_ref_ids = []
        for key in grouped_data.keys():
            if 'client' in key:
                client_ref_ids.append(grouped_data[key])
        values['client_ref_ids'] = client_ref_ids
        if not values.get('country_id'):  # the form's "no country" option
            values.pop('country_id', None)
        # Binary fields
        binary_file_fields = [
            'image_1920',
            'company_stamp',
            'trade_license_doc',
            'certificate_of_incorporation_doc',
            'certificate_of_good_standing_doc',
            'establishment_card_doc',
            'vat_tax_certificate_doc',
            'memorandum_of_association_doc',
            'identification_of_authorised_person_doc',
            'bank_letter_doc',
            'past_2_years_financial_statement_doc',
            'other_certification_doc',
        ]
        for field in binary_file_fields:
            if field in values:
                file_value = values[field]
                filename = file_value.filename
                mimetype = file_value.mimetype
                if mimetype not in DOC_MIMETYPES:
                    raise ValueError(f"Invalid file format for {filename}. Please upload a valid PDF or image file.")
                values[field] = cls.transform_binary_fields(file_value)
        return values

    @classmethod
    def transform_binary_fields(cls, value):
        if value and hasattr(value, 'read'):
            return base64.b64encode(value.read())
        return value

    @field_validator('commencement_date')
    @classmethod
    def validate_commencement_date(cls, value):
        if value and value >= date.today():
            raise ValueError("Commencement date must be in the past.")
        return value

    @field_validator('expiry_date')
    @classmethod
    def validate_expiry_date(cls, value):
        if value and value <= date.today():
            raise ValueError("Expiry date must be in the future.")
        return value

    @field_validator('certification_award_date')
    @classmethod
    def validate_certification_award_date(cls, value):
        if value and value >= date.today():
            raise ValueError("Certification Award date must be in the past.")
        return value

    @field_validator('certification_expiry_date')
    @classmethod
    def validate_certification_expiry_date(cls, value):
        if value and value <= date.today():
            raise ValueError("Certification Expiry date must be in the future.")
        return value


class BankAccountSchema(BaseModel):
    """The vendor's bank account, read from the registration (Odoo 19+: no res.bank model,
    the bank's name and SWIFT/BIC are fields of res.partner.bank)."""
    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
    bank_name: str
    swift_code: str | bool
    iban: str | bool
    branch_address: str | bool
    acc_holder_name: str | bool
    acc_number: str

    def model_dump(self, **kwargs):
        data = super().model_dump()
        return {
            'bank_name': data['bank_name'],
            'bank_bic': data['swift_code'] or False,
            'iban': data['iban'] or False,
            'branch_address': data['branch_address'] or False,
            'holder_name': data['acc_holder_name'] or False,
            'account_number': data['acc_number'],
        }


class UserSchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
    login: EmailStr = Field(alias='email')
    # no password: the vendor sets it from the signup link in the confirmation email

    def model_dump(self, **kwargs):
        data = super().model_dump()
        data['partner_id'] = kwargs.get('partner_id')
        data['company_id'] = kwargs.get('company_id')
        data['group_ids'] = kwargs.get('group_ids')
        return data


class CompanySchema(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
    name: str
    company_category_type: str
    product_category_id: int
    email: EmailStr
    street: str
    phone: Optional[str] | None = None
    street2: Optional[str] | bool
    country_id: Optional[int] | bool = False
    image_1920: Optional[Base64Bytes] | bool
    company_stamp: Optional[Base64Bytes] | bool
    trade_license_number: Optional[str] | bool
    vat: Optional[str] | bool
    commencement_date: Optional[date] | bool
    expiry_date: Optional[date] | bool
    certification_name: Optional[str] | bool
    certificate_number: Optional[str] | bool
    certifying_body: Optional[str] | bool
    certification_award_date: Optional[date] | bool
    certification_expiry_date: Optional[date] | bool
    trade_license_doc: Optional[bytes] | bool
    certificate_of_incorporation_doc: Optional[bytes] | bool
    certificate_of_good_standing_doc: Optional[bytes] | bool
    establishment_card_doc: Optional[bytes] | bool
    vat_tax_certificate_doc: Optional[bytes] | bool
    memorandum_of_association_doc: Optional[bytes] | bool
    identification_of_authorised_person_doc: Optional[bytes] | bool
    bank_letter_doc: Optional[bytes] | bool
    past_2_years_financial_statement_doc: Optional[bytes] | bool
    other_certification_doc: Optional[bytes] | bool
    signatory_name: str
    authorized_signatory_name: str
    date_registration: datetime
    supplier_rank: int = 1
    # Odoo 20 has no company_type: is_company is computed (a partner with a VAT is a company)

    @model_validator(mode='before')
    @classmethod
    def preprocess_data(cls, values):
        if not isinstance(values, dict):
            data = {}
            for field in cls.model_fields:
                if hasattr(values, field):
                    data[field] = from_odoo_binary(getattr(values, field))
            if hasattr(values, 'primary_contact_id'):
                data['primary_contact_id'] = getattr(values, 'primary_contact_id')
            data['date_registration'] = values.create_date
            product_category = getattr(values, 'product_category_id')
            data['product_category_id'] = getattr(product_category, 'id') or False
            data['country_id'] = values.country_id.id or False
            values = data

        if 'primary_contact_id' in values:
            primary_contact = values['primary_contact_id']
            if hasattr(primary_contact, 'phone'):
                values['phone'] = primary_contact.phone
        return values

class PurchaseOrderLineSchema(BaseModel):
    product_id: int
    product_qty: int
    model_config = ConfigDict(populate_by_name=True)
    # the portal form posts line-N-product_uom; Odoo 19+ calls the PO line's unit uom_id
    uom_id: Optional[int] | None = Field(default=None, alias='product_uom')
    price_unit: float = Field(gt=0)
    # no delivery nor tax column on the portal any more (20.0.1.40.0): charges are lines of their own,
    # the taxes the product's
    delivery_charge: float = Field(default=0, ge=0)
    tax: float = Field(default=0, ge=0)
    date_planned: date
    name: str # description
    # what the vendor offers when it differs from the requisition
    vb_vendor_spec: Optional[str] = None

class PurchaseOrderSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    rfp_id: int
    partner_id: int
    warrenty_period: int
    date_planned: date
    # the portal form posts 'notes'; the PO field is 'note' (Terms and Conditions)
    note: str = Field(alias='notes')
    user_id: int
    # the currency the vendor quotes in (checked by the controller)
    currency_id: Optional[int] = None
    # the vendor's Incoterm (FOB, CFR...), picked on the portal (checked by the controller)
    incoterm_id: Optional[int] = None
    # payment terms and LC type picked on the portal (checked by the controller); '' = not given
    payment_term_id: Optional[int] = None
    lc_type: Optional[str] = None
    lc_tenor_days: Optional[int] = None
    # the vendor's offer: validity, port of loading, mill, lead time (all optional)
    vb_offer_validity: Optional[date] = None
    vb_port_of_loading: Optional[str] = None
    vb_mill: Optional[str] = None
    vb_lead_time_days: Optional[int] = Field(default=None, ge=0)

    @field_validator('vb_offer_validity', 'vb_port_of_loading', 'vb_mill', 'vb_lead_time_days', mode='before')
    @classmethod
    def offer_empty_to_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
        return None if value in ('', None) else value

    @field_validator('payment_term_id', 'lc_tenor_days', 'incoterm_id', mode='before')
    @classmethod
    def empty_to_none(cls, value):
        return None if value in ('', None) else value
    order_line: List[PurchaseOrderLineSchema]

    @model_validator(mode='before')
    @classmethod
    def preprocess_data(cls, values):
        groups_types = {'line'}
        group_collections = defaultdict(dict)
        for key in values.keys():
            match = re.match(r"([a-zA-Z]+)-(\d+)-(.+)", key)
            if match:
                group, index, field = match.groups()
                if group in groups_types:
                    group_collections[f"{group}_{index}"][field] = values[key]
        grouped_data = dict(group_collections)
        date_planned = values.get('date_planned')
        order_line = [{'date_planned': date_planned, **vals} for vals in grouped_data.values()]
        values['order_line'] = order_line
        return values

    def get_new_purchase_order_data(self):
        data = self.model_dump()
        order_line = data.pop('order_line')
        data['order_line'] = []
        for line in order_line:
            data['order_line'].append(
                (0, 0, line)
            )
        return data


class EditProfileSchema(BaseModel):
    street: str = None
    product_category_id: int = None
    trade_license_number: Optional[TRADE_LIC_TYPE] = None
    vat: Optional[TINType] = None
    commencement_date: Optional[date] = None
    expiry_date: Optional[date] = None
    phone: Optional[str] = None

    # Certification
    certification_name: Optional[str] = None
    certificate_number: Optional[str] = None
    certifying_body: Optional[str] = None
    certification_award_date: Optional[date] = None
    certification_expiry_date: Optional[date] = None

    # Documents
    trade_license_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    certificate_of_incorporation_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    certificate_of_good_standing_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    establishment_card_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    vat_tax_certificate_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    memorandum_of_association_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    identification_of_authorised_person_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    bank_letter_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    past_2_years_financial_statement_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    other_certification_doc: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None
    company_stamp: Optional[conbytes(max_length=DOC_MAX_SIZE)] = None

    # Signatory
    signatory_name: Optional[str] = None
    authorized_signatory_name: Optional[str] = None

    @model_validator(mode='before')
    @classmethod
    def preprocess_data(cls, values):
        binary_file_fields = [
            'company_stamp',
            'trade_license_doc',
            'certificate_of_incorporation_doc',
            'certificate_of_good_standing_doc',
            'establishment_card_doc',
            'vat_tax_certificate_doc',
            'memorandum_of_association_doc',
            'identification_of_authorised_person_doc',
            'bank_letter_doc',
            'past_2_years_financial_statement_doc',
            'other_certification_doc',
        ]
        for field in binary_file_fields:
            if field in values:
                file_value = values[field]
                if not file_value:
                    values.pop(field)
                    continue
                filename = file_value.filename
                mimetype = file_value.mimetype
                if mimetype not in DOC_MIMETYPES:
                    raise ValueError(f"Invalid file format for {filename} for field: {field}. Please upload a valid PDF or image file.")
                values[field] = cls.transform_binary_fields(file_value)
        return values

    @classmethod
    def transform_binary_fields(cls, value):
        if value and hasattr(value, 'read'):
            return base64.b64encode(value.read())
        return value

    @field_validator('commencement_date')
    @classmethod
    def validate_commencement_date(cls, value):
        if value and value >= date.today():
            raise ValueError("Commencement date must be in the past.")
        return value

    @field_validator('expiry_date')
    @classmethod
    def validate_expiry_date(cls, value):
        if value and value <= date.today():
            raise ValueError("Expiry date must be in the future.")
        return value

    @field_validator('certification_award_date')
    @classmethod
    def validate_certification_award_date(cls, value):
        if value and value >= date.today():
            raise ValueError("Certification Award date must be in the past.")
        return value

    @field_validator('certification_expiry_date')
    @classmethod
    def validate_certification_expiry_date(cls, value):
        if value and value <= date.today():
            raise ValueError("Certification Expiry date must be in the future.")
        return value