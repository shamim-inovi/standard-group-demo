"""The LC data and files of the sales orders, moved to the Export LC records.

Until 20.0.1.18.0 the LC (number, date, value), its copy, the UD, the UP, the status and the buyer's
answer were stored on each sales order. They are now on sale.export.lc, once per LC:

- the orders of one LC: those of the same Master PI, or of the same buyer with the same LC number;
- a value: the oldest order's; another order's different value is written in the LC's chatter, with
  an activity to check it. The status: the one furthest behind (nothing shown as sent that was not);
- the files: each different one, once.

Nothing is deleted: the old columns and the files of the orders stay in the database as they were.
At the end every old value and file is looked up on the new records; one missing stops the update
(an exception: the database is left as it was before this module's update).
"""
import hashlib
import logging
from collections import defaultdict
from decimal import Decimal

from lxml import html
from markupsafe import Markup

from odoo import SUPERUSER_ID, api, fields

_logger = logging.getLogger(__name__)

# order column -> LC field
LC_VALUES = {
    'btb_lc_number': 'lc_number', 'btb_lc_date': 'lc_date', 'btb_lc_amount': 'amount',
    'ud_number': 'ud_number', 'ud_date': 'ud_date', 'up_number': 'up_number', 'up_date': 'up_date',
}
# asked on the PI, and taken by the LC recorded
LC_TERMS = {
    'lc_opening_bank_id': 'opening_bank_id', 'lc_advising_bank_id': 'advising_bank_id',
    'lc_expiry_date': 'expiry_date', 'lc_tolerance': 'tolerance',
}
STAGE_VALUES = {
    'export_sent_date': 'export_sent_date', 'amendment_reason': 'amendment_reason',
    'acceptance_date': 'acceptance_date', 'maturity_date': 'maturity_date',
}
FILES = {'btb_lc_file': 'lc_file', 'ud_file': 'ud_file', 'up_file': 'up_file'}
LABELS = {
    'btb_lc_number': "LC number", 'btb_lc_date': "LC date", 'btb_lc_amount': "LC value",
    'ud_number': "UD no", 'ud_date': "UD date", 'up_number': "UP no", 'up_date': "UP date",
    'lc_opening_bank_id': "Opening bank", 'lc_advising_bank_id': "Advising bank",
    'lc_expiry_date': "Expiry date", 'lc_tolerance': "Tolerance",
    'export_sent_date': "Documents sent on", 'amendment_reason': "Amendment asked",
    'acceptance_date': "Acceptance date", 'maturity_date': "Maturity date", 'export_status': "Status",
    'btb_lc_file': "LC Copy", 'ud_file': "UD Copy", 'up_file': "UP Copy",
}
STAGE_RANK = {None: 0, 'amendment': 1, 'sent': 2, 'accepted': 3}


def migrate(cr, version):
    cr.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'sale_order'")
    columns = {name for name, in cr.fetchall()}
    if 'btb_lc_number' not in columns or 'export_stage' not in columns:
        return  # nothing stored on the orders by this module before
    env = api.Environment(cr, SUPERUSER_ID, {
        # no email, no follower and no tracking message for a data move
        'mail_activity_quick_update': True, 'mail_create_nosubscribe': True, 'mail_create_nolog': True,
        'tracking_disable': True, 'mail_auto_subscribe_no_notify': True, 'deemed_no_file_copy': True,
        'export_lc_joining': True,
    })
    ExportLcMove(env, columns).run()


