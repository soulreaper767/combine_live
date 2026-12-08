import base64
import io

from odoo import fields, models

try:
    import xlsxwriter
except ImportError:  # always shipped with Odoo, guard only for linters
    xlsxwriter = None

ACCOUNTING_FMT = '_(* #,##0_);_(* \\(#,##0\\);_(* "-"??_);_(@_)'
HEAD_FILL = '#F3F4F6'
INK = '#1F2937'
HAIR = '#E5E7EB'
RULE = '#CBD5E1'

COLUMNS = [
    ('Acc Name', 26), ('Aging Bucket', 13), ('Total Out Standing', 13), ('Invs', 6),
    ('Voucher Date', 10.5), ('Naration', 40), ('Invoice Amount', 13), ('Amount Applied', 13),
    ('Un Paid Amt', 13), ('Age', 6), ('Invoice Status', 11),
]


class CustomerAgeingWizard(models.TransientModel):
    """Accounting > Reporting > Partner Reports > Customer Invoice Ageing
    (and Sales > Reporting): as-on date, optional party types / customers,
    then Generate Report (PDF) or Generate Excel."""
    _name = 'combine.customer.ageing.wizard'
    _description = 'Customer Invoice Ageing - print options'

    date_as_on = fields.Date(string='As On', required=True, default=fields.Date.context_today)
    party_type_ids = fields.Many2many('combine.party.type', string='Party Types',
                                      help='Only customers of these types. Leave empty for all.')
    partner_ids = fields.Many2many('res.partner', string='Customers',
                                   help='Only these customers. Leave empty for all customers.')

    def action_print(self):
        self.ensure_one()
        return self.env.ref('combine_ageing.action_report_customer_ageing').report_action(self)

    def action_print_xlsx(self):
        self.ensure_one()
        data = self.env['report.combine_ageing.customer_ageing_document']._get_ageing_data(self)
        content = self._build_xlsx(data)
        filename = 'Customer Invoice Ageing - %s.xlsx' % fields.Date.to_string(self.date_as_on)
        attachment = self.env['ir.attachment'].create({
            'name': filename,
            'datas': base64.b64encode(content),
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }

    def _build_xlsx(self, data):
        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {'in_memory': True})
        base = {'font_name': 'Arial', 'font_size': 9, 'valign': 'vcenter', 'font_color': INK}
        f_co = wb.add_format({**base, 'bold': True, 'font_size': 11})
        f_lbl = wb.add_format({**base, 'font_color': '#6B7280'})
        f_val = wb.add_format({**base, 'bold': True})
        f_date_hdr = wb.add_format({**base, 'bold': True, 'num_format': 'dd-mmm-yy', 'align': 'left'})
        f_title = wb.add_format({**base, 'bold': True, 'font_size': 14, 'align': 'right'})
        f_sub = wb.add_format({**base, 'font_size': 8, 'font_color': '#6B7280', 'align': 'right'})
        cell = {**base, 'border': 1, 'border_color': HAIR}
        f_head = wb.add_format({**base, 'bold': True, 'align': 'center', 'text_wrap': True,
                                'bg_color': HEAD_FILL, 'top': 1, 'top_color': INK,
                                'bottom': 2, 'bottom_color': INK, 'left': 1, 'right': 1,
                                'left_color': RULE, 'right_color': RULE})
        f_txt = wb.add_format({**cell, 'text_wrap': True, 'valign': 'top'})
        f_date = wb.add_format({**cell, 'num_format': 'dd-mmm-yy', 'align': 'center'})
        f_center = wb.add_format({**cell, 'align': 'center'})
        f_num = wb.add_format({**cell, 'num_format': ACCOUNTING_FMT})
        ctl = {**cell, 'bold': True, 'bg_color': '#FAFAFA', 'top': 1, 'top_color': RULE}
        f_ctl = wb.add_format(ctl)
        f_ctl_num = wb.add_format({**ctl, 'num_format': ACCOUNTING_FMT})
        f_ctl_lbl = wb.add_format({**ctl, 'align': 'right', 'font_color': '#6B7280'})
        f_ctl_c = wb.add_format({**ctl, 'align': 'center'})
        bkt = {**cell, 'bold': True, 'italic': True}
        f_bkt = wb.add_format(bkt)
        f_bkt_num = wb.add_format({**bkt, 'num_format': ACCOUNTING_FMT})
        f_bkt_c = wb.add_format({**bkt, 'align': 'center'})
        tot = {**base, 'bold': True, 'bg_color': HEAD_FILL, 'top': 1, 'top_color': INK,
               'bottom': 6, 'bottom_color': INK}
        f_tot = wb.add_format(tot)
        f_tot_c = wb.add_format({**tot, 'align': 'center'})
        f_tot_num = wb.add_format({**tot, 'num_format': ACCOUNTING_FMT})

        def header(ws, title, last_col):
            company = data['company']
            row = 0
            if company.logo:
                scale = self.env['partner.ledger.statement.wizard']._logo_scale(company.logo)
                ws.set_row(0, 34)
                ws.insert_image(0, 0, 'logo.png', {
                    'image_data': io.BytesIO(base64.b64decode(company.logo)),
                    'x_scale': scale, 'y_scale': scale, 'object_position': 1,
                    'x_offset': 2, 'y_offset': 2,
                })
                row = 1
            ws.write(row, 0, company.name, f_co)
            ws.merge_range(row, last_col - 3, row, last_col, title, f_title)
            ws.write(row + 1, 0, data['branches'], f_lbl)
            ws.merge_range(row + 1, last_col - 3, row + 1, last_col,
                           'Amounts in %s' % company.currency_id.name, f_sub)
            ws.write(row + 2, 0, 'As on:', f_lbl)
            ws.write_datetime(row + 2, 1, fields.Datetime.to_datetime(data['as_on']), f_date_hdr)
            if data['party_types']:
                ws.write(row + 3, 0, 'Party Types:', f_lbl)
                ws.write(row + 3, 1, data['party_types'], f_val)
            return row + 5

        def finish(ws, first_table_row):
            ws.set_landscape()
            ws.set_paper(9)
            ws.set_margins(left=0.25, right=0.25, top=0.5, bottom=0.5)
            ws.fit_to_pages(1, 0)
            ws.repeat_rows(first_table_row)
            ws.hide_gridlines(2)

        # ---- detail sheet, same shape as the PDF
        ws = wb.add_worksheet('Ageing')
        for col, (_t, width) in enumerate(COLUMNS):
            ws.set_column(col, col, width)
        row = header(ws, 'CUSTOMERS INVOICE AGING (GL BASED)', len(COLUMNS) - 1)
        ws.set_row(row, 26)
        for col, (title, _w) in enumerate(COLUMNS):
            ws.write(row, col, title, f_head)
        ws.freeze_panes(row + 1, 0)
        first_table_row = row
        row += 1
        for cust in data['customers']:
            ws.write(row, 0, cust['partner'].name, f_ctl)
            ws.write(row, 1, 'Other Debits', f_ctl_lbl)
            ws.write_number(row, 2, cust['other_debits'], f_ctl_num)
            ws.write(row, 3, '', f_ctl)
            ws.write(row, 4, 'Unpaid Invs', f_ctl_lbl)
            ws.write(row, 5, cust['inv_count'], f_ctl)
            ws.write(row, 6, 'Un Paid', f_ctl_lbl)
            ws.write_number(row, 7, cust['unpaid'], f_ctl_num)
            ws.write(row, 8, 'GL Balance', f_ctl_lbl)
            ws.write_number(row, 9, cust['gl_balance'], f_ctl_num)
            ws.write(row, 10, '', f_ctl)
            row += 1
            for bucket in cust['buckets']:
                ws.write(row, 0, '', f_bkt)
                ws.write(row, 1, bucket['label'], f_bkt)
                ws.write_number(row, 2, bucket['total'], f_bkt_num)
                ws.write_number(row, 3, bucket['count'], f_bkt_c)
                for col in range(4, 11):
                    ws.write(row, col, '', f_bkt)
                row += 1
                for ln in bucket['lines']:
                    for col in range(4):
                        ws.write(row, col, '', f_txt)
                    ws.write_datetime(row, 4, fields.Datetime.to_datetime(ln['date']), f_date)
                    ws.write(row, 5, ln['narration'], f_txt)
                    ws.write_number(row, 6, ln['amount'], f_num)
                    ws.write_number(row, 7, ln['applied'], f_num)
                    ws.write_number(row, 8, ln['unpaid'], f_num)
                    if ln['age'] is None:
                        ws.write_blank(row, 9, None, f_center)
                    else:
                        ws.write_number(row, 9, ln['age'], f_center)
                    ws.write(row, 10, ln['status'], f_center)
                    row += 1
        g = data['grand']
        ws.write(row, 0, 'TOTAL', f_tot)
        ws.write(row, 1, 'Invoices: %s' % g['count'], f_tot)
        ws.write_number(row, 2, g['unpaid'], f_tot_num)
        ws.write_number(row, 3, g['count'], f_tot_c)
        ws.write(row, 4, '', f_tot)
        ws.write(row, 5, 'Closing Bal (GL): %s' % '{:,.0f}'.format(g['gl']), f_tot)
        ws.write_number(row, 6, g['amount'], f_tot_num)
        ws.write_number(row, 7, g['applied'], f_tot_num)
        ws.write_number(row, 8, g['unpaid'], f_tot_num)
        ws.write(row, 9, '', f_tot)
        ws.write(row, 10, '', f_tot)
        finish(ws, first_table_row)

        # ---- summary sheet: one line per customer, buckets side by side
        ws = wb.add_worksheet('Summary')
        heads = [('Sr.', 5), ('Customer', 32)] + [(label, 13) for _k, label in data['bucket_heads']] \
            + [('Total Unpaid', 14), ('GL Balance', 14)]
        for col, (_t, width) in enumerate(heads):
            ws.set_column(col, col, width)
        row = header(ws, 'AGEING SUMMARY', len(heads) - 1)
        ws.set_row(row, 26)
        for col, (title, _w) in enumerate(heads):
            ws.write(row, col, title, f_head)
        ws.freeze_panes(row + 1, 0)
        first_table_row = row
        row += 1
        for i, cust in enumerate(data['customers'], start=1):
            ws.write_number(row, 0, i, f_center)
            ws.write(row, 1, cust['partner'].name, f_txt)
            col = 2
            for key, _label in data['bucket_heads']:
                ws.write_number(row, col, cust['sums'][key], f_num)
                col += 1
            ws.write_number(row, col, cust['unpaid'], f_num)
            ws.write_number(row, col + 1, cust['gl_balance'], f_num)
            row += 1
        ws.merge_range(row, 0, row, 1, 'TOTAL', f_tot_c)
        col = 2
        for key, _label in data['bucket_heads']:
            ws.write_number(row, col, g[key], f_tot_num)
            col += 1
        ws.write_number(row, col, g['unpaid'], f_tot_num)
        ws.write_number(row, col + 1, g['gl'], f_tot_num)
        finish(ws, first_table_row)

        wb.close()
        return buf.getvalue()
