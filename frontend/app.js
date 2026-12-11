(() => {
"use strict";

/* ---------------------------------------------------------------- utilidades */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ESC[c]);
const brl = n => n == null ? "—" : Number(n).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const nf = (n, d = 0) => n == null ? "—" : Number(n).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d });
const hora = ts => (ts || "").slice(11, 19);
const dataHora = ts => ts ? `${ts.slice(8, 10)}/${ts.slice(5, 7)} ${ts.slice(11, 19)}` : "—";
const semZeros = s => (String(s ?? "").replace(/^0+/, "") || (s ? "0" : ""));
const mCpf = s => s ? String(s).replace(/\b(\d{3})\d{6}(\d{2})\b/, "$1.***.***-$2") : s;
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* sem storage */ } },
};

const TIPOS = ["REQUISICAO", "SQL_INSERT", "SQL_UPDATE", "RETORNO", "RETORNO_NFCE", "NFCE_STATUS", "NFCE",
  "IMPOSTOS", "SISTEMA", "CONEXAO", "ALERTA", "ERRO", "OUTRO"];
const ROTULOS = {
  inicio: "de", fim: "até", bomba: "bomba", venda_seq: "venda", cpf_funcionario: "CPF", frentista: "frentista",
  placa: "placa", id_venda: "ID venda", valor_min: "valor ≥", valor_max: "valor ≤", turno: "turno",
  funcionario: "funcionário", texto: "contém", excluir_texto: "não contém", regex: "regex", niveis: "nível", tipos: "tipo",
  tabelas: "tabela", operacoes: "operação", funcoes: "função", arquivo: "arquivo",
};

const S = {
  aba: "resumo", status: null, resumo: null, func: {},
  entradas: { offset: 0, limit: 100, ordem: "asc" },
  vendas: { offset: 0, limit: 100, soAlertas: false },
  token: 0,
};

/* ---------------------------------------------------------------- API */
function getApiToken() {
  try { return sessionStorage.getItem("logfilter_token") || ""; } catch { return ""; }
}
function setApiToken(tok) {
  try {
    if (tok) sessionStorage.setItem("logfilter_token", tok);
    else sessionStorage.removeItem("logfilter_token");
  } catch { /* sem storage */ }
}
async function api(caminho, params, opts = {}) {
  const url = caminho + (params && [...params].length ? "?" + params : "");
  const headers = new Headers(opts.headers || {});
  const tok = getApiToken();
  if (tok && !headers.has("X-API-Token")) headers.set("X-API-Token", tok);
  let r = await fetch(url, { ...opts, headers });
  if (r.status === 401) {
    const informado = window.prompt("Este servidor está em modo rede protegido.\nInforme o token de acesso exibido no terminal:");
    if (informado && informado.trim()) {
      setApiToken(informado.trim());
      headers.set("X-API-Token", informado.trim());
      r = await fetch(url, { ...opts, headers });
    }
  }
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* corpo não-JSON */ }
    const e = new Error(msg); e.status = r.status; throw e;
  }
  return r.json();
}
const carregando = on => $("#loadbar").classList.toggle("on", on);
function toast(msg, erro = false) {
  const t = document.createElement("div");
  t.className = "toast" + (erro ? " erro" : "");
  t.textContent = msg;
  $("#toasts").append(t);
  setTimeout(() => t.remove(), erro ? 7000 : 3500);
}

/* ---------------------------------------------------------------- funcionários (nomes) */
const nomeDe = cpf => S.func[String(cpf ?? "")] || "";
const rotuloFunc = (cpf, m) => nomeDe(cpf) || (m ? mCpf(cpf) : cpf) || "";
async function carregarFuncionarios() {
  try {
    const r = await api("/funcionarios");
    S.func = {}; S.funcLista = r.itens; S.funcArquivo = r.arquivo;
    r.itens.forEach(i => { if (i.nome) S.func[i.cpf] = i.nome; });
    $("#lista-nomes").innerHTML = [...new Set(Object.values(S.func))].sort((a, b) => a.localeCompare(b, "pt")).map(n => `<option value="${esc(n)}">`).join("");
  } catch { /* sem cadastro ainda */ }
}
function abrirFuncionarios() {
  const m = $("#mascarar").checked, itens = S.funcLista || [];
  $("#func-linhas").innerHTML = itens.length ? itens.map(i => `<tr><td><input data-cpf="${esc(i.cpf)}" value="${esc(i.nome)}" placeholder="Nome de quem é este CPF" aria-label="Nome do CPF ${esc(m ? mCpf(i.cpf) : i.cpf)}"></td>
    <td class="mono">${esc(m ? mCpf(i.cpf) : i.cpf)}</td><td>${esc(i.frentistas.join(", ") || "—")}</td><td class="n">${nf(i.vendas)}</td></tr>`).join("")
    : `<tr><td colspan="4" class="dim">Carregue os logs para ver os funcionários.</td></tr>`;
  $("#func-arquivo").textContent = S.funcArquivo ? "Salvo em " + S.funcArquivo : "";
  $("#dlg-func").showModal();
}
async function salvarFuncionarios() {
  const nomes = {};
  $$("#func-linhas input[data-cpf]").forEach(i => { if (i.value.trim()) nomes[i.dataset.cpf] = i.value.trim(); });
  try {
    await api("/funcionarios", null, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ nomes }) });
    toast("Nomes salvos.");
    await carregarFuncionarios(); atualizar();
  } catch (e) { toast("Não foi possível salvar: " + e.message, true); }
}

