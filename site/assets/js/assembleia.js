// @ts-check
/* Assembleia de cada UF como órgão: contratos, atas de registro de preço, maiores fornecedores, regras da verba, pautas, atas e normas
   (dados/assembleias.json e dados/{orgao,pautas,leis}/<UF>.json; scripts/gerar_estaduais.py). Despesa do órgão, não de deputado. */
import { $, esc, data, carregar, reaisCentavos, numeroBr, semAcento, param, urlSegura } from "./util.js";
import { erro, listaPaginada } from "./comum.js";
import { fontes, UFS } from "./apis.js";
import { marcarTermos } from "./glossario.js";

/** @typedef {{ nome?: string, url: string, arquivo?: string }} Arquivo */
/** Contrato ou ata em dados/orgao/<UF>.json.
 * @typedef {{ tipo?: string, tipoContrato?: string, numero?: string, inicio?: string, fim?: string, ano?: number, valor?: number | null,
 *   fornecedor?: string, cnpj?: string, objeto?: string, modalidade?: string, especie?: string, licitacao?: string, situacao?: string,
 *   processo?: string, fonte?: string, arquivos?: Arquivo[] }} ItemOrgao */
/** Licitação ou contratação direta em dados/orgao/<UF>.json.
 * @typedef {{ tipo?: string, procedimento?: string, processo?: string, vencedor?: string, cnpj?: string, modalidade?: string, situacao?: string,
 *   referenciaDiario?: string, arquivo?: string, data?: string, ano?: number, objeto?: string, fonte?: string, valorEstimado?: number | null,
 *   valorHomologado?: number | null, parRepetido?: boolean }} Licitacao */
/** @typedef {{ nome: string, cnpj?: string, idFornecedor?: string, contratos: number, valorContratado: number, atas: number,
 *   valorRegistrado: number }} FornecedorOrgao */
/** @typedef {{ fonte?: string, documentos?: { titulo?: string, url?: string, vigente?: boolean }[] }} Regras */
/** dados/orgao/<UF>.json
 * @typedef {{ itens: ItemOrgao[], fornecedores: FornecedorOrgao[], licitacoes?: Licitacao[], fonteLicitacoes?: string, fonte?: string,
 *   complementoPncp?: boolean, regrasRessarcimento?: Regras }} Orgao */
/** @typedef {{ tipo?: string, numero?: string | number, ano?: number, autor?: string, ementa?: string, fonte?: string }} ProjetoPauta */
/** @typedef {{ data?: string, hora?: string, prazoEmendas?: string, especie?: string, ambito?: string, comissao?: string, situacao?: string,
 *   titulo?: string, fonte?: string, arquivos?: Arquivo[], projetos?: ProjetoPauta[] }} Pauta */
/** dados/pautas/<UF>.json
 * @typedef {{ itens?: Pauta[], fonte?: string }} Pautas */
/** @typedef {{ tipo?: string, numero?: string | number, ano?: number, ementa?: string, link?: string, fonte?: string }} NormaUf */
/** dados/leis/<UF>.json
 * @typedef {{ normas?: NormaUf[] }} Leis */
/** Linha de dados/assembleias.json.
 * @typedef {{ uf: string, contratos?: number, atas?: number, licitacoes?: number, regras?: number, pautas?: number, normas?: number }} ResumoUf */

/** @type {Record<string, string>} */
const TIPOS = { contrato: "Contrato", ata_registro: "Ata de registro de preços", ata_adesao: "Adesão a ata de registro de preços" };

const DO = new Set(["AC", "AP", "AM", "CE", "DF", "ES", "MA", "PA", "PR", "PI", "RJ", "RN", "RS", "TO"]);
const DA = new Set(["BA", "PB"]);
/* "do Paraná", "da Bahia", "de São Paulo". */
/** @type {(uf: string) => string} */
export const deUf = (uf) => `${DO.has(uf) ? "do" : DA.has(uf) ? "da" : "de"} ${UFS[uf] || uf}`;
/* O Distrito Federal tem Câmara Legislativa, não Assembleia. */
/** @type {(uf: string) => { curta: string, longa: string }} */
export const casaLegislativa = (uf) => (uf === "DF" ? { curta: "Câmara", longa: "Câmara Legislativa" } : { curta: "Assembleia", longa: "Assembleia Legislativa" });

