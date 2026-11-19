def get_set_password_url(user) -> str:
    """
    Returns a one-time link for a new user to choose their password (Odoo's signup link, as the
    "Send an invitation" button sends). Users are created without a password: no credential is
    ever set to a guessable value or sent by email.
    """
    partner = user.partner_id.sudo()
    partner.signup_prepare(signup_type='signup')
    return partner._get_signup_url()


def get_descendant_category_ids(category) -> list[int]:
    """
    Returns the ids of all descendant categories of the given category
    """
    category_ids = []
    categories = [category]
    while categories:
        child_categories = []
        for category in categories:
            category_ids.append(category.id)
            child_categories.extend(list(category.child_id))
        categories = child_categories
    return category_ids