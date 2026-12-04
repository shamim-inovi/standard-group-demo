def post_init_hook(env):
    """Set up what XML data files cannot express: company settings, history (orders,
    invoices, timesheets...) dated relative to today, and records computed from others."""
    company = env.ref('base.main_company')
    _configure_company(env, company)
    ensure_usd_rate(env, company)


# BDT per USD: the rate the demo's USD vendor prices were set at
USD_RATE = 122.0


def ensure_usd_rate(env, company):
    """A USD rate for the company (BDT), when it has none: without it 1 USD = 1 BDT, and USD
    quotations and vendor prices compare wrong. Automatic Currency Rates (Accounting settings)
    keep it up to date from then on."""
    usd = env.ref('base.USD')
    if company.currency_id == usd:
        return
    Rate = env['res.currency.rate'].sudo()
    if Rate.search_count([('currency_id', '=', usd.id), ('company_id', 'in', (company.id, False))]):
        return
    Rate.create({
        'currency_id': usd.id,
        'company_id': company.id,
        'name': '2026-01-01',
        'rate': 1 / USD_RATE,
    })


def _configure_company(env, company):
    if company.name in ('My Company', 'YourCompany'):
        company.name = "StandardMH Group"
