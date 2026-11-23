import frappe

def after_install():
    ensure_price_lists()
    ensure_warehouses()
    frappe.db.commit()

def ensure_price_lists():
    currency = frappe.db.get_default("currency") or "AUD"
    for pl_name in ("Rental - Daily", "Rental - Weekly"):
        if not frappe.db.exists("Price List", pl_name):
            frappe.get_doc({
                "doctype": "Price List",
                "price_list_name": pl_name,
                "currency": currency,
                "selling": 1,
                "enabled": 1,
            }).insert(ignore_permissions=True)

def ensure_warehouses():
    company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
    if not company:
        return
    abbr = frappe.db.get_value("Company", company, "abbr")
    parent_wh = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1}, "name")
    created = {}
    for key, base_name in (
        ("default_rental_warehouse", "Rental - Available"),
        ("on_hire_warehouse", "Rental - On Hire"),
        ("quarantine_warehouse", "Rental - Quarantine & Repair"),
    ):
        wh_name = f"{base_name} - {abbr}" if abbr else base_name
        if not frappe.db.exists("Warehouse", wh_name):
            doc = frappe.get_doc({
                "doctype": "Warehouse",
                "warehouse_name": base_name,
                "company": company,
                "parent_warehouse": parent_wh,
            })
            doc.insert(ignore_permissions=True)
            wh_name = doc.name
        created[key] = wh_name
    settings = frappe.get_single("Rental Settings")
    for k, v in created.items():
        if not settings.get(k):
            settings.set(k, v)
    if not settings.daily_price_list:
        settings.daily_price_list = "Rental - Daily"
    if not settings.weekly_price_list:
        settings.weekly_price_list = "Rental - Weekly"
    settings.save(ignore_permissions=True)
