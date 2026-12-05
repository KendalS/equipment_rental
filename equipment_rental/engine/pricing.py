import math, frappe
from frappe.utils import get_datetime, flt

def calculate_billable_days(load_out_dt, show_end_dt, grace_period_hours=None):
    if not load_out_dt or not show_end_dt:
        return 1
    if grace_period_hours is None:
        grace_period_hours = flt(frappe.db.get_single_value("Rental Settings", "grace_period_hours") or 1.0)
    elapsed_hours = max(0.0, (get_datetime(show_end_dt) - get_datetime(load_out_dt)).total_seconds() / 3600.0)
    return max(1, math.ceil(max(0.0, elapsed_hours - flt(grace_period_hours)) / 24.0))

def calculate_rental_rate(item_code, billable_days, daily_rate=None, weekly_rate=None):
    settings = frappe.get_single("Rental Settings")
    if daily_rate is None:
        daily_rate = flt(frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": settings.daily_price_list}, "price_list_rate") or frappe.db.get_value("Item", item_code, "default_daily_rate") or 0.0)
    if weekly_rate is None:
        weekly_rate = flt(frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": settings.weekly_price_list}, "price_list_rate") or frappe.db.get_value("Item", item_code, "default_weekly_rate") or 0.0)
    days = max(1, int(billable_days))
    weeks, rem_days = divmod(days, 7)
    if weekly_rate > 0:
        rem_charge = min(rem_days * daily_rate, weekly_rate)
        unit_rate = (weeks * weekly_rate) + rem_charge
        capped = rem_days > 0 and (rem_days * daily_rate) >= weekly_rate
    else:
        unit_rate, capped = days * daily_rate, False
    parts = ([f"{weeks} Wk" if weeks == 1 else f"{weeks} Wks"] if weeks else []) + ([f"{rem_days} Day" if rem_days == 1 else f"{rem_days} Days"] if rem_days else [])
    breakdown = (" + ".join(parts) or "1 Day") + (" (Weekly Cap Applied)" if capped else "")
    return {"billable_days": days, "daily_rate": daily_rate, "weekly_rate": weekly_rate, "unit_rate": flt(unit_rate), "breakdown": breakdown}
