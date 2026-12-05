import math, frappe
from frappe.utils import get_datetime, flt, today

def explode_items_to_components(items):
    expanded = []
    for row in items:
        item_code, qty = row.get("item_code"), flt(row.get("qty"))
        if not item_code or qty <= 0:
            continue
        bundle = frappe.db.get_value("Product Bundle", {"new_item_code": item_code, "disabled": 0}, "name")
        if bundle:
            for b in frappe.get_all("Product Bundle Item", filters={"parent": bundle}, fields=["item_code", "qty"]):
                expanded.append({"item_code": b.item_code, "qty": qty * flt(b.qty), "source_bundle": bundle})
        else:
            expanded.append({"item_code": item_code, "qty": qty, "source_bundle": None})
    return expanded

def get_available_qty(item_code, start_dt, end_dt):
    settings = frappe.get_single("Rental Settings")
    start, end = get_datetime(start_dt), get_datetime(end_dt)
    wh_list = [w for w in (settings.default_rental_warehouse, settings.on_hire_warehouse) if w]
    physical_fleet = flt(frappe.db.sql("SELECT COALESCE(SUM(actual_qty), 0) FROM `tabBin` WHERE item_code=%s AND warehouse IN %s", (item_code, tuple(wh_list)))[0][0]) if wh_list else 0.0
    safety_pct = flt(frappe.db.get_value("Item", item_code, "safety_buffer_pct") or 0.0) / 100.0
    bookable_cap = math.floor(physical_fleet * max(0.0, 1.0 - safety_pct))
    hard = frappe.db.sql("SELECT COALESCE(SUM(GREATEST(0, rri.qty - rri.returned_qty - rri.damaged_qty)), 0) AS active_qty, COALESCE(SUM(rri.sub_hired_qty), 0) AS subhired_qty FROM `tabRental Reservation Item` rri INNER JOIN `tabRental Reservation` rr ON rr.name = rri.parent WHERE rr.docstatus=1 AND rr.status IN ('Confirmed','Dispatched','Partially Returned') AND rri.item_code=%s AND rr.load_out_datetime < %s AND rr.ready_again_datetime > %s", (item_code, end, start), as_dict=True)[0]
    soft_qty = flt(frappe.db.sql("SELECT COALESCE(SUM(rri.qty), 0) FROM `tabRental Reservation Item` rri INNER JOIN `tabRental Reservation` rr ON rr.name = rri.parent WHERE rr.docstatus=1 AND rr.status='Soft Hold' AND (rr.valid_until >= %s OR rr.valid_until IS NULL) AND rri.item_code=%s AND rr.load_out_datetime < %s AND rr.ready_again_datetime > %s", (today(), item_code, end, start))[0][0])
    return {"item_code": item_code, "physical_fleet": physical_fleet, "bookable_cap": bookable_cap, "hard_reserved": flt(hard.active_qty), "sub_hired_topup": flt(hard.subhired_qty), "confirmed_available": bookable_cap - flt(hard.active_qty) + flt(hard.subhired_qty), "soft_hold_qty": soft_qty}
