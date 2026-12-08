// @ts-check
/* Fornecedores que mais recebem das cotas e verbas: Câmara, Senado e Assembleias. */
import { $, esc, reais, data, semAcento, carregar, urlSegura, param } from "./util.js";
import { listaPaginada, erro } from "./comum.js";
import { linkParlamentar } from "./apis.js";

/** @typedef {{ nome: string, partido?: string, uf?: string, valor: number, pagina?: string }} PoliticoPagador */
/** dados/fornecedores.json
 * @typedef {{ ano: number, fornecedores: { id: string, nome: string, documento?: string, total: number, politicos: number, notas: number,
 *   porCasa: Record<string, number>, maioresPoliticos: PoliticoPagador[] }[] }} Fornecedores */
/** @typedef {{ nome: string, url?: string }} FonteNomeada */
/** @typedef {{ pessoa: string, eleicao: number | string, uf: string, sequencial: string, via?: string, origem?: string, valor: number,
 *   ligacao: [string, string], pagoPeloMesmoPolitico?: { casa: string, id: string | number, valor: number }[] }} Doacao */
/** Linha de dados/nucleo/fornecedores.json.
 * @typedef {{ id: string, nome: string, documento?: string }} FornecedorNucleo */
/** dados/doadores_fornecedores.json
 * @typedef {{ anoPagamentos: number, cruzamentos: { fornecedor: string, doacoes: Doacao[] }[], resumo: { comPagamentoAoMesmoPolitico: number },
 *   fontes: { doacoes: FonteNomeada, pagamentos: Record<string, FonteNomeada> } }} Cruzamento */
/** dados/inidoneos_tcu.json: id do fornecedor -> condenações.
 * @typedef {Record<string, { cnpj: string, fim?: string, processo: string, deliberacao?: string, uf?: string }[]>} Inidoneos */
/** @typedef {{ abertura?: string, situacao?: string, situacaoData?: string, cnaePrincipal?: string, cnaesSecundarios?: string[], natureza?: string,
 *   porte?: string, capitalSocial?: number, uf?: string, municipio?: string, estabelecimentos?: number, diasAteNota?: number | null,
 *   primeiraNota?: string, socios?: [string, string, string, string][] }} Empresa */
/** dados/nucleo/empresas.json
 * @typedef {{ fonte?: { nome: string, url?: string, competencia: string }, tabelas: Record<string, Record<string, string>>,
 *   empresas: Record<string, Empresa>, recenteDias: number }} Empresas */
/** @typedef {(id: string) => string} BlocoPorId */

/** @type {Record<string, string>} */
const CASAS = { camara: "Câmara", senado: "Senado", estadual: "Assembleias" };

export async function paginaFornecedores() {
  const alvo = $("#resultado");
  /** @type {Fornecedores} */
  let j;
  try { j = await carregar("dados/fornecedores.json"); } catch (e) { return erro(alvo, e); }
  const empresa = await blocoEmpresa();
  const inidonea = await blocoInidoneo();
  const link = (/** @type {PoliticoPagador} */ p) => {
    const nome = `${esc(p.nome)} (${esc(p.partido || "s/p")}-${esc(p.uf || "")}, ${reais(p.valor)})`;
    return p.pagina ? `<a href="${esc(p.pagina)}">${nome}</a>` : nome;
  };
  const render = (/** @type {Fornecedores["fornecedores"][number]} */ f) => `<li>
    <span class="quando">${reais(f.total)}</span>
    <span class="texto"><b>${esc(f.nome)}</b> <span class="quando">${f.documento ? esc(f.documento) : "sem CNPJ ou CPF na fonte"}</span></span>
    <span class="texto"><span class="quando">${f.politicos} ${f.politicos === 1 ? "político" : "políticos"}, ${f.notas} ${f.notas === 1 ? "nota" : "notas"}
      · ${Object.entries(f.porCasa).map(([c, v]) => `${CASAS[c] || esc(c)} ${reais(v)}`).join(" · ")}</span>
      <br>Mais usado por ${f.maioresPoliticos.map(link).join(", ")}</span>
    ${inidonea(f.id)}${empresa(f.id)}</li>`;
  const desenhar = () => {
    const b = semAcento(/** @type {HTMLInputElement} */ ($("#busca")).value.trim());
    const casa = /** @type {HTMLSelectElement} */ ($("#casa")).value;
    const digitos = b.replace(/\D/g, "");
    const f = j.fornecedores.filter((x) => (!casa || x.porCasa[casa]) &&
      (!b || semAcento(x.nome).includes(b) || (digitos && (x.documento || "").replace(/\D/g, "").includes(digitos))));
    $("#contagem").textContent = `${f.length} dos ${j.fornecedores.length} fornecedores que mais receberam em ${j.ano}`;
    listaPaginada(alvo, f, render, 20, "Nenhum fornecedor encontrado com essa busca.");
  };
  $("#busca").addEventListener("input", desenhar);
  $("#casa").addEventListener("change", desenhar);
  const pedido = param("busca");   // assembleia.html liga o fornecedor do órgão pelo CNPJ base
  if (pedido) /** @type {HTMLInputElement} */ ($("#busca")).value = pedido;
  desenhar();
  doadoresEFornecedores(CASAS, empresa, inidonea);
}

