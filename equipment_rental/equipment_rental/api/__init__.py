import frappe


@frappe.whitelist()
def get_fleet_heatmap_data(year=2026):
    from equipment_rental.equipment_rental.page.fleet_availability_heatmap.fleet_availability_heatmap import get_year_heatmap
    res = get_year_heatmap(year=year)
    grouped = {}
    for b in res.get("bookings", []):
        g = grouped.setdefault(b["name"], {"name": b["name"], "customer": b["customer"], "status": b["status"], "start_date": b["start_date"], "end_date": b["end_date"], "items": []})
        g["items"].append({"item_code": b["item_code"], "qty": b["qty"]})
    return {"items": res.get("items", []), "bookings": list(grouped.values())}
