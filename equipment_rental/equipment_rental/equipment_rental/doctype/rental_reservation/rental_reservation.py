import json
import math, datetime, frappe
from frappe.model.document import Document
from frappe.utils import flt, get_datetime

class RentalReservation(Document):
    def validate(self):
        # === COMMERCIAL LINK GUARDRAIL ===
        if not getattr(frappe.flags, "in_test", False):
            if not getattr(self, "quotation", None) and not getattr(self, "sales_order", None):
                frappe.throw("A Rental Reservation must be linked to a Quotation or Sales Order.")
            if self.status in ("Confirmed", "Dispatched", "Partially Returned", "Checked-In", "Closed") and not getattr(self, "sales_order", None):
                frappe.throw(f"Cannot set status to {self.status} without a linked Sales Order.")

        start_dt = get_datetime(self.load_out_datetime)
        end_dt = get_datetime(self.show_end_datetime)
        hrs = max(1.0, (end_dt - start_dt).total_seconds() / 3600.0) if (start_dt and end_dt) else 24.0
        days = max(1.0, math.ceil(hrs / 24.0))
        self.billable_days = days
        if getattr(self, "payment_cleared", 0) and self.status == "Quoted":
            self.status = "Confirmed"
        if getattr(self, "customer_rating", None) and int(self.customer_rating) <= 3 and not self.rating_reason:
            frappe.throw("Please select a Rating Reason for ratings of 3 or below.")
        sub_total, net_total, prep_total, checkin_total, max_checkin = 0.0, 0.0, 0.0, 0.0, 0.0
        for row in (getattr(self, "items", None) or []):
            row.outstanding_qty = max(0.0, flt(row.qty) - flt(row.returned_qty) - flt(row.damaged_qty))
            if not flt(row.daily_rate):
                row.daily_rate = flt(frappe.db.get_value("Item", row.item_code, "default_daily_rate"))
            if not flt(row.weekly_rate):
                row.weekly_rate = flt(frappe.db.get_value("Item", row.item_code, "default_weekly_rate"))
            gross = ((days / 7.0) * flt(row.weekly_rate) * flt(row.qty)) if (days >= 7 and flt(row.weekly_rate) > 0) else (days * flt(row.daily_rate) * flt(row.qty))
            row.estimated_amount = round(gross * (1.0 - flt(row.discount_pct) / 100.0), 2)
            sub_total += round(gross, 2)
            net_total += row.estimated_amount
            p_m = flt(frappe.db.get_value("Item", row.item_code, "prep_mins_per_unit"))
            c_m = flt(frappe.db.get_value("Item", row.item_code, "checkin_mins_per_unit"))
            prep_total += p_m * flt(row.qty)
            checkin_total += c_m * flt(row.qty)
            max_checkin = max(max_checkin, c_m)
        self.subtotal_amount = round(sub_total, 2)
        self.total_discount_amount = round(sub_total - net_total, 2)
        self.estimated_total = round(net_total, 2)
        self.total_prep_mins = prep_total
        self.total_checkin_mins = checkin_total
        if end_dt:
            self.ready_again_datetime = end_dt + datetime.timedelta(minutes=int(max_checkin or 60))


