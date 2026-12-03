/* Business Card Scanner front-end: routing, dashboard, scan workflow, contact management. */
(function () {
  "use strict";

  // ------------------------------------------------------------------ helpers
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const initials = (name, company) => {
    const src = (name || company || "?").trim();
    const parts = src.split(/\s+/).filter(Boolean);
    return ((parts[0] || "?")[0] + (parts[1] ? parts[1][0] : "")).toUpperCase();
  };
  const fmtDate = (iso) => {
    if (!iso) return "";
    const d = new Date(iso);
    return isNaN(d) ? iso : d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
  };
  const fmtDateTime = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? iso || "" : d.toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  };
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  async function api(url, opts = {}) {
    const init = { headers: {}, ...opts };
    if (opts.json !== undefined) {
      init.body = JSON.stringify(opts.json);
      init.headers["Content-Type"] = "application/json";
      delete init.json;
    }
    let res;
    try {
      res = await fetch(url, init);
    } catch (_) {
      throw Object.assign(new Error("Network error – check your connection to the server."), { status: 0 });
    }
    let body = null;
    try { body = await res.json(); } catch (_) { /* not JSON */ }
    if (!res.ok) {
      const err = new Error((body && body.error) || `Request failed (${res.status})`);
      err.status = res.status; err.body = body;
      throw err;
    }
    return body;
  }

  function toast(message, type = "success") {
    const el = document.createElement("div");
    el.className = `toast align-items-center text-bg-${type} border-0`;
    el.setAttribute("role", "status");
    el.innerHTML = `<div class="d-flex"><div class="toast-body">${esc(message)}</div><button class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
    $("#toasts").appendChild(el);
    const t = new bootstrap.Toast(el, { delay: type === "danger" ? 6000 : 3000 });
    el.addEventListener("hidden.bs.toast", () => el.remove());
    t.show();
  }

  function alertBox(container, message, type = "danger") {
    container.innerHTML = message ? `<div class="alert alert-${type} py-2">${esc(message)}</div>` : "";
  }

  const modal = (id) => bootstrap.Modal.getOrCreateInstance(document.getElementById(id));

  // ------------------------------------------------------------------ contact form
  const FIELDS = [
    { key: "name", label: "Person Name", col: 6, icon: "person" },
    { key: "designation", label: "Designation", col: 6, icon: "briefcase" },
    { key: "company", label: "Company Name", col: 12, icon: "building" },
    { key: "mobile", label: "Mobile Number", col: 6, icon: "phone", type: "tel" },
    { key: "alt_mobile", label: "Alternate Number", col: 6, icon: "telephone", type: "tel" },
    { key: "email", label: "Email Address", col: 6, icon: "envelope", type: "email" },
    { key: "website", label: "Website", col: 6, icon: "globe", type: "url" },
    { key: "linkedin", label: "LinkedIn Profile", col: 12, icon: "linkedin", type: "url" },
    { key: "address", label: "Office Address", col: 12, icon: "geo-alt", textarea: 2 },
    { key: "city", label: "City", col: 4 },
    { key: "state", label: "State", col: 4 },
    { key: "country", label: "Country", col: 4 },
    { key: "other_info", label: "Other Information on Card", col: 12, textarea: 2 },
    { key: "notes", label: "Personal Notes", col: 12, textarea: 3, placeholder: "Where you met, follow-ups, interests…" },
  ];
  const EMAIL_RE = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$/;

  function renderForm(form, values = {}, highlight = false) {
    form.innerHTML = `<div class="row g-3">${FIELDS.map((f) => {
      const v = values[f.key] || "";
      const cls = `form-control${highlight && v ? " field-filled" : ""}`;
      const input = f.textarea
        ? `<textarea class="${cls}" name="${f.key}" rows="${f.textarea}" placeholder="${esc(f.placeholder || "")}">${esc(v)}</textarea>`
        : `<input class="${cls}" name="${f.key}" type="${f.type === "email" ? "email" : f.type === "tel" ? "tel" : "text"}" value="${esc(v)}"
             ${f.type === "tel" ? 'inputmode="tel"' : ""} ${f.type === "email" ? 'inputmode="email" autocapitalize="off"' : ""} autocomplete="off">`;
      return `<div class="col-md-${f.col}"><label class="form-label">${f.icon ? `<i class="bi bi-${f.icon} me-1"></i>` : ""}${f.label}</label>${input}<div class="invalid-feedback"></div></div>`;
    }).join("")}</div>`;
  }

  function readForm(form) {
    const out = {};
    FIELDS.forEach((f) => { out[f.key] = (form.elements[f.key].value || "").trim(); });
    return out;
  }

  function showFieldErrors(form, errors = {}) {
    FIELDS.forEach((f) => {
      const el = form.elements[f.key];
      const msg = errors[f.key];
      el.classList.toggle("is-invalid", !!msg);
      el.parentElement.querySelector(".invalid-feedback").textContent = msg || "";
    });
    const first = FIELDS.find((f) => errors[f.key]);
    if (first) form.elements[first.key].focus();
  }

  function validateClient(data) {
    const errors = {};
    if (data.email && !EMAIL_RE.test(data.email)) errors.email = "Enter a valid e-mail address (e.g. name@company.com).";
    ["mobile", "alt_mobile"].forEach((k) => {
      if (!data[k]) return;
      const digits = data[k].replace(/\D/g, "");
      if (!/^[+\d\s().\-/]+$/.test(data[k])) errors[k] = "Phone numbers may contain only digits, spaces, +, -, ( ) and /.";
      else if (digits.length < 7 || digits.length > 15) errors[k] = "Phone number must have 7 to 15 digits.";
    });
    if (!["name", "company", "mobile", "email"].some((k) => data[k])) errors.name = "Enter at least a name, company, phone number or e-mail.";
    return errors;
  }

  // ------------------------------------------------------------------ routing
  const TITLES = { dashboard: "Dashboard", scan: "Scan Business Card", contacts: "Contacts" };
  function route() {
    const name = (location.hash.replace(/^#\//, "") || "dashboard").split("?")[0];
    const view = TITLES[name] ? name : "dashboard";
    $$(".view").forEach((v) => (v.hidden = v.id !== `view-${view}`));
    $$("[data-route]").forEach((a) => a.classList.toggle("active", a.dataset.route === view));
    $("#pageTitle").textContent = TITLES[view];
    document.title = `${TITLES[view]} – Business Card Scanner`;
    if (view !== "scan") closeCamera();
    if (view === "dashboard") loadDashboard();
    if (view === "contacts") { loadFilters(); loadContacts(); }
    if (view === "scan") setStep(scan.step || 1);
    window.scrollTo(0, 0);
  }

  // ------------------------------------------------------------------ dashboard
  async function loadDashboard() {
    try {
      const s = await api("/api/stats");
      $("#statScanned").textContent = s.total_scanned;
      $("#statContacts").textContent = s.total_contacts;
      $("#statCompanies").textContent = s.total_companies;
      $("#statWeek").textContent = s.added_this_week;
      $("#recentList").innerHTML = s.recent.length ? s.recent.map((c) => `
        <div class="contact-row list-group-item" data-id="${c.id}">
          <div class="avatar">${esc(initials(c.name, c.company))}</div>
          <div class="flex-grow-1 min-w-0">
            <div class="cell-name text-truncate">${esc(c.name || "(no name)")}</div>
            <div class="cell-sub text-truncate">${esc([c.designation, c.company].filter(Boolean).join(" · "))}</div>
          </div>
          <div class="small text-muted text-nowrap">${fmtDate(c.created_at)}</div>
        </div>`).join("")
        : `<div class="empty-state"><i class="bi bi-person-vcard"></i>No contacts yet. <a href="#/scan">Scan your first card</a>.</div>`;
      $("#topCompanies").innerHTML = s.top_companies.length ? s.top_companies.map((t) => `
        <li class="list-group-item d-flex justify-content-between align-items-center px-1">
          <a href="#/contacts" class="text-truncate company-link" data-company="${esc(t.company)}">${esc(t.company)}</a>
          <span class="badge rounded-pill text-bg-light">${t.count}</span></li>`).join("")
        : `<li class="list-group-item text-muted small px-1">No companies yet.</li>`;
    } catch (e) {
      toast(e.message, "danger");
    }
  }
  $("#recentList").addEventListener("click", (e) => {
    const row = e.target.closest("[data-id]");
    if (row) openContact(+row.dataset.id);
  });
  $("#topCompanies").addEventListener("click", (e) => {
    const a = e.target.closest("[data-company]");
    if (a) { list.company = a.dataset.company; list.page = 1; }
  });

  // ------------------------------------------------------------------ scan workflow
  const scan = { step: 1, sides: { front: null, back: null }, temp: {}, source: "", rawText: "" };
  let aiEnabled = false;
  api("/api/config").then((c) => {
    aiEnabled = !!c.ai_enabled;
    $("#ocrModeLabel").textContent = aiEnabled ? "Extraction: AI vision + OCR fallback" : "Extraction: on-device OCR";
  }).catch(() => {});

  function setStep(n) {
    scan.step = n;
    [1, 2, 3].forEach((i) => ($(`#scanStep${i}`).hidden = i !== n));
    $$(".step").forEach((s) => {
      const i = +s.dataset.step;
      s.classList.toggle("active", i === n);
      s.classList.toggle("done", i < n);
    });
  }

  function setSide(side, canvas) {
    scan.sides[side] = canvas ? { canvas, original: scan.sides[side]?.original || canvas } : null;
    scan.temp = {}; // images changed -> must be re-uploaded
    const box = $(`#preview-${side}`);
    const img = box.querySelector("img");
    if (canvas) {
      img.src = canvas.toDataURL("image/jpeg", 0.85);
      img.hidden = false;
      box.classList.remove("empty");
    } else {
      img.removeAttribute("src");
      img.hidden = true;
      box.classList.add("empty");
    }
    $$(`[data-side="${side}"][data-action]`).forEach((b) => { if (b.dataset.action !== "camera") b.disabled = !canvas; });
    $("#btnExtract").disabled = !scan.sides.front;
  }

  async function acceptImage(side, sourceCanvas, fromCamera) {
    const { canvas, cropped } = Scanner.autoCrop(sourceCanvas);
    scan.sides[side] = null;
    setSide(side, canvas);
    scan.sides[side].original = sourceCanvas;
    if (!fromCamera) toast(cropped ? "Card detected and cropped. Use the crop button to adjust." : "Couldn't detect card edges – use the crop button to trim.", cropped ? "success" : "secondary");
  }

  $("#view-scan").addEventListener("change", async (e) => {
    const input = e.target.closest('input[type="file"]');
    if (!input || !input.files.length) return;
    const file = input.files[0];
    input.value = "";
    if (!/^image\/(jpeg|png)$/.test(file.type) && !/\.(jpe?g|png)$/i.test(file.name)) {
      toast("Only JPG, JPEG and PNG images are supported.", "danger");
      return;
    }
    const url = URL.createObjectURL(file);
    try {
      const img = await Scanner.loadImage(url); // browsers apply EXIF orientation automatically
      await acceptImage(input.dataset.side, Scanner.canvasFrom(img), false);
    } catch (err) {
      toast(err.message, "danger");
    } finally {
      URL.revokeObjectURL(url);
    }
  });

  $("#view-scan").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const side = btn.dataset.side;
    if (btn.dataset.action === "camera") openCamera(side);
    if (btn.dataset.action === "rotate" && scan.sides[side]) {
      const orig = Scanner.rotateCanvas(scan.sides[side].original, 90);
      setSide(side, Scanner.rotateCanvas(scan.sides[side].canvas, 90));
      scan.sides[side].original = orig;
    }
    if (btn.dataset.action === "clear") setSide(side, null);
    if (btn.dataset.action === "crop" && scan.sides[side]) openCrop(side);
  });

  // camera
  let cameraSide = "front";
  async function openCamera(side) {
    cameraSide = side;
    $("#cameraSideLabel").textContent = side === "front" ? "Front side" : "Back side";
    $("#cameraOverlay").hidden = false;
    document.body.style.overflow = "hidden";
    try {
      await Scanner.Camera.open($("#cameraVideo"));
    } catch (err) {
      closeCamera();
      toast(err.message || "Could not open the camera.", "danger");
    }
  }
  function closeCamera() {
    Scanner.Camera.close();
    $("#cameraOverlay").hidden = true;
    document.body.style.overflow = "";
  }
  $("#cameraClose").addEventListener("click", closeCamera);
  $("#cameraSwitch").addEventListener("click", async () => {
    Scanner.Camera.facing = Scanner.Camera.facing === "environment" ? "user" : "environment";
    try { await Scanner.Camera.open($("#cameraVideo")); } catch (err) { toast(err.message, "danger"); }
  });
  $("#cameraShutter").addEventListener("click", async () => {
    try {
      const canvas = Scanner.Camera.capture($("#cameraVideo"), $("#guideFrame"));
      closeCamera();
      await acceptImage(cameraSide, canvas, true);
      if (cameraSide === "front" && !scan.sides.back) toast("Front captured. Add the back side if it has details, or tap Extract.", "secondary");
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  // crop
  let cropper = null, cropSide = null;
  function openCrop(side) {
    cropSide = side;
    const img = $("#cropImage");
    img.src = scan.sides[side].original.toDataURL("image/jpeg", 0.92);
    modal("cropModal").show();
  }
  $("#cropModal").addEventListener("shown.bs.modal", () => {
    cropper = new Cropper($("#cropImage"), { viewMode: 1, autoCropArea: 0.9, background: false, responsive: true });
  });
  $("#cropModal").addEventListener("hidden.bs.modal", () => { if (cropper) { cropper.destroy(); cropper = null; } });
  $("#cropRotate").addEventListener("click", () => cropper && cropper.rotate(90));
  $("#cropReset").addEventListener("click", () => cropper && cropper.reset());
  $("#cropApply").addEventListener("click", () => {
    if (!cropper) return;
    const c = cropper.getCroppedCanvas({ maxWidth: 2000, maxHeight: 2000, imageSmoothingQuality: "high" });
    const orig = scan.sides[cropSide].original;
    setSide(cropSide, c);
    scan.sides[cropSide].original = orig;
    modal("cropModal").hide();
  });

  // extraction
  function progress(pct, label) {
    $("#extractProgress").style.width = `${Math.round(pct)}%`;
    if (label) $("#extractStatus").textContent = label;
  }

  async function uploadImages(runAi) {
    const fd = new FormData();
    for (const side of ["front", "back"]) {
      if (scan.sides[side]) fd.append(side, await Scanner.toBlob(scan.sides[side].canvas), `${side}.jpg`);
    }
    fd.append("extract", runAi ? "1" : "0");
    return api("/api/scan", { method: "POST", body: fd });
  }

  $("#btnExtract").addEventListener("click", async () => {
    if (!scan.sides.front) return;
    setStep(2);
    progress(5, "Uploading card image…");
    let fields = null, warning = "";
    try {
      if (aiEnabled) progress(15, "Reading card with AI vision…");
      const res = await uploadImages(true);
      scan.temp = res.temp || {};
      if (res.fields) {
        fields = res.fields; scan.source = "ai"; scan.rawText = res.raw_text || "";
      } else if (res.ai_error) {
        warning = res.ai_error;
      }
    } catch (err) {
      setStep(1);
      toast(err.message, "danger");
      return;
    }
    if (!fields) {
      try {
        progress(20, "Loading OCR engine…");
        const canvases = ["front", "back"].filter((s) => scan.sides[s]).map((s) => scan.sides[s].canvas);
        const text = await Scanner.ocr(canvases, (m) => {
          if (m.status === "recognizing text") progress(30 + m.progress * 60, "Reading text from card…");
          else if (m.status && m.status.includes("load")) progress(20 + (m.progress || 0) * 10, "Loading OCR engine…");
        });
        progress(95, "Organising details…");
        const parsed = await api("/api/parse", { method: "POST", json: { text } });
        fields = parsed.fields; scan.source = "ocr"; scan.rawText = text;
        if (!text.trim()) warning = "No text could be read from the image. Try a sharper, well-lit photo, or enter the details manually.";
      } catch (err) {
        console.error(err);
        fields = {}; scan.source = "manual"; scan.rawText = "";
        warning = `Text recognition failed (${err.message}). You can still enter the details manually – the card image will be saved.`;
      }
    }
    showReview(fields, warning);
  });

  $("#btnManual").addEventListener("click", async () => {
    if (scan.sides.front) {
      try { scan.temp = (await uploadImages(false)).temp || {}; } catch (err) { toast(err.message, "danger"); return; }
    }
    scan.source = "manual"; scan.rawText = "";
    showReview({}, "");
  });

  function showReview(fields, warning) {
    renderForm($("#reviewForm"), fields, true);
    alertBox($("#alertScan"), warning, "warning");
    const imgs = ["front", "back"].filter((s) => scan.sides[s]);
    $("#reviewImages").innerHTML = imgs.length ? imgs.map((s) => `
      <figure><img src="${scan.sides[s].canvas.toDataURL("image/jpeg", 0.8)}" alt="${s} of card" data-zoom><figcaption>${s === "front" ? "Front" : "Back"}</figcaption></figure>`).join("")
      : `<div class="empty-state py-3"><i class="bi bi-image"></i>No image</div>`;
    $("#rawText").textContent = scan.rawText || "(none)";
    const found = Object.values(fields).filter(Boolean).length;
    $("#extractSourceNote").textContent = scan.source === "ai" ? `Extracted with AI vision · ${found} fields found. Please verify before saving.`
      : scan.source === "ocr" ? `Extracted with on-device OCR · ${found} fields found. OCR can misread characters – please verify.` : "Manual entry.";
    setStep(3);
  }

  function resetScan() {
    setSide("front", null);
    setSide("back", null);
    scan.temp = {}; scan.source = ""; scan.rawText = "";
    $("#reviewForm").innerHTML = "";
    setStep(1);
  }
  $("#btnCancelScan").addEventListener("click", () => {
    if (confirm("Discard this scan? Nothing will be saved.")) resetScan();
  });

  let pendingSave = null;
  async function saveScanned(force = false) {
    const form = $("#reviewForm");
    const data = readForm(form);
    const errors = validateClient(data);
    showFieldErrors(form, errors);
    if (Object.keys(errors).length) { alertBox($("#alertScan"), "Please fix the highlighted fields."); return; }
    const payload = { ...data, temp: scan.temp, raw_text: scan.rawText, source: scan.source, force };
    const btn = $("#btnSave");
    btn.disabled = true;
    try {
      const contact = await api("/api/contacts", { method: "POST", json: payload });
      modal("dupModal").hide();
      toast(`Saved ${contact.name || contact.company || "contact"} (${contact.contact_code}).`);
      resetScan();
      location.hash = "#/contacts";
    } catch (err) {
      if (err.status === 409 && err.body && err.body.duplicates) {
        pendingSave = payload;
        showDuplicates(err.body.duplicates);
      } else if (err.status === 400 && err.body && err.body.fields) {
        showFieldErrors(form, err.body.fields);
        alertBox($("#alertScan"), err.message);
      } else {
        alertBox($("#alertScan"), err.message);
      }
    } finally {
      btn.disabled = false;
    }
  }
  $("#btnSave").addEventListener("click", () => saveScanned(false));

  function showDuplicates(dups) {
    const reasons = new Set(dups.flatMap((d) => d.match_on));
    $("#dupReason").textContent = [...reasons].map((r) => (r === "email" ? "e-mail address" : "phone number")).join(" / ");
    $("#dupList").innerHTML = dups.map((d) => `
      <div class="list-group-item">
        <div class="dup-item">
          ${d.front_image_url ? `<img class="thumb" src="${esc(d.front_image_url)}" alt="">` : `<div class="avatar">${esc(initials(d.name, d.company))}</div>`}
          <div class="flex-grow-1 min-w-0">
            <div class="cell-name">${esc(d.name || "(no name)")} <span class="text-muted small">${esc(d.contact_code)}</span></div>
            <div class="cell-sub">${esc([d.designation, d.company].filter(Boolean).join(" · "))}</div>
            <div class="cell-sub">${esc([d.mobile, d.email].filter(Boolean).join(" · "))} · matched on ${esc(d.match_on.join(" & "))}</div>
          </div>
          <button class="btn btn-sm btn-outline-primary text-nowrap" data-update="${d.id}"><i class="bi bi-arrow-repeat me-1"></i>Update this</button>
        </div>
      </div>`).join("");
    modal("dupModal").show();
  }
  $("#dupList").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-update]");
    if (!b || !pendingSave) return;
    b.disabled = true;
    try {
      const c = await api(`/api/contacts/${b.dataset.update}`, { method: "PUT", json: { ...pendingSave, merge: true } });
      modal("dupModal").hide();
      toast(`Updated existing contact ${c.contact_code} with the new scan.`);
      pendingSave = null;
      resetScan();
      location.hash = "#/contacts";
    } catch (err) {
      toast(err.message, "danger");
      b.disabled = false;
    }
  });
  $("#btnSaveAnyway").addEventListener("click", () => saveScanned(true));

  // ------------------------------------------------------------------ contacts list
  const list = { q: "", company: "", city: "", date_from: "", date_to: "", sort: "created_at", order: "desc", page: 1, per_page: 25, total: 0 };
  const selected = new Set();
  let currentItems = [];

  function listParams(extra = {}) {
    const p = new URLSearchParams();
    ["q", "company", "city", "date_from", "date_to", "sort", "order", "page", "per_page"].forEach((k) => { if (list[k] !== "" && list[k] != null) p.set(k, list[k]); });
    Object.entries(extra).forEach(([k, v]) => (v === null ? p.delete(k) : p.set(k, v)));
    return p;
  }

  async function loadFilters() {
    try {
      const f = await api("/api/filters");
      const fill = (sel, items, label, current) => {
        sel.innerHTML = `<option value="">${label}</option>` + items.map((v) => `<option ${v.toLowerCase() === (current || "").toLowerCase() ? "selected" : ""}>${esc(v)}</option>`).join("");
      };
      fill($("#filterCompany"), f.companies, "All companies", list.company);
      fill($("#filterCity"), f.cities, "All cities", list.city);
    } catch (_) { /* non-fatal */ }
  }

  async function loadContacts() {
    $("#searchInput").value = list.q;
    $("#filterFrom").value = list.date_from;
    $("#filterTo").value = list.date_to;
    $("#perPage").value = String(list.per_page);
    try {
      const res = await api(`/api/contacts?${listParams()}`);
      currentItems = res.items;
      list.total = res.total;
      renderContacts();
    } catch (e) {
      $("#contactsBody").innerHTML = `<tr><td colspan="9" class="text-danger">${esc(e.message)}</td></tr>`;
    }
  }

  function renderContacts() {
    $$(".contacts-table th.sortable").forEach((th) => {
      th.classList.toggle("sort-asc", th.dataset.sort === list.sort && list.order === "asc");
      th.classList.toggle("sort-desc", th.dataset.sort === list.sort && list.order === "desc");
    });
    const body = $("#contactsBody");
    if (!currentItems.length) {
      const filtered = list.q || list.company || list.city || list.date_from || list.date_to;
      body.innerHTML = `<tr><td colspan="9"><div class="empty-state"><i class="bi bi-${filtered ? "search" : "person-vcard"}"></i>${filtered ? "No contacts match your search." : 'No contacts yet. <a href="#/scan">Scan a card</a> to get started.'}</div></td></tr>`;
    } else {
      body.innerHTML = currentItems.map((c) => `
        <tr data-id="${c.id}">
          <td><input type="checkbox" class="form-check-input row-check" ${selected.has(c.id) ? "checked" : ""}></td>
          <td class="d-none d-md-table-cell">${c.front_image_url ? `<img class="thumb" src="${esc(c.front_image_url)}" data-zoom alt="card">` : `<div class="thumb thumb-empty"><i class="bi bi-image"></i></div>`}</td>
          <td><div class="cell-name">${esc(c.name || "(no name)")}</div><div class="cell-sub">${esc(c.designation)}</div>
              <div class="cell-sub d-xl-none">${esc(c.mobile)}</div></td>
          <td>${esc(c.company)}</td>
          <td class="d-none d-xl-table-cell text-nowrap">${c.mobile ? `<a href="tel:${esc(c.mobile.replace(/[^\d+]/g, ""))}">${esc(c.mobile)}</a>` : ""}${c.alt_mobile ? `<div class="cell-sub">${esc(c.alt_mobile)}</div>` : ""}</td>
          <td class="d-none d-lg-table-cell">${c.email ? `<a href="mailto:${esc(c.email)}">${esc(c.email)}</a>` : ""}</td>
          <td class="d-none d-xl-table-cell">${esc(c.city)}</td>
          <td class="d-none d-md-table-cell text-nowrap small">${fmtDate(c.created_at)}</td>
          <td class="text-end text-nowrap">
            <button class="btn btn-sm btn-light" data-act="view" title="View"><i class="bi bi-eye"></i></button>
            <button class="btn btn-sm btn-light" data-act="edit" title="Edit"><i class="bi bi-pencil"></i></button>
            <button class="btn btn-sm btn-light text-danger" data-act="delete" title="Delete"><i class="bi bi-trash"></i></button>
          </td>
        </tr>`).join("");
    }
    const start = list.total ? (list.page - 1) * list.per_page + 1 : 0;
    const end = Math.min(list.total, list.page * list.per_page);
    $("#pageInfo").textContent = `Showing ${start}–${end} of ${list.total}`;
    $("#prevPage").disabled = list.page <= 1;
    $("#nextPage").disabled = end >= list.total;
    updateSelectionUI();
  }

  function updateSelectionUI() {
    $$(".sel-count").forEach((el) => (el.textContent = selected.size));
    $("#selectionBar").hidden = selected.size === 0;
    $$(".sel-only").forEach((el) => el.classList.toggle("disabled", selected.size === 0));
    const pageIds = currentItems.map((c) => c.id);
    const all = $("#selectAll");
    all.checked = pageIds.length > 0 && pageIds.every((id) => selected.has(id));
    all.indeterminate = !all.checked && pageIds.some((id) => selected.has(id));
  }

  const reloadFirstPage = () => { list.page = 1; loadContacts(); };
  $("#searchInput").addEventListener("input", debounce((e) => { list.q = e.target.value.trim(); reloadFirstPage(); }, 300));
  $("#filterCompany").addEventListener("change", (e) => { list.company = e.target.value; reloadFirstPage(); });
  $("#filterCity").addEventListener("change", (e) => { list.city = e.target.value; reloadFirstPage(); });
  $("#filterFrom").addEventListener("change", (e) => { list.date_from = e.target.value; reloadFirstPage(); });
  $("#filterTo").addEventListener("change", (e) => { list.date_to = e.target.value; reloadFirstPage(); });
  $("#perPage").addEventListener("change", (e) => { list.per_page = +e.target.value; reloadFirstPage(); });
  $("#btnClearFilters").addEventListener("click", () => {
    Object.assign(list, { q: "", company: "", city: "", date_from: "", date_to: "", page: 1 });
    $("#filterCompany").value = ""; $("#filterCity").value = "";
    loadContacts();
  });
  $("#prevPage").addEventListener("click", () => { list.page = Math.max(1, list.page - 1); loadContacts(); });
  $("#nextPage").addEventListener("click", () => { list.page += 1; loadContacts(); });
  $$(".contacts-table th.sortable").forEach((th) => th.addEventListener("click", () => {
    if (list.sort === th.dataset.sort) list.order = list.order === "asc" ? "desc" : "asc";
    else { list.sort = th.dataset.sort; list.order = th.dataset.sort === "created_at" ? "desc" : "asc"; }
    loadContacts();
  }));
  $("#selectAll").addEventListener("change", (e) => {
    currentItems.forEach((c) => (e.target.checked ? selected.add(c.id) : selected.delete(c.id)));
    renderContacts();
  });
  $("#btnClearSel").addEventListener("click", () => { selected.clear(); renderContacts(); });
  $("#btnBulkDelete").addEventListener("click", async () => {
    if (!confirm(`Permanently delete ${selected.size} contact(s) and their card images?`)) return;
    try {
      const r = await api("/api/contacts/bulk-delete", { method: "POST", json: { ids: [...selected] } });
      selected.clear();
      toast(`Deleted ${r.deleted} contact(s).`);
      loadFilters(); loadContacts();
    } catch (err) { toast(err.message, "danger"); }
  });

  $("#contactsBody").addEventListener("click", async (e) => {
    const row = e.target.closest("tr[data-id]");
    if (!row) return;
    const id = +row.dataset.id;
    if (e.target.classList.contains("row-check")) {
      e.target.checked ? selected.add(id) : selected.delete(id);
      updateSelectionUI();
      return;
    }
    if (e.target.closest("a") || e.target.hasAttribute("data-zoom")) return;
    const act = e.target.closest("[data-act]")?.dataset.act || "view";
    if (act === "delete") return deleteContact(id);
    openContact(id, act === "edit");
  });

  // export
  $$("[data-export]").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    const fmt = a.dataset.export, scope = a.dataset.scope;
    let params;
    if (scope === "selected") {
      if (!selected.size) return toast("Select one or more contacts first.", "secondary");
      params = new URLSearchParams({ format: fmt, ids: [...selected].join(",") });
    } else if (scope === "filtered") {
      params = listParams({ format: fmt, page: null, per_page: null });
    } else {
      params = new URLSearchParams({ format: fmt, sort: list.sort, order: list.order });
    }
    window.location.href = `/api/export?${params}`;
  }));

  // ------------------------------------------------------------------ contact modal
  let current = null;
  function renderContactView(c) {
    $("#contactModalTitle").textContent = c.name || c.company || "(no name)";
    $("#contactModalSub").textContent = `${c.contact_code} · Added ${fmtDateTime(c.created_at)}${c.updated_at !== c.created_at ? ` · Updated ${fmtDateTime(c.updated_at)}` : ""}`;
    const link = (v, href) => (v ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(v)}</a>` : "");
    const urlOf = (v) => (/^https?:\/\//i.test(v) ? v : `https://${v}`);
    const rows = [
      ["Person Name", esc(c.name)], ["Designation", esc(c.designation)],
      ["Company", esc(c.company), "full"],
      ["Mobile", c.mobile ? `<a href="tel:${esc(c.mobile.replace(/[^\d+]/g, ""))}">${esc(c.mobile)}</a>` : ""],
      ["Alternate Number", c.alt_mobile ? `<a href="tel:${esc(c.alt_mobile.replace(/[^\d+]/g, ""))}">${esc(c.alt_mobile)}</a>` : ""],
      ["Email", c.email ? `<a href="mailto:${esc(c.email)}">${esc(c.email)}</a>` : ""],
      ["Website", c.website ? link(c.website, urlOf(c.website)) : ""],
      ["LinkedIn", c.linkedin ? link(c.linkedin, urlOf(c.linkedin)) : "", "full"],
      ["Address", esc(c.address), "full"],
      ["City", esc(c.city)], ["State", esc(c.state)], ["Country", esc(c.country)],
      ["Other Information", esc(c.other_info), "full"],
      ["Notes", esc(c.notes), "full"],
    ];
    $("#contactView").innerHTML = `<div class="detail-grid">${rows.map(([l, v, cls]) => `<div class="${cls || ""}"><div class="detail-label">${l}</div><div class="detail-value">${v}</div></div>`).join("")}</div>`;
    const imgs = [["Front", c.front_image_url], ["Back", c.back_image_url]].filter(([, u]) => u);
    $("#contactImages").innerHTML = imgs.length
      ? imgs.map(([l, u]) => `<figure><img src="${esc(u)}" alt="${l} of card" data-zoom><figcaption>${l} · tap to enlarge</figcaption></figure>`).join("")
      : `<div class="empty-state py-4"><i class="bi bi-image"></i>No card image</div>`;
  }

  function setEditMode(on) {
    $("#contactView").hidden = on;
    $("#contactForm").hidden = !on;
    $("#btnEditContact").hidden = on;
    $("#btnDeleteContact").hidden = on;
    $("#btnCancelEdit").hidden = !on;
    $("#btnSaveContact").hidden = !on;
    alertBox($("#alertContact"), "");
    if (on) renderForm($("#contactForm"), current);
  }

  async function openContact(id, edit = false) {
    try {
      current = await api(`/api/contacts/${id}`);
    } catch (err) { return toast(err.message, "danger"); }
    renderContactView(current);
    setEditMode(edit);
    modal("contactModal").show();
  }
  $("#btnEditContact").addEventListener("click", () => setEditMode(true));
  $("#btnCancelEdit").addEventListener("click", () => setEditMode(false));
  $("#btnSaveContact").addEventListener("click", async () => {
    const form = $("#contactForm");
    const data = readForm(form);
    const errors = validateClient(data);
    showFieldErrors(form, errors);
    if (Object.keys(errors).length) return alertBox($("#alertContact"), "Please fix the highlighted fields.");
    try {
      const { duplicates } = await api("/api/contacts/check-duplicates", { method: "POST", json: { ...data, exclude_id: current.id } });
      if (duplicates.length && !confirm(`Another contact (${duplicates.map((d) => d.name || d.contact_code).join(", ")}) has the same ${[...new Set(duplicates.flatMap((d) => d.match_on))].join("/")}. Save anyway?`)) return;
      current = await api(`/api/contacts/${current.id}`, { method: "PUT", json: data });
      renderContactView(current);
      setEditMode(false);
      toast("Contact updated.");
      refreshActiveView();
    } catch (err) {
      if (err.body && err.body.fields) showFieldErrors(form, err.body.fields);
      alertBox($("#alertContact"), err.message);
    }
  });
  $("#btnDeleteContact").addEventListener("click", () => current && deleteContact(current.id, true));

  async function deleteContact(id, fromModal = false) {
    const c = currentItems.find((x) => x.id === id) || current;
    if (!confirm(`Delete ${c && c.name ? c.name : "this contact"}? This also deletes the card image and cannot be undone.`)) return;
    try {
      await api(`/api/contacts/${id}`, { method: "DELETE" });
      selected.delete(id);
      if (fromModal) modal("contactModal").hide();
      toast("Contact deleted.");
      refreshActiveView();
    } catch (err) { toast(err.message, "danger"); }
  }

  function refreshActiveView() {
    if (!$("#view-contacts").hidden) { loadFilters(); loadContacts(); }
    if (!$("#view-dashboard").hidden) loadDashboard();
  }

  // image zoom (delegated)
  document.addEventListener("click", (e) => {
    const img = e.target.closest("img[data-zoom]");
    if (!img) return;
    e.stopPropagation();
    $("#imageModalImg").src = img.src;
    modal("imageModal").show();
  });

  window.addEventListener("hashchange", route);
  route();
})();
