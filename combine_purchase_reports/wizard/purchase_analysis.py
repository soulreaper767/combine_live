from collections import OrderedDict

from odoo import _, fields, models

GROUPS = [
    ('party', 'Party'), ('party_type', 'Party Type'), ('categ', 'Item Category'), ('item', 'Item'),
    ('po', 'Purchase Order'), ('grn', 'GRN'), ('igp', 'IGP'), ('bill', 'Bill'), ('demand', 'Demand Note'),
    ('buyer', 'Buyer'), ('month', 'Month'), ('day', 'Day'),
]
# groupings that only make sense for some sources
ONLY_FOR = {'grn': ('receipt',), 'igp': ('receipt',), 'bill': ('bill',)}

# columns per source: (label, kind, key); kind t text, c centred, d date, q quantity, n amount, r rate (not summed)
COLUMNS = {
    'purchase': [
        ('Date', 'd', 'date'), ('PO', 't', 'po'), ('Party', 't', 'party'), ('Item', 't', 'item'), ('UoM', 'c', 'uom'),
        ('Ordered', 'q', 'qty'), ('Received', 'q', 'qty_received'), ('Balance', 'q', 'qty_balance'),
        ('Billed', 'q', 'qty_billed'), ('Rate (Net)', 'r', 'rate'), ('Net Value', 'n', 'net'),
        ('Sales Tax', 'n', 'tax'), ('Value Incl. Tax', 'n', 'incl'), ('Received Value', 'n', 'received_value'),
        ('Balance Value', 'n', 'balance_value'),
    ],
    'receipt': [
        ('Date', 'd', 'date'), ('GRN / Receipt', 't', 'grn'), ('IGP', 't', 'igp'), ('PO', 't', 'po'),
        ('Party', 't', 'party'), ('Item', 't', 'item'), ('UoM', 'c', 'uom'), ('Qty Received', 'q', 'qty'),
        ('Rate (Net)', 'r', 'rate'), ('Value', 'n', 'net'),
    ],
    'bill': [
        ('Date', 'd', 'date'), ('Bill', 't', 'bill'), ('Vendor Ref', 't', 'ref'), ('PO', 't', 'po'),
        ('Party', 't', 'party'), ('Item', 't', 'item'), ('UoM', 'c', 'uom'), ('Qty', 'q', 'qty'),
        ('Rate (Net)', 'r', 'rate'), ('Net Value', 'n', 'net'), ('Sales Tax', 'n', 'tax'),
        ('Value Incl. Tax', 'n', 'incl'),
    ],
}
TITLES = {'purchase': 'Purchase Report', 'receipt': 'Receipt Report', 'bill': 'Vendor Bills Report'}


