{
    'name': 'Combine - Customer Invoice Ageing',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Accounting',
    'summary': 'Customer Invoice Ageing (GL based) as on a date, PDF + Excel; '
               'sales reports also listed under Sales > Reporting',
    'description': """
Customer Invoice Ageing (GL based)
==================================
Accounting > Reporting > Partner Reports (right below Partner Ledger
Print) and Sales > Reporting: pick an as-on date, optionally party types
or customers, then Generate Report (PDF, house style) or Generate Excel.

For every customer, from the customer side of the books (same accounts
as the Party Outstanding Report) up to the as-on date:

- GL Balance: the customer balance on those accounts.
- Every debit (invoices and other debits) is settled oldest first by
  every credit (receipts, credit notes, journal credits) - first in,
  first out - giving Amount Applied and Un Paid Amt per invoice.
- Open items are grouped in ageing buckets (1-30, 31-60, 61-90, 91-120,
  Above 120 days); Age = days from the invoice date to the as-on date;
  status UNPAID or PART PAID.
- Credits left over after every debit is settled show as an
  "Advance / Unapplied" line, so the unpaid total always equals the GL
  balance.

A summary table lists each customer's buckets side by side.

Sales > Reporting also lists the sales-related reports that were only
under Accounting: Partner Ledger Print, Party Outstanding Report, Aged
Receivable and Invoice Analysis (new menu entries pointing to the same
reports - nothing existing is changed).

Read-only: this module creates no journal entries and changes no data.
""",
    'author': 'Sibyl Technologies',
    'license': 'LGPL-3',
    'depends': ['partner_ledger_qty', 'sale', 'account_reports'],
    'data': [
        'security/ir.model.access.csv',
        'report/ageing_report.xml',
        'wizard/ageing_wizard_views.xml',
        'views/sale_menus.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