/** @type {(rotulo: string, url: string | undefined) => string} */
const link = (rotulo, url) => (urlSegura(url) ? `<a href="${esc(url)}" rel="noopener">${esc(rotulo)}</a>` : esc(rotulo));
/** @type {(n: number, um: string, varios: string) => string} */
const plural = (n, um, varios) => `${numeroBr(n)} ${n === 1 ? um : varios}`;

/* "Ata de registro de preços 12/2026" ou o título do PDF quando a fonte não separa número. */
/** @param {ItemOrgao} i
 * @returns {string} */
export function tituloItem(i) {
  const tipo = i.tipoContrato === "Empenho" ? "Empenho" : TIPOS[i.tipo] || "Contrato";
  return i.numero ? `${tipo} ${i.numero}` : tipo;
}

/** @param {ItemOrgao} i
 * @returns {string} */
export function vigencia(i) {
  if (i.inicio && i.fim) return `${data(i.inicio)} a ${data(i.fim)}`;
  if (i.inicio) return `desde ${data(i.inicio)}`;
  if (i.fim) return `até ${data(i.fim)}`;
  return i.ano ? `ano ${i.ano}` : "";
}

/* Valor de ata é o teto do registro de preços, não gasto; sem valor na fonte (PDF) não se inventa número. */
/** @param {ItemOrgao} i
 * @returns {string} */
export function textoValor(i) {
  if (typeof i.valor !== "number") return i.fornecedor ? "valor não publicado" : "fornecedor e valor só no PDF";
  return i.tipo === "ata_registro" ? `até ${reaisCentavos(i.valor)} (teto registrado)` : reaisCentavos(i.valor);
}

/* Documento sem link próprio (RR: a fonte é a página com a lista de arquivos): diz onde achá-lo dentro dela. */
/** @param {ItemOrgao} i */
function textoOndeAchar(i) {
  const docs = (i.arquivos || []).filter((a) => a.url === i.fonte);
  if (!docs.length) return "";
  const nome = (/** @type {Arquivo} */ a) => esc(a.nome || "Documento");
  const onde = docs.every((a) => a.arquivo)
    ? docs.map((a) => `${nome(a)}: ${esc(a.arquivo.split("/").join(" › "))}`).join("<br>")
    : `na pasta do processo${i.processo ? ` ${esc(i.processo)}` : ""}: ${docs.map(nome).join(", ")}`;
  return `<br><span class="quando">Onde achar na página da fonte: ${onde}</span>`;
}

/** @param {ItemOrgao} i */
function itemOrgao(i) {
  const arquivos = (i.arquivos || []).filter((a) => a.url !== i.fonte && urlSegura(a.url)).slice(0, 4).map((a) => /** @type {[string, string]} */ ([a.nome || "Documento", a.url]));
  const quem = i.fornecedor ? `${esc(i.fornecedor)}${i.cnpj ? ` <span class="quando">CNPJ ${esc(i.cnpj)}</span>` : ""}` : "";
  const extra = [i.modalidade || i.especie || i.licitacao, i.situacao].filter(Boolean).map(esc).join(" · ");
  return `<li>
    <span class="quando">${esc(vigencia(i))}</span>
    <span class="texto"><b>${esc(tituloItem(i))}</b>${i.objeto ? `: ${esc(i.objeto)}` : ""}
      ${quem ? `<br>${quem}` : ""}<br><span class="quando">${esc(textoValor(i))}${extra ? ` · ${extra}` : ""}</span>${textoOndeAchar(i)}</span>
    ${fontes([["Página na fonte", i.fonte], ...arquivos])}</li>`;
}

/** @param {Regras | undefined} r */
function blocoRegras(r) {
  const docs = (r && r.documentos) || [];
  if (!docs.length) return "";
  const itens = docs.map((d) => `<li>${link(d.titulo || "Texto da regra", d.url)}${d.vigente === false ? ` <span class="quando">(revogado ou substituído)</span>` : ""}</li>`).join("");
  return `<section><h2>Regras da verba dos deputados</h2>
    <p class="nota-lista">Os atos e resoluções que a Assembleia publica sobre o ressarcimento (ou cota) da atividade parlamentar, como links para o texto.</p>
    <ul class="lista-simples">${itens}</ul>${fontes([["Página das regras", r.fonte]])}</section>`;
}

