// @ts-check
/* Ministros de Estado e ministérios (dados/ministerios.json,dados/ministerio/<pasta>.json, dados/ministro/<pessoa>.json; scripts/gerar_ministros.py). */
import { $, esc, data, param, carregar, numeroBr, pct, urlSegura, reais, reaisCentavos } from "./util.js";
import { termo } from "./glossario.js";
import { erro, listaPaginada, abas, ligarAbas, foto, itemFicha } from "./comum.js";
import { fontes, CAMARA_API, SENADO_API, linkTramitacao, linkParlamentar } from "./apis.js";
import { linkCF, semFonte } from "./ficha.js";
import { perfilPadrao, painelPatrimonio, semDado } from "./layout-politico.js";
import { abaEventos, painelEventos, montarEventos } from "./eventos.js";

const PLANALTO = "https://www.gov.br/planalto/pt-br/conheca-a-presidencia/ministros-e-ministras";
const NATUREZAS = { informacao: "Requerimento de informação", convocacao: "Convocação", convite: "Convite" };
const idValido = (s) => typeof s === "string" && /^[\w-]+$/.test(s);
const hojeIso = () => new Date().toISOString().slice(0, 10);

/* Situação de um pedido de informação da Câmara a partir de remessa, prazo e resposta; null para o que não tem esse ciclo. */
export function situacaoPedido(r, hoje = hojeIso()) {
  if (r.natureza !== "informacao" || r.fonte !== "camara") return null;
  if (r.resposta) {
    if (!r.prazoFim) return ["Respondido", "aprovada", "respondido"];
    return r.resposta <= r.prazoFim ? ["Respondido no prazo", "aprovada", "no-prazo"] : ["Respondido fora do prazo", "rejeitada", "fora-do-prazo"];
  }
  if (r.prazoFim) return hoje > r.prazoFim ? ["Prazo vencido sem resposta", "rejeitada", "vencido"] : [`Aguardando resposta, prazo até ${data(r.prazoFim)}`, "tramitando", "aguardando"];
  if (r.remessa) return ["Enviado ao ministério, prazo ainda não registrado", "tramitando", "aguardando"];
  return ["Ainda não enviado ao ministério", "sem", "sem-envio"];
}

/* Bloco "O que faz" de uma pasta (descrição escrita pelo projeto a partir da Lei 14.600/2023); vazio quando a pasta não tem descrição. */
export function blocoDescricao(d) {
  if (!d || !d.resumo) return "";
  const areas = (d.areas || []).map((a) => `<li>${esc(a)}</li>`).join("");
  const vinc = (d.vinculados || []).filter((v) => v && v.nome).map((v) => `<li>${urlSegura(v.url) ? `<a href="${esc(v.url)}" rel="noopener">${esc(v.nome)}</a>` : esc(v.nome)}</li>`).join("");
  const site = urlSegura(d.site) ? [["Site oficial do ministério", d.site]] : [];
  return `<h2>O que faz</h2>
    <p>${esc(d.resumo)}</p>
    ${areas ? `<p class="quando">Principais áreas de atuação:</p><ul class="lista-simples">${areas}</ul>` : ""}
    ${vinc ? `<p class="quando">Órgãos e entidades vinculados (como lista a página do ministério):</p><ul class="lista-simples">${vinc}</ul>` : ""}
    <p class="nota-lista">Resumo escrito pelo projeto a partir da lei de organização dos ministérios${d.revisadoEm ? ` (revisado em ${esc(data(d.revisadoEm, true))})` : ""}; vale o texto da lei.</p>
    ${fontes([...(d.base || []).map((b) => [b.rotulo, b.url]), ...site])}`;
}

function autoresDe(r, ctx) {
  if (r.fonte === "camara") {
    return r.autores.map((id) => {
      const nome = ctx.deputados.get(id) || ctx.fora[id] || `deputado ${id}`;
      return ctx.deputados.has(id) ? `<a href="${linkParlamentar("camara", id)}">${esc(nome)}</a>`
        : `<a href="https://www.camara.leg.br/deputados/${encodeURIComponent(id)}" rel="noopener">${esc(nome)}</a>`;
    }).join(", ");
  }
  const sen = r.autores.map((id) => ctx.senadores.has(id) ? `<a href="${linkParlamentar("senado", id)}">${esc(ctx.senadores.get(id))}</a>` : null).filter(Boolean);
  return [...sen, r.autoria && !sen.length ? esc(r.autoria) : null].filter(Boolean).join(", ");
}

