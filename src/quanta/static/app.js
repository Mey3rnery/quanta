// Quanta ELN – single-page frontend, no build step.

const $ = (sel, root = document) => root.querySelector(sel);
const main = $("#main");

const KIND_LABEL = { experimental: "experimental", computational: "computacional", mixed: "misto" };

// ------------------------------------------------------------------ utils

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function fmtDate(iso) {
  // backend sends UTC; naive strings from SQLite are UTC as well
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z");
  return d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

function fmtSize(n) {
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i ? 1 : 0)} ${u[i]}`;
}

async function api(path, opts = {}) {
  const init = { ...opts };
  if (opts.json !== undefined) {
    init.method ??= "POST";
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(opts.json);
  }
  const r = await fetch("/api" + path, init);
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(msg);
  }
  return r.json();
}

function toast(msg) {
  const t = document.createElement("div");
  t.className = "toast";
  t.textContent = msg;
  document.body.append(t);
  setTimeout(() => t.remove(), 2800);
}

function renderMath(root) {
  if (!window.katex) return;
  root.querySelectorAll(".math").forEach((el) => {
    katex.render(el.textContent, el, {
      displayMode: el.classList.contains("block") || el.classList.contains("display"),
      throwOnError: false,
    });
  });
}

function setContent(el, html) {
  el.innerHTML = html;
  renderMath(el);
}

// ------------------------------------------------------------------ sidebar

let projects = [];

async function loadSidebar() {
  projects = await api("/projects");
  const tags = await api("/tags");
  const current = location.hash;
  $("#projects").innerHTML = projects.length
    ? projects.map((p) => `
      <li><a href="#/p/${p.id}" class="${current === `#/p/${p.id}` ? "active" : ""}">
        <span>${esc(p.name)}</span><span class="count">${p.entry_count}</span></a></li>`).join("")
    : `<li class="meta">nenhum projeto ainda</li>`;
  $("#tags").innerHTML = tags.map((t) =>
    `<li><a class="tag" href="#/tag/${encodeURIComponent(t)}">#${esc(t)}</a></li>`).join("");
}

$("#new-project").addEventListener("click", () => {
  $("#project-form").reset();
  $("#project-dialog").showModal();
});

$("#project-dialog").addEventListener("close", async () => {
  if ($("#project-dialog").returnValue !== "ok") return;
  const data = Object.fromEntries(new FormData($("#project-form")));
  try {
    const p = await api("/projects", { json: data });
    await loadSidebar();
    location.hash = `#/p/${p.id}`;
  } catch (e) { toast(e.message); }
});

let searchTimer;
$("#search").addEventListener("input", (ev) => {
  clearTimeout(searchTimer);
  const q = ev.target.value.trim();
  searchTimer = setTimeout(() => {
    location.hash = q ? `#/search/${encodeURIComponent(q)}` : "#/";
  }, 250);
});

// ------------------------------------------------------------------ views

