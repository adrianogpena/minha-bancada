// @ts-check
/* Presidência da Câmara dos Deputados: faixa de destaque e explicação na página do deputado que preside a Casa (ou que já presidiu).
 * A pessoa vem de `orgaos` da ficha (Mesa Diretora, cargo "Presidente"); as regras vêm do Regimento Interno (RICD) e da Constituição. */
import { esc, data } from "./util.js";
import { fontes, linkParlamentar } from "./apis.js";

const URL_REGIMENTO = "https://www2.camara.leg.br/atividade-legislativa/legislacao/regimento-interno-da-camara-dos-deputados";
const URL_CONSTITUICAO = "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm";
const URL_MESA = "https://dadosabertos.camara.leg.br/api/v2/legislaturas/57/mesa";

/** @typedef {{ sigla: string, nome?: string, cargo?: string, inicio?: string, fim?: string | null }} OrgaoDep */
/** @typedef {{ atual: boolean, inicio?: string, fim?: string }} Presidencia */
/** @typedef {{ cargo: string, atual: boolean, inicio?: string, fim?: string }} CargoMesa */
/** @typedef {{ cargo: string, id: number | string, nome: string }} MembroMesa */

/** Presidência da Câmara registrada na Mesa Diretora: a atual (sem data de fim) ou, se não houver, a mais recente que já acabou.
 * @param {OrgaoDep[] | undefined} orgaos
 * @returns {Presidencia | null} */
export function presidenciaDaCamara(orgaos) {
  const mandatos = (orgaos || []).filter((o) => o.sigla === "MESA" && o.cargo === "Presidente");
  const atual = mandatos.find((o) => !o.fim);
  if (atual) return { atual: true, inicio: atual.inicio };
  const ultimo = [...mandatos].sort((a, b) => (b.inicio || "").localeCompare(a.inicio || ""))[0];
  return ultimo ? { atual: false, inicio: ultimo.inicio, fim: ultimo.fim || undefined } : null;
}

/** Ano da eleição da Mesa que encerra o mandato: dois anos depois da posse (CF art. 57, § 4º).
 * @param {string | undefined} inicio */
export function anoFimPrevisto(inicio) {
  const ano = Number((inicio || "").slice(0, 4));
  return ano ? ano + 2 : null;
}

/** Faixa de destaque no topo da página, antes das abas.
 * @param {Presidencia | null} p */
export function faixaPresidencia(p) {
  if (!p) return "";
  if (!p.atual) {
    const periodo = p.inicio && p.fim ? ` de ${esc(data(p.inicio))} a ${esc(data(p.fim))}` : "";
    return `<p class="faixa-presidencia passada"><b>Foi Presidente da Câmara dos Deputados</b>${periodo}.</p>`;
  }
  const fim = anoFimPrevisto(p.inicio);
  return `<div class="faixa-presidencia" role="note">
    <p class="faixa-titulo">Presidente da Câmara dos Deputados</p>
    <p>${p.inicio ? `No cargo desde ${esc(data(p.inicio))}. ` : ""}Eleito pelos próprios deputados${fim ? `; o mandato é de dois anos e vai até a eleição da nova Mesa, em fevereiro de ${fim}` : ""}.
      Por presidir as sessões, aparece como <b>Art. 17 (presidência)</b> em várias votações: o Presidente só vota em escrutínio secreto ou para desempatar.
      <a href="#presidencia-camara">Entenda o cargo</a>.</p>
  </div>`;
}

/** @param {string} titulo @param {string} corpo @param {boolean} [aberto] */
const bloco = (titulo, corpo, aberto = false) => `<details${aberto ? " open" : ""}><summary>${esc(titulo)}</summary>${corpo}</details>`;

/** Explicação completa: como é escolhido, mandato, o que faz a mais, limites e quem o substitui.
 * @param {Presidencia | null} p @param {MembroMesa[]} [mesa] quem ocupa hoje a Mesa (só vem na ficha de quem está nela) */