/* ---------------------------------------------------------------- filtros */
function filtrosAtuais() {
  const p = new URLSearchParams();
  $$("#filtros input[name]").forEach(i => {
    let v = i.value.trim();
    if (!v) return;
    if (i.type === "datetime-local") v = v.replace("T", " ");
    if (i.name === "valor_min" || i.name === "valor_max") v = v.replace(",", ".");
    p.set(i.name, v);
  });
  $$("#filtros .chips[data-name]").forEach(g => {
    const sel = $$("button[aria-pressed='true']", g).map(b => b.dataset.v);
    if (sel.length) p.set(g.dataset.name, sel.join(","));
  });
  return p;
}
function limparFiltros() {
  $$("#filtros input").forEach(i => i.value = "");
  $$("#filtros .chips button").forEach(b => b.setAttribute("aria-pressed", "false"));
}
function removerFiltro(nome) {
  $$(`#filtros input[name="${nome}"]`).forEach(i => i.value = "");
  $$(`#filtros .chips[data-name="${nome}"] button`).forEach(b => b.setAttribute("aria-pressed", "false"));
  aplicar();
}
function definirFiltro(nome, valor) {
  const i = $(`#filtros input[name="${nome}"]`);
  if (i) i.value = valor;
  aplicar();
}
function aplicar() {
  S.entradas.offset = 0; S.vendas.offset = 0;
  $("#rail").classList.remove("open");
  atualizar();
}

/* ---------------------------------------------------------------- carga de arquivos */
async function enviar(arquivos) {
  const ok = [...arquivos].filter(f => /\.(txt|zip)$/i.test(f.name));
  if (!ok.length) return toast("Nenhum arquivo .txt ou .zip na seleção.", true);
  const fd = new FormData();
  ok.forEach(f => fd.append("arquivos", f, f.name));
  carregando(true);
  try {
    const r = await api("/carregar", null, { method: "POST", body: fd });
    toast(`${nf(r.entradas)} entradas lidas de ${r.arquivos.length} arquivo(s).`);
    limparFiltros();
    await aplicarStatus();
    aplicar();
  } catch (e) {
    toast("Não foi possível ler os logs: " + e.message, true);
  } finally { carregando(false); }
}
async function aplicarStatus() {
  S.status = await api("/status");
  if (S.status.carregado) await carregarFuncionarios();
  const per = S.status.periodo;
  $("#quick-periodo").innerHTML = per
    ? `<button type="button" data-q="tudo">Período dos logs</button><button type="button" data-q="nada">Sem datas</button>` : "";
}