/** @type {Record<string, string>} */
const LIGACAO = { cnpj: "mesmo CNPJ nas duas fontes", nome: "mesmo nome (a prestação de contas coletada não trazia o CNPJ)" };

/* Empresas que doaram a campanhas e foram pagas pela cota (scripts/gerar_doadores.py). Some se o arquivo não existe. */
/** @param {Record<string, string>} casas
 * @param {BlocoPorId} empresa
 * @param {BlocoPorId} inidonea */
async function doadoresEFornecedores(casas, empresa, inidonea) {
  /** @type {Cruzamento} */
  let cruz;
  /** @type {FornecedorNucleo[]} */
  let forn;
  /** @type {import("../tipos").Pessoa[]} */
  let pessoas;
  try {
    [cruz, forn, pessoas] = await Promise.all([carregar("dados/doadores_fornecedores.json"), carregar("dados/nucleo/fornecedores.json"), carregar("dados/nucleo/pessoas.json")]);
  } catch { return; }
  if (!cruz.cruzamentos.length) return;
  const cadastro = new Map(forn.map((f) => [f.id, f]));
  const pessoa = new Map(pessoas.map((p) => [p.id, p]));
  const fonte = (/** @type {FonteNomeada | undefined} */ f) => (f && urlSegura(f.url) ? `<a href="${esc(f.url)}" rel="noopener">${esc(f.nome)}</a>` : esc(f ? f.nome : ""));
  const paginaPaga = (/** @type {{ casa: string, id: string | number }} */ p) => (p.casa === "camara" || p.casa === "senado" ? linkParlamentar(p.casa, p.id) : null);
  const doacao = (/** @type {Doacao} */ d) => {
    const quem = pessoa.get(d.pessoa);
    const nome = quem ? esc(quem.nome) : "um eleito";
    const ficha = `politico.html?f=t/${encodeURIComponent(d.eleicao)}/${encodeURIComponent(d.uf)}&i=${encodeURIComponent(d.sequencial)}`;
    const como = d.via === "repasse" ? "por trás de um repasse de partido ou de outro candidato" : `doação${d.origem ? ` (${esc(d.origem.toLowerCase())})` : ""}`;
    const pagos = (d.pagoPeloMesmoPolitico || []).map((p) => {
      const rotulo = `${casas[p.casa] || esc(p.casa)} ${reais(p.valor)}`;
      return paginaPaga(p) ? `<a href="${esc(paginaPaga(p))}">${rotulo}</a>` : rotulo;
    });
    return `<span class="texto">Campanha de <a href="${esc(ficha)}">${nome}</a> em ${esc(d.eleicao)}: ${como}, <b>${reais(d.valor)}</b>.
      <span class="quando">Ligação: ${LIGACAO[d.ligacao[0]] || esc(d.ligacao[0])} (confiança ${esc(d.ligacao[1])}).</span>
      ${pagos.length ? `<br><b>O mesmo político pagou a esta empresa em ${esc(cruz.anoPagamentos)}:</b> ${pagos.join(", ")}.` : ""}</span>`;
  };
  const render = (/** @type {Cruzamento["cruzamentos"][number]} */ c) => {
    const f = cadastro.get(c.fornecedor) || /** @type {FornecedorNucleo} */ ({ nome: c.fornecedor });
    return `<li><span class="texto"><b>${esc(f.nome)}</b> <span class="quando">${f.documento ? esc(f.documento) : ""}</span></span>
      ${c.doacoes.map(doacao).join("")}${inidonea(c.fornecedor)}${empresa(c.fornecedor)}</li>`;
  };
  $("#doadores").hidden = false;
  $("#contagem-doadores").textContent = `${cruz.cruzamentos.length} empresas; ${cruz.resumo.comPagamentoAoMesmoPolitico} receberam da cota do mesmo político que recebeu a doação`;
  listaPaginada($("#resultado-doadores"), cruz.cruzamentos, render, 20, "Nenhuma empresa em comum.");
  const pag = Object.entries(cruz.fontes.pagamentos).map(([c, f]) => `${casas[c] || esc(c)}: ${fonte(f)}`).join("; ");
  $("#fontes-doadores").innerHTML = `Fontes: doações, ${fonte(cruz.fontes.doacoes)}; pagamentos da cota em ${esc(cruz.anoPagamentos)}, ${pag}.`;
}

