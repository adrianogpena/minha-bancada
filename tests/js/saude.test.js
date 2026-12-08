const test = require("node:test");
const assert = require("node:assert/strict");
const { js } = require("./apoio_dom.js");

globalThis.window = {};
globalThis.MutationObserver = class { observe() {} };
const { problemas, filtrar, tabela } = js("saude.js");

const base = { uf: null, grupo: "estaduais", brasil: false, frequencia: "diaria", coletor: true, ultima_leitura: "2026-12-07", duracao_s: 75, registros: { despesas: 1200 }, avisos: [], etapas_falhas: [] };
const fonte = (situacao) => ({ id: `x.${situacao}`, host: `${situacao}.gov.br`, tipo: "REST", situacao, link: `https://${situacao}.gov.br/` });
const emDia = { ...base, chave: "estaduais-mg", uf: "MG", fontes: [fonte("ativa")] };
const atrasado = { ...base, chave: "estaduais-ba", uf: "BA", ultima_leitura: "2026-12-04", etapas_falhas: ["verbas"], avisos: ["<b>erro</b>"], fontes: [fonte("ativa"), fonte("bloqueada")] };
const HOJE = "2026-12-08";

test("destaca leitura há mais de 2 dias e etapa com falha", () => {
  assert.deepEqual(problemas(emDia, HOJE), []);
  assert.deepEqual(problemas({ ...emDia, ultima_leitura: "2026-12-06" }, HOJE), []);
  assert.deepEqual(problemas(atrasado, HOJE), ["Sem leitura há 4 dias", "Etapa com falha: verbas"]);
  assert.deepEqual(problemas({ ...emDia, ultima_leitura: null }, HOJE), ["Nunca lida"]);
  assert.deepEqual(problemas({ ...emDia, ultima_leitura: null, coletor: false }, HOJE), []);
  assert.deepEqual(problemas({ ...emDia, ultima_leitura: "2026-01-01", frequencia: "evento" }, HOJE), []);
});

test("filtra por estado e por situação", () => {
  const todos = [emDia, atrasado];
  assert.deepEqual(filtrar(todos, { uf: "MG", situacao: "" }, HOJE), [emDia]);
  assert.deepEqual(filtrar(todos, { uf: "", situacao: "atencao" }, HOJE), [atrasado]);
  const bloqueadas = filtrar(todos, { uf: "", situacao: "bloqueada" }, HOJE);
  assert.deepEqual(bloqueadas.map((c) => [c.chave, c.fontes.map((f) => f.situacao)]), [["estaduais-ba", ["bloqueada"]]]);
});

test("tabela mostra leitura, tempo, volume e o link de cada fonte", () => {
  const html = tabela([emDia, atrasado], HOJE);
  assert.match(html, /07\/12\/2026/);
  assert.match(html, /1 min 15 s/);
  assert.match(html, /despesas: 1\.200/);
  assert.match(html, /<a href="https:\/\/bloqueada\.gov\.br\/"/);
  assert.equal(html.match(/class="atencao"/g).length, 1);
  assert.match(html, /&lt;b&gt;erro/);
  assert.match(tabela([], HOJE), /Nenhum coletor/);
});