/* ---------------------------------------------------------------- atualização geral */
async function atualizar() {
  const meu = ++S.token;
  renderStatus();
  if (!S.status?.carregado) {
    $("#c-vendas").textContent = $("#c-entradas").textContent = $("#c-anomalias").textContent = "";
    if (S.aba === "historico") {
      carregando(true);
      try { await renderAba(meu); } catch (e) { if (meu === S.token) erroTela(e); } finally { if (meu === S.token) carregando(false); }
      return;
    }
    return vazio();
  }
  carregando(true);
  try {
    S.resumo = await api("/resumo", filtrosAtuais());
    if (meu !== S.token) return;
    $("#c-entradas").textContent = nf(S.resumo.total_entradas);
    $("#c-vendas").textContent = nf(S.resumo.vendas);
    $("#c-anomalias").textContent = S.resumo.vendas_com_alerta || "";
    renderStatus();
    await renderAba(meu);
  } catch (e) {
    if (meu === S.token) erroTela(e);
  } finally { if (meu === S.token) carregando(false); }
}
function renderStatus() {
  const st = S.status, el = $("#statusline");
  if (!st?.carregado) { el.innerHTML = ""; return; }
  const p = filtrosAtuais(), tags = [];
  for (const [k, v] of p) tags.push(`<span class="tag">${ROTULOS[k] || k}: ${esc(v)}<button type="button" data-rm="${k}" aria-label="Remover filtro ${ROTULOS[k] || k}">✕</button></span>`);
  el.innerHTML = `<span class="origem"><span><b>${nf(st.entradas)}</b> entradas em ${st.arquivos.length} arquivo(s)${st.origem ? ` · pasta ${esc(st.origem)}` : " · enviados manualmente"}</span>
      ${st.origem ? `<button type="button" data-acao="recarregar">Ler de novo</button>` : ""}</span>
    ${st.periodo ? `<span>${esc(st.periodo[0].slice(0, 19))} → ${esc(st.periodo[1].slice(0, 19))}</span>` : ""}
    ${tags.length ? `<span class="filtros-ativos">${tags.join("")}</span>` : ""}`;
}
function vazio() {
  $("#conteudo").innerHTML = `<div class="vazio">
    <div class="dropbox"><h2>Nenhum log carregado</h2>
    <p>Não encontrei a pasta <b>${esc(S.status?.pasta_padrao || "Área de Trabalho/29/29")}</b>. Coloque os logs lá e use <i>Procurar de novo</i>, ou envie os arquivos <b>webPostoSIGAFServer_*.txt</b> (ou um .zip) arrastando para cá.</p>
    <div class="acoes"><button class="btn primary" data-acao="arquivos" type="button">Escolher arquivos</button>
    <button class="btn" data-acao="recarregar" type="button">Procurar de novo</button>
    <button class="btn" data-acao="pasta" type="button">Escolher pasta</button></div></div>
    <p class="dim">Os arquivos são lidos nesta máquina e ficam só na memória do programa.</p></div>`;
}
function erroTela(e) {
  $("#conteudo").innerHTML = `<div class="vazio"><h2>Algo deu errado</h2><p>${esc(e.message)}</p>
    <button class="btn" type="button" data-acao="limpar">Limpar filtros</button></div>`;
}
async function renderAba(meu) {
  const f = { resumo: viewResumo, vendas: viewVendas, entradas: viewEntradas, anomalias: viewAnomalias, historico: viewHistorico }[S.aba];
  const html = await f();
  if (meu !== S.token) return;
  $("#conteudo").innerHTML = html;
}

async function recarregar() {
  carregando(true);
  try {
    const r = await api("/recarregar", null, { method: "POST" });
    toast(`${nf(r.entradas)} entradas lidas de ${r.origem}`);
    await aplicarStatus(); aplicar();
  } catch (e) { toast(e.message, true); }
  finally { carregando(false); }
}

/* ---------------------------------------------------------------- Resumo */
function barras(obj, { fmt = nf, cls = "", clique, ordem = "valor", max = 12, nomeFn = k => k } = {}) {
  let itens = Object.entries(obj || {});
  if (!itens.length) return `<p class="dim">Sem dados no recorte.</p>`;
  itens.sort(ordem === "chave" ? (a, b) => String(a[0]).localeCompare(b[0], "pt", { numeric: true }) : (a, b) => b[1] - a[1]);
  const mais = itens.length - max; itens = itens.slice(0, max);
  const topo = Math.max(...itens.map(i => i[1]), 1);
  return itens.map(([k, v]) => `<button type="button" class="barra ${clique ? "click" : ""}" ${clique ? `data-set="${clique}" data-val="${esc(k)}"` : "disabled"}>
    <span class="nome" title="${esc(nomeFn(k))}">${esc(nomeFn(k))}</span>
    <span class="trilha"><i class="${cls}" style="width:${Math.max(2, v / topo * 100)}%"></i></span>
    <span class="num">${fmt(v)}</span></button>`).join("") + (mais > 0 ? `<p class="dim">+ ${mais} outros</p>` : "");
}
function viewResumo() {
  const r = S.resumo, m = $("#mascarar").checked;
  const tabelas = {};
  Object.entries(r.por_tabela || {}).forEach(([k, v]) => tabelas[k] = v);
  const nivelCls = { WARN: "warn", ERROR: "err" };
  const niveis = Object.entries(r.por_nivel || {}).map(([k, v]) => `<button type="button" class="barra click" data-nivel="${k}">
    <span class="nome">${{ INFO: "Info", WARN: "Aviso", ERROR: "Erro" }[k] || k}</span>
    <span class="trilha"><i class="${nivelCls[k] || ""}" style="width:${Math.max(2, v / r.total_entradas * 100)}%"></i></span><span class="num">${nf(v)}</span></button>`).join("");
  return `<div class="kpis">
    <div class="kpi"><span>Vendas</span><strong>${nf(r.vendas)}</strong><small>${nf(r.total_entradas)} linhas de log</small></div>
    <div class="kpi ${r.vendas_com_alerta ? "alerta" : ""}"><span>Com divergência</span><strong>${nf(r.vendas_com_alerta)}</strong>
      <small>${r.vendas ? nf(r.vendas_com_alerta / r.vendas * 100, 1) + "% das vendas" : "—"}</small></div>
    <div class="kpi"><span>Valor pago</span><strong>${brl(r.valor_pago_total)}</strong></div>
    <div class="kpi"><span>Erros e avisos</span><strong>${nf((r.por_nivel?.ERROR || 0) + (r.por_nivel?.WARN || 0))}</strong>
      <small>${nf(r.por_nivel?.ERROR || 0)} erro(s), ${nf(r.por_nivel?.WARN || 0)} aviso(s)</small></div></div>
  <div class="grade">
    <section class="bloco"><h3>Vendas por bomba</h3>${barras(r.vendas_por_bomba, { clique: "bomba", ordem: "chave", nomeFn: k => "Bomba " + k })}</section>
    <section class="bloco"><h3>Valor abastecido por bomba</h3>${barras(r.valor_por_bomba, { fmt: brl, clique: "bomba", nomeFn: k => "Bomba " + k })}</section>
    <section class="bloco"><h3>Vendas por funcionário</h3>${barras(r.vendas_por_funcionario, { clique: "cpf_funcionario", nomeFn: k => rotuloFunc(k, m) })}</section>
    <section class="bloco"><h3>Nível dos eventos</h3>${niveis}</section>
    <section class="bloco"><h3>Tipo de evento</h3>${barras(r.por_tipo, { clique: "tipos", max: 14 })}</section>
    <section class="bloco"><h3>Operações no banco</h3>${barras(tabelas, { max: 14 })}</section>
  </div>`;
}

