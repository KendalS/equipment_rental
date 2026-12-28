frappe.pages['rental-dispatch-board'].on_page_load = function(wrapper) {
    const page = frappe.ui.make_app_page({ parent: wrapper, title: 'Dispatch Board', single_column: true });
    let out_preset = 'next_14', in_preset = 'next_14', out_type = 'ALL', in_type = 'ALL', tv_mode = false, last_data = null;

    page.main.html(`
        <style>
            .db-wrap { display:grid; grid-template-columns:1fr 1fr; gap:18px; align-items:start; }
            @media (max-width:900px) { .db-wrap { grid-template-columns:1fr; } }
            .db-col { background:var(--fg-color); border:1px solid var(--border-color); border-radius:10px; display:flex; flex-direction:column; min-height:72vh; }
            .db-head { padding:14px 18px; border-bottom:1px solid var(--border-color); display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; }
            .db-title { font-size:17px; font-weight:700; display:flex; align-items:center; gap:8px; margin:0; }
            .db-badge-out { background:#dbeafe; color:#1e40af; padding:2px 8px; border-radius:12px; font-size:12px; }
            .db-badge-in { background:#fef3c7; color:#92400e; padding:2px 8px; border-radius:12px; font-size:12px; }
            .db-filters { padding:8px 18px; background:var(--subtle-fg); border-bottom:1px solid var(--border-color); display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:space-between; }
            .db-tabs { display:inline-flex; gap:4px; }
            .db-tab { border:1px solid transparent; background:transparent; padding:4px 10px; border-radius:6px; font-size:12px; font-weight:600; color:var(--text-muted); cursor:pointer; }
            .db-tab.active { background:var(--fg-color); border-color:var(--border-color); color:var(--text-color); }
            .db-custom { display:none; gap:6px; align-items:center; padding:8px 18px; border-bottom:1px solid var(--border-color); background:var(--subtle-fg); }
            .db-body { padding:14px 18px; flex:1; }
            .db-date-hdr { font-size:13px; font-weight:700; margin:12px 0 8px 0; padding-bottom:4px; border-bottom:1px solid var(--border-color); display:flex; justify-content:space-between; }
            .db-date-hdr:first-child { margin-top:0; }
            .db-card { border:1px solid var(--border-color); border-left:4px solid #3b82f6; border-radius:8px; padding:10px 14px; margin-bottom:10px; cursor:pointer; background:var(--fg-color); }
            .db-card:hover { background:var(--subtle-fg); }
            .db-card.in-card { border-left-color:#f59e0b; }
            .db-card-top { display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:4px; }
            .db-time { font-size:13px; font-weight:700; } .db-cust { font-size:14px; font-weight:600; } .db-items { font-size:13px; color:var(--text-muted); margin-top:3px; }
            .db-tags { display:flex; flex-wrap:wrap; gap:6px; margin-top:6px; font-size:11px; }
            .db-pill { padding:2px 7px; border-radius:4px; font-weight:600; background:var(--subtle-fg); border:1px solid var(--border-color); }
            .db-foot { padding:10px 18px; border-top:1px solid var(--border-color); display:flex; justify-content:space-between; align-items:center; font-size:12px; }
            .db-late { color:#dc2626; font-weight:700; cursor:pointer; }
            .db-tv-active .navbar, .db-tv-active .page-head, .db-tv-active .layout-side-section, .db-tv-active .body-sidebar-container { display:none !important; }
        </style>
        <div class="db-wrap">
            <div class="db-col">
                <div class="db-head"><h4 class="db-title">Going Out <span class="db-badge-out" id="cnt-out">0</span></h4>
                    <select class="form-control input-sm" id="preset-out" style="width:145px;"><option value="today">Today</option><option value="tomorrow">Tomorrow</option><option value="next_7">Next 7 Days</option><option value="next_14" selected>Next 14 Days</option><option value="custom">Custom Range...</option></select>
                </div>
                <div class="db-custom" id="cust-out"><input type="date" class="form-control input-sm" id="os-dt" style="width:135px;"><span>to</span><input type="date" class="form-control input-sm" id="oe-dt" style="width:135px;"></div>
                <div class="db-filters"><div class="db-tabs" data-side="out"><button class="db-tab active" data-val="ALL">All</button><button class="db-tab" data-val="DELIVERY">Deliveries</button><button class="db-tab" data-val="PICKUP">Customer Pickups</button></div><span class="text-muted" style="font-size:11px;">Outbound Load-Out</span></div>
                <div class="db-body" id="list-out"></div>
                <div class="db-foot"><span class="db-late" id="late-out-btn">View late (0)</span><span class="text-muted">Auto-refreshes every 60s</span></div>
            </div>
            <div class="db-col">
                <div class="db-head"><h4 class="db-title">Coming Back <span class="db-badge-in" id="cnt-in">0</span></h4>
                    <select class="form-control input-sm" id="preset-in" style="width:145px;"><option value="today">Today</option><option value="tomorrow">Tomorrow</option><option value="next_7">Next 7 Days</option><option value="next_14" selected>Next 14 Days</option><option value="custom">Custom Range...</option></select>
                </div>
                <div class="db-custom" id="cust-in"><input type="date" class="form-control input-sm" id="is-dt" style="width:135px;"><span>to</span><input type="date" class="form-control input-sm" id="ie-dt" style="width:135px;"></div>
                <div class="db-filters"><div class="db-tabs" data-side="in"><button class="db-tab active" data-val="ALL">All</button><button class="db-tab" data-val="DELIVERY">Collections</button><button class="db-tab" data-val="PICKUP">Customer Returns</button></div><span class="text-muted" style="font-size:11px;">Inbound Collection</span></div>
                <div class="db-body" id="list-in"></div>
                <div class="db-foot"><span class="db-late" id="late-in-btn">View late (0)</span><button class="btn btn-default btn-xs" id="tv-toggle">TV Full-Screen Mode</button></div>
            </div>
        </div>
    `);

    function fmt_mins(m) {
        if (!m || m <= 0) return '';
        const h = Math.floor(m / 60), rem = m % 60;
        return h > 0 ? (rem > 0 ? `${h}h ${rem}m` : `${h}h`) : `${rem}m`;
    }
    function status_style(st, urgent, ppe_unacked) {
        if (urgent) return 'background:#fee2e2;color:#991b1b;border-color:#fca5a5;';
        if (ppe_unacked && (st === 'Confirmed' || st === 'Pre-Staged')) return 'background:#facc15;color:#713f12;border:1.5px solid #ca8a04;font-weight:700;';
        if (st === 'Quoted') return 'background:#f1f5f9;color:#475569;border-color:#cbd5e1;';
        if (st === 'Confirmed') return 'background:#fef3c7;color:#92400e;border-color:#fcd34d;';
        if (st === 'Pre-Staged') return 'background:#e0f2fe;color:#075985;border-color:#7dd3fc;';
        if (st === 'Dispatched') return 'background:#dcfce7;color:#166534;border-color:#86efac;';
        if (st === 'Checked-In') return 'background:#f3e8ff;color:#6b21a8;border-color:#d8b4fe;';
        return '';
    }
    function fmt_day_label(ds, today, tomorrow) {
        if (ds === today) return 'Today &bull; ' + frappe.datetime.str_to_user(ds);
        if (ds === tomorrow) return 'Tomorrow &bull; ' + frappe.datetime.str_to_user(ds);
        const d = frappe.datetime.str_to_obj(ds);
        return ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'][d.getDay()] + ' ' + frappe.datetime.str_to_user(ds);
    }

    function render_cards(rows, $box, is_in, today, tomorrow) {
        $box.empty();
        if (!rows || !rows.length) {
            $box.html(`<div style="padding:36px 12px; text-align:center; color:var(--text-muted);">No scheduled ${is_in ? 'returns' : 'dispatches'} in this window.</div>`);
            return;
        }
        let cur_date = null;
        rows.forEach(r => {
            if (r.date !== cur_date) {
                cur_date = r.date;
                $box.append(`<div class="db-date-hdr"><span>${fmt_day_label(cur_date, today, tomorrow)}</span><span>${rows.filter(x => x.date === cur_date).length}</span></div>`);
            }
            const ev = r.event_code ? ` &mdash; <span class="text-muted">${frappe.utils.escape_html(r.event_code)}</span>` : '';
            const crew_num = r.crew || 1;
            const prep = (!is_in && !r.pre_staged && r.status !== 'Pre-Staged' && r.prep_mins > 0)
                ? `<span class="db-pill" style="background:#e0f2fe;color:#075985;border-color:#7dd3fc;">Prep: ${fmt_mins(r.prep_mins)}</span>` : '';
            const deliv_pill = !is_in
                ? (r.delivery_mins > 0 ? `<span class="db-pill">Deliver: ${crew_num}x${r.delivery_mins}m &middot; &#128666; Truck 1</span>` : (r.crew > 0 ? `<span class="db-pill">Crew: ${r.crew}</span>` : '')) : '';
            const install = (!is_in && r.install_mins > 0)
                ? `<span class="db-pill" style="${r.install_done ? 'background:#dcfce7;color:#166534;border-color:#86efac;' : 'background:#ccfbf1;color:#115e59;border-color:#5eead4;'}">Install: ${fmt_mins(r.install_mins)}${r.install_done ? ' ?' : ''}</span>` : '';
            const recovery = (is_in && r.recovery_mins > 0)
                ? `<span class="db-pill" style="${r.recovery_done ? 'background:#dcfce7;color:#166534;border-color:#86efac;' : 'background:#ffedd5;color:#9a3412;border-color:#fdba74;'}">Recovery: ${fmt_mins(r.recovery_mins)}${r.recovery_done ? ' ?' : ''}</span>` : '';
            const pickup_pill = is_in
                ? (r.pickup_mins > 0 ? `<span class="db-pill">Pickup: ${crew_num}x${r.pickup_mins}m &middot; &#128666; Truck 1</span>` : (r.crew > 0 ? `<span class="db-pill">Crew: ${r.crew}</span>` : '')) : '';
            const checkin = (is_in && r.status !== 'Closed' && r.checkin_mins > 0)
                ? `<span class="db-pill" style="background:#f3e8ff;color:#6b21a8;border-color:#d8b4fe;">Check-In: ${fmt_mins(r.checkin_mins)}</span>` : '';
            const sub = r.has_subhire ? `<span class="db-pill" style="background:#e0e7ff;color:#3730a3;border:1px solid #a5b4fc;">Sub-Hire${r.subhire_units>0?': '+r.subhire_units:''}</span>` : '';
            const ppe = r.ppe ? `<span class="db-pill" style="${r.ppe_unacked ? 'background:#fef3c7;color:#92400e;border:1px solid #d97706;font-weight:700;' : 'background:#dcfce7;color:#166534;border:1px solid #86efac;'}">${r.ppe_unacked ? '?? PPE Required' : '?? PPE Acknowledged ?'}</span>` : '';
            const unassigned_pill = r.unassigned_urgent ? `<span class="db-pill" style="background:#fee2e2;color:#991b1b;border:1px solid #ef4444;font-weight:700;">! Unassigned: ${frappe.utils.escape_html(r.unassigned_stages || 'Crew')}</span>` : '';
            const card_style = r.unassigned_urgent
                ? 'border-left:5px solid #dc2626;background:#fef2f2;'
                : ((!is_in && r.urgent_unpaid) ? 'border-left-color:#dc2626;' : ((!is_in && r.ppe_unacked) ? 'border-left-color:#eab308;' : ''));
            $box.append(`<div class="db-card ${is_in ? 'in-card' : ''}" style="${card_style}" data-name="${frappe.utils.escape_html(r.name)}"><div class="db-card-top"><span class="db-time">${frappe.utils.escape_html(r.time)} &bull; ${frappe.utils.escape_html(r.mode)}</span><span class="db-pill" style="${status_style(r.status, (!is_in && r.urgent_unpaid) || r.unassigned_urgent, !is_in && r.ppe_unacked)}">${frappe.utils.escape_html(r.status)}</span></div><div class="db-cust">${frappe.utils.escape_html(r.customer)}${ev}</div><div class="db-items">${frappe.utils.escape_html(r.items)}</div><div class="db-tags"><span class="db-pill">${frappe.utils.escape_html(r.name)}</span>${unassigned_pill}${prep}${deliv_pill}${install}${recovery}${pickup_pill}${checkin}${sub}${ppe}</div></div>`);
        });
    }
    function load() {
        frappe.call({
            method: 'equipment_rental.equipment_rental.page.rental_dispatch_board.rental_dispatch_board.get_dispatch_board',
            args: { out_preset, out_start: page.main.find('#os-dt').val(), out_end: page.main.find('#oe-dt').val(), out_type, in_preset, in_start: page.main.find('#is-dt').val(), in_end: page.main.find('#ie-dt').val(), in_type },
            callback: r => {
                if (!r.message) return;
                last_data = r.message;
                page.main.find('#cnt-out').text(r.message.going_out.length);
                page.main.find('#cnt-in').text(r.message.coming_back.length);
                page.main.find('#late-out-btn').text(`View late (${r.message.late_out.length})`);
                page.main.find('#late-in-btn').text(`View late (${r.message.late_in.length})`);
                const renderLateInline = (list, badge) => !list.length ? '' : list.map(x => `<div style="background:#FEF2F2;border:2px solid #DC2626;border-radius:8px;padding:10px 12px;margin-bottom:10px;"><div style="display:flex;justify-content:space-between;align-items:center;"><span style="background:#DC2626;color:#fff;font-size:11px;font-weight:700;padding:2px 7px;border-radius:4px;">${badge}</span><span style="font-size:12px;font-weight:700;color:#991B1B;">${frappe.datetime.str_to_user(x.load_out_datetime || x.show_end_datetime)}</span></div><div style="font-weight:700;font-size:13px;color:#7F1D1D;margin-top:4px;">${frappe.utils.escape_html(x.customer)} &mdash; ${x.name}</div><div style="font-size:12px;color:#991B1B;">${frappe.utils.escape_html(x.items_summary || '')}</div></div>`).join('');
                page.main.find('#out-list').prepend(renderLateInline(r.message.late_out || [], '! LATE OUT'));
                page.main.find('#in-list').prepend(renderLateInline(r.message.late_in || [], '! LATE IN'));
                render_cards(r.message.going_out, page.main.find('#list-out'), false, r.message.today, r.message.tomorrow);
                render_cards(r.message.coming_back, page.main.find('#list-in'), true, r.message.today, r.message.tomorrow);
            }
        });
    }
    function show_late_modal(title, list) {
        let html = list && list.length ? `<table class="table table-bordered table-condensed" style="font-size:12px;"><thead><tr><th>Reservation</th><th>Customer</th><th>Scheduled</th><th>Items</th></tr></thead><tbody>` + list.map(x => `<tr><td><a href="/desk/rental-reservation/${encodeURIComponent(x.name)}"><b>${x.name}</b></a></td><td>${frappe.utils.escape_html(x.customer)}</td><td>${x.dt}</td><td>${frappe.utils.escape_html(x.items)}</td></tr>`).join('') + `</tbody></table>` : `<p class="text-muted">No overdue items in this queue.</p>`;
        new frappe.ui.Dialog({ title, fields: [{ fieldtype: 'HTML', fieldname: 'h', options: html }] }).show();
    }
    page.main.on('change', '#preset-out', function() { out_preset = $(this).val(); page.main.find('#cust-out').css('display', out_preset === 'custom' ? 'flex' : 'none'); if (out_preset !== 'custom') load(); });
    page.main.on('change', '#preset-in', function() { in_preset = $(this).val(); page.main.find('#cust-in').css('display', in_preset === 'custom' ? 'flex' : 'none'); if (in_preset !== 'custom') load(); });
    page.main.on('change', '#os-dt, #oe-dt, #is-dt, #ie-dt', load);
    page.main.on('click', '.db-tabs .db-tab', function() { const $p = $(this).closest('.db-tabs'); $p.find('.db-tab').removeClass('active'); $(this).addClass('active'); if ($p.data('side') === 'out') out_type = $(this).data('val'); else in_type = $(this).data('val'); load(); });
    page.main.on('click', '.db-card', function() { frappe.set_route('Form', 'Rental Reservation', $(this).data('name')); });
    page.main.on('click', '#late-out-btn', () => show_late_modal('Overdue Outbound Dispatches', last_data ? last_data.late_out : []));
    page.main.on('click', '#late-in-btn', () => show_late_modal('Overdue Inbound Returns', last_data ? last_data.late_in : []));
    page.main.on('click', '#tv-toggle', function() {
        tv_mode = !tv_mode;
        $('body').toggleClass('db-tv-active', tv_mode);
        $(this).text(tv_mode ? 'Exit TV Mode' : 'TV Full-Screen Mode');
        if (tv_mode && !document.fullscreenElement && document.documentElement.requestFullscreen) {
            document.documentElement.requestFullscreen().catch(() => {});
        } else if (!tv_mode && document.fullscreenElement && document.exitFullscreen) {
            document.exitFullscreen().catch(() => {});
        }
    });
    document.addEventListener('fullscreenchange', () => {
        if (!document.fullscreenElement && tv_mode) {
            tv_mode = false;
            $('body').removeClass('db-tv-active');
            page.main.find('#tv-toggle').text('TV Full-Screen Mode');
        }
    });
    page.set_secondary_action('Refresh', load);
    load();
    setInterval(() => { if (cur_page && cur_page.page === page && !document.hidden) load(); }, 60000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden && cur_page && cur_page.page === page) load(); });
    frappe.realtime.on("rental_schedule_updated", () => { if (cur_page && cur_page.page === page) load(); });
};
