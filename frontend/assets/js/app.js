/* Workspace shell and shared workflows: booking, Ask Saru (patient triage),
   staff triage assist, approvals and the role assistant. Role pages are in roles.js. */
(function (A) {
  "use strict";
  const { html, icon, fmt } = A;

  /* ------------------------------------------------------------ navigation per role */
  A.NAV = {
    patient: [["home", "Today", "home"], ["book", "Book a visit", "calendar"], ["visits", "My visits", "clock"], ["saru", "Ask Saru", "feather"], ["bills", "Bills", "receipt"], ["profile", "Profile", "user"]],
    receptionist: [["desk", "Front desk", "door"], ["register", "Register", "plus"], ["patients", "Patients", "users"], ["book", "Book", "calendar"], ["waitlist", "Waitlist", "clock"], ["assistant", "Assistant", "feather"]],
    doctor: [["today", "Today", "home"], ["consult", "Consultation", "note"], ["alerts", "Lab alerts", "alert"], ["approvals", "Approvals", "shield"], ["triage", "Triage assist", "pulse"]],
    nurse: [["ward", "Wards & beds", "bed"], ["desk", "Check-in", "door"], ["triage", "Triage assist", "pulse"]],
    lab_technician: [["lab", "Lab orders", "flask"], ["alerts", "Critical alerts", "alert"]],
    pharmacist: [["pharmacy", "Dispensary", "pill"], ["stock", "Stock", "stack"], ["approvals", "Approvals", "shield"], ["assistant", "Assistant", "feather"]],
    billing_officer: [["billing", "Billing", "receipt"], ["approvals", "Approvals", "shield"], ["assistant", "Assistant", "feather"]],
    administrator: [["ops", "Operations", "activity"], ["analytics", "Analytics", "grid"], ["people", "People & roles", "users"], ["ward", "Beds", "bed"], ["approvals", "Approvals", "shield"], ["assistant", "Assistant", "feather"]],
    sre: [["ops", "Operations", "activity"], ["health", "Service health", "pulse"], ["assistant", "Assistant", "feather"]],
  };
  A.VIEWS = {};
  A.view = (key, fn) => { A.VIEWS[key] = fn; };
  const APPROVERS = ["doctor", "pharmacist", "billing_officer", "administrator"];

  /* ------------------------------------------------------------ shared caches */
  A.cache = {};
  A.depts = async () => (A.cache.depts ||= await A.get("/v1/departments"));
  A.doctors = async () => {
    if (!A.cache.doctors) { const list = await A.get("/v1/doctors"); A.cache.doctors = Object.fromEntries(list.map((d) => [d.doctor_id, d])); }
    return A.cache.doctors;
  };
  A.deptName = (code) => (A.cache.depts || []).find((d) => d.code === code)?.name || fmt.title(code);
  A.cache.patients = {};
  A.patient = async (pid) => {
    if (!pid) return null;
    if (!(pid in A.cache.patients)) A.cache.patients[pid] = A.get(`/v1/patients/${pid}`).catch(() => null);
    return A.cache.patients[pid];
  };
  A.patientNames = async (ids) => { const uniq = [...new Set(ids.filter(Boolean))]; const res = await Promise.all(uniq.map(A.patient)); return Object.fromEntries(uniq.map((id, i) => [id, res[i]?.full_name || id])); };
  A.age = (dob) => (dob ? Math.floor((Date.now() - new Date(dob)) / 31557600000) : null);

  A.pageHead = (over, title, sub = "", actions = "") => html`<header class="page-head"><div><p class="overline">${over}</p><h1>${title}</h1>${sub ? html`<p class="sub">${sub}</p>` : ""}</div><div class="row">${actions}</div></header>`;
  A.secTitle = (n, title, right = "") => html`<div class="sec-title"><span class="n">${n}</span><h2>${title}</h2>${right ? html`<div class="row">${right}</div>` : ""}</div>`;
  A.greeting = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };
  A.liveLabel = (el) => { const t = Date.now(); const draw = () => { el.textContent = `Live · refreshed ${Math.max(0, Math.round((Date.now() - t) / 1000))}s ago`; }; draw(); A.every(5000, draw); };

  /* ------------------------------------------------------------ shell */
  A.route("/app", async (p) => {
    if (!A.session) return A.go("#/login");
    const me = A.session.me, nav = A.NAV[me.role] || [];
    const key = p.parts[0] || (nav[0] && nav[0][0]);
    const item = nav.find((n) => n[0] === key);
    document.title = `${item ? item[1] : "Not found"} — Crestview CityCare`;
    A.render(A.$("#root"), html`<a class="skip" href="#main">Skip to content</a>
      <header class="masthead"><div class="wrap">
        <div class="top">${A.brandLink(true, "#/app")}
          <span class="badge plain" style="background:rgba(247, 247, 240,.1);color:var(--brass)">${fmt.title(me.role)} workspace</span>
          <div class="who"><span class="avatar" aria-hidden="true">${A.initials(me.username)}</span><span class="meta">${me.username}<small>${fmt.title(me.role)}${me.doctor_id ? ` · ${me.doctor_id}` : ""}${me.patient_id ? ` · ${me.patient_id}` : ""}</small></span>
            <a class="btn ghost sm" href="#/" data-tip="Public site">${icon("home")}<span class="sr">Public site</span></a>
            <button class="btn ghost sm" id="logout" aria-label="Sign out">${icon("logout")} <span>Sign out</span></button></div></div>
        <nav class="tabsbar" aria-label="Workspace">${nav.map(([k, label, ic]) => html`<a href="#/app/${k}" ${k === key ? A.raw('aria-current="page"') : ""} data-nav="${k}">${icon(ic)}${label}</a>`)}</nav>
      </div></header>
      <main class="app wrap" id="main"><div id="view" class="view"></div></main>`);
    A.$("#logout").addEventListener("click", () => { A.clearSession(); A.cache = { patients: {} }; A.toast("You have signed out.", "ok"); A.go("#/login"); });
    if (APPROVERS.includes(me.role)) refreshApprovalCount();
    const el = A.$("#view");
    if (!item || !A.VIEWS[key]) {
      A.render(el, A.empty("Not part of your workspace", "This page isn't available for your role.", html`<a class="btn" href="#/app">Go to your workspace</a>`, false, "think"));
      return;
    }
    await A.VIEWS[key](el, p);
  });
  const refreshApprovalCount = async () => {
    try {
      const list = await A.get("/v1/approvals");
      const a = A.$('[data-nav="approvals"]');
      if (a && list.length) a.insertAdjacentHTML("beforeend", `<span class="count" aria-label="${list.length} pending">${list.length}</span>`);
    } catch (e) { /* the page shows its own error */ }
  };
  A.refreshApprovalCount = () => { A.$('[data-nav="approvals"] .count')?.remove(); refreshApprovalCount(); };

  /* ------------------------------------------------------------ booking (patient + reception) */
  A.view("book", async (el, p) => {
    const me = A.session.me, isPatient = me.role === "patient";
    const reschedule = p.query.get("reschedule");
    const st = { patient: isPatient ? me.patient_id : p.query.get("patient") || "", dept: p.query.get("dept") || "", day: null, slot: null, step: 0 };
    let patientLabel = "";
    const depts = await A.depts().catch(() => []);
    const docs = await A.doctors().catch(() => ({}));
    const docCount = (code) => Object.values(docs).filter((d) => d.department === code).length;
    let original = null;
    if (reschedule) { original = await A.get(`/v1/appointments/${reschedule}`).catch(() => null); if (original) { st.dept = original.department; st.patient = original.patient_id; } }
    if (!isPatient && st.patient) patientLabel = (await A.patient(st.patient))?.full_name || st.patient;
    const steps = isPatient || reschedule ? ["Department", "Day & time", "Confirm"] : ["Patient", "Department", "Day & time", "Confirm"];
    const offset = steps.length === 4 ? 0 : 1; // step index in the 4-step model
    st.step = st.dept && (isPatient || st.patient) ? 2 : (!isPatient && !st.patient && !reschedule ? 0 : 1);

    const days = Array.from({ length: 14 }, (_, i) => { const d = new Date(); d.setDate(d.getDate() + i); return d; });
    st.day = st.day || fmt.iso(days[0]);

    const draw = async () => {
      const cur = st.step - offset;
      A.render(el, html`${A.pageHead(reschedule ? "Reschedule" : isPatient ? "Book a visit" : "Book for a patient",
          reschedule ? html`Move your <em>appointment</em>` : isPatient ? html`When would you like <em>to come in?</em>` : html`Find a <em>free slot</em>`,
          reschedule && original ? `Currently ${A.deptName(original.department)} on ${fmt.dt(original.slot_start)}. The old slot is released when you confirm.` : "Only slots that are genuinely free are shown. Two people can never be booked into the same slot.")}
        <ol class="stepper">${steps.map((s, i) => html`<li class="${i === cur ? "active" : i < cur ? "done" : ""}">${s}</li>`)}</ol>
        <div id="step"></div>`);
      const box = A.$("#step", el);
      if (st.step === 0) return stepPatient(box);
      if (st.step === 1) return stepDept(box);
      if (st.step === 2) return stepSlot(box);
      return stepConfirm(box);
    };
    const stepPatient = (box) => {
      A.render(box, html`<div class="split"><div><label class="search">${icon("search")}<span class="sr">Search patients</span><input class="input" id="pq" placeholder="Name or patient ID, e.g. P-1002" autocomplete="off"></label><div id="pres" style="margin-top:16px"></div></div>
        <aside class="panel tint"><b>New to the hospital?</b><p class="muted" style="margin:6px 0 14px;font-size:.875rem">Register the patient first; you'll come straight back here.</p><a class="btn secondary sm" href="#/app/register">${icon("plus")} Register patient</a></aside></div>`);
      const input = A.$("#pq", box), res = A.$("#pres", box);
      let t;
      const search = async () => {
        const q = input.value.trim();
        if (q.length < 2) { A.render(res, html`<p class="faint">Type at least two characters.</p>`); return; }
        A.render(res, A.skeleton(3));
        try {
          const r = await A.get("/v1/patients", { q, page_size: 8 });
          A.render(res, r.items.length ? html`<ul class="rows">${r.items.map((x) => html`<li><span class="ico">${A.initials(x.full_name)}</span><div class="grow"><b>${x.full_name}</b><div class="cell-sub">${x.patient_id} · ${fmt.title(x.gender)} · ${A.age(x.dob)} yrs</div></div><button class="btn sm" data-pid="${x.patient_id}" data-name="${x.full_name}">Select ${icon("arrow")}</button></li>`)}</ul>`
            : A.empty("No patient found", "Check the spelling or register them as a new patient.", "", true, "think"));
          A.on(res, "[data-pid]", "click", (e, b) => { st.patient = b.dataset.pid; patientLabel = b.dataset.name; st.step = 1; draw(); });
        } catch (e) { A.render(res, A.errorState(e, "patients")); }
      };
      input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(search, 250); });
      input.focus();
    };
    const stepDept = (box) => {
      A.render(box, html`${!isPatient ? html`<p class="muted" style="margin-bottom:14px">Booking for <b>${patientLabel}</b> (${st.patient}) · <button class="btn tertiary sm" id="chg">change</button></p>` : ""}
        <div class="choices">${depts.map((d) => html`<button class="choice" data-dept="${d.code}" aria-pressed="${d.code === st.dept}"><b>${d.name}</b><small>${docCount(d.code)} doctor${docCount(d.code) === 1 ? "" : "s"}</small></button>`)}</div>
        ${isPatient ? html`<p class="faint" style="margin-top:18px;font-size:.875rem">Not sure which department? <a href="#/app/saru">Ask Saru</a> to help you choose.</p>` : ""}`);
      A.on(box, "[data-dept]", "click", (e, b) => { st.dept = b.dataset.dept; st.slot = null; st.step = 2; draw(); });
      A.$("#chg", box)?.addEventListener("click", () => { st.step = 0; draw(); });
    };
    const stepSlot = async (box) => {
      A.render(box, html`<div class="row between" style="margin-bottom:14px"><p><b>${A.deptName(st.dept)}</b> ${!reschedule ? html`· <button class="btn tertiary sm" id="chg">change department</button>` : ""}</p>
          <div class="seg" role="group" aria-label="Part of day"><button data-part="" aria-pressed="${!st.part}">All day</button><button data-part="morning" aria-pressed="${st.part === "morning"}">Morning</button><button data-part="afternoon" aria-pressed="${st.part === "afternoon"}">Afternoon</button></div></div>
        <div class="days" role="group" aria-label="Choose a day">${days.map((d) => html`<button class="day" data-day="${fmt.iso(d)}" aria-pressed="${fmt.iso(d) === st.day}"><small>${d.toLocaleDateString("en-IN", { weekday: "short" })}</small><b>${d.getDate()}</b><small>${d.toLocaleDateString("en-IN", { month: "short" })}</small></button>`)}</div>
        <div id="slots" style="margin-top:20px">${A.skeleton(3)}</div>
        <div class="row end" style="margin-top:24px"><button class="btn secondary" id="back">${icon("back")} Back</button><button class="btn" id="next" ${st.slot ? "" : A.raw("disabled")}>Review booking ${icon("arrow")}</button></div>`);
      A.$("#chg", box)?.addEventListener("click", () => { st.step = 1; draw(); });
      A.$("#back", box).addEventListener("click", () => { st.step = reschedule ? 2 : 1; if (reschedule) history.back(); else draw(); });
      A.$("#next", box).addEventListener("click", () => { st.step = 3; draw(); });
      A.on(box, "[data-day]", "click", (e, b) => { st.day = b.dataset.day; st.slot = null; stepSlot(box); });
      A.on(box, "[data-part]", "click", (e, b) => { st.part = b.dataset.part; st.slot = null; stepSlot(box); });
      const res = A.$("#slots", box);
      try {
        const r = await A.get("/v1/appointments/slots", { department: st.dept, date: st.day, part: st.part || undefined, limit: 50 });
        const now = Date.now();
        const slots = (r.slots || []).filter((s) => new Date(s.start) > now);
        if (!slots.length) { A.render(res, A.empty("No free times on this day", "Try another day; new slots open as schedules are published.", isPatient ? html`<button class="btn secondary sm" id="wl">Join the waitlist for this day</button>` : "", true, "think")); A.$("#wl", res)?.addEventListener("click", (e) => A.busy(e.currentTarget, () => A.post("/v1/waitlist", { patient_id: st.patient, department: st.dept, preferred_date: st.day }), "You're on the waitlist. We'll message you if a slot frees up.")); return; }
        const byDoc = {};
        slots.forEach((s) => { (byDoc[s.doctor_id] ||= { name: s.doctor_name || docs[s.doctor_id]?.name || s.doctor_id, list: [] }).list.push(s); });
        A.render(res, html`${Object.entries(byDoc).map(([id, g]) => html`<div style="margin-bottom:18px"><p class="row" style="margin-bottom:10px"><span class="ico" style="width:30px;height:30px;border-radius:50%;background:var(--sage-100);display:grid;place-items:center;font-size:.75rem;font-weight:700;color:var(--petrol-700)">${A.initials(g.name.replace("Dr. ", ""))}</span><b>${g.name}</b><span class="faint">${g.list.length} free</span></p>
          <div class="slots">${g.list.map((s) => html`<button class="slot" data-slot="${s.slot_id}" aria-pressed="${st.slot && st.slot.slot_id === s.slot_id}"><b>${fmt.time(s.start)}</b><small>until ${fmt.time(s.end)}</small></button>`)}</div></div>`)}`);
        A.on(res, "[data-slot]", "click", (e, b) => {
          st.slot = slots.find((s) => s.slot_id === b.dataset.slot);
          A.$$("[data-slot]", res).forEach((x) => x.setAttribute("aria-pressed", x === b));
          A.$("#next", box).disabled = false;
        });
      } catch (e) { A.render(res, A.errorState(e, "slots")); }
    };
    const stepConfirm = (box) => {
      const s = st.slot, doc = s.doctor_name || docs[s.doctor_id]?.name || s.doctor_id;
      A.render(box, html`<div class="split"><div class="summary-ticket">
          <div class="top"><p class="overline">${reschedule ? "New time" : "Your appointment"}</p><h3 class="serif" style="font-size:1.75rem;font-weight:500;margin-top:6px">${fmt.day(s.start)}</h3><p class="muted">${fmt.time(s.start)} – ${fmt.time(s.end)}</p></div>
          <div class="body"><div><span class="muted">Department</span><b>${A.deptName(s.department)}</b></div><div><span class="muted">Doctor</span><b>${doc}</b></div>
            <div><span class="muted">Patient</span><b>${isPatient ? "You" : patientLabel} · ${st.patient}</b></div><div><span class="muted">Booked through</span><b>${isPatient ? "Patient portal" : "Reception desk"}</b></div></div></div>
        <aside class="stack"><div class="human-review">${icon("bell")}<span>Reminders go out 24 hours and 2 hours before, using the patient's preferred channel.</span></div>
          <p class="faint" style="font-size:.875rem">Please arrive 15 minutes early and bring any previous reports.</p>
          <div class="row"><button class="btn secondary" id="back">${icon("back")} Change time</button><button class="btn lg" id="confirm">${reschedule ? "Confirm new time" : "Confirm booking"}</button></div></aside></div>`);
      A.$("#back", box).addEventListener("click", () => { st.step = 2; draw(); });
      A.$("#confirm", box).addEventListener("click", async (e) => {
        try {
          const a = await A.busy(e.currentTarget, () => (reschedule ? A.put(`/v1/appointments/${reschedule}`, { slot_id: s.slot_id })
            : A.post("/v1/appointments", { patient_id: st.patient, slot_id: s.slot_id, channel: isPatient ? "portal" : "reception" })));
          A.render(box, html`<div class="split"><div class="feature"><span class="arc"></span><p class="overline">${reschedule ? "Rescheduled" : "Booked"}</p><h3>${A.deptName(a.department)}, ${fmt.day(a.slot_start)}</h3>
              <div class="meta"><div><small>Time</small><b>${fmt.time(a.slot_start)}</b></div><div><small>Reference</small><b>${a.appointment_id}</b></div><div><small>Status</small><b>${fmt.title(a.status)}</b></div></div></div>
            <div class="empty compact" style="justify-items:start;text-align:left">${A.saru("bob")}<h3>All set.</h3><p>The doctor's schedule has been updated and a confirmation is on its way.</p>
              <div class="row"><a class="btn" href="#/app/${isPatient ? "visits" : "desk"}">${isPatient ? "See my visits" : "Back to front desk"}</a><a class="btn secondary" href="#/app/book">Book another</a></div></div></div>`);
        } catch (err) {
          if (err.status === 409) { A.toast("Someone took that slot a moment ago. Please pick another time.", "bad"); st.slot = null; st.step = 2; draw(); }
        }
      });
    };
    draw();
  });

  /* ------------------------------------------------------------ chat rendering */
  const bubble = (r) => {
    if (r.escalated) return html`<div class="with-mascot">${A.saru("alert", "saru-sm", "Saru")}<div class="bubble escalated"><div class="tag">${icon("alert")} EMERGENCY SIGNS · STAFF ALERTED</div>${r.reply}</div></div>`;
    if (r.blocked_rule) return html`<div class="with-mascot">${A.saru("think", "saru-sm", "Saru")}<div class="bubble blocked"><div class="tag">${icon("shield")} OUTSIDE WHAT SARU CAN ADVISE</div>${r.reply}</div></div>`;
    return html`<div class="with-mascot">${A.saru("", "saru-sm", "Saru")}<div class="bubble"><div class="tag">${icon("feather")} ${r.agent ? fmt.title(r.agent) : "Saru"} assistant · AI-generated</div>${r.reply || "No reply."}
      ${r.citations?.length ? html`<div class="cites">${r.citations.map((c) => html`<span title="Source">${c}</span>`)}</div>` : ""}
      ${r.approval ? html`<div class="human-review" style="margin-top:10px">${icon("shield")}<span>Waiting for approval by a ${fmt.title(r.approval.approver_role)} · ${r.approval.approval_id}</span></div>` : ""}
      ${r.disclaimer ? html`<p class="faint" style="font-size:.75rem;margin-top:8px">${r.disclaimer}</p>` : ""}</div></div>`;
  };
  const typing = () => html`<div class="with-mascot" id="typing">${A.saru("think bob", "saru-sm", "Saru is thinking")}<div class="typing" aria-label="Saru is thinking"><i></i><i></i><i></i></div></div>`;

  /* ------------------------------------------------------------ Ask Saru: guided symptom intake (patients) */
  const AREAS = [["skin rash or itching", "Skin"], ["chest discomfort or palpitations", "Heart"], ["stomach pain or vomiting", "Stomach"], ["joint, back or bone pain", "Joints & back"],
    ["ear, nose or throat problem", "Ear, nose, throat"], ["headache or dizziness", "Head"], ["fever, cough or cold", "Fever & cough"], ["a problem with my child", "My child"]];
  const DURATIONS = ["since today", "for 2-3 days", "for about a week", "for more than two weeks"];
  const FLAGS = [["severe chest pain", "Severe chest pain"], ["difficulty breathing", "Difficulty breathing"], ["fainting", "Fainted or nearly fainted"], ["severe bleeding", "Heavy bleeding"], ["face drooping or slurred speech", "Face drooping or slurred speech"]];

  A.view("saru", async (el) => {
    const st = { area: null, dur: null, flags: new Set(), session: null };
    A.render(el, html`${A.pageHead("Ask Saru", html`Tell us what's wrong, <em>we'll find the right door.</em>`, "Saru helps you choose a department and spots emergency signs. Saru never diagnoses or recommends medicines; a clinician always does that.")}
      <div class="assist">
        <aside class="stack">
          <div style="width:110px">${A.saru("bob", "", "Saru")}</div>
          <div class="alert bad">${icon("alert")}<span><b>In an emergency don't wait.</b> Go to the Emergency Department or call 112 (ambulance 108).</span></div>
          <details class="x" open><summary>What Saru can do</summary><div class="x-body">Suggest a department, explain hospital services, help you book, and alert a nurse if you describe emergency signs.</div></details>
          <details class="x"><summary>What Saru won't do</summary><div class="x-body">Give a diagnosis, recommend medicines or doses, or show anyone else's information.</div></details>
          <details class="x"><summary>Who sees this conversation</summary><div class="x-body">Messages are processed to answer you. If emergency signs are found, the triage nurse on duty is alerted. Logs never contain your message text.</div></details>
        </aside>
        <div class="convo"><div class="log" id="log" aria-live="polite">
          <div class="with-mascot">${A.saru("", "saru-sm", "Saru")}<div class="bubble"><div class="tag">${icon("feather")} SARU</div>Hello${A.session.me.patient_id ? "" : ""}! Choose what fits best below, or type in your own words.</div></div>
          <div id="intake" class="stack" style="padding-left:44px">
            <div><p class="label" style="margin-bottom:8px">1 · Where is the problem?</p><div class="chips" data-group="area">${AREAS.map(([v, l]) => html`<button class="chip" data-v="${v}" aria-pressed="false">${l}</button>`)}</div></div>
            <div><p class="label" style="margin-bottom:8px">2 · How long has it been?</p><div class="chips" data-group="dur">${DURATIONS.map((v) => html`<button class="chip" data-v="${v}" aria-pressed="false">${v}</button>`)}</div></div>
            <div><p class="label" style="margin-bottom:8px">3 · Any of these right now?</p><div class="chips" data-group="flags">${FLAGS.map(([v, l]) => html`<button class="chip" data-v="${v}" aria-pressed="false">${l}</button>`)}<button class="chip" data-v="none" aria-pressed="false">None of these</button></div></div>
            <div><button class="btn" id="go" disabled>Get guidance ${icon("arrow")}</button></div>
          </div></div>
          <form id="chat"><label class="sr" for="msg">Message</label><input class="input" id="msg" maxlength="2000" placeholder="Or describe it in your own words…" autocomplete="off"><button class="btn icon" aria-label="Send">${icon("arrow")}</button></form>
        </div>
      </div>`);
    const log = A.$("#log", el), go = A.$("#go", el);
    const ready = () => { go.disabled = !(st.area && st.dur && st.flags.size); };
    A.on(el, ".chips .chip", "click", (e, b) => {
      const g = b.parentElement.dataset.group;
      if (g === "flags") {
        if (b.dataset.v === "none") { st.flags = new Set(["none"]); A.$$("button", b.parentElement).forEach((x) => x.setAttribute("aria-pressed", x === b)); }
        else { st.flags.delete("none"); A.$('[data-v="none"]', b.parentElement).setAttribute("aria-pressed", "false");
          const on = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", on); on ? st.flags.add(b.dataset.v) : st.flags.delete(b.dataset.v); }
      } else { st[g] = b.dataset.v; A.$$("button", b.parentElement).forEach((x) => x.setAttribute("aria-pressed", x === b)); }
      ready();
    });
    const send = async (text) => {
      log.insertAdjacentHTML("beforeend", String(html`<div class="bubble me">${text}</div>`) + String(typing()));
      log.scrollTop = log.scrollHeight;
      try {
        const r = await A.post("/v1/chat", { message: text, session_id: st.session || undefined });
        st.session = r.session_id;
        A.$("#typing", log)?.remove();
        log.insertAdjacentHTML("beforeend", String(bubble(r)) + String(outcome(r)));
      } catch (e) { A.$("#typing", log)?.remove(); log.insertAdjacentHTML("beforeend", String(A.errorState(e, "Saru's answer"))); }
      log.scrollTop = log.scrollHeight;
    };
    const outcome = (r) => {
      if (r.escalated) return html`<div class="priority" style="border-color:var(--clay)"><p class="overline" style="color:var(--clay-700)">Priority</p><b style="font-size:1.125rem">Emergency signs described</b>
          <div class="scale" aria-hidden="true"><i class="on u4"></i><i class="on u4"></i><i class="on u4"></i><i class="on u4"></i></div>
          <p class="muted" style="font-size:.875rem">Why: your message mentions signs that hospital triage rules (TRI-01) always treat as possible emergencies. This is a safety rule, not a diagnosis.</p>
          <div class="human-review" style="margin-top:10px">${icon("users")}<span>Escalated to the triage nurse on duty for human review.</span></div></div>`;
      if (r.blocked_rule) return "";
      return html`<div class="priority"><p class="overline">Next step</p><b style="font-size:1.0625rem">No emergency signs found in what you described</b>
          <div class="scale" aria-hidden="true"><i class="on"></i><i></i><i></i><i></i></div>
          <p class="muted" style="font-size:.875rem">This is guidance to help you choose a department, not a clinical assessment. If symptoms get worse, seek care urgently.</p>
          <div class="row" style="margin-top:12px"><a class="btn sm" href="#/app/book">Book an appointment ${icon("arrow")}</a></div></div>`;
    };
    go.addEventListener("click", () => {
      const flags = [...st.flags].filter((f) => f !== "none");
      const text = `I have ${st.area} ${st.dur}.${flags.length ? ` I also have ${flags.join(", ")}.` : ""} Which department should I see?`;
      A.$("#intake", el).remove();
      send(text);
    });
    A.$("#chat", el).addEventListener("submit", (e) => { e.preventDefault(); const i = A.$("#msg", el); const t = i.value.trim(); if (!t) return; i.value = ""; send(t); });
  });

  /* ------------------------------------------------------------ assistant (other roles) */
  const PROMPTS = {
    receptionist: ["What are the visiting hours?", "Which documents are needed for an insurance claim?", "Which department treats knee pain?"],
    pharmacist: ["Check prescription safety for the next pending prescription", "Which medicines interact with warfarin?"],
    billing_officer: ["Explain the latest invoice for P-1001", "What does the tariff say about room charges?"],
    administrator: ["Give me today's operations brief", "What is the bed occupancy?"],
    sre: ["Give me today's operations brief", "What are the current waiting times?"],
  };
  A.view("assistant", async (el) => {
    const role = A.session.me.role;
    let session = null;
    const agents = await A.get("/v1/agents").catch(() => ({ agents: [] }));
    A.render(el, html`${A.pageHead("Assistant", html`Ask, and <em>Saru prepares it.</em>`, "Answers are grounded in hospital policy and the records your role can see. Anything that changes data waits for a person's approval.")}
      <div class="assist"><aside class="stack"><div style="width:100px">${A.saru("bob", "", "Saru")}</div>
          <div><p class="label">Assistants available to you</p><div class="chips" style="margin-top:8px">${agents.agents.length ? agents.agents.map((a) => html`<span class="badge petrol plain">${fmt.title(a)}</span>`) : html`<span class="faint">None for this role</span>`}</div></div>
          <div><p class="label" style="margin-bottom:8px">Try asking</p><div class="stack" style="--g:6px">${(PROMPTS[role] || []).map((t) => html`<button class="btn secondary sm" style="white-space:normal;text-align:left;height:auto;padding:8px 14px" data-p="${t}">${t}</button>`)}</div></div>
          <div class="human-review">${icon("shield")}<span>AI output is decision support. Check it before acting.</span></div></aside>
        <div class="convo"><div class="log" id="log" aria-live="polite"><div class="with-mascot">${A.saru("", "saru-sm", "Saru")}<div class="bubble"><div class="tag">${icon("feather")} SARU</div>How can I help with your work today?</div></div></div>
          <form id="chat"><label class="sr" for="msg">Message</label><input class="input" id="msg" maxlength="2000" placeholder="Ask about policy, a record ID, an invoice, the operations brief…" autocomplete="off"><button class="btn icon" aria-label="Send">${icon("arrow")}</button></form></div></div>`);
    const log = A.$("#log", el);
    const send = async (text) => {
      log.insertAdjacentHTML("beforeend", String(html`<div class="bubble me">${text}</div>`) + String(typing())); log.scrollTop = log.scrollHeight;
      const ctx = {}; const m = text.match(/\b(P-\d{4,6}|INV-[\w-]+|E-[\w-]+|O-[\w-]+|RX-[\w-]+)\b/i);
      if (m) { const id = m[1].toUpperCase(); ctx[id.startsWith("P-") ? "patient_id" : id.startsWith("INV") ? "invoice_id" : id.startsWith("E-") ? "encounter_id" : id.startsWith("O-") ? "order_id" : "prescription_id"] = id; }
      try { const r = await A.post("/v1/chat", { message: text, session_id: session || undefined, context: ctx }); session = r.session_id; A.$("#typing", log)?.remove(); log.insertAdjacentHTML("beforeend", String(bubble(r))); if (r.approval) A.refreshApprovalCount(); }
      catch (e) { A.$("#typing", log)?.remove(); log.insertAdjacentHTML("beforeend", String(A.errorState(e, "the answer"))); }
      log.scrollTop = log.scrollHeight;
    };
    A.on(el, "[data-p]", "click", (e, b) => send(b.dataset.p));
    A.$("#chat", el).addEventListener("submit", (e) => { e.preventDefault(); const i = A.$("#msg", el); const t = i.value.trim(); if (t) { i.value = ""; send(t); } });
  });

  /* ------------------------------------------------------------ triage assist (nurse, doctor) */
  const URG = { routine: 1, standard: 2, urgent: 3, emergency: 4 };
  A.view("triage", async (el, p) => {
    A.render(el, html`${A.pageHead("Triage assist", html`A second pair of eyes, <em>never the final word.</em>`, "The triage assistant applies the hospital's triage protocol (TRI-01 to TRI-04) and explains its reasoning. You decide the priority.")}
      <div class="split"><form id="tf" class="stack" novalidate>
          <div class="form-grid">${A.field("patient_id", "Patient ID", { value: p.query.get("patient") || "", hint: "e.g. P-1002", required: true, attrs: 'autocomplete="off"' })}${A.field("encounter_id", "Encounter ID (optional)", { attrs: 'autocomplete="off"' })}</div>
          ${A.field("symptoms", "Presenting complaint", { type: "textarea", hint: "Symptoms, duration and any observations. Avoid names and contact details.", required: true, attrs: 'maxlength="1500"' })}
          <div class="row"><button class="btn" type="submit">${icon("pulse")} Suggest priority</button><span class="faint" style="font-size:.8125rem">AI-generated decision support. A clinician must review it.</span></div>
        </form>
        <div id="out" class="rule-left">${A.empty("No assessment yet", "Describe the complaint and Saru will suggest an urgency and department, with the protocol rules it used.", "", true, "think")}</div></div>`);
    const form = A.$("#tf", el), out = A.$("#out", el);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const d = A.validate(form, { patient_id: [A.req("Patient ID"), (v) => (/^P-\d{4,6}$/i.test(v.trim()) ? null : "Use the format P-1234")], symptoms: [A.req("Presenting complaint")] });
      if (!d) return;
      const pid = d.patient_id.trim().toUpperCase();
      A.render(out, html`<div class="with-mascot">${A.saru("think bob", "saru-sm")}<div class="typing"><i></i><i></i><i></i></div></div>`);
      try {
        const r = await A.busy(A.$("button[type=submit]", form), () => A.post("/v1/chat", { message: d.symptoms, agent: "triage", context: { patient_id: pid, encounter_id: d.encounter_id || undefined } }));
        const data = r.data || {};
        const urgency = r.escalated ? "emergency" : data.urgency;
        if (!urgency) { A.render(out, bubble(r)); return; }
        const lvl = URG[urgency] || 2;
        A.render(out, html`<div class="priority" style="${lvl >= 3 ? "border-color:var(--clay)" : ""}"><p class="overline">Suggested priority</p>
            <div class="row between"><b class="serif" style="font-size:1.75rem;font-weight:500">${fmt.title(urgency)}</b>${A.badge(urgency)}</div>
            <div class="scale" aria-label="Priority ${lvl} of 4">${[1, 2, 3, 4].map((i) => html`<i class="${i <= lvl ? `on u${lvl}` : ""}"></i>`)}</div>
            <p class="muted">Suggested department: <b>${data.department ? A.deptName(data.department) : "—"}</b></p>
            <p class="label" style="margin-top:14px">Why</p><ul style="margin:6px 0 0;padding-left:18px;font-size:.875rem">${(data.reasons || [r.reply]).map((x) => html`<li>${x}</li>`)}</ul>
            ${(data.red_flags || []).length ? html`<p class="label" style="margin-top:10px">Red flags</p><div class="chips">${data.red_flags.map((f) => html`<span class="badge bad">${f}</span>`)}</div>` : ""}
            ${r.citations?.length ? html`<div class="cites" style="margin-top:10px;display:flex;gap:6px;flex-wrap:wrap">${r.citations.map((c) => html`<span class="badge plain">${c}</span>`)}</div>` : ""}
            <div class="human-review" style="margin-top:14px">${icon("users")}<span>${r.escalated ? "Red flag escalated to staff. " : ""}Requires clinician review: accept to record it, or change the priority.</span></div>
            <div class="row" style="margin-top:14px"><label class="field" style="min-width:160px"><span class="sr">Final priority</span><select class="input" id="final">${Object.keys(URG).map((u) => html`<option ${u === urgency ? A.raw("selected") : ""} value="${u}">${fmt.title(u)}</option>`)}</select></label>
              <button class="btn" id="save">Record triage note</button></div></div>`);
        A.$("#save", out).addEventListener("click", (ev) => A.busy(ev.currentTarget, () => A.post("/v1/encounters/triage-notes", {
          patient_id: pid, encounter_id: d.encounter_id || null, urgency: A.$("#final", out).value, department: data.department || "general_medicine",
          reasons: (data.reasons || []).slice(0, 10), red_flag: !!r.escalated || (data.red_flags || []).length > 0 }), "Triage note saved to the patient's record").catch(() => {}));
      } catch (err) { A.render(out, A.errorState(err, "the triage suggestion")); }
    });
  });

  /* ------------------------------------------------------------ approvals */
  A.view("approvals", async (el) => {
    let status = "pending";
    const draw = async () => {
      A.render(el, html`${A.pageHead("Human in the loop", html`Waiting for <em>your decision</em>`, "AI assistants prepare these actions; nothing happens until someone with your role approves it. Every decision is audited.",
          html`<div class="seg" role="group" aria-label="Status">${["pending", "approved", "rejected", "expired"].map((s) => html`<button data-s="${s}" aria-pressed="${s === status}">${fmt.title(s)}</button>`)}</div>`)}<div id="list">${A.skeleton(5)}</div>`);
      A.on(el, "[data-s]", "click", (e, b) => { status = b.dataset.s; draw(); });
      const list = A.$("#list", el);
      try {
        const rows = await A.get("/v1/approvals", { status });
        if (!rows.length) { A.render(list, A.empty(status === "pending" ? "You're all caught up" : `No ${status} approvals`, status === "pending" ? "When an assistant prepares something that needs your sign-off, it appears here." : "")); return; }
        A.render(list, html`<ul class="rows">${rows.map((a) => html`<li style="align-items:flex-start"><span class="ico brass">${icon("shield")}</span>
            <div class="grow"><div class="row"><b>${a.summary}</b>${A.badge(a.status)}</div>
              <div class="cell-sub">${fmt.title(a.action_type)} · prepared by the ${fmt.title(a.agent)} assistant · ${fmt.ago(A.utc(a.created_at))} · ${a.approval_id}${a.decided_at ? ` · decided ${fmt.ago(A.utc(a.decided_at))}` : ""}</div>
              <details class="x" style="border:0"><summary style="padding:6px 0;font-size:.8125rem;color:var(--petrol-700)">Review what will happen</summary><div class="x-body"><pre style="white-space:pre-wrap;font-size:.75rem;background:var(--bone);padding:12px;border-radius:8px;margin:0">${JSON.stringify(a.payload, null, 2)}</pre></div></details>
              ${a.reason ? html`<p class="faint" style="font-size:.8125rem">Reason: ${a.reason}</p>` : ""}</div>
            ${a.status === "pending" ? html`<div class="row"><button class="btn secondary sm" data-rej="${a.approval_id}">Reject</button><button class="btn sm" data-ok="${a.approval_id}">Approve</button></div>` : ""}</li>`)}</ul>`);
        const decide = async (id, decision) => {
          const ok = await A.modal({ title: decision === "approve" ? "Approve this action?" : "Reject this action?",
            body: html`<div class="stack"><p class="muted">${decision === "approve" ? "The prepared action will run now under your name." : "The action will not run. The assistant's requester will see your reason."}</p>${A.field("reason", decision === "approve" ? "Note (optional)" : "Reason", { type: "textarea", attrs: 'maxlength="256"' })}</div>`,
            actions: [{ label: "Cancel", kind: "secondary", value: false }, { label: decision === "approve" ? "Approve" : "Reject", kind: decision === "approve" ? "" : "danger",
              run: async (m) => { const reason = A.$("textarea", m).value.trim(); if (decision === "reject" && !reason) { A.toast("Add a reason so the requester knows why.", "bad"); return false; }
                return A.post(`/v1/approvals/${id}/decision`, { decision, reason: reason || undefined }); } }] });
          if (ok) { A.toast(decision === "approve" ? "Approved. The action has run." : "Rejected.", "ok"); A.refreshApprovalCount(); draw(); }
        };
        A.on(list, "[data-ok]", "click", (e, b) => decide(b.dataset.ok, "approve"));
        A.on(list, "[data-rej]", "click", (e, b) => decide(b.dataset.rej, "reject"));
      } catch (e) { A.render(list, A.errorState(e, "approvals")); }
    };
    draw();
  });

  /* ------------------------------------------------------------ boot */
  document.addEventListener("DOMContentLoaded", () => { A.loadSession(); A.loadPhotos(); A.dispatch(); });
})(window.A);
