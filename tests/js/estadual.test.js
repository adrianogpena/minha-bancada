const test = require("node:test");
const assert = require("node:assert/strict");
const { js } = require("./apoio_dom.js");

globalThis.window = {};
globalThis.MutationObserver = class { observe() {} };
const { resumosEstadual } = js("estadual.js");

const dep = {
  presenca: { periodos: [{ periodo: "2024", presente: 1, ausente: 0, licenca: 0, totalSessoes: 1 }], fonte: "https://exemplo.gov.br/presenca" },
  diarias: { anos: [{ ano: 2024, quantidade: 1, total: 100 }], fonte: "https://exemplo.gov.br/diarias" },
};

test("rótulos do DF usam Câmara Legislativa", () => {
  const html = resumosEstadual(dep, "DF");
  assert.match(html, /Presença em sessões da Câmara Legislativa\./);
  assert.match(html, /Presença \(Câmara\)/);
  assert.match(html, /Diárias \(Câmara\)/);
  assert.doesNotMatch(html, /Assembleia/);
});

test("rótulos das outras UFs seguem com Assembleia", () => {
  const html = resumosEstadual(dep, "MG");
  assert.match(html, /Presença em sessões da Assembleia Legislativa./);
  assert.match(html, /Diárias \(Assembleia\)/);
  assert.doesNotMatch(html, /Câmara/);
});
