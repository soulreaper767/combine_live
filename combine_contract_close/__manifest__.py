{
    'name': 'Combine - Contract Close',
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Close a confirmed contract on the customer\'s request: pending deliveries cancelled, contract locked, reason recorded; reopen when needed',
    'description': """
Combine - Contract Close
========================
When a customer asks to close a contract that still has quantity pending,
Sales Managers click "Close Contract" on the confirmed contract:

1. A form shows every line - ordered, delivered, pending delivery,
   invoiced, delivered but not yet invoiced - and asks for the reason.
2. On confirming, the pending (undelivered) quantity is cancelled on the
   open deliveries (a delivery with nothing left is cancelled), the
   contract is locked and marked Closed with the reason, who closed it
   and when. Everything cancelled is written to the contract's chatter.
3. A closed contract shows a "Closed" ribbon, can be filtered in the
   contracts list, and refuses quantity changes. The Contract / Sales
   Order Status register shows it as "Closed - part cancelled".
4. Goods already delivered can still be invoiced.
5. "Reopen Contract" (Sales Managers) unlocks it and creates a delivery
   again for the quantity still pending.

Adds behaviour only: installing it changes no existing record.
""",
    'author': 'Sibyl Technologies',
    'license': 'LGPL-3',
    'depends': ['sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/contract_close_wizard_views.xml',
        'views/sale_order_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
