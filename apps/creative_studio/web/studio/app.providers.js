"use strict";
// Providers settings and "Make a clip". Keys go straight to the studio's key program and are never shown again.
const usd = n => n === null || n === undefined ? "unknown" : `$${n < 1 && n > 0 && Math.round(n * 1e4) % 100 ? n.toFixed(4) : n.toFixed(2)}`;
const linked = text => text.split(/(https:\/\/[^\s]*[^\s.,)])/).map((t, i) => i % 2 ? h("a", { href: t, target: "_blank", rel: "noreferrer" }, t.replace("https://", "")) : t);
const CHECKS = { authenticated: ["Key accepted", "Key refused"], permissions_verified: ["Allowed to make work", "Not allowed to make work"], contract_tested: ["Our side tested offline", "Our side failed its test"], live_generation_verified: ["Has made a real video", "No real video yet"] };
const JOB = { queued: "Waiting at the provider", running: "Being made", completed: "Finished", failed: "Did not finish", canceled: "Canceled", expired: "Closed", unknown: "No clear answer yet" };
const amount = (value, label, hint) => { const input = h("input", { type: "number", min: 0, max: 10000, step: "0.01", value }); return [input, field(label, input, hint)]; };

async function providersPage() {
  document.title = "Providers";
  const d = await get("/providers"), L = d.limits, byId = Object.fromEntries(d.providers.map(p => [p.provider, p]));
  const act = (text, fn, cls, props) => btn(text, async e => { const b = e.target; b.disabled = true; try { await fn(); await route(); } finally { b.disabled = false; } }, cls, props);
  return h("div", { class: "page" },
    h("div", { class: "hero" }, h("div", {}, h("h1", {}, "Providers"), h("p", { class: "dim" }, "Everything made on this computer is free and needs no provider. Connect one only if you want it to generate new footage.")), h("a", { class: "btn key", href: "#/clip" }, "Make a clip")),
    limitsBox(L, d.stopped, act),
    h("section", { class: "stack" }, h("h2", {}, "Connected"), d.connections.length ? d.connections.map(c => connectionBox(c, byId[c.provider], act)) : h("p", { class: "dim" }, "Nothing is connected yet.")),
    h("section", { class: "stack" }, h("h2", {}, "Connect a provider"), connectForm(d.providers)),
    d.jobs.length > 0 && h("section", { class: "stack" }, h("h2", {}, "Recent clips"), d.jobs.map(j => jobRow(j, act))),
    h("details", {}, h("summary", {}, "What each kind of work can use"), h("ul", {}, d.slots.map(s => h("li", {}, h("strong", {}, s.slot[0].toUpperCase() + s.slot.slice(1) + ". "), s.providers.length ? s.providers.map(p => byId[p].label).join(", ") : "No provider can be connected yet", s.works_without_a_provider ? ". This computer can also do it." : "."))), h("p", { class: "small dim" }, "Text providers can be connected and checked, but the editor does not use them yet.")));
}

function limitsBox(L, stopped, act) {
  if (!L) return h("div", { class: "note err" }, "The spending record is not connected, so paid work is off.");
  const made = { per_job: amount(L.limits.per_job, "One clip"), per_project: amount(L.limits.per_project, "One project"), daily: amount(L.limits.daily, "One day"), monthly: amount(L.limits.monthly, "One month") };
  const halted = stopped || L.paid_work === "stopped", say = halted ? "Paid work is stopped." : L.paid_work === "on" ? `Paid work is on. ${usd(L.left)} left right now.` : "Paid work is off.";
  return h("section", { class: "stack" }, h("h2", {}, "Spending limits"),
    h("div", { class: "note" + (halted ? " err" : "") }, h("strong", {}, say), " ", halted && L.stop_reason ? `${L.stop_reason}. ` : "", `Used today ${usd(L.used_today)}, this month ${usd(L.used_this_month)}${L.held_now ? `, including ${usd(L.held_now)} held for clips still being made` : ""}.`, L.waiting_on_provider ? ` ${plural(L.waiting_on_provider, "clip")} still waiting for a clear answer from a provider.` : ""),
    h("p", { class: "dim small" }, "These cover every provider together. All four must be above zero before anything paid can start. Each provider also has its own budget below."),
    h("form", { class: "stack", onsubmit: guard(async e => { e.preventDefault(); const caps = Object.fromEntries(Object.entries(made).map(([k, [i]]) => [k, +i.value])); const on = Object.values(caps).every(v => v > 0);
      if (on && !(await ask("Allow paid work up to these limits?", `One clip ${usd(caps.per_job)}, one project ${usd(caps.per_project)}, one day ${usd(caps.daily)}, one month ${usd(caps.monthly)}. You still approve the price of each clip before it is sent.`, "Allow", false))) return;
      await send("PUT", "/providers/limits", caps); toast(on ? "Limits saved." : "Limits saved. Paid work stays off while any limit is zero."); await route(); }) },
      h("div", { class: "four" }, Object.values(made).map(m => m[1])), h("div", { class: "row" }, h("button", { class: "btn" }, "Save limits"),
        halted ? btn("Allow paid work again", async () => { if (await ask("Allow paid work again?", "Your saved limits will apply again.", "Allow")) { await send("POST", "/providers/stop", { stopped: false }); await route(); } }) : act("Stop all paid work", () => send("POST", "/providers/stop", { stopped: true }), "bad"))));
}