function renderPedido(r, ctx) {
  const sit = situacaoPedido(r);
  /** @type {import("./apis.js").LinkFonte} */
  const link = r.fonte === "camara" ? ["Ficha de tramitação (Câmara)", linkTramitacao(r.idFonte)] : r.documento ? ["Documento (Senado)", r.documento] : null;
  const datas = [r.data && `apresentado em ${data(r.data)}`, r.remessa && `enviado ao ministério em ${data(r.remessa)}`, r.prazoFim && `prazo até ${data(r.prazoFim)}`,
    r.resposta && `resposta em ${data(r.resposta)}`].filter(Boolean).join(" · ");
  const autores = autoresDe(r, ctx);
  const outras = (r.pastas || []).map((p) => ctx.nomes[p]).filter(Boolean);
  return `<li class="cartao-item">
    <span class="quando"><b>${esc(r.tipo)} ${esc(r.numero ?? "")}/${esc(r.ano ?? "")}</b> · ${esc(NATUREZAS[r.natureza] || r.natureza)}${datas ? ` · ${esc(datas)}` : ""}</span>
    ${sit ? `<span class="resultado r-${sit[1]}">${esc(sit[0])}</span>` : ""}
    <span class="texto">${esc(r.ementa || "Sem ementa")}</span>
    ${autores ? `<span class="texto quando">Autoria: ${autores}</span>` : ""}
    ${outras.length ? `<span class="texto quando">Cita também: ${esc(outras.join(", "))}</span>` : ""}
    ${r.fonte === "senado" ? `<span class="texto quando">${r.deliberacao ? `Deliberação: ${esc(r.deliberacao)}${r.dataDeliberacao ? `, em ${data(r.dataDeliberacao)}` : ""}. ` : r.tramitando === false ? "Fora de tramitação. " : "Em tramitação. "}${r.natureza === "informacao" ? semFonte("resposta do ministério ao Senado") : ""}</span>` : ""}
    ${r.situacao && r.fonte === "camara" ? `<span class="texto quando">Situação na Câmara: ${esc(r.situacao)}.</span>` : ""}
    <span class="texto">${fontes([link])}</span>
  </li>`;
}

/* Os `max` temas mais frequentes entre os pedidos, como [[tema, quantos pedidos]]; empate pela ordem alfabética. */
export function assuntosDosPedidos(lista, max = 12) {
  const n = new Map();
  for (const r of lista) for (const t of new Set(r.temas || [])) n.set(t, (n.get(t) || 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "pt-BR")).slice(0, max);
}

/* Bloco "Orçamento" de uma pasta: o que o órgão superior (o ministério e os vinculados) empenhou, liquidou e pagou por ano, e os órgãos do ano mais recente. */
export function blocoOrcamento(o) {
  const anos = Object.keys(o?.anos || {}).sort().reverse();
  if (!anos.length) return "";
  const url = urlSegura(o.fonte) ? o.fonte : "https://portaldatransparencia.gov.br/orgaos";
  const linhas = anos.map((a) => { const x = o.anos[a]; return `<tr><td>${esc(a)}</td><td>${reais(x.empenhado)}</td><td>${reais(x.liquidado)}</td><td>${reais(x.pago)}</td><td>${x.empenhado ? pct(x.pago, x.empenhado) : "—"}</td></tr>`; }).join("");
  const orgaos = o.anos[anos[0]].orgaos.slice(0, 8).map((g) => `<li>${esc(g.nome)}: ${reais(g.pago)} pagos</li>`).join("");
  return `<h2>Orçamento</h2>
    <p class="nota-lista">Valores do órgão superior do orçamento federal: o ministério e os órgãos vinculados. <b>Empenhado</b> é o valor reservado para uma despesa; <b>liquidado</b>, o que já foi entregue e conferido; <b>pago</b>, o que saiu do caixa. O ano em curso está incompleto.
      ${fontes([["Despesas por órgão (Portal da Transparência)", url]])}</p>
    ${o.nota ? `<p class="nota-lista">${esc(o.nota.texto)} ${urlSegura(o.nota.url) ? fontes([[o.nota.rotulo, o.nota.url]]) : ""}</p>` : ""}
    <div class="rolagem"><table class="tabela"><thead><tr><th>Ano</th><th>Empenhado</th><th>Liquidado</th><th>Pago</th><th>Pago / empenhado</th></tr></thead><tbody>${linhas}</tbody></table></div>
    <h3>Onde mais foi pago em ${esc(anos[0])}</h3><ul class="lista-simples">${orgaos}</ul>`;
}

