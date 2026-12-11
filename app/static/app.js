/* Pratyasha AI Offline-First Workbench Client */

const state = {
  scope: "all",
  playbook: "sprint_qa",
  mode: "sprint",
  history: [],
  attachedImage: null,
  busy: false,
  lastSources: [],
};

const el = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderMarkdown(md) {
  const lines = String(md || "").split(/\r?\n/);
  let html = "";
  let inList = false;
  let inCode = false;
  let i = 0;

  const inlineFmt = (s) =>
    escapeHtml(s)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\*([^*]+)\*/g, "<em>$1</em>");

  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      if (inList) { html += "</ul>"; inList = false; }
      if (!inCode) { html += "<pre><code>"; inCode = true; }
      else { html += "</code></pre>"; inCode = false; }
      i++;
      continue;
    }
    if (inCode) { html += escapeHtml(line) + "\n"; i++; continue; }

    // Markdown table
    if (line.trim().startsWith("|") && i + 1 < lines.length && lines[i + 1].includes("---")) {
      if (inList) { html += "</ul>"; inList = false; }
      const headers = line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      html += "<table><thead><tr>" + headers.map((h) => `<th>${inlineFmt(h)}</th>`).join("") + "</tr></thead><tbody>";
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const cols = lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        html += "<tr>" + headers.map((_, k) => `<td>${inlineFmt(cols[k] || "")}</td>`).join("") + "</tr>";
        i++;
      }
      html += "</tbody></table>";
      continue;
    }

    if (line.startsWith("### ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h3>${inlineFmt(line.slice(4))}</h3>`;
    } else if (line.startsWith("## ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h2>${inlineFmt(line.slice(3))}</h2>`;
    } else if (line.startsWith("# ")) {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<h1>${inlineFmt(line.slice(2))}</h1>`;
    } else if (/^\s*[-*]\s+/.test(line)) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${inlineFmt(line.replace(/^\s*[-*]\s+/, ""))}</li>`;
    } else if (!line.trim()) {
      if (inList) { html += "</ul>"; inList = false; }
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      html += `<p>${inlineFmt(line)}</p>`;
    }
    i++;
  }
  if (inList) html += "</ul>";
  if (inCode) html += "</code></pre>";
  return html;
}

async function refreshHealth() {
  try {
    const r = await fetch("/api/health");
    const data = await r.json();
    const t = data.telemetry;
    const gpu = t.gpu;
    const tier = t.vram_tier;
    el("pill-vram").textContent = gpu.present
      ? `VRAM: ${gpu.free_mib}/${gpu.total_mib} MiB (Tier ${tier.active_launch_tier})`
      : "VRAM: CPU Mode";
    el("pill-ram").textContent = `RAM Free: ${t.ram.available_gib}/${t.ram.total_gib} GiB`;
    el("pill-rag").textContent = data.rag.indexing
      ? `RAG: indexing (${data.rag.chunks}...)`
      : `RAG: ${data.rag.chunks} chunks`;

    const llmBtn = el("btn-llm-status");
    const active = data.llm.active_backend;
    if (active) {
      llmBtn.classList.add("online");
      el("llm-status-label").textContent = `LLM: ${active === "llama_cpp" ? "llama-server" : "Ollama"} Ready`;
      el("setup-banner").classList.add("hidden");
    } else {
      llmBtn.classList.remove("online");
      el("llm-status-label").textContent = "LLM: Setup Needed";
      el("setup-banner").classList.remove("hidden");
    }
  } catch {
    el("llm-status-label").textContent = "Server Offline";
  }
}

async function refreshExports() {
  try {
    const r = await fetch("/api/exports");
    const data = await r.json();
    const box = el("exports-list");
    if (!data.exports.length) {
      box.innerHTML = `<div class="empty-hint">No .docx exports generated yet.</div>`;
      return;
    }
    box.innerHTML = data.exports
      .slice(0, 12)
      .map(
        (x) => `
      <div class="export-item">
        <span>${escapeHtml(x.filename)} (${Math.round(x.bytes / 1024)} KB)</span>
        <a href="${escapeHtml(x.download_url)}" download>Download</a>
      </div>`
      )
      .join("");
  } catch {}
}

function switchTab(tabId) {
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
  document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === `pane-${tabId}`));
}

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
}

function setPlaybook(pbId) {
  state.playbook = pbId;
  document.querySelectorAll(".pb-btn").forEach((b) => {
    const active = b.dataset.pb === pbId;
    b.classList.toggle("active", active);
    if (active && b.dataset.mode) setMode(b.dataset.mode);
  });
}

