from odoo import api, models


class QualityCheck(models.Model):
    _inherit = 'quality.check'

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        """The checks' list is editable (several selected at once) for the measure only"""
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'list' and arch.get('multi_edit'):
            for node in arch.xpath('//field[not(@name="measure")]'):
                node.set('readonly', '1')
        return arch, view

    def _sg_measure_missing(self):
        """No measure entered: 0, where 0 is not a good value (a moisture; not a deviation)"""
        self.ensure_one()
        return self.test_type == 'measure' and not self.measure and not self._measure_passes()

    def _sg_measure_fails(self):
        self.ensure_one()
        return self.test_type == 'measure' and bool(self.measure) and not self._measure_passes()

    def _sg_bulk_pass_reason(self):
        """Why the check is neither passed nor failed with the others (Pass Selected), or False
        when it is: a measure only once entered, a picture only once taken, a worksheet or
        spreadsheet only on its own"""
        self.ensure_one()
        if self.quality_state != 'none':
            return self.env._("already %s", dict(self._fields['quality_state'].selection)[self.quality_state])
        if self._sg_measure_missing():
            return self.env._("no measured value yet")
        if self.test_type == 'picture' and not self.picture:
            return self.env._("no picture yet")
        if self.test_type not in ('passfail', 'instructions', 'measure', 'picture'):
            return self.env._("a %s: check it alone", self.test_type_id.name)
        return False

    def _sg_bulk_fail(self):
        """As Odoo's failure dialog confirmed as it opens: failed, the whole quantity of the reel
        sent to the control point's first failure location (WH/Rejected)"""
        for check in self:
            check.with_context(from_failure_form=True).do_fail()
            if check.measure_on != 'move_line' or check.qty_line:  # without a quantity, Odoo would pass it
                check._move_to_failure_location(check.point_id.failure_location_ids[:1].id, check.qty_line)

    def action_sg_pass_selected(self):
        """Pass Selected (and Actions > Pass) on the quality checks: the selected checks still to do in
        one go. A measure decides for itself: within the tolerance passed, outside failed. Says
        which ones failed or were left, and why"""
        def label(check):
            lot = check.lot_line_id.name or check.lot_name
            return ' '.join(filter(None, [check.name, check.title or check.point_id.title, lot]))

        passed = failed = self.browse()
        failures, skipped = [], []
        for check in self:
            if reason := check._sg_bulk_pass_reason():
                skipped.append('%s: %s' % (label(check), reason))
            elif check._sg_measure_fails():
                failed |= check
                failures.append(self.env._(
                    "%(check)s: %(measure)s outside %(min)s to %(max)s", check=label(check), measure=check.measure,
                    min=check.point_id.tolerance_min, max=check.point_id.tolerance_max))
            else:
                passed |= check
        passed.do_pass()
        failed._sg_bulk_fail()
        message = self.env._("%s checks passed.", len(passed))
        if failures:
            message += '\n' + self.env._("Failed:") + '\n' + '\n'.join(failures)
        if skipped:
            message += '\n' + self.env._("Not done:") + '\n' + '\n'.join(skipped)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self.env._("Quality Checks"),
                'message': message,
                'type': 'warning' if skipped or failures else 'success',
                'sticky': bool(skipped or failures),
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