function connectionBox(c, p, act) {
  const at = `/providers/connections/${c.connection_id}`, [month, monthF] = amount(c.monthly_limit_usd, "Most in a month"), [day, dayF] = amount(c.daily_limit_usd, "Most in a day"), key = h("input", { type: "password", autocomplete: "off", maxlength: 512 });
  return h("article", { class: "panelbox stack" },
    h("div", { class: "row between" }, h("h3", {}, c.name), h("span", { class: "dim small" }, `${c.label}, ${c.key_masked}${c.enabled ? "" : ", turned off"}`)),
    h("ul", { class: "checks" }, h("li", { class: "good" }, "✓ Saved on this computer"), Object.entries(CHECKS).map(([k, [yes, no]]) => { const s = c.status[k], ok = s.state === "yes" ? true : s.state === "no" ? false : null, why = s.detail; return h("li", { class: ok === true ? "good" : ok === false ? "bad" : "dim" }, `${ok === true ? "✓" : ok === false ? "✗" : "–"} ${ok === true ? yes : ok === false ? no : yes + (s.state === "unknown" ? ": not known" : ": not checked yet")}`, why && h("span", { class: "dim" }, `. ${why}`)); })),
    h("div", { class: "row" }, act("Check the key", () => send("POST", at + "/check")), act("Test our side", () => send("POST", at + "/contract-test")), act(c.enabled ? "Turn off" : "Turn on", () => send("PUT", at + "/enabled", { enabled: !c.enabled })),
      btn("Disconnect", async () => { if (!(await ask(`Disconnect ${c.name}?`, "The saved key will be deleted from this computer. Clips you kept stay in your footage.", "Disconnect", true))) return; try { await send("DELETE", at); } catch (e) { if (e.status !== 409 || !(await ask("Disconnect anyway?", e.message, "Disconnect anyway", true))) throw e; await send("DELETE", at + "?abandon_jobs=true"); } await route(); }, "bad")),
    !c.synthetic && h("details", {}, h("summary", {}, c.paid_enabled ? `Budget: ${usd(c.monthly_limit_usd)} a month, ${usd(c.daily_limit_usd)} a day. Used ${usd(c.used_usd)} this month.` : "No budget approved"), h("div", { class: "stack", style: "margin-top:10px" }, h("div", { class: "two" }, monthF, dayF), act("Save budget", () => send("PUT", at + "/budget", { monthly_usd: +month.value, daily_usd: +day.value })))),
    p?.credential === "api_key" && h("details", {}, h("summary", {}, "Replace the key"), h("div", { class: "stack", style: "margin-top:10px" }, field("New key", key), act("Replace", () => { if (!key.value.trim()) throw new Error("Paste the new key first."); return send("PUT", at + "/key", { api_key: key.value.trim() }); }))));
}

