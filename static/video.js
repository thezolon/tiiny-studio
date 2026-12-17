"use strict";
/* Video workspace: text or a start image (and optionally an end frame) to a short clip with sound (MiniMax-H3-Turbo).
   The sizes, lengths, steps and frame rate come from the loaded model's own /v1/video/info; MiniMax-H3's are the fallback. */

TOOL_TYPES.video = "Text-to-Video";
const VIDEO_INFO = { canvases: [{ width: 832, height: 480 }, { width: 480, height: 832 }, { width: 1344, height: 768 }, { width: 768, height: 1344 }],
  step_options: [4, 5, 6, 7, 8], default_steps: 7, fps: 24, max_keyframes: 2 };
// the 2026-12 package lists the frame counts each size renders (124, 141, 158 ...); one that lists none takes whole seconds
// up to 7: 8 s and longer fail at once there ("no exported bucket fits", 0.1.38)
const WHOLE_SECONDS = { min: 24, max: 168, step: 24 };
const LENGTHS = [2, 3, 5, 7, 8, 10, 12, 15];  // seconds on offer, where the model has them
const shortSide = (size) => Math.min(...size.split("x").map(Number));
/** A size's shape by its common name: 1344x768 and 832x480 are only nearly 16:9, but that's what people look for. */
function videoShape(size) {
  const [w, h] = size.split("x").map(Number), off = (a) => Math.abs(Math.log((w * a.h) / (h * a.w)));
  const shapes = ASPECTS.filter((a) => a.w);
  return shapes.reduce((b, a) => (off(a) < off(b) ? a : b), shapes[0]).id;
}
const VIDEO_LIMIT = 3600;  // the Tiiny stops a video render after 1 hour (TiinyOS 0.1.38, docs/DEVICE-API.md)
const V = { prompt: store.get("video.prompt", ""), size: store.get("video.size", "832x480"), steps: store.get("video.steps", 4),
  seconds: store.get("video.seconds", 2), first: null, seed: "", view: null, info: store.get("video.info", {}) };