async function inspectChunk(chunkId) {
  switchTab("rag");
  try {
    const r = await fetch(`/api/sources/chunk/${encodeURIComponent(chunkId)}`);
    if (!r.ok) return;
    const c = await r.json();
    el("rag-results").innerHTML = `
      <div class="rag-card highlight">
        <div class="rag-card-head"><span>${escapeHtml(c.chunk_id)}</span><span>${escapeHtml(c.filename)}</span></div>
        <div class="rag-crumb">${escapeHtml(c.breadcrumb)}</div>
        <div class="rag-body">${escapeHtml(c.text)}</div>
      </div>`;
  } catch {}
}

async function runRagLookup(query) {
  if (!query.trim()) return;
  switchTab("rag");
  el("rag-results").innerHTML = `<div class="empty-hint">Searching LanceDB + MiniLM...</div>`;
  try {
    const r = await fetch("/api/rag/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, scope: state.scope, top_k: 8 }),
    });
    const data = await r.json();
    if (!data.chunks.length) {
      el("rag-results").innerHTML = `<div class="empty-hint">No matching chunks found in scope "${escapeHtml(state.scope)}".</div>`;
      return;
    }
    el("rag-results").innerHTML =
      `<div class="empty-hint">Returned ${data.chunks.length} verified chunks in ${data.latency_ms} ms:</div>` +
      data.chunks
        .map(
          (c) => `
        <div class="rag-card">
          <div class="rag-card-head"><span>${escapeHtml(c.chunk_id)}</span><span>score ${c.rerank_score}</span></div>
          <div class="rag-crumb">${escapeHtml(c.filename)} · ${escapeHtml(c.breadcrumb)}</div>
          <div class="rag-body">${escapeHtml(c.text)}</div>
        </div>`
        )
        .join("");
  } catch (err) {
    el("rag-results").innerHTML = `<div class="empty-hint">Lookup error: ${escapeHtml(err.message)}</div>`;
  }
}

function attachImageFile(file) {
  if (!file || !file.type.startsWith("image/")) return;
  state.attachedImage = file;
  const reader = new FileReader();
  reader.onload = () => {
    el("image-thumb").src = reader.result;
    el("image-name").textContent = `${file.name || "pasted_image.png"} (${Math.round(file.size / 1024)} KB)`;
    el("image-preview").classList.remove("hidden");
  };
  reader.readAsDataURL(file);
}

function clearAttachedImage() {
  state.attachedImage = null;
  el("image-input").value = "";
  el("image-preview").classList.add("hidden");
}

function appendUserMessage(text, imgDataUrl) {
  el("welcome-card")?.classList.add("hidden");
  const card = document.createElement("div");
  card.className = "msg-card msg-user";
  card.innerHTML = `<div class="msg-role"><span>YOU</span><span>${escapeHtml(state.playbook)} · ${escapeHtml(state.mode)}</span></div>`;
  if (imgDataUrl) {
    const im = document.createElement("img");
    im.src = imgDataUrl;
    im.className = "msg-image-badge";
    card.appendChild(im);
  }
  const p = document.createElement("div");
  p.textContent = text;
  card.appendChild(p);
  el("chat-feed").appendChild(card);
  el("chat-feed").scrollTop = el("chat-feed").scrollHeight;
}

function createAssistantCard() {
  const card = document.createElement("div");
  card.className = "msg-card msg-assistant";
  card.innerHTML = `
    <div class="msg-role"><span>PRATYASHA AI</span><span class="role-meta">retrieving sources...</span></div>
    <details class="think-box hidden"><summary>Reasoning Trace</summary><pre class="think-pre"></pre></details>
    <div class="prose"></div>
    <div class="citations-row"></div>
    <div class="msg-footer hidden">
      <span class="footer-stats"></span>
      <button class="btn-ghost-sm btn-export-card" type="button">Export to DOCX</button>
    </div>
  `;
  el("chat-feed").appendChild(card);
  el("chat-feed").scrollTop = el("chat-feed").scrollHeight;
  return card;
}