function connectForm(providers) {
  const box = h("div", { class: "stack" }); let id = providers[0].provider;
  const draw = () => {
    if (id === "mapped") return box.replaceChildren(mappedForm(providers.find(x => x.provider === id)));
    const p = providers.find(x => x.provider === id), name = h("input", { type: "text", maxlength: 80, value: p.label }), key = h("input", { type: "password", autocomplete: "off", maxlength: 512, required: true });
    const cfg = Object.entries(p.config_fields).map(([k, label]) => { const words = label.split(": "), many = p.synthetic && words[1] ? words[1].split(", ") : null; const input = many ? select(many[0], Object.fromEntries(many.map(x => [x, x.replaceAll("_", " ")])), () => {}) : h("input", { type: k.endsWith("_checked") ? "date" : "text", maxlength: 300 }); return [k, input, field(many ? words[0] : label, input)]; });
    box.replaceChildren(h("p", { class: "small dim" }, p.data_handling), h("p", {}, linked(p.key_help)), h("form", { class: "stack", onsubmit: guard(async e => { e.preventDefault(); const config = Object.fromEntries(cfg.map(([k, i]) => [k, i.value.trim()]).filter(([, v]) => v));
      try { const c = await send("POST", "/providers/connections", { provider: id, name: name.value.trim(), ...(p.credential === "api_key" ? { api_key: key.value.trim() } : {}), config }); key.value = ""; await send("POST", `/providers/connections/${c.connection_id}/check`).catch(x => toast(x.message)); await route(); } finally { key.value = ""; } }) },
      field("Name", name), p.credential === "api_key" && field("Key", key, "It is locked and kept only on this computer. You will not be able to read it here again."), cfg.map(x => x[2]), h("div", { class: "row" }, h("button", { class: "btn" }, "Connect and check"))));
  };
  draw();
  return h("div", { class: "stack", style: "max-width:720px" }, field("Provider", select(id, Object.fromEntries(providers.map(p => [p.provider, p.synthetic ? `${p.label} (free practice, no real video)` : p.label])), x => { id = x; draw(); })), box);
}

// A service the studio does not know: paste its own examples and point at the parts.
const leaves = (v, at = "") => v !== null && typeof v === "object" ? Object.entries(v).flatMap(([k, x]) => leaves(x, at ? `${at}.${k}` : k)) : [[at, v]];
const shown = ([path, v]) => `${path}: ${String(v).slice(0, 60)}`;

