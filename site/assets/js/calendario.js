// @ts-check
/* Calendário legislativo: grade do mês, pauta do dia (Câmara e Senado) e votações nominais já feitas. */
import { $, esc, data, semAcento, param, carregar, urlSegura } from "./util.js";
import { erro } from "./comum.js";
import { linkParlamentar } from "./apis.js";

/** @typedef {{ r?: string, o?: number, k?: string, e?: string, rg?: string, rl?: string, sit?: string, res?: string, au?: string[] }} ItemPauta
 * @typedef {{ id: string, c: string, d: string, h?: string, t?: string, o?: string, on?: string, s?: string, ti?: string, lo?: string, u?: string, i?: ItemPauta[] }} EventoCal
 * @typedef {{ id: string, c: string, d: string, h?: string, p?: string, ds?: string, ok?: number | null, pl: { sim: number, nao: number } }} VotacaoCal
 * @typedef {{ m: string, eventos: EventoCal[], votacoes: VotacaoCal[] }} MesCal
 * @typedef {{ nome: string, uf: string, partido: string }} Politico */

const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const DIAS = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"];
const CASAS = { c: "Câmara", s: "Senado" };

const PLANALTO = "https://www.planalto.gov.br/ccivil_03/";
const LEIS = {
  "Lei 662/1949": `${PLANALTO}leis/l0662.htm`,
  "Lei 6.802/1980": `${PLANALTO}leis/l6802.htm`,
  "Lei 10.607/2002": `${PLANALTO}leis/2002/l10607.htm`,
  "Lei 14.759/2023": `${PLANALTO}_ato2023-2026/2023/lei/l14759.htm`,
};
/** Feriados nacionais de data fixa (MM-DD), com a lei que os cria. */
const FERIADOS = {
  "01-01": ["Confraternização Universal", "Lei 662/1949"],
  "04-21": ["Tiradentes", "Lei 662/1949"],
  "05-01": ["Dia do Trabalho", "Lei 662/1949"],
  "09-07": ["Independência do Brasil", "Lei 662/1949"],
  "10-12": ["Nossa Senhora Aparecida", "Lei 6.802/1980"],
  "11-02": ["Finados", "Lei 10.607/2002"],
  "11-15": ["Proclamação da República", "Lei 10.607/2002"],
  "11-20": ["Dia da Consciência Negra", "Lei 14.759/2023"],
  "12-25": ["Natal", "Lei 662/1949"],
};
const URL_RECESSO = `${PLANALTO}constituicao/constituicao.htm#art57`;

/** Feriado nacional de data fixa. @param {string} d AAAA-MM-DD @returns {{ nome: string, lei: string, url: string } | null} */
export function feriadoDoDia(d) {
  const f = /** @type {Record<string, string[]>} */ (FERIADOS)[d.slice(5)];
  return f ? { nome: f[0], lei: f[1], url: /** @type {Record<string, string>} */ (LEIS)[f[1]] } : null;
}

/** Recesso do Congresso (Constituição, art. 57): de 18 a 31 de julho e de 23 de dezembro a 1º de fevereiro. @param {string} d AAAA-MM-DD */
export function emRecesso(d) {
  const md = d.slice(5);
  return (md >= "07-18" && md <= "07-31") || md >= "12-23" || md <= "02-01";
}

/** Sessão deliberativa do Plenário da Câmara (a pauta do Plenário do Senado ainda não é coletada). @param {EventoCal} e */
export function ehPlenarioDeliberativo(e) {
  return e.c === "c" && e.o === "PLEN" && /^sessao deliberativa/.test(semAcento(e.t || ""));
}

/** Hoje em AAAA-MM-DD no fuso de Brasília (o dia da pauta é o de lá, não o de quem abre o site). */
export function hojeBrasil(agora = new Date()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo" }).format(agora);
}

/** @param {string} mes AAAA-MM
 * @param {number} delta */