/* ---------------------------------------------------------------- Vendas */
function pager(total, est, alvo) {
  const { offset, limit } = est, ate = Math.min(offset + limit, total);
  return `<div class="pager" data-alvo="${alvo}"><span>${total ? `${nf(offset + 1)}–${nf(ate)} de ${nf(total)}` : "0 resultados"}</span>
    <select data-limit aria-label="Linhas por página">${[50, 100, 250, 500, 1000].map(n => `<option ${n === limit ? "selected" : ""}>${n}</option>`).join("")}</select>
    <button class="btn" data-pg="-1" ${offset <= 0 ? "disabled" : ""} type="button">Anterior</button>
    <button class="btn" data-pg="1" ${ate >= total ? "disabled" : ""} type="button">Próxima</button></div>`;
}
const pillNfce = s => s == null ? `<span class="dim">—</span>` : `<span class="pill ${s === 100 ? "ok" : "bad"}">${s}</span>`;
function linhaVenda(v, m) {
  const pag = (v.pagamentos || []).map(p => `${esc(p.tipo || "")}${p.bandeira ? " " + esc(p.bandeira) : ""}`).join(" + ");
  return `<tr class="click ${v.alertas.length ? "alerta" : ""}" data-venda="${v.venda_seq}" tabindex="0">
    <td class="n">${v.venda_seq}</td><td>${esc(dataHora(v.inicio))}</td><td>${esc(v.bomba ?? "—")}</td>
    <td>${nomeDe(v.cpf_funcionario) ? `<span class="nome-func">${esc(nomeDe(v.cpf_funcionario))}</span>` : esc(v.frentista || "—")}<div class="dim">${esc(m ? mCpf(v.cpf_funcionario) : v.cpf_funcionario) || ""}</div></td>
    <td>${esc(v.placa || "—")}</td><td class="dim">${pag || "—"}</td>
    <td class="n">${nf(v.litros, 2)}</td><td class="n">${brl(v.total_abastecimento)}</td><td class="n">${brl(v.valor_pago)}</td>
    <td>${pillNfce(v.nfce_status)}</td>
    <td>${v.ret == null ? "—" : v.ret === 0 ? `<span class="pill ok">0</span>` : `<span class="pill bad">${v.ret}</span>`}</td>
    <td>${v.alertas.length ? `<div class="alertas-cel">${v.alertas.map(a => `<span>${esc(a)}</span>`).join("")}</div>` : ""}</td></tr>`;
}
async function viewVendas() {
  const p = filtrosAtuais(); p.set("limit", S.vendas.limit); p.set("offset", S.vendas.offset);
  if (S.vendas.soAlertas) p.set("somente_alertas", "true");
  const r = await api("/vendas", p), m = $("#mascarar").checked;
  return `<div class="barra-ferramentas"><label><input type="checkbox" id="so-alertas" ${S.vendas.soAlertas ? "checked" : ""}> Só vendas com divergência</label></div>
  <div class="tabela-wrap"><table><thead><tr><th class="n">Venda</th><th>Início</th><th>Bomba</th><th>Funcionário</th><th>Placa</th><th>Pagamento</th>
    <th class="n">Litros</th><th class="n">Abastecido</th><th class="n">Pago</th><th>NFC-e</th><th>RET</th><th>Divergências</th></tr></thead>
    <tbody>${r.itens.map(v => linhaVenda(v, m)).join("") || `<tr><td colspan="12" class="dim">Nenhuma venda neste recorte.</td></tr>`}</tbody></table></div>
  ${pager(r.total, S.vendas, "vendas")}`;
}

