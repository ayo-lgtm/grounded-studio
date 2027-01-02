"use strict";
const $ = (s, r = document) => r.querySelector(s);
const api = async (method, path, body, raw) => {
  let res;
  try {
    res = await fetch("/api/studio" + path, { method, headers: body && !raw ? { "Content-Type": "application/json" } : {}, body: raw ? body : body && JSON.stringify(body) });
  } catch { throw Object.assign(new Error("The studio is not answering. Check that it is still running, then try again."), { offline: true }); }
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    throw Object.assign(new Error(typeof d.detail === "string" ? d.detail : "That did not work. Check the details and try again."), { status: res.status });
  }
  return res;
};
const get = async p => (await api("GET", p)).json();
const send = async (m, p, b) => (await api(m, p, b)).json();

// Text is always set as text, never as markup.
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (["value", "checked", "disabled", "muted", "selected", "open"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(9)) if (kid !== null && kid !== undefined && kid !== false) el.append(kid);
  return el;
}
const btn = (text, onclick, cls = "", props = {}) => h("button", { type: "button", class: "btn " + cls, onclick: guard(onclick), ...props }, text);
// Redrawing removes the control someone is using. Put keyboard focus back on the same control, or on its nearest neighbour.
let lastFocus = null;
addEventListener("focusin", e => { lastFocus = e.target; });
addEventListener("pointerdown", () => { lastFocus = null; }, true);
const controls = box => [...box.querySelectorAll("a[href],button,input,select,textarea,summary")];
const called = e => e.tagName + (e.getAttribute("aria-label") || e.labels?.[0]?.textContent || e.textContent);
function swap(box, kids) {
  const now = document.activeElement, was = box.contains(now) ? now : now === document.body && lastFocus && box.contains(lastFocus) ? lastFocus : null;
  const at = was ? controls(box).indexOf(was) : -1, name = was && called(was);
  box.replaceChildren(...kids);
  if (at < 0) return;
  const open = controls(box).map((e, i) => ({ e, far: Math.abs(i - at) - (called(e) === name ? 1e3 : 0) })).filter(x => !x.e.disabled).sort((a, b) => a.far - b.far);
  open[0]?.e.focus({ preventScroll: true });
}
const field = (label, control, hint) => h("label", { class: "f" }, label, hint && h("span", { class: "hint" }, hint), control);
const select = (value, options, onchange, props = {}) => h("select", { onchange: e => onchange(e.target.value), ...props }, Object.entries(options).map(([k, v]) => h("option", { value: k, selected: k === String(value) }, v)));
const clone = x => structuredClone(x);
const clock = s => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
const ago = t => { const m = (Date.now() / 1000 - t) / 60; return m < 1 ? "just now" : m < 60 ? `${Math.floor(m)} min ago` : m < 1440 ? `${Math.floor(m / 60)} h ago` : new Date(t * 1000).toLocaleDateString(); };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
let toastTimer;
function toast(msg) { $("#toast").textContent = msg; clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").textContent = "", 6000); }
const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { console.warn(e); toast(e.message); } };
function ask(title, body, action, danger, other = "Cancel") {
  return new Promise(done => {
    const d = $("#dialog");
    d.replaceChildren(h("div", { class: "stack" }, h("h2", {}, title), h("p", {}, body),
      h("div", { class: "row", style: "justify-content:flex-end" }, btn(other, () => d.close("")), btn(action, () => d.close("yes"), danger ? "bad" : "key"))));
    d.onclose = () => done(d.returnValue === "yes");
    d.returnValue = ""; d.showModal();
  });
}

let options, leave = [], token = 0;
const onLeave = f => leave.push(f);
async function route() {
  if (!(await W.flush())) return;
  leave.splice(0).forEach(f => f());
  const mine = ++token, main = $("#main"), [, a, id, sub] = location.hash.split("/");
  $("#crumb").replaceChildren(); $("#save-state").textContent = "";
  main.replaceChildren(h("div", { class: "page" }, h("p", { class: "dim" }, "Loading")));
  try {
    options ||= await get("/options");
    const view = a === "new" ? await newAd() : a === "p" && sub === "opening" ? await chooseOpening(id) : a === "p" ? await workspace(id) : a === "providers" ? await providersPage() : a === "clip" ? await clipPage() : a === "campaigns" ? await campaignsPage() : a === "brands" ? await brandsPage() : a === "brand" ? await brandPage(id === "new" ? "" : id) : a === "campaign" && id === "new" ? await campaignForm() : a === "campaign" && sub === "edit" ? await campaignForm(id) : a === "campaign" ? await campaignPage(id) : a === "post" ? await postPage(id) : await home();
    if (mine !== token) return;
    main.replaceChildren(view); view.dispatchEvent(new Event("ready")); main.focus({ preventScroll: true }); scrollTo(0, 0);
  } catch (e) {
    if (mine === token) main.replaceChildren(h("div", { class: "page" }, h("div", { class: "note err stack" }, h("h2", {}, "This page could not open"), h("p", {}, e.message), h("div", { class: "row" }, btn("Try again", route), h("a", { class: "btn", href: "#/" }, "Home")))));
  }
}
addEventListener("hashchange", route);
addEventListener("DOMContentLoaded", route);

// ---------- home
async function home() {
  document.title = "Grounded Studio";
  const [d, st, clips] = await Promise.all([get("/home"), get("/status"), get("/assets")]);
  const outside = h("p", {}); get("/providers").then(p => outside.replaceChildren(`${p.connections.length ? `${plural(p.connections.length, "provider")} connected` : "No outside provider is connected"}. ${p.limits?.paid_work === "on" ? `Paid work is on, with ${usd(p.limits.left)} left right now.` : "Paid work is off."} `, h("a", { href: "#/providers" }, "Open Providers")), e => outside.textContent = e.message);
  const box = h("div", { class: "stack" });
  const jobs = async () => {
    const now = await get("/home");
    box.replaceChildren(...now.active.map(j => h("div", { class: "note stack" }, h("div", { class: "row between" }, h("strong", {}, `Rendering ${j.name}`), btn("Cancel", async () => { await send("DELETE", `/jobs/${j.id}`); jobs(); }, "plain")), progress(j))));
    if (!now.active.length && box.dataset.busy) route();
    if (now.active.length) { box.dataset.busy = 1; const t = setTimeout(guard(jobs), 1000); onLeave(() => clearTimeout(t)); }
  };
  if (d.active.length) jobs();
  return h("div", { class: "page" },
    h("div", { class: "hero" }, h("div", {}, h("h1", {}, d.projects.length ? "Keep making" : "Make your first ad"), h("p", { class: "dim" }, "Write a brief, pick an opening, and export a finished video with narration and captions. It all runs on this computer.")),
      h("a", { class: "btn key", href: "#/new" }, "Create an ad")),
    st.problems.map(p => h("div", { class: "note err" }, h("strong", {}, p.text), " ", p.fix)), box,
    d.failed.map(j => h("div", { class: "note err row between" }, h("div", {}, h("strong", {}, `${j.name} did not finish. `), j.error), h("div", { class: "row" }, btn("Try again", async () => { await send("POST", `/projects/${j.project_id}/render`, { quality: j.quality, aspect: j.aspect }); route(); }), h("a", { class: "btn", href: `#/p/${j.project_id}` }, "Open project")))),
    d.projects.length > 0 && h("section", { class: "stack" }, h("h2", {}, "Projects"), h("div", { class: "grid" }, d.projects.map(p =>
      h("a", { class: "card", href: `#/p/${p.id}` }, h("div", { class: "pic" }, p.last_export ? h("img", { src: `/api/studio/exports/${p.last_export.id}/thumbnail.jpg`, alt: "", loading: "lazy" }) : "No preview yet"), h("strong", {}, p.name), h("span", { class: "dim small" }, `${p.brand}, ${p.aspect}, ${ago(p.updated)}`))))),
    d.recent_exports.length > 0 && h("section", { class: "stack" }, h("h2", {}, "Finished videos"), d.recent_exports.map(e => h("div", { class: "ver" }, h("div", {}, h("strong", {}, e.name), h("div", { class: "dim small" }, `${e.aspect}, ${ago(e.created)}`)), h("a", { class: "btn", href: `/api/studio/exports/${e.id}/video.mp4?download=true`, "aria-label": `Download ${e.name}` }, "Download")))),
    h("section", { class: "stack" }, h("h2", {}, "This studio"), h("p", {}, `${st.provider.name} is ${st.provider.state}. Videos made here are free.`), outside, h("p", { class: "dim small" }, `${st.free_gb} GB free. Projects are kept in ${st.data_dir}.`)),
    clips.length > 0 && h("details", {}, h("summary", {}, `Your footage (${clips.length})`), clips.map(a => h("div", { class: "ver" }, h("div", {}, h("strong", {}, a.name), h("div", { class: "dim small" }, `${a.probe.duration.toFixed(1)} s, ${options.rights[a.rights]}`)), btn("Delete", async () => { if (await ask(`Delete ${a.name}?`, "The file will be removed from this computer's studio. This cannot be undone.", "Delete", true)) { await send("DELETE", `/assets/${a.id}`); route(); } }, "plain", { "aria-label": `Delete ${a.name}` })))),
    d.archived.length > 0 && h("details", {}, h("summary", {}, `Archived projects (${d.archived.length})`), d.archived.map(p => h("div", { class: "ver" }, h("span", {}, p.name), h("div", { class: "row" }, btn("Bring back", async () => { await send("POST", `/projects/${p.id}/unarchive`); route(); }), btn("Delete forever", async () => { if (await ask("Delete this project forever?", `${p.name}, its versions and its exported videos will be removed. This cannot be undone. Uploaded footage stays.`, "Delete forever", true)) { await send("DELETE", `/projects/${p.id}`); route(); } }, "bad"))))));
}
const progress = j => h("div", { class: "stack", style: "gap:6px" }, h("div", { class: "bar", role: "progressbar", "aria-label": "Render progress", "aria-valuenow": j.done, "aria-valuemax": j.total || 1 }, h("i", { style: `width:${j.total ? Math.max(4, 100 * j.done / j.total) : 4}%` })), h("span", { class: "small dim" }, j.total ? `${j.detail}. ${j.done} of ${plural(j.total, "shot")} ready.` : j.detail));

