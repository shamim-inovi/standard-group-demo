def post_init_hook(env):
    """Set up what XML data files cannot express: company settings, history (orders,
    invoices, timesheets...) dated relative to today, and records computed from others."""
    company = env.ref('base.main_company')
    _configure_company(env, company)


def _configure_company(env, company):
    if company.name in ('My Company', 'YourCompany'):
        company.name = "Standard Group"
