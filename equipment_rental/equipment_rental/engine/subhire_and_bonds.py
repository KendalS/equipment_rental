import frappe
from frappe.utils import today, flt

def create_subhire_po(reservation_name, item_code, supplier, qty, rate=0.0, is_special_subhire=False):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    settings = frappe.get_single("Rental Settings")
    po = frappe.new_doc("Purchase Order")
    po.update({"supplier": supplier, "company": company, "schedule_date": doc.load_out_datetime.date() if doc.load_out_datetime else today(), "cost_center": doc.event_code, "remarks": f"Sub-Hire for {doc.name}"})
    po_item = settings.special_subhire_item if (is_special_subhire and settings.special_subhire_item) else item_code
    po.append("items", {"item_code": po_item, "qty": flt(qty), "rate": flt(rate), "schedule_date": po.schedule_date, "cost_center": doc.event_code, "description": f"Sub-hire {item_code} for {doc.name}"})
    po.insert(ignore_permissions=True)
    for row in doc.items:
        if row.item_code == item_code:
            row.shortage_action = "Sub-Hire from Supplier"
            row.sub_hired_qty = flt(row.sub_hired_qty) + flt(qty)
            row.is_special_subhire = 1 if is_special_subhire else 0
            row.subhire_supplier = supplier
            row.subhire_po = po.name
    doc.save(ignore_permissions=True)
    return {"status": "created", "purchase_order": po.name, "sub_hired_qty": flt(qty)}

def create_security_bond_invoice(reservation_name, hire_subtotal=0.0):
    settings = frappe.get_single("Rental Settings")
    if not settings.enable_security_bonds or not settings.security_bond_item:
        return {"status": "disabled"}
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    if frappe.db.get_value("Customer", doc.customer, "exempt_from_security_bond"):
        return {"status": "exempt"}
    val = flt(settings.default_bond_value)
    bond_amt = (flt(hire_subtotal) * (val / 100.0)) if settings.bond_calculation_mode == "Percentage of Hire" else val
    if bond_amt <= 0:
        return {"status": "zero_amount"}
    company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    si = frappe.new_doc("Sales Invoice")
    si.update({"customer": doc.customer, "company": company, "cost_center": doc.event_code, "remarks": f"Refundable Security Bond for {doc.name}"})
    si.append("items", {"item_code": settings.security_bond_item, "qty": 1, "rate": bond_amt, "cost_center": doc.event_code})
    si.insert(ignore_permissions=True)
    return {"status": "created", "sales_invoice": si.name, "bond_amount": bond_amt}
