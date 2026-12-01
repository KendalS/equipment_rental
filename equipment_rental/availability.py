import frappe
from frappe.utils import get_datetime, add_to_date, now_datetime

BLOCKING = ("Confirmed", "Pre-Staged", "Dispatched", "Partially Returned", "Overdue")

def _cfg():
    wh, buf = "Rental - Available - MRT", 2.0
    if frappe.db.exists("DocType", "Rental Settings"):
        s = frappe.get_cached_doc("Rental Settings")
        wh = getattr(s, "rental_fleet_warehouse", None) or wh
        buf = float(getattr(s, "default_turnaround_hours", None) or 2.0)
    if not frappe.db.exists("Warehouse", wh):
        wh = frappe.db.get_value("Warehouse", {"warehouse_name": ["like", "%Rental Fleet%"], "is_group": 0}, "name") or wh
    return wh, buf

def get_item_availability(item_code, start_dt, end_dt, exclude_reservation=None, buffer_hours=None):
    wh, def_buf = _cfg()
    buf = float(def_buf if buffer_hours is None else buffer_hours)
    s_dt, e_dt = add_to_date(get_datetime(start_dt), hours=-buf), add_to_date(get_datetime(end_dt), hours=buf)
    fleet = float(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": wh}, "actual_qty") or 0.0)
    excl = "AND rr.name != %s" if exclude_reservation else ""
    args = [item_code, e_dt, s_dt] + ([exclude_reservation] if exclude_reservation else [])
    hard = float(frappe.db.sql(f"SELECT COALESCE(SUM(GREATEST((rri.qty - COALESCE(rri.subhire_qty,0)) - COALESCE(rri.returned_qty,0),0)),0) FROM `tabRental Reservation Item` rri JOIN `tabRental Reservation` rr ON rr.name=rri.parent WHERE rri.item_code=%s AND rr.docstatus<2 AND rr.status IN {BLOCKING} AND rr.load_out_datetime<=%s AND rr.show_end_datetime>=%s {excl}", args)[0][0] or 0)
    soft = float(frappe.db.sql(f"SELECT COALESCE(SUM(rri.qty),0) FROM `tabRental Reservation Item` rri JOIN `tabRental Reservation` rr ON rr.name=rri.parent WHERE rri.item_code=%s AND rr.docstatus<2 AND rr.status='Quoted' AND rr.load_out_datetime<=%s AND rr.show_end_datetime>=%s {excl}", args)[0][0] or 0)
    return {"item_code": item_code, "fleet_warehouse": wh, "total_fleet": fleet, "hard_booked": hard, "soft_hold": soft, "available": max(fleet - hard, 0.0)}

@frappe.whitelist()
def check_availability(item_code, start_dt, end_dt, exclude_reservation=None):
    return get_item_availability(item_code, start_dt, end_dt, exclude_reservation)

def expire_stale_soft_holds():
    now = now_datetime()
    has_vt = "valid_till" in set(frappe.db.get_table_columns("Rental Reservation"))
    flt = {"status": "Quoted", "docstatus": ["<", 2], ("valid_till" if has_vt else "creation"): ["<", now if has_vt else add_to_date(now, hours=-48)]}
    for n in frappe.get_all("Rental Reservation", filters=flt, pluck="name"):
        frappe.db.set_value("Rental Reservation", n, "status", "Expired")