/* ---------------------------------------------------------------- Entradas */
function pillNivel(n) { return n === "ERROR" ? `<span class="pill bad">Erro</span>` : n === "WARN" ? `<span class="pill warn">Aviso</span>` : `<span class="dim">Info</span>`; }
function linhaEntrada(e) {
  const longo = e.texto.length > 160 || e.texto.includes("\n");
  return `<tr class="${e.nivel === "ERROR" ? "err" : e.nivel === "WARN" ? "warn" : ""}">
    <td class="dim" title="${esc(e.arquivo)}">${esc(e.ts.slice(5, 23))}</td>
    <td><span class="pill tipo">${esc(e.tipo)}</span></td><td>${pillNivel(e.nivel)}</td>
    <td>${e.tabela ? `${esc(e.operacao || "")} <b>${esc(e.tabela)}</b>` : esc(e.funcao || "")}</td>
    <td class="n">${e.venda_seq ? `<a href="#" data-venda="${e.venda_seq}">${e.venda_seq}</a>` : ""}</td>
    <td><div class="texto ${longo ? "curto" : ""}">${esc(e.texto)}</div></td></tr>`;
}
async function viewEntradas() {
  const p = filtrosAtuais();
  p.set("limit", S.entradas.limit); p.set("offset", S.entradas.offset); p.set("ordem", S.entradas.ordem);
  p.set("mascarar", $("#mascarar").checked); p.set("max_texto", 1500);
  const r = await api("/entradas", p);
  return `<div class="barra-ferramentas"><label>Ordem
    <select id="ordem"><option value="asc" ${S.entradas.ordem === "asc" ? "selected" : ""}>Mais antigas primeiro</option>
    <option value="desc" ${S.entradas.ordem === "desc" ? "selected" : ""}>Mais recentes primeiro</option></select></label>
    <span class="dim">Clique num texto longo para expandir.</span></div>
  <div class="tabela-wrap"><table><thead><tr><th>Data/hora</th><th>Tipo</th><th>Nível</th><th>Tabela / função</th><th class="n">Venda</th><th>Texto</th></tr></thead>
    <tbody>${r.itens.map(linhaEntrada).join("") || `<tr><td colspan="6" class="dim">Nenhuma entrada neste recorte.</td></tr>`}</tbody></table></div>
  ${pager(r.total, S.entradas, "entradas")}`;
}

/* ---------------------------------------------------------------- Anomalias */
async function viewAnomalias() {
  const r = await api("/anomalias", filtrosAtuais()), m = $("#mascarar").checked;
  const cards = r.vendas_com_alerta.map(v => `<article class="card-anom" data-venda="${v.venda_seq}" tabindex="0">
    <header><b>Venda ${v.venda_seq}</b><span>${esc(dataHora(v.inicio))}</span><span class="dim">Bomba ${esc(v.bomba ?? "—")}</span>
    <span class="dim">${brl(v.valor_pago)}</span><span class="dim">${esc(rotuloFunc(v.cpf_funcionario, m))}</span></header>
    <ul>${v.alertas.map(a => `<li>${esc(a)}</li>`).join("")}</ul></article>`).join("");
  const ev = r.eventos_warn_error, lim = 500;
  return `<h2 class="secao">${r.vendas_com_alerta.length} venda(s) com divergência</h2>
    ${cards || `<p class="dim">Nenhuma divergência neste recorte.</p>`}
    <h2 class="secao secao-n">${ev.length} evento(s) de aviso ou erro</h2>
    ${ev.length ? `<div class="tabela-wrap"><table><thead><tr><th>Data/hora</th><th>Tipo</th><th>Nível</th><th>Tabela / função</th><th class="n">Venda</th><th>Texto</th></tr></thead>
    <tbody>${ev.slice(0, lim).map(linhaEntrada).join("")}</tbody></table></div>
    ${ev.length > lim ? `<p class="dim">Mostrando os ${lim} primeiros. Use a aba Entradas ou exporte para ver todos.</p>` : ""}` : `<p class="dim">Nenhum aviso ou erro neste recorte.</p>`}`;
}