async function submitChat(promptText) {
  if (state.busy || !promptText.trim()) return;
  state.busy = true;
  el("btn-send").disabled = true;

  const imgFile = state.attachedImage;
  const imgUrl = imgFile ? el("image-thumb").src : null;
  appendUserMessage(promptText, imgUrl);
  clearAttachedImage();
  el("prompt-input").value = "";

  const card = createAssistantCard();
  const metaEl = card.querySelector(".role-meta");
  const thinkBox = card.querySelector(".think-box");
  const thinkPre = card.querySelector(".think-pre");
  const proseEl = card.querySelector(".prose");
  const citesEl = card.querySelector(".citations-row");
  const footerEl = card.querySelector(".msg-footer");
  const statsEl = card.querySelector(".footer-stats");

  const fd = new FormData();
  fd.append("prompt", promptText);
  fd.append("playbook", state.playbook);
  fd.append("mode", state.mode);
  fd.append("scope", state.scope);
  fd.append("backend", el("backend-select").value);
  fd.append("history", JSON.stringify(state.history.slice(-6)));
  if (imgFile) fd.append("image", imgFile);

  let answerText = "";
  let thinkingText = "";
  let retrievedChunks = [];
  let latestMetrics = "";

  try {
    const resp = await fetch("/api/chat/stream", { method: "POST", body: fd });
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const parts = buf.split("\n\n");
      buf = parts.pop() || "";

      for (const rawEv of parts) {
        if (!rawEv.startsWith("data: ")) continue;
        let ev;
        try { ev = JSON.parse(rawEv.slice(6)); } catch { continue; }

        if (ev.type === "sources") {
          retrievedChunks = ev.chunks || [];
          state.lastSources = retrievedChunks;
          metaEl.textContent = `RAG ${ev.rag_ms} ms (${retrievedChunks.length} sources)`;
          citesEl.innerHTML = retrievedChunks
            .map((c) => `<button class="cite-chip" data-cid="${escapeHtml(c.chunk_id)}" type="button">[${escapeHtml(c.ref || c.chunk_id)}] ${escapeHtml(c.filename)}</button>`)
            .join("");
          citesEl.querySelectorAll(".cite-chip").forEach((btn) =>
            btn.addEventListener("click", () => inspectChunk(btn.dataset.cid))
          );
          if (retrievedChunks.length) {
            el("rag-results").innerHTML = retrievedChunks
              .map(
                (c) => `
              <div class="rag-card">
                <div class="rag-card-head"><span>${escapeHtml(c.chunk_id)}</span><span>score ${c.rerank_score}</span></div>
                <div class="rag-crumb">${escapeHtml(c.filename)} · ${escapeHtml(c.breadcrumb)}</div>
                <div class="rag-body">${escapeHtml(c.text)}</div>
              </div>`
              )
              .join("");
          }
        } else if (ev.type === "thinking") {
          thinkBox.classList.remove("hidden");
          thinkingText += ev.delta;
          thinkPre.textContent = thinkingText;
        } else if (ev.type === "content") {
          answerText += ev.delta;
          proseEl.innerHTML = renderMarkdown(answerText);
          el("chat-feed").scrollTop = el("chat-feed").scrollHeight;
        } else if (ev.type === "polished") {
          answerText = ev.content;
          proseEl.innerHTML = renderMarkdown(answerText);
        } else if (ev.type === "metrics") {
          latestMetrics = `${ev.backend} · TTFT ${ev.ttft_ms} ms · ${ev.approx_tok_per_sec} tok/s`;
        } else if (ev.type === "audit") {
          const a = ev.audit;
          footerEl.classList.remove("hidden");
          statsEl.textContent = `Humanizer: ${a.score}/100 (${a.verdict}) · Tells: ${a.tell_count} · ${latestMetrics}`;
        } else if (ev.type === "error") {
          proseEl.innerHTML = `<p style="color:#fda4af"><strong>Runtime Notice:</strong> ${escapeHtml(ev.message)}</p>` +
            (retrievedChunks.length
              ? `<p style="color:#94a3b8">Retrieved ${retrievedChunks.length} matching RAG chunks in the right panel while offline.</p>`
              : "");
        }
      }
    }

    if (answerText) {
      state.history.push({ role: "user", content: promptText });
      state.history.push({ role: "assistant", content: answerText });
      footerEl.classList.remove("hidden");
      card.querySelector(".btn-export-card").addEventListener("click", () => {
        switchTab("docx");
        el("docx-content").value = answerText;
        el("docx-title").value = promptText.slice(0, 68).replace(/\s+\S*$/, "") || "Pratyasha AI Strategy Brief";
      });
    }
  } catch (err) {
    proseEl.innerHTML = `<p style="color:#fda4af">Request failed: ${escapeHtml(err.message)}</p>`;
  } finally {
    state.busy = false;
    el("btn-send").disabled = false;
    refreshHealth();
  }
}

async function uploadFile(file) {
  if (!file) return;
  el("upload-status").textContent = `Indexing ${file.name}...`;
  const fd = new FormData();
  fd.append("file", file);
  fd.append("target", el("upload-target").value);
  try {
    const r = await fetch("/api/upload", { method: "POST", body: fd });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || "Upload failed");
    el("upload-status").textContent = `Indexed ${data.uploaded} (${data.ingest.total_chunks} total chunks)`;
    refreshHealth();
  } catch (err) {
    el("upload-status").textContent = `Error: ${err.message}`;
  }
}

