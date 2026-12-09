// @ts-check
/* Deputado estadual: resumos e abas. */
import { marcarTermos } from "./glossario.js";
import { esc, reais, reaisCentavos, carregar, carregarItem, urlSegura } from "./util.js";
import { itemFicha } from "./comum.js";
import { semFonte } from "./ficha.js";
import { fontes, UFS } from "./apis.js";
import { perfilPadrao, painelPatrimonio, montarPatrimonio } from "./layout-politico.js";
import { montarParlamentar } from "./parlamentar.js";
import { painelEleicaoDe } from "./eleicao.js";
import { casaLegislativa } from "./assembleia.js";

/** @typedef {{ ano: number, total: number, meses: { mes: string | number, total: number }[],
 *   categorias: { categoria: string, total: number, originais: [string, number][] }[],
 *   fornecedores: { fornecedor: string, cnpj?: string, total: number }[],
 *   lancamentos?: { emissao?: string, mes?: string | number, fornecedor?: string, documento?: string, empenho?: string,
 *     descricao?: string, categoria?: string, valor: number, fonte?: string }[] }} AnoVerba */
/** dados/estadual/<UF>/<id>.json
 * @typedef {{ host?: string, fonte?: string, email?: string, foto?: string, titular?: boolean,
 *   votos: { id: string | number, voto: string }[], proposicoes: any[],
 *   verba?: { anos?: AnoVerba[], fonte?: string, arquivos?: string[] },
 *   remuneracao?: { mes: string | number, ano?: number, bruto: number, liquido: number, fonte?: string },
 *   gabinete?: { total?: number, coletadoEm?: string, simbolos: { simbolo?: string, quantidade: number }[],
 *     servidores: { nome: string, simbolo?: string }[], fonte?: string },
 *   presenca?: { periodos?: { periodo: string, presente?: number, ausente?: number, licenca?: number, totalSessoes?: number }[], fonte?: string },
 *   diarias?: { anos?: { ano: number, quantidade: number, total: number }[], fonte?: string, arquivos?: string[] },
 *   emendas?: { anos?: { ano: number, empenhado: number, pago: number }[], fonte?: string,
 *     pagamentos?: { data?: string, credor?: string, objeto?: string, valor: number, efetivado?: boolean }[] },
 *   normas?: { tipo: string, numero: string | number, ano: number, data?: string, ementa?: string, fonte?: string }[] }} DeputadoEstadual */
/** dados/votacoes_estadual_<UF>.json
 * @typedef {{ id: string | number, fonte?: string, documentos?: import("./apis.js").LinkFonte[] }} VotacaoEstadual */
/** Ficha do político (dados/p/...) que tem mandato estadual.
 * @typedef {import("./ficha.js").Ficha & { estadual: { uf: string, id: string | number }, email?: string, foto?: string,
 *   cargo?: string, totalBens?: number, bens?: [string, string, number][] }} FichaEstadual */
/* Resumos que o gerar_estaduais.py acrescenta ao JSON do deputado estadual quando a coleta da UF tem os arquivos (verba, remuneração, presença, diárias, emendas, gabinete). Cada bloco traz a fonte. */
const MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
/** @param {string | number | null | undefined} m
 * @returns {string} */
function rotuloMes(m) {
  const n = parseInt(String(m).split("-").pop(), 10);
  return n >= 1 && n <= 12 ? MESES_CURTOS[n - 1] : String(m ?? "");
}
/** @type {(iso: string | null | undefined) => string} */
const dataBr = (iso) => (/^\d{4}-\d\d-\d\d$/.test(iso || "") ? iso.split("-").reverse().join("/") : "");
/** @type {(url: string | null | undefined, texto: string) => string} */
const linkFonte = (url, texto) => (urlSegura(url) ? `<a href="${esc(url)}" rel="noopener">${esc(texto)}</a>` : "");
/* Fonte que é uma lista de arquivos (RR): diz em que pasta e com que nome está cada documento. */
/** @param {string[] | undefined} arquivos */
function ondeAchar(arquivos) {
  if (!arquivos?.length) return "";
  return `<details><summary>Onde achar os arquivos na página da fonte (pasta › nome)</summary><ul>${arquivos.map((a) => `<li>${esc(a.split("/").join(" › "))}</li>`).join("")}</ul></details>`;
}
/** @param {string} titulo
 * @param {string} texto HTML
 * @param {string} corpo HTML
 * @param {string | undefined} fonte
 * @param {string} nomeFonte
 * @param {string[]} [arquivos] */