def sync_project_dates_everywhere(doc, method=None):
    old_doc = doc.get_doc_before_save()
    if not old_doc or not old_doc.expected_start_date or not doc.expected_start_date:
        return

    delta_days = frappe.utils.date_diff(doc.expected_start_date, old_doc.expected_start_date)
    if delta_days == 0:
        return

    # Keep Project expected_end_date aligned when expected_start_date moves
    if doc.expected_end_date and doc.expected_end_date == old_doc.expected_end_date:
        new_end = frappe.utils.add_days(doc.expected_end_date, delta_days)
        frappe.db.set_value("Project", doc.name, "expected_end_date", new_end, update_modified=False)

    # 0. Keep Project expected_end_date shifted by the same delta if user only changed start date
    if old_doc.expected_end_date and doc.expected_end_date == old_doc.expected_end_date:
        new_proj_end = frappe.utils.add_days(doc.expected_end_date, delta_days)
        frappe.db.set_value("Project", doc.name, "expected_end_date", new_proj_end, update_modified=False)

    # 1. Shift open Tasks -> updates Unified Master Scheduler
    tasks = frappe.get_all(
        "Task",
        filters={"project": doc.name, "status": ["not in", ["Completed", "Cancelled"]]},
        fields=["name", "exp_start_date", "exp_end_date"],
    )
    for t in tasks:
        t_updates = {}
        if t.exp_start_date:
            t_updates["exp_start_date"] = frappe.utils.add_days(t.exp_start_date, delta_days)
        if t.exp_end_date:
            t_updates["exp_end_date"] = frappe.utils.add_days(t.exp_end_date, delta_days)
        if t_updates:
            frappe.db.set_value("Task", t.name, t_updates, update_modified=True)

    # 2. Shift linked Rental Reservation -> updates Dispatch Board & Fleet Heatmap
    reservations = frappe.get_all(
        "Rental Reservation",
        filters={"project": doc.name, "docstatus": ["<", 2]},
        fields=["name", "load_out_datetime", "show_end_datetime", "ready_again_datetime"],
    )
    delta = datetime.timedelta(days=delta_days)
    for r in reservations:
        r_updates = {}
        if r.load_out_datetime:
            r_updates["load_out_datetime"] = get_datetime(r.load_out_datetime) + delta
        if r.show_end_datetime:
            r_updates["show_end_datetime"] = get_datetime(r.show_end_datetime) + delta
        if r.ready_again_datetime:
            r_updates["ready_again_datetime"] = get_datetime(r.ready_again_datetime) + delta
        if r_updates:
            frappe.db.set_value("Rental Reservation", r.name, r_updates, update_modified=True)


@frappe.whitelist()
def get_workshop_summary(reservation_name: str):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    doc.check_permission("read")

    tasks = []
    if doc.project:
        tasks = frappe.get_all(
            "Task",
            filters={"project": doc.project, "status": ["!=", "Cancelled"]},
            fields=["name", "subject", "status", "exp_start_date", "exp_end_date", "custom_work_stream", "_assign"],
            order_by="exp_start_date asc, creation asc",
            limit=50,
        )
        for t in tasks:
            assigned_users = []
            if t.get("_assign"):
                try:
                    emails = json.loads(t["_assign"]) if isinstance(t["_assign"], str) else t["_assign"]
                    for em in (emails or []):
                        full_name = frappe.db.get_value("User", em, "full_name") or em
                        assigned_users.append(full_name)
                except Exception:
                    pass
            t["assigned_display"] = ", ".join(assigned_users)

    raw_items = frappe.get_all(
        "Rental Reservation Item",
        filters={"parent": reservation_name},
        fields=["item_code", "qty", "fulfillment_source", "subhire_qty", "returned_qty", "damaged_qty", "outstanding_qty"],
        order_by="idx asc",
    )
    items = []
    for row in raw_items:
        item_name = row.get("item_name") or frappe.db.get_value("Item", row.item_code, "item_name") or row.item_code
        item_name = str(item_name).replace(" ? ", " - ")
        items.append({
            "item_code": row.item_code,
            "item_name": item_name,
            "qty": flt(row.get("qty")),
            "fulfillment_source": row.get("fulfillment_source") or "Own Stock",
            "subhire_qty": flt(row.get("subhire_qty")),
            "returned_qty": flt(row.get("returned_qty")),
            "damaged_qty": flt(row.get("damaged_qty")),
            "outstanding_qty": flt(row.get("outstanding_qty") if row.get("outstanding_qty") is not None else (flt(row.get("qty")) - flt(row.get("returned_qty")))),
        })

    notes = []
    if doc.get("delivery_instructions"):
        notes.append(f"Delivery / Workshop: {doc.delivery_instructions}")
    if doc.get("ppe_required"):
        notes.append("Mandatory PPE Required on Site")
    if doc.project:
        proj_notes = frappe.db.get_value("Project", doc.project, ["site_access_notes", "notes"], as_dict=True) or {}
        if proj_notes.get("site_access_notes"):
            notes.append(f"Site Access: {proj_notes.site_access_notes}")
        if proj_notes.get("notes"):
            notes.append(f"Project Notes: {proj_notes.notes}")

    return {
        "tasks": tasks,
        "items": items,
        "load_out_datetime": str(doc.load_out_datetime) if doc.get("load_out_datetime") else None,
        "show_end_datetime": str(doc.show_end_datetime) if doc.get("show_end_datetime") else None,
        "notes": notes,
    }