/** @param {FornecedorOrgao[]} lista */
function blocoFornecedores(lista) {
  if (!lista.length) return "";
  const linhas = lista.slice(0, 20).map((f) => {
    const nucleo = f.idFornecedor ? `<br><a class="ver-legivel" href="fornecedores.html?busca=${esc(f.idFornecedor.slice(4))}">também nas cotas e verbas</a>` : "";
    return `<tr><td>${esc(f.nome)}${f.cnpj ? `<br><span class="quando">CNPJ ${esc(f.cnpj)}</span>` : ""}${nucleo}</td>
      <td>${numeroBr(f.contratos)}</td><td>${reaisCentavos(f.valorContratado)}</td><td>${numeroBr(f.atas)}</td><td>${reaisCentavos(f.valorRegistrado)}</td></tr>`;
  }).join("");
  return `<section><h2>Maiores fornecedores</h2>
    <p class="nota-lista">${marcarTermos("Soma dos contratos coletados, agrupados pelo CNPJ (ou pelo nome, quando a fonte não traz CNPJ). O valor das atas de registro de preços é o teto que a Assembleia pode comprar, não o que gastou, e por isso fica separado. Contrato que só existe em PDF fica fora desta soma.")}</p>
    <div class="rolagem"><table class="tabela"><thead><tr><th>Fornecedor</th><th>Contratos</th><th>Valor contratado</th><th>Atas</th><th>Valor registrado</th></tr></thead>
    <tbody>${linhas}</tbody></table></div>
    ${lista.length > 20 ? `<p class="nota-lista">Mostrando os 20 maiores de ${numeroBr(lista.length)} fornecedores.</p>` : ""}</section>`;
}

/** @param {ItemOrgao[]} itens
 * @param {string} busca
 * @param {string} tipo */
function filtrarItens(itens, busca, tipo) {
  const b = semAcento(busca.trim());
  const digitos = b.replace(/\D/g, "");
  return itens.filter((i) => (!tipo || (tipo === "contrato" ? i.tipo === "contrato" : i.tipo !== "contrato")) &&
    (!b || semAcento(`${i.objeto || ""} ${i.fornecedor || ""} ${i.numero || ""}`).includes(b) || (digitos.length >= 4 && (i.cnpj || "").includes(digitos))));
}

const NOTA_PNCP = "Fornecedor, CNPJ e valor vêm do PNCP (Portal Nacional de Contratações Públicas), com link em cada contrato. Quando não dá para ter certeza de que o registro do PNCP é o mesmo do portal da Assembleia, os dois aparecem separados: o mesmo contrato pode estar na lista duas vezes, uma com valor e outra só com o PDF.";

/** @param {HTMLElement} alvo
 * @param {Orgao} o */
function montarContratos(alvo, o) {
  if (!o.itens.length) return;
  const sec = document.createElement("section");
  const temAtas = o.itens.some((i) => i.tipo !== "contrato");
  sec.innerHTML = `<h2>Contratos e atas</h2>
    <div class="filtros"><label class="campo">Objeto, fornecedor, número ou CNPJ<input id="busca-orgao" type="search" autocomplete="off"></label>
      ${temAtas ? `<label class="campo">Tipo<select id="tipo-orgao"><option value="">Todos</option><option value="contrato">Contratos</option><option value="ata">Atas e adesões</option></select></label>` : ""}</div>
    ${o.complementoPncp ? `<p class="nota-lista">${NOTA_PNCP}</p>` : ""}
    <p class="contagem" id="contagem-orgao" aria-live="polite"></p><div id="lista-orgao"></div>`;
  alvo.append(sec);
  const busca = /** @type {HTMLInputElement} */ ($("#busca-orgao", sec)), tipo = /** @type {HTMLSelectElement | null} */ ($("#tipo-orgao", sec));
  const desenhar = () => {
    const f = filtrarItens(o.itens, busca.value, tipo ? tipo.value : "");
    $("#contagem-orgao", sec).textContent = `${numeroBr(f.length)} de ${plural(o.itens.length, "documento", "documentos")}, do mais novo ao mais antigo`;
    listaPaginada($("#lista-orgao", sec), f, itemOrgao, 20, "Nenhum contrato ou ata com essa busca.");
  };
  busca.addEventListener("input", desenhar);
  if (tipo) tipo.addEventListener("change", desenhar);
  desenhar();
}

