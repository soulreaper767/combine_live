from markupsafe import Markup

from odoo import _, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    x_contract_closed = fields.Boolean(string='Contract Closed', copy=False, readonly=True, tracking=True)
    x_close_reason = fields.Text(string='Reason for Closing', copy=False, readonly=True)
    x_closed_by = fields.Many2one('res.users', string='Closed By', copy=False, readonly=True)
    x_closed_on = fields.Datetime(string='Closed On', copy=False, readonly=True)

    def action_open_contract_close(self):
        self.ensure_one()
        if self.state != 'sale' or self.x_contract_closed:
            raise UserError(_('Only a confirmed contract that is not already closed can be closed.'))
        wizard = self.env['combine.contract.close.wizard'].create({'order_id': self.id})
        wizard._fill_lines()
        return {
            'type': 'ir.actions.act_window', 'name': _('Close Contract %s', self.name),
            'res_model': wizard._name, 'res_id': wizard.id, 'view_mode': 'form', 'target': 'new',
        }

    def _open_delivery_moves(self):
        """Delivery moves of the contract still waiting to go out."""
        return self.order_line.move_ids.filtered(
            lambda m: m.state not in ('done', 'cancel') and m.picking_code == 'outgoing'
            and not m.origin_returned_move_id)

    def _close_contract(self, reason):
        self.ensure_one()
        if self.state != 'sale' or self.x_contract_closed:
            raise UserError(_('%s is not a confirmed open contract.', self.name))
        moves = self._open_delivery_moves()
        log = []
        for move in moves:
            log.append(_('%(item)s: %(qty)s %(uom)s cancelled on %(dl)s',
                         item=move.product_id.display_name, qty=move.product_uom_qty,
                         uom=move.product_uom.name, dl=move.picking_id.name or '-'))
        pickings = moves.picking_id
        if moves:
            moves._do_unreserve()
            moves._action_cancel()
        cancelled = pickings.filtered(lambda p: p.state == 'cancel')
        self.write({'x_contract_closed': True, 'x_close_reason': reason,
                    'x_closed_by': self.env.user.id, 'x_closed_on': fields.Datetime.now()})
        if not self.locked:
            self.action_lock()
        to_invoice = [l for l in self.order_line if not l.display_type and l.qty_delivered > l.qty_invoiced + 1e-6]
        body = Markup('<p><b>%s</b></p><p>%s</p><ul>%s</ul>') % (
            _('Contract closed on the customer\'s request.'), reason,
            Markup('').join(Markup('<li>%s</li>') % x for x in log) or Markup('<li>%s</li>') % _('nothing was pending delivery'))
        if cancelled:
            body += Markup('<p>%s</p>') % _('Deliveries cancelled: %s', ', '.join(cancelled.mapped('name')))
        if to_invoice:
            body += Markup('<p>%s</p>') % _('Delivered but not yet invoiced: %s - can still be invoiced.',
                                            ', '.join(l.product_id.display_name for l in to_invoice))
        self.message_post(body=body)
        return True

    def action_reopen_contract(self):
        for order in self:
            if not order.x_contract_closed:
                continue
            order.write({'x_contract_closed': False})
            if order.locked:
                order.action_unlock()
            order.order_line.filtered(lambda l: not l.display_type)._action_launch_stock_rule()
            pending = order._open_delivery_moves()
            order.message_post(body=_('Contract reopened. Pending delivery: %s',
                                      ', '.join(sorted(set(pending.picking_id.mapped('name')))) or _('nothing')))
        return True


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def write(self, vals):
        if 'product_uom_qty' in vals and self.order_id.filtered('x_contract_closed'):
            raise UserError(_('%s is closed. Reopen the contract before changing quantities.',
                              ', '.join(self.order_id.filtered('x_contract_closed').mapped('name'))))
        return super().write(vals)

    def _action_launch_stock_rule(self, **kwargs):
        # a closed contract must not get a new delivery
        return super(SaleOrderLine, self.filtered(lambda l: not l.order_id.x_contract_closed))._action_launch_stock_rule(**kwargs)
