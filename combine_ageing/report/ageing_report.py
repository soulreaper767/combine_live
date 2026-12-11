from odoo import models
from odoo.tools import SQL

ZERO = 0.005

# (key, label, upper age limit in days - None = no limit)
BUCKETS = [
    ('b30', '1-30 Days', 30),
    ('b60', '31-60 Days', 60),
    ('b90', '61-90 Days', 90),
    ('b120', '91-120 Days', 120),
    ('b999', 'Above 120 Days', None),
]
ADVANCE = ('adv', 'Advance / Unapplied')


def bucket_of(age):
    for key, label, limit in BUCKETS:
        if limit is None or age <= limit:
            return key, label
    return BUCKETS[-1][:2]


class CustomerAgeingReport(models.AbstractModel):
    """Customer Invoice Ageing (GL based) as on a date.

    Read from the same accounts as the Partner Ledger (every receivable and
    payable account), for customers - parties with entries on the customer
    side (debtors, customer advances) - posted entries only, up to the
    as-on date, so each customer's GL balance equals its Partner Ledger.

    Per customer, each journal entry nets to one item: a debit item
    (invoice, or "other debit" for anything else) or a credit item
    (receipt, credit note, journal credit). All credits together settle
    the debits oldest first (FIFO), giving Amount Applied / Un Paid Amt
    per item. Open items are aged from their invoice date (accounting
    date for non-invoices) to the as-on date. Credits left over after
    every debit is settled are shown as one "Advance / Unapplied" line,
    so the unpaid total of a customer always equals its GL balance."""
    _name = 'report.combine_ageing.customer_ageing_document'
    _description = 'Customer Invoice Ageing document'

    def _get_report_values(self, docids, data=None):
        stmt = self.env['report.partner_ledger_qty.partner_statement_document']
        return {
            'doc_ids': docids,
            'doc_model': 'combine.customer.ageing.wizard',
            'docs': self.env['combine.customer.ageing.wizard'].browse(docids),
            'get_ageing_data': self._get_ageing_data,
            'fmt_amount': stmt._fmt_amount,
        }

    def _customer_accounts(self, company):
        po = self.env['report.partner_ledger_qty.party_outstanding_document']
        mode = {'account_type': 'asset_receivable'}
        return po._party_side_accounts(company, mode)

    def _get_ageing_data(self, wizard):
        companies = self.env.companies
        company = self.env.company
        as_on = wizard.date_as_on
        side_ids, account_ids = set(), set()
        po = self.env['report.partner_ledger_qty.party_outstanding_document']
        for comp in companies:
            side_ids.update(self._customer_accounts(comp))
            # balances read exactly as the Partner Ledger: every receivable and payable account
            account_ids.update(po._ledger_accounts(comp))
        side_ids.discard(0)
        account_ids.discard(0)

        # raw SQL below: push pending ORM writes first, as Odoo's own reports do
        self.env.flush_all()
        self.env.cr.execute(SQL(
            """
            SELECT p.commercial_partner_id AS partner_id,
                   am.id AS move_id,
                   am.name AS move_name,
                   am.move_type,
                   COALESCE(am.invoice_date, am.date) AS doc_date,
                   am.ref,
                   am.invoice_origin,
                   MIN(aml.name) AS line_name,
                   SUM(aml.balance) AS amount
            FROM account_move_line aml
            JOIN account_move am ON am.id = aml.move_id
            JOIN res_partner p ON p.id = aml.partner_id
            WHERE aml.parent_state = 'posted'
              AND aml.company_id IN %(company_ids)s
              AND aml.account_id IN %(account_ids)s
              AND aml.date <= %(as_on)s
            GROUP BY p.commercial_partner_id, am.id
            ORDER BY p.commercial_partner_id, COALESCE(am.invoice_date, am.date), am.id
            """,
            company_ids=tuple(companies.ids), account_ids=tuple(account_ids) or (0,), as_on=as_on,
        ))
        by_partner = {}
        for r in self.env.cr.dictfetchall():
            by_partner.setdefault(r['partner_id'], []).append(r)
        # customers only: parties with entries on the customer side (debtors, customer advances)
        self.env.cr.execute(SQL(
            """
            SELECT DISTINCT p.commercial_partner_id
            FROM account_move_line aml
            JOIN res_partner p ON p.id = aml.partner_id
            WHERE aml.parent_state = 'posted' AND aml.company_id IN %(company_ids)s
              AND aml.account_id IN %(side_ids)s AND aml.date <= %(as_on)s
            """, company_ids=tuple(companies.ids), side_ids=tuple(side_ids) or (0,), as_on=as_on))
        customers = {r[0] for r in self.env.cr.fetchall()}
        by_partner = {k: v for k, v in by_partner.items() if k in customers}

        partners = self.env['res.partner'].browse(list(by_partner))
        if wizard.partner_ids:
            partners = partners & wizard.partner_ids.commercial_partner_id
        if wizard.party_type_ids:
            partners = partners.filtered(lambda p: p.x_party_type_id in wizard.party_type_ids)

        customers = []
        bucket_keys = [b[0] for b in BUCKETS] + [ADVANCE[0]]
        grand = {'amount': 0.0, 'applied': 0.0, 'unpaid': 0.0, 'count': 0, 'gl': 0.0,
                 'other_debits': 0.0, **{k: 0.0 for k in bucket_keys}}
        for partner in partners.sorted(lambda p: (p.name or '').lower()):
            items = by_partner[partner.id]
            gl_balance = sum(i['amount'] for i in items)
            debits = [i for i in items if i['amount'] > ZERO]
            credit_pool = -sum(i['amount'] for i in items if i['amount'] < -ZERO)
            other_debits = sum(i['amount'] for i in debits if i['move_type'] != 'out_invoice')

            open_lines = []
            for item in debits:
                applied = min(credit_pool, item['amount'])
                credit_pool -= applied
                unpaid = item['amount'] - applied
                if unpaid <= ZERO:
                    continue
                age = (as_on - item['doc_date']).days
                key, label = bucket_of(age)
                open_lines.append({
                    'bucket': key, 'bucket_label': label,
                    'date': item['doc_date'],
                    'voucher_no': item['move_name'],
                    'narration': self._narration(item),
                    'amount': item['amount'], 'applied': applied, 'unpaid': unpaid,
                    'age': age,
                    'status': 'PART PAID' if applied > ZERO else 'UNPAID',
                    'is_invoice': item['move_type'] == 'out_invoice',
                })
            if credit_pool > ZERO:
                open_lines.append({
                    'bucket': ADVANCE[0], 'bucket_label': ADVANCE[1],
                    'date': as_on, 'voucher_no': '',
                    'narration': 'Receipts / credits not yet applied to any invoice',
                    'amount': 0.0, 'applied': 0.0, 'unpaid': -credit_pool,
                    'age': None, 'status': 'ADVANCE', 'is_invoice': False,
                })

            if not open_lines and abs(gl_balance) < ZERO:
                continue

            buckets = []
            sums = {k: 0.0 for k in bucket_keys}
            for key, label in [b[:2] for b in reversed(BUCKETS)] + [ADVANCE]:
                lines = [ln for ln in open_lines if ln['bucket'] == key]
                if not lines:
                    continue
                total = sum(ln['unpaid'] for ln in lines)
                sums[key] = total
                buckets.append({'key': key, 'label': label, 'total': total,
                                'count': len([ln for ln in lines if ln['status'] != 'ADVANCE']),
                                'lines': lines})
            unpaid_total = sum(ln['unpaid'] for ln in open_lines)
            inv_count = len([ln for ln in open_lines if ln['status'] != 'ADVANCE'])
            customers.append({
                'partner': partner,
                'other_debits': other_debits,
                'inv_count': inv_count,
                'unpaid': unpaid_total,
                'gl_balance': gl_balance,
                'buckets': buckets,
                'sums': sums,
            })
            grand['amount'] += sum(ln['amount'] for ln in open_lines)
            grand['applied'] += sum(ln['applied'] for ln in open_lines)
            grand['unpaid'] += unpaid_total
            grand['count'] += inv_count
            grand['gl'] += gl_balance
            grand['other_debits'] += other_debits
            for k in bucket_keys:
                grand[k] += sums[k]

        return {
            'company': company,
            'branches': 'All Branches' if len(companies) > 1 else company.name,
            'as_on': as_on,
            'party_types': ', '.join(wizard.party_type_ids.mapped('name')),
            'customers': customers,
            'grand': grand,
            'bucket_heads': [(b[0], b[1]) for b in reversed(BUCKETS)] + [ADVANCE],
        }

    @staticmethod
    def _narration(item):
        parts = [item['move_name']]
        extra = item['ref'] or item['invoice_origin'] or (
            item['line_name'] if item['line_name'] and item['line_name'] != item['move_name'] else '')
        if extra:
            parts.append(extra)
        return ' - '.join(p for p in parts if p)