/** @type {Record<string, string>} */
const TIPOS_LICITACAO = { licitacao: "Licitação", contratacao_direta: "Contratação direta" };

/* Estimativa e valor homologado não são gasto; sem valor na fonte não se inventa número. */
/** @param {Licitacao} i
 * @returns {string} */
export function valoresLicitacao(i) {
  const partes = /** @type {[string, number | null | undefined][]} */ ([["estimado", i.valorEstimado], ["homologado", i.valorHomologado]])
    .filter(([, v]) => typeof v === "number" && v > 0).map(([rotulo, v]) => `valor ${rotulo} ${reaisCentavos(v)}`);
  if (partes.length) return partes.join(" · ");
  return i.parRepetido ? "data e valor omitidos: a fonte repete os mesmos em dezenas de processos" : "valor não publicado";
}

/** @param {Licitacao} i */
function itemLicitacao(i) {
  const numero = i.procedimento || i.processo;
  const quem = i.vencedor ? `<br>Empresa na fonte: ${esc(i.vencedor)}${i.cnpj ? ` <span class="quando">CNPJ ${esc(i.cnpj)}</span>` : ""}` : "";
  const extra = [i.modalidade, i.processo && i.processo !== numero ? `processo ${i.processo}` : "", i.situacao,
    i.referenciaDiario ? `no lugar do vencedor, a fonte cita ${i.referenciaDiario}` : ""].filter(Boolean).map(esc).join(" · ");
  const onde = i.arquivo ? `<br><span class="quando">Onde achar na página da fonte: ${esc(i.arquivo.split("/").join(" › "))}</span>` : "";
  return `<li>
    <span class="quando">${esc(i.data ? data(i.data) : `ano ${i.ano}`)}</span>
    <span class="texto"><b>${esc(TIPOS_LICITACAO[i.tipo] || "Licitação")}${numero ? ` ${esc(numero)}` : ""}</b>: ${esc(i.objeto)}
      ${quem}<br><span class="quando">${esc(valoresLicitacao(i))}${extra ? ` · ${extra}` : ""}</span>${onde}</span>
    ${fontes([["Página na fonte", i.fonte]])}</li>`;
}

/** @param {HTMLElement} alvo
 * @param {Orgao} o
 * @param {string} uf */
function montarLicitacoes(alvo, o, uf) {
  const itens = o.licitacoes || [];
  if (!itens.length) return;
  const sec = document.createElement("section");
  const varios = new Set(itens.map((i) => i.tipo)).size > 1;
  sec.innerHTML = `<h2>Licitações e contratações diretas</h2>
    <p class="nota-lista">Processos de compra, e não contratos assinados nem pagamentos: por isso ficam fora dos maiores fornecedores. Contratação direta é a feita sem disputa (dispensa ou inexigibilidade).</p>
    ${fontes([[`Licitações no portal da ${casaLegislativa(uf).curta}`, o.fonteLicitacoes]])}
    <div class="filtros"><label class="campo">Objeto, empresa, número ou CNPJ<input id="busca-licitacoes" type="search" autocomplete="off"></label>
      ${varios ? `<label class="campo">Tipo<select id="tipo-licitacoes"><option value="">Todos</option><option value="licitacao">Licitações</option><option value="contratacao_direta">Contratações diretas</option></select></label>` : ""}</div>
    <p class="contagem" id="contagem-licitacoes" aria-live="polite"></p><div id="lista-licitacoes"></div>`;
  alvo.append(sec);
  const busca = /** @type {HTMLInputElement} */ ($("#busca-licitacoes", sec)), tipo = /** @type {HTMLSelectElement | null} */ ($("#tipo-licitacoes", sec));
  const desenhar = () => {
    const b = semAcento(busca.value.trim());
    const digitos = b.replace(/\D/g, "");
    const f = itens.filter((i) => (!tipo || !tipo.value || i.tipo === tipo.value) &&
      (!b || semAcento(`${i.objeto} ${i.vencedor || ""} ${i.procedimento || ""} ${i.processo || ""}`).includes(b) || (digitos.length >= 4 && (i.cnpj || "").includes(digitos))));
    $("#contagem-licitacoes", sec).textContent = `${numeroBr(f.length)} de ${plural(itens.length, "processo", "processos")}, do mais novo ao mais antigo`;
    listaPaginada($("#lista-licitacoes", sec), f, itemLicitacao, 20, "Nenhum processo com essa busca.");
  };
  busca.addEventListener("input", desenhar);
  if (tipo) tipo.addEventListener("change", desenhar);
  desenhar();
}