const FONTE_VIAGENS = "https://portaldatransparencia.gov.br/download-de-dados/viagens";
const valorViagem = (v) => (v.diarias || 0) + (v.passagens || 0) + (v.outros || 0) - (v.devolucao || 0);

export function renderViagem(v) {
  const periodo = v.fim && v.fim !== v.inicio ? `${data(v.inicio)} a ${data(v.fim)}` : data(v.inicio);
  return `<li class="cartao-item">
    <span class="quando"><b>${esc(periodo)}</b> · ${reaisCentavos(valorViagem(v))}${v.urgente ? " · pedida como urgente" : ""}${v.situacao && v.situacao !== "Realizada" ? ` · ${esc(v.situacao)}` : ""}</span>
    <span class="texto">${esc(v.destinos || "Destino não informado")}</span>
    ${v.motivo ? `<span class="texto quando">${esc(v.motivo)}</span>` : ""}
    <span class="texto quando">Diárias ${reaisCentavos(v.diarias || 0)} · passagens ${reaisCentavos(v.passagens || 0)} · outros ${reaisCentavos(v.outros || 0)} · devolvido ${reaisCentavos(v.devolucao || 0)}</span>
    <span class="texto">${fontes([[`Arquivo de viagens de ${v.ano} (Portal da Transparência)`, `${FONTE_VIAGENS}/${encodeURIComponent(v.ano)}`]])}</span>
  </li>`;
}

/* Totais por ano das viagens a serviço de um cargo (gerar_ministros.resumo_viagens) e os links dos arquivos de origem. */
export function blocoViagens(c) {
  const v = c.viagens;
  if (!v?.anos?.length) return "";
  return `<h3>${esc(c.nomePasta || c.cargo)}</h3>
    ${v.nomeNaFonte ? `<p class="nota-lista">No Portal da Transparência o nome é ${esc(v.nomeNaFonte)}, diferente do usado pelo Planalto: a ligação foi anotada à mão pelo projeto.</p>` : ""}
    <div class="rolagem"><table class="tabela"><thead><tr><th>Ano</th><th>Viagens</th><th>Diárias</th><th>Passagens</th><th>Outros</th><th>Devolvido</th><th>Total</th></tr></thead><tbody>
      ${v.anos.map((a) => `<tr><td>${esc(a.ano)}</td><td>${numeroBr(a.n)}</td><td>${reaisCentavos(a.diarias)}</td><td>${reaisCentavos(a.passagens)}</td><td>${reaisCentavos(a.outros)}</td><td>${reaisCentavos(a.devolucao)}</td><td>${reaisCentavos(a.total)}</td></tr>`).join("")}
    </tbody></table></div>
    ${fontes(v.anos.map((a) => [`Viagens de ${a.ano}, arquivo ZIP (Portal da Transparência)`, `${FONTE_VIAGENS}/${encodeURIComponent(a.ano)}`]))}`;
}

const FONTE_AGENDA = "https://dadosabertos-download.cgu.gov.br/dados_e-agendas/dados_e-agendas.zip";

/* Um compromisso da agenda (dados/agenda/<pessoa>.json): quando, onde, como e o assunto; `nomes` traduz a pasta quando o ministro teve mais de uma. */
export function renderCompromisso(v, nomes = null) {
  const quando = [data(v.data), v.horaInicio && v.horaInicio !== "00:00" ? v.horaInicio : ""].filter(Boolean).join(" às ");
  return `<li class="cartao-item">
    <span class="quando"><b>${esc(quando)}</b>${v.tipo ? ` · ${esc(v.tipo)}` : ""}${v.forma ? ` · ${esc(v.forma)}` : ""}${nomes?.[v.pasta] ? ` · ${esc(nomes[v.pasta])}` : ""}</span>
    <span class="texto">${esc(v.assunto || "Assunto não informado")}</span>
    ${v.local ? `<span class="texto quando">Local: ${esc(v.local)}</span>` : ""}
  </li>`;
}

/* Painel da aba Agenda: o texto da ligação e a fonte; a lista entra quando o JSON da agenda chega (`montarAgenda`). */
export function painelAgenda(nome, n) {
  return `<section class="painel"><div class="painel-titulo"><h2>Agenda</h2></div>
    ${n ? `<p class="nota-lista">Compromissos que o e-Agendas (Controladoria-Geral da União) registra para ministro de Estado com o nome de ${esc(nome)}, no órgão da pasta e no período do cargo. A ligação é por nome completo, órgão e período (confiança média, salvo a anotada à mão). Só entram os últimos 12 meses; participantes e detalhes dos compromissos não são mostrados.</p>
      <div id="agenda"><p class="vazio">Carregando a agenda…</p></div>`
      : `<p class="vazio">Nenhum compromisso ligado a este ministro nos arquivos do e-Agendas. A agenda dos ministros que já deixaram o cargo não é ligada.</p>`}
    ${fontes([["Agenda dos ministros, ZIP mensal aberto (e-Agendas, CGU)", FONTE_AGENDA]])}</section>`;
}

