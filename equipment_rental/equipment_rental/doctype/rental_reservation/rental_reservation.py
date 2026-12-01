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
        if self.payment_cleared and self.status == "Quoted":
            self.status = "Confirmed"
        if self.customer_rating and int(self.customer_rating) <= 3 and not self.rating_reason:
            frappe.throw("Please select a Rating Reason for ratings of 3 or below.")
        sub_total, net_total, prep_total, checkin_total, max_checkin = 0.0, 0.0, 0.0, 0.0, 0.0
        for row in self.items:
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