/** @type {Record<string, string>} */
const AMBITOS = { plenario: "Plenário", comissao: "Comissão" };

/** @param {Pauta} i */
function quandoPauta(i) {
  if (i.data) return `${data(i.data)}${i.hora ? ` ${i.hora}` : ""}`;
  return i.prazoEmendas ? `emendas até ${data(i.prazoEmendas)}` : "sem data na fonte";
}

/* Nome repetido no mesmo item (PR: o mesmo documento em PDF e DOC) ganha a extensão. */
/** @param {Pauta} i
 * @returns {[string, string][]} */
function linksPauta(i) {
  const arquivos = (i.arquivos || []).filter((a) => a.url !== i.fonte).slice(0, 4);
  return arquivos.map((a) => {
    const repetido = arquivos.filter((b) => b.nome === a.nome).length > 1;
    const extensao = /\.(\w{3,4})$/.exec(a.url);
    return /** @type {[string, string]} */ ([`${a.nome || "Documento"}${repetido && extensao ? ` (${extensao[1].toUpperCase()})` : ""}`, a.url]);
  });
}

/** @param {ProjetoPauta} p */
function projetoPauta(p) {
  const nome = [p.tipo, p.numero ? `${p.numero}${p.ano ? `/${p.ano}` : ""}` : ""].filter(Boolean).join(" ");
  return `<li>${link(nome || "Projeto", p.fonte)}${p.autor ? ` (${esc(p.autor)})` : ""}${p.ementa ? `: ${esc(p.ementa)}` : ""}</li>`;
}

/** @param {Pauta} i */
function itemPauta(i) {
  const especie = i.especie === "ata" ? "Ata" : "Pauta";
  const detalhe = [`${especie} · ${AMBITOS[i.ambito] || i.ambito}`, i.comissao, i.situacao].filter(Boolean).map(esc).join(" · ");
  const projetos = i.projetos || [];
  return `<li>
    <span class="quando">${esc(quandoPauta(i))}</span>
    <span class="texto"><b>${esc(i.titulo || especie)}</b><br><span class="quando">${detalhe}</span>
      ${projetos.length ? `<details class="detalhes"><summary>${plural(projetos.length, "projeto", "projetos")}</summary><ul>${projetos.map(projetoPauta).join("")}</ul></details>` : ""}</span>
    ${fontes([["Página na fonte", i.fonte], ...linksPauta(i)])}</li>`;
}

/** @param {Pauta[]} itens
 * @param {string} busca
 * @param {string} especie
 * @param {string} ambito */
function filtrarPautas(itens, busca, especie, ambito) {
  const b = semAcento(busca.trim());
  return itens.filter((i) => (!especie || i.especie === especie) && (!ambito || i.ambito === ambito) &&
    (!b || semAcento([i.titulo, i.comissao, ...(i.arquivos || []).map((a) => a.nome),
      ...(i.projetos || []).map((p) => `${p.tipo || ""} ${p.numero || ""}/${p.ano || ""} ${p.autor || ""} ${p.ementa || ""}`)].filter(Boolean).join(" ")).includes(b)));
}

/** @param {HTMLElement} alvo
 * @param {Pautas | null} p
 * @param {string} uf */
