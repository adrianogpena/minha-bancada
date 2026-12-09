// @ts-check
/* Presidência da Câmara dos Deputados: faixa de destaque e explicação na página do deputado que preside a Casa (ou que já presidiu).
 * A pessoa vem de `orgaos` da ficha (Mesa Diretora, cargo "Presidente"); as regras vêm do Regimento Interno (RICD) e da Constituição. */
import { esc, data } from "./util.js";
import { fontes } from "./apis.js";

const URL_REGIMENTO = "https://www2.camara.leg.br/atividade-legislativa/legislacao/regimento-interno-da-camara-dos-deputados";
const URL_CONSTITUICAO = "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm";
const URL_MESA = "https://dadosabertos.camara.leg.br/api/v2/legislaturas/57/mesa";

/** @typedef {{ sigla: string, nome?: string, cargo?: string, inicio?: string, fim?: string | null }} OrgaoDep */
/** @typedef {{ atual: boolean, inicio?: string, fim?: string }} Presidencia */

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
 * @param {Presidencia | null} p */
export function painelPresidencia(p) {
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
    ${fontes([["Regimento Interno da Câmara dos Deputados (arts. 5º, 7º, 8º, 17, 18 e 218)", URL_REGIMENTO], ["Constituição Federal (arts. 57, 80, 89 e 91)", URL_CONSTITUICAO], ["Mesa Diretora da 57ª legislatura (API da Câmara)", URL_MESA]])}
  </section>`;
}
