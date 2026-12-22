/* Live progress without reloading the page.
 *
 * Loaded only on a page that is waiting for a collection or a fetch (from this server; CSP:
 * script-src 'self'; connect-src 'self'). The same page also carries the old plain reload inside
 * <noscript>, so without this script nothing is lost. What it does:
 *   - every few seconds it asks the server for the same page again (same address, `live=1`);
 *   - it swaps only the parts marked data-live (the progress), keeping scroll, focus and
 *     whatever is open or typed everywhere else;
 *   - when the server says the work is done (the page no longer has data-working), it reloads
 *     once, so the finished numbers are shown; a page marked data-live-stay is not reloaded (it
 *     may hold something you are typing): it gets a link to reload instead;
 *   - it waits while the tab is hidden, and after five failed asks it stops and says so.
 * It reads no cookie and sends nothing but a GET to the page's own address.
 */
(function () {
  "use strict";

  var body = document.body;
  var url = body.getAttribute("data-live-url");
  if (!url || !body.hasAttribute("data-working") || !window.fetch || !window.DOMParser) { return; }

  // data-live-every (milliseconds) is for tests; the server never sets it
  var EVERY = Math.max(200, parseInt(body.getAttribute("data-live-every"), 10) || 2500);
  var failures = 0;
  var stay = body.hasAttribute("data-live-stay");
  body.classList.add("live"); // swapped-in parts do not replay their entrance animations

  function swap(doc) {
    var fresh = doc.querySelectorAll("[data-live]");
    for (var i = 0; i < fresh.length; i++) {
      var here = document.querySelector('[data-live="' + fresh[i].getAttribute("data-live") + '"]');
      if (here && here.outerHTML !== fresh[i].outerHTML) {
        var copy = document.importNode(fresh[i], true);
        here.replaceChildren.apply(here, Array.prototype.slice.call(copy.childNodes));
      }
    }
  }

  function stopped() {
    var note = document.createElement("p");
    note.className = "meta";
    note.setAttribute("role", "status");
    note.textContent = "Live updates stopped (the server did not answer). Reload the page to see the current state.";
    var main = document.getElementById("main");
    if (main) { main.insertBefore(note, main.firstChild); }
  }

  function offerReload() {
    var line = document.querySelector('[data-live="fresh"]');
    if (!line) { return; }
    var link = document.createElement("a");
    link.className = "button ghost";
    link.href = window.location.pathname + window.location.search;
    link.textContent = "Reload to see the new data";
    line.appendChild(link);
  }

  function later() { window.setTimeout(tick, EVERY); }

  function tick() {
    if (document.hidden) { later(); return; }
    fetch(url, { credentials: "same-origin", cache: "no-store", headers: { Accept: "text/html" } })
      .then(function (r) {
        if (!r.ok) { throw new Error("status " + r.status); }
        return r.text();
      })
      .then(function (text) {
        failures = 0;
        var doc = new DOMParser().parseFromString(text, "text/html");
        if (!doc.body || !doc.body.hasAttribute("data-working")) {
          if (stay) { swap(doc); offerReload(); return; }
          window.location.reload(); // done: show the finished numbers once
          return;
        }
        swap(doc);
        later();
      })
      .catch(function () {
        failures += 1;
        if (failures >= 5) { stopped(); } else { later(); }
      });
  }

  later();
})();