/* ---------------------------------------------------------------- Gaveta: cupom da venda */
const lin = (k, v) => v == null || v === "" ? "" : `<div class="lin"><span>${esc(k)}</span><i></i><b>${v}</b></div>`;
async function abrirVenda(seq) {
  const dr = $("#drawer"), corpo = $("#drawer-body");
  corpo.innerHTML = `<p class="dim">Carregando venda ${seq}…</p>`;
  dr.classList.add("open"); dr.setAttribute("aria-hidden", "false"); $("#scrim").hidden = false;
  try {
    const m = $("#mascarar").checked;
    const r = await api(`/vendas/${seq}`, new URLSearchParams({ mascarar: m }));
    const v = r.resumo;
    const pags = (v.pagamentos || []).map(p => lin(`${p.tipo || "Pagamento"}${p.bandeira ? " " + p.bandeira : ""}${p.tipo_cartao ? " (" + p.tipo_cartao + ")" : ""}`, brl(p.valor))).join("");
    const alertas = v.alertas.length
      ? `<div class="alertas"><b>Divergências</b>${v.alertas.map(a => `<div>• ${esc(a)}</div>`).join("")}</div>`
      : `<div class="ok">Sem divergências detectadas.</div>`;
    corpo.innerHTML = `<div class="cupom">
      <h2>VENDA ${v.venda_seq}</h2><div class="sub">${esc(v.inicio)} · ${nf(v.duracao_s, 1)} s · ${esc(v.arquivo)}</div>
      ${alertas}<hr>
      ${lin("Bomba", esc(v.bomba))}${lin("Produto", esc(v.produto))}${lin("Litros", v.litros != null ? nf(v.litros, 3) : null)}
      ${lin("Frentista", esc(v.frentista))}${lin("Turno", esc(v.turno))}
      ${lin("Funcionário", esc(nomeDe(v.cpf_funcionario)))}${lin("CPF funcionário", esc(m ? mCpf(v.cpf_funcionario) : v.cpf_funcionario))}${lin("Placa", esc(v.placa))}
      <hr>${pags}<hr>
      ${lin("Total abastecimento", brl(v.total_abastecimento))}${lin("Valor do pedido", brl(v.valor_pedido))}
      <div class="lin total"><span>VALOR PAGO</span><i></i><b>${brl(v.valor_pago)}</b></div>
      <hr>
      ${lin("NFC-e status", v.nfce_status ?? "—")}${lin("Chave NF-e", esc(v.chave_nfe))}
      ${lin("RET", v.ret ?? "—")}${lin("Mensagem", esc(v.mensagem))}${lin("ID da venda", esc(v.id_venda))}${lin("Cupom", esc(v.cupom))}
      <hr><h3>Passo a passo no log (${r.entradas.length})</h3>
      <ul class="linha-tempo">${r.entradas.map(e => `<li><span class="t">${esc(hora(e.ts))}</span><span class="tp ${e.nivel === "ERROR" ? "e" : e.nivel === "WARN" ? "w" : ""}">${esc(e.tipo)}${e.tabela ? " " + esc(e.tabela) : ""}</span>
        <pre title="Clique para expandir">${esc(e.texto)}</pre></li>`).join("")}</ul></div>`;
  } catch (e) {
    corpo.innerHTML = `<p>${esc(e.message)}</p>`;
  }
}
function fecharGaveta() {
  $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); $("#scrim").hidden = true;
}

