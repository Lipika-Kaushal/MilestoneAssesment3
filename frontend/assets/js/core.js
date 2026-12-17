/* Crestview CityCare core: escaping templates, API client, session, router, UI primitives, charts.
   No framework and no build step: the gateway serves these files as they are. */
(function () {
  "use strict";
  const A = (window.A = {});

  /* ------------------------------------------------------------ templates */
  class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
  A.raw = (s) => new Raw(s);
  A.esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const conv = (v) => (v == null || v === false ? "" : v instanceof Raw ? v.s : Array.isArray(v) ? v.map(conv).join("") : A.esc(v));
  A.html = (strings, ...vals) => new Raw(strings.reduce((out, s, i) => out + s + (i < vals.length ? conv(vals[i]) : ""), ""));
  A.$ = (sel, root = document) => root.querySelector(sel);
  A.$$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  A.on = (root, sel, evt, fn) => A.$$(sel, root).forEach((el) => el.addEventListener(evt, (e) => fn(e, el)));
  A.render = (el, tpl) => { el.innerHTML = String(tpl); A.hydratePlates && A.hydratePlates(el); return el; };

  /* ------------------------------------------------------------ icons (24px line set) */
  const ICONS = {
    home: "M4 11.5 12 5l8 6.5M6.5 10v9h11v-9", calendar: "M5 6.5h14v13H5zM5 10.5h14M9 4v4M15 4v4",
    clock: "M12 7v5l3 2M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16Z", user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM5 20c1.2-3.6 4-5 7-5s5.8 1.4 7 5",
    users: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM3 19.5c.9-3 3.2-4.5 6-4.5s5.1 1.5 6 4.5M16 4.5a3.3 3.3 0 0 1 0 6.4M17.5 14.5c1.7.5 3 1.9 3.5 4",
    search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM20 20l-4.6-4.6", bell: "M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15ZM10 20.5h4",
    pulse: "M3 12h4l2.5-5 4 10 2.5-5H21", bed: "M3 18V7M3 14h18v4M21 14v-2.5A2.5 2.5 0 0 0 18.5 9H11v5M7 12a1.8 1.8 0 1 0 0-3.6A1.8 1.8 0 0 0 7 12Z",
    flask: "M9.5 3.5h5M10 3.5v6L5 18.5A1.5 1.5 0 0 0 6.3 20.5h11.4a1.5 1.5 0 0 0 1.3-2L14 9.5v-6M7.5 15h9",
    pill: "M8.5 19.5a4.9 4.9 0 0 1-3.5-8.4l6-6a4.9 4.9 0 0 1 7 7l-6 6a4.9 4.9 0 0 1-3.5 1.4ZM8 8l8 8",
    receipt: "M6 3.5h12v17l-2.5-1.5-2 1.5-1.5-1.5-1.5 1.5-2-1.5L6 20.5ZM9 8h6M9 11.5h6M9 15h3.5",
    shield: "M12 3.5 19 6v5.5c0 4.3-3 7.6-7 9-4-1.4-7-4.7-7-9V6ZM9 12l2 2 4-4.5", chat: "M5 5.5h14v10H10l-4.5 3.5v-3.5H5Z",
    check: "m5 12.5 4.5 4.5L19 7.5", x: "M6.5 6.5l11 11M17.5 6.5l-11 11", arrow: "M5 12h14M13 6l6 6-6 6", back: "M19 12H5M11 6l-6 6 6 6",
    chev: "m9 6 6 6-6 6", plus: "M12 5v14M5 12h14", logout: "M14 4.5h4.5v15H14M10 8l-4 4 4 4M6 12h10",
    eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12ZM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
    eyeoff: "M4 4l16 16M10 6.2A9.6 9.6 0 0 1 12 6c6 0 9.5 6 9.5 6a16 16 0 0 1-3 3.6M6.4 7.6A15.6 15.6 0 0 0 2.5 12S6 18 12 18c1.4 0 2.7-.3 3.8-.8M9.9 10a3 3 0 0 0 4.1 4.1",
    filter: "M4 6h16M7 12h10M10 18h4", door: "M6 20V4.5h9V20M4 20h16M12 12.5h.01M15 4.5l3 1.5V20", ticket: "M4 8a2 2 0 0 0 0 4v0a2 2 0 0 1 0 4v2h16v-2a2 2 0 0 1 0-4 2 2 0 0 1 0-4V6H4ZM14 6v12",
    alert: "M12 4 21 19.5H3ZM12 10v4.5M12 17v.01", grid: "M4.5 4.5h6v6h-6zM13.5 4.5h6v6h-6zM4.5 13.5h6v6h-6zM13.5 13.5h6v6h-6z",
    activity: "M4 19V9M9.5 19V5M15 19v-7M20.5 19v-4", refresh: "M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5V9H15", leaf: "M5 19c0-8 5-13 14-14-1 9-6 14-14 14ZM5 19l7-7",
    note: "M6 3.5h9l4 4v13H6ZM14.5 3.5V8H19M9 12h7M9 15.5h5", stack: "M12 4 20.5 8.5 12 13 3.5 8.5ZM3.5 12.5 12 17l8.5-4.5M3.5 16.5 12 21l8.5-4.5",
    feather: "M19 5c-6 0-11 4-12 12l-2 2.5M7 17h6c3-1 5-4 6-8M10 13h6",
  };
  A.icon = (name, cls = "") => A.raw(`<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name] || ICONS.chev}"/></svg>`);

  /* ------------------------------------------------------------ formatting */
  const D = (v) => (v instanceof Date ? v : new Date(v));
  A.fmt = {
    date: (v) => (v ? D(v).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—"),
    day: (v) => (v ? D(v).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" }) : "—"),
    short: (v) => (v ? D(v).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "—"),
    time: (v) => (v ? D(v).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: true }) : "—"),
    dt: (v) => (v ? `${A.fmt.short(v)}, ${A.fmt.time(v)}` : "—"),
    money: (v) => (v == null ? "—" : "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })),
    pct: (v) => (v == null ? "—" : Math.round(v * 100) + "%"),
    title: (s) => String(s || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
    ago: (v) => { if (!v) return "—"; const m = Math.round((Date.now() - D(v)) / 60000); return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : A.fmt.short(v); },
    iso: (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`,
    relTo: (v) => { const m = Math.round((D(v) - Date.now()) / 60000); if (m < 0) return "started"; if (m < 60) return `in ${m} min`; if (m < 1440) return `in ${Math.round(m / 60)} h`; return `in ${Math.round(m / 1440)} days`; },
  };
  A.utc = (v) => (v && !/[zZ]|[+-]\d\d:\d\d$/.test(v) ? v + "Z" : v);
  A.initials = (s) => String(s || "?").split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

  /* status → badge tone */
  const TONES = { booked: "petrol", checked_in: "warn", in_consultation: "info", completed: "ok", cancelled: "", no_show: "bad",
    sent: "ok", delivered: "ok", scheduled: "info", failed: "bad", pending: "warn", approved: "ok", rejected: "bad", expired: "",
    free: "ok", occupied: "petrol", cleaning: "warn", maintenance: "", blocked: "", admitted: "petrol", discharged: "ok",
    open: "warn", acknowledged: "ok", ordered: "info", collected: "warn", resulted: "ok", released: "ok", dispensed: "ok",
    verified: "ok", paid: "ok", unpaid: "warn", partially_paid: "warn", submitted: "info", critical: "bad", urgent: "bad", emergency: "bad", standard: "petrol", routine: "ok" };
  A.badge = (status, label) => A.html`<span class="badge ${TONES[status] ?? ""} ${status === "checked_in" || status === "open" ? "pulse" : ""}">${label || A.fmt.title(status)}</span>`;

  /* ------------------------------------------------------------ session */
  const KEY = "anvaya.session";
  A.session = null;
  const decodeExp = (tok) => { try { return JSON.parse(atob(tok.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).exp * 1000; } catch (e) { return 0; } };
  A.loadSession = () => {
    const raw = sessionStorage.getItem(KEY) || localStorage.getItem(KEY);
    if (!raw) return null;
    try { const s = JSON.parse(raw); if (decodeExp(s.token) > Date.now()) return (A.session = s); } catch (e) { /* ignore */ }
    A.clearSession(); return null;
  };
  A.saveSession = (s, remember) => { A.session = s; (remember ? localStorage : sessionStorage).setItem(KEY, JSON.stringify(s)); };
  A.clearSession = () => { A.session = null; sessionStorage.removeItem(KEY); localStorage.removeItem(KEY); };

  /* ------------------------------------------------------------ api */
  class ApiError extends Error { constructor(status, body) { const e = (body && body.error) || {}; super(e.message || `Request failed (${status})`); this.status = status; this.code = e.code || "HTTP_" + status; this.correlation = e.correlation_id; } }
  A.ApiError = ApiError;
  A.api = async (method, path, body) => {
    const headers = { accept: "application/json" };
    if (body !== undefined) headers["content-type"] = "application/json";
    if (A.session) headers.authorization = "Bearer " + A.session.token;
    let r;
    try { r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }); }
    catch (e) { throw new ApiError(0, { error: { code: "NETWORK", message: "The hospital network could not be reached. Check that the platform is running." } }); }
    const text = await r.text();
    let data = null; try { data = text ? JSON.parse(text) : null; } catch (e) { data = text; }
    if (r.status === 401 && A.session && path !== "/v1/auth/login") { A.clearSession(); A.toast("Your session has ended. Please sign in again.", "bad"); location.hash = "#/login"; }
    if (!r.ok) throw new ApiError(r.status, data);
    return data;
  };
  A.get = (p, q) => A.api("GET", q ? `${p}?${new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined && v !== null && v !== ""))}` : p);
  A.post = (p, b = {}) => A.api("POST", p, b);
  A.put = (p, b = {}) => A.api("PUT", p, b);
  /* Fetch several endpoints; a forbidden or failed one resolves to {error} instead of failing all. */
  A.settle = async (map) => {
    const keys = Object.keys(map);
    const res = await Promise.allSettled(keys.map((k) => map[k]()));
    return Object.fromEntries(keys.map((k, i) => [k, res[i].status === "fulfilled" ? res[i].value : { __error: res[i].reason }]));
  };
  A.failed = (v) => v && v.__error;

  /* ------------------------------------------------------------ toasts */
  A.toast = (msg, tone = "", detail = "") => {
    let box = A.$(".toasts");
    if (!box) { box = document.createElement("div"); box.className = "toasts"; box.setAttribute("role", "status"); box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    const el = document.createElement("div");
    el.className = `toast ${tone}`;
    el.innerHTML = String(A.html`${A.icon(tone === "bad" ? "alert" : tone === "ok" ? "check" : "bell")}<div>${msg}${detail ? A.html`<small>${detail}</small>` : ""}</div>`);
    box.appendChild(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 300); }, tone === "bad" ? 6000 : 3800);
  };
  A.errToast = (e) => A.toast(e.message || "Something went wrong", "bad", e.correlation ? `Reference ${e.correlation}` : e.code || "");

  /* Button busy state: spinner → tick on success, toast on failure. */
  A.busy = async (btn, fn, okMsg) => {
    if (btn) { btn.classList.add("is-loading"); btn.disabled = true; }
    try {
      const out = await fn();
      if (btn) { btn.classList.remove("is-loading"); btn.classList.add("is-done"); setTimeout(() => { btn.classList.remove("is-done"); btn.disabled = false; }, 900); }
      if (okMsg) A.toast(typeof okMsg === "function" ? okMsg(out) : okMsg, "ok");
      return out;
    } catch (e) {
      if (btn) { btn.classList.remove("is-loading"); btn.disabled = false; }
      A.errToast(e); throw e;
    }
  };

  /* ------------------------------------------------------------ modal */
  A.modal = ({ title, body, actions = [], wide = false, onOpen }) => new Promise((resolve) => {
    const scrim = document.createElement("div");
    scrim.className = "scrim";
    const id = "m" + Math.random().toString(36).slice(2, 7);
    scrim.innerHTML = String(A.html`<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true" aria-labelledby="${id}">
      <header><h2 id="${id}">${title}</h2><button class="btn ghost icon sm" data-close aria-label="Close">${A.icon("x")}</button></header>
      <div class="body">${body}</div>
      <footer>${actions.map((a, i) => A.html`<button class="btn ${a.kind || ""}" data-i="${i}">${a.label}</button>`)}</footer></div>`);
    const prev = document.activeElement;
    const close = (v) => { scrim.remove(); document.removeEventListener("keydown", key); prev && prev.focus && prev.focus(); resolve(v); };
    const key = (e) => {
      if (e.key === "Escape") close(null);
      if (e.key === "Tab") { const f = A.$$("button, input, select, textarea, a[href]", scrim).filter((x) => !x.disabled); if (!f.length) return;
        if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); } }
    };
    document.addEventListener("keydown", key);
    scrim.addEventListener("click", (e) => { if (e.target === scrim || e.target.closest("[data-close]")) close(null); });
    A.$$("footer button", scrim).forEach((b) => b.addEventListener("click", async () => {
      const a = actions[+b.dataset.i];
      if (!a.run) return close(a.value ?? true);
      try { const v = await A.busy(b, () => a.run(scrim)); if (v !== false) close(v ?? true); } catch (e) { /* toast shown */ }
    }));
    document.body.appendChild(scrim);
    onOpen && onOpen(scrim);
    (A.$("input, select, textarea", scrim) || A.$("footer .btn:last-child", scrim))?.focus();
  });
  A.confirm = (title, text, { label = "Confirm", kind = "", cancel = "Keep it" } = {}) =>
    A.modal({ title, body: A.html`<p class="muted">${text}</p>`, actions: [{ label: cancel, kind: "secondary", value: false }, { label, kind, value: true }] }).then((v) => v === true);

  /* ------------------------------------------------------------ forms */
  A.formData = (form) => Object.fromEntries(new FormData(form).entries());
  /* rules: {name: [fn(value, all) -> message|null]} */
  A.validate = (form, rules) => {
    const data = A.formData(form); let ok = true;
    Object.entries(rules).forEach(([name, checks]) => {
      const input = form.elements[name]; if (!input) return;
      const field = input.closest(".field"); const msg = checks.map((c) => c(data[name] ?? "", data)).find(Boolean);
      if (field) { field.classList.toggle("invalid", !!msg); const err = A.$(".err", field); if (err) err.textContent = msg || ""; }
      input.setAttribute("aria-invalid", msg ? "true" : "false");
      if (msg && ok) { input.focus(); ok = false; }
    });
    return ok ? data : null;
  };
  A.req = (label) => (v) => (String(v).trim() ? null : `${label} is required`);
  A.field = (name, label, { type = "text", value = "", hint = "", options = null, attrs = "", full = false, required = false } = {}) => A.html`
    <div class="field ${full ? "full" : ""}"><label for="f-${name}">${label}${required ? A.html` <span class="faint">*</span>` : ""}</label>
      ${options ? A.html`<select class="input" id="f-${name}" name="${name}" ${A.raw(attrs)}>${options.map((o) => A.html`<option value="${o.value ?? o}" ${String(o.value ?? o) === String(value) ? A.raw("selected") : ""}>${o.label ?? o}</option>`)}</select>`
        : type === "textarea" ? A.html`<textarea class="input" id="f-${name}" name="${name}" ${A.raw(attrs)}>${value}</textarea>`
        : A.html`<input class="input" id="f-${name}" name="${name}" type="${type}" value="${value}" ${A.raw(attrs)}>`}
      ${hint ? A.html`<span class="hint">${hint}</span>` : ""}<span class="err" role="alert"></span></div>`;

  /* ------------------------------------------------------------ states */
  A.skeleton = (rows = 4) => A.html`<div class="skel-stack" aria-busy="true" aria-label="Loading">${Array.from({ length: rows }, (_, i) => A.html`<div class="skel ${i === 0 ? "h" : ""}" style="width:${100 - (i % 3) * 14}%"></div>`)}</div>`;
  A.empty = (title, text = "", action = "", compact = false, pose = "") => A.html`<div class="empty ${compact ? "compact" : ""}">${A.saru(pose)}<h3>${title}</h3>${text ? A.html`<p>${text}</p>` : ""}${action}</div>`;
  A.errorState = (e, what = "this section") => A.html`<div class="error-state">${A.icon("alert")}<div><b>Couldn't load ${what}.</b> ${e.status === 403 ? "Your role does not have access." : e.message}${e.correlation ? A.html` <span class="faint">(ref ${e.correlation})</span>` : ""}</div></div>`;

  /* Sortable, filterable, paginated table. cols: [{key,label,sort?,render?,cls?}] */
  A.table = (el, { cols, rows, pageSize = 10, empty, search = null, rowKey = null, flash = null }) => {
    const st = { sort: null, dir: 1, page: 1, q: "" };
    const draw = () => {
      let list = rows.slice();
      if (st.q && search) list = list.filter((r) => search(r).toLowerCase().includes(st.q));
      if (st.sort) { const c = cols.find((x) => x.key === st.sort); const v = c.sortVal || ((r) => r[c.key]); list.sort((a, b) => (v(a) > v(b) ? 1 : v(a) < v(b) ? -1 : 0) * st.dir); }
      const pages = Math.max(1, Math.ceil(list.length / pageSize)); st.page = Math.min(st.page, pages);
      const slice = list.slice((st.page - 1) * pageSize, st.page * pageSize);
      A.render(el, A.html`
        ${search ? A.html`<div class="toolbar"><label class="search grow">${A.icon("search")}<span class="sr">Search</span><input class="input" type="search" placeholder="Search…" value="${st.q}"></label></div>` : ""}
        ${list.length ? A.html`<div class="table-wrap"><table class="data"><thead><tr>${cols.map((c) => A.html`<th scope="col" class="${c.cls || ""}" ${c.sort ? A.raw(`aria-sort="${st.sort === c.key ? (st.dir > 0 ? "ascending" : "descending") : "none"}"`) : ""}>${c.sort ? A.html`<button data-sort="${c.key}">${c.label}</button>` : c.label}</th>`)}</tr></thead>
          <tbody>${slice.map((r) => A.html`<tr class="${flash && rowKey && flash === rowKey(r) ? "flash" : ""}">${cols.map((c) => A.html`<td class="${c.cls || ""}">${c.render ? c.render(r) : r[c.key] ?? "—"}</td>`)}</tr>`)}</tbody></table></div>
          ${pages > 1 ? A.html`<div class="pager"><span>${(st.page - 1) * pageSize + 1}–${Math.min(st.page * pageSize, list.length)} of ${list.length}</span><span class="row"><button class="btn secondary sm" data-pg="-1" ${st.page === 1 ? A.raw("disabled") : ""}>Previous</button><button class="btn secondary sm" data-pg="1" ${st.page === pages ? A.raw("disabled") : ""}>Next</button></span></div>` : ""}`
          : empty || A.empty("Nothing here yet", st.q ? "No rows match your search." : "", "", true)}`);
      A.on(el, "[data-sort]", "click", (e, b) => { st.dir = st.sort === b.dataset.sort ? -st.dir : 1; st.sort = b.dataset.sort; draw(); });
      A.on(el, "[data-pg]", "click", (e, b) => { st.page += +b.dataset.pg; draw(); });
      const s = A.$("input[type=search]", el);
      if (s) s.addEventListener("input", () => { st.q = s.value.trim().toLowerCase(); st.page = 1; const pos = s.selectionStart; draw(); const n = A.$("input[type=search]", el); n.focus(); n.setSelectionRange(pos, pos); });
    };
    draw();
    return { redraw: (r) => { if (r) rows = r; draw(); } };
  };

  /* ------------------------------------------------------------ charts (SVG, hover tooltips) */
  A.chart = {
    bars(data, { height = 220, alt = false, unit = "", width = 600 } = {}) {
      if (!data.length) return A.empty("No data yet", "The chart fills in as the platform records activity.", "", true);
      const W = width, H = height, pl = 34, pb = 28, pt = 10, max = Math.max(1, ...data.map((d) => d.value));
      const step = Math.ceil(max / 4) || 1, top = step * 4, bw = Math.min(46, ((W - pl) / data.length) * 0.62);
      const x = (i) => pl + ((W - pl) / data.length) * (i + 0.5), y = (v) => pt + (H - pb - pt) * (1 - v / top);
      return A.raw(`<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Bar chart">
        <g class="grid">${[0, 1, 2, 3, 4].map((k) => `<line x1="${pl}" x2="${W}" y1="${y(step * k)}" y2="${y(step * k)}"/>`).join("")}</g>
        <g class="axis">${[0, 2, 4].map((k) => `<text x="${pl - 8}" y="${y(step * k) + 4}" text-anchor="end">${step * k}</text>`).join("")}
        ${data.map((d, i) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${A.esc(d.label)}</text>`).join("")}</g>
        ${data.map((d, i) => `<rect class="bar ${alt ? "alt" : ""}" rx="4" x="${x(i) - bw / 2}" y="${y(d.value)}" width="${bw}" height="${Math.max(0, H - pb - y(d.value))}" data-tip-x="${x(i) / W}" data-tip-y="${y(d.value) / H}" data-tip-html="${A.esc(`<b>${d.value}${unit}</b> · ${d.detail || d.label}`)}"/>`).join("")}
      </svg><div class="tip"></div></div>`);
    },
    line(data, { height = 200, unit = "", width = 600 } = {}) {
      if (!data.length) return A.empty("No data yet", "", "", true);
      const W = width, H = height, pl = 34, pb = 28, pt = 12, max = Math.max(1, ...data.map((d) => d.value));
      const step = Math.ceil(max / 4) || 1, top = step * 4;
      const x = (i) => pl + 8 + ((W - pl - 16) / Math.max(1, data.length - 1)) * i, y = (v) => pt + (H - pb - pt) * (1 - v / top);
      const pts = data.map((d, i) => `${x(i)},${y(d.value)}`).join(" ");
      const every = Math.ceil(data.length / 8);
      return A.raw(`<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Trend chart">
        <defs><linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#A3B593" stop-opacity=".35"/><stop offset="1" stop-color="#A3B593" stop-opacity="0"/></linearGradient></defs>
        <g class="grid">${[0, 1, 2, 3, 4].map((k) => `<line x1="${pl}" x2="${W}" y1="${y(step * k)}" y2="${y(step * k)}"/>`).join("")}</g>
        <g class="axis">${[0, 2, 4].map((k) => `<text x="${pl - 8}" y="${y(step * k) + 4}" text-anchor="end">${step * k}</text>`).join("")}
        ${data.map((d, i) => (i % every ? "" : `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${A.esc(d.label)}</text>`)).join("")}</g>
        <polygon class="area" points="${x(0)},${H - pb} ${pts} ${x(data.length - 1)},${H - pb}"/>
        <polyline class="line" points="${pts}"/>
        ${data.map((d, i) => `<circle class="dot" r="4.5" cx="${x(i)}" cy="${y(d.value)}" data-tip-x="${x(i) / W}" data-tip-y="${y(d.value) / H}" data-tip-html="${A.esc(`<b>${d.value}${unit}</b> · ${d.detail || d.label}`)}"/>`).join("")}
      </svg><div class="tip"></div></div>`);
    },
    hbars(data, { unit = "", max } = {}) {
      if (!data.length) return A.empty("No data yet", "", "", true);
      const m = max || Math.max(1, ...data.map((d) => d.value));
      return A.html`<div>${data.map((d) => A.html`<div class="hbar" data-tip="${d.detail || `${d.value}${unit}`}"><span>${d.label}</span><span class="track"><i style="width:${Math.round((d.value / m) * 100)}%"></i></span><b class="num">${d.value}${unit}</b></div>`)}</div>`;
    },
    ring(ratio, label, sub = "") {
      const r = 48, c = 2 * Math.PI * r, v = Math.max(0, Math.min(1, ratio || 0));
      return A.html`<div class="ring"><svg viewBox="0 0 120 120" role="img" aria-label="${label}: ${Math.round(v * 100)}%"><circle class="track" cx="60" cy="60" r="${r}"/>${v > 0 ? A.raw(`<circle class="val" cx="60" cy="60" r="${r}" stroke-dasharray="${v * c} ${c}" transform="rotate(-90 60 60)" style="${v > 0.85 ? "stroke:#A07E62" : ""}"/>`) : ""}<text x="60" y="66" text-anchor="middle" font-family="Lora, serif" font-size="24" fill="#5A6B4B">${Math.round(v * 100)}%</text></svg><div><b>${label}</b><div class="muted" style="font-size:.8125rem">${sub}</div></div></div>`;
    },
  };
  document.addEventListener("mouseover", (e) => {
    const t = e.target.closest && e.target.closest("[data-tip-html]"); if (!t) return;
    const ch = t.closest(".chart"), tip = ch && A.$(".tip", ch); if (!tip) return;
    tip.innerHTML = t.dataset.tipHtml; tip.style.left = `${t.dataset.tipX * 100}%`; tip.style.top = `${t.dataset.tipY * 100}%`; tip.classList.add("on");
    t.addEventListener("mouseleave", () => tip.classList.remove("on"), { once: true });
  });

  /* ------------------------------------------------------------ router */
  A.routes = {};
  A.route = (path, fn) => { A.routes[path] = fn; };
  A.timers = [];
  A.every = (ms, fn) => { const t = setInterval(() => { if (document.visibilityState === "visible") fn(); }, ms); A.timers.push(t); return t; };
  A.go = (h) => { if (location.hash === h) A.dispatch(); else location.hash = h; };
  A.dispatch = async () => {
    if (location.hash && !location.hash.startsWith("#/")) {
      const target = document.getElementById(location.hash.slice(1));
      if (target) { target.setAttribute("tabindex", "-1"); target.focus(); }
      history.replaceState(null, "", A.lastRoute || "#/");
      return;
    }
    A.lastRoute = location.hash || "#/";
    A.timers.forEach(clearInterval); A.timers = [];
    const [path, query] = (location.hash.slice(1) || "/").split("?");
    const parts = path.split("/").filter(Boolean);
    const key = "/" + (parts[0] || "");
    const fn = A.routes[key] || A.routes["*"];
    A.params = { parts: parts.slice(1), query: new URLSearchParams(query || "") };
    window.scrollTo({ top: 0 });
    try { await fn(A.params); } catch (e) { console.error(e); A.toast("This page could not be displayed.", "bad", e.message); }
  };
  window.addEventListener("hashchange", A.dispatch);
})();
