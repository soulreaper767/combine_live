from odoo import _, fields, models
from odoo.exceptions import UserError


class ContractCloseWizard(models.TransientModel):
    _name = 'combine.contract.close.wizard'
    _description = 'Close Contract'

    order_id = fields.Many2one('sale.order', required=True, readonly=True)
    partner_id = fields.Many2one(related='order_id.partner_id')
    reason = fields.Text(string='Reason for Closing', required=True,
                         help="e.g. customer's request (letter / email reference)")
    line_ids = fields.One2many('combine.contract.close.wizard.line', 'wizard_id', readonly=True)
    has_to_invoice = fields.Boolean(compute='_compute_has_to_invoice')

    def _compute_has_to_invoice(self):
        for wiz in self:
            wiz.has_to_invoice = any(l.to_invoice > 1e-6 for l in wiz.line_ids)

    def _fill_lines(self):
        self.ensure_one()
        vals = []
        for line in self.order_id.order_line.filtered(lambda l: not l.display_type and l.product_id):
            pending = sum(m.product_uom._compute_quantity(m.product_uom_qty, line.product_uom_id)
                          for m in line.move_ids if m.state not in ('done', 'cancel')
                          and m.picking_code == 'outgoing' and not m.origin_returned_move_id)
            vals.append((0, 0, {
                'product_id': line.product_id.id, 'uom_id': line.product_uom_id.id,
                'ordered': line.product_uom_qty, 'delivered': line.qty_delivered, 'pending': pending,
                'invoiced': line.qty_invoiced, 'to_invoice': max(line.qty_delivered - line.qty_invoiced, 0.0),
            }))
        self.line_ids = vals

    def action_close(self):
        self.ensure_one()
        if not (self.reason or '').strip():
            raise UserError(_('Enter the reason for closing the contract.'))
        self.order_id._close_contract(self.reason.strip())
        return {'type': 'ir.actions.act_window_close'}


class ContractCloseWizardLine(models.TransientModel):
    _name = 'combine.contract.close.wizard.line'
    _description = 'Close Contract line'

    wizard_id = fields.Many2one('combine.contract.close.wizard', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Item', readonly=True)
    uom_id = fields.Many2one('uom.uom', string='UoM', readonly=True)
    ordered = fields.Float(digits='Product Unit', readonly=True)
    delivered = fields.Float(digits='Product Unit', readonly=True)
    pending = fields.Float(string='Pending (will be cancelled)', digits='Product Unit', readonly=True)
    invoiced = fields.Float(digits='Product Unit', readonly=True)
    to_invoice = fields.Float(string='Delivered, not Invoiced', digits='Product Unit', readonly=True)