async function montarAgenda(alvo, id, nomes) {
  let a;
  try { a = await carregar(`dados/agenda/${id}.json`); } catch { alvo.innerHTML = `<p class="vazio">Não foi possível carregar a agenda.</p>`; return; }
  const origem = a.arquivoEm ? `<p class="nota-lista">Arquivo da CGU de ${esc(data(a.arquivoEm, true))}, lido em ${esc(data(a.coletadoEm, true))}. O arquivo é mensal: compromissos mais recentes só aparecem na próxima atualização.</p>` : "";
  listaPaginada(alvo, a.itens, (v) => renderCompromisso(v, nomes), 10, "Nenhum compromisso.");
  alvo.insertAdjacentHTML("afterbegin", origem);
}

/* Números, filtros e lista de pedidos de uma pasta ou de um ministro. `ctx`: nomes de deputados e senadores, autores que já saíram, nome das pastas. */
function montarPedidos(alvo, lista, ctx, aviso = "") {
  const infos = lista.filter((r) => r.natureza === "informacao" && r.fonte === "camara");
  const cont = (c) => infos.filter((r) => situacaoPedido(r)?.[2] === c).length;
  const respondidos = cont("respondido") + cont("no-prazo") + cont("fora-do-prazo");
  const convs = lista.filter((r) => r.natureza !== "informacao");
  const assuntos = assuntosDosPedidos(lista);
  alvo.innerHTML = `
    <div class="numeros">
      <div><b>${numeroBr(lista.length)}</b><span>pedidos no total</span></div>
      <div><b>${numeroBr(infos.length)}</b><span>requerimentos de informação na Câmara</span></div>
      <div><b>${pct(respondidos, infos.length)}</b><span>deles já respondidos (${numeroBr(respondidos)})</span></div>
      <div><b>${numeroBr(cont("no-prazo"))}</b><span>respondidos no prazo</span></div>
      <div><b>${numeroBr(cont("vencido"))}</b><span>com prazo vencido sem resposta</span></div>
      <div><b>${numeroBr(convs.length)}</b><span>convocações e convites</span></div>
    </div>
    ${aviso}
    <div class="abas" id="abas-pedidos"></div>
    ${assuntos.length ? `<h3>Sobre o que mais perguntam</h3>
    <p class="nota-lista">Tema oficial que a Câmara dá a cada requerimento de informação (um pedido pode ter mais de um). Convocações, convites e pedidos do Senado não têm tema.
      ${fontes([...new Set(lista.filter((r) => r.temas?.length && r.ano).map((r) => r.ano))].sort().map((ano) => [`Temas das proposições de ${ano} (Câmara)`, `https://dadosabertos.camara.leg.br/arquivos/proposicoesTemas/json/proposicoesTemas-${ano}.json`]))}</p>
    <div class="abas" id="abas-temas"></div>` : ""}
    <div id="lista-pedidos"></div>`;
  const filtros = {
    todos: () => true, informacao: (r) => r.natureza === "informacao", convocacao: (r) => r.natureza !== "informacao",
    "no-prazo": (r) => situacaoPedido(r)?.[2] === "no-prazo", "fora-do-prazo": (r) => situacaoPedido(r)?.[2] === "fora-do-prazo",
    vencido: (r) => situacaoPedido(r)?.[2] === "vencido", aguardando: (r) => situacaoPedido(r)?.[2] === "aguardando",
  };
  let filtro = "todos", tema = "";
  const mostrar = () => listaPaginada($("#lista-pedidos", alvo), lista.filter((r) => filtros[filtro](r) && (!tema || (r.temas || []).includes(tema))), (r) => renderPedido(r, ctx), 10, "Nenhum pedido nesse filtro.");
  if (assuntos.length) abas($("#abas-temas", alvo), [{ valor: "", rotulo: "Todos os assuntos" }, ...assuntos.map(([t, n]) => ({ valor: t, rotulo: `${t} (${numeroBr(n)})` }))], (t) => { tema = t; mostrar(); });
  abas($("#abas-pedidos", alvo), [["todos", "Todos"], ["informacao", "Informações"], ["convocacao", "Convocações e convites"], ["no-prazo", "Respondidos no prazo"],
    ["fora-do-prazo", "Respondidos fora do prazo"], ["vencido", "Prazo vencido sem resposta"], ["aguardando", "Aguardando resposta"]].map(([valor, rotulo]) => ({ valor, rotulo })), (f) => { filtro = f; mostrar(); });
  mostrar();
}

