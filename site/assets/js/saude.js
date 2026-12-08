// @ts-check
/* Saúde das fontes: última leitura, volume, tempo e situação de cada coletor (dados/saude.json, de gerar/saude.py). */
import { $, esc, carregar, urlSegura } from "./util.js";
import { filtrosNaUrl } from "./comum.js";

/**
 * @typedef {{ id: string, host: string, tipo: string, situacao: string, link: string }} Fonte
 * @typedef {{ chave: string, uf: string | null, grupo: string, brasil: boolean, frequencia: string, coletor: boolean,
 *   ultima_leitura: string | null, duracao_s: number | null, registros: Record<string, number>, avisos: string[],
 *   etapas_falhas: string[], fontes: Fonte[] }} Coletor
 */

const DIAS_SEM_LER = 2;
/** @type {Record<string, string>} */
const SITUACOES = { ativa: "Ativa", instavel: "Instável", fora: "Fora do ar", bloqueada: "Bloqueada" };

/**
 * Motivos de destaque de um coletor; `hoje` em AAAA-MM-DD. Linha sem coletor próprio nunca é destacada.
 * @param {Coletor} c
 * @param {string} hoje
 * @returns {string[]}
 */
export function problemas(c, hoje) {
  if (!c.coletor) return [];
  const achados = [];
  if (c.frequencia !== "evento") {
    if (!c.ultima_leitura) achados.push("Nunca lida");
    else {
      const dias = Math.round((Date.parse(hoje) - Date.parse(c.ultima_leitura)) / 864e5);
      if (dias > DIAS_SEM_LER) achados.push(`Sem leitura há ${dias} dias`);
    }
  }
  if (c.etapas_falhas.length) achados.push(`Etapa com falha: ${c.etapas_falhas.join(", ")}`);
  return achados;
}

/**
 * @param {Coletor[]} coletores
 * @param {{ uf: string, situacao: string }} filtro `situacao` é a de uma fonte ou "atencao" (coletor destacado)
 * @param {string} hoje
 * @returns {Coletor[]}
 */
export function filtrar(coletores, { uf, situacao }, hoje) {
  return coletores
    .filter((c) => !uf || c.uf === uf)
    .filter((c) => situacao !== "atencao" || problemas(c, hoje).length)
    .map((c) => (SITUACOES[situacao] ? { ...c, fontes: c.fontes.filter((f) => f.situacao === situacao) } : c))
    .filter((c) => !SITUACOES[situacao] || c.fontes.length);
}

/** @param {string} iso */
const dataBr = (iso) => iso.split("-").reverse().join("/");

/** @param {number} s */
const duracao = (s) => (s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);

/** @param {Fonte} f */
function itemFonte(f) {
  const link = urlSegura(f.link);
  const nome = link ? `<a href="${esc(link)}" rel="noopener">${esc(f.host)}</a>` : esc(f.host);
  return `<li>${nome} <span class="quando">${esc(f.id)} · ${esc(f.tipo)}</span> <span class="estado-api ${f.situacao === "ativa" ? "ok" : "erro"}">${esc(SITUACOES[f.situacao] || f.situacao)}</span></li>`;
}

/**
 * @param {Coletor} c
 * @param {string} hoje
 */
function linha(c, hoje) {
  const motivos = problemas(c, hoje);
  const volumes = Object.entries(c.registros);
  const situacao = motivos.length
    ? `<span class="estado-api erro">${esc(motivos.join("; "))}</span>`
    : c.coletor ? `<span class="estado-api ok">Em dia</span>` : "Sem coletor próprio";
  const avisos = c.avisos.length
    ? `<details><summary>Avisos (${c.avisos.length})</summary><ul class="fontes-lista">${c.avisos.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></details>`
    : "";
  return `<tr${motivos.length ? ' class="atencao"' : ""}>
    <td><b>${esc(c.chave)}</b> <span class="quando">${esc([c.uf, c.grupo, c.brasil ? "só responde do Brasil" : ""].filter(Boolean).join(" · "))}</span>
      <details><summary>Fontes (${c.fontes.length})</summary><ul class="fontes-lista">${c.fontes.map(itemFonte).join("")}</ul></details>${avisos}</td>
    <td>${c.ultima_leitura ? esc(dataBr(c.ultima_leitura)) : "—"}</td>
    <td>${c.duracao_s == null ? "—" : esc(duracao(c.duracao_s))}</td>
    <td>${volumes.length ? volumes.map(([e, n]) => `${esc(e)}: ${n.toLocaleString("pt-BR")}`).join("<br>") : "—"}</td>
    <td>${situacao}</td>
  </tr>`;
}

/**
 * @param {Coletor[]} coletores
 * @param {string} hoje
 */
export function tabela(coletores, hoje) {
  if (!coletores.length) return `<p class="vazio">Nenhum coletor com esse filtro.</p>`;
  return `<div class="rolagem"><table class="tabela">
    <thead><tr><th>Coletor e fontes</th><th>Última leitura</th><th>Tempo</th><th>Registros gravados</th><th>Situação</th></tr></thead>
    <tbody>${coletores.map((c) => linha(c, hoje)).join("")}</tbody>
  </table></div>`;
}

export async function paginaSaude(hoje = new Date().toISOString().slice(0, 10)) {
  const alvo = /** @type {HTMLElement} */ ($("#saude"));
  /** @type {Coletor[]} */
  let coletores;
  try {
    coletores = (await carregar("dados/saude.json")).coletores;
  } catch {
    alvo.innerHTML = `<p class="vazio">A saúde das fontes ainda não foi gerada.</p>`;
    return;
  }
  const uf = /** @type {HTMLSelectElement} */ ($("#uf"));
  const situacao = /** @type {HTMLSelectElement} */ ($("#situacao"));
  const ufs = [...new Set(coletores.flatMap((c) => (c.uf ? [c.uf] : [])))].sort();
  uf.insertAdjacentHTML("beforeend", ufs.map((u) => `<option value="${esc(u)}">${esc(u)}</option>`).join(""));
  situacao.insertAdjacentHTML("beforeend", Object.entries(SITUACOES).map(([v, t]) => `<option value="${v}">Com fonte: ${t.toLowerCase()}</option>`).join(""));
  filtrosNaUrl(["uf", "situacao"], () => {
    const lista = filtrar(coletores, { uf: uf.value, situacao: situacao.value }, hoje);
    const destacados = lista.filter((c) => problemas(c, hoje).length).length;
    $("#contagem").textContent = `Coletores: ${lista.length} · pedem atenção: ${destacados}`;
    alvo.innerHTML = tabela(lista, hoje);
  });
}

if (globalThis.document?.body?.dataset.pagina === "saude") paginaSaude();