function montarPautas(alvo, p, uf) {
  if (!p || !p.itens || !p.itens.length) return;
  const sec = document.createElement("section");
  const varios = (/** @type {"especie" | "ambito"} */ campo) => new Set(p.itens.map((i) => i[campo])).size > 1;
  sec.innerHTML = `<h2>Pautas e atas</h2>
    <p class="nota-lista">A pauta é o que estava previsto para a reunião e a ata, o registro do que aconteceu. O conteúdo fica na fonte e cada Assembleia publica uma parte diferente.</p>
    ${fontes([[`Pautas e atas no portal da ${casaLegislativa(uf).curta}`, p.fonte]])}
    <div class="filtros"><label class="campo">Título, comissão ou assunto<input id="busca-pautas" type="search" autocomplete="off"></label>
      ${varios("especie") ? `<label class="campo">Documento<select id="especie-pautas"><option value="">Todos</option><option value="pauta">Pautas</option><option value="ata">Atas</option></select></label>` : ""}
      ${varios("ambito") ? `<label class="campo">Reunião<select id="ambito-pautas"><option value="">Todas</option><option value="plenario">Plenário</option><option value="comissao">Comissões</option></select></label>` : ""}</div>
    <p class="contagem" id="contagem-pautas" aria-live="polite"></p><div id="lista-pautas"></div>`;
  alvo.append(sec);
  const busca = /** @type {HTMLInputElement} */ ($("#busca-pautas", sec)), especie = /** @type {HTMLSelectElement | null} */ ($("#especie-pautas", sec)), ambito = /** @type {HTMLSelectElement | null} */ ($("#ambito-pautas", sec));
  const desenhar = () => {
    const f = filtrarPautas(p.itens, busca.value, especie ? especie.value : "", ambito ? ambito.value : "");
    $("#contagem-pautas", sec).textContent = `${numeroBr(f.length)} de ${plural(p.itens.length, "pauta ou ata", "pautas e atas")}, da mais nova à mais antiga`;
    listaPaginada($("#lista-pautas", sec), f, itemPauta, 20, "Nenhuma pauta ou ata com essa busca.");
  };
  busca.addEventListener("input", desenhar);
  for (const s of [especie, ambito]) if (s) s.addEventListener("change", desenhar);
  desenhar();
}

/** @param {NormaUf} n */
function itemNorma(n) {
  return `<li><span class="quando">${esc(n.ano || "")}</span>
    <span class="texto"><b>${esc(n.tipo || "Norma")} ${esc(n.numero || "")}${n.ano ? `/${esc(n.ano)}` : ""}</b>${n.ementa ? `: ${esc(n.ementa)}` : ""}</span>
    ${fontes([["Texto da norma", n.link], ["Banco de leis", n.fonte]])}</li>`;
}

/** @param {HTMLElement} alvo
 * @param {Leis | null} leis */
function montarNormas(alvo, leis) {
  if (!leis || !leis.normas || !leis.normas.length) return;
  const sec = document.createElement("section");
  sec.innerHTML = `<h2>Leis e normas</h2>
    <p class="nota-lista">Catálogo de normas que a Assembleia publica sem a autoria; por isso não aparecem na ficha de cada deputado.</p>
    <div class="filtros"><label class="campo">Número ou assunto<input id="busca-normas" type="search" autocomplete="off"></label></div>
    <p class="contagem" id="contagem-normas" aria-live="polite"></p><div id="lista-normas"></div>`;
  alvo.append(sec);
  const busca = /** @type {HTMLInputElement} */ ($("#busca-normas", sec));
  const desenhar = () => {
    const b = semAcento(busca.value.trim());
    const f = leis.normas.filter((n) => !b || semAcento(`${n.tipo} ${n.numero}/${n.ano} ${n.ementa || ""}`).includes(b));
    $("#contagem-normas", sec).textContent = `${numeroBr(f.length)} de ${plural(leis.normas.length, "norma", "normas")}`;
    listaPaginada($("#lista-normas", sec), f, itemNorma, 20, "Nenhuma norma com essa busca.");
  };
  busca.addEventListener("input", desenhar);
  desenhar();
}

