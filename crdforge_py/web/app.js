/* crdforge docs web page: page routing, terminal demos, interactive widgets. */
(() => {
  "use strict";

  // ---------- helpers ----------
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v == null || v === false) continue;
        if (k === "class") el.className = v;
        else if (k === "html") el.innerHTML = v;
        else if (k === "text") el.textContent = v;
        else if (k.startsWith("on") && typeof v === "function") {
          el.addEventListener(k.slice(2).toLowerCase(), v);
        } else if (k === "style" && typeof v === "object") {
          Object.assign(el.style, v);
        } else if (v === true) el.setAttribute(k, "");
        else el.setAttribute(k, v);
      }
    }
    for (const kid of kids) {
      if (kid == null || kid === false) continue;
      if (Array.isArray(kid)) kid.forEach((x) => x != null && el.appendChild(typeof x === "string" ? document.createTextNode(x) : x));
      else el.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid);
    }
    return el;
  }
  function clone(o) { return JSON.parse(JSON.stringify(o == null ? {} : o)); }
  function debounce(fn, ms) {
    let t = null;
    return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
  }
  async function api(path, opts) {
    const res = await fetch(path, opts);
    if (!res.ok) {
      let msg = res.statusText;
      try { const j = await res.json(); if (j && j.error) msg = j.error; } catch (e) {}
      throw new Error(msg);
    }
    return res.json();
  }
  function postJSON(path, body) {
    return api(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }
  function pathKey(path) { return path.map(String).join("\u0001"); }
  function getAt(obj, path) {
    let cur = obj;
    for (const p of path) {
      if (cur == null || typeof cur !== "object") return undefined;
      cur = cur[p];
    }
    return cur;
  }
  function setAt(obj, path, val) {
    if (!path.length) return;
    let cur = obj;
    for (let i = 0; i < path.length - 1; i++) {
      const k = path[i];
      if (cur[k] == null || typeof cur[k] !== "object") {
        cur[k] = typeof path[i + 1] === "number" ? [] : {};
      }
      cur = cur[k];
    }
    const last = path[path.length - 1];
    if (val === undefined) {
      if (Array.isArray(cur)) cur.splice(last, 1);
      else delete cur[last];
    } else cur[last] = val;
  }
  function deepDelete(root, path) {
    if (!path.length) return;
    const parent = path.length === 1 ? root : getAt(root, path.slice(0, -1));
    if (parent == null || typeof parent !== "object") return;
    const last = path[path.length - 1];
    if (Array.isArray(parent)) parent.splice(last, 1);
    else delete parent[last];
  }
  function isEmptyVal(v) {
    return v == null ||
      (typeof v === "object" && !Array.isArray(v) && Object.keys(v).length === 0) ||
      (Array.isArray(v) && v.length === 0);
  }
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(() => true).catch(() => fallbackCopy(text));
    }
    return Promise.resolve(fallbackCopy(text));
  }
  function fallbackCopy(text) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  // ---------- markdown ----------
  function inlineMd(s) {
    s = esc(s);
    s = s.replace(/`([^`]+)`/g, (_, c) => "<code>" + c + "</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_, t, u) => {
      if (/^(https?:|#|\/)/.test(u)) return '<a href="' + u + '">' + t + "</a>";
      return t;
    });
    return s;
  }
  function mdToHtml(md) {
    const lines = String(md || "").split("\n");
    const out = [];
    let i = 0;
    let para = [];
    const flushPara = () => {
      if (para.length) { out.push("<p>" + inlineMd(para.join(" ")) + "</p>"); para = []; }
    };
    while (i < lines.length) {
      const raw = lines[i];
      if (raw.trim().startsWith("```")) {
        flushPara();
        const buf = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith("```")) { buf.push(lines[i]); i++; }
        i++;
        out.push("<pre><code>" + esc(buf.join("\n")) + "</code></pre>");
        continue;
      }
      if (!raw.trim()) { flushPara(); i++; continue; }
      let m = raw.match(/^(#{1,3})\s+(.*)$/);
      if (m) {
        flushPara();
        const lvl = m[1].length;
        out.push("<h" + lvl + ">" + inlineMd(m[2].trim()) + "</h" + lvl + ">");
        i++; continue;
      }
      if (/^\s*>\s?/.test(raw)) {
        flushPara();
        const buf = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
          buf.push(lines[i].replace(/^\s*>\s?/, ""));
          i++;
        }
        out.push("<blockquote>" + inlineMd(buf.join(" ")) + "</blockquote>");
        continue;
      }
      if (/^\s*[-*]\s+/.test(raw)) {
        flushPara();
        const items = [];
        while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
          let text = lines[i].replace(/^\s*[-*]\s+/, "");
          i++;
          while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*[-*]\s+/.test(lines[i])) {
            text += " " + lines[i].trim(); i++;
          }
          items.push("<li>" + inlineMd(text) + "</li>");
        }
        out.push("<ul>" + items.join("") + "</ul>");
        continue;
      }
      if (raw.trim().startsWith("|")) {
        flushPara();
        const rows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          rows.push(lines[i].trim()); i++;
        }
        const cells = (r) => r.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
        const isSep = (r) => cells(r).every((c) => /^:?-{2,}:?$/.test(c));
        let html = "<table>";
        let first = true;
        for (const r of rows) {
          if (isSep(r)) continue;
          const cs = cells(r);
          if (first) {
            html += "<thead><tr>" + cs.map((c) => "<th>" + inlineMd(c) + "</th>").join("") + "</tr></thead><tbody>";
            first = false;
          } else {
            html += "<tr>" + cs.map((c) => "<td>" + inlineMd(c) + "</td>").join("") + "</tr>";
          }
        }
        html += "</tbody></table>";
        out.push(html);
        continue;
      }
      para.push(raw.trim());
      i++;
    }
    flushPara();
    return out.join("\n");
  }

  // ---------- demo player ----------
  class DemoPlayer {
    constructor(demo) {
      this.demo = demo || {};
      this.frames = (this.demo.frames || []).filter((f) => f && f.lines);
      this.idx = 0;
      this.playing = false;
      this.speed = 1;
      this.timer = null;
      this.lineTimers = [];
      this.userPaused = false;
      this.visible = true;
      this.build();
    }
    build() {
      this.titleEl = h("span", { class: "term-title", text: this.demo.title || "demo" });
      this.keyEl = h("span", { class: "key-pill", text: "ready" });
      this.screenEl = h("div", { class: "term-screen demo-screen" });
      this.dotsEl = h("div", { class: "demo-dots" });
      this.fillEl = h("i");
      this.progressEl = h("div", { class: "demo-progress" }, this.fillEl);
      this.playBtn = h("button", { class: "btn small primary", title: "Play / pause", onclick: () => this.toggle() }, "▶");
      this.el = h("div", { class: "term" },
        h("div", { class: "term-bar" },
          h("div", { class: "term-dots" }, h("i"), h("i"), h("i")),
          h("span", { class: "term-title", text: "crdforge · demo" }),
          h("span", { class: "grow" }),
          this.titleEl
        ),
        this.screenEl,
        h("div", { class: "term-foot" },
          this.keyEl,
          this.dotsEl,
          this.progressEl,
          h("div", { class: "demo-controls" },
            h("button", { class: "btn small", title: "Previous frame", onclick: () => this.step(-1) }, "◀"),
            this.playBtn,
            h("button", { class: "btn small", title: "Next frame", onclick: () => this.step(1) }, "▶|"),
            h("button", { class: "btn small", title: "Replay", onclick: () => this.replay() }, "↻"),
            h("button", { class: "btn small", title: "Speed", onclick: () => this.cycleSpeed() }, "1×")
          )
        )
      );
      this.speedBtn = this.el.querySelector(".demo-controls .btn:last-child");
      this.frames.forEach((_, i) => {
        const dot = h("i", { title: "Frame " + (i + 1), onclick: () => { this.pause(); this.show(i); } });
        this.dotsEl.appendChild(dot);
      });
      if (this.frames.length) this.show(0, false);
      if ("IntersectionObserver" in window) {
        this.io = new IntersectionObserver((entries) => {
          for (const e of entries) {
            this.visible = e.isIntersecting;
            if (this.visible && !this.userPaused) this.play();
            else if (!this.visible) this.clearTimer();
          }
        }, { threshold: 0.15 });
        this.io.observe(this.el);
      } else {
        setTimeout(() => { if (!this.userPaused) this.play(); }, 400);
      }
    }
    clearLineTimers() { this.lineTimers.forEach(clearTimeout); this.lineTimers = []; }
    clearTimer() { if (this.timer) { clearTimeout(this.timer); this.timer = null; } }
    show(i, animate = true) {
      if (!this.frames.length) return;
      this.idx = (i + this.frames.length) % this.frames.length;
      const frame = this.frames[this.idx];
      this.clearLineTimers();
      this.screenEl.innerHTML = "";
      frame.lines.forEach((line, n) => {
        let cls = "t-text";
        let text = line;
        if (text.startsWith("▸")) cls = "t-sel";
        else if (text.startsWith("$ ")) cls = "t-cmd";
        else if (text.startsWith("# ")) cls = "t-dim";
        const div = h("div", { class: "demo-line " + cls, text: text || " " });
        if (animate) {
          div.style.animationDelay = Math.round(n * 55 / this.speed) + "ms";
          div.classList.add("vis");
        } else {
          div.style.animation = "none";
        }
        this.screenEl.appendChild(div);
      });
      this.keyEl.textContent = frame.key && frame.key.trim() ? frame.key : "…";
      this.keyEl.classList.remove("pulse");
      void this.keyEl.offsetWidth;
      this.keyEl.classList.add("pulse");
      setTimeout(() => this.keyEl.classList.remove("pulse"), 420);
      $$("i", this.dotsEl).forEach((d, n) => d.classList.toggle("on", n === this.idx));
      this.screenEl.scrollTop = 0;
      this.fillEl.style.width = (((this.idx + 1) / this.frames.length) * 100) + "%";
      this.playBtn.textContent = this.playing ? "⏸" : "▶";
    }
    scheduleNext() {
      this.clearTimer();
      if (!this.playing) return;
      const frame = this.frames[this.idx];
      const dur = (1100 + frame.lines.length * 120) / this.speed;
      this.timer = setTimeout(() => {
        if (!this.playing) return;
        this.show((this.idx + 1) % this.frames.length, true);
        this.scheduleNext();
      }, dur);
    }
    play() {
      if (!this.frames.length) return;
      this.playing = true;
      this.playBtn.textContent = "⏸";
      this.scheduleNext();
    }
    pause() {
      this.playing = false;
      this.clearTimer();
      this.playBtn.textContent = "▶";
    }
    toggle() {
      if (this.playing) { this.userPaused = true; this.pause(); }
      else { this.userPaused = false; this.play(); }
    }
    step(d) {
      this.userPaused = true;
      this.pause();
      this.show(this.idx + d, true);
    }
    replay() {
      this.userPaused = false;
      this.show(0, true);
      this.play();
    }
    cycleSpeed() {
      this.speed = this.speed === 1 ? 2 : this.speed === 2 ? 0.5 : 1;
      this.speedBtn.textContent = this.speed + "×";
      if (this.playing) this.scheduleNext();
    }
    destroy() {
      this.pause();
      this.clearLineTimers();
      if (this.io) this.io.disconnect();
    }
  }

  // ============================================================
  // Interactive mini TUI
  // ============================================================
  async function mountTui(container, cfg) {
    let dead = false;
    const st = {
      key: cfg.kind || "cluster",
      crd: null,
      children: [],
      values: clone(cfg.preset || {}),
      expanded: new Set(),
      rows: [],
      sel: 0,
      pane: "help",
      comments: true,
      screen: "browser",
      yaml: "",
      warnings: [],
      path: "",
      editing: null,
      filter: "",
      msg: "",
      loading: true,
      error: "",
    };
    const wrap = h("div", { class: "tui-wrap" });
    const term = h("div", { class: "term", tabindex: "0" });
    const layout = h("div", { class: "tui-layout" });
    const treePane = h("div", { class: "tui-tree-pane" });
    const side = h("div", { class: "tui-side" });
    layout.append(treePane, side);
    const modalHost = h("div");
    const actions = h("div", { class: "tui-actions" });
    term.append(layout, modalHost, actions);
    wrap.appendChild(term);
    container.appendChild(wrap);
    const note = h("div", { class: "widget-note", html: "Click the terminal, then use the keys. It uses the real bundled schema and the real YAML emitter through the local API." });
    container.appendChild(note);

    const emit = debounce(async () => {
      if (!st.crd || dead) return;
      try {
        const res = await postJSON("/api/emit", {
          key: st.key, values: st.values, comments: st.comments, indent: 2, wrap: 78,
        });
        if (dead) return;
        st.yaml = res.yaml || "";
        st.warnings = res.warnings || [];
      } catch (e) {
        st.yaml = "# error: " + e.message;
        st.warnings = [];
      }
      renderAll();
    }, 130);

    function setupSchema(schemaData) {
      st.crd = schemaData;
      st.children = (schemaData.root && schemaData.root.kind && schemaData.root.kind.children) || [];
      // expand metadata and containers that already hold values
      st.expanded = new Set();
      function expandWithData(dirs, base, valuesObj) {
        for (const d of dirs) {
          const path = base.concat([d.name]);
          const v = getAt(valuesObj, path);
          if (d.kind.ty === "object" && d.kind.children && v && typeof v === "object" && !Array.isArray(v) && Object.keys(v).length) {
            st.expanded.add(pathKey(path));
            expandWithData(d.kind.children, path, valuesObj);
          } else if (d.kind.ty === "array" && d.kind.item && d.kind.item.ty === "object" && Array.isArray(v)) {
            st.expanded.add(pathKey(path));
            v.forEach((item, i) => {
              const ip = path.concat([i]);
              st.expanded.add(pathKey(ip));
              if (d.kind.item.children) expandWithData(d.kind.item.children, ip, valuesObj);
            });
          }
        }
      }
      expandWithData(st.children, [], st.values);
      for (const name of ["metadata", ...(cfg.start_expanded || [])]) {
        const d = st.children.find((c) => c.name === name);
        if (d && (d.kind.children || d.kind.ty === "array")) st.expanded.add(pathKey([name]));
      }
      st.path = defaultPath();
      rebuild();
      emit();
    }

    function defaultPath() {
      const name = st.values && st.values.metadata && st.values.metadata.name;
      const kind = (st.crd && st.crd.kind ? st.crd.kind : "manifest").toLowerCase();
      return name ? name + ".yaml" : kind + ".yaml";
    }

    function buildRows() {
      const rows = [];
      const filter = st.filter.trim().toLowerCase();
      function walk(dirs, base, depth) {
        for (const d of dirs) {
          const path = base.concat([d.name]);
          const k = d.kind;
          const pk = pathKey(path);
          const expanded = st.expanded.has(pk);
          const v = getAt(st.values, path);
          rows.push({ dir: d, path, depth, expanded, isContainer: !!(k.children || k.ty === "array" || k.ty === "map") });
          if (!expanded) continue;
          if (k.ty === "object" && k.children) {
            walk(k.children, path, depth + 1);
          } else if (k.ty === "array" && k.item) {
            const arr = Array.isArray(v) ? v : [];
            arr.forEach((item, i) => {
              const ip = path.concat([i]);
              const ik = k.item;
              if (ik.ty === "object" && ik.children) {
                rows.push({
                  dir: { name: "[" + i + "]", description: k.item_description || "", kind: ik, required: false, isIndex: true },
                  path: ip, depth: depth + 1, expanded: st.expanded.has(pathKey(ip)), isContainer: true,
                });
                if (st.expanded.has(pathKey(ip))) walk(ik.children, ip, depth + 2);
              } else {
                rows.push({
                  dir: { name: "[" + i + "]", description: k.item_description || "", kind: ik, required: false, isIndex: true, isScalarItem: true },
                  path: ip, depth: depth + 1, expanded: false, isContainer: false,
                });
              }
            });
          } else if (k.ty === "map") {
            const obj = v && typeof v === "object" && !Array.isArray(v) ? v : {};
            for (const mk of Object.keys(obj)) {
              const mp = path.concat([mk]);
              rows.push({
                dir: { name: mk, description: "map entry", kind: k.item || { ty: "str", type_name: "string" }, required: false, isIndex: true },
                path: mp, depth: depth + 1, expanded: false, isContainer: false,
              });
            }
          }
        }
      }
      walk(st.children, [], 0);
      if (filter) {
        return rows.filter((r) => r.dir.name.toLowerCase().includes(filter) || pathKey(r.path).toLowerCase().includes(filter));
      }
      return rows;
    }

    function rebuild() {
      st.rows = buildRows();
      if (st.sel >= st.rows.length) st.sel = Math.max(0, st.rows.length - 1);
      renderAll();
    }

    function selRow() { return st.rows[st.sel] || null; }

    function typeLabel(k) { return k.type_name || k.ty || "value"; }

    function previewFor(row) {
      const k = row.dir.kind;
      const v = getAt(st.values, row.path);
      if (k.ty === "object" && k.children) {
        if (v && typeof v === "object" && Object.keys(v).length) return "{" + Object.keys(v).slice(0, 3).join(", ") + (Object.keys(v).length > 3 ? ", …}" : "}");
        return "object";
      }
      if (k.ty === "array") {
        const n = Array.isArray(v) ? v.length : 0;
        return n ? "[" + n + " item" + (n === 1 ? "" : "s") + "]" : "array";
      }
      if (k.ty === "map") {
        const n = v && typeof v === "object" ? Object.keys(v).length : 0;
        return n ? "{" + n + " key" + (n === 1 ? "" : "s") + "}" : "map";
      }
      if (v === undefined || v === "") return typeLabel(k);
      if (typeof v === "object") return JSON.stringify(v);
      return String(v);
    }

    function renderTree() {
      treePane.innerHTML = "";
      const head = h("div", { class: "tui-pane-head" },
        h("span", { class: "kind", text: st.crd ? st.crd.kind : "…" }),
        h("span", { text: st.crd ? st.crd.api_version : st.error || "loading" }),
        h("span", { class: "grow", style: { flex: "1" } }),
        (() => {
          const inp = h("input", { class: "tui-filter", placeholder: "/ filter fields", value: st.filter, oninput: (e) => { st.filter = e.target.value; rebuild(); } });
          inp.addEventListener("keydown", (e) => { if (e.key === "Escape") { st.filter = ""; inp.value = ""; rebuild(); inp.blur(); } });
          return inp;
        })()
      );
      treePane.appendChild(head);
      const tree = h("div", { class: "tui-tree" });
      if (st.loading) tree.appendChild(h("div", { class: "s-empty", text: "loading schema…" }));
      else if (st.error) tree.appendChild(h("div", { class: "s-empty", text: st.error }));
      else if (!st.rows.length) tree.appendChild(h("div", { class: "s-empty", text: st.filter ? "no matching fields" : "no fields" }));
      st.rows.forEach((row, i) => {
        const k = row.dir.kind;
        let caret = " ";
        if (row.isContainer && (k.children || k.ty === "array" || k.ty === "map")) caret = row.expanded ? "▾" : "▸";
        const v = getAt(st.values, row.path);
        const nameEl = h("span", { class: "fname", text: row.dir.name });
        const valEl = h("span", { class: "fval", text: previewFor(row) });
        const reqEl = row.dir.required && isEmptyVal(v) ? h("span", { class: "freq", text: "*" }) : null;
        const div = h("div", {
          class: "tui-row depth-" + Math.min(row.depth, 8) + (i === st.sel ? " selected" : ""),
          onclick: (e) => { if (e.detail === 1) { st.sel = i; renderAll(); } },
          ondblclick: () => { st.sel = i; activate(); },
        }, h("span", { class: "tw", text: caret }), nameEl, valEl, reqEl);
        tree.appendChild(div);
      });
      treePane.appendChild(tree);
      // keep selected row visible
      const selEl = tree.querySelector(".tui-row.selected");
      if (selEl && selEl.scrollIntoView) selEl.scrollIntoView({ block: "nearest" });
    }

    function renderSide() {
      side.innerHTML = "";
      const labels = { help: "help", yaml: "yaml", off: "hidden" };
      side.appendChild(h("div", { class: "tui-pane-head" },
        h("span", { text: "v: " + labels[st.pane] }),
        h("span", { class: "grow", style: { flex: "1" } }),
        h("span", { text: "c: comments " + (st.comments ? "ON" : "OFF") })
      ));
      const body = h("div", { class: "tui-side-body" });
      if (st.pane === "help") {
        const row = selRow();
        if (row) {
          const d = row.dir;
          body.appendChild(h("div", { class: "tui-help-title", text: d.name }));
          body.appendChild(h("div", { class: "tui-help-desc", text: d.description || "(no description in the CRD schema)" }));
          const meta = [
            ["type", typeLabel(d.kind)],
            ["required", d.required ? "yes" : "no"],
          ];
          if (d.kind.ty === "array" && d.kind.item) meta.push(["items", typeLabel(d.kind.item)]);
          if (d.default != null) meta.push(["default", d.default]);
          if (d.kind.pattern) meta.push(["pattern", d.kind.pattern]);
          if (d.kind.values && d.kind.values.length) meta.push(["values", d.kind.values.join(", ")]);
          const mEl = h("div", { class: "tui-meta" });
          meta.forEach(([a, b]) => mEl.appendChild(h("div", {}, h("b", { text: a + ": " }), String(b))));
          body.appendChild(mEl);
        } else if (st.crd) {
          body.appendChild(h("div", { class: "tui-help-title", text: st.crd.kind }));
          body.appendChild(h("div", { class: "tui-help-desc", text: st.crd.description || "" }));
        }
      } else if (st.pane === "yaml") {
        body.appendChild(h("pre", { text: st.yaml || "# (empty)" }));
        if (st.warnings && st.warnings.length) {
          const w = h("div", { class: "tui-warn" });
          st.warnings.forEach((x) => w.appendChild(h("div", { text: "⚠ " + x })));
          body.appendChild(w);
        }
      }
      side.appendChild(body);
    }

    function renderModal() {
      modalHost.innerHTML = "";
      const ed = st.editing;
      if (!ed) return;
      const k = ed.row.dir.kind;
      const host = h("div", { class: "tui-modal" });
      const title = "enter " + (k.ty === "enum" || k.ty === "bool" ? "value" : "value") + " for " + pathKey(ed.row.path).replace(/\u0001/g, ".");
      host.appendChild(h("div", { class: "m-title", text: title }));
      if (ed.mode === "enum") {
        const list = h("div", { class: "tui-enum-list" });
        ed.values.forEach((val, i) => {
          list.appendChild(h("div", {
            class: "tui-enum-item" + (i === ed.idx ? " on" : ""),
            text: (i === ed.idx ? "▸ " : "  ") + val,
            onclick: () => { ed.idx = i; renderModal(); },
            ondblclick: () => { commitEnum(); },
          }));
        });
        host.appendChild(list);
        host.appendChild(h("div", { class: "m-hint", text: "↑↓ pick · Enter save · Esc cancel" }));
        const bar = h("div", { class: "k-actions" },
          h("button", { class: "btn primary small", onclick: commitEnum }, "Save"),
          h("button", { class: "btn small", onclick: () => { ed.mode = "text"; ed.modeFromEnum = true; renderModal(); } }, "Type custom…"),
          h("button", { class: "btn small", onclick: () => { st.editing = null; renderAll(); } }, "Cancel")
        );
        host.appendChild(bar);
      } else {
        const multiline = ed.multiline;
        const inp = multiline
          ? h("textarea", { spellcheck: "false" })
          : h("input", { type: "text", spellcheck: "false" });
        inp.value = ed.value;
        inp.addEventListener("input", () => { ed.value = inp.value; });
        inp.addEventListener("keydown", (e) => {
          if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); st.editing = null; renderAll(); }
          if (e.key === "Enter" && (!multiline || e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); commitText(); }
        });
        host.appendChild(inp);
        if (ed.error) host.appendChild(h("div", { class: "m-error", text: ed.error }));
        host.appendChild(h("div", { class: "m-hint", text: multiline ? "Ctrl+Enter: save · Esc: cancel" : "Enter: save · Esc: cancel · empty clears the field" }));
        host.appendChild(h("div", { class: "k-actions" },
          h("button", { class: "btn primary small", onclick: commitText }, "Save"),
          h("button", { class: "btn small", onclick: () => { st.editing = null; renderAll(); } }, "Cancel")
        ));
        setTimeout(() => { try { inp.focus(); inp.select && inp.select(); } catch (e) {} }, 0);
      }
      modalHost.appendChild(host);
    }

    function openEditor(row) {
      const k = row.dir.kind;
      if (k.ty === "enum" || k.ty === "bool") {
        const values = k.ty === "bool" ? ["true", "false"] : k.values;
        const cur = getAt(st.values, row.path);
        let idx = 0;
        if (k.ty === "bool") idx = cur === true || cur === "true" ? 0 : 1;
        else idx = Math.max(0, values.indexOf(cur));
        st.editing = { row, mode: "enum", values, idx, value: cur };
        renderModal();
        return;
      }
      const cur = getAt(st.values, row.path);
      let value = "";
      let multiline = false;
      if (k.ty === "map") {
        value = JSON.stringify(cur && typeof cur === "object" ? cur : {}, null, 2);
        multiline = true;
        st.editing = { row, mode: "map", value, multiline, json: true, jsonExpect: "object" };
      } else if (k.ty === "array") {
        value = JSON.stringify(Array.isArray(cur) ? cur : [], null, 2);
        multiline = true;
        st.editing = { row, mode: "array", value, multiline, json: true, jsonExpect: "array" };
      } else if (k.ty === "freeform") {
        value = cur == null ? "" : (typeof cur === "string" ? cur : JSON.stringify(cur, null, 2));
        multiline = true;
        st.editing = { row, mode: "freeform", value, multiline, json: false };
      } else {
        const isArrItem = Array.isArray(getAt(st.values, row.path.slice(0, -1)));
        if (isArrItem) {
          const container = getAt(st.values, row.path.slice(0, -1));
          value = container[row.path[row.path.length - 1]];
          value = value == null ? "" : String(value);
        } else {
          value = cur == null ? "" : String(cur);
        }
        st.editing = { row, mode: "text", value, multiline: false };
      }
      renderModal();
    }

    function commitEnum() {
      const ed = st.editing;
      if (!ed) return;
      const k = ed.row.dir.kind;
      const picked = ed.values[ed.idx];
      const val = k.ty === "bool" ? picked === "true" : picked;
      setAt(st.values, ed.row.path, val);
      st.editing = null;
      rebuild();
      emit();
    }

    function commitText() {
      const ed = st.editing;
      if (!ed) return;
      const k = ed.row.dir.kind;
      const raw = ed.value;
      let val;
      if (ed.json) {
        try {
          val = JSON.parse(raw.trim() || (ed.jsonExpect === "array" ? "[]" : "{}"));
        } catch (e) {
          ed.error = "invalid JSON: " + e.message;
          renderModal();
          return;
        }
        if (ed.jsonExpect === "array" && !Array.isArray(val)) {
          ed.error = "expected a JSON array"; renderModal(); return;
        }
        if (ed.jsonExpect === "object" && (typeof val !== "object" || Array.isArray(val))) {
          ed.error = "expected a JSON object"; renderModal(); return;
        }
      } else if (ed.mode === "freeform") {
        const t = raw.trim();
        if (!t) val = undefined;
        else {
          try { val = JSON.parse(t); }
          catch (e) {
            // keep multi-line text as a scalar string for the demo
            val = raw;
          }
        }
      } else {
        const t = raw.trim();
        if (t === "") val = undefined;
        else if (t.includes("{{")) val = t;
        else if (k.ty === "int") {
          if (!/^[+-]?\d+$/.test(t)) { ed.error = "'" + t + "' is not an integer"; renderModal(); return; }
          val = parseInt(t, 10);
        } else if (k.ty === "number") {
          if (isNaN(Number(t))) { ed.error = "'" + t + "' is not a number"; renderModal(); return; }
          val = Number(t);
        } else {
          if (k.pattern) {
            try {
              const re = new RegExp(k.pattern);
              if (!re.test(t)) { ed.error = "value does not match the documented pattern: " + k.pattern; renderModal(); return; }
            } catch (e) {}
          }
          val = t;
        }
      }
      setAt(st.values, ed.row.path, val);
      if (val === undefined) deepDelete(st.values, ed.row.path);
      st.editing = null;
      rebuild();
      emit();
    }

    function activate() {
      const row = selRow();
      if (!row) return;
      const k = row.dir.kind;
      const pk = pathKey(row.path);
      if (k.ty === "object" && k.children) {
        if (st.expanded.has(pk)) st.expanded.delete(pk); else st.expanded.add(pk);
        rebuild();
        return;
      }
      if (k.ty === "array") {
        const item = k.item || { ty: "str" };
        if (item.ty === "object" && item.children) {
          let arr = getAt(st.values, row.path);
          if (!Array.isArray(arr)) { arr = []; setAt(st.values, row.path, arr); }
          arr.push({});
          st.expanded.add(pk);
          st.expanded.add(pathKey(row.path.concat([arr.length - 1])));
          rebuild(); emit();
        } else {
          let arr = getAt(st.values, row.path);
          if (!Array.isArray(arr)) { arr = []; setAt(st.values, row.path, arr); }
          arr.push("");
          st.expanded.add(pk);
          st.sel = st.rows.findIndex((r) => pathKey(r.path) === pathKey(row.path.concat([arr.length - 1])));
          rebuild();
          const nr = st.rows.find((r) => pathKey(r.path) === pathKey(row.path.concat([arr.length - 1])));
          if (nr) openEditor(nr);
        }
        return;
      }
      openEditor(row);
    }

    function collapse() {
      const row = selRow();
      if (!row) return;
      const pk = pathKey(row.path);
      if (row.expanded && st.expanded.has(pk)) {
        st.expanded.delete(pk);
        rebuild();
        return;
      }
      if (row.path.length > 1) {
        for (let i = st.rows.length - 1; i >= 0; i--) {
          const r = st.rows[i];
          if (r.path.length < row.path.length && pathKey(row.path).startsWith(pathKey(r.path) + "\u0001")) {
            st.sel = i; renderAll(); break;
          }
        }
      }
    }

    function clearSel() {
      const row = selRow();
      if (!row) return;
      deepDelete(st.values, row.path);
      st.msg = "cleared " + pathKey(row.path).replace(/\u0001/g, ".");
      rebuild(); emit();
    }

    function deleteSel() {
      const row = selRow();
      if (!row) return;
      const path = row.path;
      const last = path[path.length - 1];
      if (typeof last === "number") {
        const parent = getAt(st.values, path.slice(0, -1));
        if (Array.isArray(parent)) {
          parent.splice(last, 1);
          st.msg = "deleted item";
          rebuild(); emit();
          return;
        }
      }
      st.msg = "select an array item to delete (x clears a field)";
      renderAll();
    }

    function cycleView() {
      st.pane = st.pane === "help" ? "yaml" : st.pane === "yaml" ? "off" : "help";
      st.msg = "view: " + ({ help: "field help", yaml: "live YAML", off: "hidden" })[st.pane];
      renderAll();
    }

    function toggleComments() {
      st.comments = !st.comments;
      st.msg = "comments " + (st.comments ? "ON" : "OFF");
      emit(); renderAll();
    }

    function openGenerate() {
      st.path = defaultPath();
      st.screen = "generate";
      emit();
      renderAll();
    }

    function writeFile() {
      if (!st.path.trim()) { st.msg = "enter a file path"; renderAll(); return; }
      st.screen = "done";
      renderAll();
    }

    function onKey(e) {
      const tg = e.target && e.target.tagName;
      if ((tg === "INPUT" || tg === "TEXTAREA" || tg === "SELECT") && !modalHost.contains(e.target)) return;
      if (st.editing) {
        const ed = st.editing;
        if (ed.mode === "enum") {
          if (e.key === "ArrowUp" || e.key === "ArrowDown") {
            e.preventDefault();
            ed.idx = (ed.idx + (e.key === "ArrowUp" ? -1 : 1) + ed.values.length) % ed.values.length;
            renderModal();
          } else if (e.key === "Enter") { e.preventDefault(); commitEnum(); }
          else if (e.key === "Escape") { e.preventDefault(); st.editing = null; renderAll(); }
        }
        return;
      }
      if (st.screen === "generate" || st.screen === "done") {
        if (e.key === "Escape") { e.preventDefault(); st.screen = "browser"; renderAll(); }
        else if (e.key === "Enter" && st.screen === "generate" && e.target.tagName !== "INPUT") { e.preventDefault(); writeFile(); }
        return;
      }
      const key = e.key;
      let handled = true;
      if (key === "ArrowUp") { st.sel = Math.max(0, st.sel - 1); rebuild(); }
      else if (key === "ArrowDown") { st.sel = Math.min(Math.max(0, st.rows.length - 1), st.sel + 1); rebuild(); }
      else if (key === "ArrowRight" || key === "Enter") { if (key === "ArrowRight") { const r = selRow(); if (r && r.isContainer) { st.expanded.add(pathKey(r.path)); rebuild(); } else activate(); } else activate(); }
      else if (key === "ArrowLeft") collapse();
      else if (key === "x") clearSel();
      else if (key === "d" || key === "Delete") deleteSel();
      else if (key === "c") toggleComments();
      else if (key === "v") cycleView();
      else if (key === "g") openGenerate();
      else if (key === "Escape") { if (st.filter) { st.filter = ""; } rebuild(); }
      else if (key === "/") {
        e.preventDefault();
        const f = treePane.querySelector(".tui-filter");
        if (f) f.focus();
        return;
      }
      else handled = false;
      if (handled) e.preventDefault();
    }

    function renderActions() {
      actions.innerHTML = "";
      if (st.screen === "generate") {
        actions.appendChild(h("span", { class: "hint", text: "Enter: write file · Esc: back" }));
        return;
      }
      if (st.screen === "done") {
        actions.appendChild(h("span", { class: "hint", text: "written" }));
        const b = h("button", { class: "btn small primary", onclick: () => { st.screen = "browser"; renderAll(); } }, "r: back to browser");
        actions.appendChild(b);
        return;
      }
      const keys = [
        ["↑", "up"], ["↓", "down"], ["←", "collapse"], ["Open", "enter"],
        ["x", "clear"], ["d", "delete"], ["c", "comments"], ["v", "view"], ["g", "generate"],
      ];
      keys.forEach(([label, act]) => {
        actions.appendChild(h("button", {
          class: "btn keybtn", title: act,
          onclick: () => {
            term.focus();
            if (act === "up") { st.sel = Math.max(0, st.sel - 1); rebuild(); }
            else if (act === "down") { st.sel = Math.min(Math.max(0, st.rows.length - 1), st.sel + 1); rebuild(); }
            else if (act === "collapse") collapse();
            else if (act === "enter") activate();
            else if (act === "clear") clearSel();
            else if (act === "delete") deleteSel();
            else if (act === "comments") toggleComments();
            else if (act === "view") cycleView();
            else if (act === "generate") openGenerate();
          }
        }, label));
      });
      if (st.msg) actions.appendChild(h("span", { class: "hint", text: "· " + st.msg }));
      if (cfg.highlight) actions.appendChild(h("span", { class: "try-hint", text: "try key: " + cfg.highlight }));
    }

    function renderAll() {
      if (dead) return;
      renderActions();
      if (st.screen === "done") {
        treePane.style.display = "none";
        side.style.display = "none";
        layout.style.display = "block";
        layout.innerHTML = "";
        layout.appendChild(h("div", { class: "tui-done" },
          h("div", { class: "big", text: "✓ wrote " + st.path.trim() }),
          h("div", { class: "sub", text: "The real app writes the YAML to this path. Try another field with r." })));
        return;
      }
      if (st.screen === "generate") {
        treePane.style.display = "none";
        side.style.display = "none";
        layout.style.display = "block";
        layout.innerHTML = "";
        const head = h("div", { class: "tui-pane-head" },
          h("span", { class: "kind", text: "Generate" }),
          h("span", { text: "review the YAML, then write the file" }),
          h("span", { style: { flex: "1" } }),
          h("button", { class: "btn small", onclick: () => { st.screen = "browser"; renderAll(); } }, "Esc: back")
        );
        const pre = h("pre", { style: { margin: "0", padding: "10px 12px", overflow: "auto", maxHeight: "290px", whiteSpace: "pre", color: "#c9efe4", fontSize: "12px" }, text: st.yaml || "# (empty)" });
        layout.appendChild(head);
        layout.appendChild(pre);
        if (st.warnings.length) {
          const w = h("div", { class: "tui-warn", style: { padding: "0 12px 6px" } });
          st.warnings.forEach((x) => w.appendChild(h("div", { text: "⚠ " + x })));
          layout.appendChild(w);
        }
        const pathInput = h("input", { type: "text", value: st.path, spellcheck: "false", oninput: (e) => { st.path = e.target.value; } });
        pathInput.addEventListener("keydown", (e) => {
          if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); writeFile(); }
          if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); st.screen = "browser"; renderAll(); }
        });
        layout.appendChild(h("div", { class: "tui-gen-path" },
          h("span", { text: "path:" }), pathInput,
          h("button", { class: "btn small primary", onclick: writeFile }, "Enter: write")));
        return;
      }
      treePane.style.display = "";
      side.style.display = "";
      layout.style.display = "flex";
      layout.innerHTML = "";
      layout.append(treePane, side);
      renderTree();
      renderSide();
      renderModal();
    }

    term.addEventListener("keydown", onKey);
    term.addEventListener("mousedown", (e) => {
      const t = e.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.tagName === "BUTTON")) return;
      term.focus();
    });

    try {
      const schemaData = await api("/api/schema/" + encodeURIComponent(st.key));
      if (dead) return;
      st.loading = false;
      setupSchema(schemaData);
    } catch (e) {
      if (dead) return;
      st.loading = false;
      st.error = "could not load schema: " + e.message;
      renderAll();
    }
    return () => { dead = true; };
  }

  // ============================================================
  // Config widget
  // ============================================================
  function mountConfig(container, cfg) {
    let dead = false;
    const defaults = state.data.defaultConfig;
    const docs = state.data.configDocs;
    const baseOrder = ["indent", "save_dir", "helm_dir", "comments", "wrap", "refresh_dir", "web_port", "kube_context", "helm_namespace", "log_tail", "server_dry_run", "backup_dir", "diagram_dir", "history_size", "image_mirrors", "image_pull_images", "image_namespace", "image_source_registry", "image_registry_credentials", "image_pull_nodes", "image_pin_digest", "plugin_dir", "profile_dir", "report_dir"];
    const order = baseOrder.filter((k) => docs[k]).concat(Object.keys(docs).filter((k) => !baseOrder.includes(k)));
    const cur = clone(defaults);
    const emitState = { yaml: "# loading…", warns: [] };
    const grid = h("div", { class: "form-grid" });
    const left = h("div"), right = h("div");
    grid.append(left, right);
    container.appendChild(grid);

    const preview = h("pre");
    const pathLine = h("div", { class: "path-line" });
    const webLine = h("div", { class: "path-line" });
    const tomlPre = h("pre");
    right.appendChild(h("div", { class: "preview-label", text: "TOML for ~/.config/crdforge/config.toml" }));
    right.appendChild(tomlPre);
    const copyBtn = h("button", { class: "btn small", onclick: () => copyText(tomlPre.textContent).then((ok) => { copyBtn.textContent = ok ? "copied ✓" : "select and copy"; setTimeout(() => { copyBtn.textContent = "copy TOML"; }, 1200); }) }, "copy TOML");
    right.appendChild(copyBtn);
    right.appendChild(h("div", { class: "preview-label", text: "Result with these settings (real emitter)" }));
    right.appendChild(pathLine);
    right.appendChild(preview);
    right.appendChild(webLine);

    const controls = {};
    function tomlValue(v) {
      if (typeof v === "boolean") return v ? "true" : "false";
      if (typeof v === "number") return String(v);
      if (Array.isArray(v)) return "[" + v.map((x) => JSON.stringify(String(x))).join(", ") + "]";
      return JSON.stringify(String(v));
    }
    function tomlText() {
      const lines = ["# crdforge configuration file", ""];
      for (const key of order) {
        lines.push("# " + docs[key].description);
        if (docs[key].type === "int" && docs[key].min != null) lines.push("# range: " + docs[key].min + ".." + docs[key].max);
        lines.push(key + " = " + tomlValue(cur[key]));
        lines.push("");
      }
      return lines.join("\n");
    }
    function savePath() {
      const name = "db";
      let base = String(cur.save_dir || ".").trim() || ".";
      while (base.length > 1 && base.endsWith("/")) base = base.slice(0, -1);
      return base === "." ? name + ".yaml" : base + "/" + name + ".yaml";
    }
    const refreshEmit = debounce(async () => {
      try {
        const res = await postJSON("/api/emit", {
          key: "cluster",
          values: { metadata: { name: "db" }, spec: { instances: 3 } },
          comments: !!cur.comments, indent: cur.indent, wrap: cur.wrap,
        });
        if (dead) return;
        emitState.yaml = res.yaml || "";
        emitState.warns = res.warnings || [];
      } catch (e) {
        emitState.yaml = "# error: " + e.message;
      }
      render();
    }, 120);
    function render() {
      tomlPre.textContent = tomlText();
      pathLine.innerHTML = "save path: <b>" + esc(savePath()) + "</b>";
      preview.textContent = emitState.yaml;
      webLine.innerHTML = "web docs: <b>http://127.0.0.1:" + esc(cur.web_port) + "/</b>";
    }
    function touch() { render(); refreshEmit(); }

    for (const key of order) {
      const meta = docs[key];
      const row = h("div", { class: "cfg-row" + (cfg.focus === key ? " focus" : "") });
      row.appendChild(h("label", {}, h("b", { text: key }), h("span", { style: { color: "var(--dim)" }, text: "(" + meta.type + ")" })));
      row.appendChild(h("div", { class: "cfg-desc", text: meta.description + (meta.min != null ? " · " + meta.min + ".." + meta.max : "") }));
      let ctl;
      if (key === "comments") {
        const inp = h("input", { type: "checkbox" });
        inp.checked = !!cur[key];
        inp.addEventListener("change", () => { cur[key] = inp.checked; touch(); });
        ctl = h("div", { class: "cfg-switch" }, inp, h("span", { text: cur[key] ? "true" : "false", id: "sw-" + key }));
        inp.addEventListener("change", () => { const s = $("#sw-" + key); if (s) s.textContent = cur[key] ? "true" : "false"; });
        controls[key] = inp;
      } else if (meta.type === "int") {
        const range = h("input", { type: "range", min: meta.min, max: key === "web_port" ? 9099 : meta.max, step: 1, value: cur[key] });
        const num = h("input", { type: "number", min: meta.min, max: meta.max, value: cur[key], style: { width: "90px" } });
        const sync = (val) => {
          let n = parseInt(val, 10);
          if (isNaN(n)) n = defaults[key];
          n = Math.min(meta.max, Math.max(meta.min, n));
          cur[key] = n;
          range.value = key === "web_port" ? Math.min(n, 9099) : n;
          num.value = n;
          touch();
        };
        range.addEventListener("input", () => sync(range.value));
        num.addEventListener("change", () => sync(num.value));
        ctl = h("div", { class: "cfg-ctl" }, range, num);
        controls[key] = num;
      } else if (meta.type === "list") {
        const inp = h("input", { type: "text", value: (cur[key] || []).join(", "), spellcheck: "false" });
        inp.addEventListener("input", () => {
          cur[key] = inp.value.split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
          touch();
        });
        ctl = h("div", { class: "cfg-ctl" }, inp);
        controls[key] = inp;
      } else {
        const inp = h("input", { type: "text", value: cur[key], spellcheck: "false" });
        inp.addEventListener("input", () => { cur[key] = inp.value; touch(); });
        ctl = h("div", { class: "cfg-ctl" }, inp);
        controls[key] = inp;
      }
      row.appendChild(ctl);
      left.appendChild(row);
    }
    render();
    refreshEmit();
    return () => { dead = true; };
  }

  // ============================================================
  // Kubectl widget
  // ============================================================
  const K_ACTIONS = [
    ["get", "list or fetch resources"],
    ["describe", "show details of a resource"],
    ["logs", "print container logs"],
    ["exec", "run a command in a container"],
    ["apply", "apply a manifest file"],
    ["delete", "delete resources"],
    ["edit", "edit a resource"],
    ["top", "show resource usage (pods/nodes)"],
    ["port-forward", "forward local ports to a pod or service"],
    ["scale", "set the replica count"],
    ["rollout status", "show rollout status"],
    ["rollout restart", "restart a rollout"],
    ["rollout history", "show rollout history"],
    ["patch", "patch a resource"],
    ["custom", "type any kubectl command"],
  ];
  const K_KINDS = ["Pod", "Deployment", "Service", "StatefulSet", "DaemonSet", "ConfigMap", "Secret", "Namespace", "Node", "Ingress", "Job", "CronJob"];
  const K_OUTPUTS = ["none", "yaml", "json", "wide", "name", "jsonpath", "custom"];

  function kq(s) {
    if (s === "") return "''";
    if (/^[A-Za-z0-9_@%+=:,./-]+$/.test(s)) return s;
    return "'" + s.replace(/'/g, "'\\''") + "'";
  }

  function buildKubectl(s) {
    const warns = [];
    if (s.action === "custom") {
      const cmd = (s.custom || "").trim();
      if (!cmd) warns.push("custom command is empty");
      return { cmd: cmd || "kubectl", warns };
    }
    const parts = ["kubectl"];
    const kind = s.kind === "__other" ? (s.kindOther || "resource") : s.kind;
    const action = s.action;
    const [verb, sub] = action.includes(" ") ? action.split(" ") : [action, null];
    parts.push(verb);
    if (sub) parts.push(sub);

    if (action === "apply") {
      if (s.allNs) parts.push("-A");
      else if (s.namespace) parts.push("-n", kq(s.namespace));
      if (s.file) parts.push("-f", kq(s.file)); else warns.push("apply needs -f FILE");
      if (s.dryRun) parts.push("--dry-run=client");
      return { cmd: parts.join(" "), warns };
    }

    if (s.allNs) parts.push("-A");
    else if (s.namespace) parts.push("-n", kq(s.namespace));

    const noKind = action === "custom";
    if (!noKind) parts.push(kind);
    const needsName = ["describe", "logs", "exec", "edit", "scale", "port-forward", "patch", "rollout status", "rollout restart", "rollout history"].includes(action) ||
      (action === "delete" && !s.delAll);
    if (s.name) parts.push(kq(s.name));
    else if (needsName) warns.push("missing name: add a resource name");

    const addOut = () => {
      if (action !== "get" && action !== "describe") return;
      const out = s.output;
      if (!out || out === "none") return;
      if (out === "jsonpath") {
        const jp = s.jsonpath || "{.items[*].metadata.name}";
        parts.push("-o", "jsonpath='" + jp.replace(/'/g, "'\\''") + "'");
      } else if (out === "custom") {
        if (s.outputCustom) parts.push("-o", kq(s.outputCustom));
      } else {
        parts.push("-o", out);
      }
    };
    addOut();

    if (action === "get" || action === "describe") {
      if (s.selector) parts.push("-l", kq(s.selector));
      if (s.watch) parts.push("-w");
      if (s.sortBy) parts.push("--sort-by=" + kq(s.sortBy));
    }
    if (action === "logs") {
      if (s.container) parts.push("-c", kq(s.container));
      if (s.follow) parts.push("-f");
      if (s.tail !== "" && s.tail != null && s.tail !== undefined) parts.push("--tail=" + s.tail);
      if (s.since) parts.push("--since=" + kq(s.since));
      if (s.previous) parts.push("--previous");
    }
    if (action === "exec") {
      if (s.container) parts.push("-c", kq(s.container));
      if (s.tty) parts.push("-it");
      if (s.stdin) parts.push("-i");
      if (s.execCmd) parts.push("--", kq(s.execCmd));
      else warns.push("exec needs a command after --");
    }
    if (action === "delete") {
      if (s.delAll) parts.push("--all");
      if (s.grace) parts.push("--grace-period=" + s.grace);
      if (s.dryRun) parts.push("--dry-run=client");
    }
    if (action === "scale") {
      if (s.replicas === "" || s.replicas == null) warns.push("scale needs --replicas=N");
      else parts.push("--replicas=" + s.replicas);
    }
    if (action === "port-forward") {
      if (!s.ports) warns.push("port-forward needs a port mapping such as 8080:80");
      else parts.push(kq(s.ports));
    }
    if (action === "patch") {
      parts.push("--type=" + (s.patchType || "strategic"));
      if (s.patchBody) parts.push("-p", kq(s.patchBody));
      else warns.push("patch needs a patch body (-p)");
    }
    if (action === "rollout history" && s.revision) parts.push("--revision=" + s.revision);
    if (action === "top" && !s.name) {
      const i = warns.findIndex((w) => w.startsWith("missing name"));
      if (i >= 0) warns.splice(i, 1);
      if (kind !== "Pod" && kind !== "Node") warns.push("top works with Pod or Node");
    }
    return { cmd: parts.join(" "), warns };
  }

  function mountKubectl(container, cfg) {
    const S = Object.assign({
      action: "get", kind: "Pod", kindOther: "", name: "", namespace: "default",
      allNs: false, output: "none", outputCustom: "", jsonpath: "{.items[*].metadata.name}",
      selector: "", watch: false, sortBy: "",
      container: "", follow: false, tail: "", since: "", previous: false,
      execCmd: "", tty: true, stdin: false,
      file: "", dryRun: false,
      delAll: false, grace: "", replicas: "",
      ports: "", patchType: "strategic", patchBody: "", revision: "",
      custom: "kubectl get pods",
    }, clone(cfg.preset || {}));
    const outEl = h("pre", { class: "cmd" });
    const warnEl = h("div", { class: "k-warn" });
    const copyMsg = h("span", { class: "k-copied" });

    const wrap = h("div", { class: "k-wrap" });
    const grid = h("div", { class: "k-grid" });
    const colA = h("div"), colB = h("div"), colExtra = h("div");
    grid.append(colA, colB);
    wrap.append(grid, colExtra);
    const outBox = h("div", { class: "k-out" + (cfg.focus === "review" ? " k-focus" : "") });
    outBox.appendChild(h("div", { class: "preview-label", text: "Command" }));
    outBox.appendChild(outEl);
    outBox.appendChild(warnEl);
    outBox.appendChild(h("div", { class: "k-actions" },
      h("button", { class: "btn primary small", onclick: () => copyText(outEl.textContent).then((ok) => { copyMsg.textContent = ok ? "copied ✓ paste it into your terminal" : "copy failed — select the command text"; setTimeout(() => { copyMsg.textContent = ""; }, 1600); }) }, "c: copy"),
      h("button", { class: "btn small", onclick: () => { copyMsg.textContent = "The real app runs it in a shell. Copy it here and run it yourself."; setTimeout(() => { copyMsg.textContent = ""; }, 2200); } }, "r: run"),
      copyMsg
    ));
    wrap.appendChild(outBox);
    container.appendChild(wrap);

    function field(parent, label, input, focusKey) {
      const row = h("div", { class: "k-field" + (cfg.focus === focusKey ? " focus" : "") });
      row.appendChild(h("label", { text: label }));
      row.appendChild(input);
      parent.appendChild(row);
      return row;
    }
    function textInput(key, placeholder, opts) {
      const inp = h("input", Object.assign({ type: "text", value: S[key], placeholder: placeholder || "", spellcheck: "false" }, opts || {}));
      inp.addEventListener("input", () => { S[key] = inp.value; update(); });
      return inp;
    }
    function selectInput(key, options, labels) {
      const sel = h("select");
      options.forEach((o, i) => sel.appendChild(h("option", { value: o, text: labels ? labels[i] : o })));
      sel.value = S[key];
      sel.addEventListener("change", () => {
        S[key] = sel.value;
        if (key === "action" || key === "output" || key === "kind") render();
        else update();
      });
      return sel;
    }
    function checkInput(key, label) {
      const inp = h("input", { type: "checkbox" });
      inp.checked = !!S[key];
      inp.addEventListener("change", () => { S[key] = inp.checked; update(); });
      return h("label", { class: "k-check" }, inp, label);
    }

    function render() {
      colA.innerHTML = ""; colB.innerHTML = ""; colExtra.innerHTML = "";
      field(colA, "action", selectInput("action", K_ACTIONS.map((a) => a[0]), K_ACTIONS.map((a) => a[0] + " — " + a[1])));
      const kindSel = selectInput("kind", K_KINDS.concat(["__other"]), K_KINDS.concat(["custom kind…"]));
      field(colB, "kind", kindSel);
      if (S.kind === "__other") field(colB, "custom kind", textInput("kindOther", "e.g. VirtualService"));
      if (S.action !== "apply" && S.action !== "custom") {
        field(colA, "name", textInput("name", "resource name"));
      }
      field(colB, "namespace", textInput("namespace", "default"));
      if (S.action === "get" || S.action === "delete") {
        colB.appendChild(checkInput("allNs", "all namespaces (-A)"));
      }
      if (S.action === "get" || S.action === "describe") {
        field(colA, "output (-o)", selectInput("output", K_OUTPUTS), "output");
        if (S.output === "jsonpath") {
          field(colB, "jsonpath", textInput("jsonpath", "{.items[*].metadata.name}"));
        } else if (S.output === "custom") {
          field(colB, "custom output", textInput("outputCustom", "e.g. custom-columns=…"));
        }
        field(colB, "selector (-l)", textInput("selector", "app=web"));
        colB.appendChild(checkInput("watch", "watch (-w)"));
        field(colA, "sort by", textInput("sortBy", ".metadata.name"));
      }
      const ex = [];
      if (S.action === "logs") {
        ex.push(["container (-c)", textInput("container", "container name")]);
        ex.push(["since", textInput("since", "e.g. 1h")]);
        ex.push(["tail lines", textInput("tail", "e.g. 100", { type: "number", min: "0" })]);
        ex.push(["options", h("div", {}, checkInput("follow", "follow (-f)"), checkInput("previous", "previous container"))]);
      } else if (S.action === "exec") {
        ex.push(["container (-c)", textInput("container", "container name")]);
        ex.push(["command after --", textInput("execCmd", "sh -c 'ls /app'")]);
        ex.push(["options", h("div", {}, checkInput("tty", "TTY (-it)"), checkInput("stdin", "stdin (-i)"))]);
      } else if (S.action === "apply") {
        ex.push(["file (-f)", textInput("file", "db.yaml")]);
        ex.push(["options", h("div", {}, checkInput("dryRun", "dry-run=client"))]);
      } else if (S.action === "delete") {
        ex.push(["grace period", textInput("grace", "seconds", { type: "number", min: "0" })]);
        ex.push(["options", h("div", {}, checkInput("delAll", "all resources (--all)"), checkInput("dryRun", "dry-run=client"))]);
      } else if (S.action === "scale") {
        ex.push(["replicas", textInput("replicas", "3", { type: "number", min: "0" })]);
      } else if (S.action === "port-forward") {
        ex.push(["ports", textInput("ports", "8080:80")]);
      } else if (S.action === "patch") {
        ex.push(["patch type", selectInput("patchType", ["strategic", "merge", "json"])]);
        ex.push(["patch body (-p)", h("textarea", { spellcheck: "false", oninput: (e) => { S.patchBody = e.target.value; update(); } }, S.patchBody)]);
      } else if (S.action === "rollout history") {
        ex.push(["revision", textInput("revision", "1", { type: "number", min: "1" })]);
      } else if (S.action === "custom") {
        ex.push(["custom command", textInput("custom", "kubectl get pods -A")]);
      }
      if (ex.length) {
        const sec = h("div", { class: "k-field" + (cfg.focus === "flags" ? " focus" : ""), style: { marginTop: "12px" } });
        sec.appendChild(h("label", { text: "flags for " + S.action }));
        const g = h("div", { class: "k-grid" });
        ex.forEach(([label, inp]) => field(g, label, inp));
        sec.appendChild(g);
        colExtra.appendChild(sec);
      }
      update();
    }
    function update() {
      const built = buildKubectl(S);
      outEl.textContent = built.cmd;
      warnEl.innerHTML = "";
      built.warns.forEach((w) => warnEl.appendChild(h("div", { text: "⚠ " + w })));
    }
    render();
    return () => {};
  }

  // ============================================================
  // Helm widget
  // ============================================================
  function mountHelm(container, cfg) {
    let dead = false;
    const S = {
      template: cfg.template != null ? cfg.template :
        "apiVersion: postgresql.cnpg.io/v1\nkind: Cluster\nmetadata:\n  name: {{ .Release.Name }}-db\nspec:\n  instances: {{ .Values.instances }}\n  imageName: {{ .Values.imageName | default \"postgres:16\" }}\n",
      values: cfg.values != null ? cfg.values :
        "instances: 3\nimageName: ghcr.io/cloudnative-pg/postgresql:16\n",
      relName: "my-release",
      relNs: "default",
      chart: "apiVersion: v2\nname: demo\nversion: 0.1.0\nappVersion: \"1.0\"\n",
    };
    const tplTa = h("textarea", { spellcheck: "false" });
    tplTa.value = S.template;
    const valTa = h("textarea", { spellcheck: "false" });
    valTa.value = S.values;
    const nameIn = h("input", { type: "text", value: S.relName });
    const nsIn = h("input", { type: "text", value: S.relNs });
    const outPre = h("pre", { text: "" });
    const errEl = h("div", { class: "helm-err" });
    const colTpl = h("div", { class: "h-col" + (cfg.focus === "template" ? " focus" : "") },
      h("label", { text: "template (Go template)" }), tplTa);
    const colVal = h("div", { class: "h-col" + (cfg.focus === "values" ? " focus" : "") },
      h("label", { text: "values.yaml" }), valTa,
      h("label", { text: "release" }),
      h("div", { class: "h-release" },
        h("div", {}, h("label", { text: "Name" }), nameIn),
        h("div", {}, h("label", { text: "Namespace" }), nsIn)
      )
    );
    const wrap = h("div", { class: "h-wrap" },
      h("div", { class: "h-grid" }, colTpl, colVal),
      h("div", { class: "helm-out" },
        h("div", { class: "preview-label" }, "Rendered preview",
          h("button", { class: "btn small", style: { marginLeft: "8px" }, onclick: () => copyText(outPre.textContent).then((ok) => { copyBtn.textContent = ok ? "copied ✓" : "select and copy"; setTimeout(() => { copyBtn.textContent = "copy"; }, 1200); }) }, "copy")),
        outPre, errEl)
    );
    const copyBtn = wrap.querySelector(".helm-out .btn");
    container.appendChild(wrap);

    const refresh = debounce(async () => {
      try {
        const res = await postJSON("/api/render-template", {
          template: S.template, values: S.values,
          release: { Name: S.relName, Namespace: S.relNs },
          chart: S.chart,
        });
        if (dead) return;
        if (res.error) { errEl.textContent = "template error: " + res.error; outPre.textContent = res.output || ""; }
        else { errEl.textContent = ""; outPre.textContent = res.output || ""; }
      } catch (e) {
        if (dead) return;
        errEl.textContent = "render error: " + e.message;
      }
    }, 150);

    tplTa.addEventListener("input", () => { S.template = tplTa.value; refresh(); });
    valTa.addEventListener("input", () => { S.values = valTa.value; refresh(); });
    nameIn.addEventListener("input", () => { S.relName = nameIn.value; refresh(); });
    nsIn.addEventListener("input", () => { S.relNs = nsIn.value; refresh(); });
    refresh();
    return () => { dead = true; };
  }

  // ============================================================
  // Search widget
  // ============================================================
  function mountSearch(container, cfg) {
    let dead = false;
    const input = h("input", { type: "text", placeholder: "search kinds, api versions, sections…", value: cfg.query || "", spellcheck: "false" });
    const count = h("span", { class: "s-count", text: "" });
    const list = h("div", { class: "s-list" });
    const wrap = h("div", { class: "s-wrap" },
      h("div", { class: "s-search" }, h("span", { style: { color: "var(--cyan)" } }, "/"), input, count),
      list);
    container.appendChild(wrap);
    async function load(q) {
      try {
        const res = await api("/api/kinds?q=" + encodeURIComponent(q));
        if (dead) return;
        count.textContent = res.kinds.length + " of " + res.total + " kinds";
        list.innerHTML = "";
        if (!res.kinds.length) {
          list.appendChild(h("div", { class: "s-empty", text: "no kinds match \"" + q + "\"" }));
          return;
        }
        res.kinds.slice(0, 40).forEach((k) => {
          list.appendChild(h("div", { class: "s-row" },
            h("div", {}, h("span", { class: "s-label", text: k.label }), h("span", { class: "s-sec", text: k.section })),
            h("div", { class: "s-api", text: k.api_version }),
            h("div", { class: "s-blurb", text: k.blurb || "(no description)" })
          ));
        });
      } catch (e) {
        if (!dead) list.innerHTML = '<div class="s-empty">error: ' + esc(e.message) + "</div>";
      }
    }
    const deb = debounce(() => load(input.value), 130);
    input.addEventListener("input", deb);
    input.addEventListener("keydown", (e) => { if (e.key === "Escape") { input.value = ""; load(""); } });
    load(input.value || "");
    return () => { dead = true; };
  }

  // ============================================================
  // App shell / routing
  // ============================================================
  const state = { data: null, pages: [], byId: {}, categories: [], filter: "", activeId: null, cleanup: null, player: null };
  const contentEl = $("#content");
  const navList = $("#nav-list");
  const searchInput = $("#page-search");
  const searchCount = $("#search-count");

  function pageNavItems() {
    const q = state.filter.trim().toLowerCase();
    if (!q) return state.pages;
    return state.pages.filter((p) => (p.title + " " + p.summary + " " + p.category + " " + p.body).toLowerCase().includes(q));
  }

  function renderNav() {
    navList.innerHTML = "";
    const items = pageNavItems();
    const q = state.filter.trim().toLowerCase();
    const matchSet = new Set(items.map((p) => p.id));
    let shown = 0;
    for (const cat of state.categories) {
      const catPages = state.pages.filter((p) => p.category === cat && matchSet.has(p.id));
      if (q && !catPages.length) continue;
      const collapsed = state["cat:" + cat] === true;
      const head = h("div", { class: "nav-cat", onclick: () => { state["cat:" + cat] = !state["cat:" + cat]; renderNav(); } },
        h("span", { text: cat }), h("span", { class: "caret", text: collapsed ? "▸" : "▾" }));
      navList.appendChild(head);
      if (collapsed && !q) continue;
      for (const p of catPages) {
        shown++;
        navList.appendChild(h("div", {
          class: "nav-item" + (p.id === state.activeId ? " active" : ""),
          onclick: () => { location.hash = "#/" + p.id; },
        }, h("span", { class: "mark", text: p.id === state.activeId ? "▸" : "" }), h("span", { text: p.title }),
           p.widget ? h("span", { class: "nav-hint", text: "▶" }) : null));
      }
    }
    if (!shown) navList.appendChild(h("div", { class: "nav-empty", text: "no pages match \"" + state.filter + "\"" }));
    searchCount.textContent = q ? shown + " pages" : "";
  }

  function widgetLabel(type) {
    return {
      tui: ["Interactive example", "mini TUI — real bundled schema and YAML emitter · click the terminal and use the keys"],
      config: ["Interactive example", "config.toml editor — changes show the real output live"],
      kubectl: ["Interactive example", "kubectl command builder — copy the result"],
      helm: ["Interactive example", "Helm template playground — rendered by the crdforge template engine"],
      search: ["Interactive example", "kind search — live from the bundled registry"],
    }[type] || ["Interactive example", ""];
  }

  function renderPage(id, pushHash) {
    let page = state.byId[id];
    if (!page) { page = state.pages[0]; if (!page) return; }
    if (state.cleanup) { try { state.cleanup(); } catch (e) {} state.cleanup = null; }
    if (state.player) { try { state.player.destroy(); } catch (e) {} state.player = null; }
    state.activeId = page.id;
    if (pushHash !== false && location.hash !== "#/" + page.id) {
      history.replaceState(null, "", "#/" + page.id);
    }
    document.title = page.title + " · crdforge docs";
    renderNav();
    contentEl.innerHTML = "";
    contentEl.scrollTop = 0;
    document.getElementById("main").scrollTop = 0;

    // header
    contentEl.appendChild(h("div", { class: "page-head" },
      h("div", { class: "crumbs" }, h("span", { text: page.category }), h("span", { class: "sep", text: "›" }), h("span", { text: "crdforge doc" })),
      h("h1", { class: "page-title", text: page.title }),
      h("p", { class: "page-summary", text: page.summary }),
      h("div", { class: "page-id", text: "page id: " + page.id + "   ·   crdforge doc --page " + page.id })
    ));

    // widget
    if (page.widget) {
      const [title, sub] = widgetLabel(page.widget.type);
      const body = h("div", { class: "card-body" });
      const card = h("div", { class: "card widget-card" },
        h("div", { class: "card-head" },
          h("span", { class: "card-title", text: "▶ " + title }),
          h("span", { class: "card-sub", text: sub })),
        body);
      contentEl.appendChild(card);
      const w = page.widget;
      try {
        if (w.type === "tui") state.cleanup = mountTui(body, w);
        else if (w.type === "config") state.cleanup = mountConfig(body, w);
        else if (w.type === "kubectl") state.cleanup = mountKubectl(body, w);
        else if (w.type === "helm") state.cleanup = mountHelm(body, w);
        else if (w.type === "search") state.cleanup = mountSearch(body, w);
      } catch (e) {
        body.appendChild(h("div", { class: "s-empty", text: "widget error: " + e.message }));
      }
    }

    // demo
    if (page.demo && page.demo.frames && page.demo.frames.length) {
      const body = h("div", { class: "card-body" });
      const card = h("div", { class: "card demo-card" },
        h("div", { class: "card-head" },
          h("span", { class: "card-title", text: "▶ animated demo" }),
          h("span", { class: "card-sub", text: page.demo.title || "" })),
        body);
      contentEl.appendChild(card);
      try {
        state.player = new DemoPlayer(page.demo);
        body.appendChild(state.player.el);
      } catch (e) {
        body.appendChild(h("div", { class: "s-empty", text: "demo error: " + e.message }));
      }
    }

    // body
    const mdCard = h("div", { class: "card" },
      h("div", { class: "card-head" }, h("span", { class: "card-title", text: "Reference" }),
        h("span", { class: "card-sub", text: "each key, command, and option has its own page" })),
      h("div", { class: "card-body md", html: mdToHtml(page.body) }));
    contentEl.appendChild(mdCard);

    // prev / next
    const idx = state.pages.findIndex((p) => p.id === page.id);
    const prev = state.pages[idx - 1], next = state.pages[idx + 1];
    const nav = h("div", { class: "page-nav" });
    if (prev) nav.appendChild(h("a", { href: "#/" + prev.id, class: "prev" }, h("span", { class: "pn-dir", text: "← previous" }), h("span", { class: "pn-title", text: prev.title })));
    else nav.appendChild(h("span", { class: "spacer" }));
    if (next) nav.appendChild(h("a", { href: "#/" + next.id, class: "next" }, h("span", { class: "pn-dir", text: "next →" }), h("span", { class: "pn-title", text: next.title })));
    else nav.appendChild(h("span", { class: "spacer" }));
    contentEl.appendChild(nav);
    contentEl.appendChild(h("div", { class: "footer-note", text: "crdforge docs · " + state.pages.length + " pages · same pages as the terminal: crdforge doc" }));

    // scroll selected nav item into view
    const active = navList.querySelector(".nav-item.active");
    if (active && active.scrollIntoView) active.scrollIntoView({ block: "nearest" });
  }

  function currentIdFromHash() {
    const m = location.hash.match(/^#\/(.+)$/);
    return m ? decodeURIComponent(m[1]) : null;
  }

  async function boot() {
    try {
      state.data = await api("/api/pages");
    } catch (e) {
      contentEl.innerHTML = '<div class="card"><div class="card-body">Could not load documentation data: ' + esc(e.message) + "</div></div>";
      return;
    }
    state.pages = state.data.pages || [];
    state.categories = state.data.categories || [];
    state.pages.forEach((p) => { state.byId[p.id] = p; });
    renderNav();
    searchInput.addEventListener("input", () => {
      state.filter = searchInput.value;
      renderNav();
    });
    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        const items = pageNavItems();
        if (items.length) { location.hash = "#/" + items[0].id; searchInput.blur(); }
      } else if (e.key === "Escape") {
        searchInput.value = ""; state.filter = ""; renderNav(); searchInput.blur();
      }
    });
    window.addEventListener("hashchange", () => {
      const id = currentIdFromHash();
      if (id && state.byId[id] && id !== state.activeId) renderPage(id, false);
    });
    document.addEventListener("keydown", (e) => {
      const tag = (e.target && e.target.tagName) || "";
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") {
        e.preventDefault();
        searchInput.focus();
        searchInput.select();
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        // navigate pages when not typing in a field
        const inField = ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(tag) || e.target.isContentEditable;
        if (inField) return;
        const items = pageNavItems();
        if (!items.length) return;
        const cur = items.findIndex((p) => p.id === state.activeId);
        const ni = cur < 0 ? 0 : (cur + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        e.preventDefault();
        location.hash = "#/" + items[ni].id;
      }
    });
    const id = currentIdFromHash();
    renderPage(id && state.byId[id] ? id : (state.pages[0] && state.pages[0].id), false);
  }

  boot();
})();
