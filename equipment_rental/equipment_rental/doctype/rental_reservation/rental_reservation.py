import frappe
from frappe.model.document import Document
from frappe.utils import add_to_date, get_datetime, flt

class RentalReservation(Document):
    def validate(self):
        default_buf = flt(frappe.db.get_single_value("Rental Settings", "default_turnaround_hours") or 2.0)
        max_buf = default_buf
        total_prep, total_checkin = 0.0, 0.0
        for row in self.items:
            row.outstanding_qty = max(0.0, flt(row.qty) - flt(row.returned_qty) - flt(row.damaged_qty))
            meta = frappe.db.get_value("Item", row.item_code, ["turnaround_buffer_hours", "prep_mins_per_unit", "checkin_mins_per_unit"], as_dict=True) or {}
            buf = flt(meta.get("turnaround_buffer_hours")) or default_buf
            if buf > max_buf:
                max_buf = buf
            total_prep += flt(row.qty) * flt(meta.get("prep_mins_per_unit"))
            total_checkin += flt(row.qty) * flt(meta.get("checkin_mins_per_unit"))
        if self.show_end_datetime:
            self.ready_again_datetime = add_to_date(get_datetime(self.show_end_datetime), hours=max_buf)
        self.total_prep_mins = total_prep
        self.total_checkin_mins = total_checkin
