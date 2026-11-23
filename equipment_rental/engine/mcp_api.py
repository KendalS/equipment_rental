import frappe
from frappe.utils import add_days, today, getdate, flt
from equipment_rental.engine.availability import explode_items_to_components, get_available_qty

def create_soft_hold_quotation(customer, load_out_datetime, show_end_datetime, items, idempotency_key=None, booking_source="AI Agent / MCP", event_code=None, delivery_instructions=None):
    if idempotency_key:
        existing = frappe.db.get_value("Quotation", {"idempotency_key": idempotency_key, "docstatus": ["<", 2]}, "name")
        if existing:
            q = frappe.get_doc("Quotation", existing)
            return {"status": "idempotent_hit", "quotation": q.name, "rental_reservation": q.rental_reservation, "grand_total": q.grand_total}
    company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    settings = frappe.get_single("Rental Settings")
    q = frappe.new_doc("Quotation")
    q.update({"quotation_to": "Customer", "party_name": customer, "company": company, "transaction_date": today(), "valid_till": add_days(today(), settings.get('soft_hold_expiry_days') or 7), "is_rental_booking": 1, "booking_source": booking_source, "idempotency_key": idempotency_key, "event_code": event_code, "load_out_datetime": load_out_datetime, "show_end_datetime": show_end_datetime, "delivery_instructions": delivery_instructions})
    for row in items:
        q.append("items", {"item_code": row["item_code"], "qty": flt(row["qty"]), "warehouse": settings.default_rental_warehouse})
    q.insert(ignore_permissions=True); q.submit(); q.reload()
    shortages = []
    for comp in explode_items_to_components(items):
        avail = get_available_qty(comp["item_code"], load_out_datetime, show_end_datetime)
        if flt(avail["confirmed_available"]) < 0:
            shortages.append({"item_code": comp["item_code"], "deficit": abs(flt(avail["confirmed_available"]))})
    return {"status": "created", "quotation": q.name, "rental_reservation": q.rental_reservation, "billable_days": q.billable_days, "grand_total": q.grand_total, "shortages": shortages}