class ExportLcMove:

    def __init__(self, env, columns):
        self.env = env
        self.names = [name for name in (*LC_VALUES, *LC_TERMS, *STAGE_VALUES, 'export_stage', 'export_status',
                                        'export_documents_id', *(f.replace('_file', '_filename') for f in FILES))
                      if name in columns]
        self.unreadable = set()  # (order id, column) of the files the file store has lost

    def run(self):
        self._read()
        groups = self._groups()
        moved = {self._move(orders): orders for orders in groups}
        self.env.flush_all()
        self._check(moved)
        files = sum(len(files) for files in self.files.values())
        _logger.info("Export LC: %s record(s) for %s sales order(s), %s file(s) of the orders all found on them",
                     len(moved), sum(len(orders) for orders in groups), files)

    # ---- what the orders hold --------------------------------------------------------------

    def _read(self):
        cr = self.env.cr
        cr.execute("SELECT id, %s FROM sale_order" % ', '.join('"%s"' % name for name in self.names))

        def clean(value):
            if isinstance(value, Decimal):
                value = float(value)
            return (value.strip() if isinstance(value, str) else value) or None

        self.old = {row['id']: {name: clean(value) for name, value in row.items()} for row in cr.dictfetchall()}
        cr.execute("""SELECT id, res_id, res_field, checksum FROM ir_attachment
                       WHERE res_model = 'sale.order' AND res_field IN %s ORDER BY id""", [tuple(FILES)])
        self.files = {}  # order id -> {field: (attachment id, checksum)}
        for attachment_id, order_id, field, checksum in cr.fetchall():
            if order_id in self.old:
                self.files.setdefault(order_id, {})[field] = (attachment_id, checksum)

    def _has_data(self, order_id):
        return order_id in self.files or any(self.old[order_id].get(name) for name in (
            'btb_lc_number', 'btb_lc_date', 'btb_lc_amount', 'up_number', 'up_date', 'export_stage',
            'export_documents_id', 'acceptance_date'))

    def _groups(self):
        """The orders of each LC, the oldest first: linked by their Master PI, or by their buyer and
        LC number"""
        Order = self.env['sale.order'].with_context(active_test=False)
        orders = Order.browse(self.old).filtered(lambda o: self._has_data(o.id) or o.export_lc_id or o._needs_export_lc())
        orders |= orders.master_pi_id.order_ids.filtered(lambda o: o.state != 'cancel')
        number_key = self.env['sale.export.lc']._number_key
        parent = {order.id: order.id for order in orders}

        def root(order_id):
            while parent[order_id] != order_id:
                order_id = parent[order_id]
            return order_id

        first_of = {}
        for order in orders:
            links = [('master', order.master_pi_id.id), ('lc', order.export_lc_id.id)]
            if number := number_key(self.old[order.id].get('btb_lc_number')):
                links.append((number, (order.company_id.id, order.partner_id.commercial_partner_id.id)))
            for link in links:
                if link[1]:
                    parent[root(order.id)] = root(first_of.setdefault(link, order.id))
        groups = defaultdict(list)
        for order in orders:
            groups[root(order.id)].append(order.id)
        return [Order.browse(ids).sorted(lambda o: (o.state == 'cancel', o.date_order, o.id)) for ids in groups.values()]

    # ---- one LC ----------------------------------------------------------------------------

    def _same(self, name, first, other):
        if name == 'btb_lc_number':
            key = self.env['sale.export.lc']._number_key
            return key(first) == key(other)
        if isinstance(first, (int, float)) and isinstance(other, (int, float)):
            return abs(first - other) < 0.00001
        return first == other

    def _take(self, orders, names, vals, conflicts):
        """The first order's value of each field; the others' different ones to the note"""
        for name, lc_field in names.items():
            holders = [o for o in orders if self.old[o.id].get(name)]
            if not holders:
                continue
            value = self.old[holders[0].id][name]
            vals[lc_field] = value
            for other in holders[1:]:
                if not self._same(name, value, self.old[other.id][name]):
                    conflicts.append((name, holders[0], other))

    def _stage(self, orders):
        """The stage furthest behind among the deemed exports (a paid order holds nothing back), the
        orders at that stage and those further on"""
        ranks = {}
        for order in orders.filtered(lambda o: o.state != 'cancel' and o.sale_type == 'deemed_export'):
            old = self.old[order.id]
            ranks[order] = 4 if old.get('export_status') == 'paid' else STAGE_RANK[old.get('export_stage')]
        if not ranks:
            return None, orders.browse(), orders.browse()
        lowest = min(ranks.values())
        if lowest == 4:
            stages = [self.old[o.id].get('export_stage') for o in ranks]
            return max(stages, key=STAGE_RANK.get), orders.browse([o.id for o in ranks]), orders.browse()
        stage = next(key for key, rank in STAGE_RANK.items() if rank == lowest)
        return (stage, orders.browse([o.id for o, rank in ranks.items() if rank == lowest]),
                orders.browse([o.id for o, rank in ranks.items() if lowest < rank < 4]))

    def _move(self, orders):
        ExportLc = self.env['sale.export.lc']
        vals, conflicts = {}, []
        self._take(orders, LC_VALUES, vals, conflicts)
        recorded = orders.filtered(lambda o: self.old[o.id].get('btb_lc_number') or 'btb_lc_file' in self.files.get(o.id, {}))
        if recorded:
            self._take(recorded, LC_TERMS, vals, conflicts)
            term = recorded[0].payment_term_id
            if term.lc_type:
                vals.update({'lc_type': term.lc_type, 'tenor_days': term.lc_tenor_days,
                             'tenor_basis': term.lc_tenor_basis or 'acceptance'})
        stage, holders, further = self._stage(orders)
        vals['export_stage'] = stage
        self._take(holders, STAGE_VALUES, vals, conflicts)
        if further:
            conflicts += [('export_status', holders[0], order) for order in further]
            if stage != 'accepted':
                vals.pop('acceptance_date', None)
                vals.pop('maturity_date', None)
        # the files: the first order's in the LC's field, each different one beside it
        extra, seen, unreadable = [], set(), []
        for name, lc_field in FILES.items():
            for order in orders:
                if name not in self.files.get(order.id, {}):
                    continue
                attachment_id, checksum = self.files[order.id][name]
                attachment = self.env['ir.attachment'].browse(attachment_id)
                content = self._content(attachment, checksum)
                filename = self.old[order.id].get(name.replace('_file', '_filename'))
                if content is None:
                    unreadable.append((name, order))
                elif lc_field not in vals:
                    vals[lc_field] = attachment.raw
                    vals[lc_field.replace('_file', '_filename')] = filename or False
                    seen.add(checksum)
                elif checksum not in seen:
                    extra.append(('%s %s - %s' % (LABELS[name], order.name, filename or attachment.name), content))
                    seen.add(checksum)
                    conflicts.append((name, orders.filtered(lambda o, n=name: n in self.files.get(o.id, {}))[0], order))
        first = orders[0]
        existing = orders.export_lc_id.sorted('id')
        if existing:  # opened by 20.0.1.16.0 or later, before this move
            lc = existing[0]
            orders.export_lc_id = lc
            (existing - lc)._merge_into(lc)
            lc.write({name: value for name, value in vals.items() if value and not lc[name]})
        else:
            lc = ExportLc.create({**{k: v for k, v in vals.items() if v},
                                  'user_id': first.user_id.id, 'order_ids': [fields.Command.set(orders.ids)]})
        if not lc.partner_id:
            raise ValueError("Export LC: no buyer for %s" % orders.mapped('name'))
        extra += self._other_documents(orders, seen)
        extra += self._sent_documents(lc, orders, holders, seen)
        self._move_activities(lc, orders)
        self._write_note(lc, orders, conflicts, extra, unreadable)
        return lc

    def _content(self, attachment, checksum):
        """The file's bytes, or None when the file store has lost it"""
        try:
            content = bytes(attachment.raw)
        except Exception:  # noqa: BLE001 whatever the file store says of a missing file
            return None
        return content if content and hashlib.sha1(content).hexdigest() == checksum else None  # noqa: S324

    def _other_documents(self, orders, seen):
        """The LC's amendments uploaded with its copy (Record Back-to-Back LC): the other files of
        the messages that carry the LC copy"""
        copies = {files['btb_lc_file'][1] for order in orders if 'btb_lc_file' in (files := self.files.get(order.id, {}))}
        own = {a.checksum for a in self.env['ir.attachment'].search([
            ('res_model', '=', 'sale.order'), ('res_id', 'in', orders.ids), ('res_field', '=', 'customer_po_file')])}
        found = []
        messages = self.env['mail.message'].search([
            '|', '&', ('model', '=', 'sale.order'), ('res_id', 'in', orders.ids),
            '&', ('model', '=', 'sale.master.pi'), ('res_id', 'in', orders.master_pi_id.ids),
        ], order='id')
        for message in messages.filtered(lambda m: copies & set(m.attachment_ids.mapped('checksum'))):
            for attachment in message.attachment_ids.sorted('id'):
                if attachment.checksum not in seen | own and (content := self._content(attachment, attachment.checksum)):
                    found.append((attachment.name, content))
                    seen.add(attachment.checksum)
        return found

    def _sent_documents(self, lc, orders, holders, seen):
        """The PDF sent to the buyer: the LC's document set, or beside it for another order's"""
        found = []
        for order in holders | orders:
            attachment = self.env['ir.attachment'].browse(self.old[order.id].get('export_documents_id')).exists()
            if not attachment or attachment.checksum in seen:
                continue
            content = self._content(attachment, attachment.checksum)
            if not content:
                continue
            seen.add(attachment.checksum)
            if order in holders and lc.export_stage and not lc.export_documents_id:
                lc.export_documents_id = self.env['ir.attachment'].create({
                    'name': attachment.name, 'raw': content, 'mimetype': attachment.mimetype,
                    'res_model': lc._name, 'res_id': lc.id})
            else:
                found.append((attachment.name, content))
        return found

    def _move_activities(self, lc, orders):
        """The orders' activities asking for the LC, the UD and the UP: one on the LC, with the
        earliest deadline"""
        old = orders.activity_ids.filtered(lambda a: a.deemed_doc_key in ('btb_lc', 'ud', 'up'))
        for activity in lc.activity_ids:
            if same := old.filtered(lambda a, key=activity.deemed_doc_key: a.deemed_doc_key == key):
                first = same.sorted('date_deadline')[0]
                activity.write({'date_deadline': first.date_deadline, 'user_id': first.user_id.id})
        old.unlink()

    def _text(self, name, value):
        if name in ('lc_opening_bank_id', 'lc_advising_bank_id'):
            return self.env['res.partner.bank'].browse(value).exists().display_name or str(value)
        if name in ('export_stage', 'export_status'):
            return dict(self.env['sale.export.lc']._fields['export_status'].selection).get(value, value)
        if isinstance(value, float):
            return '%.2f' % value
        return str(value)

    def _write_note(self, lc, orders, conflicts, extra, unreadable):
        """What each order held, kept in the LC's chatter; the files beside the LC's own"""
        items = []
        for order in orders:
            old = self.old[order.id]
            texts = ['%s: %s' % (LABELS[name], self._text(name, old[name]))
                     for name in self.names if name in LABELS and old.get(name)]
            texts += [LABELS[name] for name in FILES if name in self.files.get(order.id, {})]
            items.append(Markup('<li><strong>%s</strong>: %s</li>') % (order.name, '; '.join(texts) or 'no LC data'))
        body = Markup('<p>Moved from the sales orders, which held:</p><ul>%s</ul>') % Markup('').join(items)
        differences = Markup('').join(
            Markup('<li>%s: %s of %s is used, %s has %s</li>') % (
                LABELS[name], self._text(name, self.old[kept.id].get(name) or 'not sent') if name not in FILES else 'the file', kept.name,
                other.name, self._text(name, self.old[other.id].get(name) or 'not sent') if name not in FILES else 'another one, attached here')
            for name, kept, other in conflicts)
        if differences:
            body += Markup('<p>Different values, to check:</p><ul>%s</ul>') % differences
        for name, order in unreadable:
            body += Markup('<p>%s of %s: its file was already missing from the file store.</p>') % (LABELS[name], order.name)
        lc.message_post(body=body, attachments=extra, message_type='comment', subtype_xmlid='mail.mt_note')
        for order in orders:
            order._message_log(body="The LC details and documents of this order are on its Export LC: %s." % lc.display_name)
        if differences or unreadable:
            lc.activity_schedule('mail.mail_activity_data_todo', summary="Check the LC: its orders held different values",
                                 note=body, user_id=(lc.user_id or self.env.ref('base.user_admin')).id)
        self.unreadable |= {(order.id, name) for name, order in unreadable}

    # ---- the check -------------------------------------------------------------------------

    def _check(self, moved):
        """Every file and value of the orders, looked up again in the database on their LC"""
        env, cr, problems = self.env, self.env.cr, []
        env.invalidate_all()

        def plain(text):
            return ' '.join(text.split())

        cr.execute("SELECT id FROM ir_attachment WHERE res_model = 'sale.order' AND res_field IN %s", [tuple(FILES)])
        remaining = {attachment_id for attachment_id, in cr.fetchall()}
        for lc, orders in moved.items():
            attachments = env['ir.attachment'].search([
                ('res_model', '=', lc._name), ('res_id', '=', lc.id), ('res_field', 'in', [False, *FILES.values()])])
            contents = {hashlib.sha1(bytes(a.raw)).hexdigest() for a in attachments}  # noqa: S324
            note = plain(' '.join(html.fromstring(str(m.body)).text_content() for m in lc.message_ids if m.body))
            for order in orders:
                if order.export_lc_id != lc:
                    problems.append("%s is not on its LC" % order.name)
                for name, (attachment_id, checksum) in self.files.get(order.id, {}).items():
                    if checksum not in contents and (order.id, name) not in self.unreadable:
                        problems.append("%s: %s is not on the LC" % (order.name, LABELS[name]))
                    if attachment_id not in remaining:
                        problems.append("%s: %s is not on the order any more" % (order.name, LABELS[name]))
                for name, lc_field in {**LC_VALUES, **STAGE_VALUES}.items():
                    value = self.old[order.id].get(name)
                    if not value:
                        continue
                    current = lc[lc_field]
                    if not self._same(name, current, value) and plain(self._text(name, value)) not in note:
                        problems.append("%s: %s %s is not on the LC" % (order.name, LABELS[name], value))
        missing = set(self.files) - {order.id for orders in moved.values() for order in orders}
        problems += ["Order %s has files and no LC" % order_id for order_id in missing]
        if problems:
            raise ValueError("Export LC data move stopped, nothing is changed:\n%s" % '\n'.join(problems))