export function painelPresidencia(p, mesa) {
  if (!p) return "";
  const fim = anoFimPrevisto(p.inicio);
  const mandato = p.atual
    ? `Este mandato começou em ${p.inicio ? esc(data(p.inicio)) : "data não informada"}${fim ? ` e vai até a eleição da nova Mesa, em fevereiro de ${fim}` : ""}.`
    : `Esse mandato foi de ${p.inicio ? esc(data(p.inicio)) : "?"} a ${p.fim ? esc(data(p.fim)) : "?"}.`;
  return `<section class="painel" id="presidencia-camara" aria-labelledby="t-presidencia">
    <div class="painel-titulo"><h2 id="t-presidencia">${p.atual ? "A Presidência da Câmara" : "A Presidência da Câmara (cargo que ocupou)"}</h2>
      <p>O Presidente é o deputado que dirige a Câmara: comanda o Plenário, decide o que entra na pauta e representa a Casa. Os pontos abaixo vêm do Regimento Interno (RICD) e da Constituição.</p></div>
    ${bloco("Como é escolhido", `
      <ul class="lista-simples">
        <li>Os próprios deputados elegem o Presidente e os demais membros da Mesa, em <b>votação secreta e eletrônica</b>, com a presença da maioria absoluta dos deputados (RICD art. 7º).</li>
        <li>No primeiro escrutínio vence quem tiver <b>maioria absoluta</b> dos votos (257 dos 513). Se ninguém chegar lá, os dois mais votados disputam um segundo escrutínio, em que basta a maioria simples. Em caso de empate, vale o candidato mais idoso entre os de maior número de legislaturas (art. 7º, III e IV).</li>
        <li>A Presidência é escolhida primeiro: enquanto não houver Presidente, os outros cargos da Mesa não são apurados (art. 5º, § 2º).</li>
        <li>Partidos e blocos indicam candidatos aos cargos da Mesa na proporção do tamanho das bancadas (art. 8º). Por isso o cargo costuma resultar de um acordo entre as maiores bancadas, mas o voto de cada deputado é secreto.</li>
      </ul>`, true)}
    ${bloco("Mandato: por quanto tempo", `
      <ul class="lista-simples">
        <li>O mandato é de <b>dois anos</b>. É vedada a recondução para o mesmo cargo na eleição imediatamente seguinte (Constituição art. 57, § 4º; RICD art. 5º).</li>
        <li>A eleição ocorre em 1º de fevereiro do primeiro ano de cada legislatura e de novo no terceiro ano (RICD arts. 5º e 6º). Ser eleito outra vez em <i>outra legislatura</i>, ainda que a seguinte, não conta como recondução (art. 5º, § 1º).</li>
        <li>${mandato}</li>
      </ul>`)}
    ${bloco("O que o Presidente faz a mais que os outros deputados", `
      <ul class="lista-simples">
        <li><b>Plenário:</b> preside as sessões, mantém a ordem, concede a palavra, decide questões de ordem, submete as matérias a votação e anuncia o resultado (art. 17, I).</li>
        <li><b>Pauta:</b> organiza, ouvido o Colégio de Líderes, a agenda do mês, designa a Ordem do Dia e convoca as sessões (art. 17, I, s a u).</li>
        <li><b>Proposições:</b> distribui os projetos às comissões, despacha requerimentos e determina o arquivamento nos casos previstos (art. 17, II).</li>
        <li><b>Comissões:</b> designa os membros a partir da indicação dos líderes e nomeia comissões especiais, ouvido o Colégio de Líderes (art. 17, I, m, e III).</li>
        <li><b>Casa e deputados:</b> dá posse, concede licença, declara a vacância do mandato por morte ou renúncia, dirige a polícia da Câmara, promulga as resoluções e assina os atos da Mesa (art. 17, VI).</li>
        <li><b>Crime de responsabilidade:</b> recebe a denúncia contra o Presidente da República, o Vice ou ministros; se a indeferir, cabe recurso ao Plenário (art. 218).</li>
        <li><b>Estado:</b> integra o Conselho da República e o Conselho de Defesa Nacional (Constituição arts. 89 e 91) e, com o Presidente do Senado, decide a convocação extraordinária do Congresso (RICD art. 17, VI, c).</li>
        <li><b>Sucessão:</b> é o primeiro na linha para substituir o Presidente da República, se o Presidente e o Vice estiverem impedidos ou os cargos vagarem (Constituição art. 80).</li>
      </ul>`)}
    ${bloco("O que ele não pode, e o rótulo “Art. 17”", `
      <ul class="lista-simples">
        <li>O Presidente <b>não pode propor projetos nem votar em Plenário</b>, a não ser em votação secreta ou para desempatar votação aberta (RICD art. 17, § 1º). Por isso, nas votações que ele presidiu, o voto aparece como <b>Art. 17 (presidência)</b> em vez de sim ou não. Esse rótulo não é falta nem abstenção.</li>
        <li>Para entrar em uma discussão, passa a presidência a um substituto e só a reassume quando a matéria sai de debate (§ 2º).</li>
        <li>Pode delegar a competência que é sua aos Vice-Presidentes (§ 4º). Nas ausências ou impedimentos, quem o substitui são os Vice-Presidentes, na ordem; se precisar ficar mais de 48 horas fora da capital, passa o exercício ao 1º Vice-Presidente (art. 18).</li>
        <li>Deve cumprir e fazer cumprir o Regimento e zelar pelo prestígio e pelo decoro da Câmara e pelas prerrogativas dos deputados (art. 17, VI, g e p).</li>
      </ul>`)}
    ${p.atual ? quadroDaMesa(mesa) : ""}
    ${fontes([["Regimento Interno da Câmara dos Deputados (arts. 5º, 7º, 8º, 17, 18 e 218)", URL_REGIMENTO], ["Constituição Federal (arts. 57, 80, 89 e 91)", URL_CONSTITUICAO], ["Mesa Diretora da 57ª legislatura (API da Câmara)", URL_MESA]])}
  </section>`;
}

