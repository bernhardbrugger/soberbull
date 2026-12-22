/* The desk's edit mode: direct manipulation on a 12-column grid.
 *
 * Loaded only on /?edit=1, from this server (CSP: script-src 'self'; connect-src 'self'). Every
 * control it adds also exists as a plain form, so the page works without it. What it does:
 *   - move a widget by its grip (or anywhere on it with a mouse): a floating preview follows the
 *     pointer, a dashed placeholder shows where it will land, the others glide out of the way;
 *   - drag a widget in from the toolbox, or press Add, without reloading;
 *   - drop a widget on the toolbox (or press its cross) to take it off, with Undo;
 *   - resize by the handle on its right edge, snapping to the 12 columns;
 *   - the keyboard: arrows on the grip move it, arrows on the handle resize it, Delete removes;
 *   - Undo and Redo (buttons, Ctrl+Z, Ctrl+Shift+Z), saved after every change;
 *   - auto-scroll while dragging near the top or bottom, Escape to cancel, touch (long press on a
 *     toolbox card, the grip on a widget), reduced motion respected.
 */
(function () {
  "use strict";

  var desk = document.getElementById("desk");
  var toolbox = document.getElementById("toolbox");
  if (!desk || !toolbox) { return; }

  var csrf = desk.getAttribute("data-csrf") || "";
  var pageName = desk.getAttribute("data-page") || "overview";
  var symbolName = desk.getAttribute("data-symbol") || "";
  var viewName = desk.getAttribute("data-view") || "";
  var DESK_NOUN = pageName === "overview" ? "your desk" : "this page";
  function whereQuery() {
    return "&page=" + encodeURIComponent(pageName) + "&symbol=" + encodeURIComponent(symbolName);
  }
  var MIN = parseInt(desk.getAttribute("data-min"), 10) || 3;
  var MAX = parseInt(desk.getAttribute("data-max"), 10) || 12;
  var reduced = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var live = document.getElementById("desk-live");
  var toastEl = document.getElementById("desk-toast");
  var saveEl = document.getElementById("savestate");
  var undoBtn = document.getElementById("undo");
  var redoBtn = document.getElementById("redo");
  var compactBox = document.getElementById("compact");
  var search = document.getElementById("toolsearch");
  var nodes = {};          // every widget frame seen this session, by id (removed ones wait here)
  var titles = {};         // id -> title, from the toolbox
  var past = [];           // layouts before each change
  var future = [];
  var current = "";
  var lastMerge = { key: "", at: 0 };
  var saveTimer = null;
  var toastTimer = null;
  var drag = null;

  desk.classList.add("dnd", "compact");
  toolbox.classList.add("dnd");
  Array.prototype.forEach.call(document.querySelectorAll(".editbtns"), function (el) { el.hidden = false; });
  if (search) { search.hidden = false; }
  try { if (window.localStorage.getItem("qd-desk-compact") === "0") { desk.classList.remove("compact"); if (compactBox) { compactBox.checked = false; } } } catch (e) { /* storage may be off */ }

  // ── small helpers ─────────────────────────────────────────────────────────────────────────

  function el(tag, attrs, text) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (text) { n.textContent = text; }
    return n;
  }
  function widgets() {
    return Array.prototype.filter.call(desk.children, function (n) {
      return n.hasAttribute("data-widget");
    });
  }
  function layoutString() {
    return widgets().map(function (w) { return w.getAttribute("data-widget") + ":" + w.getAttribute("data-span"); }).join(",");
  }
  function titleOf(id) { return titles[id] || id; }
  function setSpan(node, span) {
    node.setAttribute("data-span", String(span));
    node.style.setProperty("--span", String(span));
    var h = node.querySelector(".wres");
    if (h) { h.setAttribute("aria-valuenow", String(span)); }
    Array.prototype.forEach.call(node.querySelectorAll(".wwidths .wctl"), function (f) {
      var v = f.querySelector('input[name="span"]');
      f.classList.toggle("on", !!v && v.value === String(span));
    });
  }
  function announce(msg) {
    if (!live) { return; }
    live.textContent = "";
    window.setTimeout(function () { live.textContent = msg; }, 20);
  }
  function inRect(x, y, r, pad) {
    pad = pad || 0;
    return x >= r.left - pad && x <= r.right + pad && y >= r.top - pad && y <= r.bottom + pad;
  }
  function position(node) {
    var list = widgets();
    return list.indexOf(node) + 1 + " of " + list.length;
  }

  /* Animate every widget from where it was to where it is after `mutate` (FLIP). */
  function flip(mutate, skip) {
    var list = widgets();
    var before = new Map();
    list.forEach(function (w) { before.set(w, w.getBoundingClientRect()); });
    mutate();
    if (reduced || !Element.prototype.animate) { return; }
    widgets().forEach(function (w) {
      if (w === skip) { return; }
      var a = before.get(w);
      if (!a) { return; }
      var b = w.getBoundingClientRect();
      var dx = a.left - b.left, dy = a.top - b.top;
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1) { return; }
      w.animate([{ transform: "translate(" + dx + "px," + dy + "px)" }, { transform: "none" }],
                { duration: 220, easing: "cubic-bezier(.2,.8,.2,1)" });
    });
  }

  // ── saving, history, undo ─────────────────────────────────────────────────────────────────

  function setSave(state) {
    if (!saveEl) { return; }
    saveEl.className = "savestate" + (state === "saved" ? "" : " " + state);
    saveEl.textContent = state === "saved" ? "Saved" : state === "saving" ? "Saving…" : "Not saved: click to retry";
  }
  var pending = false;
  function send(leaving) {
    pending = false;
    var body = new URLSearchParams();
    body.set("csrf", csrf);
    body.set("layout", layoutString());
    body.set("page", pageName);
    body.set("symbol", symbolName);
    body.set("view", viewName); /* the view this layout was drawn on, whatever is in use by then */
    fetch("/desk/save", { method: "POST", body: body, credentials: "same-origin", keepalive: !!leaving })
      .then(function (r) { if (!r.ok) { throw new Error("save"); } setSave("saved"); })
      .catch(function () { setSave("error"); });
  }
  function persist() {
    setSave("saving");
    pending = true;
    window.clearTimeout(saveTimer);
    saveTimer = window.setTimeout(send, 180);
  }
  /* A change made a moment before leaving (Done editing, another view, a link) is sent first. */
  function flush() {
    inflight.slice().forEach(function (f) { f(); });
    if (pending) { window.clearTimeout(saveTimer); send(true); }
  }
  window.addEventListener("pagehide", flush);
  document.addEventListener("submit", flush, true);
  document.addEventListener("click", function (e) {
    var a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (a) { flush(); }
  }, true);
  if (saveEl) { saveEl.addEventListener("click", function () { if (saveEl.classList.contains("error")) { persist(); } }); }
  function buttons() {
    if (undoBtn) { undoBtn.disabled = !past.length; }
    if (redoBtn) { redoBtn.disabled = !future.length; }
  }
  /* Record a change. Changes with the same `key` within a second (arrow keys on a handle) count as one. */
  function commit(message, key) {
    var now = layoutString();
    if (now === current) { return; }
    var t = Date.now();
    if (!(key && key === lastMerge.key && t - lastMerge.at < 900)) { past.push(current); if (past.length > 100) { past.shift(); } }
    lastMerge = { key: key || "", at: t };
    future = [];
    current = now;
    syncTools();
    persist();
    buttons();
    if (message) { announce(message); }
  }
  /* Put the desk into a stored layout: the same frames in the stored order and widths. */
  function applyLayout(str) {
    var wanted = str ? str.split(",") : [];
    flip(function () {
      widgets().forEach(function (w) { desk.removeChild(w); });
      wanted.forEach(function (part) {
        var bits = part.split(":");
        var node = nodes[bits[0]];
        if (!node) { return; }
        setSpan(node, bits[1] || node.getAttribute("data-span"));
        desk.appendChild(node);
      });
    });
    current = layoutString();
    syncTools();
    persist();
    buttons();
  }
  function undo() {
    if (!past.length) { return; }
    future.push(current);
    applyLayout(past.pop());
    announce("Undone");
  }
  function redo() {
    if (!future.length) { return; }
    past.push(current);
    applyLayout(future.pop());
    announce("Redone");
  }
  if (undoBtn) { undoBtn.addEventListener("click", undo); }
  if (redoBtn) { redoBtn.addEventListener("click", redo); }
  document.addEventListener("keydown", function (e) {
    var tag = (e.target && e.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") { return; }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === "z" || e.key === "Z")) { e.preventDefault(); if (e.shiftKey) { redo(); } else { undo(); } }
    else if ((e.ctrlKey || e.metaKey) && (e.key === "y" || e.key === "Y")) { e.preventDefault(); redo(); }
  });

  function toast(message, label, action) {
    if (!toastEl) { return; }
    toastEl.textContent = "";
    toastEl.appendChild(el("span", {}, message));
    if (label) {
      var b = el("button", { type: "button" }, label);
      b.addEventListener("click", function () { toastEl.hidden = true; action(); });
      toastEl.appendChild(b);
    }
    toastEl.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { toastEl.hidden = true; }, 6500);
  }

  // ── the toolbox ───────────────────────────────────────────────────────────────────────────

  Array.prototype.forEach.call(toolbox.querySelectorAll(".tool"), function (t) {
    titles[t.getAttribute("data-tool")] = t.getAttribute("data-title");
  });
  function syncTools() {
    var on = {};
    widgets().forEach(function (w) { on[w.getAttribute("data-widget")] = true; });
    Array.prototype.forEach.call(toolbox.querySelectorAll(".tool"), function (t) {
      var id = t.getAttribute("data-tool");
      var isOn = !!on[id];
      if (t.classList.contains("on") === isOn) { return; }
      t.classList.toggle("on", isOn);
      var slot = t.querySelector(".tstate");
      slot.textContent = "";
      if (isOn) {
        slot.appendChild(el("span", { "class": "chip ok" }, "on " + DESK_NOUN));
      } else {
        var f = el("form", { method: "post", action: "/desk/add", "class": "wctl" });
        f.appendChild(el("input", { type: "hidden", name: "csrf", value: csrf }));
        f.appendChild(el("input", { type: "hidden", name: "id", value: id }));
        if (pageName !== "overview") {
          f.appendChild(el("input", { type: "hidden", name: "page", value: pageName }));
          f.appendChild(el("input", { type: "hidden", name: "symbol", value: symbolName }));
        }
        f.appendChild(el("button", { "aria-label": "Add " + titleOf(id) + " to " + DESK_NOUN }, "Add"));
        slot.appendChild(f);
      }
    });
  }
  if (search) {
    search.addEventListener("input", function () {
      var q = search.value.trim().toLowerCase();
      var any = false;
      Array.prototype.forEach.call(toolbox.querySelectorAll(".toolcat"), function (cat) {
        var shown = 0;
        Array.prototype.forEach.call(cat.querySelectorAll(".tool"), function (t) {
          var hit = !q || t.getAttribute("data-hay").indexOf(q) !== -1;
          t.hidden = !hit;
          if (hit) { shown += 1; }
        });
        cat.hidden = !shown;
        if (q && shown) { cat.open = true; }
        any = any || !!shown;
      });
      var none = document.getElementById("toolnone");
      if (none) { none.hidden = any; }
    });
  }
  if (compactBox) {
    compactBox.addEventListener("change", function () {
      desk.classList.toggle("compact", compactBox.checked);
      try { window.localStorage.setItem("qd-desk-compact", compactBox.checked ? "1" : "0"); } catch (e) { /* storage may be off */ }
    });
  }

  // ── frames: the resize handle, the grip ───────────────────────────────────────────────────

  function enhance(node) {
    var id = node.getAttribute("data-widget");
    nodes[id] = node;
    if (!titles[id]) { var t = node.querySelector(".wtitle"); titles[id] = t ? t.textContent : id; }
    if (!node.querySelector(".wres")) {
      var h = el("div", { "class": "wres", role: "slider", tabindex: "0", "aria-orientation": "horizontal",
                          "aria-label": "Width of " + titleOf(id) + ", in columns of " + MAX,
                          "aria-valuemin": String(MIN), "aria-valuemax": String(MAX),
                          "aria-valuenow": node.getAttribute("data-span"), title: "Drag to resize" });
      node.appendChild(h);
    }
  }
  widgets().forEach(enhance);
  current = layoutString();
  buttons();
  setSave("saved");

  function loadFrame(id, span) {
    return fetch("/desk/widget?id=" + encodeURIComponent(id) + "&span=" + span + whereQuery(), { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) { throw new Error("load"); } return r.text(); })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, "text/html");
        var node = document.importNode(doc.body.firstElementChild, true);
        enhance(node);
        return node;
      });
  }
  function flash(node) {
    node.classList.add("fresh");
    window.setTimeout(function () { node.classList.remove("fresh"); }, 1200);
    if (node.scrollIntoView) { node.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" }); }
  }
  /* Add a widget from the toolbox (the Add button, or a drop at `placeholder`). */
  function addWidget(id, span, placeholder) {
    if (nodes[id] && nodes[id].parentNode === desk) { return Promise.resolve(); }
    var have = nodes[id] && !nodes[id].parentNode ? Promise.resolve(nodes[id]) : loadFrame(id, span);
    return have.then(function (node) {
      setSpan(node, span);
      flip(function () {
        if (placeholder && placeholder.parentNode === desk) { desk.replaceChild(node, placeholder); }
        else { desk.appendChild(node); }
      });
      commit("Added " + titleOf(id));
      flash(node);
    }).catch(function () {
      if (placeholder && placeholder.parentNode) { placeholder.parentNode.removeChild(placeholder); }
      toast("Could not load that widget.");
    });
  }
  var inflight = []; /* removals still fading out: finished at once if the page is left */
  function removeWidget(node, quiet) {
    var id = node.getAttribute("data-widget");
    var finished = false;
    var done = function () {
      if (finished) { return; }
      finished = true;
      inflight = inflight.filter(function (f) { return f !== done; });
      flip(function () { if (node.parentNode === desk) { desk.removeChild(node); } });
      commit("Removed " + titleOf(id));
      if (!quiet) { toast("Removed " + titleOf(id), "Undo", undo); }
    };
    if (reduced || !node.animate) { done(); return; }
    var a = node.animate([{ opacity: 1, transform: "scale(1)" }, { opacity: 0, transform: "scale(.96)" }], { duration: 150, easing: "ease-in" });
    inflight.push(done);
    a.onfinish = done;
  }

  // ── forms become direct actions ───────────────────────────────────────────────────────────

  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!f || !f.getAttribute) { return; }
    var action = f.getAttribute("action") || "";
    var frame = f.closest ? f.closest(".w") : null;
    if (action === "/desk/add") {
      e.preventDefault();
      var t = f.closest(".tool");
      addWidget(t.getAttribute("data-tool"), parseInt(t.getAttribute("data-span"), 10) || 12, null);
    } else if (action === "/desk/remove" && frame) {
      e.preventDefault();
      removeWidget(frame);
    } else if (action === "/desk/size" && frame) {
      e.preventDefault();
      var span = parseInt(f.querySelector('input[name="span"]').value, 10);
      flip(function () { setSpan(frame, span); });
      commit(titleOf(frame.getAttribute("data-widget")) + " set to " + span + " of " + MAX + " columns", "w:" + frame.getAttribute("data-widget"));
    }
  });

  // ── dragging ──────────────────────────────────────────────────────────────────────────────

  function onDown(e) {
    if (drag || (e.pointerType === "mouse" && e.button !== 0)) { return; }
    var tool = e.target.closest ? e.target.closest(".tool:not(.on)") : null;
    var frame = e.target.closest ? e.target.closest(".w.editing") : null;
    var kind = null, node = null;
    if (tool && !e.target.closest("form, button, a, input")) { kind = "tool"; node = tool; }
    else if (frame && frame.parentNode === desk && !e.target.closest(".wctls, .wres, form, button, a")) {
      if (e.target.closest(".wgrip") || e.pointerType === "mouse") { kind = "widget"; node = frame; }
    }
    if (!kind) { return; }
    drag = { kind: kind, node: node, id: node.getAttribute(kind === "tool" ? "data-tool" : "data-widget"),
             pointerId: e.pointerId, sx: e.clientX, sy: e.clientY, x: e.clientX, y: e.clientY,
             started: false, touch: e.pointerType === "touch", ready: e.pointerType !== "touch" || kind === "widget", timer: null };
    if (!drag.ready) {   // a touch on a toolbox card: scrolling first, dragging after a long press
      drag.timer = window.setTimeout(function () { if (drag) { drag.ready = true; if (navigator.vibrate) { navigator.vibrate(8); } } }, 260);
    }
    document.addEventListener("pointermove", onMove, { passive: false });
    document.addEventListener("pointerup", onUp);
    document.addEventListener("pointercancel", onCancel);
    document.addEventListener("keydown", onKey, true);
  }
  function onMove(e) {
    if (!drag || e.pointerId !== drag.pointerId) { return; }
    drag.x = e.clientX; drag.y = e.clientY;
    if (!drag.started) {
      var moved = Math.abs(drag.x - drag.sx) + Math.abs(drag.y - drag.sy);
      if (!drag.ready) { if (moved > 9) { endDrag(true); } return; }
      if (moved < 5) { return; }
      begin();
    }
    e.preventDefault();
    schedule();
  }
  document.addEventListener("touchmove", function (e) { if (drag && drag.started) { e.preventDefault(); } }, { passive: false });
  document.addEventListener("pointerdown", onDown);

  var rafPending = false;
  function schedule() {
    if (rafPending) { return; }
    rafPending = true;
    window.requestAnimationFrame(function () { rafPending = false; if (drag && drag.started) { update(); } });
  }

  function begin() {
    drag.started = true;
    document.body.classList.add("dragging-now");
    desk.classList.add("guides");
    var r = drag.node.getBoundingClientRect();
    var clone;
    if (drag.kind === "widget") {
      drag.fromIndex = widgets().indexOf(drag.node);
      drag.fromSpan = drag.node.getAttribute("data-span");
      clone = drag.node.cloneNode(true);
      clone.removeAttribute("id");
      clone.classList.add("w-clone");
      clone.style.width = r.width + "px";
      drag.offX = drag.sx - r.left; drag.offY = Math.min(drag.sy - r.top, 40);
      drag.node.classList.add("ph");
      drag.hold = drag.node;
    } else {
      var span = parseInt(drag.node.getAttribute("data-span"), 10) || 12;
      clone = el("div", { "class": "w w-clone editing" });
      var bar = el("div", { "class": "wbar" });
      bar.appendChild(el("span", { "class": "wtitle" }, titleOf(drag.id)));
      clone.appendChild(bar);
      clone.style.width = Math.min(300, desk.getBoundingClientRect().width * span / 12) + "px";
      drag.offX = 40; drag.offY = 20;
      drag.hold = el("section", { "class": "w ph new editing", "data-title": titleOf(drag.id) });
      drag.hold.style.setProperty("--span", String(span));
      drag.span = span;
    }
    drag.clone = clone;
    document.body.appendChild(clone);
    drag.scrolling = true;
    autoscroll();
  }

  function update() {
    var d = drag;
    d.clone.style.left = (d.x - d.offX) + "px";
    d.clone.style.top = (d.y - d.offY) + "px";
    d.clone.style.transform = "rotate(.7deg)";
    var overBox = inRect(d.x, d.y, toolbox.getBoundingClientRect());
    toolbox.classList.toggle("drop-remove", d.kind === "widget" && overBox);
    d.overBox = overBox;
    var overDesk = inRect(d.x, d.y, desk.getBoundingClientRect(), 28);
    if (d.kind === "tool") {
      if (!overDesk || overBox) { if (d.hold.parentNode) { flip(function () { d.hold.parentNode.removeChild(d.hold); }); } return; }
    } else if (overBox) { return; }
    placeAt(d.x, d.y);
  }

  /* Move the placeholder to where the pointer says: over a widget, before or after its middle. */
  function placeAt(x, y) {
    var hold = drag.hold;
    var list = widgets().filter(function (w) { return w !== hold; });
    if (!list.length) { if (hold.parentNode !== desk) { desk.appendChild(hold); } return; }
    if (hold.parentNode === desk && inRect(x, y, hold.getBoundingClientRect())) { return; }   // already there
    var target = null, best = Infinity, lastBottom = -Infinity;
    list.forEach(function (w) {
      var r = w.getBoundingClientRect();
      lastBottom = Math.max(lastBottom, r.bottom);
      var dx = x < r.left ? r.left - x : x > r.right ? x - r.right : 0;
      var dy = y < r.top ? r.top - y : y > r.bottom ? y - r.bottom : 0;
      var dist = dx * dx + dy * dy;
      if (dist < best) { best = dist; target = w; }
    });
    var r = target.getBoundingClientRect();
    var wide = parseInt(target.getAttribute("data-span"), 10) >= 9;
    var before = wide ? y < r.top + r.height / 2 : x < r.left + r.width / 2;
    if (y > lastBottom) { target = list[list.length - 1]; before = false; }
    var ref = before ? target : target.nextElementSibling;
    if (ref === hold || (hold.parentNode === desk && before && target.previousElementSibling === hold)) { return; }
    if (hold.parentNode === desk && !before && target.nextElementSibling === hold) { return; }
    flip(function () { desk.insertBefore(hold, ref); }, hold);
  }

  function autoscroll() {
    if (!drag || !drag.started) { return; }
    var edge = 90, v = 0;
    if (drag.y < edge) { v = -(edge - drag.y) / edge * 26; }
    else if (drag.y > window.innerHeight - edge) { v = (drag.y - (window.innerHeight - edge)) / edge * 26; }
    if (v) { window.scrollBy(0, v); update(); }
    window.requestAnimationFrame(autoscroll);
  }

  function cleanupDrag() {
    document.removeEventListener("pointermove", onMove);
    document.removeEventListener("pointerup", onUp);
    document.removeEventListener("pointercancel", onCancel);
    document.removeEventListener("keydown", onKey, true);
    document.body.classList.remove("dragging-now");
    desk.classList.remove("guides");
    toolbox.classList.remove("drop-remove");
    if (drag && drag.timer) { window.clearTimeout(drag.timer); }
    if (drag && drag.clone && drag.clone.parentNode) { drag.clone.parentNode.removeChild(drag.clone); }
  }
  function endDrag() { cleanupDrag(); drag = null; }

  function onUp(e) {
    if (!drag || e.pointerId !== drag.pointerId) { return; }
    var d = drag;
    if (!d.started) { endDrag(); return; }
    var overBox = d.overBox;
    if (d.kind === "widget") {
      if (overBox) { endDrag(); d.node.classList.remove("ph"); removeWidget(d.node); return; }
      var to = d.node.getBoundingClientRect();
      var clone = d.clone;
      d.clone = null;                       // keep the preview until it has settled
      cleanupDrag(); drag = null;
      d.node.classList.remove("ph");
      if (!reduced && clone && clone.animate) {
        document.body.appendChild(clone);
        var from = clone.getBoundingClientRect();
        var a = clone.animate([{ transform: clone.style.transform, opacity: 1 },
          { transform: "translate(" + (to.left - from.left) + "px," + (to.top - from.top) + "px)", opacity: 0 }],
          { duration: 170, easing: "ease-out" });
        a.onfinish = function () { if (clone.parentNode) { clone.parentNode.removeChild(clone); } };
      }
      commit("Moved " + titleOf(d.id) + " to position " + position(d.node));
    } else {
      var hold = d.hold;
      var placed = hold.parentNode === desk;
      endDrag();
      if (placed) { addWidget(d.id, d.span, hold); } else if (hold.parentNode) { hold.parentNode.removeChild(hold); }
    }
  }
  function onCancel() { cancel(); }
  function onKey(e) { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); } }
  function cancel() {
    if (!drag) { return; }
    var d = drag;
    if (d.started && d.kind === "widget") {
      flip(function () {
        d.node.classList.remove("ph");
        var list = widgets().filter(function (w) { return w !== d.node; });
        desk.insertBefore(d.node, list[d.fromIndex] || null);
      });
    } else if (d.started && d.hold && d.hold.parentNode) { d.hold.parentNode.removeChild(d.hold); }
    endDrag();
    announce("Cancelled");
  }

  // ── resizing ──────────────────────────────────────────────────────────────────────────────

  document.addEventListener("pointerdown", function (e) {
    var h = e.target.closest ? e.target.closest(".wres") : null;
    if (!h || drag || (e.pointerType === "mouse" && e.button !== 0)) { return; }
    e.preventDefault();
    var node = h.parentNode;
    var cs = window.getComputedStyle(desk);
    var gap = parseFloat(cs.columnGap) || 24;
    var col = (desk.getBoundingClientRect().width - (MAX - 1) * gap) / MAX;
    var left = node.getBoundingClientRect().left;
    var id = node.getAttribute("data-widget");
    var start = parseInt(node.getAttribute("data-span"), 10);
    var pid = e.pointerId;
    node.classList.add("resizing");
    desk.classList.add("guides");
    document.body.classList.add("dragging-now");
    function move(ev) {
      if (ev.pointerId !== pid) { return; }
      ev.preventDefault();
      var span = Math.round((ev.clientX - left + gap) / (col + gap));
      span = Math.max(MIN, Math.min(MAX, span));
      if (String(span) !== node.getAttribute("data-span")) { flip(function () { setSpan(node, span); }); }
    }
    function up(ev) {
      if (ev.pointerId !== pid) { return; }
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.removeEventListener("pointercancel", up);
      node.classList.remove("resizing");
      desk.classList.remove("guides");
      document.body.classList.remove("dragging-now");
      var now = parseInt(node.getAttribute("data-span"), 10);
      if (now !== start) { commit(titleOf(id) + " resized to " + now + " of " + MAX + " columns"); }
    }
    document.addEventListener("pointermove", move, { passive: false });
    document.addEventListener("pointerup", up);
    document.addEventListener("pointercancel", up);
  });

  // ── the keyboard ──────────────────────────────────────────────────────────────────────────

  desk.addEventListener("keydown", function (e) {
    var grip = e.target.closest ? e.target.closest(".wgrip") : null;
    var handle = e.target.closest ? e.target.closest(".wres") : null;
    if (grip) {
      var node = grip.closest(".w");
      var list = widgets();
      var i = list.indexOf(node);
      var j = i;
      if (e.key === "ArrowUp" || e.key === "ArrowLeft") { j = i - 1; }
      else if (e.key === "ArrowDown" || e.key === "ArrowRight") { j = i + 1; }
      else if (e.key === "Home") { j = 0; }
      else if (e.key === "End") { j = list.length - 1; }
      else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); removeWidget(node); return; }
      else { return; }
      e.preventDefault();
      if (j < 0 || j >= list.length || j === i) { return; }
      flip(function () { desk.insertBefore(node, j > i ? list[j].nextElementSibling : list[j]); });
      grip.focus();
      commit("Moved " + titleOf(node.getAttribute("data-widget")) + " to position " + position(node), "k:" + node.getAttribute("data-widget"));
      if (node.scrollIntoView) { node.scrollIntoView({ block: "nearest" }); }
    } else if (handle) {
      var frame = handle.closest(".w");
      var span = parseInt(frame.getAttribute("data-span"), 10);
      if (e.key === "ArrowRight" || e.key === "ArrowUp") { span += 1; }
      else if (e.key === "ArrowLeft" || e.key === "ArrowDown") { span -= 1; }
      else if (e.key === "Home") { span = MIN; }
      else if (e.key === "End") { span = MAX; }
      else { return; }
      e.preventDefault();
      span = Math.max(MIN, Math.min(MAX, span));
      flip(function () { setSpan(frame, span); });
      commit(titleOf(frame.getAttribute("data-widget")) + " resized to " + span + " of " + MAX + " columns", "r:" + frame.getAttribute("data-widget"));
    }
  });

  // ── dropping on the toolbox from the keyboard is Delete on the grip; nothing else to do ───
})();
