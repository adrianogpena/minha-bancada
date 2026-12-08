const test = require("node:test");
const assert = require("node:assert/strict");
const { js } = require("./apoio_dom.js");

const { crc32, carregarItem } = js("util.js");

const pedidos = [];
const arquivos = {
  "dados/fatias.json": { tramitacao: 4 },
  "dados/tramitacao/01.json": { "204554": { eventos: [1] }, "outro": { eventos: [] } },
  "dados/votacao/abc.json": { ok: true },
};
globalThis.fetch = async (url) => {
  pedidos.push(url);
  const corpo = arquivos[url];
  return { ok: corpo !== undefined, status: corpo === undefined ? 404 : 200, json: async () => corpo };
};

test("crc32 igual ao zlib.crc32 do Python", () => {
  assert.equal(crc32("204554"), 2268971277);
  assert.equal(crc32("senado-123"), 2918582061);
  assert.equal(crc32("ação/1"), 1907182502);
  assert.equal(crc32(""), 0);
});

test("carregarItem lê a fatia calculada e devolve o item", async () => {
  assert.equal(2268971277 % 4, 1);
  const item = await carregarItem("tramitacao", "204554");
  assert.deepEqual(item, { eventos: [1] });
  assert.ok(pedidos.includes("dados/tramitacao/01.json"));
});

test("carregarItem lança quando o id não está na fatia", async () => {
  await assert.rejects(() => carregarItem("tramitacao", "204554x"));
});

test("pasta fora do manifesto: um arquivo por id", async () => {
  assert.deepEqual(await carregarItem("votacao", "abc"), { ok: true });
  await assert.rejects(() => carregarItem("votacao", "nao-existe"), /404/);
  assert.equal(pedidos.filter((p) => p === "dados/fatias.json").length, 1);
});
