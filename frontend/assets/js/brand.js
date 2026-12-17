/* Crestview CityCare brand assets as code: logo mark, Saru the mascot, and architectural
   plates used in place of photography. Plates switch to a real photograph when
   assets/photos/manifest.json lists one with the same name. */
(function (A) {
  "use strict";

  A.logoMark = (cls = "") => A.raw(`<svg class="${cls}" viewBox="0 0 64 64" aria-hidden="true">
    <path d="M28.5 8.5C17 10.6 9.5 18.8 9.5 30c0 12.8 9.6 21.4 22.5 26.5" fill="none" stroke="currentColor" stroke-width="5" stroke-linecap="round"/>
    <path d="M35.5 8.5C47 10.6 54.5 18.8 54.5 30c0 12.8-9.6 21.4-22.5 26.5" fill="none" stroke="#A3B593" stroke-width="5" stroke-linecap="round"/>
    <circle cx="32" cy="20.5" r="4.6" fill="#A07E62"/>
    <path d="M17.5 35H25l3.6-7.2 4.6 13.6 3.6-8.4H46.5" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
  </svg>`);

  A.brandLink = (light = false, href = "#/") => A.html`<a class="brand ${light ? "light" : ""}" href="${href}" aria-label="Crestview CityCare home">
    ${A.logoMark()}<span class="word">Crestview CityCare<small>MULTI-SPECIALTY HOSPITAL</small></span></a>`;

  /* Saru: a geometric sarus crane. Poses: calm (default), think, alert. */
  A.saru = (pose = "", cls = "", label = "Saru, the Crestview CityCare companion") => A.raw(`<svg class="saru ${pose.split(" ").filter(Boolean).map((w) => (w === "bob" ? w : "pose-" + w)).join(" ")} ${cls}" viewBox="0 0 120 160" role="img" aria-label="${A.esc(label)}">
    <ellipse cx="66" cy="150" rx="30" ry="4" fill="#2E2520" opacity=".08"/>
    <path d="M38 92C30 97 23 106 20 116c8-4 15-9 21-14Z" fill="#A3B593"/>
    <path d="M33 88c8-15 34-21 56-13 11 4 14 15 5 22-12 10-40 11-53 4-6-3-10-8-8-13Z" fill="#5A6B4B"/>
    <path d="M47 84c14-9 35-7 46 3-12 7-32 9-46-3Z" fill="#8A9E79"/>
    <path d="M55 87h6l3-5 4 9 3-4h8" fill="none" stroke="#D4C4B0" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="M64 104v42M56 146h16M74 103l9 14-10 6" fill="none" stroke="#2E2520" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
    <g class="head">
      <path d="M87 78c4-20-3-36-3-50" fill="none" stroke="#5A6B4B" stroke-width="6.5" stroke-linecap="round"/>
      <circle class="crown" cx="84" cy="22" r="8.5" fill="#A07E62"/>
      <path d="M76.5 25.5a8.5 8.5 0 0 0 14 1.5" fill="none" stroke="#F7F7F0" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M92 21.5l19 5-19 1.5Z" fill="#C98A68"/>
      <circle cx="87" cy="19.5" r="2.1" fill="#2E2520"/><circle cx="87.7" cy="18.8" r=".65" fill="#FCFCF7"/>
    </g>
  </svg>`);

  /* ---------------------------------------------------------------- plates */
  const P = { petrol: "#5A6B4B", deep: "#372A23", sage: "#A3B593", euc: "#8A9E79", ivory: "#F7F7F0", bone: "#EDE9DF",
              clay: "#A07E62", brass: "#D4C4B0", wood: "#B98A68", ink: "#2E2520" };
  const leaf = (x, y, r, rot, c) => `<ellipse cx="${x}" cy="${y}" rx="${r}" ry="${r * 0.38}" fill="${c}" transform="rotate(${rot} ${x} ${y})"/>`;
  const plant = (x, y, s = 1) => `<g transform="translate(${x} ${y}) scale(${s})">
      <path d="M0 0v-70" stroke="${P.euc}" stroke-width="2"/>
      ${leaf(-14, -60, 18, -35, P.euc)}${leaf(14, -48, 18, 35, P.sage)}${leaf(-12, -34, 16, -25, P.sage)}${leaf(12, -78, 15, 30, P.euc)}${leaf(-6, -86, 12, -60, P.sage)}
      <path d="M-16 0h32l-5 26h-22Z" fill="${P.clay}"/></g>`;
  const defs = (id) => `<defs>
      <linearGradient id="w${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F0EDE3"/><stop offset="1" stop-color="#E4DCCF"/></linearGradient>
      <linearGradient id="g${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#CFE0DA"/><stop offset="1" stop-color="#8FB0A6"/></linearGradient>
      <linearGradient id="l${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
      <linearGradient id="f${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#D9CDB7"/><stop offset="1" stop-color="#C9B999"/></linearGradient>
    </defs>`;
  let n = 0;
  const SCENES = {
    reception: (id) => `${defs(id)}<rect width="400" height="300" fill="url(#w${id})"/>
      <path d="M40 300V110a70 70 0 0 1 140 0v190Z" fill="url(#g${id})"/><path d="M110 40v260M40 170h140" stroke="${P.ivory}" stroke-width="4"/>
      <path d="M210 300V110a70 70 0 0 1 140 0v190Z" fill="url(#g${id})" opacity=".85"/><path d="M280 40v260M210 170h140" stroke="${P.ivory}" stroke-width="4"/>
      <polygon points="60,120 170,120 330,300 120,300" fill="url(#l${id})"/>
      <rect y="232" width="400" height="68" fill="url(#f${id})"/>
      <path d="M90 236c0-18 40-24 110-24s110 6 110 24v34H90Z" fill="${P.wood}"/><path d="M90 236h220" stroke="${P.brass}" stroke-width="3"/>
      <path d="M200 0v54M140 0v40M260 0v40" stroke="${P.ink}" stroke-width="1.2"/>
      <circle cx="200" cy="62" r="10" fill="${P.brass}"/><circle cx="140" cy="48" r="8" fill="${P.brass}"/><circle cx="260" cy="48" r="8" fill="${P.brass}"/>
      ${plant(52, 268, 1.1)}${plant(362, 270, 0.9)}`,
    consult: (id) => `${defs(id)}<rect width="400" height="300" fill="url(#w${id})"/>
      <rect x="40" y="40" width="190" height="170" rx="6" fill="url(#g${id})"/>
      ${Array.from({ length: 9 }, (_, i) => `<path d="M40 ${58 + i * 18}h190" stroke="${P.ivory}" stroke-width="2" opacity=".7"/>`).join("")}
      <polygon points="40,40 230,40 360,300 120,300" fill="url(#l${id})" opacity=".6"/>
      <rect y="236" width="400" height="64" fill="url(#f${id})"/>
      <rect x="250" y="176" width="130" height="10" rx="4" fill="${P.wood}"/><path d="M262 186v60M368 186v60" stroke="${P.wood}" stroke-width="5"/>
      <circle cx="300" cy="164" r="12" fill="${P.ivory}" stroke="${P.brass}" stroke-width="3"/>
      <path d="M86 214c0-26 50-26 50 0v34H86Z" fill="${P.sage}"/><rect x="80" y="236" width="62" height="14" rx="6" fill="${P.euc}"/>
      <path d="M176 214c0-26 50-26 50 0v34h-50Z" fill="${P.clay}" opacity=".9"/><rect x="170" y="236" width="62" height="14" rx="6" fill="#A86A52"/>
      ${plant(356, 176, 0.6)}`,
    corridor: (id) => `${defs(id)}<rect width="400" height="300" fill="${P.bone}"/>
      ${[0, 1, 2, 3, 4].map((i) => { const s = 1 - i * 0.17, w = 300 * s, h = 250 * s, x = 200 - w / 2, y = 300 - h - i * 6;
        return `<path d="M${x} ${y + h}V${y + w / 2}a${w / 2} ${w / 2} 0 0 1 ${w} 0V${y + h}" fill="none" stroke="${i % 2 ? P.sage : P.petrol}" stroke-width="${10 * s}"/>`; }).join("")}
      <polygon points="120,300 280,300 214,190 186,190" fill="url(#f${id})"/>
      <rect x="186" y="150" width="28" height="40" fill="${P.ivory}"/><polygon points="186,150 214,150 300,300 100,300" fill="url(#l${id})" opacity=".7"/>`,
    lab: (id) => `${defs(id)}<rect width="400" height="300" fill="url(#w${id})"/>
      <rect x="30" y="50" width="340" height="8" fill="${P.wood}"/><rect x="30" y="120" width="340" height="8" fill="${P.wood}"/>
      ${[50, 90, 130, 250, 290, 330].map((x, i) => `<rect x="${x - 7}" y="${84 + (i % 2) * 8}" width="14" height="${34 - (i % 2) * 8}" rx="6" fill="${i % 3 ? P.sage : P.clay}" opacity=".85"/>`).join("")}
      ${[60, 110, 160, 210, 260, 310].map((x, i) => `<rect x="${x}" y="${20 + (i % 3) * 4}" width="30" height="${30 - (i % 3) * 4}" rx="3" fill="${i % 2 ? P.euc : P.brass}" opacity=".8"/>`).join("")}
      <rect y="220" width="400" height="80" fill="url(#f${id})"/><rect x="40" y="196" width="320" height="26" rx="4" fill="${P.petrol}"/>
      <circle cx="120" cy="176" r="20" fill="none" stroke="${P.ink}" stroke-width="3"/><path d="M110 150h20M120 150v6" stroke="${P.ink}" stroke-width="3"/>
      <path d="M220 196v-40h50v40" fill="${P.ivory}" stroke="${P.ink}" stroke-width="2"/><rect x="230" y="166" width="30" height="14" fill="${P.sage}"/>`,
    ward: (id) => `${defs(id)}<rect width="400" height="300" fill="url(#w${id})"/>
      <rect x="230" y="40" width="140" height="150" rx="70" fill="url(#g${id})"/><path d="M300 40v150M230 118h140" stroke="${P.ivory}" stroke-width="4"/>
      <polygon points="230,60 370,60 260,300 60,300" fill="url(#l${id})" opacity=".55"/>
      <rect y="240" width="400" height="60" fill="url(#f${id})"/>
      <rect x="40" y="186" width="220" height="40" rx="10" fill="${P.ivory}" stroke="${P.line || "#CDBFAD"}"/>
      <rect x="40" y="200" width="220" height="26" rx="8" fill="${P.sage}"/><rect x="48" y="176" width="56" height="20" rx="10" fill="#fff"/>
      <path d="M40 150v100M260 186v64" stroke="${P.petrol}" stroke-width="6" stroke-linecap="round"/>
      <path d="M300 250v-120" stroke="${P.ink}" stroke-width="2"/><rect x="284" y="120" width="32" height="20" rx="4" fill="${P.petrol}"/>
      <path d="M288 130h6l3-5 4 9 3-4h6" stroke="${P.brass}" stroke-width="1.5" fill="none"/>
      ${plant(368, 262, 0.7)}`,
    pharmacy: (id) => `${defs(id)}<rect width="400" height="300" fill="url(#w${id})"/>
      ${[0, 1, 2, 3].map((r) => `<rect x="30" y="${40 + r * 50}" width="340" height="6" fill="${P.wood}"/>` +
        Array.from({ length: 11 }, (_, c) => `<rect x="${36 + c * 30}" y="${40 + r * 50 - 26 - ((c + r) % 3) * 4}" width="24" height="${26 + ((c + r) % 3) * 4}" rx="2" fill="${[P.sage, P.ivory, P.clay, P.euc, P.brass][(c * 3 + r) % 5]}" opacity=".9"/>`).join("")).join("")}
      <rect y="250" width="400" height="50" fill="url(#f${id})"/><rect x="0" y="232" width="400" height="22" fill="${P.petrol}"/>`,
    team: (id) => `${defs(id)}<rect width="400" height="300" fill="${P.petrol}"/>
      <circle cx="320" cy="60" r="120" fill="none" stroke="${P.brass}" stroke-opacity=".35"/><circle cx="320" cy="60" r="80" fill="none" stroke="${P.brass}" stroke-opacity=".25"/>
      ${[[110, 0.95, P.sage], [200, 1.1, P.ivory], [290, 0.95, P.clay]].map(([x, s, c]) =>
        `<g transform="translate(${x} 300) scale(${s})"><path d="M-52 0c0-52 22-80 52-80s52 28 52 80Z" fill="${c}" opacity=".9"/><circle cy="-112" r="30" fill="${c}"/></g>`).join("")}
      <path d="M40 250h80l12-24 16 46 12-30h200" stroke="${P.brass}" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round" opacity=".9"/>`,
  };

  let manifest = null;
  A.loadPhotos = async () => {
    if (manifest) return manifest;
    try {
      const r = await fetch("/ui/assets/photos/manifest.json", { cache: "no-cache" });
      manifest = r.ok ? await r.json() : {};
    } catch (e) { manifest = {}; }
    return manifest;
  };
  /* A plate: art-directed scene, upgraded to a photograph when one is available. */
  A.plate = (name, cls = "", caption = "", inner = "") => {
    const id = `p${++n}`;
    const scene = (SCENES[name] || SCENES.reception)(id);
    return A.raw(`<figure class="plate ${cls}" data-photo="${A.esc(name)}" style="margin:0">
      <svg viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${scene}</svg>
      ${inner}${caption ? `<figcaption>${A.esc(caption)}</figcaption>` : ""}</figure>`);
  };
  A.hydratePlates = async (root = document) => {
    const m = await A.loadPhotos();
    root.querySelectorAll(".plate[data-photo]").forEach((fig) => {
      const entry = m[fig.dataset.photo];
      if (!entry || fig.querySelector("img")) return;
      const img = new Image();
      img.alt = entry.alt || "";
      img.decoding = "async";
      img.onload = () => img.classList.add("loaded");
      img.src = "/ui/assets/photos/" + entry.file;
      fig.insertBefore(img, fig.children[1] || null);
      if (entry.credit) {
        let cap = fig.querySelector("figcaption");
        if (!cap) { cap = document.createElement("figcaption"); fig.appendChild(cap); }
        cap.textContent = entry.credit;
      }
    });
  };
})(window.A);