// ---------- footage
async function upload(file, rights, concept, tell) {
  const u = await send("POST", "/uploads", { name: file.name, size: file.size, rights, concept });
  let at = 0, tries = 0;
  while (at < file.size) {
    try { at = (await (await api("PUT", `/uploads/${u.id}?offset=${at}`, file.slice(at, at + u.chunk), true)).json()).received; tries = 0; }
    catch (e) { if (++tries > 4 || (e.status && e.status !== 409)) throw e; await new Promise(r => setTimeout(r, 600 * tries)); at = (await get(`/uploads/${u.id}`)).received; }
    tell(`Uploading, ${Math.round(100 * at / file.size)}%`);
  }
  tell("Checking the file");
  return send("POST", `/uploads/${u.id}/finish`);
}
function uploader(done) {
  const state = h("p", { class: "small dim", role: "status" }), file = h("input", { type: "file", accept: "video/*" }), rights = select("", { "": "Choose one", ...Object.fromEntries(Object.entries(options.rights).filter(([k]) => k !== "synthetic")) }, () => {}), concept = h("input", { type: "checkbox" });
  return h("div", { class: "stack" }, field("Video file", file), field("Your rights to it", rights), h("label", { class: "check" }, concept, "This shows a concept, not the live product"),
    btn("Upload", async e => {
      if (!file.files[0]) return toast("Choose a video file first."); if (!rights.value) return toast("Say what rights you have to this video.");
      e.target.disabled = true;
      try { const a = await upload(file.files[0], rights.value, concept.checked, t => state.textContent = t); state.textContent = `${a.name} is ready.`; await done(a); } catch (x) { state.textContent = ""; throw x; } finally { e.target.disabled = false; }
    }), state);
}

// ---------- create an ad
async function newAd() {
  document.title = "Create an ad";
  const assets = await get("/assets");
  const v = { brand: "popmiles", channel: "instagram_reels", footage: assets.some(a => a.rights !== "synthetic") ? "mine" : "sample", asset: "" };
  const name = h("input", { type: "text", maxlength: 120, required: true, value: "" }), aud = h("input", { type: "text", maxlength: 160 }), pain = h("textarea", { maxlength: 400 }), message = h("textarea", { maxlength: 400, required: true }), assumes = h("input", { type: "text", maxlength: 400 }), reality = h("input", { type: "text", maxlength: 400 }), promise = h("textarea", { maxlength: 400 }), cta = h("input", { type: "text", maxlength: 40 }),
    dur = h("input", { type: "number", min: 6, max: 120, value: 25 }), budget = h("input", { type: "number", min: 0, step: "0.01", value: 0 }), bname = h("input", { type: "text", maxlength: 60 }), accent = h("input", { type: "color", value: "#2456a6" });
  let suggested = ""; bname.addEventListener("change", () => { if (name.value === suggested) name.value = suggested = `${bname.value.trim() || "My"} launch ad`; });
  const note = h("div"), custom = h("div", { class: "two" }, field("Brand name", bname), field("Main colour", accent)), mine = h("div", { class: "stack" });
  const fill = () => {
    const k = options.brands.find(b => b.id === v.brand);
    custom.hidden = v.brand !== "custom"; custom.style.display = custom.hidden ? "none" : "";
    if (!name.value.trim() || name.value === suggested) name.value = suggested = `${k?.name || bname.value.trim() || "My"} launch ad`;
    aud.value = k?.audience || ""; pain.value = k?.pain || ""; message.value = k?.message || k?.promise || ""; assumes.value = k?.assumes || ""; reality.value = k?.reality || ""; promise.value = k?.promise || ""; cta.value = k?.offer || "";
    note.replaceChildren(h("p", { class: "hint" }, k ? (k.facts.length ? `${plural(k.facts.length, "checked product fact")} will be used. ${k.voice_note || ""}` : `No checked facts are saved for ${k.name} yet, so say what it does below. The studio will not invent claims.`) : "Say what it does below. The studio will not invent claims."));
  };
  const drawMine = list => mine.replaceChildren(list.length ? field("Video", select(v.asset ||= list[0].id, Object.fromEntries(list.map(a => [a.id, `${a.name} (${a.probe.duration.toFixed(1)} s)`])), x => v.asset = x)) : null, h("details", { open: !list.length }, h("summary", {}, "Upload a video"), uploader(async a => { v.asset = a.id; drawMine([a, ...list]); })));
  drawMine(assets.filter(a => a.rights !== "synthetic"));
  const radio = (val, title, text) => h("label", { class: "pick" }, h("input", { type: "radio", name: "footage", value: val, checked: v.footage === val, onchange: () => { v.footage = val; mine.style.display = val === "mine" ? "" : "none"; } }), h("span", {}, h("strong", {}, title), h("span", { class: "dim small" }, text)));
  mine.style.display = v.footage === "mine" ? "" : "none";
  const go = h("button", { class: "btn key" }, "Write three openings"), state = h("p", { class: "dim small", role: "status" });
  const form = h("form", { class: "brief", onsubmit: async e => {
    e.preventDefault(); go.disabled = true;
    try {
      let asset_id, clip_id;
      if (v.footage === "sample") { state.textContent = "Preparing the sample footage."; const s = await send("POST", "/assets/samples"); asset_id = s.screen; clip_id = s.clip; }
      if (v.footage === "mine") { if (!v.asset) throw new Error("Upload a video, or choose another option."); asset_id = v.asset; }
      state.textContent = "Writing openings and shots";
      const p = await send("POST", "/projects", { name: name.value, brand_id: v.brand, brand_name: bname.value, accent: accent.value, brief: { audience: aud.value, pain: pain.value, message: message.value, assumes: assumes.value, reality: reality.value, promise: promise.value, cta: cta.value, channel: v.channel, duration: +dur.value, budget_usd: +budget.value || 0, asset_id, clip_id } });
      location.hash = `#/p/${p.id}/opening`;
    } catch (x) { toast(x.message); state.textContent = ""; } finally { go.disabled = false; }
  } },
    field("Project name", name),
    h("fieldset", {}, h("legend", {}, "Brand"), select(v.brand, { ...Object.fromEntries(options.brands.map(b => [b.id, b.name])), custom: "Another brand" }, x => { v.brand = x; fill(); }, { "aria-label": "Brand" }), custom, note),
    field("What is the one thing people should remember?", message, "Say what the product does for them. Every opening leads here, and the studio warns you if the ad hides it."),
    field("Who is it for?", aud), field("What problem do they have?", pain), field("What do other products assume about them?", assumes, "Leave this empty to open on their problem. For example: Your app works when you are signed in."), field("What is true instead?", reality, "For example: Has anyone tried it signed out?"), field("What does it do for them?", promise, "Only say what is true today."),
    h("div", { class: "two" }, field("Button text", cta), field("Where will it run?", select(v.channel, Object.fromEntries(Object.entries(options.channels).map(([k, c]) => [k, `${c.label} (${c.aspect})`])), x => v.channel = x))),
    h("div", { class: "two" }, field("Length in seconds", dur), field("Budget in dollars", budget, "This version costs $0. Nothing paid is called.")),
    h("fieldset", {}, h("legend", {}, "Footage"), radio("sample", "Use the sample footage", "An original concept app recording and a kitchen clip."), radio("mine", "Use my video", "A screen recording or any clip you have rights to."), radio("none", "No footage", "Type and animation only."), mine),
    h("div", { class: "row" }, go, h("a", { class: "btn plain", href: "#/" }, "Cancel")), state);
  fill();
  return h("div", { class: "page" }, h("h1", {}, "Create an ad"), form);
}