function entryCard(e) {
  const project = projects.find((p) => p.id === e.project_id);
  const snippet = e.snippet
    ? `<div class="snippet">${esc(e.snippet).replaceAll("&lt;mark&gt;", "<mark>").replaceAll("&lt;/mark&gt;", "</mark>")}</div>`
    : "";
  return `
    <a class="card" href="#/e/${e.id}">
      <h3>${esc(e.title)}</h3>
      <div class="row meta">
        ${project ? `<span>${esc(project.name)}</span>·` : ""}
        <span>${fmtDate(e.updated_at)}</span>·<span>rev ${e.revision}</span>
        ${e.tags.map((t) => `<span class="tag">#${esc(t)}</span>`).join("")}
      </div>
      ${snippet}
    </a>`;
}

function entryList(entries, emptyMsg) {
  return entries.length
    ? `<div class="list">${entries.map(entryCard).join("")}</div>`
    : `<div class="empty">${emptyMsg}</div>`;
}

async function viewHome() {
  const entries = await api("/entries");
  main.innerHTML = `
    <h1>Caderno</h1>
    <p class="sub">Entradas recentes de todos os projetos.</p>
    ${projects.length ? "" : `<div class="notice">Comece criando um projeto no <b>+</b> da barra lateral.</div>`}
    ${entryList(entries, "Nenhuma entrada ainda.")}`;
}

async function viewProject(id) {
  const p = projects.find((x) => x.id === id) ?? (await loadSidebar(), projects.find((x) => x.id === id));
  if (!p) return notFound();
  const entries = await api(`/entries?project_id=${id}`);
  main.innerHTML = `
    <div class="row">
      <h1>${esc(p.name)}</h1><span class="kind ${p.kind}">${KIND_LABEL[p.kind]}</span>
      <span class="spacer"></span>
      <a href="#/new/${p.id}"><button class="primary">Nova entrada</button></a>
    </div>
    <p class="sub">${esc(p.description) || "&nbsp;"}</p>
    ${entryList(entries, "Nenhuma entrada neste projeto.")}`;
}

async function viewTag(tag) {
  const entries = await api(`/entries?tag=${encodeURIComponent(tag)}`);
  main.innerHTML = `<h1><span class="tag" style="font-size:20px">#${esc(tag)}</span></h1>
    ${entryList(entries, "Nenhuma entrada com esta tag.")}`;
}

async function viewSearch(q) {
  if ($("#search").value.trim() !== q) $("#search").value = q;
  const entries = await api(`/entries?q=${encodeURIComponent(q)}`);
  main.innerHTML = `<h1>Busca</h1><p class="sub">“${esc(q)}”: ${entries.length} resultado(s)</p>
    ${entryList(entries, "Nada encontrado.")}`;
}

async function viewEntry(id, revNumber = null) {
  const [e, revs] = await Promise.all([api(`/entries/${id}`), api(`/entries/${id}/revisions`)]);
  const project = projects.find((p) => p.id === e.project_id);
  let title = e.title, html = e.html, banner = "";
  if (revNumber !== null && revNumber !== e.revision) {
    const r = await api(`/entries/${id}/revisions/${revNumber}`);
    title = r.title; html = r.html;
    banner = `<div class="notice">Você está vendo a <b>revisão ${r.number}</b> de ${e.revision}
      (${fmtDate(r.created_at)}, ${esc(r.author)}). <a href="#/e/${id}">Ver atual →</a></div>`;
  }

  main.innerHTML = `
    ${banner}
    <div class="row">
      <h1>${esc(title)}</h1>
      <span class="spacer"></span>
      ${banner ? "" : `<a href="#/e/${id}/edit"><button>Editar</button></a>`}
    </div>
    <div class="row meta">
      ${project ? `<a href="#/p/${project.id}">${esc(project.name)}</a>·` : ""}
      <span>${esc(e.author)}</span>·<span>criada ${fmtDate(e.created_at)}</span>
      ${e.tags.map((t) => `<a class="tag" href="#/tag/${encodeURIComponent(t)}">#${esc(t)}</a>`).join("")}
    </div>
    <div class="layout">
      <article class="content" id="entry-content"></article>
      <div class="side">
        <section>
          <h4>Integridade</h4>
          <button id="verify">Verificar cadeia</button>
          <div id="verify-result" class="verify meta"></div>
        </section>
        <section>
          <h4>Anexos</h4>
          <ul id="attachments">${e.attachments.map((a) => `
            <li><a href="/api/attachments/${a.id}">${esc(a.filename)}</a>
              <span class="meta">${fmtSize(a.size)}</span>
              <button class="icon copy-md" data-md="${esc(mdLink(a))}" title="Copiar Markdown">⧉</button>
              <div class="hash" title="${a.sha256}">sha256 ${a.sha256.slice(0, 12)}…</div></li>`).join("")
            || `<li class="meta">nenhum</li>`}</ul>
          ${banner ? "" : `<input type="file" id="upload" multiple style="margin-top:8px">`}
        </section>
        <section>
          <h4>Histórico</h4>
          <ul>${[...revs].reverse().map((r) => `
            <li><a href="#/e/${id}/r/${r.number}">rev ${r.number}</a>
              <span class="meta">${fmtDate(r.created_at)} · ${esc(r.author)}</span>
              <div class="hash" title="${r.hash}">${r.hash.slice(0, 16)}…</div></li>`).join("")}
          </ul>
        </section>
      </div>
    </div>`;
  setContent($("#entry-content"), html);

  $("#verify").onclick = async () => {
    const v = await api(`/entries/${id}/verify`);
    const out = $("#verify-result");
    out.className = `verify meta ${v.ok ? "ok" : "bad"}`;
    out.innerHTML = v.ok
      ? `✓ ${v.revisions} revisão(ões) íntegras`
      : `✗ problemas:<br>${v.problems.map(esc).join("<br>")}`;
  };
  main.querySelectorAll(".copy-md").forEach((b) => b.onclick = async () => {
    await navigator.clipboard.writeText(b.dataset.md);
    toast("Markdown copiado: cole na entrada");
  });
  const up = $("#upload");
  if (up) up.onchange = async () => {
    for (const f of up.files) {
      const fd = new FormData();
      fd.append("file", f);
      try { await api(`/entries/${id}/attachments`, { method: "POST", body: fd }); }
      catch (err) { toast(`${f.name}: ${err.message}`); }
    }
    viewEntry(id);
  };
}

function mdLink(a) {
  const url = `/api/attachments/${a.id}`;
  return a.media_type.startsWith("image/") ? `![${a.filename}](${url})` : `[${a.filename}](${url})`;
}

async function viewEditor({ entryId = null, projectId = null }) {
  let e = { title: "", body: "", tags: [], project_id: projectId };
  if (entryId) e = await api(`/entries/${entryId}`);
  const project = projects.find((p) => p.id === e.project_id);
  if (!project) return notFound();

  main.innerHTML = `
    <div class="row">
      <h1>${entryId ? "Editar entrada" : "Nova entrada"}</h1>
      <span class="meta">${esc(project.name)}</span>
      <span class="spacer"></span>
      <a href="${entryId ? `#/e/${entryId}` : `#/p/${project.id}`}"><button>Cancelar</button></a>
      <button class="primary" id="save">Salvar</button>
    </div>
    ${entryId ? `<p class="sub">Salvar cria a revisão ${e.revision + 1}; as anteriores ficam preservadas.</p>` : ""}
    <div class="field"><input id="title" placeholder="Título" value="${esc(e.title)}"></div>
    <div class="field"><input id="tags" placeholder="tags separadas por vírgula (ex: calibração, lock-in)" value="${esc(e.tags.join(", "))}"></div>
    <div class="editor">
      <textarea id="body" placeholder="Markdown + LaTeX: $E = h\\nu$, $$\\int_0^\\infty e^{-x^2}dx$$">${esc(e.body)}</textarea>
      <div class="preview content" id="preview"></div>
    </div>`;

  const body = $("#body"), preview = $("#preview");
  let timer;
  const refresh = async () => setContent(preview, (await api("/render", { json: { body: body.value } })).html);
  body.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(refresh, 200); });
  refresh();
  $("#title").focus();

  const save = async () => {
    const payload = {
      title: $("#title").value.trim(),
      body: body.value,
      tags: $("#tags").value.split(",").map((t) => t.trim()).filter(Boolean),
    };
    if (!payload.title) return toast("O título é obrigatório");
    try {
      const saved = entryId
        ? await api(`/entries/${entryId}`, { method: "PUT", json: payload })
        : await api("/entries", { json: { ...payload, project_id: project.id } });
      await loadSidebar();
      location.hash = `#/e/${saved.id}`;
    } catch (err) { toast(err.message); }
  };
  $("#save").onclick = save;
  activeSave = save;
}

