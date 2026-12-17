# StandardMH's colours as the website's own colours (Website > Theme > Colors, which the editor
# keeps as a customisation of user_color_palette.scss): red, black, a light grey, white; the
# footer and copyright on black (colour combination 5). Set once, on install: the user can
# change them in the website editor, the module never writes them again.
SMH_WEBSITE_COLORS = {
    'o-color-1': '#D02D1A',
    'o-color-2': '#131313',
    'o-color-3': '#F4F4F5',
    'o-color-4': '#FFFFFF',
    'o-color-5': '#131313',
    'menu': '1',
    'footer': '5',
    'copyright': '5',
}


def post_init_hook(env):
    for website in env['website'].search([]):
        env['website.assets'].with_context(website_id=website.id).make_scss_customization(
            '/website/static/src/scss/options/colors/user_color_palette.scss', SMH_WEBSITE_COLORS)
