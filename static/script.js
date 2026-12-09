/* TripMate AI front end */
(() => {
  "use strict";

  // ---- Configuration: adjust to match your FastAPI routes ----------------
  const API = {
    health: "/health",
    plan: "/api/travel",        // POST { message, thread_id } -> { success, thread_id, answer, ... }
  };
  const MIN_LEN = 10;

  const $ = (id) => document.getElementById(id);
  const el = {
    form: $("form"), prompt: $("prompt"), submit: $("submit"), count: $("count"),
    status: $("status"), statusText: $("statusText"),
    wrap: $("result-wrap"), plan: $("plan"), error: $("error"), skeleton: $("skeleton"),
    progress: $("progress"), copy: $("copy"), pdf: $("pdf"),
  };

  let planMarkdown = "";
  let threadId = null;
  try { threadId = sessionStorage.getItem("tripmate_thread") || null; } catch {}
  let ctrl = null;
  let ticker = null;

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ---- Server status ------------------------------------------------------
  async function checkHealth() {
    try {
      const r = await fetch(API.health, { cache: "no-store" });
      if (!r.ok) throw new Error();
      setStatus("online", "Online");
    } catch {
      setStatus("offline", "Offline");
    }
  }
  function setStatus(kind, text) {
    el.status.className = "status " + kind;
    el.statusText.textContent = text;
  }

  // ---- Input handling -----------------------------------------------------
  function updateCount() {
    el.count.textContent = `${el.prompt.value.length} / ${el.prompt.maxLength}`;
    if (el.prompt.value.trim().length >= MIN_LEN) el.prompt.classList.remove("invalid");
  }
  el.prompt.addEventListener("input", updateCount);
  el.prompt.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); el.form.requestSubmit(); }
  });
  document.querySelectorAll(".chip").forEach((chip) =>
    chip.addEventListener("click", () => {
      el.prompt.value = chip.dataset.prompt;
      updateCount(); el.prompt.focus();
    })
  );

  // ---- Progress indicator (visual only; real work happens server side) -----
  const STAGES = ["flight", "hotel", "itinerary", "final"];
  function setStage(i) {
    el.progress.querySelectorAll("li").forEach((li, idx) => {
      li.className = idx < i ? "done" : idx === i ? "run" : "";
    });
  }
  function startTicker() {
    let i = 0; setStage(0);
    ticker = setInterval(() => { if (i < STAGES.length - 1) setStage(++i); }, 6000);
  }
  function stopTicker(success) {
    clearInterval(ticker); ticker = null;
    el.progress.querySelectorAll("li").forEach((li) => (li.className = success ? "done" : ""));
  }

  // ---- Markdown rendering (small, escaped, no dependencies) ----------------
  function inline(s) {
    return s
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  }
  function renderMarkdown(md) {
    const lines = esc(md).replace(/\r\n/g, "\n").split("\n");
    const out = []; let list = null, para = [];
    const flushPara = () => { if (para.length) { out.push(`<p>${inline(para.join(" "))}</p>`); para = []; } };
    const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      let m;
      if (!line.trim()) { flushPara(); closeList(); continue; }
      if ((m = line.match(/^(#{1,4})\s+(.*)$/))) { flushPara(); closeList(); out.push(`<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`); continue; }
      if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { flushPara(); closeList(); out.push("<hr>"); continue; }
      if (line.includes("|") && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || "")) {   // table
        flushPara(); closeList();
        const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));
        const head = cells(line); i += 2; const rows = [];
        while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++])); i--;
        out.push(`<div class="table-wrap"><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
        continue;
      }
      if ((m = line.match(/^\s*[-*•]\s+(.*)$/))) { flushPara(); if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; } out.push(`<li>${inline(m[1])}</li>`); continue; }
      if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { flushPara(); if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; } out.push(`<li>${inline(m[1])}</li>`); continue; }
      closeList(); para.push(line.trim());
    }
    flushPara(); closeList();
    return out.join("\n");
  }

  // ---- Response parsing: tolerate several backend shapes -------------------
  function extractPlan(data) {
    if (typeof data === "string") return data;
    const pick = data.answer ?? data.final_response ?? data.plan ?? data.response ?? data.result ?? data.answer ?? data.itinerary;
    if (typeof pick === "string") return pick;
    if (pick && typeof pick === "object") return "```json\n" + JSON.stringify(pick, null, 2) + "\n```";
    return JSON.stringify(data, null, 2);
  }

  // ---- UI state -----------------------------------------------------------
  function setLoading(on) {
    el.submit.disabled = on;
    el.submit.classList.toggle("loading", on);
    el.submit.querySelector(".btn-label").textContent = on ? "Planning…" : "Generate Plan";
  }
  function showError(msg) {
    el.error.textContent = msg; el.error.hidden = false;
  }

  // ---- Submit -------------------------------------------------------------
  el.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const query = el.prompt.value.trim();
    if (query.length < MIN_LEN) {
      el.prompt.classList.add("invalid"); el.prompt.focus();
      return;
    }
    if (ctrl) ctrl.abort();
    ctrl = new AbortController();

    setLoading(true);
    el.wrap.hidden = false; el.error.hidden = true; el.plan.innerHTML = ""; el.skeleton.hidden = false;
    planMarkdown = ""; el.copy.disabled = el.pdf.disabled = true;
    startTicker();
    el.wrap.scrollIntoView({ behavior: "smooth", block: "start" });

    try {
      const res = await fetch(API.plan, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ message: query, thread_id: threadId }),
        signal: ctrl.signal,
      });
      const type = res.headers.get("content-type") || "";
      const data = type.includes("json") ? await res.json() : await res.text();
      if (!res.ok || (data && data.success === false)) {
        let detail = `Request failed (${res.status})`;
        if (data && typeof data === "object") detail = data.error || (typeof data.detail === "string" ? data.detail : detail);
        throw new Error(detail);
      }
      if (data && data.thread_id) {
        threadId = data.thread_id;
        try { sessionStorage.setItem("tripmate_thread", threadId); } catch {}
      }
      planMarkdown = extractPlan(data);
      el.plan.innerHTML = renderMarkdown(planMarkdown);
      el.copy.disabled = el.pdf.disabled = false;
      stopTicker(true);
    } catch (err) {
      stopTicker(false);
      if (err.name !== "AbortError") showError(err.message || "Something went wrong. Please try again.");
    } finally {
      el.skeleton.hidden = true; setLoading(false);
    }
  });

  // ---- Actions ------------------------------------------------------------
  el.copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(planMarkdown);
      const old = el.copy.textContent; el.copy.textContent = "Copied ✓";
      setTimeout(() => (el.copy.textContent = old), 1600);
    } catch { showError("Could not copy to the clipboard."); }
  });
  el.pdf.addEventListener("click", () => window.print());   // print dialog -> Save as PDF

  updateCount();
  checkHealth();
  setInterval(checkHealth, 30000);
})();