const ORDEM_MESA = ["Presidente", "1º Vice-Presidente", "2º Vice-Presidente", "1º Secretário", "2º Secretário", "3º Secretário", "4º Secretário",
  "1º Suplente de Secretário", "2º Suplente de Secretário", "3º Suplente de Secretário", "4º Suplente de Secretário"];

/** Cargo da Mesa Diretora que não é a Presidência: o atual (sem data de fim) ou, se não houver, o mais recente que já acabou.
 * @param {OrgaoDep[] | undefined} orgaos
 * @returns {CargoMesa | null} */
export function cargoDaMesa(orgaos) {
  const cargos = (orgaos || []).filter((o) => o.sigla === "MESA" && o.cargo && o.cargo !== "Presidente" && ORDEM_MESA.includes(o.cargo));
  const escolhido = cargos.find((o) => !o.fim) || [...cargos].sort((a, b) => (b.inicio || "").localeCompare(a.inicio || ""))[0];
  return escolhido ? { cargo: /** @type {string} */ (escolhido.cargo), atual: !escolhido.fim, inicio: escolhido.inicio, fim: escolhido.fim || undefined } : null;
}

/** Tipo do cargo: vice, secretário ou suplente.
 * @param {string} cargo */
const tipoDoCargo = (cargo) => (/Vice/.test(cargo) ? "vice" : /Suplente/.test(cargo) ? "suplente" : "secretario");

/** Lista de quem ocupa hoje os cargos da Mesa, cada nome com link para a página do deputado.
 * @param {MembroMesa[] | undefined} mesa */