/* ---------------------------------------------------------------- Histórico */
async function viewHistorico() {
  const r = await api("/historico");
  const itens = r.itens || [];
  const podeSalvar = Boolean(S.status?.carregado);
  const linhas = itens.map(h => {
    const per = h.periodo ? `${esc(h.periodo[0].slice(0, 19))} → ${esc(h.periodo[1].slice(0, 19))}` : "—";
    const arqs = (h.arquivos || []).join(", ");
    return `<tr>
      <td><b>${esc(h.rotulo)}</b><div class="dim">${esc(h.criado_em.replace("T", " ").slice(0, 19))} UTC</div></td>
      <td title="${esc(arqs)}">${esc(h.origem || "envio manual")}<div class="dim">${(h.arquivos || []).length} arquivo(s)</div></td>
      <td>${per}</td>
      <td class="n">${nf(h.total_vendas)}</td>
      <td class="n">${h.vendas_com_alerta ? `<span class="pill bad">${nf(h.vendas_com_alerta)}</span>` : `<span class="pill ok">0</span>`}</td>
      <td class="n">${brl(h.valor_pago_total)}</td>
      <td class="n"><button class="btn ghost" type="button" data-rm-hist="${h.id}">Excluir</button></td>
    </tr>`;
  }).join("");
  return `<div class="barra-ferramentas">
    <button class="btn primary" type="button" data-acao="salvar-historico" ${podeSalvar ? "" : "disabled"}>Salvar análise atual no histórico</button>
    <span class="dim">${podeSalvar ? "Grava um resumo permanente em SQLite local para comparar cargas anteriores." : "Carregue os logs para salvar um novo snapshot."}</span>
  </div>
  <div class="tabela-wrap"><table><thead><tr><th>Rótulo / Data</th><th>Origem</th><th>Período</th><th class="n">Vendas</th><th class="n">Divergências</th><th class="n">Valor pago</th><th class="n">Ações</th></tr></thead>
    <tbody>${linhas || `<tr><td colspan="7" class="dim">Nenhuma análise salva ainda no histórico SQLite.</td></tr>`}</tbody></table></div>`;
}
async function salvarHistorico() {
  const padrao = `Carga ${new Date().toLocaleString("pt-BR")}`;
  const rotulo = window.prompt("Nome/rótulo para identificar esta análise no histórico:", padrao);
  if (rotulo === null) return;
  try {
    await api("/historico", null, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ rotulo }) });
    toast("Análise salva no histórico.");
    atualizar();
  } catch (e) { toast("Falha ao salvar histórico: " + e.message, true); }
}
async function removerHistorico(id) {
  try {
    await api(`/historico/${id}`, null, { method: "DELETE" });
    toast("Registro removido do histórico.");
    atualizar();
  } catch (e) { toast("Falha ao remover: " + e.message, true); }
}

/* ---------------------------------------------------------------- exportar */
function exportar(formato) {
  const p = filtrosAtuais();
  p.set("mascarar", $("#mascarar").checked);
  const tok = getApiToken();
  if (tok) p.set("token", tok);
  let rota = "/exportar?";
  if (formato === "vendas-csv") {
    if (S.vendas.soAlertas) p.set("somente_alertas", "true");
    rota = "/exportar-vendas?";
  } else {
    p.set("formato", formato);
  }
  const a = document.createElement("a");
  a.href = rota + p; a.download = "";
  document.body.append(a); a.click(); a.remove();
  $("#menu-export").hidden = true;
}