export function somarMes(mes, delta) {
  const [a, m] = mes.split("-").map(Number);
  const d = new Date(Date.UTC(a, m - 1 + delta, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

/** Dias da grade do mês: células vazias até o dia da semana do dia 1, depois "AAAA-MM-DD". @param {string} mes @returns {(string | null)[]} */
export function diasDoMes(mes) {
  const [a, m] = mes.split("-").map(Number);
  const primeiro = new Date(Date.UTC(a, m - 1, 1)).getUTCDay();
  const total = new Date(Date.UTC(a, m, 0)).getUTCDate();
  return [...Array(primeiro).fill(null), ...Array.from({ length: total }, (_, i) => `${mes}-${String(i + 1).padStart(2, "0")}`)];
}

/** @param {EventoCal} e @param {{ casa: string, uf: string, busca: string }} f @param {(casa: string, id: string) => Politico | undefined} quem
 * Itens que passam no filtro de estado e na busca; sem filtro de estado nem busca, evento sem itens também passa. */
export function filtrarEvento(e, f, quem) {
  if (f.casa && e.c !== f.casa) return null;
  const itens = e.i || [];
  const doUf = (/** @type {ItemPauta} */ i) => !f.uf || (i.au || []).some((id) => quem(i.k?.[0] === "s" ? "s" : "c", id)?.uf === f.uf);
  const texto = (/** @type {ItemPauta} */ i) => semAcento([e.ti, e.t, e.o, e.on, i.r, i.e, i.rl, ...(i.au || []).map((id) => quem(i.k?.[0] === "s" ? "s" : "c", id)?.nome)].join(" "));
  const b = semAcento(f.busca.trim());
  const passa = (/** @type {ItemPauta} */ i) => doUf(i) && (!b || texto(i).includes(b));
  if (!itens.length) return f.uf || (b && !semAcento([e.ti, e.t, e.o, e.on].join(" ")).includes(b)) ? null : { ...e, i: [] };
  const ficam = itens.filter(passa);
  return ficam.length ? { ...e, i: ficam } : null;
}

/** @param {Politico | undefined} p */
const rotuloPolitico = (p) => (p ? `${p.nome} (${p.partido}/${p.uf})` : "");

export async function paginaCalendario() {
  const grade = $("#grade"), dia = $("#dia");
  /** @type {{ meses: string[] }} */
  let indice;
  try { indice = await carregar("dados/calendario/indice.json"); } catch (e) { return erro(grade, e); }
  const hoje = hojeBrasil();
  const q = new URLSearchParams(location.search);
  const campos = { casa: /** @type {HTMLSelectElement} */ ($("#casa")), uf: /** @type {HTMLSelectElement} */ ($("#uf")), busca: /** @type {HTMLInputElement} */ ($("#busca")) };
  campos.uf.insertAdjacentHTML("beforeend", UFS.map((u) => `<option value="${u}">${u}</option>`).join(""));
  for (const k of /** @type {const} */ (["casa", "uf", "busca"])) if (q.get(k)) campos[k].value = /** @type {string} */ (q.get(k));
  let mes = (param("mes") || hoje).slice(0, 7);
  let selecionado = param("dia") || (mes === hoje.slice(0, 7) ? hoje : "");
  /** @type {Map<string, MesCal | null>} */
  const cache = new Map();
  /** @type {{ c?: Map<string, Politico>, s?: Map<string, Politico> }} */
  const politicos = {};

  const quem = (/** @type {string} */ casa, /** @type {string} */ id) => politicos[/** @type {"c" | "s"} */ (casa)]?.get(String(id));
  async function carregarPoliticos() {
    if (politicos.c) return;
    const [dep, sen] = await Promise.all([carregar("dados/deputados.json").catch(() => []), carregar("dados/senadores.json").catch(() => [])]);
    politicos.c = new Map(dep.map((/** @type {any} */ d) => [String(d.id), d]));
    politicos.s = new Map(sen.map((/** @type {any} */ d) => [String(d.id), d]));
  }
  /** @param {string} m @returns {Promise<MesCal | null>} */
  async function doMes(m) {
    if (!cache.has(m)) cache.set(m, indice.meses.includes(m) ? await carregar(`dados/calendario/${m}.json`).catch(() => null) : null);
    return cache.get(m) ?? null;
  }
  const filtros = () => ({ casa: campos.casa.value, uf: campos.uf.value, busca: campos.busca.value });
  const gravarUrl = () => {
    const nq = new URLSearchParams();
    if (mes !== hoje.slice(0, 7)) nq.set("mes", mes);
    if (selecionado && selecionado !== hoje) nq.set("dia", selecionado);
    for (const k of /** @type {const} */ (["casa", "uf", "busca"])) if (campos[k].value) nq.set(k, campos[k].value);
    history.replaceState(null, "", `${location.pathname}${nq.size ? `?${nq}` : ""}`);
  };

  const urlOk = (/** @type {string | undefined} */ u) => urlSegura(u);
  /** @param {ItemPauta} i @param {string} casa */
  function renderItem(i, casa) {
    const autores = (i.au || []).map((id) => ({ id, p: quem(i.k?.[0] === "s" ? "s" : "c", id) })).filter((a) => a.p);
    const link = i.k ? `<a href="proposicao.html?k=${encodeURIComponent(i.k)}"><b>${esc(i.r)}</b></a>` : `<b>${esc(i.r || "Item sem identificação")}</b>`;
    const casaAutor = i.k?.[0] === "s" ? "senado" : "camara";
    return `<li>${link}${i.e ? ` <span class="texto">${esc(i.e)}</span>` : ""}
      <span class="quando">${[i.rg, i.rl ? `Relator: ${i.rl}` : "", i.sit, i.res ? `Resultado: ${i.res}` : ""].filter(Boolean).map(esc).join(" · ")}</span>
      ${autores.length ? `<span class="quando">Autoria: ${autores.map((a) => `<a href="${esc(linkParlamentar(casaAutor, a.id))}">${esc(rotuloPolitico(a.p))}</a>`).join(", ")}</span>` : ""}</li>`;
  }
  /** @param {EventoCal} e @param {boolean} aberto */
  function renderEvento(e, aberto) {
    const hora = e.h ? `${esc(e.h)} · ` : "";
    const itens = e.i || [];
    const casa = esc(CASAS[/** @type {"c" | "s"} */ (e.c)] || "");
    return `<details class="cal-evento"${aberto ? " open" : ""}>
      <summary><b>${hora}${casa}${e.o ? ` · ${esc(e.o)}` : ""}</b> <span class="quando">${[e.t, e.s, itens.length ? `${itens.length} ${itens.length === 1 ? "item" : "itens"} na pauta` : "sem itens publicados"].filter(Boolean).map(esc).join(" · ")}</span></summary>
      <p class="quando">${[e.on, e.lo].filter(Boolean).map(esc).join(" · ")}</p>
      ${e.ti ? `<p class="texto">${esc(e.ti)}</p>` : ""}
      ${itens.length ? `<ul class="itens">${itens.map((i) => renderItem(i, e.c)).join("")}</ul>` : ""}
      ${urlOk(e.u) ? `<p class="quando"><a href="${esc(e.u)}" rel="noopener">Fonte: página do evento na ${casa || "Casa"}</a></p>` : `<p class="quando">Dado sem fonte.</p>`}
    </details>`;
  }
  /** @param {VotacaoCal} v */
  function renderVotacao(v) {
    const href = `votacao.html?id=${encodeURIComponent(v.id)}${v.c === "s" ? "&casa=senado" : ""}`;
    const resultado = v.ok === 1 ? "Aprovada" : v.ok === 0 ? "Rejeitada" : "";
    return `<li><span class="quando">${v.h ? `${esc(v.h)} · ` : ""}${esc(CASAS[/** @type {"c" | "s"} */ (v.c)])}${v.p ? ` · <b>${esc(v.p)}</b>` : ""}${resultado ? ` · ${resultado}` : ""}</span>
      <a class="texto" href="${esc(href)}">${esc(v.ds || "Votação sem descrição")}</a>
      <span class="quando">Sim ${v.pl.sim}, Não ${v.pl.nao}</span></li>`;
  }

  /** @param {string} d */
  function avisosDoDia(d) {
    if (!d) return "";
    const fer = feriadoDoDia(d), avisos = [];
    if (fer) avisos.push(`Feriado nacional: ${esc(fer.nome)}. <a href="${esc(fer.url)}" rel="noopener">Fonte: ${esc(fer.lei)}</a>`);
    if (emRecesso(d)) avisos.push(`Recesso parlamentar: sem sessões ordinárias, só convocações extraordinárias. <a href="${esc(URL_RECESSO)}" rel="noopener">Fonte: Constituição, art. 57</a>`);
    return avisos.map((a) => `<p class="cal-aviso">${a}</p>`).join("");
  }

  async function desenhar() {
    const f = filtros();
    if (f.uf || f.busca) await carregarPoliticos();
    const dados = await doMes(mes);
    $("#mes-titulo").textContent = `${MESES[Number(mes.slice(5)) - 1].replace(/^./, (c) => c.toUpperCase())} de ${mes.slice(0, 4)}`;
    /** @type {HTMLButtonElement} */ ($("#mes-anterior")).disabled = !indice.meses.some((m) => m < mes);
    /** @type {HTMLButtonElement} */ ($("#mes-seguinte")).disabled = !indice.meses.some((m) => m > mes);
    const eventos = (dados?.eventos || []).map((e) => filtrarEvento(e, f, quem)).filter((e) => e !== null);
    const votacoes = (dados?.votacoes || []).filter((v) => !f.casa || v.c === f.casa);
    /** @type {Map<string, { e: number, ec: number, es: number, v: number, plen: boolean }>} */
    const porDia = new Map();
    const celula = (/** @type {string} */ d) => {
      let n = porDia.get(d);
      if (!n) porDia.set(d, (n = { e: 0, ec: 0, es: 0, v: 0, plen: false }));
      return n;
    };
    for (const e of eventos) { const n = celula(e.d); n.e++; if (e.c === "s") n.es++; else n.ec++; if (ehPlenarioDeliberativo(e)) n.plen = true; }
    for (const v of votacoes) celula(v.d).v++;
    for (const el of document.querySelectorAll(".cal-legenda-bancada")) { /** @type {HTMLElement} */ (el).hidden = !f.uf; if (f.uf) { const b = el.querySelector("b"); if (b) b.textContent = f.uf; } }
    $("#contagem").textContent = dados ? `${eventos.length} compromissos e ${votacoes.length} votações neste mês` : "Sem dados neste mês.";
    grade.innerHTML = DIAS.map((d) => `<span class="cal-semana" aria-hidden="true">${d}</span>`).join("") + diasDoMes(mes).map((d) => {
      if (!d) return `<span class="cal-vazio"></span>`;
      const n = porDia.get(d), fer = feriadoDoDia(d), rec = emRecesso(d);
      const nota = [fer && `feriado: ${fer.nome}`, rec && "recesso parlamentar"].filter(Boolean).join(", ");
      const rotulo = `${data(d, true)}: ${n ? `${n.e} compromissos (${n.ec} da Câmara, ${n.es} do Senado), ${n.v} votações${n.plen ? ", sessão deliberativa do Plenário" : ""}` : "nada"}${nota ? `; ${nota}` : ""}`;
      const classes = ["cal-dia-botao", d === hoje ? "hoje" : "", n ? "com-itens" : "", fer ? "feriado" : "", rec ? "recesso" : "", f.uf && n?.e ? "bancada" : ""].filter(Boolean).join(" ");
      const marcas = n ? `<span class="cal-marcas">${n.ec ? `<i class="m-pauta"><small>C</small>${n.ec}</i>` : ""}${n.es ? `<i class="m-pauta"><small>S</small>${n.es}</i>` : ""}${n.v ? `<i class="m-voto">${n.v}</i>` : ""}</span>` : "";
      return `<button type="button" class="${classes}" data-dia="${d}" aria-label="${esc(rotulo)}" title="${esc(nota)}" aria-pressed="${d === selecionado}">
        <span class="cal-num"><b>${Number(d.slice(8))}</b>${n?.plen ? `<span class="cal-plen" aria-hidden="true">★</span>` : ""}</span>${marcas}</button>`;
    }).join("");
    const doDia = eventos.filter((e) => e.d === selecionado), votosDia = votacoes.filter((v) => v.d === selecionado);
    dia.innerHTML = !selecionado ? `<p class="vazio">Escolha um dia para ver a pauta.</p>` : `<h2>${esc(data(selecionado, true))}${selecionado === hoje ? " (hoje)" : ""}</h2>
      ${avisosDoDia(selecionado)}
      ${votosDia.length ? `<h3 class="cal-secao">Votações nominais no Plenário</h3><ul class="itens">${votosDia.map(renderVotacao).join("")}</ul>` : ""}
      ${doDia.length ? `<h3 class="cal-secao">Pauta e reuniões</h3>${doDia.map((e) => renderEvento(e, doDia.length <= 3)).join("")}` : ""}
      ${!doDia.length && !votosDia.length ? `<p class="vazio">Nada encontrado para este dia${f.uf || f.busca || f.casa ? " com esses filtros" : ""}.</p>` : ""}`;
    gravarUrl();
  }

  grade.addEventListener("click", (e) => {
    const b = /** @type {HTMLElement} */ (e.target).closest("button[data-dia]");
    if (!(b instanceof HTMLElement)) return;
    selecionado = b.dataset.dia || "";
    desenhar();
  });
  $("#mes-anterior").addEventListener("click", () => { mes = somarMes(mes, -1); selecionado = ""; desenhar(); });
  $("#mes-seguinte").addEventListener("click", () => { mes = somarMes(mes, 1); selecionado = ""; desenhar(); });
  $("#mes-hoje").addEventListener("click", () => { mes = hoje.slice(0, 7); selecionado = hoje; desenhar(); });
  for (const c of Object.values(campos)) c.addEventListener("input", desenhar);
  await desenhar();
}