/* Empresas declaradas inidôneas pelo TCU (inidoneos_tcu.json, scripts/coletar_tcu.py). Devolve id do fornecedor -> HTML; vazia se não há o arquivo. */
/** @returns {Promise<BlocoPorId>} */
async function blocoInidoneo() {
  /** @type {Inidoneos} */
  let j;
  try { j = await carregar("dados/inidoneos_tcu.json"); } catch { return () => ""; }
  return (id) => (j[id] || []).map((x) => `<span class="texto"><b>Declarada inidônea pelo TCU</b> (CNPJ ${esc(x.cnpj)}), proibida de licitar com a administração federal${x.fim ? ` até ${data(x.fim)}` : ""}.
    <span class="quando">Processo ${esc(x.processo)}${x.deliberacao ? `, ${esc(x.deliberacao)}` : ""}${x.uf ? `, ${esc(x.uf)}` : ""}.
    Fonte: <a href="https://contas.tcu.gov.br/ords/condenacao/consulta/inidoneos" rel="noopener">TCU, licitantes inidôneos</a>.</span></span>`).join("");
}

/** @type {(c: string) => string} */
const cnae = (c) => (c && c.length === 7 ? `${c.slice(0, 4)}-${c.slice(4, 5)}/${c.slice(5)}` : c);

/* Dados cadastrais da empresa pela Receita (nucleo/empresas.json, scripts/gerar_empresas.py). Devolve uma função id -> HTML; vazia se não há o arquivo. */
/** @returns {Promise<BlocoPorId>} */
async function blocoEmpresa() {
  /** @type {Empresas} */
  let j;
  try { j = await carregar("dados/nucleo/empresas.json"); } catch { return () => ""; }
  if (!j.fonte) return () => "";
  const t = j.tabelas;
  const nome = (/** @type {string} */ tabela, /** @type {string} */ c) => (c ? `${esc(cnae(c))}${t[tabela] && t[tabela][c] ? ` ${esc(t[tabela][c])}` : ""}` : "");
  const fonte = `${urlSegura(j.fonte.url) ? `<a href="${esc(j.fonte.url)}" rel="noopener">${esc(j.fonte.nome)}</a>` : esc(j.fonte.nome)}, base de ${esc(j.fonte.competencia)}`;
  return (id) => {
    const e = j.empresas[id];
    if (!e) return "";
    const partes = [
      e.abertura ? `Aberta em ${data(e.abertura)}` : null,
      e.situacao ? `situação: ${esc(t.situacao[e.situacao] || e.situacao)}${e.situacaoData ? ` desde ${data(e.situacaoData)}` : ""}` : null,
      e.cnaePrincipal ? `atividade principal: ${nome("cnae", e.cnaePrincipal)}${e.cnaesSecundarios ? ` (mais ${e.cnaesSecundarios.length} secundárias)` : ""}` : null,
      e.natureza ? `natureza jurídica: ${nome("natureza", e.natureza)}` : null,
      e.porte ? esc(t.porte[e.porte] || e.porte) : null,
      e.capitalSocial ? `capital social ${reais(e.capitalSocial)}` : null,
      e.uf ? `${e.municipio && t.municipio[e.municipio] ? `${esc(t.municipio[e.municipio])}/` : ""}${esc(e.uf)}` : null,
      e.estabelecimentos > 1 ? `${e.estabelecimentos} estabelecimentos` : null,
    ].filter(Boolean);
    const recente = e.diasAteNota != null && e.diasAteNota >= 0 && e.diasAteNota <= j.recenteDias;
    const nota = e.primeiraNota && e.diasAteNota != null
      ? `<br>${recente ? "<b>" : ""}A primeira nota do ano nesta base é de ${data(e.primeiraNota)}, ${e.diasAteNota} dias depois da abertura.${recente ? "</b>" : ""}` : "";
    const socios = (e.socios || []).length
      ? `<details><summary>${e.socios.length} ${e.socios.length === 1 ? "sócio" : "sócios"} no cadastro</summary><ul>${e.socios.map(([n, q, entrada, tipo]) =>
        `<li>${esc(n)} <span class="quando">${esc((t.tipoSocio[tipo] || "").toLowerCase())}${q && t.qualificacao[q] ? `, ${esc(t.qualificacao[q])}` : ""}${entrada ? `, desde ${data(entrada)}` : ""}</span></li>`).join("")}</ul></details>` : "";
    return `<span class="texto"><span class="quando">Receita Federal: ${partes.join(" · ")}.</span>${nota}${socios}
      <br><span class="quando">Fonte: ${fonte}. Fato cadastral; não indica irregularidade.</span></span>`;
  };
}