function secaoEstadual(titulo, texto, corpo, fonte, nomeFonte, arquivos) {
  return `<h2>${esc(titulo)}</h2><p>${texto}</p>${corpo}${fonte ? fontes([[nomeFonte, fonte]]) : semFonte()}${ondeAchar(arquivos)}`;
}
/** @param {DeputadoEstadual} dep
 * @param {string} uf
 * @returns {string} */
export function resumosEstadual(dep, uf) {
  const s = resumosPorSecao(dep, uf);
  return s.gastos + s.emendas + s.atuacao;
}
/** Os resumos separados pelas seções do layout padrão do Perfil.
 * @param {DeputadoEstadual} dep
 * @param {string} uf
 * @returns {{ gastos: string, emendas: string, atuacao: string }} */
export function resumosPorSecao(dep, uf) {
  const casa = casaLegislativa(uf).curta;
  const tabela = (/** @type {string[]} */ cab, /** @type {unknown[][]} */ linhas) => `<div class="rolagem"><table class="tabela"><thead><tr>${cab.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${linhas.map((l) => `<tr>${l.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const html = { gastos: "", emendas: "", atuacao: "" };
  if (dep.verba?.anos?.length) {
    html.gastos += secaoEstadual("Verba/cota", "Gastos com a verba de gabinete ou cota parlamentar, por ano.", dep.verba.anos.map((a) => `
      <h3>${esc(a.ano ?? "")}: ${reaisCentavos(a.total)}</h3>
      <p>Por mês: ${a.meses.map((m) => `${esc(rotuloMes(m.mes))} ${reais(m.total)}`).join(", ")}.</p>
      ${tabela(["Categoria", "Total"], a.categorias.map((c) => [`<span title="${esc(c.originais.map(([r, v]) => `${r}: ${reais(v)}`).join("\n"))}">${marcarTermos(esc(c.categoria))}</span>`, reais(c.total)]))}
      ${a.fornecedores.length ? tabela(["Maiores fornecedores", "CNPJ", "Total"], a.fornecedores.map((f) => [esc(f.fornecedor), esc(f.cnpj || ""), reais(f.total)])) : ""}
      ${a.lancamentos?.length ? `<h3>Lançamentos de ${esc(a.ano)}</h3>${tabela(["Emissão ou mês", "Fornecedor", "Documento", "Empenho", "Descrição", "Valor", "Fonte"],
        a.lancamentos.map((l) => [esc(dataBr(l.emissao) || rotuloMes(l.mes)), esc(l.fornecedor || ""), esc(l.documento || ""), marcarTermos(esc(l.empenho || "")), esc(l.descricao || l.categoria || ""), reaisCentavos(l.valor), linkFonte(l.fonte, "fonte") || semFonte()]))}` : ""}`).join(""), dep.verba.fonte, `Verba/cota (${casa})`, dep.verba.arquivos);
  }
  if (dep.remuneracao) {
    const r = dep.remuneracao;
    html.gastos += secaoEstadual("Remuneração", `Último mês publicado: <b>${esc(rotuloMes(r.mes))}${r.ano ? `/${esc(r.ano)}` : ""}</b>. Bruto <b>${reaisCentavos(r.bruto)}</b>, líquido <b>${reaisCentavos(r.liquido)}</b>.`, "", r.fonte, `Remuneração (${casa})`);
  }
  if (dep.gabinete?.total) {
    const g = dep.gabinete;
    html.gastos += secaoEstadual("Gabinete", `${esc(g.total)} ${g.total === 1 ? "servidor lotado" : "servidores lotados"} no gabinete${g.coletadoEm ? ` em ${esc(dataBr(g.coletadoEm))}` : ""}, por símbolo do cargo. Sem valores: o salário de cada servidor está no portal.`,
      tabela(["Símbolo", "Servidores"], g.simbolos.map((s) => [esc(s.simbolo || "sem símbolo"), s.quantidade]))
      + `<details><summary>Quem são</summary>${tabela(["Servidor", "Símbolo"], g.servidores.map((s) => [esc(s.nome), esc(s.simbolo || "")]))}</details>`, g.fonte, `Servidores comissionados (${casa})`);
  }
  if (dep.presenca?.periodos?.length) {
    html.atuacao += secaoEstadual("Presença", `Presença em sessões da ${casaLegislativa(uf).longa}.`, tabela(["Período", "Presente", "Ausente", "Licença", "Total de sessões"],
      dep.presenca.periodos.map((x) => [esc(x.periodo), x.presente ?? "", x.ausente ?? "", x.licenca ?? "", x.totalSessoes ?? ""])), dep.presenca.fonte, `Presença (${casa})`);
  }
  if (dep.diarias?.anos?.length) {
    html.gastos += secaoEstadual("Diárias", "Diárias pagas ao deputado, por ano.", tabela(["Ano", "Quantidade", "Total"],
      dep.diarias.anos.map((a) => [esc(a.ano), a.quantidade, reais(a.total)])), dep.diarias.fonte, `Diárias (${casa})`, dep.diarias.arquivos);
  }
  if (dep.emendas?.anos?.length) {
    html.emendas += secaoEstadual("Emendas", "Emendas ao orçamento indicadas pelo deputado, por ano.", tabela(["Ano", "Empenhado", "Pago"],
      dep.emendas.anos.map((a) => [esc(a.ano), reais(a.empenhado), reais(a.pago)])) + (dep.emendas.pagamentos?.length ? `<h3>Pagamentos das emendas</h3>${tabela(["Data", "Credor", "Objeto", "Valor", "Situação"],
      dep.emendas.pagamentos.map((x) => [esc(dataBr(x.data)), esc(x.credor || ""), esc(x.objeto || ""), reaisCentavos(x.valor), x.efetivado === false ? "não efetivado" : x.efetivado ? "efetivado" : ""]))}` : ""), dep.emendas.fonte, `Emendas (${casa})`);
  }
  if (dep.normas?.length) {
    html.atuacao += `<h2>Leis e normas de sua autoria</h2><p>Leis, decretos legislativos e resoluções que nasceram de projetos do deputado.</p>${tabela(["Norma", "Data", "Ementa", "Fonte"],
      dep.normas.map((n) => [esc(`${n.tipo} ${n.numero}/${n.ano}`), esc(dataBr(n.data)), esc(n.ementa || ""), linkFonte(n.fonte, "fonte") || semFonte()]))}`;
  }
  return html;
}

/* deputado estadual (Assembleias que usam o SAPL): mesmas abas do deputado federal. Devolve false se os dados ainda não existem. */
/** @param {HTMLElement} alvo
 * @param {FichaEstadual} p
 * @param {string} nome
 * @param {any[][]} ficha itens de ficha ([rótulo, valor, html?]); recebe mais linhas aqui
 * @param {string} situacao HTML
 * @returns {Promise<boolean>} */
export async function montarEstadual(alvo, p, nome, ficha, situacao) {
  const { uf, id } = p.estadual;
  const casa = casaLegislativa(uf);
  /** @type {DeputadoEstadual} */
  let dep;
  /** @type {VotacaoEstadual[]} */
  let lista;
  try { [dep, lista] = await Promise.all([carregarItem(`estadual/${uf}`, id), carregar(`dados/votacoes_estadual_${encodeURIComponent(uf)}.json`)]); } catch { return false; }
  const meus = new Map(dep.votos.map((v) => [v.id, v.voto]));
  const linhaDoTempo = lista.filter((v) => meus.has(v.id)).map((v) => ({ ...v, voto: meus.get(v.id) }));
  const api = dep.host ? `https://${dep.host}/api` : null;
  const bens = p.bens || [];
  const resumos = resumosPorSecao(dep, uf);
  if (!p.email && dep.email) ficha.push(["E-mail", `<a href="mailto:${esc(dep.email)}">${esc(dep.email)}</a>`, true]);
  if (dep.titular === false) ficha.push(["Exercício", "Suplente em exercício"]);
  montarParlamentar(alvo, {
    nome, fichas: [`est:${uf}:${id}`], foto: { nome, foto: p.foto || dep.foto }, painelEleicao: painelEleicaoDe(p, nome),
    subtitulo: `<span class="selo">${esc(p.partido || "")}/${esc(p.uf)}</span> ${esc(p.cargo)}`,
    painelPerfil: perfilPadrao({
      ficha: { html: `<p class="situacao">${situacao}</p>
      <h2>Ficha</h2>
      <dl class="ficha">${ficha.map(itemFicha).join("")}
        <dt>Onde atua</dt><dd>${esc(UFS[p.uf] || p.uf)}</dd>
      </dl>` },
      trajetoria: { motivo: "A Assembleia não publica profissão, ocupações nem mandatos anteriores no cadastro do deputado." },
      gastos: { html: resumos.gastos, motivo: `Ainda não coletamos verba, remuneração, gabinete ou diárias deste deputado na ${casa.curta}.` },
      emendas: { html: resumos.emendas, motivo: `Não achamos emendas deste deputado nos dados que coletamos da ${casa.curta}.` },
      atuacao: { html: resumos.atuacao, motivo: `Ainda não coletamos presença, comissões ou leis de autoria deste deputado na ${casa.curta}.` },
    }),
    painelPatrimonio: painelPatrimonio(bens.length ? p : null, "Não achamos a candidatura que elegeu este deputado com os bens declarados ao TSE."),
    montarPatrimonio: (/** @type {HTMLElement} */ a) => montarPatrimonio(a, p),
    rotuloPerfil: "Perfil",
    linhaDoTempo, proposicoes: dep.proposicoes, tipoProjeto: () => true,
    textoLegislatura: "como autor ou coautor nesta legislatura",
    papel: (x) => x.coautores && x.coautores.length ? `<b>autor ou coautor</b>, junto com ${esc(x.coautores.join(", "))}${x.totalAutores > x.coautores.length + 1 ? ` (${x.totalAutores} autores no total, contando quem não é deputado)` : ""}.` : `<b>autor ou coautor</b>. A ${casa.curta} não lista outros deputados nesta proposta.`,
    aviso: `Só entram projetos (de lei, resolução, decreto legislativo, emendas à Constituição e afins). A situação vem do sistema da ${casa.curta}.`,
    rotuloSem: "tramitação encerrada, sem resultado informado",
    semOutros: `Requerimentos, indicações e outros documentos da ${casa.curta} não estão no site. Veja no sistema de tramitação da ${casa.curta}.`,
    fonteTramitacao: `Tramitação (${casa.curta})`,
    linkTramitacao: (x) => x.fonte || (dep.host ? `https://${dep.host}/materia/${encodeURIComponent(x.id)}` : null),
    linkApi: (x) => (x.fonte || !api ? null : `${api}/materia/materialegislativa/${encodeURIComponent(x.id)}/`),
    hrefVotacao: null,
    fontesVotacao: (v) => [v.fonte ? [`Dados da votação (${casa.curta})`, v.fonte] : api ? [`Dados da votação (API da ${casa.curta})`, `${api}/sessao/registrovotacao/${encodeURIComponent(v.id)}/`] : null, ...(v.documentos || [])],
  });
  return true;
}
