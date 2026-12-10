from odoo import models


class QualityCheck(models.Model):
    _inherit = 'quality.check'

    def _sg_bulk_pass_reason(self):
        """Why the check cannot be passed with the others (Actions > Pass), or False when it can:
        a measure is passed only within its tolerance, a picture only once taken, a worksheet or
        spreadsheet only on its own"""
        self.ensure_one()
        if self.quality_state != 'none':
            return self.env._("already %s", dict(self._fields['quality_state'].selection)[self.quality_state])
        if self.test_type == 'measure' and not self._measure_passes():
            return self.env._("measure %(measure)s outside %(min)s to %(max)s: enter it and check it alone",
                              measure=self.measure, min=self.point_id.tolerance_min, max=self.point_id.tolerance_max)
        if self.test_type == 'picture' and not self.picture:
            return self.env._("no picture yet")
        if self.test_type not in ('passfail', 'instructions', 'measure', 'picture'):
            return self.env._("a %s: check it alone", self.test_type_id.name)
        return False

    def action_sg_pass_selected(self):
        """Actions > Pass on the quality checks: passes the selected checks still to do in one go,
        and says which ones were left and why"""
        passed, skipped = self.browse(), []
        for check in self:
            reason = check._sg_bulk_pass_reason()
            if reason:
                skipped.append('%s (%s): %s' % (check.name, check.title or check.point_id.title or '', reason))
            else:
                passed |= check
        passed.do_pass()
        message = self.env._("%s checks passed.", len(passed))
        if skipped:
            message += '\n' + self.env._("Not passed:") + '\n' + '\n'.join(skipped)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self.env._("Quality Checks"),
                'message': message,
                'type': 'warning' if skipped else 'success',
                'sticky': bool(skipped),
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