/** @param {ResumoUf} a */
function resumoUf(a) {
  const partes = [];
  if (a.contratos) partes.push(plural(a.contratos, "contrato", "contratos"));
  if (a.atas) partes.push(plural(a.atas, "ata", "atas"));
  if (a.licitacoes) partes.push(plural(a.licitacoes, "licitação ou contratação direta", "licitações e contratações diretas"));
  if (a.regras) partes.push(plural(a.regras, "regra da verba", "regras da verba"));
  if (a.pautas) partes.push(plural(a.pautas, "pauta ou ata", "pautas e atas"));
  if (a.normas) partes.push(plural(a.normas, "norma", "normas"));
  return partes.join(" · ");
}

/** @param {HTMLElement} alvo
 * @param {ResumoUf[]} indice */
function paginaIndice(alvo, indice) {
  const itens = indice.map((a) => `<li><span class="texto"><a href="assembleia.html?uf=${esc(a.uf)}"><b>${esc(UFS[a.uf] || a.uf)}</b></a>
    <br><span class="quando">${esc(resumoUf(a))}</span></span></li>`).join("");
  alvo.innerHTML = `
    <section class="abertura"><h1>Assembleias Legislativas</h1>
      <p>O que cada Assembleia gasta como órgão: contratos, atas de registro de preços e os maiores fornecedores, com as regras da verba dos deputados e,
        quando a Assembleia publica, as pautas e atas de sessões e comissões e o catálogo de leis. Os gastos de cada deputado estadual ficam na ficha dele.</p></section>
    ${indice.length ? `<ul class="itens">${itens}</ul>` : `<p class="vazio">Nenhuma Assembleia com esses dados ainda.</p>`}
    <p class="nota-lista">Só aparecem as Assembleias que publicam esses dados num formato que a coleta lê.</p>`;
}

export async function paginaAssembleia() {
  const alvo = $("#conteudo");
  const uf = (param("uf") || "").toUpperCase();
  /** @type {ResumoUf[]} */
  let indice;
  try { indice = await carregar("dados/assembleias.json"); } catch (e) { return erro(alvo, e); }
  const resumo = indice.find((a) => a.uf === uf);
  if (!resumo) return paginaIndice(alvo, indice);
  const casa = casaLegislativa(uf);
  document.title = `${casa.curta} ${deUf(uf)} | Minha Bancada`;
  /** @type {Orgao} */
  let o = { itens: [], fornecedores: [] };
  /** @type {Pautas | null} */
  let pautas = null;
  /** @type {Leis | null} */
  let leis = null;
  try {
    if (resumo.contratos || resumo.atas || resumo.regras || resumo.licitacoes) o = await carregar(`dados/orgao/${uf}.json`);
    if (resumo.pautas) pautas = await carregar(`dados/pautas/${uf}.json`);
    if (resumo.normas) leis = await carregar(`dados/leis/${uf}.json`);
  } catch (e) { return erro(alvo, e); }
  const contagem = [o.itens.length ? plural(o.itens.length, "contrato ou ata", "contratos e atas") : "",
    o.fornecedores.length ? plural(o.fornecedores.length, "fornecedor", "fornecedores") : ""].filter(Boolean).join(" · ");
  alvo.innerHTML = `
    <section class="abertura"><h1>${casa.longa} ${esc(deUf(uf))}</h1>
      <p>${uf === "DF" ? "A Câmara Legislativa" : "A Assembleia"} como órgão (não um deputado): contratos, atas de registro de preços e quem mais vende a ela, além de pautas, atas e normas quando publicadas.
        <a href="assembleia.html">Outras Assembleias</a></p></section>
    ${contagem ? `<p class="contagem">${contagem}</p>` : ""}
    ${o.itens.length ? `<p class="nota-lista">Cada linha tem o link da página ou do PDF na fonte. Quando a ${casa.curta} publica só o PDF, o fornecedor e o valor ficam dentro dele e não são lidos.</p>${fontes([[`Contratos no portal da ${casa.curta}`, o.fonte]])}` : ""}
    ${blocoFornecedores(o.fornecedores)}${blocoRegras(o.regrasRessarcimento)}`;
  montarContratos(alvo, o);
  montarLicitacoes(alvo, o, uf);
  montarPautas(alvo, pautas, uf);
  montarNormas(alvo, leis);
}
