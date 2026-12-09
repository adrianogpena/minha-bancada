import test from "node:test";
import assert from "node:assert/strict";
import { diasDoMes, somarMes, hojeBrasil, filtrarEvento } from "../../site/assets/js/calendario.js";

const quem = (casa, id) => ({ "c:1": { nome: "Ana Souza", uf: "SP", partido: "X" }, "c:2": { nome: "Beto Lima", uf: "BA", partido: "Y" } }[`${casa}:${id}`]);
const evento = { id: "1", c: "c", d: "2026-12-10", o: "CCJC", i: [{ r: "PL 1/2026", k: "c-9", e: "Sobre saúde", au: ["1"] }, { r: "PL 2/2026", k: "c-8", e: "Sobre escolas", au: ["2"] }] };

test("grade do mês começa no dia da semana do dia 1", () => {
  const d = diasDoMes("2026-12");
  assert.equal(d.filter((x) => x === null).length, 2);
  assert.equal(d.at(-1), "2026-12-31");
  assert.equal(d.length, 33);
});

test("somarMes passa de ano", () => {
  assert.equal(somarMes("2026-12", 1), "2027-01");
  assert.equal(somarMes("2026-01", -1), "2025-12");
});

test("hoje no fuso de Brasília, não UTC", () => {
  assert.equal(hojeBrasil(new Date("2026-12-10T01:30:00Z")), "2026-12-09");
});

test("filtro de estado deixa só os itens com autor do estado", () => {
  const r = filtrarEvento(evento, { casa: "", uf: "BA", busca: "" }, quem);
  assert.deepEqual(r.i.map((i) => i.r), ["PL 2/2026"]);
  assert.equal(filtrarEvento(evento, { casa: "", uf: "RS", busca: "" }, quem), null);
});

test("busca acha por ementa e por nome do autor, sem acento", () => {
  assert.deepEqual(filtrarEvento(evento, { casa: "", uf: "", busca: "SAUDE" }, quem).i.map((i) => i.r), ["PL 1/2026"]);
  assert.deepEqual(filtrarEvento(evento, { casa: "", uf: "", busca: "beto" }, quem).i.map((i) => i.r), ["PL 2/2026"]);
});

test("filtro de casa esconde a outra casa", () => {
  assert.equal(filtrarEvento(evento, { casa: "s", uf: "", busca: "" }, quem), null);
});

test("evento sem itens aparece sem filtro e some com filtro de estado", () => {
  const vazio = { id: "2", c: "s", d: "2026-12-10", o: "CAS", i: [] };
  assert.ok(filtrarEvento(vazio, { casa: "", uf: "", busca: "" }, quem));
  assert.equal(filtrarEvento(vazio, { casa: "", uf: "SP", busca: "" }, quem), null);
});

test("feriado nacional de data fixa traz a lei", async () => {
  const { feriadoDoDia } = await import("../../site/assets/js/calendario.js");
  assert.equal(feriadoDoDia("2026-04-21").nome, "Tiradentes");
  assert.equal(feriadoDoDia("2026-11-20").lei, "Lei 14.759/2023");
  assert.equal(feriadoDoDia("2026-12-09"), null);
});

test("recesso: 18 a 31 de julho e 23 de dezembro a 1º de fevereiro", async () => {
  const { emRecesso } = await import("../../site/assets/js/calendario.js");
  for (const d of ["2026-07-18", "2026-07-31", "2026-12-23", "2027-01-15", "2027-02-01"]) assert.equal(emRecesso(d), true, d);
  for (const d of ["2026-07-17", "2026-08-01", "2026-12-22", "2027-02-02"]) assert.equal(emRecesso(d), false, d);
});

test("só a sessão deliberativa do Plenário da Câmara conta como Plenário", async () => {
  const { ehPlenarioDeliberativo } = await import("../../site/assets/js/calendario.js");
  assert.equal(ehPlenarioDeliberativo({ id: "1", c: "c", d: "2026-12-09", o: "PLEN", t: "Sessão Deliberativa" }), true);
  assert.equal(ehPlenarioDeliberativo({ id: "2", c: "c", d: "2026-12-09", o: "PLEN", t: "Sessão Não Deliberativa Solene" }), false);
  assert.equal(ehPlenarioDeliberativo({ id: "3", c: "c", d: "2026-12-09", o: "CCJC", t: "Sessão Deliberativa" }), false);
});
