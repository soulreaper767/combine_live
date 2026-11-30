import http.client
import re
import xmlrpc.client

from odoo import _, api, fields, models
from odoo.exceptions import UserError

# (key, label, model, field holding the "[Master: <number>]" text on the tax side, date, amount, partner)
DOC_TYPES = [
    ('move', 'Invoice / Bill / Entry / Voucher', 'account.move', 'ref', 'date', 'amount_total', 'partner_id'),
    ('payment', 'Payment', 'account.payment', 'memo', 'date', 'amount', 'partner_id'),
    ('sale', 'Sale Contract', 'sale.order', 'client_order_ref', 'date_order', 'amount_total', 'partner_id'),
    ('purchase', 'Purchase Order', 'purchase.order', 'partner_ref', 'date_order', 'amount_total', 'partner_id'),
    ('picking', 'Delivery / Receipt', 'stock.picking', 'origin', 'scheduled_date', None, 'partner_id'),
    ('mrp', 'Manufacturing Order', 'mrp.production', 'origin', 'date_start', None, None),
]
BY_KEY = {d[0]: d for d in DOC_TYPES}
BY_MODEL = {d[2]: d for d in DOC_TYPES}
_REF = re.compile(r"\[Master:\s*([^\]]+?)\s*\]")
_TIMEOUT = 60


class _TimeoutTransport(xmlrpc.client.Transport):
    def make_connection(self, host):
        conn = super().make_connection(host)
        conn.timeout = _TIMEOUT
        return conn


class _TimeoutSafeTransport(xmlrpc.client.SafeTransport):
    def make_connection(self, host):
        conn = super().make_connection(host)
        conn.timeout = _TIMEOUT
        return conn


class _TaxSystem:
    """Read-only XML-RPC access to the tax system, with the sync's own settings."""

    def __init__(self, env):
        get = env['ir.config_parameter'].sudo().get_param
        self.url = (get('master_child_sync.child_url') or '').strip().rstrip('/')
        self.db = (get('master_child_sync.child_db') or '').strip()
        self.user = get('master_child_sync.child_username') or ''
        self.pwd = get('master_child_sync.child_password') or ''
        if not (self.url and self.db and self.user and self.pwd):
            raise UserError(_("The tax system connection is not set up (Settings > Master-Child Sync)."))
        transport = _TimeoutSafeTransport() if self.url.startswith('https') else _TimeoutTransport()
        try:
            common = xmlrpc.client.ServerProxy(self.url + '/xmlrpc/2/common', allow_none=True, transport=transport)
            self.uid = common.authenticate(self.db, self.user, self.pwd, {})
        except (OSError, http.client.HTTPException, xmlrpc.client.Error) as e:
            raise UserError(_("The tax system could not be reached: %s", e)) from e
        if not self.uid:
            raise UserError(_("The tax system refused the sync login (Settings > Master-Child Sync)."))
        transport = _TimeoutSafeTransport() if self.url.startswith('https') else _TimeoutTransport()
        self.obj = xmlrpc.client.ServerProxy(self.url + '/xmlrpc/2/object', allow_none=True, transport=transport)
        self.models = {m['model'] for m in self._call('ir.model', [('model', 'in', list(BY_MODEL))], ['model'], 50)}

    def search_read(self, model, domain, fields_, limit=50):
        if model not in self.models:  # e.g. no Manufacturing app on the tax side
            return []
        return self._call(model, domain, fields_, limit)

    def _call(self, model, domain, fields_, limit):
        try:
            return self.obj.execute_kw(self.db, self.uid, self.pwd, model, 'search_read', [domain],
                                       {'fields': fields_, 'limit': limit, 'context': {'active_test': False}})
        except (OSError, http.client.HTTPException, xmlrpc.client.Error) as e:
            raise UserError(_("The tax system could not be read: %s", e)) from e


def _fields(doc):
    return [f for f in ('name', 'state', doc[3], doc[4], doc[5], doc[6]) if f]