function mappedForm(p) {
  const t = (max, ph, type = "text") => h("input", { type, maxlength: max, placeholder: ph || "" }), f = {
    service: t(60), key: h("input", { type: "password", autocomplete: "off", maxlength: 512, required: true }), model: t(120), docs_page: t(500, "https://"), start_url: t(500, "https://"), status_url: t(500, "https://.../{id}"), check_url: t(500, "https://"),
    header: t(40, "x-api-key"), prefix: t(20), done: t(200), failed: t(200), working: t(300), hosts: t(300), seconds: t(100, "5, 10"), shapes: t(100, "9:16, 16:9"), usd: t(12, "0.10"), when: t(10, "", "date") };
  const words = i => i.value.split(",").map(x => x.trim()).filter(Boolean), at = { id: "", state: "", video: "" }; let body = null, blanks = {}, how = "Bearer ";
  const custom = h("div", { class: "two", hidden: true, style: "display:none" }, field("Header name", f.header), field("Word before the key, if any", f.prefix)), reqBox = h("div", { class: "stack" }), idBox = h("div"), stateBox = h("div", { class: "stack" });
  const paste = (label, hint, done) => { const area = h("textarea", { rows: 5, spellcheck: "false", onchange: () => { if (!area.value.trim()) return done(null); let data; try { data = JSON.parse(area.value); } catch { return toast("That is not complete JSON. Copy the whole example, from the first bracket to the last."); } if (data === null || typeof data !== "object") return toast("That is not complete JSON. Copy the whole example, from the first bracket to the last."); done(data); } }); return field(label, area, hint); };
  const guess = (list, names, test = () => true) => list.find(([k, v]) => names.includes(k.split(".").pop().toLowerCase()) && test(v))?.[0] || "";
  const KIND = { "": "Leave as it is", "{{prompt}}": "Your words", "{{seconds}}": "Length, as a number", "{{seconds_text}}": "Length, as text", "{{shape}}": "Shape, such as 9:16", "{{model}}": "Model name" };
  const askBody = data => {
    body = data; blanks = {}; if (!data) return reqBox.replaceChildren();
    reqBox.replaceChildren(h("strong", {}, "What is each part?"), ...leaves(data).map(([path, v]) => { const last = path.split(".").pop().toLowerCase(), g = ["prompt", "prompt_text", "prompttext", "text"].includes(last) ? "{{prompt}}" : ["duration", "seconds", "duration_seconds"].includes(last) ? (typeof v === "string" ? "{{seconds_text}}" : "{{seconds}}") : ["aspect_ratio", "ratio", "aspectratio"].includes(last) && /^\d+:\d+$/.test(v) ? "{{shape}}" : last === "model" ? "{{model}}" : "";
      if (g) blanks[path] = g; if (g === "{{model}}" && !f.model.value) f.model.value = v; if (g.startsWith("{{seconds") && !f.seconds.value) f.seconds.value = parseInt(v, 10) || ""; if (g === "{{shape}}" && !f.shapes.value) f.shapes.value = v;
      return field(shown([path, v]), select(g, KIND, x => { if (x) blanks[path] = x; else delete blanks[path]; })); }));
  };
  const choose = (key, list, label, first) => { at[key] = first; return field(label, select(first, { "": "Choose one", ...Object.fromEntries(list.map(x => [x[0], shown(x)])) }, x => at[key] = x)); };
  const askId = data => { at.id = ""; const list = data ? leaves(data) : []; idBox.replaceChildren(...(data ? [choose("id", list, "Which part is the job number?", guess(list, ["id", "request_id", "task_id", "job_id", "taskid"]))] : [])); };
  const askState = data => {
    at.state = at.video = ""; if (!data) return stateBox.replaceChildren(); const list = leaves(data), s = guess(list, ["status", "state", "task_status"]), v = guess(list, ["url", "video_url", "video", "output"], x => /^https:/.test(x)) || list.find(x => /^https:.*\.mp4/.test(x[1]))?.[0] || "", val = k => list.find(x => x[0] === k)?.[1];
    if (s && !f.done.value) f.done.value = val(s); if (v && !f.hosts.value) try { f.hosts.value = new URL(val(v)).hostname; } catch {}
    stateBox.replaceChildren(choose("state", list, "Which part is the status?", s), choose("video", list, "Which part is the address of the video?", v));
  };
  const filled = () => { const out = clone(body); for (const [path, b] of Object.entries(blanks)) { const ks = path.split("."), last = ks.pop(); ks.reduce((n, k) => n[k], out)[last] = b; } return out; };
  const mapping = () => ({ service: f.service.value, model: f.model.value, docs_page: f.docs_page.value, start_url: f.start_url.value, status_url: f.status_url.value, check_url: f.check_url.value, key_header: how === "other" ? f.header.value : how === "x" ? "x-api-key" : "Authorization", key_prefix: how === "other" ? (f.prefix.value.trim() ? f.prefix.value.trim() + " " : "") : how === "x" ? "" : how,
    body: filled(), id_at: at.id, state_at: at.state, video_at: at.video, done: words(f.done), failed: words(f.failed), working: words(f.working), file_hosts: words(f.hosts), seconds: words(f.seconds).map(Number), shapes: words(f.shapes), usd_per_second: f.usd.value, price_checked: f.when.value });
  const part = (title, ...kids) => h("fieldset", {}, h("legend", {}, title), ...kids);
  return h("form", { class: "stack", onsubmit: guard(async e => {
    e.preventDefault(); if (!body) return toast("Paste the service's example request first."); let site; try { site = new URL(f.start_url.value).hostname; } catch { return toast("The address to start a video must start with https://."); }
    const m = mapping(); if (!(await ask(`Send your key to ${site}?`, `Your key and your words will go to ${site}. Connect it only if you trust that service and have read its terms.`, "Connect", false))) return;
    try { const c = await send("POST", "/providers/connections", { provider: "mapped", name: f.service.value.trim(), api_key: f.key.value.trim(), config: { mapping: JSON.stringify(m) } }); f.key.value = ""; const own = `/providers/connections/${c.connection_id}`; await send("POST", own + "/contract-test").catch(x => toast(x.message)); if (m.check_url) await send("POST", own + "/check").catch(x => toast(x.message)); await route(); } finally { f.key.value = ""; } }) },
    h("p", { class: "small dim" }, p.data_handling), h("p", {}, p.key_help, " This works for services that start a job, let you ask about it, and then give you a video address."),
    part("1. The service", field("Its name", f.service), field("Web page with its price and instructions", f.docs_page), field("Key", f.key, "It is locked and kept only on this computer. You will not be able to read it here again."), field("How does it take the key?", select(how, { "Bearer ": "Authorization: Bearer, then the key", "Key ": "Authorization: Key, then the key", x: "x-api-key, then the key", other: "Another way" }, x => { how = x; custom.hidden = x !== "other"; custom.style.display = custom.hidden ? "none" : ""; })), custom),
    part("2. Starting a video", field("Address to start a video", f.start_url, "The one marked POST."), paste("Example request", "Paste the example from their page. Take out any key first.", askBody), reqBox, paste("Example answer", "What the service sends back after that request.", askId), idBox),
    part("3. Asking about it", field("Address to ask about a video", f.status_url, "Put {id} where the job number goes."), paste("Example answer when a video is finished", "", askState), stateBox, field("Words that mean finished", f.done, "Separate with commas."), field("Words that mean it failed", f.failed), field("Words that mean still working", f.working), field("Sites the video is downloaded from", f.hosts, "Start with a dot to allow any site under that name.")),
    part("4. What the model makes, and the price", field("Model name", f.model), h("div", { class: "two" }, field("Lengths, in seconds", f.seconds), field("Shapes", f.shapes)), h("div", { class: "two" }, field("Price for one second, in dollars", f.usd, "Without a price, nothing can be sent."), field("Date you read that price", f.when))),
    part("5. Checking the key (optional)", field("An address that only works with a key", f.check_url, "An account or balance page is best. It must be free to open.")),
    h("div", { class: "row" }, h("button", { class: "btn" }, "Connect and check")));
}