async function contexto() {
  const [deps, sens, fora, resumo] = await Promise.all([carregar("dados/deputados.json").catch(() => []), carregar("dados/senadores.json").catch(() => []),
    carregar("dados/ministros_autores.json").catch(() => ({})), carregar("dados/ministerios.json").catch(() => [])]);
  return { deputados: new Map(deps.map((d) => [String(d.id), d.nome])), senadores: new Map(sens.map((s) => [String(s.id), s.nome])), fora,
    nomes: Object.fromEntries(resumo.map((m) => [m.pasta, m.nome]))};
}

const nomeCargo = (c) => c.cargo.replace(/^Ministr[oa] de Estado\s*/i, "Ministro de Estado ").trim();
const semPrazo = `Sem prazo: pode ser exonerado a qualquer momento <span class="fonte-link"><span class="rotulo-fonte">Fonte</span> <a href="${linkCF(84)}" rel="noopener">Constituição Federal, art. 84, I</a></span>`;

const fonteWikipedia = (c) => `<span class="fonte-link"><span class="rotulo-fonte">Fonte</span> ${urlSegura(c.inicioUrl) ? `<a href="${esc(c.inicioUrl)}" rel="noopener">Wikipédia</a>` : "Wikipédia"}</span>`;

/* Início do cargo: a posse (Wikipédia), quando consta; senão o da licença do parlamentar ou o dia em que a coleta viu o nome na lista do Planalto. */
function textoInicio(c, parlamentar) {
  if (c.inicioFonte === "wikipedia") return `${esc(data(c.inicio, true))} (data da posse) ${fonteWikipedia(c)}`;
  if (c.inicioFonte === "licenca") {
    const api = parlamentar?.casa === "senado" ? `${SENADO_API}/senador/lista/afastados.json` : `${CAMARA_API}/deputados/${encodeURIComponent(parlamentar?.id || "")}/historico`;
    return `${esc(data(c.inicio, true))} (aproximada: dia em que se licenciou do mandato) <span class="fonte-link"><span class="rotulo-fonte">Fonte</span> <a href="${esc(api)}" rel="noopener">${parlamentar?.casa === "senado" ? "afastamentos no Senado" : "histórico na Câmara"}</a></span>`;
  }
  return `${esc(data(c.inicio, true))} (aproximada: dia em que o nome apareceu na lista do Planalto; o Planalto não publica a data da posse) <span class="fonte-link"><span class="rotulo-fonte">Fonte</span> <a href="${PLANALTO}" rel="noopener">Ministros e Ministras (Planalto)</a></span>`;
}

