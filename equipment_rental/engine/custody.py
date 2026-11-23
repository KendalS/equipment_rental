import secrets, frappe
from frappe.utils import now_datetime, flt

def acknowledge_instructions(reservation_name):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    doc.db_set({"instructions_acknowledged_by": frappe.session.user, "instructions_acknowledged_at": now_datetime()})
    return {"status": "acknowledged", "by": frappe.session.user}

def dispatch_reservation(reservation_name, client_signed_by=None, client_signature=None, unattended_drop_photo=None, bypass_payment=False):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    if doc.docstatus != 1 or doc.status not in ("Confirmed", "Soft Hold"):
        frappe.throw(f"Cannot dispatch reservation in status {doc.status}.")
    if doc.delivery_instructions and not doc.instructions_acknowledged_by:
        frappe.throw("Delivery & Site Access Instructions must be acknowledged before dispatch.")
    if not doc.payment_cleared and not bypass_payment:
        credit = flt(frappe.db.get_value("Customer Credit Limit", {"parent": doc.customer}, "credit_limit"))
        if credit <= 0:
            frappe.throw("Payment is not cleared and customer has no approved credit limit.")
    settings = frappe.get_single("Rental Settings")
    company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    se = frappe.new_doc("Stock Entry")
    se.update({"stock_entry_type": "Material Transfer", "company": company, "remarks": f"Rental Dispatch {doc.name}"})
    for row in doc.items:
        qty = flt(row.qty) - flt(row.sub_hired_qty)
        if qty > 0:
            se.append("items", {"item_code": row.item_code, "s_warehouse": settings.default_rental_warehouse, "t_warehouse": settings.on_hire_warehouse, "qty": qty, "cost_center": doc.event_code})
    if se.items:
        se.insert(ignore_permissions=True); se.submit()
    updates = {"status": "Dispatched"}
    if client_signed_by or client_signature:
        updates.update({"client_signed_by": client_signed_by, "client_signature": client_signature, "client_signed_at": now_datetime()})
    if unattended_drop_photo:
        updates["unattended_drop_photo"] = unattended_drop_photo
    doc.db_set(updates)
    return {"reservation": doc.name, "status": "Dispatched", "stock_entry": se.name if se.items else None}

def return_reservation(reservation_name, return_lines):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    settings = frappe.get_single("Rental Settings")
    company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    se = frappe.new_doc("Stock Entry")
    se.update({"stock_entry_type": "Material Transfer", "company": company, "remarks": f"Rental Return {doc.name}"})
    by_item = {x["item_code"]: x for x in return_lines}
    all_done = True
    for row in doc.items:
        line = by_item.get(row.item_code, {})
        good, dmg = flt(line.get("good_qty")), flt(line.get("damaged_qty"))
        owned_cap = max(0.0, flt(row.qty) - flt(row.sub_hired_qty) - flt(row.returned_qty) - flt(row.damaged_qty))
        stock_dmg = min(dmg, owned_cap)
        stock_good = min(good, max(0.0, owned_cap - stock_dmg))
        if stock_good > 0:
            se.append("items", {"item_code": row.item_code, "s_warehouse": settings.on_hire_warehouse, "t_warehouse": settings.default_rental_warehouse, "qty": stock_good, "cost_center": doc.event_code})
        if stock_dmg > 0:
            se.append("items", {"item_code": row.item_code, "s_warehouse": settings.on_hire_warehouse, "t_warehouse": settings.quarantine_warehouse, "qty": stock_dmg, "cost_center": doc.event_code})
        if False and good > 0:
            se.append("items", {"item_code": row.item_code, "s_warehouse": settings.on_hire_warehouse, "t_warehouse": settings.default_rental_warehouse, "qty": good, "cost_center": doc.event_code})
        if dmg > 0:
            se.append("items", {"item_code": row.item_code, "s_warehouse": settings.on_hire_warehouse, "t_warehouse": settings.quarantine_warehouse, "qty": dmg, "cost_center": doc.event_code})
        row.returned_qty = flt(row.returned_qty) + good
        row.damaged_qty = flt(row.damaged_qty) + dmg
        row.outstanding_qty = max(0.0, flt(row.qty) - row.returned_qty - row.damaged_qty)
        if row.outstanding_qty > 0:
            all_done = False
    if se.items:
        se.insert(ignore_permissions=True); se.submit()
    doc.status = "Returned" if all_done else "Partially Returned"
    if all_done and not doc.feedback_token:
        doc.feedback_token = secrets.token_urlsafe(16)
    doc.save(ignore_permissions=True)
    return {"reservation": doc.name, "status": doc.status, "stock_entry": se.name if se.items else None, "feedback_token": doc.feedback_token}