const THINGS = { rack: "Squat rack", chair: "Chair", rice: "Bag of rice", more: "Second bag of rice", clock: "Kitchen timer", barbell: "Barbell", bowl: "Bowl of food", pot: "Cooking pot" };

async function chooseOpening(id) {
  const p = await get(`/projects/${id}`), pf = await send("POST", `/projects/${id}/preflight`, { quality: "draft" });
  document.title = "Choose an opening"; let pick = p.doc.hook_id;
  const pics = p.doc.hooks.map(k => { const img = h("img", { alt: "" }); const doc = clone(p.doc); doc.shots[0] = { ...doc.shots[0], line: k.line, scene: k.scene }; return { k, img, doc }; });
  (async () => { for (const x of pics) { try { const r = await api("POST", "/frame", { doc: x.doc, shot_id: x.doc.shots[0].id, t: 2.6 }); const u = URL.createObjectURL(await r.blob()); onLeave(() => URL.revokeObjectURL(u)); x.img.src = u; } catch { x.img.replaceWith("No picture"); } } })();
  return h("div", { class: "page" }, h("div", { class: "stack" }, h("h1", {}, "Choose an opening"), h("p", { class: "dim" }, "Each one makes a different argument. You can change it later and only the first shot is drawn again.")),
    h("div", { class: "grid", role: "radiogroup", "aria-label": "Opening", style: "grid-template-columns:repeat(auto-fit,minmax(250px,1fr))" }, pics.map(({ k, img }) => h("label", { class: "pick", style: "flex-direction:column" }, h("div", { class: "card", style: "width:100%" }, h("div", { class: "pic" }, img)), h("div", { class: "row", style: "flex-wrap:nowrap;align-items:flex-start" }, h("input", { type: "radio", name: "hook", value: k.id, checked: k.id === pick, onchange: () => pick = k.id }), h("span", {}, h("strong", {}, k.angle), h("span", {}, k.line), h("span", { class: "dim small" }, k.pace + ". " + k.why)))))),
    h("section", { class: "stack" }, h("h2", {}, "The plan"), h("p", {}, `${p.doc.shots.length} shots, about ${Math.round(pf.duration)} seconds. Cost: $${pf.est_cost_usd.toFixed(2)}. First preview in about ${pf.est_seconds} seconds.`), h("ol", {}, p.doc.shots.map((s, i) => h("li", {}, h("strong", {}, s.purpose + ". "), i ? s.line : "Your chosen opening.")))),
    h("div", { class: "row" }, btn("Make the preview", async () => { if (pick !== p.doc.hook_id) await send("POST", `/projects/${id}/opening`, { hook_id: pick, base: p.revision }); await send("POST", `/projects/${id}/render`, { quality: "draft" }); location.hash = `#/p/${id}`; }, "key"), h("a", { class: "btn plain", href: `#/p/${id}` }, "Skip to the editor")));
}

// ---------- workspace
const W = { dirty: false, timer: 0, saving: null,
  async flush() { clearTimeout(this.timer); if (this.saving) await this.saving; if (this.dirty && this.save) { try { await this.save(); } catch (e) { toast(e.message); return ask("Leave without saving?", `${e.message} Your latest change has not been saved.`, "Leave anyway", true).then(ok => { if (ok) this.dirty = false; else history.replaceState(null, "", `#/p/${this.id}`); return ok; }); } } return true; } };
addEventListener("beforeunload", e => { if (W.dirty) e.preventDefault(); });

