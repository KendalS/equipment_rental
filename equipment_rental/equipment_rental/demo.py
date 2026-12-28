import frappe
from frappe.utils import add_days, now_datetime, today

CUSTS = [
    "[DEMO] Harbourside Gala & Conferences",
    "[DEMO] Kensington Corporate Awards",
    "[DEMO] Rosehill Exhibition Group",
    "[DEMO] Chatswood Summit Centre",
]

ITEMS = [
    ("RNT-AV-MIX01", "[DEMO] Digital Mixing Console (32-Ch)", 450),
    ("RNT-AV-SPK02", "[DEMO] Active Line Array Speaker Pair", 380),
    ("RNT-EVT-MRQ01", "[DEMO] Clear-Span Marquee Pavilion (6m x 9m)", 1650),
    ("RNT-EVT-CHR01", "[DEMO] Bentwood Banquet Chair (Natural Oak)", 14),
]

@frappe.whitelist()
def seed_rental_demo_data():
    frappe.only_for(b"System Manager")
    purge_rental_demo_data(silent=True)

    b = now_datetime().replace(hour=0, minute=0, second=0, microsecond=0)
    co = frappe.defaults.get_global_default("company") or frappe.get_all("Company", limit=1, pluck="name")[0]
    wh = frappe.db.get_single_value("Rental Settings", "default_rental_warehouse") or frappe.get_all("Warehouse", filters={"is_group": 0, "company": co}, limit=1, pluck="name")[0]

    for c in CUSTS:
        if not frappe.db.exists("Customer", c):
            frappe.get_doc({"doctype": "Customer", "customer_name": c, "customer_type": "Company", "is_demo_data": 1}).insert(ignore_permissions=True)

    stock_rows = []
    for ic, iname, rate in ITEMS:
        if not frappe.db.exists("Item", ic):
            frappe.get_doc({"doctype": "Item", "item_code": ic, "item_name": iname, "item_group": "All Item Groups", "stock_uom": "Nos", "is_stock_item": 1, "standard_rate": rate, "default_daily_rate": rate, "is_demo_data": 1}).insert(ignore_permissions=True)
        stock_rows.append({"item_code": ic, "qty": 100, "t_warehouse": wh, "basic_rate": rate})

    if stock_rows and wh and co:
        se_doc = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": co, "posting_date": add_days(today(), -5), "is_demo_data": 1, "items": stock_rows}).insert(ignore_permissions=True)
        se_doc.submit()

    rows = [
        (CUSTS[0], "Dispatched", add_days(b, -1).replace(hour=8), b.replace(hour=16), b.replace(hour=19), "RNT-AV-MIX01", 1, 450),
        (CUSTS[1], "Pre-Staged", add_days(b, 1).replace(hour=8), add_days(b, 2).replace(hour=10), add_days(b, 2).replace(hour=13), "RNT-EVT-MRQ01", 1, 1650),
        (CUSTS[2], "Confirmed", add_days(b, 2).replace(hour=13), add_days(b, 2).replace(hour=22), add_days(b, 3).replace(hour=9), "RNT-AV-SPK02", 2, 380),
        (CUSTS[3], "Quoted", add_days(b, 4).replace(hour=8), add_days(b, 5).replace(hour=16), add_days(b, 5).replace(hour=18), "RNT-EVT-CHR01", 60, 14),
    ]

    for cu, st, lo, se, ra, ic, q, rate in rows:
        res = {
            "doctype": "Rental Reservation",
            "customer": cu,
            "status": "Quoted" if st=="Quoted" else "Confirmed",
            "fulfillment_type": "Delivery & Pickup",
            "load_out_datetime": lo,
            "show_end_datetime": se,
            "ready_again_datetime": ra,
            "is_demo_data": 1,
            "items": [{"item_code": ic, "qty": q, "outstanding_qty": q}],
        }
        if st == "Quoted":
            qt = frappe.get_doc({"doctype": "Quotation", "quotation_to": "Customer", "party_name": cu, "company": co, "transaction_date": today(), "is_demo_data": 1, "items": [{"item_code": ic, "qty": q, "rate": rate}]}).insert(ignore_permissions=True)
            res["quotation"] = qt.name
            frappe.get_doc(res).insert(ignore_permissions=True)
        else:
            so = frappe.get_doc({"doctype": "Sales Order", "customer": cu, "company": co, "transaction_date": min(today(), str(lo.date())), "delivery_date": se.date(), "is_demo_data": 1, "items": [{"item_code": ic, "qty": q, "rate": rate, "warehouse": wh}]}).insert(ignore_permissions=True)
            so.submit()
            existing = frappe.db.get_value("Rental Reservation", {"sales_order": so.name}, "name")
            if existing:
                doc = frappe.get_doc("Rental Reservation", existing)
                doc.load_out_datetime = lo
                doc.show_end_datetime = se
                doc.ready_again_datetime = ra
                doc.is_demo_data = 1
                doc.save(ignore_permissions=True)
            else:
                res["sales_order"] = so.name
                doc = frappe.get_doc(res).insert(ignore_permissions=True)
            if doc.docstatus == 0:
                doc.submit()
            if st != "Confirmed":
                frappe.db.set_value("Rental Reservation", doc.name, "status", st, update_modified=False)

    frappe.db.commit()

@frappe.whitelist()
def purge_rental_demo_data(silent=False):
    frappe.only_for("System Manager")
    projects = frappe.get_all("Rental Reservation", filters={"is_demo_data": 1}, pluck="project")
    for p in projects:
        if p:
            frappe.db.delete("Task", {"project": p})
            frappe.db.delete("Project", {"name": p})

    for dt in ["Rental Reservation", "Stock Entry", "Sales Order", "Quotation", "Opportunity", "Asset", "Item", "Customer"]:
        if frappe.db.exists("DocType", dt) and frappe.db.has_column(dt, "is_demo_data"):
            for n in frappe.get_all(dt, filters={"is_demo_data": 1}, pluck="name"):
                doc = frappe.get_doc(dt, n)
                if getattr(doc, "docstatus", 0) == 1:
                    doc.cancel()
                frappe.delete_doc(dt, n, force=True, ignore_permissions=True)

    frappe.db.commit()

@frappe.whitelist()
def has_demo_data():
    frappe.only_for(b"System Manager")
    return {"has_demo": bool(frappe.db.count("Rental Reservation", {"is_demo_data": 1}))}

@frappe.whitelist()
def clear_demo_data():
    purge_rental_demo_data()
    return {"cleared": True}
