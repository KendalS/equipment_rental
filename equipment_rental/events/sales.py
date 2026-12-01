import frappe
from frappe.utils import flt
from equipment_rental.engine.pricing import calculate_billable_days, calculate_rental_rate
from equipment_rental.engine.availability import explode_items_to_components, get_available_qty

def apply_rental_pricing_and_crew(doc, method=None):
    if not doc.get("is_rental_booking"): return
    if not doc.get("load_out_datetime") or not doc.get("show_end_datetime"):
        frappe.throw("Please enter both Load-Out Datetime and Show End Datetime for a Rental Booking.")
    days = calculate_billable_days(doc.load_out_datetime, doc.show_end_datetime)
    doc.billable_days, needs_two = days, False
    for row in doc.items:
        if not frappe.db.get_value("Item", row.item_code, "is_rental_item"): continue
        if frappe.db.get_value("Item", row.item_code, "requires_two_person_lift"): needs_two = True
        res = calculate_rental_rate(row.item_code, days)
        row.rental_daily_rate, row.rental_weekly_rate, row.rental_pricing_breakdown = res["daily_rate"], res["weekly_rate"], res["breakdown"]
        row.price_list_rate = row.rate = res["unit_rate"]
    if needs_two and doc.get("delivery_crew_size") != "2 Persons": doc.delivery_crew_size = "2 Persons"

def upsert_rental_reservation(doc, method=None):
    if not doc.get("is_rental_booking"): return
    settings = frappe.get_single("Rental Settings")
    if doc.doctype == "Quotation" and not settings.enable_quotation_soft_holds: return
    raw = [{"item_code": r.item_code, "qty": r.qty} for r in doc.items if frappe.db.get_value("Item", r.item_code, "is_rental_item")]
    if not raw: return
    customer = doc.party_name if doc.doctype == "Quotation" and doc.quotation_to == "Customer" else doc.get("customer")
    if not customer: return
    ex = frappe.db.get_value("Rental Reservation", {"quotation": (doc.name if doc.doctype == "Quotation" else None), "sales_order": (doc.name if doc.doctype == "Sales Order" else None), "reference_doctype": doc.doctype, "reference_name": doc.name, "docstatus": ["<", 2]}, "name")
    if ex:
        old = frappe.get_doc("Rental Reservation", ex)
        if old.docstatus == 1: old.cancel()
    res_doc = frappe.new_doc("Rental Reservation")
    res_doc.update({"customer": customer, "booking_source": doc.get("booking_source") or "Internal Desk", "event_code": doc.get("event_code"), "status": "Soft Hold" if doc.doctype == "Quotation" else "Confirmed", "load_out_datetime": doc.load_out_datetime, "show_end_datetime": doc.show_end_datetime, "valid_until": doc.get("valid_till") if doc.doctype == "Quotation" else None, "delivery_crew_size": doc.get("delivery_crew_size") or "1 Person", "delivery_roundtrip_hours": flt(doc.get("delivery_roundtrip_hours")), "pickup_roundtrip_hours": flt(doc.get("pickup_roundtrip_hours")), "requires_hired_truck": doc.get("requires_hired_truck") or 0, "ppe_required": doc.get("ppe_required") or 0, "delivery_instructions": doc.get("delivery_instructions"), "quotation": (doc.name if doc.doctype == "Quotation" else None), "sales_order": (doc.name if doc.doctype == "Sales Order" else None), "reference_doctype": doc.doctype, "reference_name": doc.name})
    warnings = []
    for comp in explode_items_to_components(raw):
        conf = flt(get_available_qty(comp["item_code"], doc.load_out_datetime, doc.show_end_datetime)["confirmed_available"])
        short = max(0.0, flt(comp["qty"]) - conf)
        if short > 0: warnings.append(f"{comp['item_code']}: requested {comp['qty']}, confirmed available {conf}")
        res_doc.append("items", {"item_code": comp["item_code"], "source_bundle": comp["source_bundle"], "qty": comp["qty"], "available_at_booking": conf, "shortage_qty": short})
    res_doc.insert(ignore_permissions=True); res_doc.submit()
    doc.db_set("rental_reservation", res_doc.name, update_modified=False)
    if warnings: frappe.msgprint("Advisory Fleet Shortage Warning:<br>" + "<br>".join(warnings), title="Rental Capacity Advisory", indicator="orange")

def cancel_rental_reservation(doc, method=None):
    ex = frappe.db.get_value("Rental Reservation", {"quotation": (doc.name if doc.doctype == "Quotation" else None), "sales_order": (doc.name if doc.doctype == "Sales Order" else None), "reference_doctype": doc.doctype, "reference_name": doc.name, "docstatus": 1}, "name")
    if ex:
        r = frappe.get_doc("Rental Reservation", ex); r.db_set("status", "Cancelled"); r.cancel()
