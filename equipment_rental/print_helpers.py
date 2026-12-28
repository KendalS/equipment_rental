import io, base64, frappe
from frappe.utils import today, add_days

def make_qr_data_uri(text):
    try:
        import qrcode
        img = qrcode.make(text or "https://google.com")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""

@frappe.whitelist()
def get_or_create_reservation_invoice(reservation_name, create_if_missing=0):
    res = frappe.get_doc("Rental Reservation", reservation_name)
    if not res.sales_order:
        return {"status": "no_so"}
    inv = frappe.db.get_value("Sales Invoice Item", {"sales_order": res.sales_order, "docstatus": ["<", 2]}, "parent")
    if inv:
        return {"status": "ok", "invoice": inv}
    if not int(create_if_missing or 0):
        return {"status": "missing", "sales_order": res.sales_order}
    from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice
    si = make_sales_invoice(res.sales_order)
    si.due_date = add_days(today(), 7)
    si.insert(ignore_permissions=True)
    return {"status": "ok", "invoice": si.name}
