# StandardMH Website

Review of 4 Dec 2026, **PRC-02**: the supplier portal showed Odoo's sample website content
("Your Logo", +1 555-555-5556, info@yourcompany, the sample About-us text).

- **Footer** (`sg_website_footer`, inherits `website.footer_custom`): the portal links (Become a
  Supplier, Purchase Requisitions, My Account, Contact us), a short StandardMH Group text and the
  company's address, email and phone. One xpath on the footer's div, so it also applies to a footer
  edited in the website editor (Odoo copies the view under each website's copy).
- **Header** (`sg_website_header_contact`, inherits `website.header_text_element`): the company's
  phone and email instead of the sample ones.
- Both read `website.company_id` in sudo (the public user cannot read the company's partner):
  nothing is hardcoded, the copyright line already prints the company name.
- **Logo** (`static/img/standardmh_logo.png`): set on the company and its websites at every update,
  only while they have Odoo's sample logo or none; a logo uploaded since stays.

Tests: `tests/test_website.py` (the home page without the sample text, the logo, an uploaded logo
kept).
