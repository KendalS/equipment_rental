import frappe
from frappe.utils import now_datetime, cint

def submit_customer_feedback(reservation_name, token, rating, feedback=""):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    if not token or doc.feedback_token != token:
        frappe.throw("Invalid or expired feedback link.")
    stars = max(1, min(5, cint(rating)))
    doc.db_set({"customer_rating": stars / 5.0, "customer_feedback": feedback, "feedback_submitted_at": now_datetime()})
    recipients = frappe.db.get_single_value("Rental Settings", "csat_escalation_recipients")
    if stars <= 3 and recipients:
        emails = [e.strip() for e in recipients.split(",") if e.strip()]
        if emails:
            frappe.sendmail(recipients=emails, subject=f"Low Rental CSAT Alert ({stars}/5 Stars) - {doc.name}", message=f"Customer {doc.customer} rated {doc.name} {stars}/5 stars.<br>Feedback: {feedback or 'None'}")
    return {"status": "submitted", "stars": stars}
