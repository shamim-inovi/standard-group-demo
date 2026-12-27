from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCartonEstimation(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Attribute = cls.env['product.attribute']
        kg = cls.env.ref('uom.product_uom_kgm')

        def attribute(name, values):
            return Attribute.create({'name': name, 'value_ids': [Command.create({'name': v}) for v in values]})

        def value(attr, name):
            return attr.value_ids.filtered(lambda v: v.name == name)

        cls.ply = attribute('Ply', ['3 Ply', '5 Ply', '7 Ply'])
        cls.size = attribute('Size (L x W x H)', ['300x200x200 mm'])
        cls.grade = attribute('Paper Grade', ['Standard (L150/F100)'])
        cls.paper = attribute('Paper Type', ['Liner', 'Fluting'])
        cls.gsm = attribute('GSM', ['100', '120', '150', '200'])
        cls.deckle = attribute('Reel Width', ['42"', '48"', '54"', '60"'])
        cls.carton = cls.env['product.template'].create({
            'name': 'Carton Box',
            'type': 'consu',
            'list_price': 0.0,  # not priced yet: an existing carton is estimated until it has a sales price
            'attribute_line_ids': [
                Command.create({'attribute_id': cls.ply.id, 'value_ids': [Command.set((value(cls.ply, '3 Ply') | value(cls.ply, '5 Ply')).ids)]}),
                Command.create({'attribute_id': cls.size.id, 'value_ids': [Command.set(cls.size.value_ids.ids)]}),
                Command.create({'attribute_id': cls.grade.id, 'value_ids': [Command.set(cls.grade.value_ids.ids)]}),
            ],
        })
        cls.reel = cls.env['product.template'].create({
            'name': 'Kraft Paper Reel',
            'type': 'consu',
            'uom_id': kg.id,
            'attribute_line_ids': [
                Command.create({'attribute_id': cls.paper.id, 'value_ids': [Command.set(cls.paper.value_ids.ids)]}),
                Command.create({'attribute_id': cls.gsm.id, 'value_ids': [Command.set(cls.gsm.value_ids.ids)]}),
                Command.create({'attribute_id': cls.deckle.id, 'value_ids': [Command.set(cls.deckle.value_ids.ids)]}),
            ],
        })
        for reel in cls.reel.product_variant_ids:
            names = reel.product_template_attribute_value_ids.mapped('name')
            reel.standard_price = 92.0 if 'Liner' in names else 70.0

        def material(name, cost, price=0.0):
            return cls.env['product.product'].create({'name': name, 'type': 'consu', 'uom_id': kg.id,
                                                      'standard_price': cost, 'list_price': price})

        # first (the default one of new customers), in the company's currency, whatever the database has
        cls.pricelist = cls.env['product.pricelist'].create({'name': 'Carton Prices', 'sequence': -1,
                                                             'currency_id': cls.env.company.currency_id.id})
        cls.env.company.write({
            'carton_tmpl_id': cls.carton.id,
            'carton_ply_attribute_id': cls.ply.id,
            'carton_size_attribute_id': cls.size.id,
            'carton_grade_attribute_id': cls.grade.id,
            'carton_reel_tmpl_id': cls.reel.id,
            'carton_liner_value_id': value(cls.paper, 'Liner').id,
            'carton_fluting_value_id': value(cls.paper, 'Fluting').id,
            'carton_gsm_attribute_id': cls.gsm.id,
            'carton_deckle_attribute_id': cls.deckle.id,
            'carton_starch_product_id': material('Starch', 75.0).id,
            'carton_ink_product_id': material('Ink', 480.0).id,
            'carton_wire_product_id': material('Wire', 165.0).id,
            'carton_scrap_product_id': material('Paper Scrap', 0.0, 25.0).id,
            'carton_pricelist_id': cls.pricelist.id,
            'carton_code_prefix': 'FG-CTN',
            'carton_margin': 50.0,
        })
        cls.value = staticmethod(value)
        cls.order = cls.env['sale.order'].create({'partner_id': cls.env['res.partner'].create({'name': 'Apex'}).id,
                                                  'pricelist_id': cls.pricelist.id})

    def _wizard(self, size, ply, liner, fluting, quantity=1000, record=None):
        action = (record or self.order).action_open_carton_estimation()
        form = Form(self.env['carton.estimation.wizard'].with_context(action['context']))
        form.length, form.width, form.height = size
        form.ply_value_id = self.value(self.ply, ply)
        form.liner_gsm_value_id = self.value(self.gsm, liner)
        form.fluting_gsm_value_id = self.value(self.gsm, fluting)
        form.quantity = quantity
        return form

    def test_estimate_like_the_bom(self):
        """The demo carton 3 ply 300x200x200 Standard: the numbers of its BoM"""
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100')
        self.assertEqual(form.deckle, '54"')
        self.assertEqual(form.ups, 3)
        self.assertEqual(form.blank_size, '1035 x 400')
        self.assertAlmostEqual(form.blank_area, 0.414, places=4)
        self.assertAlmostEqual(form.weight, 0.190, places=3)
        self.assertEqual((form.liner_price, form.fluting_price), (92.0, 70.0))
        # BoM per 100: liner 14.20 x 92 + fluting 6.86 x 70 + starch 0.95 x 75 + ink 0.10 x 480 + wire 0.20 x 165
        gross = (14.20 * 92 + 6.86 * 70 + 0.95 * 75 + 0.10 * 480 + 0.20 * 165) / 100
        self.assertAlmostEqual(form.material_cost, gross, places=2)
        share = round(100 * 3.31 * 25 / (gross * 100), 2)  # scrap 3.31 kg at 25
        self.assertAlmostEqual(form.unit_cost, gross * (1 - share / 100), places=2)
        self.assertAlmostEqual(form.unit_price, round(form.unit_cost * 1.5, 2), places=2)
        self.assertAlmostEqual(form.amount, form.unit_price * 1000, places=2)
        self.assertEqual(form.variant_id, self.carton.product_variant_ids.filtered(
            lambda p: '3 Ply' in p.product_template_attribute_value_ids.mapped('name')))
        # the drawing, to scale: the box and its blank
        self.assertIn('<svg', form.drawing)
        self.assertIn('Blank 1035 x 400 mm', form.drawing)
        self.assertIn('L 300', form.drawing)
        self.assertIn('3 Ply', form.drawing)
        # an edited paper price
        form.liner_price = 100.0
        self.assertGreater(form.material_cost, gross)

    def test_new_carton_one_variant(self):
        """A new size and paper grade: one new variant, with its BoM and price, on the quotation"""
        self.assertEqual(len(self.carton.product_variant_ids), 2)
        wizard = self._wizard((600, 500, 400), '3 Ply', '200', '120', quantity=500).save()
        self.assertFalse(wizard.variant_id)
        self.assertEqual(wizard.deckle, '42"')
        wizard.action_insert_order_line()
        variants = self.carton.product_variant_ids
        self.assertEqual(len(variants), 3, "only the wanted variant is created")
        new = self.order.order_line.product_id
        self.assertEqual(set(new.product_template_attribute_value_ids.mapped('name')),
                         {'3 Ply', '600x500x400 mm', 'L200/F120'})
        self.assertEqual(self.order.order_line.product_uom_qty, 500)
        self.assertAlmostEqual(self.order.order_line.price_unit, wizard.unit_price, places=2)
        self.assertEqual(new.default_code, 'FG-CTN-3P-600X500X400-L200F120')
        self.assertTrue(new.image_variant_1920, "its drawing as its image")
        image = self.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'product.product'), ('res_id', '=', new.id), ('res_field', '=', 'image_variant_1920')])
        self.assertEqual(image.mimetype, 'image/png')
        self.assertAlmostEqual(new.weight, wizard.weight, places=2)  # weight precision: 2 decimals by default
        bom = self.env['mrp.bom']._bom_find(new)[new]
        self.assertEqual(bom.product_qty, 100)
        self.assertEqual(len(bom.bom_line_ids), 5)
        self.assertEqual(bom.byproduct_ids.product_id, self.env.company.carton_scrap_product_id)
        self.assertAlmostEqual(new.standard_price, wizard.unit_cost, places=1, msg="Compute Price from BoM: the same cost")
        self.assertAlmostEqual(self.pricelist._get_product_price(new, 1.0), wizard.unit_price, places=2)
        self.assertAlmostEqual(new.lst_price, wizard.unit_price, places=2, msg="its Sales Price: the estimation's")

        # the other ply with the new size and grade: one more variant, no more
        self._wizard((600, 500, 400), '5 Ply', '200', '120').save().action_insert_product()
        self.assertEqual(len(self.carton.product_variant_ids), 4)
        # the same again: the existing variant
        again = self._wizard((600, 500, 400), '3 Ply', '200', '120').save()
        self.assertEqual(again.variant_id, new)
        again.action_insert_product()
        self.assertEqual(len(self.carton.product_variant_ids), 4)
        self.assertEqual(len(self.env['mrp.bom'].search([('product_id', '=', new.id)])), 1)
        # the existing size with the new grade
        self._wizard((300, 200, 200), '3 Ply', '200', '120').save().action_insert_product()
        self.assertEqual(len(self.carton.product_variant_ids), 5)
        # Odoo making the variants again (e.g. an attribute line changed): still those 5
        self.carton._create_variant_ids()
        self.assertEqual(len(self.carton.product_variant_ids), 5)

    def test_gsm_by_paper_type(self):
        """The GSM choices: those of the reels of that paper (no liner 100 reel: not a liner GSM)"""
        self.reel.product_variant_ids.filtered(lambda p: {'Liner', '100'} <= set(
            p.product_template_attribute_value_ids.mapped('name'))).action_archive()
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100')
        gsm_100 = self.value(self.gsm, '100')
        self.assertNotIn(gsm_100, form.liner_gsm_ids)
        self.assertIn(gsm_100, form.fluting_gsm_ids)
        self.assertEqual(len(form.liner_gsm_ids), 3)

    def test_reel_width(self):
        """The suggested reel width is the least scrap; another one can be chosen, and the BoM uses it"""
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100')
        deckle_54, deckle_42 = self.value(self.deckle, '54"'), self.value(self.deckle, '42"')
        self.assertEqual(form.suggested_deckle_id, deckle_54)
        self.assertEqual(form.deckle_value_id, deckle_54)
        self.assertEqual(len(form.deckle_ids), 4)
        self.assertIn('Suggested', form.deckle_comparison)
        self.assertFalse(form.deckle_note)
        best_cost = form.unit_cost
        form.deckle_value_id = deckle_42
        self.assertEqual(form.deckle, '42"')
        self.assertEqual(form.ups, 2)
        self.assertGreater(form.unit_cost, best_cost, "more trim: more paper")
        self.assertIn('more scrap', form.deckle_note)
        # a new size: the suggested width again
        form.width = 210
        self.assertEqual(form.deckle_value_id, form.suggested_deckle_id)
        form.width = 200
        form.deckle_value_id = deckle_42
        wizard = form.save()
        variant = wizard.variant_id
        self.assertTrue(variant, "the existing 3 ply 300x200x200 Standard, without a BoM in this test")
        wizard.action_insert_product()
        bom = self.env['mrp.bom']._bom_find(variant)[variant]
        self.assertTrue(all('42"' in name for name in bom.bom_line_ids.filtered(
            lambda l: l.product_id.product_tmpl_id == self.reel).product_id.mapped('display_name')))

    def test_vendor_price_without_cost(self):
        """Materials not bought yet (cost 0): the first vendor's price per kg, and the new carton's
        cost is the estimate's"""
        self.reel.product_variant_ids.standard_price = 0.0
        self.env.company.carton_starch_product_id.standard_price = 0.0
        vendor = self.env['res.partner'].create({'name': 'Mill'})
        reel_unit = self.env['uom.uom'].create({
            'name': 'Reel (500 kg)', 'relative_factor': 500, 'relative_uom_id': self.env.ref('uom.product_uom_kgm').id})
        liner = self.reel.product_variant_ids.filtered(lambda p: {'Liner', '150', '54"'} <= set(
            p.product_template_attribute_value_ids.mapped('name')))
        self.env['product.supplierinfo'].create({
            'partner_id': vendor.id, 'product_tmpl_id': self.reel.id, 'product_id': liner.id,
            'uom_id': reel_unit.id, 'price': 45500.0})
        self.env['product.supplierinfo'].create({
            'partner_id': vendor.id, 'product_tmpl_id': self.env.company.carton_starch_product_id.product_tmpl_id.id,
            'price': 80.0})
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100')
        self.assertAlmostEqual(form.liner_price, 91.0, msg="45,500 per 500 kg reel")
        self.assertEqual(form.fluting_price, 0.0, "no cost, no vendor")
        self.assertIn('80.00', form.breakdown, "starch at its vendor price")
        form.fluting_price = 70.0
        wizard = form.save()
        wizard.action_insert_product()
        self.assertAlmostEqual(wizard.variant_id.standard_price, wizard.unit_cost, places=2)

    def test_exchange_rate(self):
        """Prices in a foreign currency (USD for deemed export): Odoo's latest rate by default,
        editable; the vendor prices in it and the price in it follow the rate"""
        company = self.env.company
        foreign = self.env['res.currency'].create({'name': 'XFC', 'symbol': 'X', 'rounding': 0.01})
        self.pricelist.currency_id = foreign
        Rate = self.env['res.currency.rate']
        Rate.search([('currency_id', '=', company.currency_id.id)]).unlink()
        order = self.env['sale.order'].create({'partner_id': self.order.partner_id.id, 'pricelist_id': self.pricelist.id})
        self.assertEqual(order.currency_id, foreign)
        # no rate: the user gives it
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=order)
        self.assertTrue(form.foreign_currency)
        self.assertEqual(form.exchange_rate, 0.0)
        self.assertIn('No XFC rate', form.rate_note)
        self.assertFalse(form.unit_price_sale)
        with self.assertRaises(UserError):
            form.save().action_insert_order_line()
        # Odoo's latest rate (not today's): 1 XFC = 100 company units
        Rate.create({'currency_id': foreign.id, 'company_id': company.id, 'name': '2026-01-01', 'rate': 0.01})
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=order)
        self.assertAlmostEqual(form.exchange_rate, 100.0)
        self.assertIn('latest rate', form.rate_note)
        self.assertAlmostEqual(form.unit_price_sale, round(form.unit_price / 100, 2))
        # a vendor price in XFC: at the rate
        liner = self.reel.product_variant_ids.filtered(lambda p: {'Liner', '150'} <= set(
            p.product_template_attribute_value_ids.mapped('name')))
        liner.standard_price = 0.0
        self.env['product.supplierinfo'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Huaxin'}).id, 'product_tmpl_id': self.reel.id,
            'product_id': liner[0].id, 'price': 0.8, 'currency_id': foreign.id})
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=order)
        self.assertAlmostEqual(form.liner_price, 80.0)
        # the user's rate: 1 XFC = 120
        form.exchange_rate = 120.0
        self.assertAlmostEqual(form.liner_price, 96.0, msg="the vendor price at the new rate")
        self.assertAlmostEqual(form.unit_price_sale, round(form.unit_price / 120, 2))
        wizard = form.save()
        wizard.action_insert_order_line()
        self.assertAlmostEqual(order.order_line.price_unit, wizard.unit_price_sale, places=2,
                               msg="the quotation's price at the user's rate")

    def test_saved_and_sent(self):
        """Saved for the sales team (inputs, results, drawing); the lead's customer gets the price,
        the weight and the drawing by email, not the cost"""
        lead = self.env['crm.lead'].create({'name': 'Boxes', 'type': 'opportunity', 'contact_name': 'Rahim Uddin',
                                            'partner_name': 'Apex Foods', 'email_from': 'rahim@apexfoods.example.com'})
        wizard = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=2000, record=lead).save()
        wizard.action_save()
        estimation = wizard.estimation_id
        self.assertTrue(estimation.name.startswith('EST/'))
        self.assertEqual(estimation.lead_id, lead)
        self.assertEqual((estimation.length, estimation.quantity), (300, 2000))
        self.assertAlmostEqual(estimation.unit_cost, wizard.unit_cost, places=2)
        self.assertAlmostEqual(estimation.unit_price, wizard.unit_price, places=2)
        self.assertIn('<table', estimation.breakdown)
        self.assertTrue(estimation.drawing)
        self.assertEqual(lead.carton_estimation_count, 1)
        self.assertAlmostEqual(lead.expected_revenue, estimation.amount, places=2, msg="the lead's revenue: the estimate")
        # saved again from the same Estimation: the same one, updated
        wizard.margin_percent = 40.0
        wizard.action_save()
        self.assertEqual(lead.carton_estimation_count, 1)
        self.assertEqual(estimation.margin_percent, 40.0)

        action = wizard.action_send_to_customer()
        composer = self.env['mail.compose.message'].browse(action['res_id'])
        self.assertEqual(composer.model, 'crm.lead')
        self.assertEqual(composer.partner_ids, lead.partner_id)
        body = str(composer.body)
        self.assertIn('Price per piece', body)
        self.assertIn('2,000', body)
        self.assertIn('%.3f kg' % estimation.weight, body)
        self.assertIn('/web/image/', body, "the drawing in the email")
        self.assertNotIn('Cost', body)
        self.assertNotIn('%.2f' % estimation.unit_cost, body)
        self.assertEqual(composer.attachment_ids.mimetype, 'image/png')
        composer._action_send_mail()
        message = lead.message_ids[:1]
        self.assertIn('Price per piece', str(message.body))
        self.assertEqual(message.attachment_ids, composer.attachment_ids)

        # Insert into Product: saved too, with the carton
        other = self._wizard((400, 300, 300), '3 Ply', '150', '100', record=lead).save()
        other.action_insert_product()
        self.assertEqual(lead.carton_estimation_count, 2)
        self.assertEqual(other.estimation_id.variant_id, other._find_variant())

    def _sent_estimation(self):
        """An estimation of a lead, its email composer opened by Send to Customer"""
        lead = self.env['crm.lead'].create({'name': 'Boxes', 'type': 'opportunity', 'contact_name': 'Rahim Uddin',
                                            'partner_name': 'Apex Foods', 'email_from': 'rahim@apexfoods.example.com'})
        wizard = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=2000, record=lead).save()
        action = wizard.action_send_to_customer()
        composer = self.env['mail.compose.message'].with_context(action['context']).browse(action['res_id'])
        return lead, wizard.estimation_id, composer

    def test_chatter_email_and_reply(self):
        """Send to Customer: one email, from the lead, logged on the estimation too; the customer's
        reply reaches the lead, not the estimation"""
        lead, estimation, composer = self._sent_estimation()
        before = estimation.message_ids
        self.assertNotIn('emailed', str(before.mapped('body')), "nothing logged until the email is sent")
        composer._action_send_mail()
        message = lead.message_ids[:1]
        log = estimation.message_ids - before
        self.assertEqual(len(log), 1)
        self.assertIn('rahim@apexfoods.example.com', log.body)
        self.assertIn('Price per piece', log.body)
        self.assertEqual(log.subject, message.subject)
        self.assertTrue(log.subtype_id.internal, "a note")
        self.assertFalse(log.notification_ids, "nobody emailed a second time")
        self.assertEqual(message.notified_partner_ids, lead.partner_id)
        self.assertEqual(log.attachment_ids.mapped('name'), message.attachment_ids.mapped('name'))
        self.assertEqual(log.attachment_ids.res_model, 'carton.estimation')
        self.assertEqual(message.attachment_ids.res_model, 'crm.lead', "the lead keeps its own")

        # the customer replies to the email, as the mail server hands it over
        logged = estimation.message_ids
        self.env['mail.thread'].with_context(mail_channel_nolog=True).message_process(False, (
            'From: Rahim Uddin <rahim@apexfoods.example.com>\r\n'
            'To: %s\r\n'
            'Subject: Re: %s\r\n'
            'Message-ID: <reply-1@apexfoods.example.com>\r\n'
            'In-Reply-To: %s\r\n'
            'References: %s\r\n'
            'Content-Type: text/plain; charset="utf-8"\r\n\r\n'
            'We can pay 0.80 per carton\r\n') % (
                message.reply_to or 'catchall@example.com', message.subject, message.message_id, message.message_id))
        self.assertIn('We can pay 0.80', lead.message_ids[:1].body)
        self.assertEqual(lead.message_ids[:1].author_id, lead.partner_id)
        self.assertEqual(estimation.message_ids, logged, "the reply is on the lead only")

        # another message of the lead is not logged on the estimation
        lead.message_post(body='Thank you', subtype_xmlid='mail.mt_comment')
        self.assertEqual(estimation.message_ids, logged)

    def test_chatter_email_scheduled(self):
        """Send Later: logged when the email leaves, not before"""
        lead, estimation, composer = self._sent_estimation()
        before = estimation.message_ids
        composer.scheduled_date = fields.Datetime.now() + timedelta(days=1)
        scheduled = composer._action_schedule_message()
        self.assertEqual(estimation.message_ids, before)
        scheduled._post_message()
        self.assertIn('Price per piece', lead.message_ids[:1].body)
        self.assertIn('Price per piece', (estimation.message_ids - before).body)

    def test_chatter_offers(self):
        """Each customer's offer saved is logged on the estimation, and on its lead as before"""
        lead, estimation, _composer = self._sent_estimation()
        cost = estimation.unit_cost
        for factor, note in ((1.1, 'By email'), (1.2, 'On the phone')):
            before, lead_before = estimation.message_ids, lead.message_ids
            self.env['carton.estimation.offer.wizard'].create({
                'estimation_id': estimation.id, 'offer_price': round(cost * factor, 2), 'note': note}).action_apply()
            self.assertIn(note, (estimation.message_ids - before).body)
            self.assertIn('%.2f' % round(cost * factor, 2), (estimation.message_ids - before).body)
            self.assertIn(note, (lead.message_ids - lead_before).body)
        self.assertIn('<chatter', self.env['carton.estimation'].get_view(view_type='form')['arch'])

    def test_lead_stage(self):
        """A saved estimation moves its lead to the estimation stage, never back"""
        Stage = self.env['crm.stage']
        new, estimation_stage, proposition = (Stage.create({'name': name, 'sequence': seq})
                                              for name, seq in (('T New', 1), ('T Estimation', 2), ('T Proposition', 3)))
        self.env.company.carton_lead_stage_id = estimation_stage
        lead = self.env['crm.lead'].create({'name': 'Boxes', 'type': 'opportunity', 'stage_id': new.id})
        self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead).save().action_save()
        self.assertEqual(lead.stage_id, estimation_stage)
        lead.stage_id = proposition
        self._wizard((400, 300, 300), '3 Ply', '150', '100', record=lead).save().action_save()
        self.assertEqual(lead.stage_id, proposition, "not back to an earlier stage")
        self.env.company.carton_lead_stage_id = False
        other = self.env['crm.lead'].create({'name': 'More boxes', 'type': 'opportunity', 'stage_id': new.id})
        self._wizard((300, 200, 200), '3 Ply', '150', '100', record=other).save().action_save()
        self.assertEqual(other.stage_id, new, "no stage set: the lead stays")

    def test_insert_product_from_saved(self):
        """The saved estimation's Insert into Product: the carton with its BoM, as the Estimation's"""
        wizard = self._wizard((500, 400, 300), '3 Ply', '150', '100').save()
        estimation = wizard._save_estimation()
        self.assertFalse(estimation.variant_id)
        action = estimation.action_insert_product()
        self.assertEqual(action['tag'], 'display_notification')
        variant = estimation.variant_id
        self.assertTrue(variant)
        self.assertEqual(variant, wizard._find_variant())
        self.assertTrue(self.env['mrp.bom']._bom_find(variant)[variant])
        self.assertIn('created', action['params']['message'])
        estimation.variant_id = False
        self.assertIn('exists already', estimation.action_insert_product()['params']['message'])
        self.assertEqual(estimation.variant_id, variant)

    def test_scrap_worth_more(self):
        """A wrong scrap price (worth more than the materials): a warning, no crash"""
        self.env.company.carton_scrap_product_id.lst_price = 5000.0
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100')
        self.assertIn('scrap is worth', form.error)
        with self.assertRaises(UserError):
            form.save().action_insert_product()

    def test_too_wide(self):
        form = self._wizard((800, 900, 800), '3 Ply', '150', '100')
        self.assertTrue(form.error)
        self.assertFalse(form.deckle)
        with self.assertRaises(UserError):
            form.save().action_insert_product()

    def test_not_configured(self):
        self.env.company.carton_tmpl_id = False
        with self.assertRaises(UserError):
            self.env['carton.estimation.wizard'].with_context(default_order_id=self.order.id).default_get(['order_id'])

    def test_views(self):
        self.env['carton.estimation.wizard'].get_views([(False, 'form')])
        self.env['res.config.settings'].get_views([(False, 'form')])
        self.env['sale.order'].get_views([(False, 'form')])
        self.env['crm.lead'].get_views([(False, 'form')])
        self.env['carton.estimation'].get_views([(False, 'form'), (False, 'list'), (False, 'search')])
        self.env['carton.estimation.offer'].get_views([(False, 'list')])

    def test_from_lead(self):
        """From a lead: its quotation with the carton; the customer made from the lead's contact,
        the Expected Revenue the estimated amount"""
        lead = self.env['crm.lead'].create({'name': 'Boxes for Apex Foods', 'type': 'opportunity',
                                            'contact_name': 'Rahim Uddin', 'partner_name': 'Apex Foods', 'email_from': 'buy@apexfoods.example.com'})
        wizard = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=2000, record=lead).save()
        self.assertEqual(wizard.lead_id, lead)
        action = wizard.action_create_quotation()
        order = self.env['sale.order'].browse(action['res_id'])
        self.assertEqual(order.opportunity_id, lead)
        self.assertEqual(order.partner_id, lead.partner_id)
        self.assertEqual(lead.partner_id.name, 'Rahim Uddin')
        self.assertEqual(order.order_line.product_uom_qty, 2000)
        self.assertAlmostEqual(order.order_line.price_unit, wizard.unit_price, places=2)
        self.assertAlmostEqual(lead.expected_revenue, wizard.amount, places=2)
        # a second estimate: another quotation, the Expected Revenue kept
        self._wizard((300, 200, 200), '3 Ply', '200', '120', record=lead).save().action_create_quotation()
        self.assertEqual(len(lead.order_ids), 2)
        self.assertAlmostEqual(lead.expected_revenue, wizard.amount, places=2)

    def test_quotation_from_saved(self):
        """A saved estimation makes the lead's quotation at its saved price, once"""
        lead = self.env['crm.lead'].create({'name': 'Boxes', 'type': 'opportunity', 'contact_name': 'Karim Mia',
                                            'partner_name': 'Delta Foods', 'email_from': 'karim@delta.example.com'})
        wizard = self._wizard((350, 250, 250), '3 Ply', '150', '100', quantity=3000, record=lead).save()
        wizard.action_save()
        estimation = wizard.estimation_id
        self.assertFalse(estimation.order_id)
        action = estimation.action_create_quotation()
        order = self.env['sale.order'].browse(action['res_id'])
        self.assertEqual(order.opportunity_id, lead)
        self.assertEqual(estimation.order_id, order)
        self.assertEqual(order.order_line.product_id, estimation.variant_id)
        self.assertTrue(estimation.variant_id.bom_ids)
        self.assertEqual(order.order_line.product_uom_qty, 3000)
        self.assertAlmostEqual(order.order_line.price_unit, estimation._quotation_price(order.currency_id), places=2)
        with self.assertRaises(UserError):
            estimation.action_create_quotation()

    def test_customer_offer(self):
        """The customer asks for a lower price: recorded, then the quotation at the chosen price"""
        lead = self.env['crm.lead'].create({'name': 'Boxes', 'type': 'opportunity', 'contact_name': 'Karim Mia',
                                            'partner_name': 'Delta Foods', 'email_from': 'karim@delta.example.com'})
        wizard = self._wizard((350, 250, 250), '3 Ply', '150', '100', quantity=3000, record=lead).save()
        wizard.action_save()
        estimation = wizard.estimation_id
        ours = estimation._customer_price()[0]
        offer = round(ours * 0.9, 2)
        action = estimation.action_customer_offer()
        form = self.env['carton.estimation.offer.wizard'].with_context(action['context']).create(
            {'offer_price': offer, 'note': 'Asked by email'})
        self.assertAlmostEqual(form.our_price, ours, places=2)
        self.assertLess(form.offer_markup, estimation.margin_percent)
        form.action_apply()
        self.assertEqual(estimation.customer_offer_price, offer)
        self.assertIn('Asked by email', lead.message_ids[:1].body)
        self.assertLess(estimation.offer_markup, estimation.margin_percent)
        # the margin on price (as the order's Margin) beside the markup on cost
        price = estimation.unit_price
        self.assertAlmostEqual(estimation.price_margin, 100 * (price - estimation.unit_cost) / price, places=2)
        self.assertLess(estimation.price_margin, estimation.margin_percent, "a margin on price is below the markup")
        self.assertLess(estimation.offer_margin, estimation.offer_markup)

        # with an offer, Create Quotation asks which price
        action = estimation.action_create_quotation()
        self.assertEqual(action['res_model'], 'carton.estimation.quote.wizard')
        choice = self.env['carton.estimation.quote.wizard'].with_context(action['context']).create({})
        self.assertEqual(choice.price_source, 'customer')
        order = self.env['sale.order'].browse(choice.action_create()['res_id'])
        self.assertAlmostEqual(order.order_line.price_unit, estimation._quotation_price(order.currency_id, 'customer'),
                               places=2)
        self.assertLess(order.order_line.price_unit, estimation._quotation_price(order.currency_id), 2)
        # the carton made with the quotation: the offer as its Sales Price
        carton = order.order_line.product_id
        self.assertAlmostEqual(carton.lst_price, estimation._quotation_price(carton.currency_id, 'customer'), places=2)

    def _offer(self, estimation, price, **vals):
        """The Customer Offer popup, filled as in the browser and saved"""
        action = estimation.action_customer_offer()
        form = Form(self.env[action['res_model']].with_context(action['context']))
        form.offer_price = price
        for fname, value in vals.items():
            form[fname] = value
        wizard = form.save()
        wizard.action_apply()
        return wizard

    def test_customer_offers_kept(self):
        """Every customer's offer is kept with its markup, margin, date and user; the quotation
        takes the latest one"""
        lead = self.env['crm.lead'].create({'name': 'Boxes', 'type': 'opportunity', 'contact_name': 'Karim Mia',
                                            'partner_name': 'Delta Foods', 'email_from': 'karim@delta.example.com'})
        wizard = self._wizard((350, 250, 250), '3 Ply', '150', '100', quantity=3000, record=lead).save()
        wizard.action_save()
        estimation = wizard.estimation_id
        self.assertEqual(estimation.customer_offer_count, 0)
        cost = estimation.unit_cost
        first, second = round(cost * 1.10, 2), round(cost * 1.25, 2)
        self._offer(estimation, first, offer_date='2026-12-20', note='First mail')
        popup = self._offer(estimation, second, offer_date='2026-12-22', note='On the phone')
        # the popup: both figures, on the two formulas
        self.assertAlmostEqual(popup.offer_markup, 100 * (second - cost) / cost, places=2)
        self.assertAlmostEqual(popup.offer_margin, 100 * (second - cost) / second, places=2)

        offers = estimation.customer_offer_ids
        self.assertEqual(estimation.customer_offer_count, 2)
        self.assertEqual(offers.mapped('price'), [second, first], "the latest first")
        self.assertEqual([str(date) for date in offers.mapped('date')], ['2026-12-22', '2026-12-20'])
        self.assertEqual(offers.user_id, self.env.user)
        for offer in offers:
            self.assertAlmostEqual(offer.markup, 100 * (offer.price - cost) / cost, places=2)
            self.assertAlmostEqual(offer.margin, 100 * (offer.price - cost) / offer.price, places=2)
        action = estimation.action_view_customer_offers()
        self.assertEqual(self.env[action['res_model']].search(action['domain']), offers)
        self.assertEqual((estimation.customer_offer_price, estimation.customer_offer_note), (second, 'On the phone'))

        # an offer of an earlier day recorded after: kept, not the latest
        self._offer(estimation, first, offer_date='2026-12-21')
        self.assertEqual((estimation.customer_offer_count, estimation.customer_offer_price), (3, second))
        # two on the same day: the last one recorded
        third = round(cost * 1.20, 2)
        self._offer(estimation, third, offer_date='2026-12-22')
        self.assertEqual(estimation.customer_offer_price, third)

        choice = self.env['carton.estimation.quote.wizard'].with_context(
            estimation.action_create_quotation()['context']).create({'price_source': 'customer'})
        self.assertAlmostEqual(choice.offer_price, third)
        order = self.env['sale.order'].browse(choice.action_create()['res_id'])
        self.assertAlmostEqual(order.order_line.price_unit, estimation._quotation_price(order.currency_id, 'customer'), 2)
        self.assertAlmostEqual(order.currency_id._convert(order.order_line.price_unit, estimation.currency_id), third,
                               delta=0.01 * (estimation.exchange_rate or 1))

    def test_customer_offer_foreign_currency(self):
        """An offer in the sale currency: markup and margin at the estimation's rate"""
        usd = self.env.ref('base.USD') if self.env.company.currency_id != self.env.ref('base.USD') else self.env.ref('base.EUR')
        usd.active = True
        estimation = self.env['carton.estimation'].create({
            'sale_currency_id': usd.id, 'exchange_rate': 100.0, 'unit_cost': 80.0, 'unit_price': 120.0,
            'unit_price_sale': 1.2})
        self.assertEqual(self._offer(estimation, 1.0).currency_id, usd)
        offer = estimation.customer_offer_ids
        self.assertEqual((offer.price, offer.currency_id), (1.0, usd))
        self.assertAlmostEqual(offer.markup, 25.0)  # 20 / 80
        self.assertAlmostEqual(offer.margin, 20.0)  # 20 / 100

    def test_customer_offer_zero(self):
        """Nothing to divide by: no error; a price of zero is refused"""
        estimation = self.env['carton.estimation'].create({'unit_cost': 0.0, 'unit_price': 10.0})
        self.assertEqual(estimation._offer_percents(8.0, estimation.currency_id), (0.0, 100.0))
        self.assertEqual(estimation._offer_percents(0.0, estimation.currency_id), (0.0, 0.0))
        estimation.unit_cost = 10.0
        self.assertEqual(estimation._offer_percents(0.0, estimation.currency_id), (0.0, 0.0))
        markup, margin = estimation._offer_percents(8.0, estimation.currency_id)
        self.assertAlmostEqual(markup, -20.0)
        self.assertAlmostEqual(margin, -25.0)
        with self.assertRaises(UserError):
            self._offer(estimation, 0.0)
        self.assertFalse(estimation.customer_offer_ids)

    def test_customer_offers_access(self):
        """A salesperson records offers and cannot change or delete them"""
        user = self.env['res.users'].create({
            'name': 'Seller', 'login': 'offer_seller',
            'group_ids': [Command.set([self.env.ref('base.group_user').id,
                                       self.env.ref('sales_team.group_sale_salesman').id])]})
        estimation = self.env['carton.estimation'].create({'unit_cost': 10.0, 'unit_price': 15.0})
        self.env['carton.estimation.offer.wizard'].with_user(user).create(
            {'estimation_id': estimation.id, 'offer_price': 12.0}).action_apply()
        offer = estimation.customer_offer_ids
        self.assertEqual((offer.price, offer.user_id), (12.0, user))
        self.assertEqual(estimation.customer_offer_price, 12.0)
        self.assertTrue(offer.with_user(user).has_access('read'))
        self.assertFalse(offer.with_user(user).has_access('write'))
        self.assertFalse(offer.with_user(user).has_access('unlink'))

    def test_operations_copied(self):
        """A new carton's BoM gets the operations of another carton's BoM, each material at its
        operation"""
        company = self.env.company
        corrugator, stitcher = self.env['mrp.workcenter'].create([{'name': 'Corrugator'}, {'name': 'Stitcher'}])
        existing = self.carton.product_variant_ids[:1]
        liner = self.reel.product_variant_ids[:1]
        source = self.env['mrp.bom'].create({
            'product_tmpl_id': self.carton.id, 'product_id': existing.id, 'product_qty': 100,
            'operation_ids': [
                Command.create({'name': 'Corrugating', 'workcenter_id': corrugator.id, 'time_cycle_manual': 1.5, 'sequence': 1}),
                Command.create({'name': 'Stitching', 'workcenter_id': stitcher.id, 'time_cycle_manual': 10, 'sequence': 2}),
            ],
        })
        corrugating, stitching = source.operation_ids.sorted('sequence')
        source.bom_line_ids = [
            Command.create({'product_id': liner.id, 'product_qty': 10, 'operation_id': corrugating.id}),
            Command.create({'product_id': company.carton_wire_product_id.id, 'product_qty': 0.2, 'operation_id': stitching.id}),
        ]
        source.byproduct_ids = [Command.create({'product_id': company.carton_scrap_product_id.id, 'product_qty': 3,
                                                'operation_id': corrugating.id})]
        wizard = self._wizard((600, 500, 400), '3 Ply', '200', '120').save()
        wizard.action_insert_product()
        new = self.carton.product_variant_ids.filtered(
            lambda p: '600x500x400 mm' in p.product_template_attribute_value_ids.mapped('name'))
        bom = self.env['mrp.bom']._bom_find(new)[new]
        self.assertEqual(bom.operation_ids.mapped('name'), ['Corrugating', 'Stitching'])
        self.assertEqual(bom.operation_ids.mapped('time_cycle_manual'), [1.5, 10])
        new_corrugating, new_stitching = bom.operation_ids.sorted('sequence')
        by_product = {line.product_id: line.operation_id for line in bom.bom_line_ids}
        self.assertEqual(by_product[company.carton_wire_product_id], new_stitching)
        self.assertEqual(by_product[company.carton_starch_product_id].id, False, "not on the other BoM")
        reels = bom.bom_line_ids.filtered(lambda l: l.product_tmpl_id == self.reel)
        self.assertEqual(reels.operation_id, new_corrugating, "another reel: the same operation")
        self.assertEqual(bom.byproduct_ids.operation_id, new_corrugating)
        self.assertEqual(source.operation_ids, corrugating | stitching, "the other BoM keeps its own")

    def test_conversion_cost(self):
        """The operations' machines and labour in the estimate's cost, as in the BoM cost: the
        carton's cost is the estimation's"""
        corrugator = self.env['mrp.workcenter'].create({'name': 'Corrugator', 'costs_hour': 3000})
        existing = self.carton.product_variant_ids[:1]
        self.env['mrp.bom'].create({
            'product_tmpl_id': self.carton.id, 'product_id': existing.id, 'product_qty': 100,
            'operation_ids': [Command.create({'name': 'Corrugating', 'workcenter_id': corrugator.id,
                                              'time_cycle_manual': 2})],
        })
        wizard = self._wizard((600, 500, 400), '3 Ply', '200', '120').save()
        self.assertAlmostEqual(wizard.conversion_cost, 3000 * 2 / 60 / 100, places=2)
        self.assertAlmostEqual(
            wizard.unit_cost, (wizard.material_cost + wizard.conversion_cost) - wizard.scrap_credit, places=2)
        self.assertIn('Conversion', wizard.breakdown)
        wizard.action_insert_product()
        new = wizard.variant_id
        self.assertAlmostEqual(new.standard_price, wizard.unit_cost, places=1, msg="the BoM cost: the same")

    # a carton there is already: its sales price, no estimation

    def _lead(self, **vals):
        return self.env['crm.lead'].create({
            'name': 'Boxes', 'type': 'opportunity', 'contact_name': 'Rahim Uddin', 'partner_name': 'Apex Foods',
            'email_from': 'rahim@apexfoods.example.com', **vals})

    def _carton(self, ply='3 Ply'):
        return self.carton.product_variant_ids.filtered(
            lambda p: ply in p.product_template_attribute_value_ids.mapped('name'))[:1]

    def _price(self, variant, price, listed=None):
        """The carton's own Sales Price, and its price on the pricelist (`listed`, else the same)"""
        variant.lst_price = price
        self.pricelist.item_ids = [Command.create({
            'applied_on': '0_product_variant', 'product_tmpl_id': variant.product_tmpl_id.id,
            'product_id': variant.id, 'compute_price': 'fixed', 'fixed_price': listed or price})]

    def _shown(self, form, fname):
        return not form._get_modifier(fname, 'invisible')

    def test_existing_carton_from_lead(self):
        """From a lead, a carton that exists: its sales price and no estimation; its quotation at
        that price"""
        carton = self._carton()
        self._price(carton, 20.0)
        lead = self._lead()
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=2000, record=lead)
        self.assertTrue(form.use_existing)
        self.assertEqual(form.variant_id, carton)
        self.assertEqual((form.existing_price, form.existing_amount), (20.0, 40000.0))
        for fname in ('unit_cost', 'unit_price', 'amount', 'breakdown', 'margin_percent', 'liner_price'):
            self.assertFalse(self._shown(form, fname), fname)
        self.assertTrue(self._shown(form, 'existing_price'))
        order = self.env['sale.order'].browse(form.save().action_create_quotation()['res_id'])
        self.assertEqual(order.opportunity_id, lead)
        self.assertEqual(order.order_line.product_id, carton)
        self.assertEqual((order.order_line.product_uom_qty, order.order_line.price_unit), (2000, 20.0))
        self.assertEqual(lead.expected_revenue, 40000.0)
        self.assertFalse(lead.carton_estimation_ids, "nothing estimated, nothing saved")
        self.assertEqual(carton.lst_price, 20.0)

    def test_new_size_from_lead(self):
        """From a lead, a size there is not: estimated as before"""
        self._price(self._carton(), 20.0)
        lead = self._lead()
        form = self._wizard((600, 500, 400), '3 Ply', '150', '100', record=lead)
        self.assertFalse(form.use_existing)
        self.assertTrue(form.unit_price)
        for fname in ('unit_cost', 'unit_price', 'amount', 'breakdown', 'margin_percent', 'liner_price'):
            self.assertTrue(self._shown(form, fname), fname)
        self.assertFalse(self._shown(form, 'existing_price'))
        wizard = form.save()
        order = self.env['sale.order'].browse(wizard.action_create_quotation()['res_id'])
        self.assertAlmostEqual(order.order_line.price_unit, wizard.unit_price, places=2)
        self.assertEqual(len(lead.carton_estimation_ids), 1)
        estimation = lead.carton_estimation_ids
        self.assertFalse(estimation.sales_price, "estimated, though the carton exists now")
        self.assertAlmostEqual(estimation.unit_cost, wizard.unit_cost, places=2)
        # it exists now: the next lead gets its sales price
        again = self._wizard((600, 500, 400), '3 Ply', '150', '100', record=self._lead())
        self.assertTrue(again.use_existing)
        self.assertEqual(again.variant_id, order.order_line.product_id)
        self.assertAlmostEqual(again.existing_price, wizard.unit_price, places=2)

    def test_existing_needs_the_same_ply_and_paper(self):
        """The size alone is not the carton: the ply and both papers too"""
        self._price(self._carton('3 Ply'), 20.0)
        self._price(self._carton('5 Ply'), 35.0)
        action = self._lead().action_open_carton_estimation()
        form = Form(self.env['carton.estimation.wizard'].with_context(action['context']))
        form.length, form.width, form.height = 300, 200, 200
        self.assertFalse(form.use_existing, "the size")
        form.ply_value_id = self.value(self.ply, '5 Ply')
        self.assertFalse(form.use_existing, "the size and the ply")
        form.liner_gsm_value_id = self.value(self.gsm, '150')
        self.assertFalse(form.use_existing, "one paper")
        form.fluting_gsm_value_id = self.value(self.gsm, '100')
        self.assertTrue(form.use_existing)
        self.assertEqual((form.variant_id, form.existing_price), (self._carton('5 Ply'), 35.0))
        for fname, other, same in (('ply_value_id', self.value(self.ply, '7 Ply'), self.value(self.ply, '5 Ply')),
                                   ('liner_gsm_value_id', self.value(self.gsm, '200'), self.value(self.gsm, '150')),
                                   ('fluting_gsm_value_id', self.value(self.gsm, '120'), self.value(self.gsm, '100')),
                                   ('length', 310, 300)):
            form[fname] = other
            self.assertFalse(form.use_existing, fname)
            self.assertTrue(form.unit_price, "estimated")
            form[fname] = same
            self.assertTrue(form.use_existing, fname)
            self.assertFalse(self._shown(form, 'unit_price'))

    def test_existing_send_proposal(self):
        """The proposal emailed straight from the sales price; then the customer's offer and the
        quotation, as after an estimation"""
        carton = self._carton()
        self._price(carton, 0.323, listed=1.0)
        lead = self._lead()
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=2000, record=lead)
        self.assertTrue(form.use_existing)
        wizard = form.save()
        action = wizard.action_send_to_customer()
        proposal = lead.carton_estimation_ids
        self.assertEqual(len(proposal), 1)
        self.assertEqual((proposal.sales_price, proposal.variant_id), (0.323, carton))
        self.assertEqual(lead.expected_revenue, 646.0)
        composer = self.env['mail.compose.message'].with_context(action['context']).browse(action['res_id'])
        self.assertEqual(composer.partner_ids, lead.partner_id)
        body = str(composer.body)
        self.assertIn('0.323', body)
        self.assertIn('646.00', body)
        self.assertIn('2,000', body)
        self.assertIn('0.190 kg', body)
        self.assertNotIn('%.2f' % wizard.unit_price, body, "not the estimated price")
        self.assertNotIn('Cost', body)
        self.assertEqual(composer.attachment_ids.mimetype, 'image/png')
        composer._action_send_mail()
        self.assertIn('0.323', str(lead.message_ids[:1].body))
        self.assertIn('Proposal emailed to', str(proposal.message_ids[:1].body))
        # the saved form: the sales price, not an estimate
        view = Form(proposal)
        self.assertTrue(self._shown(view, 'sales_price'))
        self.assertFalse(self._shown(view, 'liner_price'))
        # the quotation at the price sent, also when the pricelist changed since
        self.pricelist.item_ids.fixed_price = 0.5
        carton.lst_price = 0.4
        order = self.env['sale.order'].browse(proposal.action_create_quotation()['res_id'])
        self.assertEqual((order.order_line.product_id, order.order_line.price_unit), (carton, 0.323))
        self.assertEqual(carton.lst_price, 0.4)

    def _bom(self, carton):
        """A BoM of 50 cartons (not the formula's quantities), with an operation and its scrap"""
        company = self.env.company
        workcenter = self.env['mrp.workcenter'].create({'name': 'Corrugator', 'costs_hour': 600})
        reel = lambda *names: self.reel.product_variant_ids.filtered(lambda p: set(names) <= set(
            p.product_template_attribute_value_ids.mapped('name')))
        return self.env['mrp.bom'].create({
            'product_tmpl_id': carton.product_tmpl_id.id, 'product_id': carton.id, 'product_qty': 50,
            'operation_ids': [Command.create({'name': 'Corrugating', 'workcenter_id': workcenter.id,
                                              'time_cycle_manual': 5})],
            'bom_line_ids': [Command.create({'product_id': product.id, 'product_qty': qty}) for product, qty in (
                (reel('Liner', '150', '42"'), 10), (reel('Fluting', '100', '42"'), 5),
                (company.carton_starch_product_id, 1))],
            'byproduct_ids': [Command.create({'product_id': company.carton_scrap_product_id.id, 'product_qty': 2,
                                              'cost_share': 4})]})

    def test_existing_proposal_cost(self):
        """The proposal has the cost of the carton's BoM: material, conversion, scrap and breakdown"""
        carton = self._carton()
        self._price(carton, 50.0)
        self._bom(carton)
        lead = self._lead()
        self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead).save().action_send_to_customer()
        proposal = lead.carton_estimation_ids
        material = (10 * 92 + 5 * 70 + 1 * 75) / 50
        conversion = 600 * 5 / 60 / 50
        scrap = (material + conversion) * 0.04
        self.assertAlmostEqual(proposal.material_cost, material, places=2)
        self.assertAlmostEqual(proposal.conversion_cost, conversion, places=2)
        self.assertAlmostEqual(proposal.scrap_credit, scrap, places=2)
        cost = material + conversion - scrap
        self.assertAlmostEqual(proposal.unit_cost, cost, places=2)
        self.assertAlmostEqual(proposal.margin_percent, 100 * (50 - cost) / cost, places=1)
        self.assertIn('Liner paper', proposal.breakdown)
        self.assertIn('20.00', proposal.breakdown, "liner per 100 cartons")
        self.assertIn('42', proposal.breakdown, "the reel of its BoM")
        view = Form(proposal)
        for fname in ('material_cost', 'scrap_credit', 'conversion_cost', 'breakdown'):
            self.assertTrue(self._shown(view, fname), fname)
        # the cost Odoo computes from the BoM
        carton.button_bom_cost()
        self.assertAlmostEqual(carton.standard_price, proposal.unit_cost, places=2)

    def test_existing_cost_from_bom(self):
        """The cost shown with the sales price is the BoM's now, not the product's old one; the quotation
        or the proposal puts it on the product, as Compute Price from BoM; the sales price stays"""
        carton = self._carton()
        self._price(carton, 50.0, listed=48.0)
        bom = self._bom(carton)
        cost = lambda: carton._compute_bom_price(bom)
        carton.standard_price = 5.0
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=self._lead())
        self.assertAlmostEqual(form.existing_cost, cost(), places=2)
        self.assertAlmostEqual(form.existing_margin, 100 * (50 - cost()) / 50, places=1)
        self.assertFalse(form.existing_below_cost)
        self.assertTrue(self._shown(form, 'existing_cost'))
        self.assertEqual(carton.standard_price, 5.0, "looking changes nothing")
        form.save().action_create_quotation()
        self.assertAlmostEqual(carton.standard_price, cost(), places=2)
        # the paper gets dearer: the next proposal has the new cost
        reels = self.reel.product_variant_ids.filtered(
            lambda p: 'Liner' in p.product_template_attribute_value_ids.mapped('name'))
        reels.standard_price = 920.0
        lead = self._lead()
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead)
        self.assertGreater(form.existing_cost, 150)
        self.assertTrue(form.existing_below_cost, "told: the price is below the cost")
        form.save().action_send_to_customer()
        self.assertAlmostEqual(carton.standard_price, cost(), places=2)
        self.assertAlmostEqual(lead.carton_estimation_ids.unit_cost, cost(), places=2)
        self.assertEqual(carton.lst_price, 50.0)
        self.assertEqual(self.pricelist._get_product_price(carton, 1.0), 48.0)

    def test_existing_proposal_cost_without_bom(self):
        """No BoM yet: the formula's cost, not zero"""
        self._price(self._carton(), 50.0)
        lead = self._lead()
        wizard = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead).save()
        wizard.action_send_to_customer()
        proposal = lead.carton_estimation_ids
        self.assertTrue(proposal.scrap_credit)
        self.assertAlmostEqual(proposal.material_cost, wizard.material_cost, places=2)
        self.assertAlmostEqual(proposal.unit_cost, wizard.unit_cost, places=2)

    def test_existing_proposal_cost_filled(self):
        """The update fills the cost of the proposals saved without it; the price stays"""
        carton = self._carton()
        self._price(carton, 50.0)
        self._bom(carton)
        lead = self._lead()
        self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead).save().action_send_to_customer()
        proposal = lead.carton_estimation_ids
        costs = ('material_cost', 'conversion_cost', 'scrap_credit', 'unit_cost', 'margin_percent')
        expected = [proposal[fname] for fname in costs]
        breakdown = str(proposal.breakdown)
        proposal.write({**dict.fromkeys(costs, 0.0), 'breakdown': False})
        self.pricelist.item_ids.fixed_price = 70.0
        proposal._fill_existing_cost()
        self.assertEqual([proposal[fname] for fname in costs], expected)
        self.assertEqual(str(proposal.breakdown), breakdown)
        self.assertEqual((proposal.sales_price, proposal.unit_price, proposal.amount), (50.0, 50.0, 50000.0))

    def test_existing_proposal_offer(self):
        """The customer's offer on a proposal, and the quotation at it: the sales price stays"""
        carton = self._carton()
        self._price(carton, 20.0)
        lead = self._lead()
        self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead).save().action_send_to_customer()
        proposal = lead.carton_estimation_ids
        self.assertEqual(self._offer(proposal, 18.0).our_price, 20.0)
        self.assertTrue(proposal.offer_markup, "on the carton's cost")
        action = proposal.action_create_quotation()
        choice = self.env['carton.estimation.quote.wizard'].with_context(action['context']).create({})
        order = self.env['sale.order'].browse(choice.action_create()['res_id'])
        self.assertEqual((order.order_line.product_id, order.order_line.price_unit), (carton, 18.0))
        self.assertEqual(carton.lst_price, 20.0)
        self.assertEqual(self.pricelist._get_product_price(carton, 1.0), 20.0)

    def test_existing_proposal_then_estimated(self):
        """Estimate it anyway after a proposal from the same popup: an estimation again"""
        self._price(self._carton(), 20.0)
        lead = self._lead()
        wizard = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead).save()
        wizard.action_send_to_customer()
        wizard.estimate_anyway = True
        wizard.action_save()
        estimation = lead.carton_estimation_ids
        self.assertEqual(len(estimation), 1)
        self.assertFalse(estimation.sales_price)
        self.assertAlmostEqual(estimation.unit_price, wizard.unit_price, places=2)
        self.assertTrue(estimation.breakdown)

    def test_existing_no_pricelist_price(self):
        """No price on the pricelist: the product's Sales Price as well"""
        self._carton().lst_price = 22.0
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=self._lead())
        self.assertTrue(form.use_existing)
        self.assertEqual(form.existing_price, 22.0)

    def test_existing_without_price(self):
        """An existing carton without a price: estimated, and told so"""
        self._carton().lst_price = 0.0
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=self._lead())
        self.assertEqual(form.variant_id, self._carton())
        self.assertFalse(form.has_existing_price)
        self.assertFalse(form.use_existing)
        self.assertTrue(form.unit_price)
        # a price on the pricelist only: that one
        self._price(self._carton(), 0.0, listed=20.0)
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=self._lead())
        self.assertTrue(form.use_existing)
        self.assertEqual((form.existing_basis, form.existing_price), ('pricelist', 20.0))
        form.existing_basis = 'sales_price'
        self.assertTrue(form.use_existing)
        with self.assertRaises(UserError):
            form.save().action_send_to_customer()

    def test_existing_estimate_anyway(self):
        """An existing carton can still be estimated (new paper prices); its sales price stays"""
        carton = self._carton()
        self._price(carton, 20.0)
        lead = self._lead()
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead)
        form.estimate_anyway = True
        self.assertFalse(form.use_existing)
        self.assertTrue(self._shown(form, 'unit_price'))
        wizard = form.save()
        order = self.env['sale.order'].browse(wizard.action_create_quotation()['res_id'])
        self.assertAlmostEqual(order.order_line.price_unit, wizard.unit_price, places=2)
        self.assertNotEqual(wizard.unit_price, 20.0)
        self.assertEqual(len(lead.carton_estimation_ids), 1)
        self.assertEqual(carton.lst_price, 20.0)
        self.assertEqual(self.pricelist._get_product_price(carton, 1.0), 20.0)

    def test_existing_own_sales_price(self):
        """Preselected: the carton's own Sales Price, whatever the customer's pricelist gives; the
        quotation and the proposal are at it, with no pricelist discount off it, also after a change"""
        carton = self._carton()
        self._price(carton, 22.0, listed=20.0)
        special = self._special_pricelist()
        customer = self.env['res.partner'].create({'name': 'Key Account', 'property_product_pricelist': special.id})
        for send in (False, True):
            lead = self._lead(partner_id=customer.id)
            form = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=1000, record=lead)
            self.assertEqual(form.existing_basis, 'sales_price')
            self.assertEqual((form.existing_sales_price, form.existing_price, form.existing_amount), (22.0, 22.0, 22000.0))
            order = self._quoted(form, lead, send)
            self.assertEqual(order.pricelist_id, special)
            line = order.order_line
            self.assertEqual((line.price_unit, line.discount, order.amount_untaxed), (22.0, 0.0, 22000.0))
            # the quantity changed on the quotation: the price stays
            with Form(order) as order_form, order_form.order_line.edit(0) as line_form:
                line_form.product_uom_qty = 3000
            self.assertEqual((line.price_unit, line.discount, order.amount_untaxed), (22.0, 0.0, 66000.0))
        # with the discounts shown on the lines: not taken off twice
        self.env.ref('base.group_user').implied_ids = [Command.link(self.env.ref('sale.group_discount_per_so_line').id)]
        for send in (False, True):
            lead = self._lead(partner_id=customer.id)
            form = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=1000, record=lead)
            self.assertEqual(self._quoted(form, lead, send).amount_untaxed, 22000.0)

    def _special_pricelist(self):
        """10 % off the carton pricelist"""
        self.env.ref('base.group_user').implied_ids = [Command.link(self.env.ref('product.group_product_pricelist').id)]
        return self.env['product.pricelist'].create({
            'name': 'Special', 'currency_id': self.pricelist.currency_id.id, 'item_ids': [Command.create({
                'applied_on': '3_global', 'base': 'pricelist', 'base_pricelist_id': self.pricelist.id,
                'compute_price': 'discount', 'price_discount': 10})]})

    def _quoted(self, form, lead, send):
        """The quotation of an Estimation: straight, or after the proposal is sent"""
        action = form.save().action_send_to_customer() if send else form.save().action_create_quotation()
        if send:
            self.assertIn('%.2f' % form.existing_price,
                          str(self.env['mail.compose.message'].browse(action['res_id']).body))
            self.assertEqual(lead.carton_estimation_ids.sales_price, form.existing_price)
            action = lead.carton_estimation_ids.action_create_quotation()
        return self.env['sale.order'].browse(action['res_id'])

    def test_existing_from_pricelist(self):
        """The price of the pricelist chosen: the customer's by default, its discount and the quantity's
        price included"""
        carton = self._carton()
        self._price(carton, 22.0, listed=20.0)
        self.pricelist.item_ids = [Command.create({
            'applied_on': '0_product_variant', 'product_tmpl_id': self.carton.id, 'product_id': carton.id,
            'compute_price': 'fixed', 'fixed_price': 18.0, 'min_quantity': 5000})]
        special = self._special_pricelist()
        for send in (False, True):
            lead = self._lead()
            form = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=1000, record=lead)
            self.assertFalse(self._shown(form, 'existing_pricelist_id'))
            form.existing_basis = 'pricelist'
            self.assertTrue(self._shown(form, 'existing_pricelist_id'))
            self.assertEqual((form.existing_pricelist_id, form.existing_price), (self.pricelist, 20.0))
            form.existing_pricelist_id = special
            self.assertEqual(form.existing_price, 18.0)
            self.assertAlmostEqual(form.existing_margin, 100 * (18 - form.existing_cost) / 18, places=1)
            form.quantity = 5000
            self.assertEqual((form.existing_price, form.existing_amount), (16.2, 81000.0))
            order = self._quoted(form, lead, send)
            self.assertEqual((order.pricelist_id, order.order_line.price_unit), (self.pricelist, 16.2))
            self.assertEqual(order.amount_untaxed, 81000.0)
        self.assertEqual(carton.lst_price, 22.0)

    def test_existing_from_margin(self):
        """A margin on the cost, for this offer: price = cost / (1 - margin); the customer sees the price
        only, the product's Sales Price stays"""
        carton = self._carton()
        self._price(carton, 50.0, listed=48.0)
        cost = carton._compute_bom_price(self._bom(carton))
        lead = self._lead()
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', record=lead)
        margin = 100 * (50 - cost) / 50
        self.assertAlmostEqual(form.existing_margin, margin, places=1)
        for fname in ('existing_cost', 'existing_margin', 'existing_price', 'existing_sales_price', 'existing_basis'):
            self.assertTrue(self._shown(form, fname), fname)
        self.assertTrue(form._get_modifier('existing_margin', 'readonly'))
        form.existing_basis = 'margin'
        self.assertFalse(form._get_modifier('existing_margin', 'readonly'))
        self.assertAlmostEqual(form.existing_margin, margin, places=1, msg="starts from the Sales Price's")
        self.assertAlmostEqual(form.existing_price, 50.0, places=1)
        form.existing_margin = 30.0
        price = form.existing_price
        self.assertAlmostEqual(price, cost / 0.7, delta=0.011)
        self.assertEqual(form.existing_margin, 30.0)
        form.quantity = 2000
        self.assertEqual((form.existing_margin, form.existing_price), (30.0, price), "the change stays")
        self.assertAlmostEqual(form.existing_amount, price * 2000, places=2)
        # below the cost: told; 100 % is refused
        form.existing_margin = -10.0
        self.assertTrue(form.existing_below_cost)
        with self.assertRaises(ValidationError):
            form.existing_margin = 100.0
        form.existing_margin = 30.0
        wizard = form.save()
        action = wizard.action_send_to_customer()
        proposal = lead.carton_estimation_ids
        self.assertEqual((proposal.sales_price, proposal.unit_price), (price, price))
        self.assertAlmostEqual(proposal.price_margin, 30.0, places=1)
        body = str(self.env['mail.compose.message'].browse(action['res_id']).body)
        self.assertIn('%.2f' % price, body)
        for hidden in ('arkup', 'argin', 'Cost', '30.0', '%.2f' % proposal.unit_cost):
            self.assertNotIn(hidden, body.replace('margin', '') if hidden == 'argin' else body)
        # the popup again after the email: the same offer
        self.assertEqual((wizard.existing_basis, wizard.existing_margin, wizard.existing_price), ('margin', 30.0, price))
        order = self.env['sale.order'].browse(proposal.action_create_quotation()['res_id'])
        self.assertEqual(order.order_line.price_unit, price)
        # straight to a quotation, from a lead and on a quotation
        for on_order in (False, True):
            lead = self._lead()
            form = self._wizard((300, 200, 200), '3 Ply', '150', '100', **({} if on_order else {'record': lead}))
            form.existing_basis = 'margin'
            form.existing_margin = 30.0
            if on_order:
                form.save().action_insert_order_line()
                order = self.order
            else:
                order = self._quoted(form, lead, False)
                self.assertAlmostEqual(lead.expected_revenue, price * 1000, places=2)
            self.assertEqual(order.order_line.price_unit, price)
        self.assertEqual(carton.lst_price, 50.0)
        self.assertEqual(self.pricelist._get_product_price(carton, 1.0), 48.0)

    def test_new_carton_margin(self):
        """A new carton: the margin next to the markup"""
        form = self._wizard((600, 500, 400), '3 Ply', '150', '100', record=self._lead())
        self.assertTrue(self._shown(form, 'price_margin'))
        form.margin_percent = 25.0
        self.assertEqual(form.price_margin, 20.0)

    def test_existing_foreign_currency(self):
        """Sold in another currency: the Sales Price in it at the rate, the markup on the company's cost,
        the lead's revenue in the company's"""
        company = self.env.company
        foreign = self.env['res.currency'].create({'name': 'XFC', 'symbol': 'X', 'rounding': 0.01})
        self.env['res.currency.rate'].search([('currency_id', '=', company.currency_id.id)]).unlink()
        self.env['res.currency.rate'].create({'currency_id': foreign.id, 'company_id': company.id,
                                              'name': '2026-01-01', 'rate': 0.01})
        self.pricelist.currency_id = foreign
        carton = self._carton()
        self._price(carton, 26.0, listed=0.25)
        lead = self._lead()
        form = self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=2000, record=lead)
        self.assertEqual(form.existing_currency_id, foreign)
        self.assertEqual((form.existing_sales_price, form.existing_price, form.existing_amount), (26.0, 0.26, 520.0))
        self.assertTrue(self._shown(form, 'existing_price_company'))
        self.assertAlmostEqual(form.existing_price_company, 26.0)
        self.assertAlmostEqual(form.existing_margin, 100 * (26 - form.existing_cost) / 26, places=1)
        form.existing_basis = 'pricelist'
        self.assertEqual(form.existing_price, 0.25)
        local = self.env['product.pricelist'].create({
            'name': 'Local', 'currency_id': company.currency_id.id, 'item_ids': [Command.create({
                'applied_on': '0_product_variant', 'product_tmpl_id': self.carton.id, 'product_id': carton.id,
                'compute_price': 'fixed', 'fixed_price': 28.0})]})
        form.existing_pricelist_id = local
        self.assertEqual(form.existing_price, 0.28, "a pricelist in the company's currency")
        self.assertAlmostEqual(form.existing_price_company, 28.0)
        order = self.env['sale.order'].browse(form.save().action_create_quotation()['res_id'])
        self.assertEqual((order.currency_id, order.order_line.price_unit), (foreign, 0.28))
        self.assertAlmostEqual(lead.expected_revenue, 56000.0)
        self.assertEqual(carton.lst_price, 26.0)

    def test_existing_on_quotation(self):
        """The quotation's Estimation too: the existing carton at its price, its BoM made when missing"""
        carton = self._carton()
        self._price(carton, 20.0)
        self._wizard((300, 200, 200), '3 Ply', '150', '100', quantity=500).save().action_insert_order_line()
        self.assertEqual(self.order.order_line.product_id, carton)
        self.assertEqual((self.order.order_line.product_uom_qty, self.order.order_line.price_unit), (500, 20.0))
        self.assertFalse(self.order.carton_estimation_ids)
        self.assertTrue(self.env['mrp.bom']._bom_find(carton)[carton])
        self.assertEqual(carton.lst_price, 20.0)

    def test_existing_too_wide(self):
        """An existing carton no reel takes any more: still sold at its price, no warning"""
        size = self.env['product.attribute.value'].create({'attribute_id': self.size.id, 'name': '800 x 900 x 800'})
        self.carton.attribute_line_ids.filtered(lambda l: l.attribute_id == self.size).value_ids = [Command.link(size.id)]
        carton = self.carton.product_variant_ids.filtered(lambda p: {'800 x 900 x 800', '3 Ply'} <= set(
            p.product_template_attribute_value_ids.mapped('name')))
        self._price(carton, 90.0)
        form = self._wizard((800, 900, 800), '3 Ply', '150', '100')
        self.assertTrue(form.use_existing)
        self.assertFalse(self._shown(form, 'error'))
        form.save().action_insert_order_line()
        self.assertEqual(self.order.order_line.price_unit, 90.0)

    def test_existing_as_salesperson(self):
        """A salesperson sees the price and makes the quotation"""
        user = self.env['res.users'].create({
            'name': 'Seller', 'login': 'existing_seller',
            'group_ids': [Command.set([self.env.ref('base.group_user').id,
                                       self.env.ref('sales_team.group_sale_salesman').id])]})
        self._price(self._carton(), 20.0)
        lead = self._lead(user_id=user.id).with_user(user)
        form = Form(self.env['carton.estimation.wizard'].with_user(user).with_context(
            lead.action_open_carton_estimation()['context']))
        form.length, form.width, form.height = 300, 200, 200
        form.ply_value_id = self.value(self.ply, '3 Ply')
        form.liner_gsm_value_id = self.value(self.gsm, '150')
        form.fluting_gsm_value_id = self.value(self.gsm, '100')
        self.assertEqual(form.existing_price, 20.0)
        self._bom(self._carton())
        wizard = form.save()
        order = self.env['sale.order'].browse(wizard.action_create_quotation()['res_id'])
        self.assertEqual(order.order_line.price_unit, 20.0)
        self.assertTrue(self._carton().standard_price, "its cost updated too")
        wizard.order_id = False
        self.assertTrue(wizard.action_send_to_customer()['res_id'])
        self.assertEqual(lead.carton_estimation_ids.sales_price, 20.0)
