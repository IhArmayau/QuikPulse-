import os
from fpdf import FPDF
from app.models import Invoice
from app.extensions import db
from flask import current_app

class PDF(FPDF):
    def header(self):
        # You can add your SaaS logo here
        self.set_font('Arial', 'B', 20)
        self.cell(0, 10, 'INVOICE', ln=True, align='C')
        self.ln(10)

def generate_invoice_pdf_task(invoice_id):
    # We need the app context to talk to the database
    from run import app
    with app.app_context():
        invoice = Invoice.query.get(invoice_id)
        if not invoice:
            return False

        pdf = PDF()
        pdf.add_page()
        
        # Business Details
        pdf.set_font('Arial', 'B', 12)
        pdf.cell(0, 10, f"Client: {invoice.customer.name}", ln=True)
        pdf.set_font('Arial', '', 12)
        pdf.cell(0, 10, f"Invoice #: {invoice.id}", ln=True)
        pdf.cell(0, 10, f"Date: {invoice.date_created.strftime('%Y-%m-%d')}", ln=True)
        
        pdf.ln(10)
        
        # Table Header
        pdf.set_fill_color(200, 220, 255)
        pdf.cell(100, 10, 'Description', 1, 0, 'C', True)
        pdf.cell(40, 10, 'Amount', 1, 1, 'C', True)

        # Table Row
        pdf.cell(100, 10, f"Services/Goods for {invoice.customer.name}", 1)
        pdf.cell(40, 10, f"${invoice.total_amount}", 1, 1, 'R')

        # Save the file
        file_path = f"static/uploads/invoices/invoice_{invoice_id}.pdf"
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        pdf.output(file_path)
        
        print(f"Professional PDF saved to: {file_path}")
        return file_path
