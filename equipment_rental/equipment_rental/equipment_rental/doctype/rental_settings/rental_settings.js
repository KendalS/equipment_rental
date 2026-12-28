frappe.ui.form.on("Rental Settings", {
    refresh(frm) {
        frm.trigger("render_events_manager");
        frappe.call({ method: "equipment_rental.demo.has_demo_data", callback(r) {
            if (r.message && r.message.has_demo) {
                frm.add_custom_button(__("Clear Demo Data"), () => {
                    frappe.confirm(__("Are you sure you want to clear demo data? This action cannot be undone."), () => {
                        frappe.call({ method: "equipment_rental.demo.clear_demo_data", freeze: true, callback() { frappe.show_alert(__("Demo data cleared")); frm.reload_doc(); } });
                    });
                }).addClass("btn-danger");
            }
        }});
    },
    render_events_manager(frm) {
        const wrapper = frm.fields_dict.events_manager_html && frm.fields_dict.events_manager_html.$wrapper;
        if (!wrapper) return;
        const parent_cc = frm.doc.event_cost_center_group;
        if (!parent_cc) {
            wrapper.html('<div class="text-muted small">Select a Parent Event Cost Centre Group to manage events.</div>');
            return;
        }
        frappe.call({
            method: "frappe.client.get_list",
            args: {
                doctype: "Cost Center",
                filters: { parent_cost_center: parent_cc, is_group: 0 },
                fields: ["name", "cost_center_name", "disabled"],
                order_by: "creation desc",
                limit_page_length: 50
            },
            callback(r) {
                const rows = r.message || [];
                let html = `
                    <div style="margin-bottom:8px; display:flex; justify-content:space-between; align-items:center;">
                        <span class="text-muted small"><strong>${rows.length}</strong> event(s) under ${frappe.utils.escape_html(parent_cc)}</span>
                        <button type="button" class="btn btn-xs btn-primary btn-add-event">+ Create New Event</button>
                    </div>
                    <table class="table table-bordered table-condensed" style="font-size:12px; margin-bottom:0;">
                        <thead><tr><th>Event Cost Centre</th><th style="width:70px; text-align:center;">Action</th></tr></thead>
                        <tbody>
                `;
                if (!rows.length) {
                    html += '<tr><td colspan="2" class="text-muted text-center">No events created yet.</td></tr>';
                } else {
                    rows.forEach(ev => {
                        html += `<tr>
                            <td><a href="/app/cost-center/${encodeURIComponent(ev.name)}">${frappe.utils.escape_html(ev.name)}</a></td>
                            <td style="text-align:center;">
                                <button type="button" class="btn btn-xs btn-danger btn-del-event" data-name="${frappe.utils.escape_html(ev.name)}">Delete</button>
                            </td>
                        </tr>`;
                    });
                }
                html += '</tbody></table>';
                wrapper.html(html);

                wrapper.find(".btn-add-event").on("click", () => {
                    frappe.prompt([
                        { fieldname: "event_code", label: "Event Code / Name (e.g. EVENT-AFW-2026)", fieldtype: "Data", reqd: 1 }
                    ], (vals) => {
                        frappe.db.get_value("Cost Center", parent_cc, "company").then(res => {
                            frappe.call({
                                method: "frappe.client.insert",
                                args: {
                                    doc: {
                                        doctype: "Cost Center",
                                        cost_center_name: vals.event_code.trim(),
                                        parent_cost_center: parent_cc,
                                        company: res.message.company,
                                        is_group: 0
                                    }
                                },
                                callback() {
                                    frappe.show_alert({ message: __("Event created"), indicator: "green" });
                                    frm.trigger("render_events_manager");
                                }
                            });
                        });
                    }, __("Create New Event"), __("Create"));
                });

                wrapper.find(".btn-del-event").on("click", function() {
                    const cc_name = $(this).attr("data-name");
                    frappe.confirm(__("Delete event {0}? (Blocked automatically if transactions exist)", [cc_name]), () => {
                        frappe.call({
                            method: "frappe.client.delete",
                            args: { doctype: "Cost Center", name: cc_name },
                            callback() {
                                frappe.show_alert({ message: __("Event deleted"), indicator: "orange" });
                                frm.trigger("render_events_manager");
                            }
                        });
                    });
                });
            }
        });
    }
});
