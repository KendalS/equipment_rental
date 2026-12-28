frappe.ui.form.on("Rental Reservation", {
refresh(frm) {
if (frm.is_new()) return;

		// Fast jump to linked Project for schedule / stage modifications
		if (frm.doc.project) {
			frm.add_custom_button(__("Modify in Project ({0})", [frm.doc.project]), () => {
				frappe.set_route("Form", "Project", frm.doc.project);
			});
		}

		// Top 2x2 Layout: Customer | Status (Row 1), Fulfillment Type | Transport Mode (+ Vehicle/Driver) (Row 2)
		const left_col = frm.$wrapper.find(".form-layout .form-column").eq(0);
		const right_col = frm.$wrapper.find(".form-layout .form-column").eq(1);
		if (frm.fields_dict.fulfillment_type) left_col.append(frm.fields_dict.fulfillment_type.$wrapper);
		["status", "transport_mode", "assigned_vehicle", "assigned_driver"].forEach((fn) => {
			if (frm.fields_dict[fn]) right_col.append(frm.fields_dict[fn].$wrapper);
		});

		const needs_transport = /delivery|pickup/i.test(frm.doc.fulfillment_type || "");
		frm.toggle_display(["transport_mode"], needs_transport);
		frm.toggle_display(["assigned_vehicle", "assigned_driver"], needs_transport && Boolean(frm.doc.assigned_vehicle || frm.doc.assigned_driver));

		// Render Clean Workshop Summary (Task Schedule + Itemised Gear List without pricing)
		let $wrap = frm.$wrapper.find(".workshop-summary-box");
		if (!$wrap.length) {
			$wrap = $('<div class="workshop-summary-box" style="margin: 16px 0; padding: 16px; background: var(--card-bg, #fff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 8px;"></div>');
			frm.$wrapper.find(".form-layout").after($wrap);
		}
		$wrap.html('<div class="text-muted" style="padding:8px 0;">Loading workshop schedule &amp; itemised order...</div>');

		frappe.call({
			method: "equipment_rental.equipment_rental.doctype.rental_reservation.rental_reservation.get_workshop_summary",
			args: { reservation_name: frm.doc.name },
			callback: (r) => {
				const data = r.message || {};
				const fmt_date = (d) => (d ? frappe.datetime.str_to_user(String(d).split(" ")[0]) : "-");
				const fmt_time = (dt) => {
					if (!dt || !String(dt).includes(" ")) return "";
					const t = String(dt).split(" ")[1];
					return t && t !== "00:00:00" ? " " + t.slice(0, 5) : "";
				};

				const default_section = (subj) => {
					if (/\[DELIVERY\]|\[PICKUP\]/i.test(subj)) return "Transport";
					if (/\[INSTALL\]|\[RECOVERY\]/i.test(subj)) return "AV / Staging";
					return "Warehouse";
				};

				const format_scheduled = (t) => {
					const subj = t.subject || "";
					const base_date = fmt_date(t.exp_start_date);
					if (base_date === "-") return "-";
					if (/\[PREP\]|\[CHECK-IN\]/i.test(subj)) return base_date;
					let time_part = fmt_time(t.exp_start_date);
					if (!time_part && /\[DELIVERY\]|\[INSTALL\]/i.test(subj)) time_part = fmt_time(data.load_out_datetime);
					if (!time_part && /\[RECOVERY\]|\[PICKUP\]/i.test(subj)) time_part = fmt_time(data.show_end_datetime);
					return base_date + time_part;
				};

				const item_rows = (data.items || []).map((it, idx) => {
					const clean_name = String(it.item_name || "").replace(" ? ", " - ");
					const label = clean_name && clean_name !== it.item_code
						? `<b>${frappe.utils.escape_html(it.item_code)}</b> - ${frappe.utils.escape_html(clean_name)}`
						: `<b>${frappe.utils.escape_html(it.item_code || "-")}</b>`;
					const source = it.fulfillment_source || "Own Stock";
					const subhire = flt(it.subhire_qty) > 0 ? ` (${flt(it.subhire_qty)} sub-hire)` : "";
					return `<tr>
						<td style="width:40px;">${idx + 1}</td>
						<td>${label}</td>
						<td style="text-align:right;"><b>${flt(it.qty)}</b></td>
						<td>${frappe.utils.escape_html(source + subhire)}</td>
						<td style="text-align:right;">${flt(it.returned_qty)}</td>
						<td style="text-align:right;">${flt(it.damaged_qty)}</td>
						<td style="text-align:right;">${flt(it.outstanding_qty)}</td>
					</tr>`;
				}).join("");

				const task_rows = (data.tasks || []).map((t) => {
					const badge = t.status === "Overdue" ? "red" : (t.status === "Completed" ? "green" : "blue");
					const section = t.custom_work_stream || default_section(t.subject || "");
					const assigned = t.assigned_display
						? frappe.utils.escape_html(t.assigned_display)
						: '<span class="text-muted">Unassigned</span>';
					return `<tr>
						<td><a href="/app/task/${encodeURIComponent(t.name)}"><b>${frappe.utils.escape_html(t.subject || t.name)}</b></a></td>
						<td><b>${frappe.utils.escape_html(format_scheduled(t))}</b></td>
						<td>${frappe.utils.escape_html(section)}</td>
						<td>${assigned}</td>
						<td><span class="indicator-pill ${badge}">${frappe.utils.escape_html(t.status || "Open")}</span></td>
					</tr>`;
				}).join("");

				const notes_html = (data.notes && data.notes.length)
					? `<ul style="margin:0; padding-left:18px;">${data.notes.map((n) => `<li>${frappe.utils.escape_html(n)}</li>`).join("")}</ul>`
					: `<span class="text-muted">No special instructions recorded.</span>`;

				$wrap.html(`
					<div class="table-responsive" style="margin-bottom:20px;">
						<table class="table table-bordered table-sm" style="margin:0;">
							<thead style="background-color:#e2e8f0; color:#1e293b; font-weight:600;"><tr>
								<th>#</th>
								<th>Equipment / Item</th>
								<th style="text-align:right;">Qty</th>
								<th>Source</th>
								<th style="text-align:right;">Returned</th>
								<th style="text-align:right;">Damaged</th>
								<th style="text-align:right;">Outstanding</th>
							</tr></thead>
							<tbody>${item_rows || '<tr><td colspan="7" class="text-muted text-center">No equipment items on this reservation.</td></tr>'}</tbody>
						</table>
					</div>
					<div class="table-responsive" style="margin-bottom:20px;">
						<table class="table table-bordered table-sm" style="margin:0;">
							<thead style="background-color:#e2e8f0; color:#1e293b; font-weight:600;"><tr>
								<th>Stage / Task</th>
								<th>Scheduled</th>
								<th>Section</th>
								<th>Assigned</th>
								<th>Status</th>
							</tr></thead>
							<tbody>${task_rows || '<tr><td colspan="5" class="text-muted text-center">No project tasks linked.</td></tr>'}</tbody>
						</table>
					</div>
					<div style="padding:12px 14px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:6px;">
						<div style="font-weight:600; color:#1e293b; margin-bottom:4px;">Special Instructions</div>
						${notes_html}
					</div>
				`);
			}
		});
	},
});
