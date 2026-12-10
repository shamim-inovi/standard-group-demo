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
- **Logo**: the website shows the company's logo (Settings > Companies), set again whenever the
  company's logo changes and at every update, unless the website was given a logo of its own
  (Website > Configuration > Settings). 20.0.1.1.0: the StandardMH carton logo that 20.0.1.0.0
  put on the company and the website is taken off (the module ships no logo any more).

Tests: `tests/test_website.py` (the home page without the sample text, the website logo following
the company's, a website's own logo kept, the old carton logo taken off).
