// @ts-check
/* Calendário legislativo: grade do mês, pauta do dia (Câmara e Senado) e votações nominais já feitas. */
import { $, esc, data, semAcento, param, carregar, urlSegura } from "./util.js";
import { erro } from "./comum.js";
import { linkParlamentar } from "./apis.js";

/** @typedef {{ r?: string, o?: number, k?: string, e?: string, rg?: string, rl?: string, sit?: string, res?: string, au?: string[] }} ItemPauta
 * @typedef {{ id: string, c: string, d: string, h?: string, t?: string, o?: string, on?: string, s?: string, ti?: string, lo?: string, u?: string, i?: ItemPauta[] }} EventoCal
 * @typedef {{ id: string, c: string, d: string, h?: string, p?: string, ds?: string, ok?: number | null, pl: { sim: number, nao: number, abstencao?: number } }} VotacaoCal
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

/** Tipo do evento para o filtro da lista: plenario, audiencia (audiência pública, seminário), reuniao (de comissão) ou outro. @param {EventoCal} e */
export function tipoEvento(e) {
  const t = semAcento(e.t || "");
  if (e.o === "PLEN" || /^sessao/.test(t)) return "plenario";
  if (/audiencia|seminario/.test(t)) return "audiencia";
  if (/reuniao|deliberativa/.test(t)) return "reuniao";
  return "outro";
}

/** Situação do evento em quatro grupos (andamento, prevista, encerrada, cancelada); outra situação vira "". @param {EventoCal} e */
export function grupoSituacao(e) {
  const s = semAcento(e.s || "");
  if (/^(em andamento|aberta)/.test(s)) return "andamento";
  if (/^(convocada|agendada)/.test(s)) return "prevista";
  if (/^(encerrada|realizada)/.test(s)) return "encerrada";
  if (/^(cancelada|suspensa)/.test(s)) return "cancelada";
  return "";
}

/** @param {EventoCal} e @param {{ tipo: string, sit: string, oculta: boolean }} l */
export function passaLista(e, l) {
  return (!l.tipo || tipoEvento(e) === l.tipo) && (!l.sit || grupoSituacao(e) === l.sit) && !(l.oculta && !(e.i || []).length);
}

/** Agrupa os eventos do dia por casa ou órgão; sem agrupamento, um grupo sem título (a ordem de entrada, que é por hora). @param {EventoCal[]} eventos @param {string} ord @returns {{ titulo: string, eventos: EventoCal[] }[]} */
export function agrupar(eventos, ord) {
  if (ord !== "casa" && ord !== "orgao") return [{ titulo: "", eventos }];
  const chave = (/** @type {EventoCal} */ e) => (ord === "casa" ? CASAS[/** @type {"c" | "s"} */ (e.c)] || "" : e.o || "Sem órgão");
  /** @type {Map<string, EventoCal[]>} */
  const grupos = new Map();
  for (const e of eventos) grupos.set(chave(e), [...(grupos.get(chave(e)) || []), e]);
  return [...grupos].sort(([a], [b]) => a.localeCompare(b, "pt-BR")).map(([titulo, lista]) => ({ titulo, eventos: lista }));
}

/** Primeiro dia depois de `depois` (AAAA-MM-DD) com algum evento; "" se nenhum. @param {EventoCal[]} eventos @param {string} depois */
export function primeiroDiaDepois(eventos, depois) {
  return eventos.reduce((melhor, e) => (e.d > depois && (!melhor || e.d < melhor) ? e.d : melhor), "");
}

const icsTexto = (/** @type {string} */ t) => t.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
/** Dobra a linha em 75 bytes, como manda o formato iCalendar. @param {string} linha */
function icsDobrar(linha) {
  const partes = [];
  let atual = "", bytes = 0;
  for (const c of linha) {
    const n = new TextEncoder().encode(c).length;
    if (bytes + n > (partes.length ? 74 : 75)) { partes.push(atual); atual = ""; bytes = 0; }
    atual += c; bytes += n;
  }
  partes.push(atual);
  return partes.join("\r\n ");
}
/** @param {Date} d */
const icsData = (d) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d+/, "");