export async function paginaMinistro() {
  const alvo = $("#conteudo");
  const id = param("id");
  let m, ctx, pastas;
  try {
    if (!idValido(id)) throw new Error("Endereço incompleto");
    m = await carregar(`dados/ministro/${id}.json`);
    [ctx, pastas] = await Promise.all([contexto(), Promise.all(m.cargos.map((c) => carregar(`dados/ministerio/${encodeURIComponent(c.pasta)}.json`)))]);
  } catch (e) { return erro(alvo, e); }

  const atual = m.cargos.find((c) => c.atual) || m.cargos[0];
  document.title = `${m.nome}, ${nomeCargo(atual)} | Minha Bancada`;
  const parl = m.parlamentar;
  const casaParl = parl?.casa === "senado" ? "senador" : "deputado federal";
  const paginaParl = parl ? linkParlamentar(parl.casa, parl.id) : null;
  const pedidosDe = (c, i) => {
    const todos = new Map(pastas[i].requerimentos.map((r) => [r.id, r]));
    return c.requerimentos.map((rid) => todos.get(rid)).filter(Boolean);
  };

  const cargos = m.cargos.map((c, i) => `
    <dt>${c.atual ? "Cargo" : "Cargo anterior"}</dt><dd>${esc(nomeCargo(c))} <span class="fonte-link"><span class="rotulo-fonte">Fonte</span> <a href="${PLANALTO}" rel="noopener">Ministros e Ministras (Planalto)</a></span><br>
      <a href="ministerios.html?pasta=${encodeURIComponent(c.pasta)}">Ver o ministério e os pedidos feitos à pasta</a></dd>
    ${pastas[i].descricao?.resumo ? itemFicha(["O que a pasta faz", `${esc(pastas[i].descricao.resumo)} <a href="ministerios.html?pasta=${encodeURIComponent(c.pasta)}">Ver detalhes</a>`, true]) : ""}
    ${itemFicha(["No cargo desde", textoInicio(c, parl), true])}
    ${c.nomeadoPor ? itemFicha(["Nomeado por", `${esc(c.nomeadoPor)}, presidente na data da posse ${fonteWikipedia(c)}`, true]) : ""}
    ${itemFicha(["No cargo até", c.atual ? semPrazo : `${esc(data(c.fim, true))} (último dia em que o nome constava na lista do Planalto) <span class="fonte-link"><span class="rotulo-fonte">Fonte</span> <a href="${PLANALTO}" rel="noopener">Ministros e Ministras (Planalto)</a></span>`, true])}`).join("");

  const painelPerfil = perfilPadrao({
    ficha: { html: `<h2>Ficha</h2>
    <dl class="ficha">${cargos}
      ${parl ? `<dt>Mandato</dt><dd>Licenciado do mandato de ${casaParl}: <a href="${paginaParl}">ver a página parlamentar</a></dd>` : ""}
    </dl>
    ${fontes([["Ministros e Ministras (Planalto)", PLANALTO]])}` },
    trajetoria: { motivo: "O Planalto não publica profissão, ocupações anteriores nem mandatos do ministro." },
    gastos: { motivo: "Ainda não coletamos gastos, cota ou benefícios do cargo de ministro. As viagens a serviço estão na aba Viagens." },
    emendas: { motivo: "Ministro de Estado não apresenta emendas parlamentares." },
    atuacao: { motivo: "A agenda e os pedidos do Congresso à pasta estão nas abas Agenda e Prestação de contas." },
  });
  const semVoto = "Ministro de Estado não vota nem apresenta projetos: esse é o papel dos parlamentares.";

  const painelEleicao = `<section class="painel"><div class="painel-titulo"><h2>Quem o elegeu?</h2></div>
    <p>${esc(m.nome)} não foi eleito para este cargo. Ministro de Estado é <b>indicado e nomeado pelo Presidente da República</b>, que também pode exonerá-lo.</p>
    ${m.cargos.map((c) => `<p>${esc(nomeCargo(c))}: ${c.inicioFonte === "wikipedia" ? `tomou posse em ${esc(data(c.inicio, true))}, nomeado por ${esc(c.nomeadoPor)}` : c.inicioFonte === "licenca" ? `licenciou-se do mandato em ${esc(data(c.inicio, true))}` : `consta na lista do Planalto desde ${esc(data(c.inicio, true))}`}. ${semFonte("data oficial da nomeação, publicada no Diário Oficial da União")}</p>`).join("")}
    ${fontes([["Constituição Federal, art. 84, I", linkCF(84)], ["Ministros e Ministras (Planalto)", PLANALTO], ...(m.cargos.some((c) => c.inicioFonte === "wikipedia") ? /** @type {[string, string][]} */ ([["Wikipédia (posse e nomeação)", "https://pt.wikipedia.org/wiki/Gabinete_do_Brasil"]]) : [])])}</section>`;

  const painelContas = `<section class="painel"><div class="painel-titulo"><h2>Prestação de contas</h2></div>
    <p>Pedidos de informação, convocações e convites do Congresso ligados a ${esc(m.nome)}. Só entram aqui os pedidos que citam o nome ou foram feitos depois ${m.cargos.length === 1 ? "do início no cargo" : "do início de cada cargo"}; como o Planalto não publica a data da posse, os pedidos anteriores à pasta ficam na página do ministério.</p>
    <div id="pedidos"></div></section>`;

  const comViagens = m.cargos.filter((c) => c.viagens?.anos?.length);
  const nViagens = comViagens.reduce((n, c) => n + c.viagens.itens.length, 0);
  const painelViagens = `<section class="painel"><div class="painel-titulo"><h2>Viagens a serviço</h2></div>
    ${nViagens ? `<p class="nota-lista">Viagens que o Portal da Transparência registra com o nome de ${esc(comViagens[0].viagens.nomeNaFonte || m.nome)}, em cargo de natureza especial, no órgão da pasta e a partir do início no cargo. A ligação é por nome, órgão e período (confiança média, salvo a anotada à mão). O Portal publica com atraso.</p>
      ${comViagens.map(blocoViagens).join("")}<h3>Cada viagem</h3><div id="viagens"></div>`
      : `<p class="vazio">Nenhuma viagem a serviço ligada a este ministro nos arquivos do Portal da Transparência.</p>${fontes([["Viagens a serviço (Portal da Transparência)", "https://portaldatransparencia.gov.br/viagens"]])}`}</section>`;

  const nAgenda = m.cargos.reduce((n, c) => n + (c.agenda?.n || 0), 0);
  const painelDaAgenda = painelAgenda(m.nome, nAgenda);

  alvo.innerHTML = `
    <section class="perfil">
      ${foto({ nome: m.nome }, true)}
      <div><h1>${esc(m.nome)}</h1><p class="sub">${esc(nomeCargo(atual))}</p></div>
    </section>
    <div class="abas-pagina" role="tablist" aria-label="Seções do perfil">
      <button type="button" role="tab" id="aba-perfil" aria-controls="painel-perfil" data-aba="perfil">Perfil</button>
      <button type="button" role="tab" id="aba-patrimonio" aria-controls="painel-patrimonio" data-aba="patrimonio">Patrimônio</button>
      <button type="button" role="tab" id="aba-eleicao" aria-controls="painel-eleicao" data-aba="eleicao">Quem o elegeu?</button>
      <button type="button" role="tab" id="aba-votacoes" aria-controls="painel-votacoes" data-aba="votacoes">Votações <small>0</small></button>
      <button type="button" role="tab" id="aba-propostas" aria-controls="painel-propostas" data-aba="propostas">Propostas <small>0</small></button>
      ${abaEventos}
      <button type="button" role="tab" id="aba-contas" aria-controls="painel-contas" data-aba="contas">Prestação de contas <small>${numeroBr(m.cargos.reduce((n, c) => n + c.requerimentos.length, 0))}</small></button>
      <button type="button" role="tab" id="aba-viagens" aria-controls="painel-viagens" data-aba="viagens">Viagens <small>${numeroBr(nViagens)}</small></button>
      <button type="button" role="tab" id="aba-agenda" aria-controls="painel-agenda" data-aba="agenda">Agenda <small>${numeroBr(nAgenda)}</small></button>
    </div>
    <div role="tabpanel" id="painel-perfil" aria-labelledby="aba-perfil">${painelPerfil}</div>
    <div role="tabpanel" id="painel-patrimonio" aria-labelledby="aba-patrimonio" hidden>${painelPatrimonio(null, "Ministro não é candidato por este cargo, então não há bens declarados ao TSE para ele aqui.")}</div>
    <div role="tabpanel" id="painel-eleicao" aria-labelledby="aba-eleicao" hidden>${painelEleicao}</div>
    <div role="tabpanel" id="painel-votacoes" aria-labelledby="aba-votacoes" hidden>${semDado("Votações", semVoto)}</div>
    <div role="tabpanel" id="painel-propostas" aria-labelledby="aba-propostas" hidden>${semDado("Propostas", semVoto)}</div>
    <div role="tabpanel" id="painel-contas" aria-labelledby="aba-contas" hidden>${painelContas}</div>
    <div role="tabpanel" id="painel-viagens" aria-labelledby="aba-viagens" hidden>${painelViagens}</div>
    <div role="tabpanel" id="painel-agenda" aria-labelledby="aba-agenda" hidden>${painelDaAgenda}</div>
    ${painelEventos}`;
  ligarAbas(alvo);
  if (nAgenda) montarAgenda($("#agenda", alvo), id, m.cargos.length > 1 ? Object.fromEntries(m.cargos.map((c) => [c.pasta, c.nomePasta])) : null);
  if (nViagens) listaPaginada($("#viagens", alvo), comViagens.flatMap((c) => c.viagens.itens).sort((a, b) => (b.inicio || "").localeCompare(a.inicio || "")), renderViagem, 10, "Nenhuma viagem.");
  montarEventos(alvo, [...m.cargos.filter((c) => c.atual).map((c) => `min:${c.pasta}`), `ministro.html?id=${id}`]);
  const lista = m.cargos.flatMap((c, i) => pedidosDe(c, i)).sort((a, b) => (b.data || "").localeCompare(a.data || ""));
  montarPedidos($("#pedidos"), lista, ctx);
}

