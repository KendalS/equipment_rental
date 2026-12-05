import frappe
from frappe.utils import flt
def sync_rental_item_prices(doc, method=None):
    if not doc.get("is_rental_item"): return
    settings = frappe.get_single("Rental Settings")
    currency = frappe.db.get_default("currency") or "AUD"
    for pl, fn in ((settings.daily_price_list, "default_daily_rate"), (settings.weekly_price_list, "default_weekly_rate")):
        if not pl: continue
        rate = flt(doc.get(fn))
        ex = frappe.db.get_value("Item Price", {"item_code": doc.name, "price_list": pl}, "name")
        if ex: frappe.db.set_value("Item Price", ex, "price_list_rate", rate)
        elif rate > 0: frappe.get_doc({"doctype": "Item Price", "item_code": doc.name, "price_list": pl, "currency": currency, "price_list_rate": rate}).insert(ignore_permissions=True)
