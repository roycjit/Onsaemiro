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
      this.showTokenBar("The token is missing or wrong.");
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
      '<input type="password" id="token-input" placeholder="Token from companion.yaml" autocomplete="off">' +
      '<button type="submit">Save token</button>';
    bar.addEventListener("submit", (e) => {
      e.preventDefault();
      localStorage.setItem("companionToken", document.getElementById("token-input").value.trim());
      bar.hidden = true;
      onSaved();
    });
    document.body.prepend(bar);
    if (!this.token()) this.showTokenBar("Enter the token once for this browser.");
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
