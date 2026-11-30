from odoo import models


class _TaxCheckMixin(models.AbstractModel):
    _name = 'combine.tax.check.mixin'
    _description = 'Tax System button on synced documents'

    def action_combine_tax_check(self):
        self.ensure_one()
        return self.env['combine.tax.lookup'].action_for_record(self)


class AccountMove(models.Model):
    _name = 'account.move'
    _inherit = ['account.move', 'combine.tax.check.mixin']


class AccountPayment(models.Model):
    _name = 'account.payment'
    _inherit = ['account.payment', 'combine.tax.check.mixin']


class SaleOrder(models.Model):
    _name = 'sale.order'
    _inherit = ['sale.order', 'combine.tax.check.mixin']


class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'combine.tax.check.mixin']


class StockPicking(models.Model):
    _name = 'stock.picking'
    _inherit = ['stock.picking', 'combine.tax.check.mixin']


class MrpProduction(models.Model):
    _name = 'mrp.production'
    _inherit = ['mrp.production', 'combine.tax.check.mixin']