export async function paginaMinisterios() {
  const alvo = $("#conteudo");
  const pasta = param("pasta");
  if (pasta) return paginaMinisterio(alvo, pasta);
  let lista;
  try { lista = await carregar("dados/ministerios.json"); } catch (e) { return erro(alvo, e); }
  const total = lista.reduce((n, m) => n + m.total, 0);
  alvo.innerHTML = `
    <section class="abertura"><h1>Ministérios</h1>
      <p>Os ministros de Estado em exercício, segundo a lista do Planalto, e os pedidos do Congresso a cada pasta desde 2023: requerimentos de informação, convocações e convites, com o prazo e a resposta de cada um.</p></section>
    <p class="contagem">${lista.length} pastas, ${numeroBr(total)} pedidos</p>
    <div class="rolagem"><table class="tabela"><thead><tr><th>Ministério</th><th>Ministro</th><th>Pedidos</th><th>Informações respondidas</th><th>Convocações e convites</th></tr></thead><tbody>
      ${lista.map((m) => `<tr><td><a href="ministerios.html?pasta=${encodeURIComponent(m.pasta)}">${esc(m.nome)}</a></td>
        <td>${m.ministro ? `<a href="ministro.html?id=${encodeURIComponent(m.ministro.pessoa)}">${esc(m.ministro.nome)}</a>` : "—"}</td>
        <td>${numeroBr(m.total)}</td><td>${m.informacao ? `<span><b>${numeroBr(m.respondidos)}</b> de ${numeroBr(m.informacao)} (${pct(m.respondidos, m.informacao)})</span>` : "—"}</td><td>${numeroBr(m.convocacao)}</td></tr>`).join("")}
    </tbody></table></div>
    <p class="nota-lista"><b>Pasta</b> é o outro nome de um ministério: a área de governo que o ministro comanda. Cada pedido conta na pasta que a ementa cita primeiro. A resposta de um requerimento de informação só é coletada para os da Câmara; os do Senado aparecem sem esse dado.
      ${fontes([["Ministros e Ministras (Planalto)", PLANALTO], ["Requerimentos (arquivos da Câmara)", "https://dadosabertos.camara.leg.br/arquivos"]])}</p>`;
}

