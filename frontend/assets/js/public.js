/* Public pages: landing, sign-in, brand guidelines, not found. */
(function (A) {
  "use strict";
  const { html, icon } = A;
  const root = () => A.$("#root");

  const pubNav = () => html`<header class="pubnav"><div class="wrap">
    ${A.brandLink()}
    <nav aria-label="Primary"><a href="#/?s=platform">Platform</a><a href="#/?s=journey">Patient journey</a><a href="#/?s=ai">Supervised AI</a><a href="#/?s=safety">Trust &amp; safety</a><a href="#/brand">Brand</a></nav>
    ${A.session ? html`<a class="btn" href="#/app">Open workspace ${icon("arrow")}</a>` : html`<a class="btn secondary" href="#/login">Sign in</a>`}
  </div></header>`;

  const footer = () => html`<footer class="site"><div class="wrap">
    <div class="cols">
      <div>${A.brandLink(true)}<p style="margin-top:16px;max-width:34ch">Care coordination for hospitals: appointments, records, labs, pharmacy, billing and beds on one event-driven platform, with AI that always defers to clinicians.</p></div>
      <div><h5>Platform</h5><a href="#/?s=platform">Capabilities</a><a href="#/?s=journey">Patient journey</a><a href="#/?s=ai">Supervised AI</a></div>
      <div><h5>For teams</h5><a href="#/login">Staff sign-in</a><a href="#/login">Patient portal</a><a href="#/brand">Design system</a></div>
      <div><h5>Safety</h5><a href="#/?s=safety">Human approval</a><a href="#/?s=safety">Privacy</a><a href="#/?s=safety">Audit trail</a></div>
    </div>
    <div class="legal"><span>© ${new Date().getFullYear()} Crestview CityCare · Training build with synthetic data only. Not for clinical use.</span><span>In an emergency call 112 (ambulance 108).</span></div>
  </div></footer>`;

  /* ------------------------------------------------------------ landing */
  A.route("/", (p) => {
    document.title = "Crestview CityCare — calm, coordinated hospital care";
    A.render(root(), html`<a class="skip" href="#main">Skip to content</a>${pubNav()}<main id="main">
      <section class="hero"><div class="wrap">
        <div>
          <p class="overline">Hospital operating platform</p>
          <h1 class="display" style="margin-top:14px">Every patient, every handover, <em>held together.</em></h1>
          <p class="lede" style="margin-top:22px">Crestview CityCare connects the front desk, wards, labs, pharmacy and billing so that information arrives before the patient does, and AI assistants prepare the work while clinicians stay in charge.</p>
          <div class="row cta"><a class="btn lg" href="#/login">Sign in to your workspace ${icon("arrow")}</a><a class="btn lg secondary" href="#/?s=journey">See the patient journey</a></div>
          <div class="proof">
            <div><b>9 services</b>one record of care, each with its own data</div>
            <div><b>7 assistants</b>supervised, cited, never diagnosing</div>
            <div><b>Every AI action</b>waits for a person, and is audited</div>
          </div>
        </div>
        <div class="hero-art">
          ${A.plate("reception", "main")}
          ${A.plate("consult", "side")}
          <div class="note">${A.saru("", "", "Saru")}<p><b>Saru</b> noticed a critical potassium result and has alerted Dr. Kapoor for review.</p></div>
        </div>
      </div></section>

      <section class="section" id="platform"><div class="wrap">
        <div class="section-head"><span class="idx">01</span><h2>One platform for the whole hospital day.</h2></div>
        <div class="caps">
          <article><span class="glyph">${icon("calendar")}</span><h3>Front desk without friction</h3><p>Real-time slots across departments, double-booking prevented at the database, walk-in tokens, waitlists and check-in in one screen.</p></article>
          <article><span class="glyph">${icon("note")}</span><h3>Clinical records that follow the patient</h3><p>Encounters, vitals, allergies, orders and prescriptions with full edit history, so nothing is lost between departments.</p></article>
          <article><span class="glyph">${icon("flask")}</span><h3>Labs that escalate themselves</h3><p>Critical results raise an alert the moment they are entered and stay open until a doctor acknowledges them.</p></article>
          <article><span class="glyph">${icon("pill")}</span><h3>Safer dispensing</h3><p>Interaction and allergy checks before a pharmacist approves, with stock that updates as medicines leave the shelf.</p></article>
          <article><span class="glyph">${icon("bed")}</span><h3>Beds and admissions</h3><p>Ward occupancy, transfers and discharge as a coordinated workflow, with automatic roll-back if a step fails.</p></article>
          <article><span class="glyph">${icon("receipt")}</span><h3>Billing that explains itself</h3><p>Charges collect as care happens; invoices, payments and insurance pre-checks with every number traced to its source.</p></article>
        </div>
      </div></section>

      <section class="section" id="journey"><div class="wrap">
        <div class="section-head"><span class="idx">02</span><h2>The patient journey, without the waiting-room uncertainty.</h2></div>
        <ol class="journey">
          <li><h4>Find the right door</h4><p>Describe symptoms; Saru suggests a department and flags anything urgent to a nurse.</p></li>
          <li><h4>Book in seconds</h4><p>Pick a day and a time that is really free. Reminders arrive by SMS or email.</p></li>
          <li><h4>Arrive and check in</h4><p>Reception checks you in and the doctor's list updates at once.</p></li>
          <li><h4>Consultation</h4><p>Your history, allergies and results are already on the doctor's screen.</p></li>
          <li><h4>Home, informed</h4><p>Prescriptions, invoices and released results in one place.</p></li>
        </ol>
      </div></section>

      <section class="section dark-band" id="ai"><div class="wrap">
        <div class="section-head"><span class="idx" style="color:var(--brass)">03</span><h2>AI that prepares the work, and asks before it acts.</h2></div>
        <div class="flow">
          <ol>
            <li><span>i</span><div><b>Guard the input</b><p>Emergency signs are escalated to staff before any assistant answers. Requests for a diagnosis or a dose are redirected to a clinician.</p></div></li>
            <li><span>ii</span><div><b>Route to a specialist assistant</b><p>Concierge, triage, documentation, lab, pharmacy, billing and operations assistants, each limited to the tools its role allows.</p></div></li>
            <li><span>iii</span><div><b>Ground every answer</b><p>Answers cite hospital policy and the patient's own record, never guesswork.</p></div></li>
            <li><span>iv</span><div><b>Wait for a person</b><p>Summaries, overrides, claims and discharges pause for approval by the right role, then everything is audited.</p></div></li>
          </ol>
          <div class="guard-card">
            <div class="row" style="gap:12px">${A.saru("alert", "", "Saru on alert")}<div><p class="overline" style="color:var(--brass)">Live example</p><b style="color:var(--ivory)">How Saru handles an emergency</b></div></div>
            <div class="chat-line me">I have crushing chest pain and my left arm feels numb.</div>
            <div class="chat-line alert"><b>This may be an emergency.</b> A nurse has been alerted. If you are in danger, go to the Emergency Department now or call 112 (ambulance 108).</div>
            <div class="chat-line">Human review requested · escalated to the triage nurse on duty</div>
          </div>
        </div>
      </div></section>

      <section class="section" id="services"><div class="wrap">
        <div class="section-head"><span class="idx">04</span><h2>Built around the places where care happens.</h2></div>
        <div class="services">
          ${A.plate("corridor", "tall", "", html`<div class="lbl"><b>Outpatient departments</b><span>Ten specialities, one appointment book</span></div>`)}
          ${A.plate("lab", "", "", html`<div class="lbl"><b>Diagnostics &amp; lab</b><span>Orders to results with critical alerts</span></div>`)}
          ${A.plate("pharmacy", "", "", html`<div class="lbl"><b>Pharmacy</b><span>Verification before dispensing</span></div>`)}
          ${A.plate("ward", "", "", html`<div class="lbl"><b>Wards &amp; ICU</b><span>Live bed board and transfers</span></div>`)}
          ${A.plate("team", "", "", html`<div class="lbl"><b>Care teams</b><span>Roles that see what they need</span></div>`)}
        </div>
      </div></section>

      <section class="section" id="safety"><div class="wrap">
        <div class="section-head"><span class="idx">05</span><h2>Trust is designed in, not bolted on.</h2></div>
        <div class="trust">
          <div>${icon("shield", "lg")}<h4>People decide</h4><p>Assistants never diagnose or prescribe. Clinical outputs wait for a named clinician.</p></div>
          <div>${icon("users", "lg")}<h4>Least access</h4><p>Ten roles, each limited to the patients and records its work requires.</p></div>
          <div>${icon("note", "lg")}<h4>Complete audit</h4><p>Every read of a record, every approval and every override is logged.</p></div>
          <div>${icon("leaf", "lg")}<h4>Private by default</h4><p>Names, contacts and clinical text are removed from logs and telemetry.</p></div>
        </div>
        <div class="cta-band" style="margin-top:var(--s7)">
          <div><p class="overline">Ready when your teams are</p><h2 style="margin-top:8px">Bring calm to the busiest hour.</h2></div>
          <div class="row"><a class="btn lg" href="#/login">Sign in ${icon("arrow")}</a><a class="btn lg secondary" href="#/brand">Explore the design system</a></div>
        </div>
      </div></section>
    </main>${footer()}`);
    const nav = A.$(".pubnav");
    const onScroll = () => nav && nav.classList.toggle("scrolled", window.scrollY > 8);
    window.addEventListener("scroll", onScroll, { passive: true });
    const s = A.params.query.get("s");
    if (s) setTimeout(() => document.getElementById(s)?.scrollIntoView({ behavior: "smooth" }), 50);
  });

  /* ------------------------------------------------------------ sign in */
  const DEMO = [["patient.asha", "Patient"], ["reception.meera", "Receptionist"], ["dr.kapoor", "Doctor"], ["nurse.joseph", "Nurse"],
    ["lab.tech", "Lab technician"], ["pharma.sita", "Pharmacist"], ["billing.anil", "Billing officer"], ["admin.rao", "Administrator"], ["sre.oncall", "Site reliability"]];

  A.route("/login", () => {
    if (A.session) return A.go("#/app");
    document.title = "Sign in — Crestview CityCare";
    A.render(root(), html`<main class="auth">
      <section class="auth-visual">
        ${A.plate("consult")}
        ${A.brandLink(true)}
        <blockquote>“The best handover is the one nobody has to chase.”<cite>Crestview CityCare care principle</cite></blockquote>
      </section>
      <section class="auth-form"><form novalidate>
        <div class="row" style="gap:14px;margin-bottom:22px">${A.saru("", "", "Saru")}<p class="overline" style="margin:0">Welcome back</p></div>
        <h1>Sign in to <em class="serif" style="color:var(--clay-700)">your workspace</em></h1>
        <p class="muted" style="margin:10px 0 26px">Patients and staff use the same door. We'll open the workspace for your role.</p>
        <div class="alert bad hidden" role="alert" id="login-err"></div>
        <div class="stack">
          ${A.field("username", "Username", { attrs: 'autocomplete="username" autocapitalize="none" spellcheck="false"' })}
          <div class="field"><label for="f-password">Password</label>
            <div class="input-wrap"><input class="input" id="f-password" name="password" type="password" autocomplete="current-password">
              <button type="button" class="btn ghost icon sm" id="peek" aria-label="Show password" aria-pressed="false">${icon("eye")}</button></div>
            <span class="err" role="alert"></span></div>
          <div class="row between"><label class="check"><input type="checkbox" name="remember"> Keep me signed in on this device</label>
            <button type="button" class="btn tertiary sm" id="forgot">Forgot password?</button></div>
          <button class="btn lg" style="width:100%" type="submit">Sign in</button>
          <details class="demo-users"><summary>Training accounts <span class="faint">${icon("chev")}</span></summary>
            <p class="faint" style="padding:0 14px 8px;font-size:.75rem">Synthetic users for this training build. Choosing one fills the username; the password is the seed password set by <code>SEED_USER_PASSWORD</code> (see README).</p>
            <div class="grid">${DEMO.map(([u, r]) => html`<button type="button" data-user="${u}">${u}<small>${r}</small></button>`)}</div></details>
        </div>
        <p class="faint" style="margin-top:22px;font-size:.75rem"><a href="#/">← Back to Crestview CityCare</a> · Synthetic data only. Never enter real patient information.</p>
      </form></section></main>`);
    const form = A.$("form", root());
    const err = A.$("#login-err");
    A.$("#peek").addEventListener("click", (e) => {
      const b = e.currentTarget, inp = form.elements.password, show = inp.type === "password";
      inp.type = show ? "text" : "password"; b.setAttribute("aria-pressed", show); b.setAttribute("aria-label", show ? "Hide password" : "Show password");
      b.innerHTML = String(icon(show ? "eyeoff" : "eye"));
    });
    A.$("#forgot").addEventListener("click", () => A.modal({ title: "Reset your password",
      body: html`<div class="stack"><p class="muted">Password resets are handled by the hospital IT service desk, who verify your identity in person or by phone.</p>
        <div class="alert info">${icon("shield")}<span>This deployment has no self-service reset endpoint, so no reset email can be sent from here.</span></div></div>`,
      actions: [{ label: "Understood", kind: "" }] }));
    A.on(form, "[data-user]", "click", (e, b) => { form.elements.username.value = b.dataset.user; form.elements.password.focus(); });
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); err.classList.add("hidden");
      const data = A.validate(form, { username: [A.req("Username")], password: [A.req("Password")] });
      if (!data) return;
      const btn = A.$("button[type=submit]", form);
      btn.classList.add("is-loading");
      try {
        const t = await A.post("/v1/auth/login", { username: data.username.trim(), password: data.password });
        A.session = { token: t.access_token };
        const me = await A.get("/v1/auth/me");
        A.saveSession({ token: t.access_token, me }, !!data.remember);
        A.toast(`Signed in as ${me.username}`, "ok", A.fmt.title(me.role));
        A.go("#/app");
      } catch (ex) {
        A.session = null;
        err.textContent = ex.status === 401 ? "That username and password don't match. Check them and try again." : ex.message;
        if (ex.code === "AUTH_LOCKED" || /locked/i.test(ex.message)) err.textContent = "This account is temporarily locked after several failed attempts. Try again later or contact the IT desk.";
        err.classList.remove("hidden");
        btn.classList.remove("is-loading");
      }
    });
    form.elements.username.focus();
  });

  /* ------------------------------------------------------------ brand */
  A.route("/brand", () => {
    document.title = "Brand & design system — Crestview CityCare";
    const sw = [["Dusty Olive", "#6A7E59", "Core brand, data"], ["Olive deep", "#5A6B4B", "Primary actions"], ["Cocoa", "#372A23", "Masthead, dark bands"], ["Sage", "#BBC9AE", "Secondary, calm surfaces"], ["Sage deep", "#A3B593", "Data, illustration"],
      ["Sage shadow", "#8A9E79", "Illustration accents"], ["Off-white", "#F7F7F0", "Page background"], ["Surface", "#FCFCF7", "Panels, inputs"],
      ["Beige", "#D4C4B0", "Warm surfaces, highlights"], ["Tan", "#A07E62", "Attention, the human touch"], ["Beige on cocoa", "#D4C4B0", "Labels on dark, focus ring"], ["Ink", "#2E2520", "Body text"],
      ["Success", "#3B7A57", "Confirmed states"], ["Warning", "#9A6A12", "Needs attention"], ["Error", "#B0412F", "Failures, critical"], ["Info", "#4F6E78", "Neutral information"]];
    A.render(root(), html`${pubNav()}<main class="wrap" style="padding:48px 0 96px" id="main">
      <div class="page-head"><div><p class="overline">Brand book</p><h1>The Crestview <em>identity</em></h1><p class="sub">Crestview CityCare Multi-Specialty Hospital. Calm, exact and warm, like a good charge nurse.</p></div></div>
      <div class="ledger">
        <section class="split even"><div><div class="sec-title"><span class="n">01</span><h2>Mark &amp; wordmark</h2></div>
          <p class="muted">Two arcs, the patient and the care team, form a protective vessel around a person. A pulse line runs through it: care that is coordinated and alive. Never place it on a red cross or inside a shield badge.</p></div>
          <div class="row" style="gap:28px"><img src="/ui/assets/brand/logo-lockup.svg" alt="Crestview CityCare logo lockup" width="400" height="64"><img src="/ui/assets/brand/favicon.svg" alt="Crestview CityCare app icon" width="72" height="72"></div></section>
        <section class="split even"><div><div class="sec-title"><span class="n">02</span><h2>Saru, the companion</h2></div>
          <p class="muted">A geometric sarus crane, India's tallest flying bird, known for standing watch over its partner. Saru stands on one leg: balanced, patient, attentive. Use Saru for the assistant, onboarding, empty and loading states, and never in clinical tables or alerts about a specific patient.</p></div>
          <div class="row" style="gap:28px;align-items:flex-end">${["", "think", "alert"].map((p) => html`<div style="text-align:center;width:96px">${A.saru(p + (p === "" ? " bob" : ""))}<small class="faint">${p || "calm"}</small></div>`)}</div></section>
        <section><div class="sec-title"><span class="n">03</span><h2>Colour</h2></div>
          <div class="swatches">${sw.map(([n, c, u]) => html`<div class="swatch"><i style="background:${c}"></i><div><b>${n}</b><span class="faint">${c}</span><br><span class="muted">${u}</span></div></div>`)}</div></section>
        <section class="split even"><div><div class="sec-title"><span class="n">04</span><h2>Typography</h2></div><p class="muted">Lora for editorial display and numerals; Instrument Sans for interface text. Two families, no more.</p></div>
          <div class="stack"><p class="display" style="font-size:2.6rem">Held <em>together.</em></p><p style="font-size:1.0625rem"><b>Instrument Sans.</b> Clear at small sizes, with tabular figures for tables and times.</p><p class="overline">Overline · 12 / 0.16em</p></div></section>
        <section><div class="sec-title"><span class="n">05</span><h2>Components</h2></div>
          <div class="stack"><div class="row"><button class="btn">Primary</button><button class="btn secondary">Secondary</button><button class="btn tertiary">Tertiary</button><button class="btn accent">Accent</button><button class="btn danger">Destructive</button><button class="btn ghost">Ghost</button><button class="btn icon secondary" aria-label="Search" data-tip="Icon button">${icon("search")}</button><button class="btn" disabled>Disabled</button><button class="btn is-loading">Loading</button></div>
          <div class="row">${["booked", "checked_in", "completed", "cancelled", "no_show", "pending", "critical"].map((s) => A.badge(s))}</div>
          <div class="row">${["calendar", "clock", "user", "users", "pulse", "bed", "flask", "pill", "receipt", "shield", "chat", "bell", "door", "ticket", "activity", "note", "leaf", "feather"].map((i) => html`<span data-tip="${i}" style="color:var(--petrol-700)">${icon(i, "lg")}</span>`)}</div>
          <div class="split even">${A.chart.bars([{ label: "Mon", value: 4 }, { label: "Tue", value: 7 }, { label: "Wed", value: 5 }, { label: "Thu", value: 9 }, { label: "Fri", value: 6 }], { height: 180 })}
            <p class="faint" style="font-size:.8125rem">Example chart with illustrative values for the style guide only. Product dashboards plot live platform data.</p></div></div></section>
        <section><div class="sec-title"><span class="n">06</span><h2>Imagery</h2></div><p class="muted" style="max-width:70ch">Natural light, warm neutrals, real architecture, people at ease. Until licensed photographs are added to <code>assets/photos/</code>, Crestview CityCare uses architectural plates drawn in the brand palette. They are never shown as photographs of a real hospital.</p>
          <div class="services" style="margin-top:20px;grid-auto-rows:160px">${["reception", "consult", "lab", "ward", "pharmacy"].map((s) => A.plate(s, "", s))}</div></section>
      </div></main>${footer()}`);
  });

  A.route("*", () => {
    A.render(root(), html`${pubNav()}<main class="wrap" style="padding:96px 0">${A.empty("This page wandered off", "The address doesn't match any page in Crestview CityCare.", html`<a class="btn" href="#/">Go home</a>`, false, "think")}</main>`);
  });
})(window.A);
