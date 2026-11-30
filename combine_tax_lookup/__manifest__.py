{
    'name': 'Combine - Tax System Lookup',
    'version': '19.0.1.0.0',
    'category': 'Accounting',
    'summary': 'Find which tax-system document belongs to which Management document (admins only)',
    'description': """
The tax system no longer shows where its documents come from. When that link is needed,
an administrator checks it here, on Management:

- Accounting > Tax System Lookup: type a tax-system number to find the Management document,
  or a Management number to find its tax-system document(s).
- A "Tax System" button on synced invoices / entries, payments, contracts, purchase orders,
  deliveries and manufacturing orders shows the matching tax-system document.

Only Settings administrators see the menu and the button. Read-only: it only reads the tax
system (with the sync's own connection settings) and never changes a record on either side.
""",
    'author': 'Sibyl Technologies',
    'license': 'LGPL-3',
    'depends': ['odoo_master_child', 'account', 'sale', 'purchase', 'stock', 'mrp'],
    'data': [
        'security/ir.model.access.csv',
        'views/tax_lookup_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