let activeSave = null; // set while the editor is open; Ctrl+S calls it
document.addEventListener("keydown", (ev) => {
  if (activeSave && (ev.ctrlKey || ev.metaKey) && ev.key === "s") { ev.preventDefault(); activeSave(); }
});

function notFound() {
  main.innerHTML = `<div class="empty">Não encontrado. <a href="#/">Voltar</a></div>`;
}

// ------------------------------------------------------------------ router

const routes = [
  [/^#?\/?$/, () => viewHome()],
  [/^#\/p\/(\d+)$/, (m) => viewProject(+m[1])],
  [/^#\/e\/(\d+)$/, (m) => viewEntry(+m[1])],
  [/^#\/e\/(\d+)\/r\/(\d+)$/, (m) => viewEntry(+m[1], +m[2])],
  [/^#\/e\/(\d+)\/edit$/, (m) => viewEditor({ entryId: +m[1] })],
  [/^#\/new\/(\d+)$/, (m) => viewEditor({ projectId: +m[1] })],
  [/^#\/tag\/(.+)$/, (m) => viewTag(decodeURIComponent(m[1]))],
  [/^#\/search\/(.+)$/, (m) => viewSearch(decodeURIComponent(m[1]))],
];

async function route() {
  const h = location.hash;
  activeSave = null;
  document.querySelectorAll("#projects a").forEach((a) =>
    a.classList.toggle("active", a.getAttribute("href") === h));
  for (const [re, fn] of routes) {
    const m = h.match(re);
    if (m) {
      try { await fn(m); } catch (err) { main.innerHTML = `<div class="empty">Erro: ${esc(err.message)}</div>`; }
      window.scrollTo(0, 0);
      return;
    }
  }
  notFound();
}

window.addEventListener("hashchange", route);

(async () => {
  const me = await api("/me");
  $("#whoami").textContent = `autor: ${me.author}`;
  await loadSidebar();
  // KaTeX is loaded with `defer`; module scripts also run deferred, in order — but be safe.
  if (!window.katex) await new Promise((r) => window.addEventListener("load", r, { once: true }));
  route();
})();