function wireEvents() {
  document.querySelectorAll("#scope-chips .chip").forEach((b) =>
    b.addEventListener("click", () => {
      state.scope = b.dataset.scope;
      document.querySelectorAll("#scope-chips .chip").forEach((x) => x.classList.toggle("active", x === b));
    })
  );

  document.querySelectorAll(".pb-btn").forEach((b) =>
    b.addEventListener("click", () => setPlaybook(b.dataset.pb))
  );

  document.querySelectorAll(".mode-btn").forEach((b) =>
    b.addEventListener("click", () => setMode(b.dataset.mode))
  );

  document.querySelectorAll(".tab-btn").forEach((b) =>
    b.addEventListener("click", () => switchTab(b.dataset.tab))
  );

  document.querySelectorAll(".starter-btn").forEach((b) =>
    b.addEventListener("click", () => {
      setPlaybook(b.dataset.pb || "sprint_qa");
      submitChat(b.dataset.prompt);
    })
  );

  el("chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    submitChat(el("prompt-input").value);
  });

  el("prompt-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitChat(el("prompt-input").value);
    }
  });

  document.addEventListener("paste", (e) => {
    const items = e.clipboardData?.items || [];
    for (const item of items) {
      if (item.type.startsWith("image/")) {
        attachImageFile(item.getAsFile());
        break;
      }
    }
  });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      switchTab("rag");
      el("rag-query-input").focus();
    }
  });

  el("image-input").addEventListener("change", (e) => attachImageFile(e.target.files[0]));
  el("btn-remove-image").addEventListener("click", clearAttachedImage);
  el("btn-dismiss-banner").addEventListener("click", () => el("setup-banner").classList.add("hidden"));
  el("btn-llm-status").addEventListener("click", () => el("setup-banner").classList.toggle("hidden"));

  el("btn-clear-chat").addEventListener("click", () => {
    state.history = [];
    el("chat-feed").querySelectorAll(".msg-card").forEach((c) => c.remove());
    el("welcome-card").classList.remove("hidden");
  });

  const dz = el("upload-dropzone");
  const uInput = el("upload-input");
  dz.addEventListener("click", () => uInput.click());
  uInput.addEventListener("change", (e) => uploadFile(e.target.files[0]));
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    uploadFile(e.dataTransfer.files[0]);
  });

  el("btn-reindex").addEventListener("click", async () => {
    el("upload-status").textContent = "Re-indexing knowledge base...";
    const r = await fetch("/api/ingest", { method: "POST" });
    const data = await r.json();
    el("upload-status").textContent = `Done: ${data.total_chunks} chunks indexed`;
    refreshHealth();
  });

  el("rag-search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runRagLookup(el("rag-query-input").value);
  });

  el("btn-generate-docx").addEventListener("click", async () => {
    const content = el("docx-content").value.trim();
    if (!content) {
      el("docx-status").textContent = "Paste Markdown content or click Export on a chat response first.";
      return;
    }
    el("docx-status").textContent = "Building OOXML .docx + validating...";
    try {
      const r = await fetch("/api/export/docx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          content,
          title: el("docx-title").value.trim() || "Pratyasha AI Strategy Brief",
          doc_type: el("docx-type").value,
          page_size: el("docx-page").value,
          sources: state.lastSources,
          use_llm_planner: el("docx-llm-plan").checked,
        }),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || "Export failed");
      el("docx-status").innerHTML =
        `OK: <a href="${escapeHtml(data.download_url)}" download style="color:#14b8a6">${escapeHtml(data.filename)}</a>\n` +
        `Size: ${Math.round(data.bytes / 1024)} KB | Charts: ${data.charts_embedded} | OOXML Valid: ${data.validation.ok}`;
      refreshExports();
    } catch (err) {
      el("docx-status").textContent = `Export failed: ${err.message}`;
    }
  });

  el("btn-run-audit").addEventListener("click", async () => {
    const text = el("audit-text").value;
    const baseline = el("audit-baseline").value.trim() || null;
    if (!text.trim()) return;
    const r = await fetch("/api/audit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, baseline }),
    });
    const a = await r.json();
    const lines = [
      `Score: ${a.score}/100 (${a.verdict})`,
      `Words: ${a.word_count} | Burstiness CoV: ${a.burstiness_cov} | MATTR: ${a.mattr}`,
      `Facts Preserved: ${a.facts_preserved ? "YES" : "NO (" + JSON.stringify(a.lost_facts) + ")"}`,
      `Regex Tells (${a.tell_count}):`,
      ...(a.tells || []).map((t) => `  L${t.line}: [${t.type}] "${t.match}" -> ${t.suggestion}`),
    ];
    el("audit-output").textContent = lines.join("\n");
  });
}

wireEvents();
refreshHealth();
refreshExports();
setInterval(refreshHealth, 8000);
