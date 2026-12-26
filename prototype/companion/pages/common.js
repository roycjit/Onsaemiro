// SPDX-License-Identifier: Apache-2.0
// Shared by the review, Ask and report pages. The token lives in this browser's
// localStorage; the pages themselves hold no data.
const Companion = {
  token() {
    return localStorage.getItem("companionToken") || "";
  },

  async api(path, opts = {}) {
    const headers = Object.assign({ "X-Companion-Token": this.token() }, opts.headers || {});
    const init = { method: opts.method || "GET", headers };
    if (opts.json !== undefined) {
      init.body = JSON.stringify(opts.json);
      headers["Content-Type"] = "application/json";
    } else if (opts.body !== undefined) {
      init.body = opts.body;
    }
    if (init.body !== undefined && init.method === "GET") init.method = "POST";
    const r = await fetch(path, init);
    if (r.status === 401) {
      this.showTokenBar("That access token is missing or wrong.");
      throw new Error("token");
    }
    const type = r.headers.get("content-type") || "";
    const body = type.includes("json") ? await r.json() : await r.blob();
    if (!r.ok) throw new Error((body && body.error) || r.statusText);
    return body;
  },

  mountTokenBar(onSaved) {
    const bar = document.createElement("form");
    bar.id = "token-bar";
    bar.hidden = true;
    bar.innerHTML =
      '<span id="token-msg"></span>' +
      '<input type="password" id="token-input" placeholder="Access token from your Mac" autocomplete="off">' +
      '<button type="submit">Save token</button>';
    bar.addEventListener("submit", (e) => {
      e.preventDefault();
      localStorage.setItem("companionToken", document.getElementById("token-input").value.trim());
      bar.hidden = true;
      onSaved();
    });
    document.body.prepend(bar);
    if (!this.token()) this.showTokenBar("Enter your access token once for this browser.");
  },

  showTokenBar(message) {
    const bar = document.getElementById("token-bar");
    if (!bar) return;
    document.getElementById("token-msg").textContent = message;
    bar.hidden = false;
  },

  esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  },

  when(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  },

  status(el, message, kind = "") {
    el.textContent = message;
    el.className = "status " + kind;
  },
};

// Compact desktop header: keep the primary destinations visible and move the
// remaining pages into a grouped "More" menu. Every original link stays.
(function compactHeaderNav() {
  const nav = document.querySelector("header.top nav");
  if (!nav || nav.dataset.compact) return;
  if (!nav.querySelector('a[href="/graph"]')) {
    const graphLink = document.createElement("a");
    graphLink.href = "/graph";
    graphLink.textContent = "Graph";
    const spacesLink = nav.querySelector('a[href="/spaces"]');
    if (spacesLink) spacesLink.after(graphLink); else nav.appendChild(graphLink);
  }
  const links = Array.from(nav.querySelectorAll("a"));
  if (links.length <= 6) return;
  const primary = ["/review", "/todos", "/ask", "/search"];
  const active = links.find((a) => a.getAttribute("aria-current") === "page");
  const visible = links.filter((a) => primary.includes(a.getAttribute("href")) || a === active);
  const rest = links.filter((a) => !visible.includes(a));
  const groups = [
    ["Workspace", ["/spaces", "/graph"]],
    ["Library", ["/sources", "/consolidate"]],
    ["Automate", ["/research", "/assistants"]],
    ["System", ["/trust", "/context", "/activity", "/report"]],
  ];
  const grouped = new Set(groups.flatMap(([, paths]) => paths));
  const extra = rest.filter((a) => !grouped.has(a.getAttribute("href")));
  if (extra.length) groups.push(["More", extra.map((a) => a.getAttribute("href"))]);

  nav.innerHTML = "";
  nav.classList.add("compact-nav");
  visible.forEach((a) => nav.appendChild(a));
  if (rest.length) {
    const details = document.createElement("details");
    details.className = "nav-more";
    const summary = document.createElement("summary");
    summary.textContent = "More";
    if (active && !primary.includes(active.getAttribute("href"))) summary.classList.add("has-active");
    details.appendChild(summary);
    const panel = document.createElement("div");
    panel.className = "nav-more-panel";
    for (const [title, paths] of groups) {
      const items = rest.filter((a) => paths.includes(a.getAttribute("href")));
      if (!items.length) continue;
      const section = document.createElement("div");
      section.className = "nav-menu-section";
      const heading = document.createElement("div");
      heading.className = "nav-menu-title";
      heading.textContent = title;
      section.appendChild(heading);
      items.forEach((a) => section.appendChild(a));
      panel.appendChild(section);
    }
    details.appendChild(panel);
    nav.appendChild(details);
    document.addEventListener("click", (e) => { if (!details.contains(e.target)) details.open = false; });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") details.open = false; });
    details.addEventListener("toggle", () => { if (details.open) panel.querySelector("a")?.focus(); });
  }
  nav.dataset.compact = "1";
})();
