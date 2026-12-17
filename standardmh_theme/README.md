# StandardMH Theme (`standardmh_theme`)

Odoo 20. StandardMH Group's colours, taken from its logo, red `#D02D1A` and black `#131313`, for
internal users (the backend) and for vendors and customers (the website and the portal).

## Backend

- `static/src/scss/primary_variables.scss`, **prepended** to `web._assets_primary_variables`.
  Odoo's colour variables are all `!default`, so the first definition wins. It sets the brand
  and action colours under both the Community and the Enterprise names (`$o-community-color`,
  `$o-enterprise-color`, `$o-enterprise-action-color`, `$o-brand-primary`, `$o-action`,
  `$o-main-link-color`). Primary buttons are red; links and active states a darker red.
- Dark mode: `primary_variables.dark.scss`, placed before it in `web.dark_mode_variables`, with
  lighter reds.
- `backend.scss`: a red line under the main menu.

## Website and portal

- On install (`hooks.py`), every website gets these colours as its own: the same customisation
  that Website > Theme > Colors makes (`user_color_palette.scss`). The colours are red, black,
  light grey and white, with the footer and copyright on black. They can be changed there
  afterwards; the module never sets them again.
- `portal.scss` covers the portal pages (`#wrapwrap.o_portal`, `/my/...`): a tinted page, white
  cards, list headers in the website's first colour, and My Account entries as cards. VendorBid's
  requisition and quotation pages already take the website's first colour.

Depends on `web` and `website`. Installed by `standard_group_demo` (a dependency).
