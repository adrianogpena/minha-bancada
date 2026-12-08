// @ts-check
/* Obras e projetos de investimento do cadastro federal (ObrasGov) por UF: total por situação e a lista das paralisadas e inacabadas
   (dados/obras/indice.json e dados/obras/<UF>.json; scripts/gerar_obras.py). A fonte não tem autor: a obra não é ligada a político. */
import { $, esc, data, carregar, reais, numeroBr, semAcento, param } from "./util.js";
import { listaPaginada } from "./comum.js";
import { fontes, UFS } from "./apis.js";

const API = "https://api-publica.obrasgov.gestao.gov.br/obras/projeto-investimento";
const SITUACOES = ["Em execução", "Concluída", "Paralisada", "Inacabada", "Cadastrada", "Cancelada"];
const LISTADAS = ["Paralisada", "Inacabada"];
const AVISO = "Este é o cadastro federal de investimentos (ObrasGov): reúne obras e projetos de vários entes (União, estado e municípios) que receberam ou foram cadastrados com recurso federal. Não é a lista de obras de uma Assembleia nem de um político, e o cadastro depende do que cada órgão informa.";

export const urlFonte = (uf, situacao) => `${API}?uf_principal=${encodeURIComponent(uf)}&situacao=${encodeURIComponent(situacao)}&pagina=1&tamanho_da_pagina=200`;

export function periodo(o) {
  if (o.inicioPrevisto && o.fimPrevisto) return `previsto de ${data(o.inicioPrevisto)} a ${data(o.fimPrevisto)}`;
  if (o.fimPrevisto) return `término previsto em ${data(o.fimPrevisto)}`;
  if (o.inicioPrevisto) return `início previsto em ${data(o.inicioPrevisto)}`;
  return "";
}

function itemObra(o) {
  const exec = (o.executores || []).slice(0, 3).map((e) => `${esc(e.nome)}${e.cnpj ? ` <span class="quando">CNPJ ${esc(e.cnpj)}</span>` : ""}`).join("; ");
  const mais = (o.executores || []).length > 3 ? ` e mais ${(o.executores || []).length - 3}` : "";
  const extra = [periodo(o), o.inicioEfetivo ? `iniciada em ${data(o.inicioEfetivo)}` : "", typeof o.valorPrevisto === "number" ? `investimento previsto ${reais(o.valorPrevisto)}` : "valor não informado"].filter(Boolean).map(esc).join(" · ");
  return `<li>
    <span class="quando">${esc(o.situacao)}</span>
    <span class="texto"><b>${esc(o.nome)}</b>
      ${exec ? `<br>Executor: ${exec}${mais}` : ""}${o.orgao ? `<br><span class="quando">Órgão responsável: ${esc(o.orgao)}</span>` : ""}
      <br><span class="quando">${extra} · código ${esc(o.id)}</span></span></li>`;
}

function filtrar(itens, busca, situacao) {
  const b = semAcento(busca.trim());
  return itens.filter((o) => (!situacao || o.situacao === situacao) &&
    (!b || semAcento(`${o.nome} ${o.orgao || ""} ${(o.executores || []).map((e) => e.nome).join(" ")}`).includes(b)));
}

function paginaIndice(alvo, indice) {
  const n = (t, s) => numeroBr(t[s] || 0);
  const itens = indice.map((a) => `<li><span class="texto"><a href="obras.html?uf=${esc(a.uf)}"><b>${esc(UFS[a.uf] || a.uf)}</b></a>
    <br><span class="quando">${n(a.totais, "Paralisada")} paralisadas · ${n(a.totais, "Inacabada")} inacabadas</span></span></li>`).join("");
  alvo.innerHTML = `
    <section class="abertura"><h1>Obras paralisadas e inacabadas</h1>
      <p>Obras e projetos de investimento do cadastro federal (ObrasGov), por estado: quantas estão em cada situação e quais estão paralisadas ou inacabadas.</p>
      <p class="nota-lista">${esc(AVISO)}</p></section>
    ${indice.length ? `<ul class="itens">${itens}</ul>` : `<p class="vazio">Ainda não há dados de obras coletados.</p>`}`;
}

export async function paginaObras() {
  const alvo = $("#conteudo");
  const uf = (param("uf") || "").toUpperCase();
  let indice = [];
  try { indice = await carregar("dados/obras/indice.json"); } catch { /* sem coleta: mensagem abaixo */ }
  if (!uf || !indice.some((a) => a.uf === uf)) return paginaIndice(alvo, indice);
  let o;
  try { o = await carregar(`dados/obras/${uf}.json`); } catch { return paginaIndice(alvo, []); }
  const nome = UFS[uf] || uf;
  document.title = `Obras paralisadas e inacabadas: ${nome} | Minha Bancada`;
  const linhas = SITUACOES.map((s) => `<tr><td>${esc(s)}</td><td>${numeroBr(o.totais[s] || 0)}</td></tr>`).join("");
  alvo.innerHTML = `
    <section class="abertura"><h1>Obras: ${esc(nome)}</h1>
      <p>Obras e projetos de investimento do cadastro federal que têm ${esc(nome)} como UF principal. <a href="obras.html">Outros estados</a></p>
      <p class="nota-lista">${esc(AVISO)}</p></section>
    <section><h2>Total por situação</h2>
      <div class="rolagem"><table class="tabela"><thead><tr><th>Situação</th><th>Obras</th></tr></thead><tbody>${linhas}</tbody></table></div>
      <p class="nota-lista">Coletado em ${esc(data(o.coletadoEm))}.</p></section>
    <section><h2>Paralisadas e inacabadas</h2>
      <div class="filtros dois"><label class="campo">Nome, órgão ou executor<input id="busca-obras" type="search" autocomplete="off"></label>
        <label class="campo">Situação<select id="situacao-obras"><option value="">Todas</option>${LISTADAS.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("")}</select></label></div>
      <p class="contagem" id="contagem-obras" aria-live="polite"></p><div id="lista-obras"></div>
      ${fontes(LISTADAS.map((s) => [`Consulta da API: ${s.toLowerCase()}s`, urlFonte(uf, s)]))}</section>`;
  const busca = /** @type {HTMLInputElement} */ ($("#busca-obras")), situacao = /** @type {HTMLSelectElement} */ ($("#situacao-obras"));
  const desenhar = () => {
    const f = filtrar(o.itens, busca.value, situacao.value);
    $("#contagem-obras").textContent = `${numeroBr(f.length)} de ${numeroBr(o.itens.length)} obras`;
    listaPaginada($("#lista-obras"), f, itemObra, 20, "Nenhuma obra paralisada ou inacabada com essa busca.");
  };
  busca.addEventListener("input", desenhar);
  situacao.addEventListener("change", desenhar);
  desenhar();
}
