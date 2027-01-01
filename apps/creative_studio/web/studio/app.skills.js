"use strict";
// The Helpers tab. A helper suggests changes; nothing in the project moves until the person accepts it.
const today = () => new Date().toLocaleDateString("en-CA");
const fileText = input => input.files[0] ? input.files[0].text() : Promise.reject(new Error("Choose a CSV file first."));
const named = k => { const t = k.replaceAll("_", " "); return t[0].toUpperCase() + t.slice(1); };
// What each helper needs beyond the project itself. `x` is the editor: doc, pf, sel, exports, rights.
const textIn = (label, hint, value = "", rows) => x => { const i = h(rows ? "textarea" : "input", { type: rows ? undefined : "text", value, maxlength: 1000 }); return [field(label, i, hint), () => i.value.trim()]; };
const pickIn = (label, options, value) => x => { const o = typeof options === "function" ? options(x) : options, i = select(value ? value(x) : Object.keys(o)[0], o, () => {}); return [field(label, i), () => i.value]; };
const csvIn = x => { const i = h("input", { type: "file", accept: ".csv,text/csv" }); return [field("Spreadsheet saved as CSV", i, "It is read on this computer and not kept."), () => fileText(i)]; };
const channels = () => Object.fromEntries(Object.entries(options.channels).map(([k, c]) => [k, c.label]));
const ownAsset = x => { const a = x.doc.shots.find(s => s.id === x.sel)?.scene.asset; if (!a) throw new Error("Choose a shot that uses a video first."); return a; };
const WHOLE = ["audience-brief", "opening-lines", "script-tighten", "claim-check", "rights-check", "carousel-kit"], TIMED = ["caption-check", "narration-prep", "sound-cues", "reel-structure", "shot-direction", "cut-rhythm"];
const NEEDS = {
  ...Object.fromEntries(WHOLE.map(k => [k, {}])), ...Object.fromEntries(TIMED.map(k => [k, { timed: true }])),
  "edit-request": { ask: { request: textIn("What should change?", "Such as: make the opening faster, keep the voice and replace scene three.", "", 3) } },
  "localization-pack": { timed: true, ask: { language: textIn("Language", "Write a translation under each line. This tool checks it. It does not translate."), translations: x => { const rows = x.doc.shots.filter(s => s.line).map(s => [s.id, h("textarea", { rows: 2, maxlength: 400, style: "min-height:60px" }), s.line]); return [h("div", { class: "stack" }, rows.map(([, i, line]) => field(line, i))), () => Object.fromEntries(rows.map(([k, i]) => [k, i.value.trim()]).filter(r => r[1]))]; } } },
  "footage-scout": { timed: true, shot: true }, "reframe-focus": { timed: true, ask: { aspect: pickIn("Shape", { "9:16": "Tall 9:16", "1:1": "Square 1:1", "4:5": "Portrait 4:5", "16:9": "Wide 16:9" }, x => x.doc.format.aspect) } },
  "footage-repair": { asset: true }, "recording-chapters": { asset: true },
  "tap-zooms": { timed: true, shot: true, ask: { taps: x => { const n = (v, max, step) => h("input", { type: "number", min: 0, max, step, value: v }), at = n(1, 36000, .1), across = n(50, 100, 1), down = n(50, 100, 1); return [h("div", { class: "stack" }, field("Second of the recording where the tap happens", at), h("div", { class: "two" }, field("Across, %", across), field("Down, %", down))), () => [{ at: +at.value, x: across.value / 100, y: down.value / 100 }]]; } } },
  "platform-copy": { today: true, ask: { channels: x => { const [f, v] = pickIn("Platform", channels, () => x.doc.brief.channel)(x); return [f, () => [v()]]; }, link: textIn("Link to track", "Leave empty for none."), campaign: textIn("Campaign name") } },
  "publishing-check": { today: true, evidence: true, ask: { channel: pickIn("Platform", channels, x => x.doc.brief.channel), text: textIn("Post text", "", "", 3) } },
  "experiment-plan": { ask: { vary: pickIn("Change one thing", { opening: "The opening", "call to action": "The button", length: "The length", captions: "The captions" }) } },
  "data-brief": { alone: true, ask: { name: textIn("What is this data?", "", "Results"), csv: () => csvIn() } }, "performance-review": { alone: true, ask: { csv: () => csvIn(), decide_by: pickIn("Judge by", { clicks: "Clicks", conversions: "Conversions", completions: "Completed views", saves: "Saves", shares: "Shares" }) } },
};
const LATER = { "research-log": "Works on a saved list of notes", "posting-calendar": "Works on approved posts", "align-script": "Needs a transcript with word times" };