export function quadroDaMesa(mesa) {
  if (!mesa?.length) return "";
  const ordenada = [...mesa].sort((a, b) => ORDEM_MESA.indexOf(a.cargo) - ORDEM_MESA.indexOf(b.cargo));
  return bloco("Quem forma a Mesa hoje", `
    <ul class="lista-simples">${ordenada.map((m) => `<li><b>${esc(m.cargo)}:</b> <a href="${esc(linkParlamentar("camara", m.id))}">${esc(m.nome)}</a></li>`).join("")}</ul>
    <p class="quando">Fonte: arquivo de órgãos e cargos dos deputados (API de dados abertos da Câmara). A lista mostra os cargos sem data de fim.</p>`);
}

/** Faixa de destaque para quem ocupa (ou ocupou) outro cargo da Mesa.
 * @param {CargoMesa | null} c */
export function faixaMesa(c) {
  if (!c) return "";
  if (!c.atual) {
    const periodo = c.inicio && c.fim ? ` de ${esc(data(c.inicio))} a ${esc(data(c.fim))}` : "";
    return `<p class="faixa-presidencia passada"><b>Foi ${esc(c.cargo)} da Mesa Diretora da Câmara dos Deputados</b>${periodo}.</p>`;
  }
  const fim = anoFimPrevisto(c.inicio);
  return `<div class="faixa-presidencia" role="note">
    <p class="faixa-titulo">${esc(c.cargo)} da Mesa Diretora da Câmara</p>
    <p>${c.inicio ? `No cargo desde ${esc(data(c.inicio))}. ` : ""}Eleito pelos próprios deputados${fim ? `; o mandato é de dois anos e vai até a eleição da nova Mesa, em fevereiro de ${fim}` : ""}.
      <a href="#mesa-camara">Entenda o cargo</a>.</p>
  </div>`;
}

/** @param {string} tipo @param {string} cargo */
function oQueFaz(tipo, cargo) {
  if (tipo === "vice") return `
    <li><b>Substitui o Presidente</b> nas ausências e impedimentos, na ordem dos números: primeiro o 1º Vice-Presidente, depois o 2º (RICD art. 18).</li>
    <li>Se o Presidente precisar se ausentar da capital por <b>mais de 48 horas</b>, passa o exercício da Presidência ao 1º Vice-Presidente ou, na ausência dele, ao 2º (art. 18, § 1º).</li>
    <li>Na hora de abrir a sessão sem o Presidente no plenário, a condução passa por Vice-Presidentes, Secretários e Suplentes, nessa ordem, e só depois pelo deputado mais idoso entre os de maior número de legislaturas (art. 18, § 2º).</li>
    <li>${cargo.startsWith("1º") ? "Por ser o 1º Vice-Presidente, é o primeiro a assumir quando o Presidente se ausenta." : "Por ser o 2º Vice-Presidente, assume quando o Presidente e o 1º Vice-Presidente estão ausentes."}</li>
    <li>Como integrante da <b>Presidência</b> da Mesa, participa das decisões da Mesa sobre os serviços e o orçamento da Casa (art. 14, § 1º, e art. 15).</li>`;
  if (tipo === "suplente") return `
    <li>Participa das reuniões da Mesa e <b>substitui os Secretários</b> nas faltas e, temporariamente, nas licenças (art. 19-A, I e II).</li>
    <li>Atua como relator, ou relator substituto, nos assuntos da Mesa que não são reservados a outro membro (art. 19-A, III).</li>
    <li>Propõe à Mesa medidas para preservar e promover a imagem da Câmara e do Poder Legislativo (art. 19-A, IV).</li>
    <li>Representa a Mesa nas relações externas e, quando os Secretários não puderem, a Câmara em solenidades e eventos, se a Presidência designar (art. 19-A, V e VI).</li>
    <li>Pode integrar comissões externas, comissões especiais e grupos de trabalho designados pela Presidência (art. 19-A, VII e VIII).</li>
    <li>Os quatro Suplentes se substituem pela ordem dos números (art. 19-A, parágrafo único).</li>`;
  return `
    <li>Em sessão, os Secretários e os Suplentes se substituem pela ordem dos números e, na falta dos Vice-Presidentes, <b>substituem o Presidente</b> (art. 19, § 1º).</li>
    <li>Quando está à mesa durante a sessão, só pode falar para chamar os deputados, contar os votos ou ler documentos que o Presidente mandar ler (art. 19, § 3º).</li>
    ${cargo.startsWith("1º") ? `<li><b>Superintende os serviços administrativos da Câmara.</b> Recebe convites, petições e memoriais dirigidos à Casa e a correspondência oficial, decide em primeira instância os recursos contra atos do Diretor-Geral, interpreta as regras de pessoal e de serviços administrativos e dá posse ao Diretor-Geral e ao Secretário-Geral da Mesa (art. 19, I a V).</li>`
      : `<li>Além disso, a Mesa fixa a competência de cada membro em ato publicado até trinta sessões depois de sua eleição; vale o da sessão anterior enquanto não mudar (art. 14, § 6º). Só o 1º Secretário tem atribuições próprias descritas no Regimento.</li>`}`;
}

