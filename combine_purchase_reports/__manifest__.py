{
    'name': 'Combine - Purchase & Receipt Reports',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Purchase',
    'summary': 'Purchase, Receipt (GRN) and Vendor Bill reports with any grouping (party, category, item, PO, GRN, IGP, month ...) and every filter',
    'description': """
Combine - Purchase & Receipt Reports
====================================
One report screen (Purchase > Reporting) for three sources:

* Purchase Report - purchase order lines: ordered, received, balance,
  billed, rate, value, tax, value incl. tax, received / balance value.
* Receipt Report - goods actually received into stock (GRN / receipts),
  with the GRN, IGP and PO of each line; returns to vendors negative.
* Vendor Bills Report - posted bills and debit notes, item by item.

Group by (two levels): Party, Party Type, Item Category, Item, Purchase
Order, GRN, IGP, Bill, Demand Note, Buyer, Month, Day - every line or a
summary. Filters: date range, parties, party types, item categories,
items, purchase orders, buyers, with / without sales tax, and for purchase
orders only those still pending to receive. PDF and Excel in the house
style, with quantity columns and totals.

Reports only: installing it changes no data.
""",
    'author': 'Sibyl Technologies',
    'license': 'LGPL-3',
    'depends': ['partner_ledger_qty', 'combine_stores', 'purchase_stock'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/purchase_analysis_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