let shotNames = {};
const PATHS = { "captions.on": "Captions", "captions.size": "Caption size", "captions.y": "Caption height", "music.mood": "Music mood", "music.db": "Music level", "voice.on": "Narration", "voice.rate": "Narration speed", "brand.pronounce": "How to say names", hooks: "Openings", line: "Narration", hold: "Shortest length", enter: "Starts with", leave: "Ends with", "scene.trim_in": "Video starts at", "scene.focus": "Crop", "scene.zooms": "Zooms" };
function showValue(v, key = "") {
  if (typeof v === "string" && shotNames[v]) return shotNames[v];
  if (v === null || v === "" || (Array.isArray(v) && !v.length)) return null;
  if (key === "srt" || key === "vtt") return h("a", { class: "btn", download: `captions.${key}`, href: URL.createObjectURL(new Blob([v], { type: "text/plain" })) }, `Download .${key}`);
  if (typeof v === "string" && /^[a-z0-9_-]+\.(png|csv)$/.test(v)) return h("a", { href: `/api/studio/skills/files/${v}`, download: v }, v.endsWith("png") ? h("img", { src: `/api/studio/skills/files/${v}`, alt: "", style: "max-width:140px;display:block;border-radius:6px" }) : v);
  if (typeof v === "string" && /^https:\/\/\S+$/.test(v)) return h("a", { href: v, target: "_blank", rel: "noreferrer", style: "overflow-wrap:anywhere" }, v);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v !== "object") return String(typeof v === "number" ? +v.toFixed(3) : v);
  if (Array.isArray(v)) return v.every(x => typeof x !== "object") ? (v.every(x => /\.png$/.test(x)) ? h("div", { class: "row" }, v.map(x => showValue(x))) : h("ul", { class: "plain" }, v.map(x => h("li", {}, shotNames[x] || String(x))))) : h("div", { class: "stack" }, v.map(x => h("div", { class: "fact" }, showValue(x))));
  return h("dl", {}, Object.entries(v).map(([k, x]) => [k, showValue(x, k)]).filter(([k, x]) => x !== null && !/sha256|^rights|^id$/.test(k)).map(([k, x]) => [h("dt", {}, named(k)), h("dd", {}, x)]));
}