function jobRow(j, act) {
  const at = `/providers/jobs/${j.job_id}`;
  return h("div", { class: "ver" }, h("div", {}, h("strong", {}, JOB[j.state] || j.state), j.simulated && " (practice)", h("div", { class: "dim small" }, `${j.model}, ${j.settings.duration} s, ${j.cost_usd !== null ? `cost ${usd(j.cost_usd)}` : `up to ${usd(j.approved_max_usd)}`}${j.cost_basis.startsWith("assumed") ? " (assumed, check the bill)" : ""}`), j.problem && h("div", { class: "small bad" }, j.problem.message)),
    h("div", { class: "row" }, j.needs_lookup && act("Look for it", () => send("POST", at + "/look-up")), ["queued", "running"].includes(j.state) && act("Cancel", () => send("POST", at + "/cancel")), j.asset && btn("Add to footage", async () => { const a = await send("POST", at + "/keep"); toast(`${a.name} is in your footage.`); })));
}

// ---------- make a clip
async function clipPage() {
  document.title = "Make a clip";
  const [d, assets] = await Promise.all([get("/providers"), get("/assets")]);
  const usable = d.connections.filter(c => c.enabled && d.providers.find(p => p.provider === c.provider)?.slots.includes("video"));
  if (!usable.length) return h("div", { class: "page" }, h("h1", {}, "Make a clip"), h("p", {}, "Connect a video provider first. The practice provider is free and shows every step without making a real video."), h("div", { class: "row" }, h("a", { class: "btn key", href: "#/providers" }, "Open Providers")));
  let conn = usable[0], model, press = null, busy = false; const settings = h("div", { class: "stack" }), review = h("div", { class: "stack", "aria-live": "polite" });
  const prompt = h("textarea", { maxlength: 5000, required: true, oninput: () => clear() }), v = { duration: 5, ratio: "9:16", resolution: "", start: "" }, when = h("input", { type: "number", min: 0, step: "0.1", value: 0, oninput: () => clear() }), okay = h("input", { type: "checkbox", onchange: () => clear() });
  const clear = () => { if (!busy) { press = null; review.replaceChildren(); } };
  const pickOne = (want, list) => list.includes(want) ? want : list[0];
  const draw = () => {
    const p = { models: conn.models || d.providers.find(x => x.provider === conn.provider).models }; model = p.models.find(m => m.id === model?.id) || p.models[0]; clear();
    v.duration = pickOne(v.duration, model.durations); v.ratio = pickOne(v.ratio, model.ratios); v.resolution = model.resolutions.length ? pickOne(v.resolution, model.resolutions) : "";
    const takes = model.tasks.includes("image-to-video"), needs = !model.tasks.includes("text-to-video"); if (!takes) v.start = ""; if (needs && !v.start) v.start = assets[0]?.id || "";
    settings.replaceChildren(h("div", { class: "two" }, field("Provider", select(conn.connection_id, Object.fromEntries(usable.map(c => [c.connection_id, c.name])), x => { conn = usable.find(c => c.connection_id === x); model = null; draw(); })), field("Model", select(model.id, Object.fromEntries(p.models.map(m => [m.id, m.label])), x => { model = p.models.find(m => m.id === x); draw(); }))),
      h("div", { class: "two" }, field("Length", select(v.duration, Object.fromEntries(model.durations.map(s => [s, plural(s, "second")])), x => { v.duration = +x; clear(); })), field("Shape", select(v.ratio, Object.fromEntries(model.ratios.map(r => [r, r])), x => { v.ratio = x; clear(); }))),
      model.resolutions.length ? field("Size", select(v.resolution, Object.fromEntries(model.resolutions.map(r => [r, r])), x => { v.resolution = x; clear(); })) : "",
      takes ? field("Starting picture", select(v.start, { ...(needs ? {} : { "": "None, use the words only" }), ...Object.fromEntries(assets.map(a => [a.id, a.name])) }, x => { v.start = x; draw(); }), "Taken from one moment of your own footage.") : "",
      v.start ? h("div", { class: "stack" }, field("Moment, in seconds", when), h("label", { class: "check" }, okay, `I agree to send this picture to ${conn.label}`)) : "",
      model.notes.length ? h("p", { class: "small dim" }, model.notes.join(" ")) : "");
  };
  const body = () => ({ connection_id: conn.connection_id, shot: { model: model.id, prompt: prompt.value.trim(), duration: v.duration, ratio: v.ratio, ...(v.resolution ? { resolution: v.resolution } : {}) }, ...(v.start ? { start: { asset_id: v.start, at: +when.value || 0, approved: okay.checked } } : {}) });
  const price = guard(async () => {
    const mine = body(), e = await send("POST", "/providers/estimate", mine); press = { key: "press-" + crypto.randomUUID(), mine, e };
    review.replaceChildren(h("h2", {}, e.synthetic ? "Ready to practise" : `This will cost up to ${usd(e.usd)}`), h("p", { class: "dim" }, e.detail), h("div", { class: "note stack" }, h("strong", {}, `What goes to ${e.leaves_the_studio.to}`), h("p", {}, `Your words: “${e.leaves_the_studio.prompt}”`), h("p", {}, e.leaves_the_studio.files.length ? `One picture from ${e.leaves_the_studio.files[0].name}.` : "No pictures or files."), h("p", { class: "small dim" }, e.leaves_the_studio.data_handling)),
      e.can_be_approved ? h("div", { class: "row" }, btn(e.synthetic ? "Make the practice clip" : `Approve ${usd(e.usd)} and send`, sendIt, "key")) : h("p", { class: "bad" }, "The price is not known, so this cannot be sent."));
    review.scrollIntoView({ block: "nearest" });
  });
  const sendIt = async ev => {
    const now = press; if (!now || busy) return; busy = true; ev.target.disabled = true;
    try { const j = await send("POST", "/providers/jobs", { ...now.mine, estimate_id: now.e.estimate_id, approved_max_usd: now.e.usd, idempotency_key: now.key }); await follow(j); }
    catch (x) { ev.target.disabled = false; throw x; } finally { busy = false; }
  };
  let alive = true; onLeave(() => alive = false);
  const follow = async j => {
    while (alive) {
      const over = !["queued", "running"].includes(j.state) && !(j.state === "completed" && !j.asset && !j.problem);
      review.replaceChildren(h("h2", {}, JOB[j.state]), j.problem && h("p", { class: "bad" }, j.problem.message), over ? h("p", {}, `Cost: ${j.cost_usd === null ? `up to ${usd(j.approved_max_usd)} is held until the provider answers` : usd(j.cost_usd)}.`) : h("p", { class: "dim" }, "You can leave this page. The clip will be listed under Providers."),
        j.asset ? h("div", { class: "row" }, btn("Add to footage", async e => { e.target.disabled = true; const a = await send("POST", `/providers/jobs/${j.job_id}/keep`); review.replaceChildren(h("h2", {}, `${a.name} is in your footage`), h("p", {}, a.rights_note + "."), h("video", { controls: true, playsinline: true, src: `/api/studio/assets/${a.id}/file`, style: "max-height:60dvh;max-width:100%;border-radius:8px" }), h("p", { class: "dim" }, "To use it, open a project, choose a shot with footage and pick this clip.")); }, "key")) : "");
      if (over) return; await new Promise(r => setTimeout(r, 2500)); if (alive) j = await get(`/providers/jobs/${j.job_id}`);
    }
  };
  draw();
  return h("div", { class: "page" }, h("h1", {}, "Make a clip"), h("form", { class: "brief", onsubmit: e => { e.preventDefault(); price(); } }, settings, field("What should happen in the clip?", prompt, "Describe one shot: who or what, the movement, the camera and the light."), h("div", { class: "row" }, h("button", { class: "btn key" }, "Check the price"), h("a", { class: "btn plain", href: "#/providers" }, "Providers"))), review);
}