async function workspace(id) {
  let p = await get(`/projects/${id}`); const assets = await get("/assets"), status = await get("/status");
  let doc = p.doc, sel = doc.shots[0].id, tab = "Shot", undo = [], redo = [], pf = null, job = p.jobs.find(j => ["queued", "running"].includes(j.state)), coalesce = "", aspect = doc.format.aspect, exportPf = null, alive = true, layerId = null, layerT = 1;
  document.title = doc.name; W.id = id; W.dirty = false;
  const name = h("input", { type: "text", value: doc.name, maxlength: 120, "aria-label": "Project name", onchange: e => e.target.value.trim() ? change("Renamed", d => d.name = e.target.value.trim()) : e.target.value = doc.name });
  $("#crumb").append(name);
  const view = h("div", { class: "view" }), strip = h("div", { class: "shots", role: "group", "aria-label": "Shots" }), panel = h("div", { class: "panel", role: "tabpanel", tabindex: 0 }), tabs = h("div", { class: "tabs", role: "tablist", "aria-label": "Editor" }), bar = h("div", { class: "stack", style: "gap:8px" });
  const video = h("video", { playsinline: true, preload: "auto", "aria-label": "Preview" }), still = h("img", { class: "still", alt: "Current shot" }), tag = h("div", { class: "tag" }), guide = h("div", { class: "guide", style: "display:none" });
  const scrub = h("input", { type: "range", min: 0, max: 1, step: 1 / 30, value: 0, "aria-label": "Position" }), time = h("span", { class: "time" }), play = btn("Play", () => toggle(), "", { style: "min-width:84px" });
  const shot = () => doc.shots.find(s => s.id === sel) || doc.shots[0];
  const shown = () => p.exports.find(e => e.quality === "draft" && e.aspect === doc.format.aspect) || p.exports.find(e => e.aspect === doc.format.aspect);
  const changed = () => { const e = p.exports.find(x => x.quality === "draft" && x.aspect === doc.format.aspect), had = new Map(e?.evidence.segments.map(s => [s.shot, s.key])); return new Set((pf?.shots || []).filter(s => had.get(s.id) !== s.key).map(s => s.id)); };
  const stale = () => changed().size > 0 || (pf && shown()?.evidence.mix !== pf.mix) || (pf && shown() && pf.shots.map(s => s.id).join() !== shown().evidence.segments.map(s => s.shot).join());

  // saving
  const say = t => $("#save-state").textContent = t; say("Saved");
  W.save = () => W.saving = (async () => {
    while (W.dirty) {
      W.dirty = false; say("Saving"); const sent = clone(doc);
      try { const r = await send("PUT", `/projects/${id}`, { doc: sent, base: p.revision, note: W.note }); p.revision = r.revision; say("Saved"); }
      catch (e) { W.dirty = true; say("Not saved"); if (e.status === 409) { const newer = await ask("This project changed in another window", "You can load the newer version and lose your last change here, or keep your version as a separate project.", "Load newer version", false, "Keep mine as a copy"); W.dirty = false; if (newer) { route(); return; } const twin = await send("POST", `/projects/${id}/duplicate`); sent.name = `${sent.name} (my copy)`.slice(0, 120); await send("PUT", `/projects/${twin.id}`, { doc: sent, base: twin.revision, note: "Kept from another window" }); location.hash = `#/p/${twin.id}`; return; } throw e; }
    }
  })().finally(() => W.saving = null);
  let checking = false;
  const queue = () => { W.dirty = checking = true; say("Unsaved"); clearTimeout(W.timer); W.timer = setTimeout(guard(async () => { await W.save(); if (alive) await plan(); }), 650); };
  function change(note, fn, key = "", redraw = true) {
    if (!key || key !== coalesce) { undo.push(clone(doc)); if (undo.length > 100) undo.shift(); } coalesce = key; redo = []; W.note = note; fn(doc); queue(); drawStrip(); drawBar(); if (redraw) drawPanel();
  }
  const travel = (from, to, note) => { if (!from.length) return; to.push(clone(doc)); doc = from.pop(); coalesce = ""; W.note = note; name.value = doc.name; aspect = doc.format.aspect; queue(); drawAll(); };
  let planNo = 0, drawNo = 0;
  async function plan() { const n = ++planNo; const r = await send("POST", `/projects/${id}/preflight`, { doc, quality: "draft" }); if (!alive || n !== planNo) return; pf = r; if (!W.dirty) checking = false; drawStrip(); drawBar(); await showStill(); }
  async function showStill() {
    if (!video.paused) return; const n = ++drawNo, here = shot(), ex = shown(); const useStill = !ex || changed().has(here.id) || stale() && !ex.evidence.segments.some(s => s.shot === here.id);
    if (!useStill) { still.style.display = tag.style.display = "none"; return; }
    const info = pf?.shots.find(s => s.id === here.id); const t = tab === "Layers" ? Math.min(layerT, (info?.duration || 60) - .05) : Math.min(2.2, (info?.duration || 3) * .6);
    const r = await api("POST", "/frame", { doc, shot_id: here.id, t }); const u = URL.createObjectURL(await r.blob());
    if (!alive || n !== drawNo) return URL.revokeObjectURL(u); if (still.src) URL.revokeObjectURL(still.src);
    still.src = u; still.style.display = tag.style.display = ""; tag.textContent = ex ? "Changed. Update the preview to play it." : "Still picture. Make a preview to play it.";
  }

  // playing
  const src = () => { const e = shown(), want = e ? `/api/studio/exports/${e.id}/video.mp4` : ""; if (video.getAttribute("src") !== want) { const t = video.currentTime; want ? video.setAttribute("src", want) : video.removeAttribute("src"); if (want) video.currentTime = Math.min(t, e.evidence.duration - .1); } play.disabled = scrub.disabled = !want; scrub.max = e?.evidence.duration || 1; tick(); };
  const tick = () => { const e = shown(); if (document.activeElement !== scrub || !video.paused) scrub.value = video.currentTime; time.textContent = e ? `${clock(video.currentTime)} / ${clock(e.evidence.duration)}` : "0:00.0"; scrub.setAttribute("aria-valuetext", time.textContent); const s = e?.evidence.segments.find(x => video.currentTime >= x.start && video.currentTime < x.start + x.duration); if (s && !video.paused && s.shot !== sel && doc.shots.some(x => x.id === s.shot)) { sel = s.shot; drawStrip(); if (tab === "Shot" && !panel.contains(document.activeElement)) drawPanel(); } };
  const toggle = () => { if (video.paused) { still.style.display = tag.style.display = "none"; return video.play(); } video.pause(); };
  video.onplay = () => play.textContent = "Pause"; video.onpause = () => { play.textContent = "Play"; }; video.ontimeupdate = tick; video.onclick = guard(toggle); video.onerror = () => video.getAttribute("src") && toast("The preview could not be played. Update the preview to make a new one.");
  let raf; (function loop() { if (!video.paused) tick(); raf = requestAnimationFrame(loop); })();
  scrub.oninput = () => { video.pause(); still.style.display = tag.style.display = "none"; video.currentTime = +scrub.value; time.textContent = `${clock(+scrub.value)} / ${clock(+scrub.max)}`; const s = shown()?.evidence.segments.find(x => +scrub.value >= x.start && +scrub.value < x.start + x.duration); if (s && s.shot !== sel && doc.shots.some(x => x.id === s.shot)) { sel = s.shot; drawStrip(); if (tab === "Shot") drawPanel(); } };
  const choose = guard(async sid => { sel = sid; coalesce = ""; video.pause(); const seg = shown()?.evidence.segments.find(s => s.shot === sid); if (seg) video.currentTime = seg.start + Math.min(1.2, seg.duration * .5); if (tab !== "Layers") tab = "Shot"; layerT = Math.min(layerT, seg?.duration || layerT); drawTabs(); drawGuide(); drawStrip(); drawPanel(); await showStill(); });

  // rendering
  async function render(quality, asp) { await W.flush(); job = await send("POST", `/projects/${id}/render`, { quality, aspect: asp }); drawBar(); if (tab === "Export") drawPanel(); watch(); }
  let watching = false;
  const watch = guard(async () => {
    if (watching) return; watching = true;
    try { while (alive && job && ["queued", "running"].includes(job.state)) { await new Promise(r => setTimeout(r, 600)); if (!alive) return; try { job = await get(`/jobs/${job.id}`); } catch (e) { if (!e.offline) throw e; say("Studio not answering"); continue; } drawBar(); } } finally { watching = false; }
    if (!alive || !job) return; const fresh = await get(`/projects/${id}`); p.exports = fresh.exports; p.versions = fresh.versions; const was = job; job = null;
    if (was.state === "completed") { toast(was.quality === "final" ? "Your video is ready to download." : "Preview updated."); video.currentTime = 0; }
    else if (was.state === "failed") job = was; src(); await plan(); drawPanel();
  });

  function drawBar() {
    const busy = job && ["queued", "running"].includes(job.state), n = changed().size, ex = shown();
    swap(bar, [h("div", { class: "row between" },
      h("div", { class: "row" }, btn("Undo", () => travel(undo, redo, "Undid a change"), "", { disabled: !undo.length }), btn("Redo", () => travel(redo, undo, "Redid a change"), "", { disabled: !redo.length }), btn("Add a shot", () => { const s = { id: "shot_" + Math.random().toString(36).slice(2, 10), purpose: "Show", line: "Say one clear thing here.", scene: { type: "kinetic", tone: "light" }, hold: 2, locked: false, enter: "cut", leave: "cut", source: "" }; change("Added a shot", d => d.shots.splice(d.shots.findIndex(x => x.id === sel) + 1, 0, s)); choose(s.id); })),
      busy ? btn("Cancel render", async () => { job = await send("DELETE", `/jobs/${job.id}`); }) : h("div", { class: "row" }, h("span", { class: "small dim" }, !pf || checking ? "Checking what changed" : n ? `${n} of ${plural(doc.shots.length, "shot")} changed. About ${pf.est_seconds} s, $${pf.est_cost_usd.toFixed(2)}.` : stale() && ex ? "Order or sound changed. A few seconds to update." : ex ? "Preview is up to date." : ""), btn(ex ? "Update preview" : "Make preview", () => render("draft"), checking || stale() || !ex ? "key" : "", { disabled: !pf || checking || (!!ex && !stale()) }))),
      busy && progress(job), job?.state === "failed" && h("div", { class: "note err row between" }, h("span", {}, job.error), btn("Try again", () => render(job.quality, job.aspect)))].filter(Boolean));
  }
  function drawStrip() {
    const dirty = pf ? changed() : new Set(), left = strip.scrollLeft;
    swap(strip, doc.shots.map((s, i) => { const d = pf?.shots.find(x => x.id === s.id)?.duration; return h("button", { type: "button", class: "shot" + (dirty.has(s.id) ? " dirty" : ""), style: `--d:${(d || 3) * 34}`, "aria-pressed": String(s.id === sel), onclick: () => choose(s.id), "aria-label": `Shot ${i + 1}, ${s.purpose}${dirty.has(s.id) ? ", changed since the preview" : ""}. ${s.line}` }, h("b", {}, `${i + 1}. ${s.purpose}${d ? ` · ${d.toFixed(1)} s` : ""}`), h("span", {}, s.line || "No narration")); }));
    strip.scrollLeft = left;
  }
  const names = ["Shot", "Layers", "Script", "Sound", "Look", "Helpers", "Versions", "Export"];
  function drawTabs() { tabs.replaceChildren(...names.map(n => h("button", { type: "button", role: "tab", "aria-selected": String(n === tab), tabindex: n === tab ? 0 : -1, onclick: () => { tab = n; drawTabs(); drawPanel(); drawGuide(); if (n === "Layers") { video.pause(); guard(showStill)(); } if (n === "Export") loadExport(); if (n === "Versions") guard(async () => { await W.flush(); p.versions = (await get(`/projects/${id}`)).versions; if (tab === "Versions") drawPanel(); })(); }, onkeydown: e => { const k = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (k) { const t = names[(names.indexOf(n) + k + names.length) % names.length]; [...tabs.children][names.indexOf(t)].click(); tabs.querySelector("[aria-selected=true]").focus(); } } }, n))); panel.setAttribute("aria-label", tab); }
  const loadExport = guard(async () => { exportPf = null; const a = aspect; await W.flush(); const r = await send("POST", `/projects/${id}/preflight`, { doc, quality: "final", aspect: a }); if (alive && a === aspect) { exportPf = r; if (tab === "Export") drawPanel(); } });
  const text = (v, set, props = {}) => h(props.rows ? "textarea" : "input", { type: props.rows ? undefined : "text", value: v || "", oninput: e => set(e.target.value), ...props });
  const num = (v, set, props) => h("input", { type: "number", value: v, onchange: e => { const n = Math.min(+props.max, Math.max(+props.min, +e.target.value || 0)); e.target.value = n; set(n); }, ...props });
  const edit = (note, key, fn) => val => change(note, d => fn(d.shots.find(s => s.id === sel), val, d), key + sel, false);

  let helpers;
  const panels = {
    Helpers() {
      return [helpers ||= helpersPanel({ doc: () => doc, pf: () => pf, sel: () => sel, exports: () => p.exports, addAsset: a => assets.unshift(a),
        accept: (made, note, entry) => change(note, d => { Object.keys(d).forEach(k => delete d[k]); Object.assign(d, made, { helpers: [...(made.helpers || []), entry].slice(-200) }); if (!d.shots.some(s => s.id === sel)) sel = d.shots[0].id; }) })];
    },
    Shot() {
      const s = shot(), i = doc.shots.indexOf(s), sc = s.scene, L = s.locked, lib = Object.fromEntries(assets.map(a => [a.id, a.name]));
      const kinds = { kinetic: "Words on screen", objects: "Things that drop in", character: "Animated person", ...(assets.length ? { screen: "Screen recording in a phone", footage: "Full-frame video" } : {}), reveal: "Logo and name", chart: "Chart with its source", endcard: "End card" };
      const swap = type => change("Replaced a shot", () => { const keep = { type }; if (sc.label && !["kinetic", "objects", "reveal", "endcard"].includes(type)) keep.label = sc.label; if (["screen", "footage"].includes(type)) keep.asset = sc.asset || assets[0].id; if (type === "character") keep.action = "squat"; if (type === "objects") Object.assign(keep, { objects: ["chair"], tone: sc.tone || "light" }); if (type === "chart") Object.assign(keep, { label: sc.label || s.line.slice(0, 160), bars: [{ label: "Example, replace this", value: 50 }], unit: "%", text: "Say where this figure comes from" }); if (type === "reveal") keep.text = doc.brand.descriptor || ""; if (type === "endcard") Object.assign(keep, { headline: doc.brand.tagline || doc.brand.name, cta: doc.brand.offer || "" }); s.scene = keep; });
      const move = by => change("Moved a shot", d => { const [x] = d.shots.splice(i, 1); d.shots.splice(i + by, 0, x); });
      const sceneEdit = (note, key, f) => edit(note, key, (x, v) => { x.scene[f] = v; });
      return [h("div", { class: "row between" }, h("h2", {}, `Shot ${i + 1}: ${s.purpose}`), h("label", { class: "check" }, h("input", { type: "checkbox", checked: L, onchange: e => change(e.target.checked ? "Locked a shot" : "Unlocked a shot", () => s.locked = e.target.checked) }), "Locked")),
        L && h("p", { class: "hint" }, "This shot is locked. Unlock it to make changes."),
        h("fieldset", { disabled: L, style: "gap:18px" },
          field("Narration", text(s.line, edit("Changed a line", "line", (x, v) => x.line = v), { rows: 3, maxlength: 400 }), "Captions follow this text."),
          s.source && h("p", { class: "hint" }, `Claim source: ${s.source}`),
          (pf?.warnings || []).filter(w => w.shot === s.id).map(w => h("div", { class: "note err" }, w.text)),
          field("Picture", select(sc.type, kinds, swap)),
          ["screen", "footage"].includes(sc.type) && [field("Video", select(sc.asset, lib, v => change("Replaced footage", () => { s.scene.asset = v; delete s.scene.trim_in; }))), h("div", { class: "two" }, field("Start at (s)", num(sc.trim_in || 0, sceneEdit("Trimmed a shot", "trim", "trim_in"), { min: 0, max: assets.find(a => a.id === sc.asset)?.probe.duration || 3600, step: .1 })), field("Speed", num(sc.speed || 1, sceneEdit("Changed speed", "speed", "speed"), { min: .25, max: 4, step: .05 })))],
          ["screen", "footage"].includes(sc.type) && assets.find(a => a.id === sc.asset)?.probe.audio && field("Sound from this video", h("input", { type: "range", min: 0, max: 1, step: .05, value: sc.volume || 0, oninput: e => sceneEdit("Changed footage sound", "vol", "volume")(+e.target.value) }), "It dips under the narration."),
          sc.type === "footage" && [field("Closer", h("input", { type: "range", min: 1, max: 3, step: .05, value: sc.closer || 1, oninput: e => edit("Changed the crop", "closer", x => { const v = +e.target.value; if (v > 1) x.scene.closer = v; else delete x.scene.closer; })() }), "Crops in, so you can move a person aside and put your app next to them."), field("Crop left to right", h("input", { type: "range", min: 0, max: 1, step: .01, value: sc.focus?.[0] ?? .5, oninput: e => edit("Moved the crop", "fx", x => x.scene.focus = [+e.target.value, x.scene.focus?.[1] ?? .5])() })), field("Crop top to bottom", h("input", { type: "range", min: 0, max: 1, step: .01, value: sc.focus?.[1] ?? .5, oninput: e => edit("Moved the crop", "fy", x => x.scene.focus = [x.scene.focus?.[0] ?? .5, +e.target.value])() }))],
          sc.type === "character" && field("Movement", select(sc.action, { squat: "Squatting with a bag of rice", walk: "Walking outside", carry: "Carrying a bag of rice home", stir: "Cooking" }, v => change("Changed the movement", () => s.scene.action = v))),
          sc.type === "objects" && h("fieldset", {}, h("legend", {}, "What drops in"), h("p", { class: "hint" }, "Choose up to three. Each one lands when the narration says its name."), h("div", { class: "row" }, Object.entries(THINGS).map(([k, label]) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: sc.objects.includes(k), disabled: sc.objects.includes(k) ? sc.objects.length === 1 : sc.objects.length === 3, onchange: e => change("Changed what drops in", () => s.scene.objects = e.target.checked ? [...sc.objects, k] : sc.objects.filter(x => x !== k)) }), label)))),
          ["kinetic", "objects"].includes(sc.type) && field("Background", select(sc.tone || "dark", { dark: "Dark", light: "Light" }, v => change("Changed the background", () => s.scene.tone = v))),
          ["screen", "footage", "character"].includes(sc.type) && field("Headline", text(sc.label, sceneEdit("Changed a headline", "label", "label"), { maxlength: 160 })),
          sc.type === "chart" && h("fieldset", {}, h("legend", {}, "Figures"), sc.bars.map((b, n) => h("div", { class: "two" },
            field("What it is", h("input", { type: "text", value: b.label, maxlength: 60, onchange: e => e.target.value.trim() && change("Changed a figure", () => sc.bars[n].label = e.target.value) })),
            field("Figure", h("input", { type: "number", value: b.value, min: 0, step: "any", onchange: e => e.target.value !== "" && change("Changed a figure", () => sc.bars[n].value = +e.target.value) })))),
            h("div", { class: "row" }, sc.bars.length < 5 && btn("Add a bar", () => change("Added a bar", () => sc.bars.push({ label: "New bar", value: 0 }))), sc.bars.length > 1 && btn("Remove the last bar", () => change("Removed a bar", () => sc.bars.pop()), "plain"))),
          sc.type === "chart" && field("Unit", text(sc.unit || "", sceneEdit("Changed the unit", "unit", "unit"), { maxlength: 8 })),
          sc.type === "chart" && field("Where the figures come from", h("input", { type: "text", value: sc.text, maxlength: 160, onchange: e => e.target.value.trim() ? change("Changed the source", () => sc.text = e.target.value) : toast("A chart needs a source.") })),
          sc.type === "reveal" && field("Small text", text(sc.text, sceneEdit("Changed text", "text", "text"), { maxlength: 160 })),
          sc.type === "endcard" && [field("Headline", text(sc.headline, sceneEdit("Changed a headline", "hl", "headline"), { maxlength: 160 })), field("Button text", text(sc.cta, sceneEdit("Changed the button", "cta", "cta"), { maxlength: 40 })), field("Small print", text(sc.disclaimer, sceneEdit("Changed the small print", "dis", "disclaimer"), { maxlength: 160 }))],
          h("div", { class: "two" }, field("Shortest length (s)", num(s.hold, edit("Changed the length", "hold", (x, v) => x.hold = v), { min: .5, max: 60, step: .1 })), field("Ends with", select(s.leave, { cut: "Cut", wipe: "Wipe", fade: "Fade through dark" }, v => change("Changed a transition", d => { s.leave = v; if (d.shots[i + 1]) d.shots[i + 1].enter = v; }), { disabled: L || i === doc.shots.length - 1 }))),
          h("div", { class: "row" }, btn("Move earlier", () => move(-1), "", { disabled: L || !i }), btn("Move later", () => move(1), "", { disabled: L || i === doc.shots.length - 1 }),
            btn("Split", () => { const words = s.line.split(/\s+/); if (words.length < 2) return toast("This line is too short to split."); const mid = words.findIndex((w, k) => k >= Math.floor(words.length / 2) - 1 && k < words.length - 1 && /[.,?!]$/.test(w)), cut = mid > 0 ? mid + 1 : Math.ceil(words.length / 2), len = pf?.shots.find(x => x.id === s.id)?.duration || s.hold; change("Split a shot", d => { const b = clone(s); b.id = "shot_" + Math.random().toString(36).slice(2, 10); b.line = words.slice(cut).join(" "); s.line = words.slice(0, cut).join(" "); b.enter = "cut"; s.leave = "cut"; b.hold = s.hold = Math.max(.5, +(s.hold / 2).toFixed(1)); if (b.scene.asset) b.scene.trim_in = +((s.scene.trim_in || 0) + len * cut / words.length * (s.scene.speed || 1)).toFixed(2); d.shots.splice(i + 1, 0, b); }); }),
            btn("Copy shot", () => change("Copied a shot", d => { const b = clone(s); b.id = "shot_" + Math.random().toString(36).slice(2, 10); d.shots.splice(i + 1, 0, b); })),
            btn("Remove", () => { change("Removed a shot", d => d.shots.splice(i, 1)); choose((doc.shots[i] || doc.shots[i - 1]).id); }, "bad", { disabled: L || doc.shots.length === 1 }))),
        h("details", {}, h("summary", {}, "Upload another video"), uploader(async a => { assets.unshift(a); drawPanel(); }))];
    },
    Layers() {
      const s = shot(), list = s.layers || [], L = s.locked, d = pf?.shots.find(x => x.id === s.id)?.duration || s.hold, sec = Math.ceil(d * 10) / 10;
      const lay = list.find(x => x.id === layerId) || (layerId = list[0]?.id, list[0]);
      const label = x => ({ text: `Text: ${x.text || "empty"}`, arrow: "Arrow", box: "Box", logo: "Logo", blur: "Blur", screen: "App screen" })[x.kind];
      const on = (note, key, f) => val => change(note, () => { const x = shot().layers.find(y => y.id === lay.id); f(x, val); }, key + lay.id, false);
      const slide = (name, v, min, max, step, note, f) => field(name, h("input", { type: "range", min, max, step, value: v, oninput: e => on(note, name, f)(+e.target.value) }));
      const add = kind => { const base = { text: { text: "Say it here", y: .3, size: .6 }, arrow: { y: .45, size: .3, rotate: 30 }, box: { y: .45, height: .1 }, logo: { x: .85, y: .2, size: .15 }, blur: { y: .45, height: .08 }, screen: { x: .74, y: .36, size: .4, enter: "rise" } }[kind]; if (kind === "screen") { const a = assets.find(x => x.id !== s.scene.asset && !list.some(y => y.asset === x.id)); if (!a) return toast("Upload a recording of your app first."); base.asset = a.id; } if (kind === "logo" && !doc.brand.logo) return toast("This brand has no logo in the studio yet."); layerId = "lay_" + Math.random().toString(36).slice(2, 10); change("Added a layer", () => (shot().layers ||= []).push({ id: layerId, kind, ...base })); drawGuide(); };
      const shift = by => change("Reordered layers", () => { const a = shot().layers, i = a.findIndex(x => x.id === lay.id); const [x] = a.splice(i, 1); a.splice(i + by, 0, x); });
      const cues = s.cues && pf?.shots.find(x => x.id === s.id)?.timing === "yours", info = pf?.shots.find(x => x.id === s.id);
      return [h("h2", {}, `Layers on shot ${doc.shots.indexOf(s) + 1}`), L && h("p", { class: "hint" }, "This shot is locked. Unlock it to make changes."),
        h("fieldset", { disabled: L, style: "gap:18px" },
          h("div", { class: "row" }, Object.entries({ text: "Text", arrow: "Arrow", box: "Box", logo: "Logo", blur: "Blur", screen: "App screen" }).map(([k, v]) => btn(`Add ${v.toLowerCase()}`, () => add(k), "", { disabled: L || list.length >= 20 }))),
          field(`Look at second ${layerT.toFixed(1)} of ${sec.toFixed(1)}`, h("input", { type: "range", min: 0, max: sec, step: .1, value: Math.min(layerT, sec), oninput: e => { layerT = +e.target.value; e.target.parentNode.firstChild.textContent = `Look at second ${layerT.toFixed(1)} of ${sec.toFixed(1)}`; drawGuide(); later(); } })),
          !list.length && h("p", { class: "hint" }, "Nothing on top of this shot yet. Layers can move, and blur hides anything private in a recording."),
          list.length > 0 && h("div", { class: "stack", style: "gap:8px" }, list.map(x => h("button", { type: "button", class: "btn", style: "justify-content:flex-start;text-align:left", "aria-pressed": String(x.id === lay?.id), onclick: () => { layerId = x.id; coalesce = ""; drawPanel(); drawGuide(); } }, label(x)))),
          lay && [lay.kind === "text" && [field("Text", text(lay.text, on("Changed layer text", "lt", (x, v) => x.text = v), { maxlength: 160 })), field("Background", select(lay.style || "plate", { plate: "Light plate", accent: "Colour plate", plain: "None" }, v => on("Changed a layer", "ls", x => x.style = v)()))],
            lay.kind === "screen" && [field("Video", select(lay.asset, Object.fromEntries(assets.map(a => [a.id, a.name])), v => { if (s.scene.asset === v || list.some(x => x.id !== lay.id && x.asset === v)) { toast("This shot already shows that video."); return drawPanel(); } on("Changed an app screen", "lv", x => { x.asset = v; delete x.trim_in; })(); })), field("Start the video at (s)", num(lay.trim_in || 0, on("Trimmed an app screen", "lt", (x, v) => x.trim_in = v), { min: 0, max: 36000, step: .1 }))],
            lay.kind === "box" && h("label", { class: "check" }, h("input", { type: "checkbox", checked: lay.style === "accent", onchange: e => on("Changed a layer", "lf", (x, v) => x.style = v ? "accent" : "plate")(e.target.checked) }), "Filled in"),
            ["text", "arrow", "box"].includes(lay.kind) && field("Colour", h("input", { type: "color", value: lay.color || (lay.style === "plain" ? doc.brand.palette.paper : doc.brand.palette.accent), onchange: e => on("Changed a layer colour", "lc", (x, v) => x.color = v)(e.target.value) })),
            h("p", { class: "hint" }, "Drag the layer on the picture to move it, or use the sliders."),
            slide("Left to right", lay.x ?? .5, 0, 1, .005, "Moved a layer", (x, v) => { x.x = v; drawGuide(); }), slide("Top to bottom", lay.y ?? .5, 0, 1, .005, "Moved a layer", (x, v) => { x.y = v; drawGuide(); }), slide("Width", lay.size ?? .5, .04, 1.2, .01, "Resized a layer", (x, v) => { x.size = v; drawGuide(); }),
            ["box", "blur"].includes(lay.kind) && slide("Height", lay.height ?? .1, .01, 1, .005, "Resized a layer", (x, v) => { x.height = v; drawGuide(); }),
            ["box", "blur"].includes(lay.kind) && field("Shape", select(lay.shape || "rect", { rect: "Rectangle", oval: "Oval", free: "Draw my own" }, v => { if (v === "free") { startShape(); drawGuide(); drawPanel(); return; } drawing = null; on("Changed a layer's shape", "lq", x => { delete x.points; v === "rect" ? delete x.shape : x.shape = v; })(); drawGuide(); drawPanel(); })),
            drawing && h("div", { class: "note stack" }, h("p", {}, "Click around the edge of the area on the picture, then choose Finish. You need at least three points."), h("div", { class: "row" }, btn("Finish shape", finishShape, "key"), btn("Cancel drawing", () => { drawing = null; drawGuide(); drawPanel(); }))),
            lay.shape === "free" && !drawing && btn("Draw it again", () => { startShape(); drawGuide(); drawPanel(); }),
            slide("Tilt", lay.rotate || 0, -180, 180, 1, "Tilted a layer", (x, v) => x.rotate = v), lay.kind !== "blur" && slide("Opacity", lay.opacity ?? 1, 0, 1, .05, "Changed opacity", (x, v) => x.opacity = v),
            h("div", { class: "two" }, field("Appears at (s)", num(lay.start || 0, on("Changed when a layer appears", "la", (x, v) => { x.start = Math.min(v, (x.end ?? 60) - .1); x.keys = (x.keys || []).filter(k => k.at >= x.start); }), { min: 0, max: 59, step: .1 })), field("Leaves at (s)", num(lay.end ?? sec, on("Changed when a layer leaves", "lz", (x, v) => { if (v >= sec) delete x.end; else x.end = Math.max(v, (x.start || 0) + .1); }), { min: .1, max: 60, step: .1 }))),
            lay.kind !== "blur" && field("Arrives by", select(lay.enter || "fade", { fade: "Fading in", rise: "Rising", pop: "Popping", none: "Just appearing" }, v => on("Changed a layer", "le", x => x.enter = v)())),
            h("h3", {}, "Moves"), h("p", { class: "hint" }, "Pick a second above, then add a move. The layer glides there by that time."),
            (lay.keys || []).map((k, i) => { const key = (f, v) => on("Changed a move", `k${i}${f}`, x => { x.keys[i][f] = v; x.keys.sort((a, b) => a.at - b.at); drawGuide(); })(); return h("fieldset", { class: "two", style: "gap:12px" }, h("legend", {}, `By ${k.at.toFixed(1)} s`), field("Left to right %", num(Math.round((k.x ?? lay.x ?? .5) * 100), v => key("x", v / 100), { min: -50, max: 150, step: 1 })), field("Top to bottom %", num(Math.round((k.y ?? lay.y ?? .5) * 100), v => key("y", v / 100), { min: -50, max: 150, step: 1 })), field("Width %", num(Math.round((k.size ?? lay.size ?? .5) * 100), v => key("size", v / 100), { min: 4, max: 200, step: 1 })), field("Opacity %", num(Math.round((k.opacity ?? lay.opacity ?? 1) * 100), v => key("opacity", v / 100), { min: 0, max: 100, step: 5 })), btn("Remove move", () => change("Removed a move", () => shot().layers.find(y => y.id === lay.id).keys.splice(i, 1)), "", { disabled: L })); }),
            btn(`Add a move at ${layerT.toFixed(1)} s`, () => { if (layerT <= (lay.start || 0)) return toast("Pick a second after the layer appears."); if ((lay.keys || []).some(k => Math.abs(k.at - layerT) < .05)) return toast("There is already a move at that second."); change("Added a move", () => { const x = shot().layers.find(y => y.id === lay.id); x.keys = [...(x.keys || []), { at: +layerT.toFixed(2), x: Math.min(1, (x.x ?? .5) + .15), y: x.y ?? .5 }].sort((a, b) => a.at - b.at); }); drawGuide(); }, "", { disabled: L || (lay.keys || []).length >= 12 }),
            h("div", { class: "row" }, btn("Bring forward", () => shift(1), "", { disabled: L || list.at(-1) === lay }), btn("Send back", () => shift(-1), "", { disabled: L || list[0] === lay }), btn("Remove layer", () => { change("Removed a layer", () => { const x = shot(); x.layers = x.layers.filter(y => y.id !== lay.id); if (!x.layers.length) delete x.layers; }); drawGuide(); }, "bad", { disabled: L }))],
          h("h2", {}, "Caption timing"), h("p", { class: "hint" }, cues ? "You timed these words yourself." : info?.timing === "exact" ? "Measured from the narration. Change a word or its time if it is off." : "Estimated. Adjust the times if they look off."),
          info?.words?.length > 0 && h("details", {}, h("summary", {}, `Edit ${plural(info.words.length, "word")}`), h("div", { class: "stack", style: "gap:8px;padding-top:12px" }, info.words.map((w, i) => { const set = (f, v) => change("Changed caption timing", () => { const words = clone(info.words).map(x => ({ word: x.word, start: x.start, end: x.end })); words[i][f] = v; for (let j = i; j < words.length; j++) { if (j && words[j].start < words[j - 1].start) words[j].start = words[j - 1].start; if (words[j].end <= words[j].start) words[j].end = +(words[j].start + .05).toFixed(3); } shot().cues = { take: info.take, words }; info.words = words; }, "", false); return h("div", { class: "cue" }, h("input", { type: "text", value: w.word, maxlength: 60, "aria-label": `Word ${i + 1}`, onchange: e => { const v = e.target.value.trim().replace(/\s+/g, "-"); if (v) set("word", v); e.target.value = v || w.word; } }), h("input", { type: "number", value: w.start.toFixed(2), min: 0, max: d, step: .05, "aria-label": `${w.word} starts at, seconds`, onchange: e => set("start", Math.max(0, Math.min(d - .05, +e.target.value || 0))) }), h("input", { type: "number", value: w.end.toFixed(2), min: 0, max: d, step: .05, "aria-label": `${w.word} ends at, seconds`, onchange: e => set("end", Math.max(.05, Math.min(d, +e.target.value || 0))) })); }))),
          s.cues && btn("Go back to measured timing", () => change("Reset caption timing", () => delete shot().cues), "", { disabled: L }))];
    },
    Script() {
      return [h("fieldset", {}, h("legend", {}, "Opening"), doc.hooks.map(k => h("label", { class: "pick" }, h("input", { type: "radio", name: "hook", checked: k.id === doc.hook_id, disabled: doc.shots[0].locked, onchange: () => { change("Changed the opening", d => { d.hook_id = k.id; d.shots[0].line = k.line; d.shots[0].scene = clone(k.scene); }); sel = doc.shots[0].id; drawStrip(); } }), h("span", {}, h("strong", {}, k.angle), h("span", { class: "small" }, k.line))))),
        h("h2", {}, "Every line"), doc.shots.map((s, i) => field(`${i + 1}. ${s.purpose}`, h("textarea", { rows: 2, maxlength: 400, disabled: s.locked, value: s.line, oninput: e => change("Changed a line", () => s.line = e.target.value, "script" + s.id, false) })))];
    },
    Sound() {
      const v = doc.voice, m = doc.music, pairs = Object.entries(doc.brand.pronounce || {});
      const word = h("input", { type: "text", maxlength: 60, "aria-label": "Word" }), says = h("input", { type: "text", maxlength: 60, "aria-label": "Say it as" });
      return [h("h2", {}, "Narration"), h("label", { class: "check" }, h("input", { type: "checkbox", checked: v.on, onchange: e => change("Changed narration", d => d.voice.on = e.target.checked) }), "Speak the script"),
        v.on && [field("Voice", select(v.id, { auto: "Best available", ...Object.fromEntries(status.voices.map(x => [x.id, x.label])) }, x => change("Changed the voice", d => d.voice.id = x))), field("Pace", h("input", { type: "range", min: -5, max: 5, step: 1, value: v.rate, onchange: e => change("Changed the pace", d => d.voice.rate = +e.target.value, "rate", false) }), "Left is slower, right is faster."),
          h("h3", {}, "Pronunciation"), pairs.map(([a, b]) => h("div", { class: "ver" }, h("span", {}, `${a}: “${b}”`), btn("Remove", () => change("Changed pronunciation", d => delete d.brand.pronounce[a]), "plain", { "aria-label": `Remove ${a}` }))), h("div", { class: "two" }, field("Word", word), field("Say it as", says)), btn("Add pronunciation", () => word.value.trim() && says.value.trim() ? change("Changed pronunciation", d => (d.brand.pronounce ||= {})[word.value.trim()] = says.value.trim()) : toast("Fill in both boxes."))],
        h("h2", {}, "Music"), field("Mood", select(m.mood || "", { "": "No music", steady: "Steady", warm: "Warm", focused: "Focused", playful: "Playful" }, x => change("Changed the music", d => d.music.mood = x)), "Original score made by the studio. It dips under the voice."),
        m.mood && [field("Music level", h("input", { type: "range", min: -30, max: 0, step: 1, value: m.db, onchange: e => change("Changed the music level", d => d.music.db = +e.target.value, "mdb", false) })), btn("Try another tune", () => change("Changed the tune", d => d.music.seed = (d.music.seed + 1) % 10000))]];
    },
    Look() {
      const b = doc.brand, c = doc.captions, col = (k, label) => field(label, h("input", { type: "color", value: b.palette[k], onchange: e => change("Changed a colour", d => d.brand.palette[k] = e.target.value) }));
      return [field("Shape", select(doc.format.aspect, { "9:16": "Vertical 9:16", "4:5": "Portrait 4:5", "1:1": "Square 1:1", "16:9": "Wide 16:9" }, v => { change("Changed the shape", d => d.format.aspect = v); aspect = v; src(); })),
        h("h2", {}, "Captions"), h("label", { class: "check" }, h("input", { type: "checkbox", checked: c.on, onchange: e => change("Changed captions", d => d.captions.on = e.target.checked) }), "Show captions in the video"), h("p", { class: "hint" }, "Caption files are always included in the export."),
        c.on && [field("Size", h("input", { type: "range", min: 36, max: 120, value: c.size || 78, onchange: e => change("Changed caption size", d => d.captions.size = +e.target.value, "csize", false) })), field("Height", h("input", { type: "range", min: .15, max: .9, step: .005, value: 1.05 - (c.y || (doc.format.aspect === "9:16" ? .6 : .875)), onchange: e => change("Moved captions", d => d.captions.y = +Math.min(.9, Math.max(.15, 1.05 - e.target.value)).toFixed(3), "cy", false) }))],
        h("h2", {}, "Label"), field("Shown on screen for the whole video", h("input", { type: "text", maxlength: 40, value: doc.notice || "", onchange: e => change("Changed the label", d => { const v = e.target.value.trim(); if (v) d.notice = v; else delete d.notice; }, "notice", false) }), "Use “AI-generated person” when a person in the video was made by AI."),
        h("h2", {}, "Brand"), h("div", { class: "two" }, col("ink", "Dark"), col("paper", "Light"), col("accent", "Accent"), col("muted", "Quiet text")), field("Lettering", select(b.font, { archivo: "Archivo", atkinson: "Atkinson Hyperlegible" }, v => change("Changed lettering", d => d.brand.font = v)))];
    },
    Versions() {
      return [h("div", { class: "row" }, btn("Duplicate project", async () => { await W.flush(); const n = await send("POST", `/projects/${id}/duplicate`); location.hash = `#/p/${n.id}`; }), btn("Archive", async () => { if (await ask("Archive this project?", "It leaves your project list. You can bring it back from Home.", "Archive")) { await W.flush(); await send("POST", `/projects/${id}/archive`); location.hash = "#/"; } })),
        h("div", {}, p.versions.map(v => h("div", { class: "ver" }, h("div", {}, h("strong", {}, `${v.revision}. ${v.note}`), h("div", { class: "dim small" }, ago(v.at))), v.revision === p.revision ? h("span", { class: "small dim" }, "Current") : btn("Restore", async () => { await W.flush(); await send("POST", `/projects/${id}/restore`, { revision: v.revision, base: p.revision }); toast(`Version ${v.revision} is back.`); route(); }, "", { "aria-label": `Restore version ${v.revision}` }))))];
    },
    Export() {
      const busy = job && ["queued", "running"].includes(job.state), fin = p.exports.filter(e => e.quality === "final"), warn = pf?.warnings || [];
      return [field("Shape", select(aspect, { "9:16": "Vertical 9:16, 1080 x 1920", "4:5": "Portrait 4:5, 1080 x 1350", "1:1": "Square 1:1, 1080 x 1080", "16:9": "Wide 16:9, 1920 x 1080" }, v => { aspect = v; drawPanel(); loadExport(); })),
        h("p", {}, exportPf ? `${Math.round(exportPf.duration)} seconds. ${plural(exportPf.render, "shot")} to draw, ${exportPf.reuse} reused. About ${exportPf.est_seconds} seconds. Cost: $${exportPf.est_cost_usd.toFixed(2)}.` : "Working out what needs drawing"),
        warn.length > 0 && h("div", { class: "note err stack" }, h("strong", {}, "Check before you publish"), warn.map(w => h("p", {}, w.text))),
        btn("Export full quality", () => render("final", aspect), "key", { disabled: busy || !exportPf }), h("p", { class: "hint" }, "Nothing is published. You download the files."),
        fin.length > 0 && h("h2", {}, "Finished videos"), fin.map(e => { const u = `/api/studio/exports/${e.id}/`, dl = (f, t) => h("a", { class: "btn", href: `${u}${f}?download=true` }, t), ev = e.evidence; return h("div", { class: "stack", style: "border-top:1px solid var(--line);padding-top:16px" }, h("div", {}, h("strong", {}, `Version ${e.revision}, ${e.aspect}`), h("div", { class: "dim small" }, `${ago(e.created)}. ${ev.duration.toFixed(1)} s, ${(ev.qa.size_bytes / 1e6).toFixed(1)} MB. Drew ${plural(ev.segments.filter(s => !s.reused).length, "shot")}, reused ${ev.segments.filter(s => s.reused).length}.`)), h("video", { controls: true, playsinline: true, preload: "none", poster: u + "thumbnail.jpg", src: u + "video.mp4", style: "width:100%;max-height:420px;background:#000;border-radius:8px", "aria-label": `Finished video, version ${e.revision}` }), h("div", { class: "row" }, h("a", { class: "btn key", href: u + "video.mp4?download=true" }, "Download video"), h("a", { class: "btn", href: u + "kit.zip" }, "Everything (.zip)")), h("details", {}, h("summary", {}, "Files, post text and checks"), h("div", { class: "stack", style: "padding-top:12px" }, h("div", { class: "row" }, dl("captions.srt", "Captions SRT"), dl("captions.vtt", "Captions VTT"), dl("thumbnail.jpg", "Thumbnail"), dl("rights.json", "Rights"), dl("project.json", "Project file")), field("Post text", h("textarea", { rows: 7, readonly: true, value: `${ev.copy.caption}\n\n${ev.copy.hashtags.join(" ")}` })), h("ul", { class: "checks" }, ev.qa.checks.map(c => h("li", {}, h("span", { class: c.ok ? "good" : "bad" }, c.ok ? "Passed" : "Check"), ` ${c.name}: ${c.detail}`))), h("p", { class: "hint" }, ev.qa.note)))); })];
    },
  };
  // dragging layers on the picture, with the area that apps cover with their own buttons
  const later = (() => { let t; return () => { clearTimeout(t); t = setTimeout(guard(showStill), 180); }; })();
  let drawing = null; // points being drawn, for one layer on one shot
  const startShape = () => { drawing = []; drawing.on = sel + layerId; };
  function finishShape() {
    if (!drawing || drawing.length < 3) return toast("Click at least three points first.");
    const xs = drawing.map(p => p[0]), ys = drawing.map(p => p[1]), x0 = Math.min(...xs), y0 = Math.min(...ys), w = Math.max(...xs) - x0, hh = Math.max(...ys) - y0;
    if (w < .02 || hh < .01) return toast("That shape is too small to use. Draw it a little bigger.");
    const fit = v => +Math.max(-.5, Math.min(.5, v)).toFixed(4), pts = drawing.map(([x, y]) => [fit((x - x0) / w - .5), fit((y - y0) / hh - .5)]); drawing = null;
    change("Drew a shape", () => Object.assign(shot().layers.find(y => y.id === layerId), { shape: "free", points: pts, x: +(x0 + w / 2).toFixed(4), y: +(y0 + hh / 2).toFixed(4), size: +w.toFixed(4), height: +hh.toFixed(4), rotate: 0 })); drawGuide();
  }
  function drawGuide() {
    if (drawing && (tab !== "Layers" || drawing.on !== sel + layerId)) drawing = null;
    guide.replaceChildren(); guide.style.display = tab === "Layers" ? "" : "none"; if (tab !== "Layers") return;
    const [aw, ah] = doc.format.aspect.split(":").map(Number); guide.style.aspectRatio = `${aw}/${ah}`;
    const box = view.getBoundingClientRect(), pw = Math.min(box.width, box.height * aw / ah); guide.style.width = `${pw}px`;
    if (doc.format.aspect === "9:16") guide.append(h("div", { class: "safe", title: "Apps may cover the area outside this line" }));
    const s = shot(), lay = s.layers?.find(x => x.id === layerId); if (!lay || s.locked) return;
    if (drawing) {
      const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg"), line = document.createElementNS(NS, "polygon"); svg.setAttribute("viewBox", "0 0 1 1"); svg.setAttribute("preserveAspectRatio", "none"); svg.setAttribute("class", "draw"); svg.append(line);
      const show = () => { line.setAttribute("points", drawing.map(p => p.join(",")).join(" ")); };
      svg.addEventListener("pointerdown", e => { e.preventDefault(); if (drawing.length >= 40) return toast("That is the most points a shape can have."); const r = svg.getBoundingClientRect(); drawing.push([(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]); show(); });
      show(); guide.append(svg); return;
    }
    const at = { x: lay.x ?? .5, y: lay.y ?? .5 }, size = lay.size ?? .5;
    const place = () => { grip.style.left = `${at.x * 100}%`; grip.style.top = `${at.y * 100}%`; };
    const put = () => change("Moved a layer", () => { const x = shot().layers.find(y => y.id === lay.id); x.x = +at.x.toFixed(4); x.y = +at.y.toFixed(4); }, "drag" + lay.id, false);
    const grip = h("button", { type: "button", class: "grip", style: `width:${Math.min(100, size * 100)}%;height:${["box", "blur"].includes(lay.kind) ? (lay.height ?? .1) * 100 : 9}%`, "aria-label": "Move this layer. Drag, or use the arrow keys.",
      onkeydown: e => { const d = { ArrowLeft: [-.01, 0], ArrowRight: [.01, 0], ArrowUp: [0, -.01], ArrowDown: [0, .01] }[e.key]; if (d) { e.preventDefault(); at.x = Math.min(1, Math.max(0, at.x + d[0])); at.y = Math.min(1, Math.max(0, at.y + d[1])); place(); put(); } },
      onpointerdown: e => { e.preventDefault(); grip.focus(); grip.setPointerCapture(e.pointerId); const r = guide.getBoundingClientRect(), dx = at.x - (e.clientX - r.left) / r.width, dy = at.y - (e.clientY - r.top) / r.height; grip.onpointermove = m => { at.x = Math.min(1, Math.max(0, (m.clientX - r.left) / r.width + dx)); at.y = Math.min(1, Math.max(0, (m.clientY - r.top) / r.height + dy)); place(); }; grip.onpointerup = grip.onpointercancel = () => { grip.onpointermove = null; put(); drawPanel(); }; } });
    place(); guide.append(grip);
  }
  function drawPanel() { const top = panel.scrollTop; swap(panel, panels[tab]().flat(9).filter(Boolean)); panel.scrollTop = top; }
  function drawAll() { if (!doc.shots.some(s => s.id === sel)) sel = doc.shots[0].id; drawTabs(); drawStrip(); drawBar(); drawPanel(); drawGuide(); src(); }
  const keys = e => { const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== "range"; if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !typing) { e.preventDefault(); e.shiftKey ? travel(redo, undo, "Redid a change") : travel(undo, redo, "Undid a change"); } else if (e.key === " " && !typing && !/^(BUTTON|A|SUMMARY|VIDEO)$/.test(e.target.tagName) && shown()) { e.preventDefault(); guard(toggle)(); } };
  addEventListener("keydown", keys); onLeave(() => { alive = false; removeEventListener("keydown", keys); cancelAnimationFrame(raf); video.pause(); W.save = null; W.dirty = false; if (still.src) URL.revokeObjectURL(still.src); });
  still.style.display = tag.style.display = "none"; view.append(video, still, tag, guide); addEventListener("resize", drawGuide); onLeave(() => removeEventListener("resize", drawGuide)); drawAll(); guard(plan)(); if (job) watch();
  return h("div", { class: "ws" }, h("section", { class: "stage", "aria-label": "Preview" }, view, h("div", { class: "transport" }, play, scrub, time)), h("aside", { class: "side", "aria-label": "Editor" }, tabs, panel), h("section", { class: "strip stack", "aria-label": "Timeline" }, bar, strip));
}