/** Arquivo .ics (iCalendar) dos eventos. Hora de Brasília (UTC-3, sem horário de verão desde 2019); evento sem hora vira dia inteiro. @param {EventoCal[]} eventos @param {Date} agora */
export function gerarIcs(eventos, agora) {
  const linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Minha Bancada//Calendario legislativo//PT-BR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:Calendário legislativo"];
  for (const e of eventos) {
    const casa = CASAS[/** @type {"c" | "s"} */ (e.c)] || "";
    const itens = e.i || [];
    const descricao = [e.s && `Situação: ${e.s}`, e.ti, e.on, e.lo, itens.length ? `Pauta: ${itens.slice(0, 15).map((i) => i.r).filter(Boolean).join(", ")}${itens.length > 15 ? ` e mais ${itens.length - 15}` : ""}` : "Sem itens publicados", e.u && `Fonte: ${e.u}`].filter(Boolean).join("\n");
    linhas.push("BEGIN:VEVENT", `UID:${e.c}-${e.id}@minha-bancada`, `DTSTAMP:${icsData(agora)}`);
    if (e.h && /^\d\d:\d\d/.test(e.h)) {
      const [a, m, d] = e.d.split("-").map(Number), [h, mi] = e.h.split(":").map(Number);
      const ini = new Date(Date.UTC(a, m - 1, d, h + 3, mi));
      linhas.push(`DTSTART:${icsData(ini)}`, `DTEND:${icsData(new Date(ini.getTime() + 3600000))}`);
    } else {
      const fim = new Date(`${e.d}T00:00:00Z`);
      fim.setUTCDate(fim.getUTCDate() + 1);
      linhas.push(`DTSTART;VALUE=DATE:${e.d.replace(/-/g, "")}`, `DTEND;VALUE=DATE:${fim.toISOString().slice(0, 10).replace(/-/g, "")}`);
    }
    linhas.push(`SUMMARY:${icsTexto([casa, e.o, e.t].filter(Boolean).join(" · "))}`, `DESCRIPTION:${icsTexto(descricao)}`);
    if (e.lo) linhas.push(`LOCATION:${icsTexto(e.lo)}`);
    if (e.u && urlSegura(e.u)) linhas.push(`URL:${e.u}`);
    linhas.push("END:VEVENT");
  }
  linhas.push("END:VCALENDAR");
  return `${linhas.map(icsDobrar).join("\r\n")}\r\n`;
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
  const campos = { casa: /** @type {HTMLSelectElement} */ ($("#casa")), uf: /** @type {HTMLSelectElement} */ ($("#uf")), busca: /** @type {HTMLInputElement} */ ($("#busca")),
    tipo: /** @type {HTMLSelectElement} */ ($("#tipo")), sit: /** @type {HTMLSelectElement} */ ($("#sit")), ord: /** @type {HTMLSelectElement} */ ($("#ord")) };
  const oculta = /** @type {HTMLInputElement} */ ($("#oculta"));
  const CHAVES = /** @type {const} */ (["casa", "uf", "busca", "tipo", "sit", "ord"]);
  campos.uf.insertAdjacentHTML("beforeend", UFS.map((u) => `<option value="${u}">${u}</option>`).join(""));
  for (const k of CHAVES) if (q.get(k)) campos[k].value = /** @type {string} */ (q.get(k));
  oculta.checked = q.get("oculta") === "1";
  let eventoAlvo = q.get("evento") || "", rolar = Boolean(eventoAlvo);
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
  /** @type {{ eventos: EventoCal[], doDia: EventoCal[] }} */
  let ultimos = { eventos: [], doDia: [] };
  const filtrosLista = () => ({ tipo: campos.tipo.value, sit: campos.sit.value, oculta: oculta.checked });
  const gravarUrl = () => {
    const nq = new URLSearchParams();
    if (mes !== hoje.slice(0, 7)) nq.set("mes", mes);
    if (selecionado && selecionado !== hoje) nq.set("dia", selecionado);
    for (const k of CHAVES) if (campos[k].value) nq.set(k, campos[k].value);
    if (oculta.checked) nq.set("oculta", "1");
    if (eventoAlvo) nq.set("evento", eventoAlvo);
    history.replaceState(null, "", `${location.pathname}${nq.size ? `?${nq}` : ""}`);
  };

  const urlOk = (/** @type {string | undefined} */ u) => urlSegura(u);
  /** @param {ItemPauta} i @param {string} casa */
  function renderItem(i, casa) {
    const autores = (i.au || []).map((id) => ({ id, p: quem(i.k?.[0] === "s" ? "s" : "c", id) })).filter((a) => a.p);
    const link = i.k ? `<a href="proposicao.html?k=${encodeURIComponent(i.k)}"><b>${esc(i.r)}</b></a>` : `<b>${esc(i.r || "Item sem identificação")}</b>`;
    const casaAutor = i.k?.[0] === "s" ? "senado" : "camara";
    return `<li>${link}${i.e ? ` <span class="texto">${esc(i.e)}</span>` : ""}
      <span class="quando">${[i.rg, i.rl ? `Relator: ${i.rl}` : "", i.sit, i.res ? `Resultado: ${i.res}` : ""].filter(Boolean).map(esc).join(" · ")}${i.k && i.r ? ` · <a href="?busca=${esc(encodeURIComponent(i.r))}">Ver em que dias aparece</a>` : ""}</span>
      ${autores.length ? `<span class="quando">Autoria: ${autores.map((a) => `<a href="${esc(linkParlamentar(casaAutor, a.id))}">${esc(rotuloPolitico(a.p))}</a>`).join(", ")}</span>` : ""}</li>`;
  }
  /** @param {EventoCal} e @param {boolean} aberto */
  function renderEvento(e, aberto) {
    const hora = e.h ? `${esc(e.h)} · ` : "";
    const itens = e.i || [];
    const casa = esc(CASAS[/** @type {"c" | "s"} */ (e.c)] || "");
    const grupo = grupoSituacao(e), chave = `${e.c}-${e.id}`;
    const selo = e.s ? `<span class="cal-selo ${grupo}">${esc(e.s)}</span>` : "";
    return `<details class="cal-evento" id="ev-${esc(chave)}"${aberto ? " open" : ""}>
      <summary><b>${hora}${casa}${e.o ? ` · ${esc(e.o)}` : ""}</b> ${selo} <span class="quando">${[e.t, itens.length ? `${itens.length} ${itens.length === 1 ? "item" : "itens"} na pauta` : "sem itens publicados"].filter(Boolean).map(esc).join(" · ")}</span></summary>
      <p class="quando">${[e.on, e.lo].filter(Boolean).map(esc).join(" · ")}</p>
      ${e.ti ? `<p class="texto">${esc(e.ti)}</p>` : ""}
      ${itens.length ? `<ul class="itens">${itens.map((i) => renderItem(i, e.c)).join("")}</ul>` : ""}
      <p class="quando"><button type="button" class="cal-ics" data-ics="${esc(chave)}">Adicionar à agenda (.ics)</button></p>
      <p class="quando"><a href="?dia=${esc(e.d)}&evento=${esc(encodeURIComponent(chave))}">Link direto para este evento</a></p>
      ${urlOk(e.u) ? `<p class="quando"><a href="${esc(e.u)}" rel="noopener">Fonte: página do evento na ${casa || "Casa"}</a></p>` : `<p class="quando">Dado sem fonte.</p>`}
    </details>`;
  }
  /** @param {VotacaoCal} v */
  function renderVotacao(v) {
    const href = `votacao.html?id=${encodeURIComponent(v.id)}${v.c === "s" ? "&casa=senado" : ""}`;
    const resultado = v.ok === 1 ? `<span class="cal-selo aprovada">Aprovada</span>` : v.ok === 0 ? `<span class="cal-selo rejeitada">Rejeitada</span>` : "";
    return `<li><span class="quando">${v.h ? `${esc(v.h)} · ` : ""}${esc(CASAS[/** @type {"c" | "s"} */ (v.c)])}${v.p ? ` · <b>${esc(v.p)}</b>` : ""}</span> ${resultado}
      <a class="texto" href="${esc(href)}">${esc(v.ds || "Votação sem descrição")}</a>
      <span class="quando">Sim ${v.pl.sim} · Não ${v.pl.nao}${v.pl.abstencao ? ` · Abstenção ${v.pl.abstencao}` : ""}</span></li>`;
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
    const fl = filtrosLista();
    const eventos = (dados?.eventos || []).map((e) => filtrarEvento(e, f, quem)).filter((e) => e !== null).filter((e) => passaLista(e, fl));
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
    for (const el of document.querySelectorAll(".cal-legenda-busca")) /** @type {HTMLElement} */ (el).hidden = !f.busca.trim();
    for (const el of document.querySelectorAll(".cal-legenda-bancada")) { /** @type {HTMLElement} */ (el).hidden = !f.uf; if (f.uf) { const b = el.querySelector("b"); if (b) b.textContent = f.uf; } }
    $("#contagem").textContent = dados ? `${eventos.length} compromissos e ${votacoes.length} votações neste mês` : "Sem dados neste mês.";
    grade.innerHTML = DIAS.map((d) => `<span class="cal-semana" aria-hidden="true">${d}</span>`).join("") + diasDoMes(mes).map((d) => {
      if (!d) return `<span class="cal-vazio"></span>`;
      const n = porDia.get(d), fer = feriadoDoDia(d), rec = emRecesso(d);
      const nota = [fer && `feriado: ${fer.nome}`, rec && "recesso parlamentar"].filter(Boolean).join(", ");
      const rotulo = `${data(d, true)}: ${n ? `${n.e} compromissos (${n.ec} da Câmara, ${n.es} do Senado), ${n.v} votações${n.plen ? ", sessão deliberativa do Plenário" : ""}` : "nada"}${nota ? `; ${nota}` : ""}`;
      const classes = ["cal-dia-botao", d === hoje ? "hoje" : "", n ? "com-itens" : "", fer ? "feriado" : "", rec ? "recesso" : "", f.uf && n?.e ? "bancada" : "", f.busca.trim() && n?.e ? "achou" : ""].filter(Boolean).join(" ");
      const marcas = n ? `<span class="cal-marcas">${n.ec ? `<i class="m-pauta"><small>C</small>${n.ec}</i>` : ""}${n.es ? `<i class="m-pauta"><small>S</small>${n.es}</i>` : ""}${n.v ? `<i class="m-voto">${n.v}</i>` : ""}</span>` : "";
      return `<button type="button" class="${classes}" data-dia="${d}" aria-label="${esc(rotulo)}" title="${esc(nota)}" aria-pressed="${d === selecionado}">
        <span class="cal-num"><b>${Number(d.slice(8))}</b>${n?.plen ? `<span class="cal-plen" aria-hidden="true">★</span>` : ""}</span>${marcas}</button>`;
    }).join("");
    const doDia = eventos.filter((e) => e.d === selecionado), votosDia = votacoes.filter((v) => v.d === selecionado);
    dia.innerHTML = !selecionado ? `<p class="vazio">Escolha um dia para ver a pauta.</p>` : `<h2>${esc(data(selecionado, true))}${selecionado === hoje ? " (hoje)" : ""}</h2>
      ${doDia.length ? `<p><button type="button" class="cal-ics" data-ics="dia">Exportar os ${doDia.length} eventos do dia (.ics)</button></p>` : ""}
      ${avisosDoDia(selecionado)}
      ${votosDia.length ? `<h3 class="cal-secao">Votações nominais no Plenário</h3><ul class="itens">${votosDia.map(renderVotacao).join("")}</ul>` : ""}
      ${doDia.length ? `<h3 class="cal-secao">Pauta e reuniões (${doDia.length})</h3>${agrupar(doDia, campos.ord.value).map((g) => `${g.titulo ? `<h4 class="cal-grupo">${esc(g.titulo)} (${g.eventos.length})</h4>` : ""}${g.eventos.map((e) => renderEvento(e, doDia.length <= 3 || `${e.c}-${e.id}` === eventoAlvo)).join("")}`).join("")}` : ""}
      ${!doDia.length && !votosDia.length ? `<p class="vazio">Nada encontrado para este dia${f.uf || f.busca || f.casa || fl.tipo || fl.sit || fl.oculta ? " com esses filtros" : ""}.</p>` : ""}`;
    ultimos = { eventos, doDia };
    const temFiltro = Boolean(f.uf || f.busca.trim());
    /** @type {HTMLElement} */ ($("#prox-achado")).hidden = !temFiltro;
    const diasAchados = [...porDia].filter(([, n]) => n.e).length;
    if (dados && f.busca.trim()) $("#contagem").textContent += ` · a busca aparece em ${diasAchados} ${diasAchados === 1 ? "dia" : "dias"} deste mês`;
    gravarUrl();
    if (rolar) {
      const alvo = document.getElementById(`ev-${eventoAlvo}`);
      if (alvo) { alvo.scrollIntoView({ block: "nearest" }); rolar = false; }
    }
  }

  /** Baixa o arquivo .ics dos eventos. @param {EventoCal[]} lista @param {string} nome */
  function baixarIcs(lista, nome) {
    const msg = $("#atalho-msg");
    if (!lista.length) { msg.textContent = "Nenhum evento para exportar com esses filtros."; return; }
    const url = URL.createObjectURL(new Blob([gerarIcs(lista, new Date())], { type: "text/calendar;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `${nome}.ics` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    msg.textContent = `${lista.length} ${lista.length === 1 ? "evento exportado" : "eventos exportados"} em ${nome}.ics`;
  }
  /** Procura o primeiro dia depois do selecionado (ou de hoje) cujos eventos passam em `serve`, mês a mês. @param {(eventos: EventoCal[]) => EventoCal[]} serve @param {string} vazio */
  async function irParaProximo(serve, vazio) {
    const msg = $("#atalho-msg");
    msg.textContent = "Procurando…";
    const depois = selecionado || hoje;
    for (const m of indice.meses.filter((x) => x >= depois.slice(0, 7))) {
      const achado = primeiroDiaDepois(serve((await doMes(m))?.eventos || []), depois);
      if (achado) { mes = achado.slice(0, 7); selecionado = achado; eventoAlvo = ""; msg.textContent = ""; return desenhar(); }
    }
    msg.textContent = vazio;
  }
  $("#prox-sessao").addEventListener("click", () => irParaProximo((evs) => evs.filter(ehPlenarioDeliberativo), "Nenhuma sessão deliberativa do Plenário da Câmara depois deste dia nos dados."));
  $("#prox-achado").addEventListener("click", async () => {
    const f = filtros(), fl = filtrosLista();
    await carregarPoliticos();
    return irParaProximo((evs) => evs.map((e) => filtrarEvento(e, f, quem)).filter((e) => e !== null).filter((e) => passaLista(e, fl)), "Nenhum outro dia com esse resultado nos dados.");
  });
  $("#exp-mes").addEventListener("click", () => baixarIcs(ultimos.eventos, `calendario-${mes}`));
  dia.addEventListener("click", (e) => {
    const b = /** @type {HTMLElement} */ (e.target).closest("button[data-ics]");
    if (!(b instanceof HTMLElement)) return;
    const alvo = b.dataset.ics;
    if (alvo === "dia") return baixarIcs(ultimos.doDia, `calendario-${selecionado}`);
    const ev = ultimos.eventos.find((x) => `${x.c}-${x.id}` === alvo);
    if (ev) baixarIcs([ev], `evento-${ev.d}-${alvo}`);
  });

  grade.addEventListener("click", (e) => {
    const b = /** @type {HTMLElement} */ (e.target).closest("button[data-dia]");
    if (!(b instanceof HTMLElement)) return;
    selecionado = b.dataset.dia || "";
    eventoAlvo = "";
    desenhar();
  });
  $("#mes-anterior").addEventListener("click", () => { mes = somarMes(mes, -1); selecionado = ""; eventoAlvo = ""; desenhar(); });
  $("#mes-seguinte").addEventListener("click", () => { mes = somarMes(mes, 1); selecionado = ""; eventoAlvo = ""; desenhar(); });
  $("#mes-hoje").addEventListener("click", () => { mes = hoje.slice(0, 7); selecionado = hoje; desenhar(); });
  for (const c of [...Object.values(campos), oculta]) c.addEventListener("input", desenhar);
  await desenhar();
}
