// @ts-check
/* Layout padrão da página de um político: as mesmas abas e as mesmas seções, na mesma ordem, para todos.
 * Seção sem dado aparece mesmo assim, dizendo que não temos a informação e por quê; assim quem procura algo sabe onde ele fica.
 * Exceções de um político só (como a Presidência da Câmara, o "Art. 17") vão em faixa no topo, fora destas seções. */
import { esc, reaisCentavos, reais } from "./util.js";
import { fontes } from "./apis.js";
import { listaPaginada } from "./comum.js";
import { blocoPatrimonioFontes } from "./ficha.js";

/** Abas, na ordem. `perfil` é a primeira e a que abre sozinha.
 * @type {{ id: string, rotulo: string }[]} */
export const ABAS = [
  { id: "perfil", rotulo: "Perfil" },
  { id: "patrimonio", rotulo: "Patrimônio" },
  { id: "eleicao", rotulo: "Quem o elegeu?" },
  { id: "votacoes", rotulo: "Votações" },
  { id: "propostas", rotulo: "Propostas" },
];

/** Seções da aba Perfil, na ordem. `grupo`: o conteúdo junta vários painéis, então ganha um rótulo de grupo.
 * @type {{ id: string, titulo: string, grupo?: boolean, motivo: string }[]} */
export const SECOES_PERFIL = [
  { id: "ficha", titulo: "Ficha", motivo: "Ainda não coletamos o cadastro deste político." },
  { id: "trajetoria", titulo: "Trajetória", motivo: "Ainda não coletamos profissão, ocupações anteriores e mandatos fora do atual." },
  { id: "gastos", titulo: "Gastos e benefícios", grupo: true, motivo: "Ainda não coletamos gastos, cota ou benefícios deste cargo." },
  { id: "emendas", titulo: "Emendas parlamentares", motivo: "Não achamos emendas deste político nos dados que coletamos (Portal da Transparência)." },
  { id: "atuacao", titulo: "Atuação", grupo: true, motivo: "Ainda não coletamos comissões, áreas de atuação, discursos ou coautoria deste cargo." },
];

/** Aviso de seção sem informação.
 * @param {string} titulo @param {string} motivo @param {([string, string] | null)[]} [links] */
export function semDado(titulo, motivo, links = []) {
  return `<section class="sem-dado"><h2>${esc(titulo)}</h2>
    <p class="aviso-dados"><b>Não temos esta informação para este político.</b> ${esc(motivo)}</p>${fontes(links)}</section>`;
}

/** @typedef {{ html?: string | null, motivo?: string, links?: ([string, string] | null)[] }} ConteudoSecao */

/** Aba Perfil: as seções padrão na ordem, cada uma com o conteúdo dado ou o aviso de que não há dado.
 * `excecoes` (HTML já pronto) abre a aba, antes da Ficha: é o que só alguns políticos têm.
 * @param {Partial<Record<string, ConteudoSecao>>} secoes
 * @param {{ excecoes?: string }} [opcoes] */
export function perfilPadrao(secoes, { excecoes = "" } = {}) {
  const corpo = SECOES_PERFIL.map((s) => {
    const c = secoes[s.id] || {};
    const html = (c.html || "").trim();
    const miolo = html ? (s.grupo ? `<p class="grupo-perfil">${esc(s.titulo)}</p>${html}` : html) : semDado(s.titulo, c.motivo || s.motivo, c.links);
    return `<div class="secao-perfil" id="secao-${s.id}">${miolo}</div>`;
  });
  return `${excecoes}${corpo.join("\n")}`;
}

/** Bens declarados ao TSE na eleição do mandato atual.
 * @typedef {{ ano: number, bens?: [string, string, number][], totalBens?: number, patrimonio?: [number, string, number][] | null }} EleicaoComBens */

/** Aba Patrimônio. Sem bens, mostra o aviso com o motivo.
 * @param {EleicaoComBens | null | undefined} e @param {string} [motivo] */
export function painelPatrimonio(e, motivo = "Não achamos a candidatura que elegeu este político com os bens declarados ao TSE.") {
  const titulo = "Patrimônio declarado";
  if (!e?.bens?.length) return semDado(titulo, motivo, [["Bens de candidatos (TSE)", "https://dadosabertos.tse.jus.br"]]);
  return `<section class="painel" aria-labelledby="t-patrimonio">
    <div class="painel-titulo"><h2 id="t-patrimonio">Bens declarados em ${esc(e.ano)}</h2>
      <p>Total: <b>${reaisCentavos(e.totalBens || 0)}</b>, em ${e.bens.length} ${e.bens.length === 1 ? "item" : "itens"}. Valores informados pelo próprio candidato ao registrar a candidatura.</p></div>
    <div id="lista-bens"></div>
    ${blocoPatrimonioFontes({ ano: e.ano, patrimonio: e.patrimonio }, [])}
  </section>`;
}

/** Liga a lista paginada de bens, depois que o painel está na página.
 * @param {HTMLElement} alvo @param {EleicaoComBens | null | undefined} e */
export function montarPatrimonio(alvo, e) {
  const lista = alvo.querySelector("#lista-bens");
  if (!lista || !e?.bens?.length) return;
  listaPaginada(/** @type {HTMLElement} */ (lista), e.bens, ([tipo, desc, valor]) => `<li>
    <span class="quando"><b>${esc(tipo)}</b></span><b>${reais(valor)}</b>
    ${desc ? `<span class="texto">${esc(desc.charAt(0) + desc.slice(1).toLowerCase())}</span>` : ""}</li>`, 10, "Nenhum bem declarado.");
}