class PurchaseAnalysisWizard(models.TransientModel):
    """Purchase / Receipt / Vendor Bill report: every line of the chosen
    source in the period, grouped on one or two levels (party, category,
    item, PO, GRN, IGP, month ...), every line or a summary. Rendered by the
    shared register engine (house-style PDF + Excel)."""
    _name = 'combine.purchase.analysis.wizard'
    _inherit = 'combine.register.mixin'
    _description = 'Purchase / Receipt Report'
    _register_report_xmlid = 'combine_purchase_reports.action_report_purchase_analysis'

    source = fields.Selection([('purchase', 'Purchase Orders'), ('receipt', 'Receipts (GRN)'), ('bill', 'Vendor Bills')],
                              string='Report', required=True, default='purchase')
    group_by = fields.Selection(GROUPS, string='Group By', required=True, default='party')
    then_by = fields.Selection(GROUPS, string='Then By', help='Optional second level inside each group.')
    layout = fields.Selection([('detail', 'Every line'), ('summary', 'Summary')], required=True, default='detail')
    purchase_ids = fields.Many2many('purchase.order', 'combine_pa_po_rel', 'wizard_id', 'po_id', string='Purchase Orders',
                                    domain=[('state', 'in', ('purchase', 'done'))])
    user_ids = fields.Many2many('res.users', 'combine_pa_user_rel', 'wizard_id', 'user_id', string='Buyers')
    tax_filter = fields.Selection([('all', 'All'), ('taxed', 'With Sales Tax'), ('untaxed', 'Without Sales Tax')],
                                  string='Sales Tax', required=True, default='all')
    pending_only = fields.Boolean(string='Only pending to receive',
                                  help='Purchase Orders: only lines with quantity still to be received.')

    # ------------------------------------------------------------ common
    def _ok(self, partner, product, order=None, user=None):
        if not self._register_partner_ok(partner) or not self._register_product_ok(product):
            return False
        if self.purchase_ids and (not order or order not in self.purchase_ids):
            return False
        if self.user_ids and (not user or user not in self.user_ids):
            return False
        return True

    def _tax_ok(self, tax_amount, taxes):
        if self.tax_filter == 'taxed':
            return bool(taxes) and abs(tax_amount) > 0.005
        if self.tax_filter == 'untaxed':
            return not taxes or abs(tax_amount) <= 0.005
        return True

    @staticmethod
    def _rec_key(rec):
        return (rec.display_name or '', rec.id) if rec else ('', 0)

    def _keys(self, date, party, product, po=None, grn=None, igp=None, bill=None, demand=None, buyer=None):
        party = party.commercial_partner_id
        ptype = party.x_party_type_id if 'x_party_type_id' in party._fields else self.env['res.partner']
        none = _('(none)')
        out = {
            'party': (party.display_name or none).lower(), 'party_type': (ptype.display_name or none).lower(),
            'categ': (product.categ_id.display_name or none).lower(), 'item': (product.display_name or none).lower(),
            'po': po or none, 'grn': grn or none, 'igp': igp or none, 'bill': bill or none, 'demand': demand or none,
            'buyer': (buyer or none).lower() if isinstance(buyer, str) else none,
            'month': date.strftime('%Y-%m') if date else none, 'day': date.isoformat() if date else none,
        }
        labels = {
            'party': party.display_name or none, 'party_type': ptype.display_name or none,
            'categ': product.categ_id.display_name or none, 'item': product.display_name or none,
            'po': po or none, 'grn': grn or none, 'igp': igp or none, 'bill': bill or none,
            'demand': demand or none, 'buyer': buyer or none,
            'month': date.strftime('%B %Y') if date else none,
            'day': date.strftime('%d-%b-%y') if date else none,
        }
        return out, labels

    # ------------------------------------------------------------ sources
    def _lines_purchase(self):
        domain = [('order_id.company_id', '=', self.env.company.id), ('order_id.state', 'in', ('purchase', 'done')),
                  ('display_type', '=', False), ('product_id', '!=', False)]
        lines = self.env['purchase.order.line'].search(domain)
        out = []
        for line in lines:
            order = line.order_id
            date = order._document_date() if hasattr(order, '_document_date') else fields.Date.to_date(order.date_order)
            if not date or date < self.date_from or date > self.date_to:
                continue
            if not self._ok(order.partner_id, line.product_id, order, order.user_id):
                continue
            if not self._tax_ok(line.price_tax, line.tax_ids):
                continue
            balance = max(line.product_qty - line.qty_received, 0.0)
            if self.pending_only and balance <= 0.0001:
                continue
            rate = line.price_subtotal / line.product_qty if line.product_qty else line.price_unit
            demand = line.x_demand_line_id.demand_id.name if 'x_demand_line_id' in line._fields and line.x_demand_line_id else ''
            keys, labels = self._keys(date, order.partner_id, line.product_id, po=order.name, demand=demand,
                                      buyer=order.user_id.name)
            out.append({
                'date': date, 'po': order.name, 'party': order.partner_id.commercial_partner_id.display_name,
                'item': line.product_id.display_name, 'uom': line.product_uom_id.name or '',
                'qty': line.product_qty, 'qty_received': line.qty_received, 'qty_balance': balance,
                'qty_billed': line.qty_invoiced, 'rate': rate, 'net': line.price_subtotal, 'tax': line.price_tax,
                'incl': line.price_total, 'received_value': line.qty_received * rate, 'balance_value': balance * rate,
                'doc': order.name, '_keys': keys, '_labels': labels,
            })
        return out

    def _lines_receipt(self):
        start = fields.Datetime.to_datetime(self.date_from)
        end = fields.Datetime.add(fields.Datetime.to_datetime(self.date_to), days=1)
        moves = self.env['stock.move'].search([
            ('company_id', '=', self.env.company.id), ('state', '=', 'done'), ('date', '>=', start), ('date', '<', end),
            '|', ('picking_code', '=', 'incoming'),
            '&', ('picking_code', '=', 'outgoing'), ('purchase_line_id', '!=', False),   # returns to vendor
        ], order='date, id')
        grn_by_picking = {}
        if moves:
            for grn in self.env['combine.grn'].search([('picking_ids', 'in', moves.picking_id.ids)]):
                for picking in grn.picking_ids:
                    grn_by_picking[picking.id] = grn
        out = []
        for move in moves:
            pol = move.purchase_line_id
            # purchases only: a PO receipt or a GRN; customer returns and other incoming stock are not purchases
            if not pol and move.picking_id.id not in grn_by_picking:
                continue
            order = pol.order_id
            partner = move.picking_id.partner_id or order.partner_id
            if not partner:
                continue
            if not self._ok(partner, move.product_id, order or None, order.user_id or None):
                continue
            if self.tax_filter != 'all' and not self._tax_ok(pol.price_tax, pol.tax_ids):
                continue
            sign = -1 if move.picking_code == 'outgoing' else 1
            if pol and pol.product_qty:
                rate = pol.price_subtotal / pol.product_qty
                if move.product_uom != pol.product_uom_id:
                    rate = pol.product_uom_id._compute_price(rate, move.product_uom)
            else:
                rate = move.price_unit
            grn = grn_by_picking.get(move.picking_id.id)
            date = fields.Date.context_today(self, move.date)
            grn_name = grn.name if grn else move.picking_id.name
            igp = grn.gate_pass_id.name if grn and grn.gate_pass_id else ''
            demand = pol.x_demand_line_id.demand_id.name if pol and 'x_demand_line_id' in pol._fields and pol.x_demand_line_id else ''
            keys, labels = self._keys(date, partner, move.product_id, po=order.name or '', grn=grn_name, igp=igp,
                                      demand=demand, buyer=order.user_id.name if order else '')
            qty = sign * move.quantity
            out.append({
                'date': date, 'grn': grn_name, 'igp': igp or '-', 'po': order.name or '-',
                'party': partner.commercial_partner_id.display_name, 'item': move.product_id.display_name,
                'uom': move.product_uom.name or '', 'qty': qty, 'rate': rate, 'net': qty * rate,
                'doc': grn_name, '_keys': keys, '_labels': labels,
            })
        return out

    def _lines_bill(self):
        lines = self.env['account.move.line'].search([
            ('company_id', '=', self.env.company.id), ('parent_state', '=', 'posted'),
            ('move_id.move_type', 'in', ('in_invoice', 'in_refund')), ('display_type', '=', 'product'),
            ('move_id.invoice_date', '>=', self.date_from), ('move_id.invoice_date', '<=', self.date_to),
        ], order='date, move_id, sequence, id')
        out = []
        for line in lines:
            move = line.move_id
            order = line.purchase_line_id.order_id
            buyer = order.user_id if order else move.invoice_user_id
            if not self._ok(move.partner_id, line.product_id, order or None, buyer or None):
                continue
            tax = line.price_total - line.price_subtotal
            if not self._tax_ok(tax, line.tax_ids):
                continue
            sign = -1 if move.move_type == 'in_refund' else 1
            demand = ''
            if order and 'x_demand_line_id' in line.purchase_line_id._fields and line.purchase_line_id.x_demand_line_id:
                demand = line.purchase_line_id.x_demand_line_id.demand_id.name
            keys, labels = self._keys(move.invoice_date, move.partner_id, line.product_id, po=order.name or '',
                                      bill=move.name, demand=demand, buyer=buyer.name if buyer else '')
            out.append({
                'date': move.invoice_date, 'bill': move.name, 'ref': move.ref or '', 'po': order.name or '-',
                'party': move.partner_id.commercial_partner_id.display_name,
                'item': line.product_id.display_name or line.name or '', 'uom': line.product_uom_id.name or '',
                'qty': sign * line.quantity, 'rate': line.price_subtotal / line.quantity if line.quantity else line.price_unit,
                'net': sign * line.price_subtotal, 'tax': sign * tax, 'incl': sign * line.price_total,
                'doc': move.name, '_keys': keys, '_labels': labels,
            })
        return out

    # ------------------------------------------------------------ data
    def _register_check(self):
        super()._register_check()
        from odoo.exceptions import UserError
        for level in (self.group_by, self.then_by):
            if level and level in ONLY_FOR and self.source not in ONLY_FOR[level]:
                raise UserError(_('"%(g)s" grouping is available for the %(src)s only.',
                                  g=dict(GROUPS)[level], src=' / '.join(TITLES[s] for s in ONLY_FOR[level])))

    def _register_data(self):
        self.ensure_one()
        self._register_check()
        lines = getattr(self, '_lines_%s' % self.source)()
        spec = COLUMNS[self.source]
        g1, g2 = self.group_by, (self.then_by if self.then_by and self.then_by != self.group_by else False)
        names = dict(GROUPS)
        title = '%s - %s-wise' % (TITLES[self.source], names[g1]) + (' / %s' % names[g2] if g2 else '')
        qty_keys = [k for _l, kind, k in spec if kind == 'q']
        money_keys = [k for _l, kind, k in spec if kind == 'n']

        def sort_key(ln, g):
            return ln['_keys'][g]

        def summarize(rows_lines):
            uoms = {ln['uom'] for ln in rows_lines}
            single = len(uoms) == 1
            vals = [len({ln['doc'] for ln in rows_lines}), uoms.pop() if single else _('mixed')]
            vals += [sum(ln[k] for ln in rows_lines) if single else None for k in qty_keys]
            vals += [sum(ln[k] for ln in rows_lines) for k in money_keys]
            return vals

        grand = {}
        if self.layout == 'summary':
            lbl = names[g2] if g2 else names[g1]
            columns = [(_(lbl), 't'), (_('Documents'), 'c'), (_('UoM'), 'c')] + \
                [(_(l), 'q') for l, kind, _k in spec if kind == 'q'] + [(_(l), 'n') for l, kind, _k in spec if kind == 'n']
            n_q = len(qty_keys)
            money_idx = list(range(3 + n_q, 3 + n_q + len(money_keys)))
            qty_idx = list(range(3, 3 + n_q))
            groups = []
            if g2:
                buckets = OrderedDict()
                for ln in sorted(lines, key=lambda l: (sort_key(l, g1), sort_key(l, g2))):
                    buckets.setdefault(ln['_keys'][g1], {'label': ln['_labels'][g1], 'subs': OrderedDict()})
                    buckets[ln['_keys'][g1]]['subs'].setdefault(ln['_keys'][g2], (ln['_labels'][g2], []))[1].append(ln)
                for b in buckets.values():
                    rows = [[label] + summarize(lns) for label, lns in b['subs'].values()]
                    all_lines = [ln for _lb, lns in b['subs'].values() for ln in lns]
                    tot = dict(zip([0] + list(range(1, len(columns))), [None] + summarize(all_lines)))
                    tot = {i: v for i, v in tot.items() if i in money_idx or (i in qty_idx and v is not None)}
                    groups.append({'title': b['label'], 'sub': '', 'rows': rows, 'totals': tot})
            else:
                subs = OrderedDict()
                for ln in sorted(lines, key=lambda l: sort_key(l, g1)):
                    subs.setdefault(ln['_keys'][g1], (ln['_labels'][g1], []))[1].append(ln)
                rows = [[label] + summarize(lns) for label, lns in subs.values()]
                if rows:
                    groups.append({'title': _('Summary'), 'sub': '', 'rows': rows, 'totals': {}})
            if lines:
                vals = [None] + summarize(lines)
                grand = {i: v for i, v in enumerate(vals) if i in money_idx or (i in qty_idx and v is not None)}
        else:
            hidden = {g1, g2} & {'po', 'grn', 'igp', 'bill', 'party', 'item'}
            show = [(l, kind, k) for l, kind, k in spec if k not in hidden or k == 'date']
            columns = [(_(l), 'n' if kind == 'r' else kind) for l, kind, _k in show]
            idx = {k: i for i, (_l, _kind, k) in enumerate(show)}
            groups = []
            buckets = OrderedDict()
            for ln in sorted(lines, key=lambda l: (sort_key(l, g1), sort_key(l, g2) if g2 else '', l['date'] or fields.Date.today(), l['doc'])):
                key = (ln['_keys'][g1], ln['_keys'][g2] if g2 else '')
                buckets.setdefault(key, {'title': ln['_labels'][g1], 'sub': ln['_labels'][g2] if g2 else '', 'lines': []})['lines'].append(ln)
            for b in buckets.values():
                lns = b['lines']
                rows = [[ln[k] for _l, _kind, k in show] for ln in lns]
                tot = {idx[k]: sum(ln[k] for ln in lns) for k in money_keys if k in idx}
                if len({ln['uom'] for ln in lns}) == 1:
                    tot.update({idx[k]: sum(ln[k] for ln in lns) for k in qty_keys if k in idx})
                groups.append({'title': b['title'], 'sub': b['sub'], 'rows': rows, 'totals': tot})
            if lines:
                grand = {idx[k]: sum(ln[k] for ln in lines) for k in money_keys if k in idx}
                if len({ln['uom'] for ln in lines}) == 1:
                    grand.update({idx[k]: sum(ln[k] for ln in lines) for k in qty_keys if k in idx})

        filters = self._register_filter_lines()
        if self.purchase_ids:
            filters.append((_('Purchase Orders'), ', '.join(self.purchase_ids.mapped('name'))))
        if self.user_ids:
            filters.append((_('Buyers'), ', '.join(self.user_ids.mapped('name'))))
        if self.tax_filter != 'all':
            filters.append((_('Sales Tax'), dict(self._fields['tax_filter'].selection)[self.tax_filter]))
        if self.source == 'purchase' and self.pending_only:
            filters.append((_('Showing'), _('only lines pending to receive')))
        return {'title': title, 'filters': filters, 'columns': columns, 'groups': groups, 'totals': grand}
