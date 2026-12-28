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
DEMO_ITEM_CODES = [code for code, _, _ in ITEMS]


def _marked_names(doctype, fields):
    if not frappe.db.exists("DocType", doctype):
        return []
    filters = []
    for field in fields:
        if frappe.db.has_column(doctype, field):
            filters.extend([[field, "like", pattern] for pattern in ("%DEMO%", "%TEST%")])
    if frappe.db.has_column(doctype, "is_demo_data"):
        filters.append(["is_demo_data", "=", 1])
    return frappe.get_all(doctype, or_filters=filters, pluck="name") if filters else []


def _delete_docs(doctype, names):
    if not frappe.db.exists("DocType", doctype):
        return 0
    deleted = 0
    for name in set(names):
        if not frappe.db.exists(doctype, name):
            continue
        doc = frappe.get_doc(doctype, name)
        if getattr(doc, "docstatus", 0) == 1:
            doc.cancel()
        frappe.delete_doc(
            doctype,
            name,
            force=True,
            ignore_permissions=True,
            delete_permanently=True,
        )
        deleted += 1
    return deleted


def _delete_tasks(names):
    deleted = 0
    for name in set(names):
        if not frappe.db.exists("Task", name):
            continue
        if frappe.db.exists("DocType", "Schedule Change Log"):
            frappe.db.delete("Schedule Change Log", {"task": name})
        project = frappe.db.get_value("Task", name, "project")
        if project and not frappe.db.exists("Project", project):
            frappe.db.set_value("Task", name, "project", None, update_modified=False)
        frappe.delete_doc(
            "Task",
            name,
            force=True,
            ignore_permissions=True,
            delete_permanently=True,
        )
        deleted += 1
    return deleted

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
    item_codes = set(DEMO_ITEM_CODES)
    item_names = set(_marked_names("Item", ["item_code", "item_name"]))
    item_names.update(DEMO_ITEM_CODES)
    item_codes.update(
        frappe.get_all("Item", filters={"name": ["in", list(item_names)]}, pluck="item_code")
    )

    customer_names = set(CUSTS)
    customer_names.update(_marked_names("Customer", ["name", "customer_name"]))
    reservation_names = set(_marked_names("Rental Reservation", ["name"]))
    if frappe.db.exists("DocType", "Rental Reservation Item") and item_codes:
        reservation_names.update(
            frappe.get_all(
                "Rental Reservation Item",
                filters={"item_code": ["in", list(item_codes)]},
                pluck="parent",
            )
        )
    reservation_fields = ["name", "project"]
    reservations = frappe.get_all(
        "Rental Reservation",
        filters={"name": ["in", list(reservation_names)]},
        fields=reservation_fields,
    ) if reservation_names else []
    project_names = {row.project for row in reservations if row.project}
    project_names.update(_marked_names("Project", ["name", "project_name"]))

    task_filters = []
    if project_names and frappe.db.has_column("Task", "project"):
        task_filters.append(["project", "in", list(project_names)])
    if frappe.db.has_column("Task", "project"):
        task_filters.extend(
            [["project", "like", pattern] for pattern in ("%DEMO%", "%TEST%")]
        )
    if reservation_names and frappe.db.has_column("Task", "rental_reservation"):
        task_filters.append(["rental_reservation", "in", list(reservation_names)])
    task_names = (
        frappe.get_all("Task", or_filters=task_filters, pluck="name")
        if task_filters
        else []
    )
    deleted_tasks = _delete_tasks(task_names)

    # Collect stock entries created for these demo items even when the site lacks
    # an is_demo_data custom field on Stock Entry.
    stock_entry_names = set(_marked_names("Stock Entry", []))
    if frappe.db.exists("DocType", "Stock Entry Detail") and item_codes:
        stock_entry_names.update(
            frappe.get_all(
                "Stock Entry Detail",
                filters={"item_code": ["in", list(item_codes)]},
                pluck="parent",
            )
        )
    for name in stock_entry_names:
        row_codes = set(
            frappe.get_all(
                "Stock Entry Detail",
                filters={"parent": name},
                pluck="item_code",
            )
        )
        if row_codes and not row_codes.issubset(item_codes):
            frappe.throw(
                f"Demo Stock Entry {name} also contains non-demo items; refusing to remove it."
            )

    order_names = set(_marked_names("Sales Order", ["name", "customer"]))
    if frappe.db.exists("Sales Order Item") and item_codes:
        order_names.update(
            frappe.get_all(
                "Sales Order Item",
                filters={"item_code": ["in", list(item_codes)]},
                pluck="parent",
            )
        )
    if frappe.db.has_column("Sales Order", "customer") and customer_names:
        order_names.update(
            frappe.get_all(
                "Sales Order",
                filters={"customer": ["in", list(customer_names)]},
                pluck="name",
            )
        )

    quotation_names = set(_marked_names("Quotation", ["name", "party_name"]))
    if frappe.db.exists("Quotation Item") and item_codes:
        quotation_names.update(
            frappe.get_all(
                "Quotation Item",
                filters={"item_code": ["in", list(item_codes)]},
                pluck="parent",
            )
        )
    if frappe.db.has_column("Quotation", "party_name") and customer_names:
        quotation_names.update(
            frappe.get_all(
                "Quotation",
                filters={"party_name": ["in", list(customer_names)]},
                pluck="name",
            )
        )

    # Cancel submitted commercial and stock documents before deleting their masters.
    deleted_stock_entries = _delete_docs("Stock Entry", stock_entry_names)
    for doctype, names in [
        ("Sales Order", order_names),
        ("Quotation", quotation_names),
        ("Opportunity", _marked_names("Opportunity", ["name", "title"])),
        ("Asset", _marked_names("Asset", ["name", "asset_name"])),
    ]:
        if frappe.db.exists("DocType", doctype):
            _delete_docs(doctype, names)

    if stock_entry_names:
        repost_names = frappe.get_all(
            "Repost Item Valuation",
            filters={
                "voucher_type": "Stock Entry",
                "voucher_no": ["in", list(stock_entry_names)],
            },
            pluck="name",
        ) if frappe.db.exists("DocType", "Repost Item Valuation") else []
        _delete_docs("Repost Item Valuation", repost_names)

        remaining_sle = frappe.get_all(
            "Stock Ledger Entry",
            filters={"item_code": ["in", list(item_codes)]},
            fields=["voucher_type", "voucher_no"],
        )
        unexpected_sle = [
            row
            for row in remaining_sle
            if row.voucher_type != "Stock Entry" or row.voucher_no not in stock_entry_names
        ]
        if unexpected_sle:
            frappe.throw(
                f"Demo items have stock ledger entries from other vouchers: "
                f"{unexpected_sle}. Refusing to delete their stock history."
            )
        frappe.db.delete(
            "Stock Ledger Entry",
            {"item_code": ["in", list(item_codes)]},
        )
        frappe.db.delete(
            "GL Entry",
            {
                "voucher_type": "Stock Entry",
                "voucher_no": ["in", list(stock_entry_names)],
            },
        )

    deleted_reservations = _delete_docs("Rental Reservation", reservation_names)
    deleted_projects = _delete_docs(
        "Project",
        project_names,
    ) if frappe.db.exists("DocType", "Project") else 0

    serial_names = set(_marked_names("Serial No", ["name", "serial_no"]))
    if frappe.db.has_column("Serial No", "item_code") and item_codes:
        serial_names.update(
            frappe.get_all(
                "Serial No",
                filters={"item_code": ["in", list(item_codes)]},
                pluck="name",
            )
        )
    deleted_serials = _delete_docs("Serial No", serial_names) if frappe.db.exists("DocType", "Serial No") else 0

    deleted_items = _delete_docs("Item", item_names)
    deleted_customers = _delete_docs("Customer", customer_names)
    return {
        "tasks": deleted_tasks,
        "reservations": deleted_reservations,
        "projects": deleted_projects,
        "items": deleted_items,
        "serial_numbers": deleted_serials,
        "customers": deleted_customers,
        "stock_entries": deleted_stock_entries,
    }

@frappe.whitelist()
def has_demo_data():
    frappe.only_for(b"System Manager")
    return {"has_demo": bool(frappe.db.count("Rental Reservation", {"is_demo_data": 1}))}

@frappe.whitelist()
def clear_demo_data():
    purge_rental_demo_data()
    frappe.db.commit()
    return {"cleared": True}