/** Explicação do cargo na Mesa: como é escolhido, mandato, o que faz, o que a Mesa decide em conjunto e limites.
 * @param {CargoMesa | null} c @param {MembroMesa[]} [mesa] */
export function painelMesa(c, mesa) {
  if (!c) return "";
  const tipo = tipoDoCargo(c.cargo);
  const fim = anoFimPrevisto(c.inicio);
  const mandato = c.atual
    ? `Este mandato começou em ${c.inicio ? esc(data(c.inicio)) : "data não informada"}${fim ? ` e vai até a eleição da nova Mesa, em fevereiro de ${fim}` : ""}.`
    : `Esse mandato foi de ${c.inicio ? esc(data(c.inicio)) : "?"} a ${c.fim ? esc(data(c.fim)) : "?"}.`;
  const suplente = tipo === "suplente";
  return `<section class="painel" id="mesa-camara" aria-labelledby="t-mesa">
    <div class="painel-titulo"><h2 id="t-mesa">${c.atual ? `O cargo de ${esc(c.cargo)} da Mesa` : `O cargo de ${esc(c.cargo)} da Mesa (cargo que ocupou)`}</h2>
      <p>A Mesa Diretora dirige os trabalhos legislativos e os serviços administrativos da Câmara. Ela tem 11 cargos: o Presidente, dois Vice-Presidentes, quatro Secretários e quatro Suplentes de Secretário (RICD art. 14).</p></div>
    ${bloco("Como é escolhido", `
      <ul class="lista-simples">
        <li>Os próprios deputados elegem toda a Mesa, em <b>votação secreta e eletrônica</b>, com a presença da maioria absoluta dos deputados (RICD art. 7º).</li>
        <li>Cada cargo precisa da <b>maioria absoluta</b> dos votos no primeiro escrutínio (257 dos 513). Se ninguém chegar lá, os dois mais votados disputam um segundo escrutínio, em que basta a maioria simples. No empate, vence o candidato mais idoso entre os de maior número de legislaturas (art. 7º, III e IV).</li>
        <li>Os cargos são divididos entre os partidos e blocos na proporção do tamanho das bancadas. Cada partido ou bloco escolhe seus candidatos pelo estatuto ou pela bancada, ou, se não houver escolha, quem indica é o líder; também podem concorrer candidatos avulsos da bancada (art. 8º). Na prática, os cargos saem de um acordo entre as lideranças.</li>
        ${suplente ? "<li>Os Suplentes recebem os números de 1º a 4º pela ordem decrescente de votos que tiveram (art. 19, § 2º).</li>" : ""}
      </ul>`, true)}
    ${bloco("Mandato: por quanto tempo", `
      <ul class="lista-simples">
        <li>O mandato é de <b>dois anos</b>. Não é permitida a reeleição para o mesmo cargo na eleição imediatamente seguinte (RICD art. 5º; Constituição art. 57, § 4º). Mudar de cargo na Mesa é permitido.</li>
        <li>A eleição ocorre em 1º de fevereiro do primeiro ano de cada legislatura e de novo no terceiro ano (arts. 5º e 6º). Ser eleito outra vez para o mesmo cargo em <i>outra legislatura</i>, ainda que a seguinte, não conta como reeleição (art. 5º, § 1º).</li>
        <li>${mandato}</li>
        <li>O membro que faltar a <b>cinco reuniões ordinárias seguidas</b> da Mesa, sem justificativa, perde o cargo (art. 14, § 4º).</li>
      </ul>`)}
    ${bloco(`O que faz ${tipo === "suplente" ? "o Suplente de Secretário" : tipo === "vice" ? "o Vice-Presidente" : "o Secretário"}`, `<ul class="lista-simples">${oQueFaz(tipo, c.cargo)}</ul>`)}
    ${bloco("O que a Mesa decide em conjunto", `
      <ul class="lista-simples">
        <li>Dirige todos os serviços da Casa e cuida da regularidade dos trabalhos legislativos (RICD art. 15, I). Reúne-se ao menos uma vez a cada quinzena (art. 14, § 3º).</li>
        <li><b>Servidores e orçamento:</b> provê os cargos e funções administrativos, aprova a proposta de orçamento da Câmara, autoriza licitações e contratos e envia a prestação de contas ao Tribunal de Contas da União (art. 15, XVIII a XXVII).</li>
        <li><b>Deputados:</b> pode aplicar a censura escrita a um deputado, declarar a perda do mandato nos casos de faltas em excesso, perda ou suspensão de direitos políticos ou decisão da Justiça Eleitoral (Constituição art. 55, III a V) e propor a suspensão cautelar do mandato de quem responde a representação por quebra de decoro feita pela própria Mesa (art. 15, XIV, XV e XXX).</li>
        <li><b>Defesa da Casa:</b> propõe ação de inconstitucionalidade, defende deputados ameaçados no exercício do mandato e, junto com a Mesa do Senado, promulga emendas à Constituição (art. 15, III, IV e IX).</li>
        <li>Seus membros, exceto o Presidente, formam a Mesa do Congresso Nacional, alternadamente com a Mesa do Senado (art. 15, II).</li>
      </ul>`)}
    ${bloco("Limites do cargo", `
      <ul class="lista-simples">
        <li>Quem exerce funções de gestão, superintendência ou supervisão na Mesa <b>não pode ser Líder ou Vice-Líder</b> nem participar de Comissão Parlamentar de Inquérito ou do Conselho de Ética (art. 14, § 5º, redação da Resolução nº 33, de 2026).</li>
        <li>Os membros da Mesa, exceto o Presidente, podem integrar comissões, mas não podem presidi-las nem ser vice-presidentes delas (art. 14, § 7º).</li>
        <li>${tipo === "suplente" ? "O Suplente é membro da Mesa, mas só substitui os Secretários quando estes faltam ou se licenciam (art. 19-A)." : "Continua deputado: vota normalmente em Plenário, ao contrário do Presidente, que só vota em escrutínio secreto ou para desempatar."}</li>
      </ul>`)}
    ${quadroDaMesa(c.atual ? mesa : undefined)}
    ${fontes([["Regimento Interno da Câmara dos Deputados (arts. 5º a 8º, 14, 15, 18, 19 e 19-A)", URL_REGIMENTO], ["Constituição Federal (arts. 55 e 57)", URL_CONSTITUICAO], ["Mesa Diretora da 57ª legislatura (API da Câmara)", URL_MESA]])}
  </section>`;
}
