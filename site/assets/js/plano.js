// @ts-check
/* Plano de governo do candidato a presidente, governador ou prefeito e, no caso do presidente, a que eixo dele se liga cada proposta enviada ao Congresso.
 * Só relação de assunto (tema oficial da Câmara e ministério beneficiado): não diz se o ato segue ou contraria o plano. */
import { esc, semAcento, urlSegura } from "./util.js";
import { fontes } from "./apis.js";

/** @typedef {{ numero: number, titulo: string, pagina: number }} EixoPlano */
/** @typedef {{ temas?: string[], eixosTema?: number[], orgaos?: string[], eixosOrgao?: number[] }} RelacaoPlano */
/** @typedef {{ ano: number, cargo?: string, uf?: string, nome?: string, url?: string, paginas?: number | null, eixos: EixoPlano[], relacoes?: Record<string, RelacaoPlano> }} PlanoGoverno */

/** @type {Record<string, string>} */
const CARGOS = { GOVERNADOR: "governador", PREFEITO: "prefeito" };

/** @type {(eixos: EixoPlano[], numeros: number[]) => string} */
const eixosEmTexto = (eixos, numeros) => numeros.map((n) => {
  const e = eixos.find((x) => x.numero === n);
  return e ? `eixo ${n}, “${esc(e.titulo)}” (p. ${e.pagina})` : `eixo ${n}`;
}).join("; ");
/** @type {(a: number[], b: number[]) => boolean} */
const iguais = (a, b) => a.length === b.length && a.every((n, i) => n === b[i]);

/** Bloco "no plano de governo" de uma proposta: o eixo pelo tema e o eixo pelo ministério beneficiado, quando existem.
 * @param {{ id: string | number }} x
 * @param {PlanoGoverno | null | undefined} plano */
export function relacaoComPlano(x, plano) {
  const r = plano && plano.relacoes && plano.relacoes[String(x.id)];
  if (!plano || !r) return "";
  const tema = r.eixosTema || [], orgao = r.eixosOrgao || [];
  /** @type {string[]} */
  const linhas = [];
  if (tema.length) linhas.push(`<b>Pelo tema oficial</b> (${esc((r.temas || []).join(", "))}): ${eixosEmTexto(plano.eixos, tema)}.`);
  if (r.orgaos && r.orgaos.length) {
    const quem = esc(r.orgaos.join(", "));
    if (!orgao.length) linhas.push(`<b>Ministério ou órgão beneficiado</b> (${quem}): sem eixo correspondente no plano.`);
    else if (iguais(tema, orgao)) linhas.push(`<b>Ministério ou órgão beneficiado</b> (${quem}): o mesmo eixo do tema.`);
    else linhas.push(`<b>Ministério ou órgão beneficiado</b> (${quem}): ${eixosEmTexto(plano.eixos, orgao)}.`);
  }
  if (!tema.length && !orgao.length && !linhas.length) {
    return `<div class="relacao-plano"><b>No plano de governo de ${plano.ano}:</b> sem relação direta registrada com um eixo${r.temas && r.temas.length ? ` (tema oficial: ${esc(r.temas.join(", "))})` : ""}.</div>`;
  }
  const link = urlSegura(plano.url) ? ` <a href="${esc(plano.url)}" rel="noopener">Plano no TSE</a>` : "";
  return `<div class="relacao-plano"><b>No plano de governo de ${plano.ano}</b>:${link}
    <ul class="etapas-texto">${linhas.map((t) => `<li>${t}</li>`).join("")}</ul></div>`;
}

/** Quadro do plano na aba Propostas: o que é, os eixos do sumário e o link para a candidatura no TSE.
 * @param {PlanoGoverno} plano
 * @param {string} nome */