const VideoWS = {
  ...mediaWS({ kind: "video", p: "v", st: V, title: "Videos", empty: "Your videos will collect here.",
    own: (e) => e.kind === "video", jobs: (j) => j.kind === "video",
    queued: (j) => ({ label: `${j.progress || 0}%`, run: true }),
    gate: () => ["video", "video"],
    thumb: (t, e) => { t.title = `${e.params?.prompt || (e.params?.recovered ? "Recovered from the Tiiny" : "Video")}
${e.params?.recovered ? "" : `Took ${fmtSec(e.seconds)} to render · `}${e.params?.size || ""}, ${e.params?.steps || "default"} steps`; } }),
  mounted: false,
  mount(root) {
    this.shell(root, { ico: "i-film", label: "Make video", est: "vEst", foot: [el("span", { id: "vMeta" }), el("span", {}, el("kbd", {}, "Ctrl"), " ", el("kbd", {}, "Enter"))] });
  },
  render() {
    if (!this.mounted) return;
    this.renderGate();
    keepFocus($("#vPanel"), () => $("#vPanel").replaceChildren(...this.panel().filter(Boolean)));
    this.renderFoot(); this.renderStage(); this.renderStrip();
  },
  /** The video model's own options (/v1/video/info), kept for while it isn't loaded; MiniMax-H3's until it has answered once. */
  info() {
    const m = modelForTool("video"), now = loadedInfo(m, () => this.render());
    if (now && now !== V.info) store.set("video.info", V.info = now);
    const i = V.info;
    const list = i.canvases || VIDEO_INFO.canvases, key = (c) => `${c.width}x${c.height}`;
    const steps = i.step_options || VIDEO_INFO.step_options;
    return { name: shortName(m?.id || "MiniMax-H3"), canvases: list.map(key), steps,
      frames: (size) => list.find((c) => key(c) === size)?.frames || i.frames || WHOLE_SECONDS, defSteps: i.default_steps || VIDEO_INFO.default_steps,
      fps: i.fps || VIDEO_INFO.fps, keyframes: i.max_keyframes ?? VIDEO_INFO.max_keyframes, audio: !!i.audio || !i.fps };
  },
  /** The sizes of a shape, smallest first. */
  sizesOf(shape) { return this.info().canvases.filter((c) => videoShape(c) === shape).sort((a, b) => shortSide(a) - shortSide(b)); },
  /** The lengths a size has: the next frame count that covers one is what the Tiiny renders. */
  lengths(size = V.size) {
    const t = this.info(), f = t.frames(size);
    return LENGTHS.filter((s) => s * t.fps > f.min - f.step && s * t.fps <= f.max);
  },
  /** The chosen length, or the nearest this size has; the choice itself stays, for a size that has it. */
  seconds(size = V.size) { const l = this.lengths(size); return l.filter((s) => s <= V.seconds).pop() || l[0]; },
  /** With the 2026-12 package (0.1.62, 4 steps), fitted to 5 s at 480x480 170 s, 8 s there 278 s, 5 s at 768x768 643 s and
   *  5 s at 768x1344 1631 s.
   *  Older ones, measured on 0.1.38 (4 steps): 2 s at 832x480 435 s, 7 s at 832x480 737 s, 5 s at 1344x768 1916 s; 2 s at
   *  832x480 with 7 steps just over 15 min. A clip costs ~5 min whatever its length, then ~1 min per second at 480p; pixels
   *  cost more than linearly (768p is ~5x 480p per second). */
  estimate(size = V.size, seconds = this.seconds(size), steps = V.steps || this.info().defSteps) {
    const t = this.info(), f = t.frames(size), [w, h] = size.split("x").map(Number);
    const frames = f.min + Math.ceil(Math.max(0, seconds * t.fps - f.min) / f.step) * f.step;  // FrameCounts::covering in video.rs
    const n = w * h * frames / 1e6;
    const secs = f === WHOLE_SECONDS ? 314 + 60.4 * seconds * ((w * h) / (832 * 480)) ** 1.75 : 40 + 2.2 * n + 0.08 * n * n;
    return secs * (steps / 4) ** 1.4;
  },
  /** What would finish inside the Tiiny's 1-hour video limit (#80): the smallest size in this shape, the fewest
   *  steps, and as many seconds as fit with some margin. */
  fitAdvice() {
    const size = this.sizesOf(videoShape(V.size))[0] || V.size, steps = Math.min(...this.info().steps);
    const secs = this.lengths(size).filter((s) => s <= this.seconds() && this.estimate(size, s, steps) <= VIDEO_LIMIT * 0.9).pop();
    return secs ? `At ${shortSide(size)}p and ${steps} steps, ${secs} s should fit.` : "";
  },
  renderFoot() {
    const { ready, loads } = this.footModel("video");
    const est = this.estimate(), over = est > VIDEO_LIMIT;  // the render alone counts against the Tiiny's 1-hour limit
    if (!over) V.longOk = false;
    $("#vGo").disabled = !ready || !(V.prompt.trim() || V.first);
    this.setWhy(ready && !(V.prompt.trim() || V.first) ? "Describe the clip, or add a first frame" : "");
    $("#vGoLabel").textContent = loads ? `Queue (loads ${shortName(loads.id)})` : $("#vGoLabel").dataset.label;
    $("#vGo").title = loads ? `${shortName(loads.id)} is loaded when this job's turn comes` : "";
    $("#vEst").textContent = ready ? "~" + fmtSec(est + (loads ? LOAD_EST : 0)) + (over ? " ⚠" : "") : "";
    $("#vEst").title = over ? `Past the Tiiny's 1-hour limit for a video: it would stop unfinished. ${this.fitAdvice()}` : "";
  },
  panel() {
    const rerender = () => this.render(), t = this.info();
    if (!t.canvases.includes(V.size)) V.size = t.canvases.find((c) => c === "832x480") || t.canvases[0];
    if (V.steps && !t.steps.includes(V.steps)) V.steps = 0;
    const shape = videoShape(V.size), shapes = ASPECTS.filter((a) => this.sizesOf(a.id).length);
    const setShape = (id) => {  // the same resolution in another shape, where it has that
      V.size = this.sizesOf(id).find((c) => shortSide(c) === shortSide(V.size)) || this.sizesOf(id)[0];
      store.set("video.size", V.size); rerender();
    };
    const frame = (which, label) => imageSlot({ img: V[which], clear: () => { V[which] = null; rerender(); }, cls: "mesh-src video-frame", key: "video-" + which,
      zone: label, title: label, hint: "Drop, paste or click", take: (f) => this.take(which, f[0]) });
    const prompt = el("textarea", { rows: "4", placeholder: "What happens in the clip: subject, motion, camera, sound…",
      oninput: (e) => { V.prompt = e.target.value; store.set("video.prompt", V.prompt); this.renderFoot(); },
      onkeydown: (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void this.submit(); } }, V.prompt);
    const vm = modelForTool("video");
    return [
      el("div", { class: "hint-line warn", style: "margin:0 0 14px" }, `Video is slow on the Tiiny: about ${fmtSec(this.estimate())} for these settings`
        + (vm && vm.status !== "running" && !S.loading[vm.id] && swapOn("queue") ? `, plus about ${fmtSec(LOAD_EST)} to load ${shortName(vm.id)} (the button's time includes it)` : "") + ". "
        + "The device does nothing else meanwhile; start small."),
      el("div", { class: "field", style: "margin-top:0" }, el("div", { class: "label" }, "Prompt"), el("div", { class: "prompt-wrap" }, prompt)),
      t.keyframes ? el("div", { class: "field" }, el("div", { class: "label" }, "Start from a picture", el("span", { class: "hint" }, "optional")),
        el("div", { class: "video-frames" }, frame("first", "First frame"))) : null,
      el("div", { class: "field" }, el("div", { class: "label" }, "Shape", el("span", { class: "hint" }, V.size.replace("x", " × "))),
        el("div", { class: "aspects", style: `grid-template-columns:repeat(${shapes.length}, 1fr)` },
          shapes.map((a) => el("button", { class: "aspect", "aria-pressed": a.id === shape, onclick: () => setShape(a.id) }, shapeIcon(a.w, a.h), a.id)))),
      el("div", { class: "field" }, el("div", { class: "label" }, "Resolution"),
        this.seg(this.sizesOf(shape).map((c) => [c, `${shortSide(c)}p`]), V.size, (v) => { V.size = v; }, "video.size")),
      el("div", { class: "field" }, el("div", { class: "label" }, "Length", el("span", { class: "hint" }, `${t.fps} fps${t.audio ? " · with sound" : ""}`)),
        this.seg(this.lengths().map((s) => [s, `${s} s`]), this.seconds(), (v) => { V.seconds = v; }, "video.seconds")),
      el("details", { class: "adv" }, el("summary", {}, icon("i-chev"), "Advanced", el("span", { class: "sum" }, `${V.steps || t.defSteps} steps` + (V.seed ? " · seed " + V.seed : ""))),
        el("div", { class: "adv-body" },
          el("div", { class: "field" }, el("div", { class: "label" }, "Steps", el("span", { class: "hint" }, "fewer is faster")),
            this.seg([[0, `Default (${t.defSteps})`], ...t.steps.map((s) => [s, String(s)])], V.steps, (v) => { V.steps = v; }, "video.steps")),
          seedField(V))),
    ];
  },
  take(which, f) {
    if (!f?.type?.startsWith("image/")) return false;
    readImage(f).then((img) => { V[which] = img; if (S.ws !== "video") setWs("video"); else this.render(); }).catch((e) => toast(e.message, "err"));
    return "video frame";
  },
  files(files) { return this.take("first", files.find((x) => x.type.startsWith("image/"))); },
  async fromImage(url) {
    const blob = await (await fetch(url)).blob();
    this.take("first", new File([blob], url.split("/").pop(), { type: blob.type }));
    toast("Loaded as the first frame — describe the motion and hit Make video");
  },
  async submit() {
    if ($("#vGo").disabled) return;
    const est = this.estimate();
    if (est > VIDEO_LIMIT && !V.longOk) {  // a second click starts it anyway
      V.longOk = true;
      toast(`This clip is estimated at ${fmtSec(est)}, but the Tiiny stops a video after 1 hour, so it would end unfinished. ${this.fitAdvice()} Click again to start it anyway.`, "err");
      return;
    }
    const body = { prompt: V.prompt.trim(), size: V.size, seconds: this.seconds(), est: this.estimate() };
    if (V.steps) body.steps = V.steps;
    if (V.first) body.image = V.first.uri;
    if (/^\d+$/.test(V.seed)) body.seed = Number(V.seed);
    try {
      const j = await submitJob("video", body, `Video: ${(body.prompt || V.first?.name || "clip").slice(0, 60)}`);
      V.view = { job: j.id, src: V.first?.uri };
      this.renderStage(); this.renderStrip();
    } catch (e) { toast(e.message, "err"); }
  },

  renderStage() {
    const head = $("#vHead"), stage = $("#vStage");
    releaseVideos(stage);
    const failed = this.failedStage(head);
    if (failed) return stage.replaceChildren(failed);
    const j = this.liveJob();
    if (j) {
      head.replaceChildren(el("div", { class: "crumb" }, el("b", {}, j.status === "queued" ? "Queued" : "Making video"), " · " + (j.label || "")));
      return stage.replaceChildren(pendingCard(j));
    }
    head.replaceChildren(); stage.replaceChildren();
    const e = this.current(this.entries());
    if (!e) {
      stage.append(el("div", { class: "empty" }, el("div", { class: "art" }, icon("i-film")), el("h2", {}, "Make a short video"),
        el("p", {}, `${this.info().name} turns a prompt, or a picture to start from, into a clip with matching sound. `
          + "It's slow on the Tiiny, so try a short one at 480p first."),
        el("div", { class: "steps" }, el("span", {}, el("b", {}, "1"), "Describe it"), el("span", {}, el("b", {}, "2"), "Add a first frame (optional)"), el("span", {}, el("b", {}, "3"), "Download MP4"))));
      return;
    }
    V.view = { id: e.id };
    const url = "/images/" + e.outputs[0], p = e.params;
    head.append(el("div", { class: "crumb" }, el("b", {}, "Video"), " · " + timeAgo(e.created)), el("div", { class: "spacer" }),
      el("div", { class: "toolbar" },
        el("a", { class: "tb primary", href: url, download: `tiiny-video-${e.id}.mp4` }, icon("i-down"), el("span", { class: "lbl" }, "Download MP4")),
        showInFolderBtn(e.id),
        el("button", { class: "tb", onclick: () => this.reuse(e) }, icon("i-copy"), el("span", { class: "lbl" }, "Reuse")),
        el("button", { class: "tb danger", title: "Delete", "aria-label": "Delete", onclick: () => this.del(e) }, icon("i-trash"))));
    stage.append(el("div", { class: "video-result" },
      el("video", { class: "video-player", src: url, controls: true, autoplay: !REDUCED_MOTION, loop: !REDUCED_MOTION, playsinline: true }),
      p.prompt || p.recovered ? el("div", { class: "prompt-echo" }, p.prompt || "Recovered from the Tiiny") : null,
      el("div", { class: "meta-line" },
        el("span", {}, el("b", {}, p.recovered ? "Saved from the Tiiny after it finished" : `This clip took ${fmtSec(e.seconds)} to render`)),
        el("span", {}, shortName(p.model || "")),
        el("span", {}, p.size), el("span", {}, `${e.duration || p.seconds} s`), el("span", {}, p.steps ? `${p.steps} steps` : "default steps"),
        e.sources?.length ? el("span", {}, "from a picture") : null,
        p.seed != null ? el("span", {}, "seed " + p.seed) : null)));
  },
  async reuse(e) {
    const p = e.params;
    Object.assign(V, { prompt: p.prompt || "", size: p.size || V.size, seconds: p.seconds || V.seconds, steps: p.steps || 0, first: null });
    if (e.sources?.[0]) {
      const blob = await (await fetch("/images/" + e.sources[0])).blob();
      V.first = await readImage(new File([blob], e.sources[0], { type: blob.type }));
    }
    this.render();
  },
};
