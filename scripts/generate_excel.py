#!/usr/bin/env python3
"""Generate Excel report from Shopee + 1688 sourcing JSON data."""
import json, os, argparse
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

def generate_excel(data, output_path, title="Shopee × 1688 选品调研", subtitle=""):
    wb = Workbook()
    ws = wb.active
    ws.title = "选品调研"

    blue = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    green = PatternFill(start_color="548235", end_color="548235", fill_type="solid")
    lblue = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
    border = Border(left=Side('thin'), right=Side('thin'), top=Side('thin'), bottom=Side('thin'))
    white_bold = Font(bold=True, color="FFFFFF", size=11)
    white_sm = Font(bold=True, color="FFFFFF", size=9)
    link_font = Font(size=9, color="0563C1", underline='single')

    # Title
    ws.merge_cells('A1:O1')
    ws['A1'] = title
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].alignment = Alignment(horizontal='center')
    if subtitle:
        ws.merge_cells('A2:O2')
        ws['A2'] = subtitle
        ws['A2'].font = Font(size=10, color="666666")
        ws['A2'].alignment = Alignment(horizontal='center')

    row = 4
    for item in data:
        matches = item.get('1688_matches', [])

        # Header row
        ws.merge_cells(f'A{row}:O{row}')
        label = f"#{item['rank']} | {item.get('name', item.get('shopee_name', 'Product'))}"
        ws[f'A{row}'] = label
        ws[f'A{row}'].font = white_bold
        ws[f'A{row}'].fill = blue
        ws.row_dimensions[row].height = 25
        row += 1

        # Shopee info (left)
        info_fields = [
            ('价格', item.get('price_twd', item.get('shopee_price_twd', 'N/A'))),
            ('月销量', item.get('monthly_sales', item.get('shopee_monthly_sales', 'N/A'))),
            ('总销量', item.get('total_sales', item.get('shopee_total_sales', 'N/A'))),
            ('评分', item.get('rating', item.get('shopee_rating', 'N/A'))),
            ('店铺', item.get('store', item.get('shopee_store', 'N/A'))),
        ]
        for i, (k, v) in enumerate(info_fields):
            ws[f'A{row+i}'] = k
            ws[f'A{row+i}'].font = Font(bold=True, size=9)
            ws[f'A{row+i}'].fill = lblue
            ws.merge_cells(f'B{row+i}:C{row+i}')
            ws[f'B{row+i}'] = str(v)
            ws[f'B{row+i}'].font = Font(size=9)

        # 1688 header
        ws.merge_cells(f'E{row}:O{row}')
        ws[f'E{row}'] = '1688 同款推荐（以图搜图）'
        ws[f'E{row}'].font = white_sm
        ws[f'E{row}'].fill = green
        row += 1

        # 1688 column headers
        cols = [('E','排名'),('F','商品名称'),('G','价格(¥)'),('H','供应商'),('I','工厂'),
               ('J','90天销量'),('K','起批量'),('L','1688链接'),('M','商品图片')]
        for col, h in cols:
            ws[f'{col}{row}'] = h
            ws[f'{col}{row}'].font = white_sm
            ws[f'{col}{row}'].fill = green
        row += 1

        if not matches:
            ws.merge_cells(f'E{row}:M{row}')
            ws[f'E{row}'] = '暂无相关同款'
            ws[f'E{row}'].font = Font(italic=True, color="999999", size=9)
            row += 1
        else:
            for idx, m in enumerate(matches):
                ws[f'E{row}'] = idx + 1
                ws[f'E{row}'].alignment = Alignment(horizontal='center')

                ws[f'F{row}'] = m.get('title', '')[:60]
                link = m.get('link', '')
                if link:
                    ws[f'F{row}'].hyperlink = link
                    ws[f'F{row}'].font = link_font

                ws[f'G{row}'] = '¥' + str(m.get('price', ''))
                ws[f'H{row}'] = m.get('supplier', '')
                ws[f'I{row}'] = '✅ 源头工厂' if m.get('isFactory') else ''
                ws[f'J{row}'] = m.get('salesNum', 0)
                ws[f'K{row}'] = m.get('minOrder', '')

                ws[f'L{row}'] = link
                if link:
                    ws[f'L{row}'].hyperlink = link
                    ws[f'L{row}'].font = link_font

                img = m.get('image', '')
                ws[f'M{row}'] = img[:80] + '...' if len(img) > 80 else img
                if img:
                    ws[f'M{row}'].hyperlink = img

                for col, _ in cols:
                    ws[f'{col}{row}'].border = border
                ws.row_dimensions[row].height = 40
                row += 1

        row += 1

    widths = {'A':8,'B':10,'C':10,'D':2,'E':5,'F':45,'G':8,'H':22,'I':10,'J':10,'K':10,'L':40,'M':50}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w

    wb.save(output_path)
    print(f"✅ Excel saved: {output_path}")

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Generate Excel from Shopee+1688 data')
    parser.add_argument('--input', required=True, help='Input JSON file')
    parser.add_argument('--output', default='report.xlsx', help='Output Excel file')
    parser.add_argument('--title', default='Shopee × 1688 选品调研')
    parser.add_argument('--subtitle', default='')
    args = parser.parse_args()

    with open(args.input) as f:
        data = json.load(f)
    generate_excel(data, args.output, args.title, args.subtitle)
