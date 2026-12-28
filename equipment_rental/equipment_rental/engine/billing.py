import math, frappe
from frappe.utils import now_datetime, get_datetime, flt
from equipment_rental.engine.pricing import calculate_rental_rate

def generate_settlement_invoice(reservation_name, actual_return_dt=None):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    settings = frappe.get_single("Rental Settings")
    company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    ret_dt = get_datetime(actual_return_dt) if actual_return_dt else now_datetime()
    si = frappe.new_doc("Sales Invoice")
    si.update({"customer": doc.customer, "company": company, "cost_center": doc.event_code, "remarks": f"Rental Settlement for {doc.name}"})

    crew_mult = 2.0 if doc.delivery_crew_size == "2 Persons" else 1.0
    man_rate = flt(settings.hourly_logistics_man_rate)
    if flt(doc.delivery_roundtrip_hours) > 0 and settings.delivery_item and man_rate > 0:
        si.append("items", {"item_code": settings.delivery_item, "qty": flt(doc.delivery_roundtrip_hours) * crew_mult, "rate": man_rate, "cost_center": doc.event_code})
    if flt(doc.pickup_roundtrip_hours) > 0 and settings.pickup_item and man_rate > 0:
        si.append("items", {"item_code": settings.pickup_item, "qty": flt(doc.pickup_roundtrip_hours) * crew_mult, "rate": man_rate, "cost_center": doc.event_code})

    grace = flt(settings.grace_period_hours or 1.0)
    late_hrs = max(0.0, (ret_dt - get_datetime(doc.show_end_datetime)).total_seconds() / 3600.0 - grace)
    late_days = math.ceil(late_hrs / 24.0) if late_hrs > 0 else 0
    for row in doc.items:
        if late_days > 0:
            overage_rate = calculate_rental_rate(row.item_code, late_days)["unit_rate"]
            si.append("items", {"item_code": row.item_code, "qty": flt(row.qty), "rate": overage_rate, "description": f"Late Return Overage ({late_days} day(s))", "cost_center": doc.event_code})
        if flt(row.damaged_qty) > 0:
            dmg_rate = flt(frappe.db.get_value("Item", row.item_code, "valuation_rate") or frappe.db.get_value("Item", row.item_code, "standard_rate") or 0)
            si.append("items", {"item_code": row.item_code, "qty": flt(row.damaged_qty), "rate": dmg_rate, "description": f"Damaged / Quarantined Equipment ({row.damaged_qty} units)", "cost_center": doc.event_code})

    if not si.items:
        return {"status": "no_extra_charges", "message": "No unbilled logistics, late overage, or damage charges found."}
    si.insert(ignore_permissions=True)
    return {"status": "created", "sales_invoice": si.name, "grand_total": si.grand_total}