export function painelPlano(plano, nome) {
  const eixos = plano.eixos || [];
  return `<section class="plano-governo"><h3>Plano de governo registrado em ${plano.ano}</h3>
    <p>Plano de governo que ${esc(nome)} entregou ao TSE ao se candidatar a ${CARGOS[plano.cargo || ""] || "presidente"} em ${plano.ano}${plano.paginas ? `: um PDF de ${plano.paginas} páginas` : ""}.
    ${eixos.length ? `O sumário dele tem ${eixos.length} eixos (a página é a do PDF):` : ""}</p>
    ${eixos.length ? `<ol class="eixos-plano">${eixos.map((e) => `<li value="${e.numero}">${esc(e.titulo)} <span class="pagina">p. ${e.pagina}</span></li>`).join("")}</ol>` : ""}
    ${plano.relacoes ? `<p>Em cada projeto e medida provisória que ele enviou ao Congresso, mostramos o eixo do plano que trata do mesmo assunto. É só a indicação
    de por onde começar a ler: se o ato segue ou contraria o plano, quem decide é quem lê.</p>` : ""}
    ${fontes([["Plano de governo no TSE (candidatura)", plano.url || ""]])}</section>`;
}

/** @typedef {{ id: string | number, tipo?: string, numero?: string | number, ano?: number, ementa?: string }} PropostaFiltravel */

/** Propostas que casam com o texto (ementa, tipo e número, tema oficial e órgão beneficiado) e com o eixo do plano.
 * `eixo`: "" = todas; "sem" = sem relação com eixo; número = propostas ligadas a esse eixo (pelo tema ou pelo ministério).
 * @template {PropostaFiltravel} T
 * @param {T[]} itens
 * @param {PlanoGoverno | null | undefined} plano
 * @param {{ busca?: string, eixo?: string }} [filtro]
 * @returns {T[]} */
export function filtrarPropostas(itens, plano, filtro = {}) {
  const palavras = semAcento(filtro.busca || "").split(/\s+/).filter(Boolean);
  const eixo = filtro.eixo || "";
  return itens.filter((x) => {
    const r = (plano && plano.relacoes && plano.relacoes[String(x.id)]) || {};
    const eixos = [...(r.eixosTema || []), ...(r.eixosOrgao || [])];
    if (eixo === "sem" ? eixos.length > 0 : eixo !== "" && !eixos.includes(Number(eixo))) return false;
    if (!palavras.length) return true;
    const texto = semAcento([x.ementa, x.tipo, `${x.numero}/${x.ano}`, ...(r.temas || []), ...(r.orgaos || [])].join(" "));
    return palavras.every((w) => texto.includes(w));
  });
}

/** Campos do filtro da lista de propostas: busca por texto e, havendo plano, o eixo.
 * @param {PlanoGoverno | null | undefined} plano */
export function filtroPropostas(plano) {
  const eixos = (plano && plano.eixos) || [];
  return `<div class="filtros dois filtro-propostas">
    <label class="campo">Buscar nas propostas<input id="busca-propostas" type="search" placeholder="Ex.: saúde, crédito, MPV 1400" autocomplete="off"></label>
    ${eixos.length ? `<label class="campo">Eixo do plano de governo<select id="eixo-propostas"><option value="">Todos</option>
      ${eixos.map((e) => `<option value="${e.numero}">${e.numero}. ${esc(e.titulo)}</option>`).join("")}
      <option value="sem">Sem relação direta com um eixo</option></select></label>` : ""}
  </div>
  <p class="contagem-propostas" id="contagem-propostas" aria-live="polite"></p>`;
}

/** Liga o filtro à lista: a cada digitação ou troca de eixo, refaz a lista com as propostas que casam.
 * @template {PropostaFiltravel} T
 * @param {ParentNode} raiz
 * @param {T[]} itens
 * @param {PlanoGoverno | null | undefined} plano
 * @param {(filtradas: T[]) => void} desenhar */
export function ligarFiltroPropostas(raiz, itens, plano, desenhar) {
  const busca = /** @type {HTMLInputElement | null} */ (raiz.querySelector("#busca-propostas"));
  const eixo = /** @type {HTMLSelectElement | null} */ (raiz.querySelector("#eixo-propostas"));
  const contagem = raiz.querySelector("#contagem-propostas");
  const aplicar = () => {
    const filtro = { busca: busca ? busca.value : "", eixo: eixo ? eixo.value : "" };
    const achadas = filtrarPropostas(itens, plano, filtro);
    if (contagem) contagem.textContent = filtro.busca || filtro.eixo ? `${achadas.length} de ${itens.length} propostas` : "";
    desenhar(achadas);
  };
  if (busca) busca.addEventListener("input", aplicar);
  if (eixo) eixo.addEventListener("change", aplicar);
}
