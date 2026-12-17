# Portal: Fit to Screen (`portal_fit_to_screen`)

Odoo 20. A **Fit to screen / Normal width** toggle on every portal page (`/my/...`: My Account,
orders, invoices, addresses, documents, and VendorBid's requisitions and quotations).

- The toggle sits at the right of the breadcrumb's row (a row of its own on pages without a
  breadcrumb, such as My Account). Added by `static/src/js/portal_fit.js` (`web.assets_frontend`,
  which Odoo 20 loads lazily: the script also runs when the page is already loaded).
- Fit to screen: the website's header, the page and the footer all use the whole window (every
  `.container` under `#wrapwrap.o_portal`, by CSS on the `html.o_portal_fit` class).
- One choice for every portal page, kept in the browser (`localStorage` key `portal_fit_to_screen`).
  The template `portal_fit_layout` (inherits `portal.frontend_layout`, portal pages only:
  `is_portal`) applies it before the page shows, so the page does not jump.
- A page that lays out its own blocks can listen to the `portal_fit:change` event
  (`event.detail.on`); VendorBid's requisition and quotation pages do.

Depends on `portal` only. Extracted from VendorBid 20.0.1.50.0 (VendorBid 20.0.1.51.0 depends on it).