/* ---------------------------------------------------------------- eventos */
function trocarAba(aba) {
  S.aba = aba;
  $$("#tabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === aba));
  if (S.status?.carregado || aba === "historico") {
    const meu = ++S.token;
    carregando(true);
    renderAba(meu).catch(erroTela).finally(() => { if (meu === S.token) carregando(false); });
  }
}
function init() {
  const urlParams = new URLSearchParams(location.search);
  if (urlParams.get("token")) setApiToken(urlParams.get("token"));
  // chips de tipo
  $("#chips-tipos").innerHTML = TIPOS.map(t => `<button type="button" data-v="${t}">${t}</button>`).join("");
  $$("#filtros .chips").forEach(g => $$("button", g).forEach(b => b.setAttribute("aria-pressed", "false")));
  $("#filtros").addEventListener("click", e => {
    const b = e.target.closest(".chips button"); if (b) b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true");
  });
  $("#filtros").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); aplicar(); } });
  $("#filtros").addEventListener("submit", e => e.preventDefault());
  $("#aplicar").onclick = aplicar;
  $("#limpar").onclick = () => { limparFiltros(); aplicar(); };
  $("#quick-periodo").addEventListener("click", e => {
    const q = e.target.dataset.q; if (!q) return;
    const [i, f] = [$("input[name=inicio]"), $("input[name=fim]")];
    if (q === "nada") { i.value = f.value = ""; }
    else if (S.status?.periodo) { i.value = S.status.periodo[0].slice(0, 19).replace(" ", "T"); f.value = S.status.periodo[1].slice(0, 19).replace(" ", "T"); }
    aplicar();
  });

  $("#tabs").addEventListener("click", e => { const b = e.target.closest("[data-tab]"); if (b) trocarAba(b.dataset.tab); });
  $("#rail-toggle").onclick = () => $("#rail").classList.toggle("open");
  $("#mascarar").onchange = () => { store.set("mascarar", $("#mascarar").checked ? "1" : "0"); atualizar(); };
  $("#exportar").onclick = e => { e.stopPropagation(); const m = $("#menu-export"); m.hidden = !m.hidden; };
  $("#menu-export").addEventListener("click", e => { const f = e.target.dataset.fmt; if (f) exportar(f); });
  document.addEventListener("click", () => { $("#menu-export").hidden = true; });
  $("#carregar").onclick = () => $("#file-arquivos").click();
  $("#funcionarios").onclick = abrirFuncionarios;
  $("#func-salvar").addEventListener("click", () => salvarFuncionarios());
  $("#statusline").addEventListener("click", e => { if (e.target.closest("[data-acao=recarregar]")) recarregar(); });
  $("#tema").onclick = () => {
    const novo = document.documentElement.dataset.tema === "escuro" ? "claro" : "escuro";
    document.documentElement.dataset.tema = novo; store.set("tema", novo);
  };

  // conteúdo: delegação
  $("#statusline").addEventListener("click", e => { const r = e.target.dataset.rm; if (r) removerFiltro(r); });
  $("#conteudo").addEventListener("click", e => {
    const t = e.target;
    const ac = t.closest("[data-acao]");
    if (ac) { ({ recarregar, arquivos: () => $("#file-arquivos").click(), pasta: () => $("#file-pasta").click(), limpar: () => { limparFiltros(); aplicar(); }, "salvar-historico": salvarHistorico })[ac.dataset.acao]?.(); return; }
    const rmHist = t.closest("[data-rm-hist]");
    if (rmHist) { removerHistorico(rmHist.dataset.rmHist); return; }
    const set = t.closest("[data-set]");
    if (set) {
      const nome = set.dataset.set, val = set.dataset.val;
      if (nome === "tipos") { $$(`#chips-tipos button`).forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === val))); aplicar(); }
      else definirFiltro(nome, nome === "bomba" ? val : val);
      return;
    }
    const nv = t.closest("[data-nivel]");
    if (nv) { $$(`.chips[data-name=niveis] button`).forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === nv.dataset.nivel))); aplicar(); return; }
    const tx = t.closest(".texto.curto"); if (tx) { tx.classList.remove("curto"); return; }
    const vd = t.closest("[data-venda]"); if (vd) { e.preventDefault(); abrirVenda(vd.dataset.venda); return; }
    const pg = t.closest("[data-pg]");
    if (pg) { const alvo = pg.closest(".pager").dataset.alvo, est = S[alvo]; est.offset = Math.max(0, est.offset + est.limit * Number(pg.dataset.pg)); atualizar(); }
  });
  $("#conteudo").addEventListener("change", e => {
    const t = e.target;
    if (t.matches("[data-limit]")) { const est = S[t.closest(".pager").dataset.alvo]; est.limit = Number(t.value); est.offset = 0; atualizar(); }
    else if (t.id === "ordem") { S.entradas.ordem = t.value; S.entradas.offset = 0; atualizar(); }
    else if (t.id === "so-alertas") { S.vendas.soAlertas = t.checked; S.vendas.offset = 0; atualizar(); }
  });
  $("#conteudo").addEventListener("keydown", e => {
    if (e.key !== "Enter") return;
    const vd = e.target.closest("[data-venda]"); if (vd) abrirVenda(vd.dataset.venda);
  });

  // gaveta
  $("#drawer-close").onclick = fecharGaveta; $("#scrim").onclick = fecharGaveta;
  $("#drawer").addEventListener("click", e => { const p = e.target.closest(".linha-tempo pre"); if (p) p.classList.toggle("aberto"); });
  document.addEventListener("keydown", e => { if (e.key === "Escape") fecharGaveta(); });

  // upload
  $("#file-arquivos").onchange = e => { enviar(e.target.files); e.target.value = ""; };
  $("#file-pasta").onchange = e => { enviar(e.target.files); e.target.value = ""; };
  let nivel = 0;
  addEventListener("dragenter", e => { if (e.dataTransfer?.types?.includes("Files")) { nivel++; $("#dropveil").hidden = false; } });
  addEventListener("dragleave", () => { if (--nivel <= 0) { nivel = 0; $("#dropveil").hidden = true; } });
  addEventListener("dragover", e => e.preventDefault());
  addEventListener("drop", e => { e.preventDefault(); nivel = 0; $("#dropveil").hidden = true; if (e.dataTransfer.files.length) enviar(e.dataTransfer.files); });

  // preferências
  const tema = store.get("tema") || (matchMedia("(prefers-color-scheme: dark)").matches ? "escuro" : "claro");
  document.documentElement.dataset.tema = tema;
  if (store.get("mascarar") === "0") $("#mascarar").checked = false;

  aplicarStatus().then(async () => { if (!S.status.carregado) { try { await api("/recarregar", null, { method: "POST" }); await aplicarStatus(); } catch { /* segue para o envio manual */ } } })
    .then(atualizar).catch(e => { $("#conteudo").innerHTML = `<div class="vazio"><h2>Sem conexão com o servidor</h2><p>${esc(e.message)}</p></div>`; });
}
init();
})();
