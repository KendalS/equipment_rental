import frappe

def after_install():
    co = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    abbr = frappe.db.get_value("Company", co, "abbr") if co else ""
    cur = frappe.db.get_default("currency") or "AUD"
    s = frappe.get_single("Rental Settings")
    for pl in ("Rental - Daily", "Rental - Weekly"):
        if not frappe.db.exists("Price List", pl):
            frappe.get_doc({"doctype": "Price List", "price_list_name": pl, "currency": cur, "selling": 1, "enabled": 1}).insert(ignore_permissions=True)
    if co:
        pwh = frappe.db.get_value("Warehouse", {"company": co, "is_group": 1}, "name")
        for k, b in (("default_rental_warehouse", "Rental - Available"), ("on_hire_warehouse", "Rental - On Hire"), ("quarantine_warehouse", "Rental - Quarantine & Repair")):
            w = f"{b} - {abbr}" if abbr else b
            if not frappe.db.exists("Warehouse", w):
                w = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": b, "company": co, "parent_warehouse": pwh}).insert(ignore_permissions=True).name
            if not s.get(k): s.set(k, w)
        rcc = frappe.db.get_value("Cost Center", {"company": co, "is_group": 1}, "name")
        cc = f"Rental Events - {abbr}" if abbr else "Rental Events"
        if not frappe.db.exists("Cost Center", cc) and rcc:
            cc = frappe.get_doc({"doctype": "Cost Center", "cost_center_name": "Rental Events", "company": co, "parent_cost_center": rcc, "is_group": 1}).insert(ignore_permissions=True).name
        if frappe.db.exists("Cost Center", cc) and not s.event_cost_center_group: s.event_cost_center_group = cc
        for k, rtype, aname in (("security_bond_liability_account", "Liability", "Customer Security Bonds Held"), ("bond_forfeiture_income_account", "Income", "Rental Damage & Late Fee Recovery")):
            pacc = frappe.db.get_value("Account", {"company": co, "root_type": rtype, "is_group": 1}, "name")
            acc = f"{aname} - {abbr}" if abbr else aname
            if not frappe.db.exists("Account", acc) and pacc:
                acc = frappe.get_doc({"doctype": "Account", "account_name": aname, "company": co, "parent_account": pacc}).insert(ignore_permissions=True).name
            if frappe.db.exists("Account", acc) and not s.get(k): s.set(k, acc)
    ig = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or "All Item Groups"
    uom = "Unit" if frappe.db.exists("UOM", "Unit") else (frappe.db.get_value("UOM", {}, "name") or "Nos")
    for k, code, nm in (("weekday_transport_item", "Rent-Transport-Weekday", "Rental Transport - Weekday"), ("weekend_transport_item", "Rent-Transport-Weekend", "Rental Transport - Weekend"), ("security_bond_item", "2200-BOND-DEP", "Refundable Security Bond (0% GST)")):
        if not frappe.db.exists("Item", code):
            frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": nm, "item_group": ig, "stock_uom": uom, "is_stock_item": 0}).insert(ignore_permissions=True)
        if not s.get(k): s.set(k, code)
    if not s.daily_price_list: s.daily_price_list = "Rental - Daily"
    if not s.weekly_price_list: s.weekly_price_list = "Rental - Weekly"
    if not s.transport_alert_days: s.transport_alert_days = 7
    s.save(ignore_permissions=True)
    frappe.db.commit()
