import frappe
from frappe.utils import getdate, flt, date_diff

def get_warehouse_workload(from_date, to_date):
    rows = frappe.get_all("Rental Reservation", filters={"docstatus": 1, "status": ["in", ["Soft Hold", "Confirmed", "Dispatched", "Partially Returned"]]}, fields=["name", "customer", "status", "load_out_datetime", "show_end_datetime", "total_prep_mins", "total_checkin_mins"])
    f_dt, t_dt = getdate(from_date), getdate(to_date)
    daily = {}
    for r in rows:
        if r.load_out_datetime:
            d = getdate(r.load_out_datetime)
            if f_dt <= d <= t_dt:
                b = daily.setdefault(str(d), {"date": str(d), "prep_mins": 0.0, "checkin_mins": 0.0, "jobs": 0})
                b["prep_mins"] += flt(r.total_prep_mins); b["jobs"] += 1
        if r.show_end_datetime:
            d = getdate(r.show_end_datetime)
            if f_dt <= d <= t_dt:
                b = daily.setdefault(str(d), {"date": str(d), "prep_mins": 0.0, "checkin_mins": 0.0, "jobs": 0})
                b["checkin_mins"] += flt(r.total_checkin_mins); b["jobs"] += 1
    return sorted(daily.values(), key=lambda x: x["date"])

def get_fleet_utilization(from_date, to_date):
    window_days = max(1, date_diff(to_date, from_date) + 1)
    items = frappe.get_all("Item", filters={"is_rental_item": 1, "disabled": 0}, fields=["name", "item_name", "default_daily_rate"])
    out = []
    for it in items:
        booked_days = flt(frappe.db.sql("SELECT COALESCE(SUM(rri.qty * GREATEST(1, DATEDIFF(rr.show_end_datetime, rr.load_out_datetime))), 0) FROM `tabRental Reservation Item` rri INNER JOIN `tabRental Reservation` rr ON rr.name=rri.parent WHERE rr.docstatus=1 AND rr.status!='Cancelled' AND rri.item_code=%s AND DATE(rr.load_out_datetime)<=%s AND DATE(rr.show_end_datetime)>=%s", (it.name, to_date, from_date))[0][0])
        fleet = flt(frappe.db.sql("SELECT COALESCE(SUM(actual_qty), 0) FROM `tabBin` WHERE item_code=%s", (it.name,))[0][0])
        cap_days = max(1.0, fleet * window_days)
        out.append({"item_code": it.name, "item_name": it.item_name, "fleet_qty": fleet, "unit_days_booked": booked_days, "utilization_pct": round((booked_days / cap_days) * 100.0, 1) if fleet > 0 else 0.0})
    return out