async function paginaMinisterio(alvo, pasta) {
  let p, ctx;
  try {
    if (!idValido(pasta)) throw new Error("Endereço incompleto");
    [p, ctx] = await Promise.all([carregar(`dados/ministerio/${pasta}.json`), contexto()]);
  } catch (e) { return erro(alvo, e); }
  document.title = `Ministério: ${p.nome} | Minha Bancada`;
  alvo.innerHTML = `
    <section class="abertura"><h1>${esc(p.nome)}</h1><p><a href="ministerios.html">Todos os ministérios</a></p></section>
    ${blocoDescricao(p.descricao)}
    <h2>Ministros</h2>
    ${p.ministros.length ? `<ul class="lista-simples">${p.ministros.map((m) => `<li><a href="ministro.html?id=${encodeURIComponent(m.pessoa)}">${esc(m.nome)}</a>
      <br><span class="quando">${m.atual ? "No cargo" : "Saiu da lista do Planalto"}${m.inicioFonte === "wikipedia" ? `, desde ${esc(data(m.inicio, true))} (posse; nomeado por ${esc(m.nomeadoPor)})` : m.inicioFonte === "licenca" ? `, desde ${esc(data(m.inicio, true))} (dia da licença do mandato)` : `, na lista do Planalto desde ${esc(data(m.inicio, true))} (o Planalto não publica a data da posse)`}${m.fim ? ` até ${esc(data(m.fim, true))}` : ""}</span></li>`).join("")}</ul>`
      : `<p class="vazio">Nenhum ministro desta pasta na lista atual do Planalto.</p>`}
    ${fontes([["Ministros e Ministras (Planalto)", PLANALTO]])}
    ${blocoOrcamento(p.orcamento)}
    <h2>Pedidos do Congresso à pasta</h2>
    <p><b>Pasta</b> é o outro nome de um ministério: a área de governo que o ministro comanda. Todos os pedidos que citam esta pasta, de quem era o ministro na época ou não. A pasta pode ter mudado de nome ou de titular.</p>
    <div id="pedidos"></div>`;
  montarPedidos($("#pedidos"), p.requerimentos, ctx);
}

/* Aviso na página do parlamentar licenciado para ser ministro (dep.ministro / sen.ministro = id da pessoa). */
export async function avisoLicenca(idPessoa, casa) {
  if (!idValido(idPessoa)) return "";
  try {
    const m = await carregar(`dados/ministro/${idPessoa}.json`);
    const c = m.cargos.find((x) => x.atual);
    if (!c) return "";
    return `<p class="aviso"><b>${termo("licenca", "Licenciado")}: ${esc(nomeCargo(c))}.</b> ${esc(m.nome)} deixou o exercício do mandato de ${casa} para ocupar o ministério (desde ${esc(data(c.inicio, true))}, data aproximada).
      <a href="ministro.html?id=${encodeURIComponent(idPessoa)}">Ver a página do ministro</a>.</p>`;
  } catch { return ""; }
}
