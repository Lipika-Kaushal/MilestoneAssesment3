/* Role workspaces. Every number on these pages comes from a platform API; where
   the backend has no endpoint for something, the page says so instead of inventing it. */
(function (A) {
  "use strict";
  const { html, icon, fmt } = A;
  /* Server audit timestamps are naive UTC; slot times are local clinic time. */
  const utc = (v) => (v && !/[zZ]|[+-]\d\d:\d\d$/.test(v) ? v + "Z" : v);
  const todayIso = () => fmt.iso(new Date());
  const ACTIVE = ["booked", "checked_in", "in_consultation"];
  const apptTime = (a) => (a.slot_id ? a.slot_start : utc(a.checked_in_at || a.slot_start));
  const docName = (docs, id) => docs[id]?.name || id || "Next available";

  /* ================================================================ PATIENT */
  A.view("home", async (el) => {
    const me = A.session.me, pid = me.patient_id;
    A.render(el, html`${A.pageHead(fmt.day(new Date()), html`${A.greeting()}.`)}${A.skeleton(6)}`);
    const d = await A.settle({ p: () => A.patient(pid), appts: () => A.get("/v1/appointments", { page_size: 200 }), notes: () => A.get("/v1/notifications", { recipient_id: pid, limit: 20 }),
      docs: A.doctors, depts: A.depts, prefs: () => A.get(`/v1/patients/${pid}/preferences`) });
    const docs = A.failed(d.docs) ? {} : d.docs, appts = A.failed(d.appts) ? [] : d.appts.items;
    const first = d.p?.full_name ? d.p.full_name.split(" ")[0] : me.username;
    const startOfToday = new Date(); startOfToday.setHours(0, 0, 0, 0);
    const upcoming = appts.filter((a) => ACTIVE.includes(a.status) && new Date(apptTime(a)) >= startOfToday).sort((a, b) => new Date(apptTime(a)) - new Date(apptTime(b)));
    const next = upcoming[0];
    const notes = A.failed(d.notes) ? [] : d.notes;
    const nextPanel = next ? html`<div class="feature"><span class="arc"></span>
        <p class="overline">${next.status === "checked_in" ? "You're checked in" : "Your next visit"}</p>
        <h3>${A.deptName(next.department)} with ${docName(docs, next.doctor_id)}</h3>
        <p class="muted" style="margin-top:6px">${fmt.day(apptTime(next))} at ${fmt.time(apptTime(next))} · ${next.status === "booked" ? fmt.relTo(apptTime(next)) : fmt.title(next.status)}</p>
        <div class="meta"><div><small>Reference</small><b>${next.appointment_id}</b></div><div><small>Status</small><b>${fmt.title(next.status)}</b></div>
          ${next.status === "checked_in" ? html`<div><small>Waiting since</small><b>${fmt.time(utc(next.checked_in_at))}</b></div>` : html`<div><small>Reminders</small><b>${d.prefs?.preferences?.reminder_channel?.toUpperCase() || "SMS"}</b></div>`}</div>
        ${next.status === "checked_in" ? html`<p class="muted" style="margin-top:16px;font-size:.8125rem">The hospital system doesn't publish live queue positions yet; the nurse will call you by name.</p>`
          : html`<div class="row" style="margin-top:22px"><a class="btn light" href="#/app/book?reschedule=${next.appointment_id}">Reschedule</a><button class="btn ghost" style="--fg:#BBC9AE" data-cancel="${next.appointment_id}">Cancel visit</button></div>`}</div>`
      : html`<div class="feature"><span class="arc"></span><p class="overline">No visits booked</p><h3>When you need us, we're a few taps away.</h3><div class="row" style="margin-top:22px"><a class="btn light" href="#/app/book">Book a visit ${icon("arrow")}</a><a class="btn ghost" style="--fg:#BBC9AE" href="#/app/saru">Not sure where to go?</a></div></div>`;
    const past = appts.filter((a) => !upcoming.includes(a)).length;
    A.render(el, html`${A.pageHead(fmt.day(new Date()), html`${A.greeting()}, <em>${first}.</em>`, "Here's everything about your care at a glance.", html`<a class="btn" href="#/app/book">${icon("plus")} Book a visit</a>`)}
      <div class="ledger">
        <div class="split">${nextPanel}
          <div class="stack"><div class="strip grid2">
              <div><p class="k">Upcoming</p><p class="v">${upcoming.length}</p></div><div><p class="k">Past visits</p><p class="v">${past}</p></div>
              <div><p class="k">Messages</p><p class="v">${notes.length}</p></div><div><p class="k">Language</p><p class="v" style="font-size:1.25rem">${(d.prefs?.preferences?.language || "en").toUpperCase()}</p></div></div>
            <div class="panel tint row" style="flex-wrap:nowrap"><div style="width:54px;flex:none">${A.saru("", "", "Saru")}</div><div><b>Unsure which doctor to see?</b><p class="muted" style="font-size:.875rem">Saru can point you to the right department and flags emergencies to a nurse.</p><a class="btn tertiary sm" href="#/app/saru" style="padding-left:0">Ask Saru ${icon("arrow")}</a></div></div></div></div>
        <div class="split">
          <section>${A.secTitle("01", "Your care journey", html`<a class="btn tertiary sm" href="#/app/visits">All visits</a>`)}
            ${appts.length ? html`<ol class="timeline">${appts.slice().sort((a, b) => new Date(apptTime(b)) - new Date(apptTime(a))).slice(0, 6).map((a) => html`<li class="${a === next ? "now" : ["completed", "in_consultation"].includes(a.status) ? "done" : ["cancelled", "no_show"].includes(a.status) ? "cancel" : ""}">
                <p class="when">${fmt.dt(apptTime(a))}</p><p class="what">${A.deptName(a.department)} · ${docName(docs, a.doctor_id)}</p><div class="row">${A.badge(a.status)}<span class="faint" style="font-size:.75rem">${a.appointment_id}</span></div></li>`)}</ol>`
              : A.empty("Your journey starts here", "Book your first visit and it will appear on this timeline.", html`<a class="btn sm" href="#/app/book">Book a visit</a>`, true)}</section>
          <section>${A.secTitle("02", "Messages")}
            ${A.failed(d.notes) ? A.errorState(d.notes.__error, "messages") : notes.length ? html`<ul class="rows">${notes.slice(0, 6).map((n) => html`<li><span class="ico ${n.status === "failed" ? "clay" : ""}">${icon(n.channel === "email" ? "chat" : "bell")}</span><div class="grow"><b style="font-size:.875rem">${fmt.title(n.template)}</b><div class="cell-sub">${n.channel.toUpperCase()} · ${n.sent_at ? `sent ${fmt.ago(utc(n.sent_at))}` : `scheduled ${fmt.dt(n.scheduled_for)}`}</div></div>${A.badge(n.status)}</li>`)}</ul>`
              : A.empty("No messages yet", "Booking confirmations and reminders will appear here.", "", true)}</section></div>
        <section>${A.secTitle("03", "Find a department")}
          <div class="chips">${(A.failed(d.depts) ? [] : d.depts).map((x) => html`<a class="chip" style="text-decoration:none;color:inherit" href="#/app/book?dept=${x.code}">${x.name}</a>`)}</div></section>
      </div>`);
    A.on(el, "[data-cancel]", "click", async (e, b) => {
      if (!(await A.confirm("Cancel this visit?", "Your slot will be released for someone else. You can book again at any time.", { label: "Cancel visit", kind: "danger", cancel: "Keep visit" }))) return;
      await A.busy(b, () => A.post(`/v1/appointments/${b.dataset.cancel}/cancel`), "Your visit was cancelled").then(() => A.VIEWS.home(el)).catch(() => {});
    });
  });

  A.view("visits", async (el) => {
    let filter = "upcoming";
    A.render(el, html`${A.pageHead("My visits", html`Every visit, <em>in one place.</em>`, "", html`<a class="btn" href="#/app/book">${icon("plus")} Book a visit</a>`)}
      <div class="toolbar"><div class="seg" role="group" aria-label="Filter visits">${["upcoming", "past", "all"].map((f) => html`<button data-f="${f}" aria-pressed="${f === filter}">${fmt.title(f)}</button>`)}</div></div><div id="t">${A.skeleton(5)}</div>`);
    const [r, docs] = await Promise.all([A.get("/v1/appointments", { page_size: 200 }).catch((e) => ({ __error: e })), A.doctors().catch(() => ({}))]);
    await A.depts().catch(() => []);
    if (r.__error) return A.render(A.$("#t", el), A.errorState(r.__error, "your visits"));
    const now = new Date(); now.setHours(0, 0, 0, 0);
    const pick = () => r.items.filter((a) => filter === "all" || (filter === "upcoming" ? ACTIVE.includes(a.status) && new Date(apptTime(a)) >= now : !(ACTIVE.includes(a.status) && new Date(apptTime(a)) >= now)));
    const tbl = A.table(A.$("#t", el), { rows: pick(), pageSize: 8, search: (a) => `${a.appointment_id} ${a.department} ${docName(docs, a.doctor_id)} ${a.status}`,
      empty: A.empty("No visits here", filter === "upcoming" ? "You have nothing booked." : "", html`<a class="btn sm" href="#/app/book">Book a visit</a>`, true),
      cols: [{ key: "slot_start", label: "When", sort: true, sortVal: (a) => apptTime(a), render: (a) => html`<div class="cell-main">${fmt.date(apptTime(a))}</div><div class="cell-sub">${fmt.time(apptTime(a))}</div>` },
        { key: "department", label: "Department", sort: true, render: (a) => A.deptName(a.department) }, { key: "doctor_id", label: "Doctor", render: (a) => docName(docs, a.doctor_id) },
        { key: "status", label: "Status", sort: true, render: (a) => A.badge(a.status) }, { key: "appointment_id", label: "Reference" },
        { key: "x", label: "", cls: "actions", render: (a) => (a.status === "booked" ? html`<a class="btn secondary sm" href="#/app/book?reschedule=${a.appointment_id}">Reschedule</a><button class="btn ghost sm" data-cancel="${a.appointment_id}">Cancel</button>` : "") }] });
    A.on(el, "[data-f]", "click", (e, b) => { filter = b.dataset.f; A.$$("[data-f]", el).forEach((x) => x.setAttribute("aria-pressed", x === b)); tbl.redraw(pick()); });
    el.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-cancel]"); if (!b) return;
      if (!(await A.confirm("Cancel this visit?", "The slot will be released for another patient.", { label: "Cancel visit", kind: "danger", cancel: "Keep visit" }))) return;
      try { const upd = await A.busy(b, () => A.post(`/v1/appointments/${b.dataset.cancel}/cancel`), "Visit cancelled"); Object.assign(r.items.find((a) => a.appointment_id === upd.appointment_id) || {}, upd); tbl.redraw(pick()); } catch (err) { /* toast */ }
    });
  });

  const downloadPdf = async (id, btn) => A.busy(btn, async () => {
    const r = await fetch(`/v1/invoices/${id}/pdf`, { headers: { authorization: "Bearer " + A.session.token } });
    if (!r.ok) throw new A.ApiError(r.status, await r.json().catch(() => null));
    const url = URL.createObjectURL(await r.blob()); const a = document.createElement("a"); a.href = url; a.download = `${id}.pdf`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 4000);
  });
  const invoiceBody = (inv) => html`<div class="stack"><div class="strip"><div><p class="k">Total</p><p class="v">${fmt.money(inv.total)}</p></div><div><p class="k">Paid</p><p class="v">${fmt.money(inv.paid)}</p></div><div><p class="k">Balance</p><p class="v">${fmt.money(Math.max(0, inv.total - inv.paid))}</p></div></div>
    <table class="data"><thead><tr><th>Item</th><th>Qty</th><th style="text-align:right">Amount</th></tr></thead><tbody>${(inv.lines || []).map((l) => html`<tr><td>${l.description || l.item || l.code || "Charge"}</td><td>${l.quantity ?? l.qty ?? 1}</td><td style="text-align:right" class="num">${fmt.money(l.amount ?? l.total ?? l.price)}</td></tr>`)}</tbody></table>
    ${inv.discount ? html`<p class="muted">Discount ${fmt.money(inv.discount)}</p>` : ""}</div>`;
  const explainInvoice = async (inv, btn) => {
    const r = await A.busy(btn, () => A.post("/v1/chat", { message: `Explain invoice ${inv.invoice_id}`, agent: "billing_insurance", context: { invoice_id: inv.invoice_id, patient_id: inv.patient_id } }));
    A.modal({ title: `About invoice ${inv.invoice_id}`, wide: true, body: html`<div class="with-mascot">${A.saru("", "saru-sm")}<div class="bubble" style="max-width:100%"><div class="tag">${icon("feather")} BILLING ASSISTANT · AI-GENERATED</div>${r.reply}${r.citations?.length ? html`<div class="cites">${r.citations.map((c) => html`<span>${c}</span>`)}</div>` : ""}</div></div><p class="faint" style="margin-top:12px;font-size:.75rem">Figures are checked against the invoice before they're shown. Billing staff can answer anything that looks wrong.</p>`, actions: [{ label: "Close" }] });
  };

  A.view("bills", async (el) => {
    const pid = A.session.me.patient_id;
    A.render(el, html`${A.pageHead("Bills", html`Clear charges, <em>no surprises.</em>`, "Every line traces back to a visit, test or medicine.")}<div id="t">${A.skeleton(4)}</div>`);
    try {
      const rows = await A.get("/v1/invoices", { patient_id: pid });
      A.table(A.$("#t", el), { rows, empty: A.empty("No bills yet", "Invoices appear here after a visit or a hospital stay."),
        cols: [{ key: "invoice_id", label: "Invoice", render: (i) => html`<div class="cell-main">${i.invoice_id}</div><div class="cell-sub">${i.type?.toUpperCase()}</div>` },
          { key: "created_at", label: "Date", sort: true, render: (i) => fmt.date(utc(i.created_at)) }, { key: "total", label: "Total", sort: true, render: (i) => html`<span class="num">${fmt.money(i.total)}</span>` },
          { key: "paid", label: "Paid", render: (i) => html`<span class="num">${fmt.money(i.paid)}</span>` }, { key: "status", label: "Status", render: (i) => A.badge(i.status) },
          { key: "x", label: "", cls: "actions", render: (i) => html`<button class="btn secondary sm" data-view="${i.invoice_id}">View</button><button class="btn ghost sm" data-pdf="${i.invoice_id}">PDF</button><button class="btn ghost sm" data-explain="${i.invoice_id}">${icon("feather")} Explain</button>` }] });
      const find = (id) => rows.find((r) => r.invoice_id === id);
      el.addEventListener("click", (e) => {
        const b = e.target.closest("button"); if (!b) return;
        if (b.dataset.view) A.modal({ title: `Invoice ${b.dataset.view}`, body: invoiceBody(find(b.dataset.view)), actions: [{ label: "Close" }] });
        if (b.dataset.pdf) downloadPdf(b.dataset.pdf, b).catch(() => {});
        if (b.dataset.explain) explainInvoice(find(b.dataset.explain), b).catch(() => {});
      });
    } catch (e) { A.render(A.$("#t", el), A.errorState(e, "your bills")); }
  });

  A.view("profile", async (el) => {
    const pid = A.session.me.patient_id;
    A.render(el, A.skeleton(6));
    const d = await A.settle({ p: () => A.get(`/v1/patients/${pid}`), prefs: () => A.get(`/v1/patients/${pid}/preferences`), cons: () => A.get(`/v1/patients/${pid}/consents`) });
    if (A.failed(d.p)) return A.render(el, A.errorState(d.p.__error, "your profile"));
    const p = d.p, pr = d.prefs?.preferences || {};
    const consents = A.failed(d.cons) ? [] : Array.isArray(d.cons) ? d.cons : d.cons.consents || Object.entries(d.cons.consents || d.cons || {}).map(([k, v]) => ({ kind: k, granted: v }));
    A.render(el, html`${A.pageHead(`Patient ${p.patient_id}`, html`${p.full_name}`, `${fmt.title(p.gender)} · born ${fmt.date(p.dob)} · ${A.age(p.dob)} years`)}
      <div class="split even">
        <form id="contact" class="stack" novalidate>${A.secTitle("01", "Contact details")}
          ${A.field("phone", "Mobile number", { value: p.phone || "", attrs: 'autocomplete="tel" inputmode="tel"' })}
          ${A.field("email", "Email", { type: "email", value: p.email || "", attrs: 'autocomplete="email"' })}
          ${A.field("address", "Address", { type: "textarea", value: p.address || "" })}
          ${A.field("insurance_id", "Insurance ID", { value: p.insurance_id || "" })}
          <div><button class="btn">Save contact details</button></div></form>
        <div class="stack rule-left"><form id="prefs" class="stack">${A.secTitle("02", "Preferences")}
            ${A.field("language", "Language", { value: pr.language || "en", options: [{ value: "en", label: "English" }, { value: "hi", label: "हिन्दी Hindi" }, { value: "ta", label: "தமிழ் Tamil" }, { value: "te", label: "తెలుగు Telugu" }, { value: "bn", label: "বাংলা Bengali" }, { value: "mr", label: "मराठी Marathi" }] })}
            ${A.field("reminder_channel", "Send reminders by", { value: pr.reminder_channel || "sms", options: [{ value: "sms", label: "SMS" }, { value: "email", label: "Email" }] })}
            <div><button class="btn secondary">Save preferences</button></div></form>
          <section>${A.secTitle("03", "Consents on record")}${consents.length ? html`<ul class="rows">${consents.map((c) => html`<li><span class="ico">${icon("shield")}</span><span class="grow">${fmt.title(c.kind || c.consent || c.type || "consent")}</span>${A.badge(c.granted === false ? "rejected" : "approved", c.granted === false ? "Withdrawn" : "Given")}</li>`)}</ul>` : html`<p class="faint">No consents recorded.</p>`}</section></div></div>`);
    A.$("#contact", el).addEventListener("submit", async (e) => {
      e.preventDefault(); const f = e.currentTarget;
      const v = A.validate(f, { phone: [(x) => (!x || /^\+?[\d\s-]{8,20}$/.test(x) ? null : "Enter 8–20 digits")], email: [(x) => (!x || /^\S+@\S+\.\S+$/.test(x) ? null : "Enter a valid email")] });
      if (!v) return;
      const body = Object.fromEntries(Object.entries(v).filter(([, x]) => x !== ""));
      await A.busy(A.$("button", f), () => A.put(`/v1/patients/${pid}`, body), "Contact details saved").catch(() => {});
      A.cache.patients = {};
    });
    A.$("#prefs", el).addEventListener("submit", (e) => { e.preventDefault(); A.busy(A.$("button", e.currentTarget), () => A.put(`/v1/patients/${pid}/preferences`, A.formData(e.currentTarget)), "Preferences saved").catch(() => {}); });
  });

  /* ================================================================ FRONT DESK (receptionist, nurse) */
  A.view("desk", async (el) => {
    const role = A.session.me.role, isRec = role === "receptionist";
    let st = { status: "", dept: "" }, rows = [], names = {}, tbl, docs = {};
    A.render(el, html`${A.pageHead(fmt.day(new Date()), isRec ? html`Front desk, <em>today.</em>` : html`Arrivals &amp; <em>check-in</em>`, "", html`<span class="live" id="live"></span>${isRec ? html`<button class="btn" id="walkin">${icon("ticket")} Walk-in token</button><a class="btn secondary" href="#/app/book">${icon("calendar")} Book</a>` : ""}`)}
      <div class="ledger"><div id="strip">${A.skeleton(2)}</div>
        <section>${A.secTitle("01", "Waiting room by department")}<div id="board">${A.skeleton(2)}</div></section>
        <section>${A.secTitle("02", "Today's list", html`<div class="seg" role="group" aria-label="Status">${[["", "All"], ["booked", "Expected"], ["checked_in", "Waiting"], ["done", "Seen / closed"]].map(([v, l]) => html`<button data-st="${v}" aria-pressed="${v === st.status}">${l}</button>`)}</div><select class="input" id="dept" style="width:auto;min-height:36px" aria-label="Department"><option value="">All departments</option></select>`)}
          <div id="list">${A.skeleton(6)}</div></section></div>`);
    const depts = await A.depts().catch(() => []);
    A.$("#dept", el).insertAdjacentHTML("beforeend", depts.map((d) => `<option value="${A.esc(d.code)}">${A.esc(d.name)}</option>`).join(""));
    docs = await A.doctors().catch(() => ({}));
    const visible = () => rows.filter((a) => (!st.dept || a.department === st.dept) && (!st.status || (st.status === "done" ? !["booked", "checked_in"].includes(a.status) : a.status === st.status)));
    const waitMin = (a) => (a.checked_in_at ? Math.max(0, Math.round((Date.now() - new Date(utc(a.checked_in_at))) / 60000)) : 0);
    const drawTop = () => {
      const c = (s) => rows.filter((a) => a.status === s).length;
      A.render(A.$("#strip", el), html`<div class="strip"><div><p class="k">On today's list</p><p class="v">${rows.length}</p></div><div><p class="k">Expected</p><p class="v">${c("booked")}</p></div><div><p class="k">Waiting now</p><p class="v">${c("checked_in")}</p><p class="d">longest ${Math.max(0, ...rows.filter((a) => a.status === "checked_in").map(waitMin))} min</p></div><div><p class="k">With doctor</p><p class="v">${c("in_consultation")}</p></div><div><p class="k">No-shows</p><p class="v">${c("no_show")}</p></div></div>`);
      const by = {}; rows.forEach((a) => { const g = (by[a.department] ||= { waiting: 0, total: 0, longest: 0 }); g.total++; if (a.status === "checked_in") { g.waiting++; g.longest = Math.max(g.longest, waitMin(a)); } });
      const entries = Object.entries(by).sort((a, b) => b[1].waiting - a[1].waiting);
      A.render(A.$("#board", el), entries.length ? html`<div class="queues">${entries.map(([k, g]) => html`<div><p class="dept">${A.deptName(k)}</p><p class="big num">${g.waiting}</p><p class="faint" style="font-size:.75rem">waiting · ${g.total} today${g.waiting ? ` · longest ${g.longest} min` : ""}</p><div class="bar"><i class="${g.longest > 30 ? "hot" : ""}" style="width:${g.total ? Math.round((g.waiting / g.total) * 100) : 0}%"></i></div></div>`)}</div>`
        : A.empty("A quiet morning", "No appointments are on today's list yet. Walk-ins and bookings appear here as they happen.", "", true));
    };
    const load = async (flash) => {
      try {
        const r = await A.get("/v1/appointments", { date: todayIso(), page_size: 200 });
        // Walk-ins carry a UTC timestamp, so also fetch yesterday/tomorrow edges is unnecessary: the service files them under today.
        rows = r.items; names = await A.patientNames(rows.map((a) => a.patient_id));
        drawTop();
        const cols = [{ key: "slot_start", label: "Time", sort: true, sortVal: (a) => apptTime(a), render: (a) => html`<div class="cell-main num">${fmt.time(apptTime(a))}</div><div class="cell-sub">${a.slot_id ? "Booked" : "Walk-in"}</div>` },
          { key: "patient_id", label: "Patient", sort: true, sortVal: (a) => names[a.patient_id], render: (a) => html`<div class="cell-main">${names[a.patient_id]}</div><div class="cell-sub">${a.patient_id}</div>` },
          { key: "department", label: "Department", sort: true, render: (a) => html`${A.deptName(a.department)}<div class="cell-sub">${docName(docs, a.doctor_id)}</div>` },
          { key: "status", label: "Status", sort: true, render: (a) => html`${A.badge(a.status)}${a.status === "checked_in" ? html`<div class="cell-sub">${waitMin(a)} min waiting</div>` : ""}` },
          { key: "appointment_id", label: "Token", render: (a) => html`<span class="num" style="font-weight:600">${a.appointment_id}</span>` },
          { key: "x", label: "", cls: "actions", render: (a) => (a.status === "booked" ? html`<button class="btn sm" data-act="checkin" data-id="${a.appointment_id}">${icon("door")} Check in</button>${isRec ? html`<button class="btn ghost sm" data-act="noshow" data-id="${a.appointment_id}" data-tip="Mark no-show">${icon("x")}</button>` : ""}` : "") }];
        const opts = { rows: visible(), cols, pageSize: 12, rowKey: (a) => a.appointment_id, flash, search: (a) => `${names[a.patient_id]} ${a.patient_id} ${a.appointment_id} ${a.department}`,
          empty: A.empty("Nobody matches", "Try another filter.", "", true) };
        if (!tbl) tbl = A.table(A.$("#list", el), opts); else tbl.redraw(visible());
      } catch (e) { A.render(A.$("#list", el), A.errorState(e, "today's list")); }
    };
    await load();
    A.liveLabel(A.$("#live", el));
    A.every(20000, async () => { await load(); A.liveLabel(A.$("#live", el)); });
    A.on(el, "[data-st]", "click", (e, b) => { st.status = b.dataset.st; A.$$("[data-st]", el).forEach((x) => x.setAttribute("aria-pressed", x === b)); tbl && tbl.redraw(visible()); });
    A.$("#dept", el).addEventListener("change", (e) => { st.dept = e.target.value; tbl && tbl.redraw(visible()); });
    el.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-act]"); if (!b) return;
      const id = b.dataset.id;
      if (b.dataset.act === "checkin") await A.busy(b, () => A.post(`/v1/appointments/${id}/checkin`), (a) => `${names[a.patient_id] || "Patient"} checked in`).then(() => { tbl = null; load(id); }).catch(() => {});
      if (b.dataset.act === "noshow" && (await A.confirm("Mark as no-show?", "Use this only after the appointment time has passed and the patient hasn't arrived.", { label: "Mark no-show", kind: "danger", cancel: "Not yet" })))
        await A.busy(b, () => A.post(`/v1/appointments/${id}/no-show`), "Marked as no-show").then(() => { tbl = null; load(id); }).catch(() => {});
    });
    A.$("#walkin", el)?.addEventListener("click", () => walkIn(depts, () => { tbl = null; load(); }));
  });

  const walkIn = (depts, done, pid = "") => A.modal({ title: "Issue a walk-in token",
    body: html`<form class="stack" novalidate>${A.field("patient_id", "Patient ID", { value: pid, hint: "Find it on the Patients page, or register the patient first.", required: true, attrs: 'autocomplete="off" placeholder="P-1002"' })}
      ${A.field("department", "Department", { options: depts.map((d) => ({ value: d.code, label: d.name })) })}</form>`,
    actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Issue token", run: async (m) => {
      const v = A.validate(A.$("form", m), { patient_id: [A.req("Patient ID"), (x) => (/^P-\d{4,6}$/i.test(x.trim()) ? null : "Use the format P-1234")] });
      if (!v) return false;
      const a = await A.post("/v1/appointments/walk-in", { patient_id: v.patient_id.trim().toUpperCase(), department: v.department });
      setTimeout(() => A.modal({ title: "Token issued", body: html`<div class="stack" style="text-align:center;justify-items:center;display:grid"><p class="overline">${A.deptName(a.department)}</p><span class="token" style="font-size:2rem;padding:14px 26px">${a.appointment_id}</span><p class="muted">Checked in and waiting. Please hand this token to the patient.</p></div>`, actions: [{ label: "Done" }] }), 50);
      done && done(); return a; } }] });

  A.view("register", async (el) => {
    const depts = await A.depts().catch(() => []);
    const maxDob = todayIso();
    A.render(el, html`${A.pageHead("Registration", html`Welcome a <em>new patient.</em>`, "Use synthetic details only in this training build. Duplicate records are detected by name, date of birth and phone.")}
      <div class="split"><form id="reg" class="stack" novalidate>
          <div class="form-grid">
            ${A.field("full_name", "Full name", { required: true, full: true, attrs: 'autocomplete="off" maxlength="128"' })}
            ${A.field("dob", "Date of birth", { type: "date", required: true, attrs: `max="${maxDob}"` })}
            ${A.field("gender", "Gender", { options: [{ value: "", label: "Select…" }, "female", "male", "other", "unknown"].map((g) => (typeof g === "string" ? { value: g, label: fmt.title(g) } : g)) })}
            ${A.field("phone", "Mobile number", { required: true, attrs: 'inputmode="tel" placeholder="+91 98xxx xxxxx"' })}
            ${A.field("email", "Email", { type: "email" })}
            ${A.field("address", "Address", { type: "textarea", full: true })}
            ${A.field("insurance_id", "Insurance ID", { hint: "Optional" })}</div>
          <fieldset class="panel tint" style="border:0"><legend class="label" style="padding:0">Consent</legend>
            <label class="check" style="margin-top:8px"><input type="checkbox" name="treatment"> Patient consents to treatment <span class="faint">(required)</span></label><br>
            <label class="check"><input type="checkbox" name="communication" checked> Patient agrees to appointment reminders</label>
            <p class="err" id="consent-err" style="color:var(--error);font-size:.75rem;display:none">Treatment consent must be recorded before registering.</p></fieldset>
          <div class="row"><button class="btn lg">Register patient</button><button type="reset" class="btn ghost">Clear form</button></div></form>
        <aside id="side" class="rule-left">${A.empty("New record", "Once saved, you can book an appointment or issue a walk-in token straight away.", "", true)}</aside></div>`);
    const f = A.$("#reg", el);
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const v = A.validate(f, { full_name: [A.req("Full name"), (x) => (x.trim().length >= 2 ? null : "Enter the full name")], dob: [A.req("Date of birth"), (x) => (x > maxDob ? "Date of birth can't be in the future" : null)],
        gender: [A.req("Gender")], phone: [A.req("Mobile number"), (x) => (/^\+?[\d\s-]{8,20}$/.test(x) ? null : "Enter 8–20 digits")], email: [(x) => (!x || /^\S+@\S+\.\S+$/.test(x) ? null : "Enter a valid email")] });
      const consentOk = f.elements.treatment.checked;
      A.$("#consent-err", el).style.display = consentOk ? "none" : "block";
      if (!v || !consentOk) return;
      const body = { full_name: v.full_name.trim(), dob: v.dob, gender: v.gender, phone: v.phone.trim(), email: v.email || null, address: v.address || null, insurance_id: v.insurance_id || null,
        consents: { treatment: true, communication: f.elements.communication.checked } };
      try {
        const r = await A.busy(A.$("button.lg", f), () => A.post("/v1/patients", body));
        const pid = r.patient_id;
        A.render(A.$("#side", el), html`<div class="feature"><span class="arc"></span><p class="overline">Registered</p><h3>${body.full_name}</h3><div class="meta"><div><small>Patient ID</small><b>${pid}</b></div><div><small>Age</small><b>${A.age(body.dob)} yrs</b></div></div>
          <div class="row" style="margin-top:20px"><a class="btn light" href="#/app/book?patient=${pid}">Book appointment</a><button class="btn ghost" style="--fg:#BBC9AE" id="tok">Walk-in token</button></div></div>`);
        A.$("#tok", el).addEventListener("click", () => walkIn(depts, null, pid));
        A.toast(`${body.full_name} registered as ${pid}`, "ok"); f.reset();
      } catch (err) { if (err.status === 409) A.$("#side", el).innerHTML = String(html`<div class="alert warn">${icon("alert")}<span><b>Possible duplicate.</b> ${err.message}. Search the Patients page before creating a new record.</span></div>`); }
    });
  });

  A.view("patients", async (el) => {
    let q = "", page = 1;
    A.render(el, html`${A.pageHead("Patient index", html`Find a <em>patient.</em>`, "Searches are audited. Open a record only when your work needs it.", html`<a class="btn" href="#/app/register">${icon("plus")} Register</a>`)}
      <div class="toolbar"><label class="search grow">${icon("search")}<span class="sr">Search</span><input class="input" id="q" placeholder="Name or patient ID" autocomplete="off"></label></div><div id="res"></div>`);
    const depts = await A.depts().catch(() => []);
    const res = A.$("#res", el);
    const load = async () => {
      A.render(res, A.skeleton(5));
      try {
        const r = await A.get("/v1/patients", { q: q || undefined, page, page_size: 10 });
        const pages = Math.max(1, Math.ceil(r.total / 10));
        A.render(res, r.items.length ? html`<div class="table-wrap"><table class="data"><thead><tr><th>Patient</th><th>ID</th><th>Age</th><th>Gender</th><th></th></tr></thead><tbody>
            ${r.items.map((p) => html`<tr><td class="cell-main">${p.full_name}</td><td class="num">${p.patient_id}</td><td>${A.age(p.dob)}</td><td>${fmt.title(p.gender)}</td>
              <td class="actions"><button class="btn ghost sm" data-view="${p.patient_id}">View</button><a class="btn secondary sm" href="#/app/book?patient=${p.patient_id}">Book</a><button class="btn sm" data-walk="${p.patient_id}">${icon("ticket")} Token</button></td></tr>`)}</tbody></table></div>
            <div class="pager"><span>${r.total} patient${r.total === 1 ? "" : "s"} · page ${page} of ${pages}</span><span class="row"><button class="btn secondary sm" data-pg="-1" ${page === 1 ? A.raw("disabled") : ""}>Previous</button><button class="btn secondary sm" data-pg="1" ${page >= pages ? A.raw("disabled") : ""}>Next</button></span></div>`
          : A.empty("No patients found", "Try a different spelling, or register a new patient.", html`<a class="btn sm" href="#/app/register">Register patient</a>`, true, "think"));
        A.on(res, "[data-pg]", "click", (e, b) => { page += +b.dataset.pg; load(); });
        A.on(res, "[data-walk]", "click", (e, b) => walkIn(depts, null, b.dataset.walk));
        A.on(res, "[data-view]", "click", async (e, b) => {
          const p = await A.busy(b, () => A.get(`/v1/patients/${b.dataset.view}`)).catch(() => null); if (!p) return;
          A.modal({ title: p.full_name, body: html`<dl class="stack" style="margin:0">${[["Patient ID", p.patient_id], ["Born", `${fmt.date(p.dob)} (${A.age(p.dob)} yrs)`], ["Gender", fmt.title(p.gender)], ["Phone", p.phone || "—"], ["Email", p.email || "—"], ["Address", p.address || "—"], ["Insurance", p.insurance_id || "—"], ["Registered", fmt.date(utc(p.created_at))]].map(([k, v]) => html`<div class="row between" style="border-bottom:1px solid var(--line);padding-bottom:8px"><dt class="muted">${k}</dt><dd style="margin:0;font-weight:600">${v}</dd></div>`)}</dl>`,
            actions: [{ label: "Close", kind: "secondary" }, { label: "Book appointment", run: async () => { A.go(`#/app/book?patient=${p.patient_id}`); } }] });
        });
      } catch (e) { A.render(res, A.errorState(e, "patients")); }
    };
    let t; A.$("#q", el).addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { q = e.target.value.trim(); page = 1; load(); }, 250); });
    load();
  });

  A.view("waitlist", async (el) => {
    const depts = await A.depts().catch(() => []);
    A.render(el, html`${A.pageHead("Waitlist", html`First to hear when <em>a slot frees up.</em>`, "When an appointment is cancelled or moved, the slot is offered to the first person waiting for that department and day.")}
      <div class="split"><div id="t">${A.skeleton(4)}</div><form id="wl" class="stack rule-left" novalidate>${A.secTitle("+", "Add to waitlist")}
        ${A.field("patient_id", "Patient ID", { required: true, attrs: 'placeholder="P-1002" autocomplete="off"' })}${A.field("department", "Department", { options: depts.map((d) => ({ value: d.code, label: d.name })) })}
        ${A.field("preferred_date", "Preferred date", { type: "date", value: todayIso(), attrs: `min="${todayIso()}"` })}<div><button class="btn">Add to waitlist</button></div></form></div>`);
    const load = async () => { try { const rows = await A.get("/v1/waitlist"); const names = await A.patientNames(rows.map((r) => r.patient_id));
      A.table(A.$("#t", el), { rows, empty: A.empty("No one is waiting", "Patients join the waitlist from the booking screen when a day is full.", "", true),
        cols: [{ key: "patient_id", label: "Patient", render: (r) => html`<div class="cell-main">${names[r.patient_id]}</div><div class="cell-sub">${r.patient_id}</div>` }, { key: "department", label: "Department", sort: true, render: (r) => A.deptName(r.department) },
          { key: "preferred_date", label: "Preferred day", sort: true, render: (r) => fmt.date(r.preferred_date) }, { key: "status", label: "Status", render: (r) => A.badge(r.status === "waiting" ? "pending" : r.status, fmt.title(r.status)) }] }); }
      catch (e) { A.render(A.$("#t", el), A.errorState(e, "the waitlist")); } };
    A.$("#wl", el).addEventListener("submit", async (e) => { e.preventDefault(); const f = e.currentTarget;
      const v = A.validate(f, { patient_id: [A.req("Patient ID"), (x) => (/^P-\d{4,6}$/i.test(x.trim()) ? null : "Use the format P-1234")] }); if (!v) return;
      await A.busy(A.$("button", f), () => A.post("/v1/waitlist", { ...v, patient_id: v.patient_id.trim().toUpperCase() }), "Added to the waitlist").then(load).catch(() => {}); });
    load();
  });

  /* ================================================================ DOCTOR */
  A.view("today", async (el) => {
    const me = A.session.me;
    A.render(el, html`${A.pageHead(fmt.day(new Date()), html`${A.greeting()}, <em>doctor.</em>`, "", html`<span class="live" id="live"></span>`)}${A.skeleton(6)}`);
    const load = async () => {
      const d = await A.settle({ ap: () => A.get("/v1/appointments", { date: todayIso(), page_size: 200 }), al: () => A.get("/v1/lab/critical-alerts"), docs: A.doctors, depts: A.depts });
      const docs = A.failed(d.docs) ? {} : d.docs, mine = docs[me.doctor_id];
      const appts = A.failed(d.ap) ? [] : d.ap.items.filter((a) => a.doctor_id === me.doctor_id || (!a.doctor_id && mine && a.department === mine.department));
      const names = await A.patientNames(appts.map((a) => a.patient_id));
      const alerts = A.failed(d.al) ? [] : d.al.filter((x) => x.status !== "acknowledged" && (!x.doctor_id || x.doctor_id === me.doctor_id));
      const waiting = appts.filter((a) => a.status === "checked_in");
      const c = (s) => appts.filter((a) => a.status === s).length;
      A.render(el, html`${A.pageHead(fmt.day(new Date()), html`${A.greeting()}, <em>${(mine?.name || "Doctor").replace("Dr. ", "Dr. ")}.</em>`, mine ? `${A.deptName(mine.department)} · ${me.doctor_id}` : "", html`<span class="live" id="live"></span><a class="btn" href="#/app/consult">${icon("note")} Open a record</a>`)}
        <div class="ledger"><div class="strip"><div><p class="k">On your list</p><p class="v">${appts.length}</p></div><div><p class="k">Waiting for you</p><p class="v">${waiting.length}</p></div><div><p class="k">In consultation</p><p class="v">${c("in_consultation")}</p></div><div><p class="k">Still expected</p><p class="v">${c("booked")}</p></div><div><p class="k">Critical lab alerts</p><p class="v" style="${alerts.length ? "color:var(--clay-700)" : ""}">${alerts.length}</p></div></div>
          ${alerts.length ? html`<div class="alert bad">${icon("alert")}<span><b>${alerts.length} critical result${alerts.length > 1 ? "s" : ""} need${alerts.length > 1 ? "" : "s"} your acknowledgement.</b> <a href="#/app/alerts">Review now</a></span></div>` : ""}
          <div class="split"><section>${A.secTitle("01", "Today's schedule")}
              ${appts.length ? html`<ol class="timeline">${appts.sort((a, b) => new Date(apptTime(a)) - new Date(apptTime(b))).map((a) => html`<li class="${a.status === "checked_in" ? "now" : ["in_consultation", "completed"].includes(a.status) ? "done" : ["cancelled", "no_show"].includes(a.status) ? "cancel" : ""}">
                  <p class="when">${fmt.time(apptTime(a))} · ${a.slot_id ? "booked" : "walk-in"}</p><div class="row between"><p class="what">${names[a.patient_id]} <span class="faint" style="font-weight:400">${a.patient_id}</span></p>
                  <span class="row">${A.badge(a.status)}${a.status === "checked_in" ? html`<button class="btn sm" data-start="${a.appointment_id}" data-pid="${a.patient_id}">Start consultation ${icon("arrow")}</button>` : a.status === "in_consultation" ? html`<a class="btn secondary sm" href="#/app/consult?patient=${a.patient_id}&appt=${a.appointment_id}">Continue</a>` : ""}</span></div></li>`)}</ol>`
                : A.empty("No patients booked with you today", "Bookings and walk-ins for your department appear here as they arrive.", "", true)}</section>
            <aside class="rule-left stack">${A.secTitle("02", "Waiting room")}${waiting.length ? html`<ul class="rows">${waiting.map((a) => html`<li><span class="ico clay">${A.initials(names[a.patient_id])}</span><div class="grow"><b>${names[a.patient_id]}</b><div class="cell-sub">waiting ${Math.max(0, Math.round((Date.now() - new Date(utc(a.checked_in_at))) / 60000))} min · token ${a.appointment_id}</div></div></li>`)}</ul>` : html`<p class="faint">Nobody is waiting right now.</p>`}
              <div class="panel tint"><b>Need a second opinion on urgency?</b><p class="muted" style="font-size:.875rem;margin:4px 0 10px">Triage assist applies the hospital protocol and shows its reasoning.</p><a class="btn secondary sm" href="#/app/triage">Open triage assist</a></div></aside></div></div>`);
      A.liveLabel(A.$("#live", el));
      A.on(el, "[data-start]", "click", (e, b) => A.busy(b, () => A.post(`/v1/appointments/${b.dataset.start}/start`), "Consultation started").then(() => A.go(`#/app/consult?patient=${b.dataset.pid}&appt=${b.dataset.start}`)).catch(() => {}));
    };
    await load();
    A.every(30000, load);
  });

  A.view("consult", async (el, p) => {
    const me = A.session.me;
    const pid = (p.query.get("patient") || "").toUpperCase(), apptId = p.query.get("appt");
    if (!pid) {
      A.render(el, html`${A.pageHead("Consultation", html`Whose record <em>are you opening?</em>`, "Opening a record is logged with your name and purpose.")}
        <label class="search">${icon("search")}<span class="sr">Search</span><input class="input" id="q" placeholder="Patient name or ID" autocomplete="off"></label><div id="res" style="margin-top:16px"></div>`);
      let t; A.$("#q", el).addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(async () => { const q = e.target.value.trim(); const res = A.$("#res", el); if (q.length < 2) return A.render(res, "");
        try { const r = await A.get("/v1/patients", { q, page_size: 8 }); A.render(res, r.items.length ? html`<ul class="rows">${r.items.map((x) => html`<li><span class="ico">${A.initials(x.full_name)}</span><div class="grow"><b>${x.full_name}</b><div class="cell-sub">${x.patient_id} · ${A.age(x.dob)} yrs</div></div><a class="btn sm" href="#/app/consult?patient=${x.patient_id}">Open record</a></li>`)}</ul>` : A.empty("No match", "", "", true, "think")); }
        catch (err) { A.render(res, A.errorState(err, "patients")); } }, 250); });
      A.$("#q", el).focus(); return;
    }
    A.render(el, A.skeleton(8));
    const docs = await A.doctors().catch(() => ({})); await A.depts().catch(() => []);
    const d = await A.settle({ pt: () => A.get(`/v1/patients/${pid}`), al: () => A.get(`/v1/allergies/${pid}`), enc: () => A.get("/v1/encounters", { patient_id: pid }), tests: () => A.get("/v1/lab/tests"), drugs: () => A.get("/v1/pharmacy/drugs") });
    if (A.failed(d.pt)) return A.render(el, A.errorState(d.pt.__error, "this patient"));
    const pt = d.pt, encs = (A.failed(d.enc) ? [] : d.enc).slice().sort((a, b) => new Date(utc(b.opened_at || b.created_at)) - new Date(utc(a.opened_at || a.created_at)));
    const allergies = A.failed(d.al) ? [] : d.al;
    let cur = encs.find((e) => e.status === "open") || encs[0];
    const dept = docs[me.doctor_id]?.department || "general_medicine";
    const draw = async () => {
      let rec = null;
      if (cur) rec = await A.get(`/v1/encounters/${cur.encounter_id}/record`).catch(() => null);
      const open = cur && cur.status === "open";
      A.render(el, html`<header class="page-head"><div><p class="overline">${pt.patient_id} · ${fmt.title(pt.gender)} · ${A.age(pt.dob)} years</p><h1>${pt.full_name}</h1>
          <div class="row" style="margin-top:10px">${allergies.length ? allergies.map((a) => html`<span class="badge bad">Allergy: ${a.substance}${a.severity ? ` (${a.severity})` : ""}</span>`) : html`<span class="badge ok">No known allergies recorded</span>`}</div></div>
          <div class="row">${open ? html`<button class="btn secondary" data-a="note">${icon("note")} Note</button><button class="btn secondary" data-a="vitals">${icon("pulse")} Vitals</button><button class="btn secondary" data-a="order">${icon("flask")} Order tests</button><button class="btn secondary" data-a="rx">${icon("pill")} Prescribe</button>` : html`<button class="btn" data-a="open">${icon("plus")} Start encounter</button>`}</div></header>
        <div class="split"><div class="ledger" style="gap:36px">
          ${!rec ? A.empty(cur ? "Record unavailable" : "No encounters yet", cur ? "This encounter record couldn't be loaded." : "Start an encounter to record notes, vitals, orders and prescriptions.", "", true)
            : html`<section>${A.secTitle("01", "Vital signs")}${rec.vitals.length ? html`<div class="strip compact">${(() => { const v = rec.vitals[rec.vitals.length - 1]; return [["Temp", v.temperature_c, "°C"], ["Pulse", v.pulse, "bpm"], ["BP", v.bp_systolic ? `${v.bp_systolic}/${v.bp_diastolic}` : null, "mmHg"], ["Resp.", v.resp_rate, "/min"], ["SpO₂", v.spo2, "%"]].map(([k, x, u]) => html`<div><p class="k">${k}</p><p class="v">${x ?? "—"}<small>${x != null ? u : ""}</small></p></div>`); })()}</div><p class="faint" style="font-size:.75rem;margin-top:6px">Latest of ${rec.vitals.length} reading${rec.vitals.length > 1 ? "s" : ""} · ${fmt.ago(utc(rec.vitals[rec.vitals.length - 1].recorded_at || rec.vitals[rec.vitals.length - 1].created_at))}</p>` : html`<p class="faint">No vitals recorded for this encounter.</p>`}</section>
              <section>${A.secTitle("02", "Notes")}${rec.notes.length ? html`<ul class="rows">${rec.notes.map((n) => html`<li style="align-items:flex-start"><span class="ico">${icon("note")}</span><div class="grow"><div class="cell-sub">${fmt.title(n.kind)} · v${n.version} · ${fmt.ago(utc(n.updated_at || n.created_at))}</div><p style="white-space:pre-wrap">${n.text}</p></div></li>`)}</ul>` : html`<p class="faint">No notes yet.</p>`}</section>
              <section>${A.secTitle("03", "Orders & prescriptions")}
                ${rec.orders.length || rec.prescriptions.length ? html`<ul class="rows">${rec.orders.map((o) => html`<li><span class="ico brass">${icon("flask")}</span><div class="grow"><b>${(o.tests || []).map((c) => (A.failed(d.tests) ? c : d.tests.find((t) => t.code === c)?.name || c)).join(", ")}</b><div class="cell-sub">${o.order_id}</div></div>${A.badge(o.status)}</li>`)}
                  ${rec.prescriptions.map((x) => html`<li><span class="ico clay">${icon("pill")}</span><div class="grow"><b>${(x.items || []).map((i) => `${i.drug_code} ${i.dose_mg} mg × ${i.frequency_per_day}/day, ${i.days} d`).join(" · ")}</b><div class="cell-sub">${x.prescription_id}</div></div>${A.badge(x.status || "pending")}</li>`)}</ul>` : html`<p class="faint">Nothing ordered yet.</p>`}</section>
              ${rec.triage?.length ? html`<section>${A.secTitle("04", "Triage")}<ul class="rows">${rec.triage.map((t) => html`<li><span class="ico">${icon("pulse")}</span><div class="grow"><b>${fmt.title(t.urgency)} · ${A.deptName(t.department)}</b><div class="cell-sub">${(t.reasons || []).join("; ")}</div></div>${A.badge(t.urgency)}</li>`)}</ul></section>` : ""}`}
        </div>
        <aside class="rule-left stack">${A.secTitle("·", "Encounters")}
          ${encs.length ? html`<ul class="rows">${encs.map((e) => html`<li><button class="btn ${cur && e.encounter_id === cur.encounter_id ? "" : "ghost"} sm" data-enc="${e.encounter_id}">${e.encounter_id}</button><span class="grow cell-sub">${A.deptName(e.department)}</span>${A.badge(e.status === "open" ? "open" : "completed", fmt.title(e.status))}</li>`)}</ul>` : html`<p class="faint">None</p>`}
          ${open ? html`<div class="panel tint stack"><div class="row" style="flex-wrap:nowrap"><div style="width:44px;flex:none">${A.saru("", "", "Saru")}</div><div><b>Draft a visit summary</b><p class="muted" style="font-size:.8125rem">Saru drafts from this record with a source for every statement. It waits for your approval.</p></div></div><button class="btn secondary sm" data-a="summary">${icon("feather")} Draft with Saru</button></div>
            <button class="btn ghost" data-a="close">${icon("check")} Close encounter</button>` : ""}</aside></div>`);
      el.onclick = async (e) => {
        const b = e.target.closest("[data-a],[data-enc]"); if (!b) return;
        if (b.dataset.enc) { cur = encs.find((x) => x.encounter_id === b.dataset.enc); return draw(); }
        const a = b.dataset.a, eid = cur?.encounter_id;
        if (a === "open") { const enc = await A.busy(b, () => A.post("/v1/encounters", { patient_id: pid, department: dept, appointment_id: apptId || undefined }), "Encounter started").catch(() => null); if (enc) { encs.unshift(enc); cur = enc; draw(); } }
        if (a === "note") A.modal({ title: "Add a note", body: html`<div class="stack">${A.field("kind", "Type", { options: ["consultation", "progress", "nursing"].map((k) => ({ value: k, label: fmt.title(k) })) })}${A.field("text", "Note", { type: "textarea", attrs: 'maxlength="5000" rows="6"' })}</div>`,
          actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Save note", run: async (m) => { const text = A.$("textarea", m).value.trim(); if (!text) { A.toast("Write the note first.", "bad"); return false; } await A.post(`/v1/encounters/${eid}/notes`, { text, kind: A.$("select", m).value }); A.toast("Note saved", "ok"); draw(); } }] });
        if (a === "vitals") A.modal({ title: "Record vital signs", body: html`<form class="form-grid">${[["temperature_c", "Temperature (°C)", "30", "45", "0.1"], ["pulse", "Pulse (bpm)", "20", "250", "1"], ["bp_systolic", "BP systolic", "50", "260", "1"], ["bp_diastolic", "BP diastolic", "30", "160", "1"], ["resp_rate", "Respiratory rate", "4", "60", "1"], ["spo2", "SpO₂ (%)", "50", "100", "1"]].map(([n, l, mn, mx, s]) => A.field(n, l, { type: "number", attrs: `min="${mn}" max="${mx}" step="${s}"` }))}</form>`,
          actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Save vitals", run: async (m) => { const f = A.$("form", m); const body = {}; let bad = false;
            A.$$("input", f).forEach((i) => { if (i.value === "") return; const v = Number(i.value); if (v < +i.min || v > +i.max) bad = true; body[i.name] = i.step === "1" ? Math.round(v) : v; });
            if (bad) { A.toast("A value is outside the plausible range.", "bad"); return false; } if (!Object.keys(body).length) { A.toast("Enter at least one reading.", "bad"); return false; }
            await A.post(`/v1/encounters/${eid}/vitals`, body); A.toast("Vitals recorded", "ok"); draw(); } }] });
        if (a === "order") { const tests = A.failed(d.tests) ? [] : d.tests;
          A.modal({ title: "Order laboratory tests", body: tests.length ? html`<div class="choices">${tests.map((t) => html`<label class="choice" style="display:flex;gap:10px;align-items:flex-start"><input type="checkbox" value="${t.code}" style="margin-top:4px;accent-color:var(--petrol-700)"><span><b>${t.name}</b><small>${t.code} · ${t.low}–${t.high} ${t.unit}</small></span></label>`)}</div>` : A.errorState(d.tests.__error || {}, "the test catalogue"),
            actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Place order", run: async (m) => { const sel = A.$$("input:checked", m).map((i) => i.value); if (!sel.length) { A.toast("Choose at least one test.", "bad"); return false; } await A.post(`/v1/encounters/${eid}/orders`, { tests: sel }); A.toast("Tests ordered; the lab has been notified", "ok"); draw(); } }] }); }
        if (a === "rx") { const drugs = A.failed(d.drugs) ? [] : d.drugs;
          A.modal({ title: "New prescription", body: html`<div class="stack"><div class="alert info">${icon("shield")}<span>The pharmacist checks interactions and allergies before anything is dispensed.</span></div><form class="form-grid">${A.field("drug_code", "Medicine", { full: true, options: drugs.map((x) => ({ value: x.drug_code || x.code, label: `${x.name} (${x.drug_code || x.code})` })) })}
              ${A.field("dose_mg", "Dose (mg)", { type: "number", attrs: 'min="0.1" step="0.1"' })}${A.field("frequency_per_day", "Times per day", { type: "number", value: "1", attrs: 'min="1" max="6"' })}${A.field("days", "Days", { type: "number", value: "5", attrs: 'min="1" max="90"' })}</form></div>`,
            actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Send to pharmacy", run: async (m) => { const v = A.formData(A.$("form", m)); const item = { drug_code: v.drug_code, dose_mg: Number(v.dose_mg), frequency_per_day: Number(v.frequency_per_day), days: Number(v.days) };
              if (!(item.dose_mg > 0) || !(item.frequency_per_day >= 1 && item.frequency_per_day <= 6) || !(item.days >= 1 && item.days <= 90)) { A.toast("Check the dose, frequency (1–6) and days (1–90).", "bad"); return false; }
              await A.post("/v1/prescriptions", { encounter_id: eid, items: [item] }); A.toast("Prescription sent to the pharmacy queue", "ok"); draw(); } }] }); }
        if (a === "summary") { const r = await A.busy(b, () => A.post("/v1/chat", { message: `Draft a visit summary for encounter ${eid}`, agent: "clinical_docs", context: { encounter_id: eid, patient_id: pid } })).catch(() => null);
          if (r) { A.modal({ title: "Draft summary", wide: true, body: html`<div class="stack"><div class="bubble" style="max-width:100%"><div class="tag">${icon("feather")} CLINICAL DOCUMENTATION ASSISTANT · AI DRAFT</div><p style="white-space:pre-wrap">${r.reply}</p>${r.citations?.length ? html`<div class="cites">${r.citations.map((c) => html`<span>${c}</span>`)}</div>` : ""}</div>
              ${r.approval ? html`<div class="human-review">${icon("shield")}<span>Saved as a draft awaiting your approval (${r.approval.approval_id}). Nothing is added to the record until you approve it.</span></div>` : ""}</div>`,
              actions: r.approval ? [{ label: "Later", kind: "secondary" }, { label: "Review in approvals", run: async () => A.go("#/app/approvals") }] : [{ label: "Close" }] }); A.refreshApprovalCount(); } }
        if (a === "close" && (await A.confirm("Close this encounter?", "Closing finalises the encounter and starts billing for it. Notes can still be amended with a reason.", { label: "Close encounter" })))
          await A.busy(b, () => A.post(`/v1/encounters/${eid}/close`), "Encounter closed").then((x) => { Object.assign(cur, x || { status: "closed" }); draw(); }).catch(() => {});
      };
    };
    draw();
  });

  /* Critical alerts: doctors acknowledge, lab technicians confirm they've phoned it through. */
  A.view("alerts", async (el) => {
    const role = A.session.me.role;
    A.render(el, html`${A.pageHead("Critical results", html`Results that <em>can't wait.</em>`, "Critical values raise an alert the moment they are entered. Alerts stay open until the responsible doctor acknowledges them.", html`<span class="live" id="live"></span>`)}<div id="t">${A.skeleton(5)}</div>`);
    const load = async () => {
      try {
        const [rows, tests] = await Promise.all([A.get("/v1/lab/critical-alerts"), A.get("/v1/lab/tests").catch(() => [])]);
        const tn = Object.fromEntries(tests.map((t) => [t.code, t.name]));
        A.table(A.$("#t", el), { rows: rows.sort((a, b) => (a.status === "acknowledged") - (b.status === "acknowledged") || new Date(utc(b.detected_at)) - new Date(utc(a.detected_at))),
          empty: A.empty("No critical results", "When a value crosses a critical threshold it appears here instantly.", "", false),
          cols: [{ key: "test_code", label: "Test", render: (a) => html`<div class="cell-main">${tn[a.test_code] || a.test_code}</div><div class="cell-sub">Order ${a.order_id}</div>` },
            { key: "detected_at", label: "Detected", sort: true, render: (a) => html`${fmt.time(utc(a.detected_at))}<div class="cell-sub">${fmt.ago(utc(a.detected_at))}</div>` },
            { key: "doctor_id", label: "Doctor" }, { key: "status", label: "Status", sort: true, render: (a) => A.badge(a.status === "acknowledged" ? "acknowledged" : a.status === "late" ? "critical" : "open", fmt.title(a.status)) },
            { key: "x", label: "", cls: "actions", render: (a) => (role === "doctor" && a.status !== "acknowledged" ? html`<button class="btn sm" data-ack="${a.id}">Acknowledge</button>` : role === "lab_technician" && a.status === "detected" ? html`<button class="btn sm" data-sent="${a.id}">Mark as phoned through</button>` : "") }] });
      } catch (e) { A.render(A.$("#t", el), A.errorState(e, "critical alerts")); }
    };
    await load(); A.liveLabel(A.$("#live", el)); A.every(20000, () => { load(); A.liveLabel(A.$("#live", el)); });
    el.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-ack],[data-sent]"); if (!b) return;
      if (b.dataset.ack) await A.busy(b, () => A.post(`/v1/lab/critical-alerts/${b.dataset.ack}/acknowledge`), "Acknowledged and recorded").then(load).catch(() => {});
      else await A.busy(b, () => A.post(`/v1/lab/critical-alerts/${b.dataset.sent}/sent`), "Marked as communicated").then(load).catch(() => {});
    });
  });

  /* ================================================================ WARD (nurse, administrator) */
  A.view("ward", async (el) => {
    const role = A.session.me.role;
    A.render(el, html`${A.pageHead("Bed board", html`Wards, <em>at a glance.</em>`, "Select a free bed to mark it for cleaning or block it. Occupied beds change through admission, transfer and discharge.", html`<span class="live" id="live"></span>`)}<div id="b">${A.skeleton(8)}</div>`);
    const load = async () => {
      const d = await A.settle({ occ: () => A.get("/v1/occupancy"), beds: () => A.get("/v1/beds"), adm: () => A.get("/v1/admissions", { status: "admitted" }) });
      if (A.failed(d.occ)) return A.render(A.$("#b", el), A.errorState(d.occ.__error, "occupancy"));
      const beds = A.failed(d.beds) ? [] : d.beds, adm = A.failed(d.adm) ? [] : d.adm;
      const names = await A.patientNames(adm.map((a) => a.patient_id));
      const byBed = Object.fromEntries(adm.map((a) => [a.bed_id, a]));
      A.render(A.$("#b", el), html`<div class="ledger"><div class="row" style="gap:48px">${A.chart.ring(d.occ.ratio, "Hospital occupancy", `${d.occ.occupied} of ${d.occ.total_beds} beds occupied`)}
          ${Object.entries(d.occ.wards).map(([k, w]) => A.chart.ring(w.ratio, w.name, `${w.occupied}/${w.beds} occupied · ${w.free} free`))}</div>
        ${Object.entries(d.occ.wards).map(([k, w], i) => html`<section>${A.secTitle(String(i + 1).padStart(2, "0"), w.name, html`<span class="faint" style="font-size:.8125rem">${w.free} free</span>`)}
          <div class="beds">${beds.filter((b) => b.ward === k).map((b) => html`<button class="bed ${b.status}" data-bed="${b.bed_id}" data-status="${b.status}" aria-label="${b.bed_id}, ${b.status}"><b>${b.bed_id.replace(k + "-", "")}</b>${byBed[b.bed_id] ? names[byBed[b.bed_id].patient_id] : fmt.title(b.status)}</button>`)}</div></section>`)}
        <div class="legend"><span><i style="background:var(--surface);border:1px solid var(--line)"></i>Free</span><span><i style="background:var(--petrol-100)"></i>Occupied</span><span><i style="background:var(--brass-100)"></i>Cleaning</span><span><i style="background:var(--bone)"></i>Blocked</span></div></div>`);
      A.liveLabel(A.$("#live", el));
    };
    await load(); A.every(30000, load);
    el.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-bed]"); if (!b) return;
      if (b.dataset.status === "occupied") { A.toast("Occupied beds change through transfer or discharge.", "", b.dataset.bed); return; }
      if (!["nurse", "administrator"].includes(role)) return;
      const v = await A.modal({ title: `Bed ${b.dataset.bed}`, body: html`<p class="muted">Currently <b>${fmt.title(b.dataset.status)}</b>. Set a new status:</p>`,
        actions: ["free", "cleaning", "blocked"].filter((s) => s !== b.dataset.status).map((s) => ({ label: fmt.title(s), kind: s === "blocked" ? "secondary" : "", value: s })) });
      if (v) await A.busy(null, () => A.put(`/v1/beds/${b.dataset.bed}`, { status: v }), `Bed ${b.dataset.bed} is now ${v}`).then(load).catch(() => {});
    });
  });

  /* ================================================================ LAB */
  A.view("lab", async (el) => {
    let status = "ordered";
    const tests = await A.get("/v1/lab/tests").catch(() => []);
    const T = Object.fromEntries(tests.map((t) => [t.code, t]));
    const draw = async () => {
      A.render(el, html`${A.pageHead("Laboratory", html`From sample <em>to signal.</em>`, "Collect samples, enter results and let critical values alert the doctor automatically.", html`<span class="live" id="live"></span>`)}
        <div class="toolbar"><div class="seg" role="group" aria-label="Status">${[["ordered", "To collect"], ["collected", "Awaiting results"], ["resulted", "Resulted"]].map(([s, l]) => html`<button data-s="${s}" aria-pressed="${s === status}">${l}</button>`)}</div></div><div id="t">${A.skeleton(5)}</div>`);
      A.on(el, "[data-s]", "click", (e, b) => { status = b.dataset.s; draw(); });
      try {
        const rows = await A.get("/v1/lab/orders", { status });
        A.table(A.$("#t", el), { rows, search: (o) => `${o.order_id} ${o.patient_id} ${(o.tests || []).join(" ")}`,
          empty: A.empty(status === "ordered" ? "No samples to collect" : status === "collected" ? "No samples waiting for results" : "No results yet", "New orders from doctors appear here automatically.", "", true),
          cols: [{ key: "order_id", label: "Order", render: (o) => html`<div class="cell-main">${o.order_id}</div><div class="cell-sub">${o.patient_id}</div>` },
            { key: "tests", label: "Tests", render: (o) => (o.tests || []).map((c) => html`<span class="badge plain" style="margin:2px">${T[c]?.name || c}</span>`) },
            { key: "ordered_at", label: "Ordered", sort: true, render: (o) => fmt.ago(utc(o.ordered_at)) }, { key: "status", label: "Status", render: (o) => A.badge(o.status) },
            { key: "x", label: "", cls: "actions", render: (o) => (o.status === "ordered" ? html`<button class="btn sm" data-col="${o.order_id}">Collected</button>` : o.status === "collected" ? html`<button class="btn sm" data-res="${o.order_id}">Enter results</button>` : html`<button class="btn secondary sm" data-see="${o.order_id}">View results</button>`) }] });
        A.liveLabel(A.$("#live", el));
        const find = (id) => rows.find((o) => o.order_id === id);
        el.onclick = async (e) => {
          const b = e.target.closest("[data-col],[data-res],[data-see]"); if (!b) return;
          if (b.dataset.col) return A.busy(b, () => A.post(`/v1/lab/orders/${b.dataset.col}/collect`), "Sample collected").then(draw).catch(() => {});
          if (b.dataset.see) { const r = await A.busy(b, () => A.get(`/v1/lab/orders/${b.dataset.see}/results`)).catch(() => null); if (!r) return; const list = Array.isArray(r) ? r : r.results || [];
            return A.modal({ title: `Results · ${b.dataset.see}`, body: resultsTable(list, T), actions: [{ label: "Close" }] }); }
          const o = find(b.dataset.res);
          A.modal({ title: `Enter results · ${o.order_id}`, body: html`<form class="stack">${(o.tests || []).map((c) => { const t = T[c] || {}; return html`<div class="field"><label for="r-${c}">${t.name || c} <span class="faint">(${t.unit || ""})</span></label><input class="input" id="r-${c}" name="${c}" type="number" step="any" data-low="${t.low}" data-high="${t.high}" data-cl="${t.critical_low ?? ""}" data-ch="${t.critical_high ?? ""}"><span class="hint">Reference ${t.low}–${t.high}${t.critical_low != null || t.critical_high != null ? ` · critical ${t.critical_low ?? "—"} / ${t.critical_high ?? "—"}` : ""}</span><span class="hint flag"></span></div>`; })}
              <div class="alert info">${icon("bell")}<span>Critical values alert the ordering doctor as soon as you save.</span></div></form>`,
            onOpen: (m) => A.$$("input", m).forEach((i) => i.addEventListener("input", () => { const v = parseFloat(i.value), f = A.$(".flag", i.parentElement); if (isNaN(v)) { f.textContent = ""; return; }
              const crit = (i.dataset.cl !== "" && v <= +i.dataset.cl) || (i.dataset.ch !== "" && v >= +i.dataset.ch);
              f.innerHTML = crit ? '<b style="color:var(--error)">Critical value</b>' : v < +i.dataset.low ? "Below range" : v > +i.dataset.high ? "Above range" : "Within range"; })),
            actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Save results", run: async (m) => { const results = A.$$("input", m).filter((i) => i.value !== "").map((i) => ({ test_code: i.name, value: Number(i.value) }));
              if (!results.length) { A.toast("Enter at least one value.", "bad"); return false; }
              const r = await A.post(`/v1/lab/orders/${o.order_id}/results`, { results }); const crit = JSON.stringify(r).includes("critical");
              A.toast(crit ? "Results saved · critical alert raised for the doctor" : "Results saved", crit ? "bad" : "ok"); draw(); } }] });
        };
      } catch (e) { A.render(A.$("#t", el), A.errorState(e, "lab orders")); }
    };
    draw(); A.every(30000, () => { if (!A.$(".scrim")) draw(); });
  });
  const resultsTable = (list, T) => (list.length ? html`<table class="data"><thead><tr><th>Test</th><th>Value</th><th>Reference</th><th>Flag</th></tr></thead><tbody>${list.map((r) => html`<tr><td>${T[r.test_code]?.name || r.test_code}</td><td class="num"><b>${r.value}</b> ${r.unit || ""}</td><td class="faint">${T[r.test_code] ? `${T[r.test_code].low}–${T[r.test_code].high}` : "—"}</td><td>${A.badge(/critical/.test(r.flag) ? "critical" : r.flag === "normal" ? "completed" : "pending", fmt.title(r.flag))}</td></tr>`)}</tbody></table>` : html`<p class="faint">No results recorded.</p>`);

  /* ================================================================ PHARMACY */
  A.view("pharmacy", async (el) => {
    let status = "pending";
    const drugs = await A.get("/v1/pharmacy/drugs").catch(() => []);
    const DN = Object.fromEntries(drugs.map((x) => [x.drug_code || x.code, x.name]));
    const draw = async () => {
      A.render(el, html`${A.pageHead("Dispensary", html`Verify, then <em>dispense.</em>`, "Every prescription is checked for interactions, allergies and dose before it leaves the counter.", html`<span class="live" id="live"></span>`)}
        <div class="toolbar"><div class="seg" role="group" aria-label="Status">${[["pending", "To verify"], ["verified", "Ready to dispense"], ["dispensed", "Dispensed"], ["rejected", "Rejected"]].map(([s, l]) => html`<button data-s="${s}" aria-pressed="${s === status}">${l}</button>`)}</div></div><div id="q">${A.skeleton(5)}</div>`);
      A.on(el, "[data-s]", "click", (e, b) => { status = b.dataset.s; draw(); });
      try {
        const rows = await A.get("/v1/pharmacy/queue", { status });
        const names = await A.patientNames(rows.map((r) => r.patient_id));
        A.render(A.$("#q", el), rows.length ? html`<ul class="rows">${rows.map((rx) => html`<li style="align-items:flex-start;flex-wrap:wrap"><span class="ico clay">${icon("pill")}</span>
            <div class="grow" style="min-width:240px"><div class="row"><b>${names[rx.patient_id]}</b><span class="faint">${rx.patient_id} · ${rx.prescription_id}</span>${A.badge(rx.status)}</div>
              <div style="margin-top:6px">${(rx.items || []).map((i) => html`<div style="font-size:.875rem"><b>${DN[i.drug_code] || i.drug_code}</b> · ${i.dose_mg} mg, ${i.frequency_per_day}× a day for ${i.days} days</div>`)}</div>
              ${(rx.safety_warnings || []).length ? html`<div class="stack" style="margin-top:8px;gap:6px">${rx.safety_warnings.map((w) => html`<div class="alert ${/high|severe|contra|allerg/i.test(JSON.stringify(w)) ? "bad" : "warn"}" style="padding:8px 12px">${icon("alert")}<span>${typeof w === "string" ? w : w.message || w.text || JSON.stringify(w)}${w.source ? html` <span class="faint">(${w.source})</span>` : ""}</span></div>`)}</div>` : status === "pending" ? html`<p class="faint" style="font-size:.8125rem;margin-top:6px">No warnings recorded yet. Run a safety check before deciding.</p>` : ""}
              ${rx.decision_reason ? html`<p class="faint" style="font-size:.8125rem">Decision note: ${rx.decision_reason}</p>` : ""}<div class="cell-sub">Received ${fmt.ago(utc(rx.received_at))}</div></div>
            <div class="row">${rx.status === "pending" ? html`<button class="btn ghost sm" data-chk="${rx.prescription_id}">${icon("feather")} Safety check</button><button class="btn secondary sm" data-dec="reject" data-id="${rx.prescription_id}">Reject</button>${(rx.safety_warnings || []).length ? html`<button class="btn accent sm" data-dec="override" data-id="${rx.prescription_id}">Override</button>` : ""}<button class="btn sm" data-dec="approve" data-id="${rx.prescription_id}">Verify</button>`
              : rx.status === "verified" ? html`<button class="btn sm" data-disp="${rx.prescription_id}">${icon("check")} Dispense</button>` : ""}</div></li>`)}</ul>`
          : A.empty(status === "pending" ? "Nothing waiting for verification" : "Nothing here", "New prescriptions from doctors arrive here automatically.", "", true));
        A.liveLabel(A.$("#live", el));
      } catch (e) { A.render(A.$("#q", el), A.errorState(e, "the prescription queue")); }
    };
    el.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-chk],[data-dec],[data-disp]"); if (!b) return;
      if (b.dataset.chk) { const r = await A.busy(b, () => A.post("/v1/chat", { message: `Check prescription ${b.dataset.chk}`, agent: "pharmacy_safety", context: { prescription_id: b.dataset.chk } })).catch(() => null);
        if (r) { await A.modal({ title: "Safety check", wide: true, body: html`<div class="bubble" style="max-width:100%"><div class="tag">${icon("feather")} PHARMACY SAFETY ASSISTANT · AI-GENERATED</div><p style="white-space:pre-wrap">${r.reply}</p>${r.citations?.length ? html`<div class="cites">${r.citations.map((c) => html`<span>${c}</span>`)}</div>` : ""}</div><p class="faint" style="margin-top:10px;font-size:.75rem">Warnings are attached to the prescription. You make the decision.</p>`, actions: [{ label: "Close" }] }); draw(); } return; }
      if (b.dataset.disp) { if (await A.confirm("Dispense this prescription?", "Stock is deducted and the patient is notified.", { label: "Dispense" })) await A.busy(b, () => A.post("/v1/pharmacy/dispense", { prescription_id: b.dataset.disp }), "Dispensed and stock updated").then(draw).catch(() => {}); return; }
      const dec = b.dataset.dec, needReason = dec !== "approve";
      const ok = await A.modal({ title: dec === "approve" ? "Verify prescription" : dec === "override" ? "Override the warnings" : "Reject prescription",
        body: html`<div class="stack">${dec === "override" ? html`<div class="alert warn">${icon("alert")}<span>You are overriding a safety warning. Your reason is recorded in the audit trail.</span></div>` : ""}${A.field("reason", needReason ? "Reason (required)" : "Note (optional)", { type: "textarea", attrs: 'maxlength="256"' })}</div>`,
        actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: dec === "approve" ? "Verify" : dec === "override" ? "Override and verify" : "Reject", kind: dec === "reject" ? "danger" : dec === "override" ? "accent" : "",
          run: async (m) => { const reason = A.$("textarea", m).value.trim(); if (needReason && reason.length < 3) { A.toast("Please give a reason.", "bad"); return false; } return A.post(`/v1/pharmacy/prescriptions/${b.dataset.id}/decision`, { decision: dec, reason: reason || undefined }); } }] });
      if (ok) { A.toast(dec === "reject" ? "Prescription rejected" : "Prescription verified", "ok"); draw(); }
    });
    draw(); A.every(30000, () => { if (!A.$(".scrim")) draw(); });
  });

  A.view("stock", async (el) => {
    A.render(el, html`${A.pageHead("Stock", html`Shelves, <em>in balance.</em>`, "Stock decreases as medicines are dispensed. Items below their reorder level are flagged for purchasing.")}<div id="t">${A.skeleton(6)}</div>`);
    const load = async () => { try { const rows = await A.get("/v1/pharmacy/stock");
      A.table(A.$("#t", el), { rows, pageSize: 15, search: (s) => `${s.name} ${s.drug_code} ${s.category}`,
        cols: [{ key: "name", label: "Medicine", sort: true, render: (s) => html`<div class="cell-main">${s.name}</div><div class="cell-sub">${s.drug_code}</div>` }, { key: "category", label: "Category", sort: true, render: (s) => fmt.title(s.category) },
          { key: "stock", label: "On hand", sort: true, render: (s) => html`<div class="hbar" style="grid-template-columns:1fr 48px;padding:0"><span class="track"><i style="width:${Math.min(100, Math.round((s.stock / Math.max(s.reorder_level * 5, 1)) * 100))}%;${s.below_reorder ? "background:var(--clay)" : ""}"></i></span><b class="num">${s.stock}</b></div>` },
          { key: "reorder_level", label: "Reorder at", sort: true }, { key: "below_reorder", label: "Status", sort: true, render: (s) => (s.below_reorder ? A.badge("critical", "Reorder now") : A.badge("completed", "In stock")) },
          { key: "x", label: "", cls: "actions", render: (s) => html`<button class="btn secondary sm" data-rs="${s.drug_code}" data-name="${s.name}">Restock</button>` }] }); }
      catch (e) { A.render(A.$("#t", el), A.errorState(e, "stock")); } };
    el.addEventListener("click", (e) => { const b = e.target.closest("[data-rs]"); if (!b) return;
      A.modal({ title: `Restock ${b.dataset.name}`, body: A.field("quantity", "Quantity received", { type: "number", value: "100", attrs: 'min="1" max="100000"' }),
        actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Add to stock", run: async (m) => { const q = parseInt(A.$("input", m).value, 10); if (!(q > 0)) { A.toast("Enter a positive quantity.", "bad"); return false; } await A.post(`/v1/pharmacy/stock/${b.dataset.rs}/restock`, { quantity: q }); A.toast(`${q} units added`, "ok"); load(); } }] }); });
    load();
  });

  /* ================================================================ BILLING */
  A.view("billing", async (el, p) => {
    let pid = (p.query.get("patient") || "").toUpperCase();
    A.render(el, html`${A.pageHead("Billing", html`Every rupee, <em>accounted for.</em>`, "Charges arrive automatically from visits, tests, medicines and stays. Generate invoices, take payments and pre-check insurance claims.")}
      <form id="pf" class="toolbar" novalidate><label class="search grow" style="max-width:360px">${icon("search")}<span class="sr">Patient ID</span><input class="input" name="pid" placeholder="Patient ID, e.g. P-1001" value="${pid}" autocomplete="off"></label><button class="btn secondary">Open account</button></form><div id="acct"></div>`);
    const load = async () => {
      const box = A.$("#acct", el);
      if (!pid) return A.render(box, A.empty("Open a patient account", "Enter a patient ID to see their charges, invoices and claims.", "", false));
      A.render(box, A.skeleton(6));
      const d = await A.settle({ pt: () => A.patient(pid), inv: () => A.get("/v1/invoices", { patient_id: pid }), ch: () => A.get("/v1/charges", { patient_id: pid }) });
      const inv = A.failed(d.inv) ? [] : d.inv, ch = A.failed(d.ch) ? [] : d.ch;
      const unbilled = ch.filter((c) => (c.status || "unbilled") !== "billed" && !c.invoice_id);
      A.render(box, html`<div class="ledger"><div class="strip"><div><p class="k">Patient</p><p class="v" style="font-size:1.25rem">${d.pt?.full_name || pid}</p><p class="d">${pid}</p></div><div><p class="k">Unbilled charges</p><p class="v">${fmt.money(unbilled.reduce((s, c) => s + (c.amount || 0), 0))}</p><p class="d">${unbilled.length} item${unbilled.length === 1 ? "" : "s"}</p></div><div><p class="k">Invoiced</p><p class="v">${fmt.money(inv.reduce((s, i) => s + i.total, 0))}</p></div><div><p class="k">Outstanding</p><p class="v">${fmt.money(inv.reduce((s, i) => s + Math.max(0, i.total - i.paid), 0))}</p></div></div>
        <section>${A.secTitle("01", "Invoices", html`<button class="btn sm" id="gen">${icon("plus")} Generate invoice</button>`)}<div id="it"></div></section>
        <section>${A.secTitle("02", "Charges")}${ch.length ? html`<ul class="rows">${ch.map((c) => html`<li><span class="ico brass">${icon("receipt")}</span><div class="grow"><b>${c.description || fmt.title(c.kind || c.type || "charge")}</b><div class="cell-sub">${c.source_event || c.source || ""} ${c.created_at ? `· ${fmt.ago(utc(c.created_at))}` : ""}</div></div><b class="num">${fmt.money(c.amount)}</b>${A.badge(c.status || "pending")}</li>`)}</ul>` : A.failed(d.ch) ? A.errorState(d.ch.__error, "charges") : html`<p class="faint">No charges recorded.</p>`}</section></div>`);
      A.table(A.$("#it", box), { rows: inv, empty: A.empty("No invoices yet", "Generate one once the visit or stay is complete.", "", true),
        cols: [{ key: "invoice_id", label: "Invoice", render: (i) => html`<div class="cell-main">${i.invoice_id}</div><div class="cell-sub">${i.type?.toUpperCase()} · ${fmt.date(utc(i.created_at))}</div>` }, { key: "total", label: "Total", sort: true, render: (i) => html`<span class="num">${fmt.money(i.total)}</span>` },
          { key: "paid", label: "Paid", render: (i) => html`<span class="num">${fmt.money(i.paid)}</span>` }, { key: "status", label: "Status", render: (i) => A.badge(i.status) },
          { key: "x", label: "", cls: "actions", render: (i) => html`<button class="btn ghost sm" data-v="${i.invoice_id}">View</button><button class="btn ghost sm" data-pdf="${i.invoice_id}">PDF</button><button class="btn secondary sm" data-pay="${i.invoice_id}" ${i.paid >= i.total ? A.raw("disabled") : ""}>Payment</button><button class="btn sm" data-claim="${i.invoice_id}">Claim</button>` }] });
      A.$("#gen", box).addEventListener("click", () => A.modal({ title: "Generate invoice", body: html`<div class="stack"><p class="muted">Collects unbilled charges for ${pid}. Add an encounter or admission to invoice just that episode.</p>${A.field("encounter_id", "Encounter ID (optional)")}${A.field("admission_id", "Admission ID (optional)")}</div>`,
        actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Generate", run: async (m) => { const v = Object.fromEntries(A.$$("input", m).map((i) => [i.name, i.value.trim() || null])); const r = await A.post("/v1/invoices", { patient_id: pid, ...v }); A.toast(`Invoice ${r.invoice_id} created · ${fmt.money(r.total)}`, "ok"); load(); } }] }));
      box.onclick = async (e) => {
        const b = e.target.closest("button"); if (!b) return; const i = inv.find((x) => x.invoice_id === (b.dataset.v || b.dataset.pdf || b.dataset.pay || b.dataset.claim)); if (!i) return;
        if (b.dataset.v) A.modal({ title: `Invoice ${i.invoice_id}`, wide: true, body: invoiceBody(i), actions: [{ label: "Close", kind: "secondary" }, { label: "Explain with Saru", run: async () => { setTimeout(() => explainInvoice(i, null), 50); } }] });
        if (b.dataset.pdf) downloadPdf(i.invoice_id, b).catch(() => {});
        if (b.dataset.pay) A.modal({ title: `Record payment · ${i.invoice_id}`, body: html`<form class="form-grid">${A.field("amount", "Amount (₹)", { type: "number", value: String(Math.max(0, i.total - i.paid)), attrs: 'min="0.01" step="0.01"' })}${A.field("method", "Method", { options: ["cash", "card", "upi", "insurance"].map((x) => ({ value: x, label: x.toUpperCase() })) })}</form>`,
          actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Record payment", run: async (m) => { const v = A.formData(A.$("form", m)); const amt = Number(v.amount); if (!(amt > 0)) { A.toast("Enter an amount above zero.", "bad"); return false; } await A.post("/v1/payments", { invoice_id: i.invoice_id, amount: amt, method: v.method }); A.toast(`${fmt.money(amt)} received`, "ok"); load(); } }] });
        if (b.dataset.claim) claim(i);
      };
    };
    const claim = (i) => A.modal({ title: `Insurance claim · ${i.invoice_id}`, wide: true,
      body: html`<form class="form-grid" novalidate>${A.field("insurer", "Insurer", { value: "MockCare Insurance", attrs: 'maxlength="32"' })}${A.field("pre_authorisation", "Pre-authorisation no.", { hint: "Needed for in-patient stays" })}
        ${A.field("documents", "Documents attached", { full: true, hint: "Comma-separated, e.g. discharge_summary, id_proof, prescription" })}${A.field("diagnosis_codes", "Diagnosis codes (ICD-10)", { full: true, hint: "Entered by clinical coding; comma-separated" })}</form><div id="pc" style="margin-top:16px"></div>`,
      actions: [{ label: "Close", kind: "secondary", value: false }, { label: "Run pre-check", run: async (m) => {
        const v = A.formData(A.$("form", m)); const list = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);
        const r = await A.post("/v1/claims/precheck", { invoice_id: i.invoice_id, insurer: v.insurer || "MockCare Insurance", documents: list(v.documents), diagnosis_codes: list(v.diagnosis_codes), pre_authorisation: v.pre_authorisation || null });
        const pc = A.$("#pc", m);
        A.render(pc, r.ready ? html`<div class="alert ok">${icon("check")}<span><b>Ready to submit.</b> No findings against the tariff and claim rules. Claim ${r.claim_id}.</span></div><div class="row" style="margin-top:12px"><button class="btn" id="sub">Submit claim to insurer</button></div>`
          : html`<div class="alert warn">${icon("alert")}<span><b>${r.findings.length} issue${r.findings.length > 1 ? "s" : ""} to resolve before submitting</b></span></div><ul class="rows" style="margin-top:8px">${r.findings.map((f) => html`<li><span class="ico clay">${icon("alert")}</span><div class="grow"><b style="font-size:.875rem">${f.message || f.text || f.rule || JSON.stringify(f)}</b><div class="cell-sub">${f.rule || f.rule_id || f.source || ""}</div></div></li>`)}</ul>`);
        A.$("#sub", pc)?.addEventListener("click", async (e) => { const c = await A.busy(e.currentTarget, () => A.post(`/v1/claims/${r.claim_id}/submit`)).catch(() => null); if (c) A.render(pc, html`<div class="alert ${c.status === "rejected" ? "bad" : "ok"}">${icon(c.status === "rejected" ? "x" : "check")}<span>Insurer decision: <b>${fmt.title(c.status)}</b>${c.insurer_reference ? ` · reference ${c.insurer_reference}` : ""}</span></div>`); });
        return false; } }] });
    A.$("#pf", el).addEventListener("submit", (e) => { e.preventDefault(); const v = e.currentTarget.elements.pid.value.trim().toUpperCase(); if (v && !/^P-\d{4,6}$/.test(v)) { A.toast("Use the format P-1234", "bad"); return; } pid = v; history.replaceState(null, "", `#/app/billing${pid ? `?patient=${pid}` : ""}`); load(); });
    load();
  });

  /* ================================================================ OPERATIONS (administrator, sre) */
  A.view("ops", async (el) => {
    const role = A.session.me.role;
    A.render(el, html`${A.pageHead(fmt.day(new Date()), html`The hospital, <em>right now.</em>`, "Live aggregates from the appointment, bed, lab, pharmacy and notification services. No patient identifiers appear on this page.", html`<span class="live" id="live"></span><button class="btn" id="brief">${icon("feather")} Operations brief</button>`)}<div id="o">${A.skeleton(10)}</div>`);
    const load = async () => {
      const d = await A.settle({ ops: () => A.get("/v1/appointments/stats/operations"), occ: () => A.get("/v1/occupancy"), lab: () => A.get("/v1/lab/stats/operations"), ph: () => A.get("/v1/pharmacy/stats/operations"),
        ap: () => (role === "administrator" ? A.get("/v1/approvals") : Promise.resolve(null)), nt: () => (role === "administrator" ? A.get("/v1/notifications", { limit: 12 }) : Promise.resolve(null)) });
      await A.depts().catch(() => []);
      const ok = (x) => x && !A.failed(x);
      const wb = ok(d.ops) ? Object.entries(d.ops.waiting_by_department || {}).map(([k, v]) => ({ label: A.deptName(k), value: v.waiting, detail: `${v.waiting} waiting · longest ${v.longest_wait_min} min` })) : [];
      A.render(A.$("#o", el), html`<div class="ledger">
        <div class="strip"><div><p class="k">Appointments today</p><p class="v">${ok(d.ops) ? d.ops.booked_today : "—"}</p></div><div><p class="k">Waiting now</p><p class="v">${ok(d.ops) ? d.ops.checked_in_waiting : "—"}</p></div>
          <div><p class="k">No-show rate · 30d</p><p class="v">${ok(d.ops) ? fmt.pct(d.ops.noshow_rate_30d) : "—"}</p><p class="d">${ok(d.ops) ? `${d.ops.expected_noshows_today} expected today` : ""}</p></div>
          <div><p class="k">Bed occupancy</p><p class="v">${ok(d.occ) ? fmt.pct(d.occ.ratio) : "—"}</p><p class="d">${ok(d.occ) ? `${d.occ.occupied}/${d.occ.total_beds} beds` : ""}</p></div>
          <div><p class="k">Open critical alerts</p><p class="v" style="${ok(d.lab) && d.lab.open_critical_alerts ? "color:var(--clay-700)" : ""}">${ok(d.lab) ? d.lab.open_critical_alerts : "—"}</p></div></div>
        <div class="split"><section>${A.secTitle("01", "Waiting by department")}${wb.length ? A.chart.hbars(wb, { unit: "" }) : A.empty("Nobody is waiting right now", "Checked-in patients appear here by department, with the longest current wait.", "", true)}${!wb.length ? "" : html`<p class="faint" style="font-size:.75rem;margin-top:6px">Hover a row for the longest current wait.</p>`}</section>
          <section class="rule-left">${A.secTitle("02", "Beds")}${ok(d.occ) ? html`<div class="stack">${Object.values(d.occ.wards).map((w) => A.chart.ring(w.ratio, w.name, `${w.occupied} of ${w.beds} occupied`))}</div>` : A.errorState(d.occ.__error, "occupancy")}</section></div>
        <div class="split even"><section>${A.secTitle("03", "Laboratory")}${ok(d.lab) ? html`<div class="strip"><div><p class="k">Pending orders</p><p class="v">${d.lab.pending_orders}</p></div><div><p class="k">Resulted · 24h</p><p class="v">${d.lab.resulted_24h}</p></div><div><p class="k">Median turnaround</p><p class="v">${d.lab.median_turnaround_min ?? "—"}<small>${d.lab.median_turnaround_min != null ? "min" : ""}</small></p></div></div>` : A.errorState(d.lab.__error, "lab statistics")}</section>
          <section>${A.secTitle("04", "Pharmacy")}${ok(d.ph) ? html`<div class="strip"><div><p class="k">Awaiting verification</p><p class="v">${d.ph.pending_verification}</p></div><div><p class="k">Below reorder level</p><p class="v">${d.ph.below_reorder.length}</p></div></div>${d.ph.below_reorder.length ? html`<div class="chips" style="margin-top:10px">${d.ph.below_reorder.map((x) => html`<span class="badge bad">${x.name || x.drug_code || x}</span>`)}</div>` : ""}` : A.errorState(d.ph.__error, "pharmacy statistics")}</section></div>
        ${role === "administrator" ? html`<div class="split even"><section>${A.secTitle("05", "Waiting for human approval", html`<a class="btn tertiary sm" href="#/app/approvals">Open</a>`)}${ok(d.ap) ? (d.ap.length ? html`<ul class="rows">${d.ap.slice(0, 5).map((a) => html`<li><span class="ico brass">${icon("shield")}</span><div class="grow"><b style="font-size:.875rem">${a.summary}</b><div class="cell-sub">for ${fmt.title(a.approver_role)} · ${fmt.ago(utc(a.created_at))}</div></div></li>`)}</ul>` : html`<p class="faint">Nothing pending.</p>`) : A.errorState(d.ap.__error, "approvals")}</section>
          <section>${A.secTitle("06", "Recent notifications")}${ok(d.nt) ? (d.nt.length ? html`<ul class="rows">${d.nt.slice(0, 6).map((n) => html`<li><span class="ico">${icon("bell")}</span><div class="grow"><b style="font-size:.875rem">${fmt.title(n.template)}</b><div class="cell-sub">${n.channel.toUpperCase()} · ${n.recipient_type} · ${n.attempts} attempt${n.attempts === 1 ? "" : "s"}</div></div>${A.badge(n.status)}</li>`)}</ul>` : html`<p class="faint">No notifications yet.</p>`) : A.errorState(d.nt.__error, "notifications")}</section></div>` : ""}
      </div>`);
      A.liveLabel(A.$("#live", el));
    };
    A.$("#brief", el).addEventListener("click", async (e) => { const r = await A.busy(e.currentTarget, () => A.post("/v1/chat", { message: "Give me today's operations brief", agent: "operations" })).catch(() => null);
      if (r) A.modal({ title: "Operations brief", wide: true, body: html`<div class="with-mascot">${A.saru("", "saru-sm")}<div class="bubble" style="max-width:100%"><div class="tag">${icon("feather")} OPERATIONS ASSISTANT · AI-GENERATED</div><p style="white-space:pre-wrap">${r.reply}</p>${r.citations?.length ? html`<div class="cites">${r.citations.map((c) => html`<span>${c}</span>`)}</div>` : ""}</div></div>`, actions: [{ label: "Close" }] }); });
    await load(); A.every(30000, load);
  });

  A.view("analytics", async (el) => {
    A.render(el, html`${A.pageHead("Analytics", html`Patterns in <em>the patient flow.</em>`, "Built from the appointment book and published schedules. Figures reflect what is recorded in this environment.")}<div id="a">${A.skeleton(10)}</div>`);
    try {
      const all = []; let page = 1, total = 1;
      while (all.length < total && page <= 10) { const r = await A.get("/v1/appointments", { page, page_size: 200 }); all.push(...r.items); total = r.total; page++; if (!r.items.length) break; }
      await A.depts().catch(() => []);
      const docs = await A.doctors().catch(() => ({}));
      const free = await A.get("/v1/slots", { date: todayIso(), status: "free", limit: 200 }).catch(() => []);
      const freeList = (Array.isArray(free) ? free : free.slots || free.items || []).filter((x) => new Date(x.start) > new Date());
      const days = Array.from({ length: 21 }, (_, i) => { const d = new Date(); d.setDate(d.getDate() - 10 + i); return fmt.iso(d); });
      const perDay = days.map((iso) => ({ label: new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" }), value: all.filter((a) => (apptTime(a) || "").slice(0, 10) === iso && a.status !== "cancelled").length, detail: `${fmt.day(iso)}` }));
      const cnt = (key) => Object.entries(all.reduce((m, a) => ((m[a[key]] = (m[a[key]] || 0) + 1), m), {}));
      const byDept = cnt("department").map(([k, v]) => ({ label: A.deptName(k).split(" ")[0].slice(0, 10), value: v, detail: A.deptName(k) })).sort((a, b) => b.value - a.value);
      const byStatus = cnt("status").map(([k, v]) => ({ label: fmt.title(k), value: v })).sort((a, b) => b.value - a.value);
      const byChannel = cnt("channel").map(([k, v]) => ({ label: fmt.title(k), value: v }));
      const freeByDoc = Object.values(docs).map((d) => ({ label: d.name.replace("Dr. ", ""), value: freeList.filter((s) => s.doctor_id === d.doctor_id).length, detail: `${d.name} · ${A.deptName(d.department)}` })).sort((a, b) => b.value - a.value);
      const noshowByDept = cnt("department").map(([k]) => { const rows = all.filter((a) => a.department === k && new Date(apptTime(a)) < new Date()); const ns = rows.filter((a) => a.status === "no_show").length; return { label: A.deptName(k), value: rows.length ? Math.round((ns / rows.length) * 100) : 0, detail: `${ns} of ${rows.length} past appointments` }; }).sort((a, b) => b.value - a.value);
      A.render(A.$("#a", el), html`<div class="ledger">
        <div class="strip"><div><p class="k">Appointments recorded</p><p class="v">${all.length}</p></div><div><p class="k">Departments active</p><p class="v">${byDept.length}</p></div><div><p class="k">Free slots today</p><p class="v">${freeList.length}</p></div><div><p class="k">Doctors on roster</p><p class="v">${Object.keys(docs).length}</p></div></div>
        <section>${A.secTitle("01", "Appointment trend", html`<span class="faint" style="font-size:.8125rem">10 days back · 10 days ahead</span>`)}${all.length ? A.chart.line(perDay, { width: 1240, height: 240 }) : A.empty("No appointments recorded yet", "The trend draws itself as bookings are made.", "", true)}</section>
        <div class="split even"><section>${A.secTitle("02", "Workload by department")}${A.chart.bars(byDept, { alt: true })}</section><section>${A.secTitle("03", "Doctor availability today")}${A.chart.hbars(freeByDoc.slice(0, 10), { unit: "" })}<p class="faint" style="font-size:.75rem;margin-top:6px">Free slots remaining today per doctor.</p></section></div>
        <div class="split even"><section>${A.secTitle("04", "Outcome mix")}${A.chart.hbars(byStatus)}</section><section>${A.secTitle("05", "No-show rate by department")}${A.chart.hbars(noshowByDept, { unit: "%", max: 100 })}<div class="legend"><span>Booking channel:</span>${byChannel.map((c) => html`<span><i style="background:var(--sage)"></i>${c.label} ${c.value}</span>`)}</div></section></div></div>`);
    } catch (e) { A.render(A.$("#a", el), A.errorState(e, "analytics")); }
  });

  A.view("people", async (el) => {
    let role = "";
    A.render(el, html`${A.pageHead("People & roles", html`Who can see <em>what.</em>`, "Each account has exactly one role. Patients are linked to their record, doctors to their roster entry.", html`<button class="btn" id="new">${icon("plus")} New account</button>`)}<div id="u">${A.skeleton(8)}</div>`);
    const d = await A.settle({ users: () => A.get("/v1/users"), roles: () => A.get("/v1/roles") });
    if (A.failed(d.users)) return A.render(A.$("#u", el), A.errorState(d.users.__error, "accounts"));
    const roles = A.failed(d.roles) ? [...new Set(d.users.map((u) => u.role))] : d.roles.roles;
    const box = A.$("#u", el);
    A.render(box, html`<div class="toolbar"><div class="seg" role="group" aria-label="Role">${["", ...roles].map((r) => html`<button data-r="${r}" aria-pressed="${r === role}">${r ? fmt.title(r) : "All"} <span class="faint">${r ? d.users.filter((u) => u.role === r).length : d.users.length}</span></button>`)}</div></div><div id="ut"></div>`);
    const tbl = A.table(A.$("#ut", box), { rows: d.users, pageSize: 12, search: (u) => `${u.username} ${u.role} ${u.patient_id || ""} ${u.doctor_id || ""}`,
      cols: [{ key: "username", label: "Account", sort: true, render: (u) => html`<div class="row" style="flex-wrap:nowrap"><span class="avatar" style="width:30px;height:30px;border-radius:50%;background:var(--sage-100);display:grid;place-items:center;font-size:.6875rem;font-weight:700;color:var(--petrol-700)">${A.initials(u.username)}</span><span class="cell-main">${u.username}</span></div>` },
        { key: "role", label: "Role", sort: true, render: (u) => A.badge(u.role === "patient" ? "booked" : "scheduled", fmt.title(u.role)) }, { key: "link", label: "Linked to", render: (u) => u.patient_id || u.doctor_id || "—" },
        { key: "active", label: "Status", sort: true, render: (u) => (u.failed_attempts >= 5 ? A.badge("critical", "Locked") : u.active ? A.badge("completed", "Active") : A.badge("cancelled", "Disabled")) },
        { key: "created_at", label: "Created", sort: true, render: (u) => fmt.date(utc(u.created_at)) }] });
    A.on(box, "[data-r]", "click", (e, b) => { role = b.dataset.r; A.$$("[data-r]", box).forEach((x) => x.setAttribute("aria-pressed", x === b)); tbl.redraw(d.users.filter((u) => !role || u.role === role)); });
    A.$("#new", el).addEventListener("click", () => A.modal({ title: "New account", body: html`<form class="form-grid" novalidate>${A.field("username", "Username", { full: true, hint: "lower-case letters, numbers, dot, dash", attrs: 'autocomplete="off"' })}
        ${A.field("role", "Role", { options: roles.map((r) => ({ value: r, label: fmt.title(r) })) })}${A.field("link", "Patient or doctor ID", { hint: "Required for patients and doctors" })}
        ${A.field("password", "Temporary password", { type: "password", full: true, hint: "At least 10 characters. Share it with the person securely.", attrs: 'autocomplete="new-password"' })}</form>`,
      actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: "Create account", run: async (m) => {
        const f = A.$("form", m);
        const v = A.validate(f, { username: [A.req("Username"), (x) => (/^[a-z0-9._-]{3,64}$/.test(x) ? null : "3–64 lower-case letters, numbers, . _ -")], password: [(x) => (x.length >= 10 ? null : "Use at least 10 characters")],
          link: [(x, all) => (all.role === "patient" && !/^P-\d{4,6}$/i.test(x) ? "Enter the patient ID (P-1234)" : all.role === "doctor" && !/^D-\d+$/i.test(x) ? "Enter the doctor ID (D-01)" : null)] });
        if (!v) return false;
        const body = { username: v.username, password: v.password, role: v.role, patient_id: v.role === "patient" ? v.link.toUpperCase() : null, doctor_id: v.role === "doctor" ? v.link.toUpperCase() : null };
        const u = await A.post("/v1/users", body); d.users.push(u.id ? u : { ...body, password: undefined, active: true, failed_attempts: 0, created_at: new Date().toISOString() }); tbl.redraw(d.users); A.toast(`Account ${v.username} created`, "ok"); } }] }));
  });

  A.view("health", async (el) => {
    A.render(el, html`${A.pageHead("Site reliability", html`Signals from <em>the gateway.</em>`, "Request counts and latency measured at the API gateway. Full per-service dashboards live in Azure Monitor (see monitoring/workbooks).", html`<span class="live" id="live"></span>`)}<div id="h">${A.skeleton(8)}</div>`);
    const load = async () => {
      const t0 = performance.now();
      const d = await A.settle({ health: () => A.get("/health"), ready: () => A.get("/ready"), m: () => A.get("/metrics") });
      const rtt = Math.round(performance.now() - t0);
      const m = A.failed(d.m) ? { counters: [], histograms: [] } : d.m;
      const req = m.counters.filter((c) => c.name === "sh.http.requests");
      const total = req.reduce((s, c) => s + c.value, 0), errs = req.filter((c) => c.dims.status_class === "5xx").reduce((s, c) => s + c.value, 0), c4 = req.filter((c) => c.dims.status_class === "4xx").reduce((s, c) => s + c.value, 0);
      const lat = m.histograms.filter((h) => h.name === "sh.http.duration_ms").map((h) => ({ label: h.dims.route.replace("{rest:path}", "*"), value: Math.round(h.p95), detail: `p50 ${Math.round(h.p50)} ms · p95 ${Math.round(h.p95)} ms · ${h.count} requests` })).sort((a, b) => b.value - a.value);
      const other = m.counters.filter((c) => c.name !== "sh.http.requests");
      A.render(A.$("#h", el), html`<div class="ledger">
        <div class="strip"><div><p class="k">Gateway</p><p class="v" style="font-size:1.25rem">${A.failed(d.health) ? A.badge("failed", "Down") : A.badge("completed", "Healthy")}</p></div><div><p class="k">Ready</p><p class="v" style="font-size:1.25rem">${A.failed(d.ready) ? A.badge("failed", "Not ready") : A.badge("completed", "Ready")}</p></div>
          <div><p class="k">Requests since start</p><p class="v">${total}</p></div><div><p class="k">Server errors (5xx)</p><p class="v" style="${errs ? "color:var(--error)" : ""}">${errs}</p><p class="d">${total ? ((errs / total) * 100).toFixed(2) : "0.00"}% · ${c4} client errors</p></div><div><p class="k">Round trip</p><p class="v">${rtt}<small>ms</small></p></div></div>
        <div class="split"><section>${A.secTitle("01", "Latency by route · p95")}${A.chart.hbars(lat, { unit: " ms" })}<p class="faint" style="font-size:.75rem;margin-top:6px">SLO: p95 under 800 ms for booking and slot search.</p></section>
          <section class="rule-left">${A.secTitle("02", "Fault drill")}<p class="muted" style="font-size:.875rem">Simulate an SMS/email provider outage to rehearse the notification runbook. Messages are retried with back-off and dead-lettered after repeated failures.</p>
            <div class="row" style="margin-top:12px"><button class="btn danger sm" data-fault="true">Start provider outage</button><button class="btn secondary sm" data-fault="false">Restore provider</button></div>
            <p class="faint" style="font-size:.75rem;margin-top:10px">The notification service doesn't report the current fault state, so check delivery failures on Operations after a drill.</p></section></div>
        <section>${A.secTitle("03", "Platform counters")}${other.length ? html`<div class="table-wrap"><table class="data"><thead><tr><th>Metric</th><th>Dimensions</th><th style="text-align:right">Value</th></tr></thead><tbody>${other.map((c) => html`<tr><td class="cell-main">${c.name}</td><td class="cell-sub">${Object.entries(c.dims).map(([k, v]) => `${k}=${v}`).join(" · ")}</td><td class="num" style="text-align:right">${c.value}</td></tr>`)}</tbody></table></div>` : html`<p class="faint">Only request counters have been recorded by the gateway so far.</p>`}</section></div>`);
      A.liveLabel(A.$("#live", el));
    };
    el.addEventListener("click", async (e) => { const b = e.target.closest("[data-fault]"); if (!b) return; const fail = b.dataset.fault === "true";
      if (fail && !(await A.confirm("Start a provider outage drill?", "Outgoing SMS and email will fail until you restore the provider. Patients in this environment won't receive reminders during the drill.", { label: "Start drill", kind: "danger", cancel: "Cancel" }))) return;
      A.busy(b, () => A.post("/v1/notifications/provider-fault", { fail }), fail ? "Provider outage simulated" : "Provider restored").catch(() => {}); });
    await load(); A.every(15000, load);
  });
})(window.A);
