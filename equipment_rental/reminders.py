import frappe
from frappe.utils import now_datetime, add_to_date, format_datetime
def send_24h_return_reminders():
    due = frappe.get_all("Rental Reservation", filters={"docstatus":1,"status":["in",["Dispatched","Partially Returned"]],"return_reminder_sent":0,"show_end_datetime":["between",[now_datetime(),add_to_date(now_datetime(),hours=25)]]}, fields=["name","customer","show_end_datetime","sales_order"])
    for r in due:
        em = frappe.db.get_value("Customer", r.customer, "email_id") or (r.sales_order and frappe.db.get_value("Sales Order", r.sales_order, "contact_email"))
        if em:
            try: frappe.sendmail(recipients=[em], subject=f"Stanmart Event Rentals: Return Reminder ({r.name})", message=f"Hi {r.customer}, reminder that hire {r.name} ends at {format_datetime(r.show_end_datetime)}. Please have gear packed/ready for pickup or return.")
            except Exception: frappe.log_error(frappe.get_traceback(), f"Reminder {r.name}")
        frappe.db.set_value("Rental Reservation", r.name, "return_reminder_sent", 1, update_modified=False)
