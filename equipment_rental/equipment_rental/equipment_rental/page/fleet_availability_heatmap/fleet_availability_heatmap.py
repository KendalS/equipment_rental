import frappe
from frappe.utils import getdate, add_days, get_datetime, flt
from datetime import datetime, time, timedelta

@frappe.whitelist()
def get_year_heatmap(year=None):
    today = getdate()
    if year:
        start = getdate(f"{int(year)}-01-01")
        end_date = getdate(f"{int(year)}-12-31")
    else:
        end_date = add_days(today, 300)
        start = add_days(end_date, -364)

    settings = frappe.get_single("Rental Settings")
    avail_wh = settings.get("default_rental_warehouse")
    on_hire_wh = settings.get("on_hire_warehouse")
    turnaround_hrs = flt(settings.get("default_turnaround_hours") or 0)
    rental_warehouses = list(w for w in (avail_wh, on_hire_wh) if w)

    items = frappe.get_all(
        "Item",
        filters={"is_rental_item": 1, "disabled": 0},
        fields=["name", "item_name", "heatmap_color"],
        order_by="item_name asc"
    )
    if not items:
        return {"start": str(start), "end": str(end_date), "items": list(), "bookings": list()}

    item_codes = list(i.name for i in items)
    fleet_map = {ic: 0.0 for ic in item_codes}
    if rental_warehouses:
        for b in frappe.get_all("Bin", filters={"item_code": ["in", item_codes], "warehouse": ["in", rental_warehouses]}, fields=["item_code", "actual_qty"]):
            fleet_map[b.item_code] = fleet_map.get(b.item_code, 0.0) + flt(b.actual_qty)

    for it in items:
        it["fleet_qty"] = fleet_map.get(it.name, 0.0)
        it["heatmap_color"] = it.heatmap_color or "#6e57d1"

    win_start_dt = datetime.combine(start, time.min)
    win_end_dt = datetime.combine(end_date, time.max)

    rows = frappe.db.sql("""
        SELECT rr.name, rr.customer, rr.event_code, rr.status, rr.load_out_datetime, rr.show_end_datetime, rr.ready_again_datetime, rri.item_code, rri.qty, rri.returned_qty
        FROM `tabRental Reservation` rr INNER JOIN `tabRental Reservation Item` rri ON rri.parent = rr.name
        WHERE rr.docstatus < 2 AND IFNULL(rr.status, 'Draft') NOT IN ('Cancelled', 'Closed', 'Completed', 'Returned')
          AND rr.load_out_datetime IS NOT NULL AND rr.load_out_datetime <= %s
          AND rri.item_code IN %s
    """, (win_end_dt, tuple(item_codes)), as_dict=True)

    bookings = list()
    for r in rows:
        s_dt = get_datetime(r.load_out_datetime)
        e_dt = get_datetime(r.ready_again_datetime) if r.ready_again_datetime else (get_datetime(r.show_end_datetime) + timedelta(hours=turnaround_hrs) if r.show_end_datetime else s_dt + timedelta(hours=24))
        if r.show_end_datetime and e_dt < get_datetime(r.show_end_datetime): e_dt = get_datetime(r.show_end_datetime) + timedelta(hours=turnaround_hrs)
        if e_dt < win_start_dt:
            continue
        net_qty = max(0.0, flt(r.qty) - flt(r.returned_qty))
        if net_qty > 0:
            bookings.append({
                "name": r.name,
                "customer": r.customer or "",
                "event_code": r.event_code or "",
                "status": r.status or "Draft",
                "item_code": r.item_code,
                "qty": net_qty,
                "start_date": str(s_dt.date()),
                "end_date": str(e_dt.date()),
                "load_out": str(s_dt)[:16],
                "ready_again": str(e_dt)[:16]
            })

    return {
        "start": str(start),
        "end": str(end_date),
        "items": items,
        "bookings": bookings
    }
