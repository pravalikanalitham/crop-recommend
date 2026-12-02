// fields.js — "My fields" manager (create / edit / delete) and a field selector
// that links recommendations and soil records to a field. No login required.
// Load BEFORE app.js:  <script src="fields.js"></script>  <script src="app.js"></script>
(function () {
  const BASE = (localStorage.getItem("Crop Recommender_api_base") || "https://crop-recommend-production.up.railway.app").replace(/\/$/, "");
  const SEL_KEY = "Crop Recommender_field";
  const origFetch = window.fetch.bind(window);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // Attach the selected field to saved recommendations and soil records.
  window.fetch = (url, opts = {}) => {
    try {
      const u = String(url), fid = localStorage.getItem(SEL_KEY);
      if (fid && u.startsWith(BASE) && opts.method === "POST" && /\/api\/(recommend|soil)$/.test(u) && typeof opts.body === "string") {
        const b = JSON.parse(opts.body);
        if (!(u.endsWith("/recommend") && b.save === false)) b.field_id = fid;
        opts = { ...opts, body: JSON.stringify(b) };
      }
    } catch { }
    return origFetch(url, opts);
  };

  async function call(path, method = "GET", body) {
    const res = await origFetch(BASE + path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    let data = {};
    try { data = await res.json(); } catch { }
    if (!res.ok) {
      let msg = data.detail;
      if (Array.isArray(msg)) msg = msg.map(e => (e.loc ? e.loc[e.loc.length - 1] + ": " : "") + e.msg).join("; ");
      throw new Error(msg || `Request failed (${res.status})`);
    }
    return data;
  }

  const style = document.createElement("style");
  style.textContent = `
    .fx-overlay{position:fixed;inset:0;background:rgba(20,28,22,.8);z-index:9999;display:flex;align-items:center;justify-content:center;padding:16px;font-family:inherit}
    .fx-card{background:#fff;color:#1d2a20;border-radius:14px;padding:24px;width:100%;max-width:720px;max-height:90vh;overflow:auto;box-shadow:0 20px 60px rgba(0,0,0,.35)}
    .fx-card h2{margin:0 0 4px;font-size:22px}.fx-card p.sub{margin:0 0 14px;color:#5b6b5f;font-size:14px}
    .fx-card label{display:block;font-size:13px;margin:10px 0 4px;color:#3c4a40}
    .fx-card input{width:100%;box-sizing:border-box;padding:9px;border:1px solid #cfd8d1;border-radius:8px;font:inherit}
    .fx-row{display:flex;gap:8px;flex-wrap:wrap}.fx-row>div{flex:1;min-width:130px}
    .fx-btn{padding:9px 14px;border:0;border-radius:8px;background:#2f6b3f;color:#fff;font:inherit;cursor:pointer;margin-top:14px}
    .fx-btn.small{margin:0;padding:5px 10px;font-size:13px}.fx-btn.ghost{background:#eef2ee;color:#2f6b3f}.fx-btn.danger{background:#b3443a}
    .fx-err{background:#fdecea;color:#8a2a22;padding:9px 11px;border-radius:8px;font-size:13px;margin-top:12px}
    .fx-ok{background:#e8f4ea;color:#245a33;padding:9px 11px;border-radius:8px;font-size:13px;margin-top:12px}
    .fx-table{width:100%;border-collapse:collapse;font-size:13px;margin-top:12px}
    .fx-table th,.fx-table td{border-bottom:1px solid #e3e9e4;padding:7px 6px;text-align:left}
    .fx-fab{position:fixed;right:16px;bottom:16px;z-index:900;border:0;border-radius:999px;padding:11px 18px;background:#2f6b3f;color:#fff;font:inherit;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.25)}
    .fx-pick{margin-bottom:14px}.fx-pick label{display:block;font-size:13px;margin-bottom:4px}
    .fx-pick select{width:100%;padding:9px;border-radius:8px;border:1px solid #cfd8d1;font:inherit}
  `;
  document.head.appendChild(style);

  // ---- field selector injected at the top of the recommendation and soil forms
  const selects = [];
  function injectSelect(formId) {
    const form = document.getElementById(formId);
    if (!form) return;
    const wrap = document.createElement("div");
    wrap.className = "fx-pick";
    wrap.innerHTML = '<label>Field (optional) — link this entry to one of your fields</label><select></select>'; // no name attribute, so it is not sent as a model input
    form.prepend(wrap);
    const sel = wrap.querySelector("select");
    sel.addEventListener("change", () => {
      if (sel.value) localStorage.setItem(SEL_KEY, sel.value); else localStorage.removeItem(SEL_KEY);
      selects.forEach(s => s.value = sel.value);
    });
    selects.push(sel);
  }

  async function refreshSelects() {
    try {
      const rows = (await call("/api/fields")).records || [];
      const saved = localStorage.getItem(SEL_KEY);
      if (saved && !rows.some(r => r._id === saved)) localStorage.removeItem(SEL_KEY);
      const cur = localStorage.getItem(SEL_KEY) || "";
      selects.forEach(s => {
        s.innerHTML = '<option value="">— No field —</option>' + rows.map(r => `<option value="${esc(r._id)}">${esc(r.name)}</option>`).join("");
        s.value = cur;
      });
    } catch { /* API offline: leave selectors empty */ }
  }

  // ---- My fields modal (CRUD)
  function showFields() {
    const o = document.createElement("div");
    o.className = "fx-overlay";
    o.innerHTML = `<div class="fx-card"><h2>My fields</h2><p class="sub">Add, edit and delete plots. Soil readings and recommendations can be linked to a field.</p>
      <div class="fx-row">
        <div><label>Name</label><input id="fx-name"></div>
        <div><label>Location</label><input id="fx-loc"></div>
        <div><label>Soil type</label><input id="fx-soil" placeholder="e.g. Loamy Soil"></div>
        <div><label>Area (acres)</label><input id="fx-area" type="number" min="0" step="0.1"></div>
      </div>
      <button class="fx-btn" id="fx-add" type="button">Add field</button>
      <div id="fx-msg"></div><div id="fx-list"></div>
      <button class="fx-btn ghost" id="fx-close" type="button">Close</button></div>`;
    document.body.appendChild(o);
    const q = s => o.querySelector(s);
    const msg = (t, ok) => q("#fx-msg").innerHTML = t ? `<div class="${ok ? "fx-ok" : "fx-err"}">${esc(t)}</div>` : "";
    q("#fx-close").addEventListener("click", () => o.remove());

    async function load() {
      try {
        const rows = (await call("/api/fields")).records || [];
        q("#fx-list").innerHTML = rows.length ? `<table class="fx-table"><tr><th>Name</th><th>Location</th><th>Soil</th><th>Acres</th><th></th></tr>${rows.map(r =>
          `<tr><td>${esc(r.name)}</td><td>${esc(r.location || "—")}</td><td>${esc(r.soil || "—")}</td><td>${esc(r.area_acres ?? "—")}</td>
          <td style="white-space:nowrap"><button class="fx-btn small ghost" data-edit="${esc(r._id)}">Edit</button> <button class="fx-btn small danger" data-del="${esc(r._id)}">Delete</button></td></tr>`).join("")}</table>` : '<p class="sub" style="margin-top:12px">No fields yet.</p>';
        q("#fx-list").querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", async () => {
          if (!confirm("Delete this field and its soil records?")) return;
          try { await call("/api/fields/" + b.dataset.del, "DELETE"); msg("Field deleted", true); load(); refreshSelects(); } catch (e) { msg(e.message); }
        }));
        q("#fx-list").querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", async () => {
          const r = rows.find(x => x._id === b.dataset.edit);
          const name = prompt("Field name", r.name); if (name === null || !name.trim()) return;
          const location = prompt("Location", r.location || "");
          const soil = prompt("Soil type (Acidic Soil, Alkaline Soil, Loamy Soil, Neutral Soil or Peaty Soil)", r.soil || "");
          const area = prompt("Area (acres)", r.area_acres ?? "");
          try {
            await call("/api/fields/" + r._id, "PUT", { name: name.trim(), location: location || null, soil: soil || null, area_acres: area === "" || area === null ? null : Number(area) });
            msg("Field updated", true); load(); refreshSelects();
          } catch (e) { msg(e.message); }
        }));
      } catch (e) { msg(e.message); }
    }
    q("#fx-add").addEventListener("click", async () => {
      const area = q("#fx-area").value;
      try {
        await call("/api/fields", "POST", { name: q("#fx-name").value.trim(), location: q("#fx-loc").value.trim() || null, soil: q("#fx-soil").value.trim() || null, area_acres: area === "" ? null : Number(area) });
        ["#fx-name", "#fx-loc", "#fx-soil", "#fx-area"].forEach(s => q(s).value = "");
        msg("Field added", true); load(); refreshSelects();
      } catch (e) { msg(e.message); }
    });
    load();
  }

  function start() {
    injectSelect("recommendForm");
    injectSelect("soilForm");
    const fab = document.createElement("button");
    fab.className = "fx-fab"; fab.type = "button"; fab.textContent = "My fields";
    fab.addEventListener("click", showFields);
    document.body.appendChild(fab);
    refreshSelects();
  }
  if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
})();