class CombineTaxLookup(models.TransientModel):
    _name = 'combine.tax.lookup'
    _description = 'Tax System Lookup'

    direction = fields.Selection([
        ('tax', 'I have a tax-system number'),
        ('mgmt', 'I have a Management number'),
    ], required=True, default='tax')
    doc_type = fields.Selection(
        [('all', 'Any document')] + [(d[0], d[1]) for d in DOC_TYPES],
        string='Document', required=True, default='all')
    number = fields.Char(required=True, help="The document number, e.g. INV/2026/00123 or S00271.")
    message = fields.Char(readonly=True)
    line_ids = fields.One2many('combine.tax.lookup.line', 'lookup_id', readonly=True)

    # ------------------------------------------------------------------
    def _types(self):
        return DOC_TYPES if self.doc_type == 'all' else [BY_KEY[self.doc_type]]

    def _master_records(self, number, types):
        found = []
        for doc in types:
            Model = self.env[doc[2]].sudo()
            recs = Model.search([('name', '=', number)], limit=20) or \
                Model.search([('name', '=ilike', number)], limit=20)
            found += list(recs)
        return found

    def _tax_line(self, doc, rec):
        return {
            'tax_type': doc[1],
            'tax_name': rec.get('name') or '',
            'tax_state': str(rec.get('state') or ''),
            'tax_date': str(rec.get(doc[4]) or '')[:10],
            'tax_partner': (rec.get(doc[6]) or [False, ''])[1] if doc[6] and rec.get(doc[6]) else '',
            'tax_amount': rec.get(doc[5]) or 0.0 if doc[5] else 0.0,
        }

    def _mgmt_line(self, rec):
        return {
            'mgmt_type': BY_MODEL[rec._name][1],
            'mgmt_model': rec._name,
            'mgmt_id': rec.id,
            'mgmt_name': rec.display_name,
        }

    def _lookup_from_mgmt(self, tax):
        lines = []
        masters = self._master_records(self.number.strip(), self._types())
        for m in masters:
            hits = {}
            own = BY_MODEL[m._name]
            if m.x_child_id:
                for r in tax.search_read(own[2], [('id', '=', m.x_child_id)], _fields(own), limit=1):
                    hits[(own[2], r['id'])] = (own, r, _('Synced from this document'))
            ref = '[Master: %s]' % (m.name or m.id)
            for doc in DOC_TYPES:
                for r in tax.search_read(doc[2], [(doc[3], 'like', ref)], _fields(doc)):
                    hits.setdefault((doc[2], r['id']), (doc, r, _('Refers to this document')))
            if not hits:
                lines.append(dict(self._mgmt_line(m), how=_('Not in the tax system')))
            for doc, r, how in hits.values():
                lines.append(dict(self._mgmt_line(m), how=how, **self._tax_line(doc, r)))
        if not masters:
            return lines, _('No Management document is numbered "%s".', self.number)
        return lines, False

    def _lookup_from_tax(self, tax):
        lines = []
        number = self.number.strip()
        for doc in self._types():
            recs = tax.search_read(doc[2], [('name', '=', number)], _fields(doc), limit=20) or \
                tax.search_read(doc[2], [('name', '=ilike', number)], _fields(doc), limit=20)
            for r in recs:
                masters = {}
                Model = self.env[doc[2]].sudo()
                for m in Model.search([('x_child_id', '=', r['id'])]):
                    masters[(m._name, m.id)] = (m, _('Synced from this document'))
                for name in _REF.findall(r.get(doc[3]) or ''):
                    for mdoc in DOC_TYPES:
                        for m in self.env[mdoc[2]].sudo().search([('name', '=', name)], limit=5):
                            masters.setdefault((m._name, m.id), (m, _('Referenced on the tax document')))
                if not masters:
                    lines.append(dict(self._tax_line(doc, r), how=_('No Management document found')))
                for m, how in masters.values():
                    lines.append(dict(self._tax_line(doc, r), how=how, **self._mgmt_line(m)))
        if not lines:
            return lines, _('No tax-system document is numbered "%s".', self.number)
        return lines, False

    def action_search(self):
        self.ensure_one()
        tax = _TaxSystem(self.env)
        lines, message = (self._lookup_from_tax if self.direction == 'tax' else self._lookup_from_mgmt)(tax)
        self.line_ids = [(5, 0, 0)] + [(0, 0, vals) for vals in lines]
        self.message = message or _('%s match(es) found.', len(lines))
        return self._reopen()

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'name': _('Tax System Lookup'),
        }

    @api.model
    def action_for_record(self, record):
        doc = BY_MODEL[record._name]
        wizard = self.create({'direction': 'mgmt', 'doc_type': doc[0], 'number': record.name or str(record.id)})
        return wizard.action_search()


class CombineTaxLookupLine(models.TransientModel):
    _name = 'combine.tax.lookup.line'
    _description = 'Tax System Lookup Result'

    lookup_id = fields.Many2one('combine.tax.lookup', required=True, ondelete='cascade')
    mgmt_type = fields.Char('Management document')
    mgmt_model = fields.Char()
    mgmt_id = fields.Integer()
    mgmt_name = fields.Char('Management number')
    tax_type = fields.Char('Tax-system document')
    tax_name = fields.Char('Tax-system number')
    tax_state = fields.Char('Tax status')
    tax_date = fields.Char('Tax date')
    tax_partner = fields.Char('Tax party')
    tax_amount = fields.Float('Tax amount', digits=(16, 2))
    how = fields.Char('Link')

    def action_open_mgmt(self):
        self.ensure_one()
        if not (self.mgmt_model and self.mgmt_id):
            return False
        return {
            'type': 'ir.actions.act_window',
            'res_model': self.mgmt_model,
            'res_id': self.mgmt_id,
            'view_mode': 'form',
            'target': 'current',
        }