// x = { doc(), pf(), sel(), exports(), accept(doc, note, entry), addAsset(a) }
function helpersPanel(x) {
  const box = h("div", { class: "stack", style: "gap:18px" }), now = () => ({ doc: x.doc(), pf: x.pf(), sel: x.sel() });
  const list = guard(async (q = "") => {
    const d = await get("/skills?q=" + encodeURIComponent(q)), search = h("input", { type: "text", value: q, placeholder: "Search helpers", "aria-label": "Search helpers", onchange: e => list(e.target.value) });
    box.replaceChildren(h("h2", {}, "Helpers"), h("p", { class: "hint" }, "They check your project or suggest changes, on this computer and free. You accept each change yourself."), search,
      ...d.collections.map(c => [c, d.skills.filter(s => s.collection === c)]).filter(([, s]) => s.length).map(([c, skills]) => h("section", { class: "stack", style: "gap:8px" }, h("h3", {}, c), skills.map(s => h("button", { type: "button", class: "btn helper", disabled: !!LATER[s.id], onclick: () => open(s.id) }, h("strong", {}, s.title), h("span", { class: "small dim" }, LATER[s.id] ? `${s.job} ${LATER[s.id]}, so it is not in the editor yet.` : s.enabled ? s.job : `Turned off. ${s.job}`))))),
      !d.skills.length && h("p", {}, "Nothing matches. Try another word."));
  });
  const open = guard(async id => {
    const s = await get("/skills/" + id), need = NEEDS[id], out = h("div", { class: "stack", "aria-live": "polite" }), asks = Object.entries(need.ask || {}).map(([k, make]) => [k, ...make(now())]);
    const run = h("button", { class: "btn key", disabled: !s.enabled }, "Run");
    const go = guard(async e => {
      e.preventDefault(); run.disabled = true; out.replaceChildren(h("p", { class: "dim" }, "Working"));
      try {
        const at = now(), input = need.alone ? {} : { doc: clone(at.doc) };
        if (need.timed) { if (!at.pf) throw new Error("Wait until the studio has checked the project, then try again."); input.timeline = at.pf.shots; }
        if (need.shot) { ownAsset(at); input.shot = at.sel; } if (need.asset) { delete input.doc; input.asset = ownAsset(at); } if (need.today) input.today = today();
        if (need.evidence) { const ex = x.exports().find(y => y.quality === "final") || x.exports()[0]; if (!ex) throw new Error("Export the video first."); delete input.doc; input.evidence = ex.evidence; input.rights = await get(`/exports/${ex.id}/rights.json`); }
        for (const [k, , read] of asks) { const v = await read(); if (v !== "") input[k] = v; }
        show(await send("POST", `/skills/${id}/run`, { input }), at.doc);
      } catch (err) { out.replaceChildren(h("p", { class: "bad" }, err.message)); } finally { run.disabled = false; }
    });
    const show = (r, doc) => {
      shotNames = Object.fromEntries(doc.shots.map((y, i) => [y.id, `Shot ${i + 1}`]));
      const ticks = r.changes.map(c => h("input", { type: "checkbox", checked: true })), where = c => c.shot ? `Shot ${doc.shots.findIndex(y => y.id === c.shot) + 1}` : "Whole video";
      const val = v => typeof v === "string" ? `“${v}”` : typeof v === "object" ? "" : typeof v === "boolean" ? (v ? "on" : "off") : String(v);
      out.replaceChildren(...[r.changes.length > 0 && h("section", { class: "stack" }, h("h3", {}, "Suggested changes"), r.changes.map((c, i) => h("label", { class: "pick" }, ticks[i], h("span", {}, h("strong", {}, `${where(c)}: ${PATHS[c.path] || named(c.path.split(".").pop())} ${val(c.value)}`), h("span", { class: "small dim" }, c.why)))),
        btn("Accept ticked changes", async () => {
          const some = r.changes.filter((_, i) => ticks[i].checked); if (!some.length) return toast("Tick at least one change.");
          const a = await send("POST", "/skills/apply", { doc: x.doc(), changes: some }); if (!a.applied.length) return toast(`Nothing changed: ${a.skipped[0].reason}.`);
          const { skill, version, sha256, input_sha256 } = r.provenance; x.accept(a.doc, `${s.title}: ${plural(a.applied.length, "change")}`, { skill, version, sha256, input_sha256, changes: a.applied.length });
          toast(`${plural(a.applied.length, "change")} made.${a.skipped.length ? ` ${a.skipped.length} skipped: ${a.skipped[0].reason}.` : ""} Undo brings it back.`); list();
        }, "key")), h("section", { class: "stack" }, h("h3", {}, r.changes.length ? "Details" : "Result"), showValue(r.output) || h("p", {}, "Nothing to report.")),
        id === "footage-repair" && btn("Add the repaired copy to footage", async () => { const a = await send("POST", "/assets/from-helper", { file: r.output.file, source: ownAsset(now()) }); x.addAsset(a); toast(`${a.name} is in your footage.`); }, "key")].filter(Boolean));
    };
    box.replaceChildren(h("div", {}, btn("All helpers", () => list(), "plain")), h("h2", {}, s.title), h("p", {}, s.job), h("form", { class: "stack", onsubmit: go }, asks.map(a => a[1]), h("div", { class: "row" }, run)), out,
      h("details", {}, h("summary", {}, "About this helper"), h("div", { class: "stack small", style: "margin-top:8px" }, h("p", {}, h("strong", {}, "Limits. "), s.limits), h("p", {}, h("strong", {}, "When it fails. "), s.fails_when), h("p", {}, h("strong", {}, "It may: "), Object.values(s.permissions).join("; ") || "nothing beyond what you type", "."),
        h("label", { class: "check" }, h("input", { type: "checkbox", checked: s.enabled, onchange: guard(async e => { await send("PATCH", "/skills/" + id, { enabled: e.target.checked }); open(id); }) }), "Turned on"),
        s.versions.length > 1 ? field("Version", select(s.version, Object.fromEntries(s.versions.map(v => [v, v])), guard(async v => { await send("PATCH", "/skills/" + id, { version: v }); open(id); }))) : h("p", { class: "dim" }, `Version ${s.version}`))));
    box.scrollIntoView?.({ block: "start" });
  });
  list(); return box;
}
