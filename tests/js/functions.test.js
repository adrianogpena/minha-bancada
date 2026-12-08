const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const carregar = (rel) => import(pathToFileURL(path.join(__dirname, "..", "..", "functions", rel)).href);

function r2(arquivos) {
  const pedidos = [];
  return {
    pedidos,
    async get(chave) {
      pedidos.push(chave);
      if (!(chave in arquivos)) return null;
      return { httpEtag: '"abc"', text: async () => arquivos[chave] };
    },
  };
}

test("dados: serve o objeto do R2 com cabeçalhos e ETag", async () => {
  const { onRequestGet } = await carregar("dados/[[caminho]].js");
  const DADOS = r2({ "dados/p/tse.json": '{"a":1}' });
  const resp = await onRequestGet({ request: new Request("https://x.pages.dev/dados/p/tse.json"), env: { DADOS }, params: { caminho: ["p", "tse.json"] } });
  assert.equal(resp.status, 200);
  assert.equal(resp.headers.get("content-type"), "application/json; charset=utf-8");
  assert.equal(resp.headers.get("cache-control"), "public, max-age=300");
  assert.equal(resp.headers.get("etag"), '"abc"');
  assert.equal(await resp.text(), '{"a":1}');
  assert.deepEqual(DADOS.pedidos, ["dados/p/tse.json"]);
});

test("dados: 304 com If-None-Match igual e 404 quando não existe", async () => {
  const { onRequestGet } = await carregar("dados/[[caminho]].js");
  const DADOS = r2({ "dados/meta.json": "{}" });
  const pedido = (cab) => new Request("https://x.pages.dev/dados/meta.json", { headers: cab });
  const igual = await onRequestGet({ request: pedido({ "If-None-Match": '"abc"' }), env: { DADOS }, params: { caminho: ["meta.json"] } });
  assert.equal(igual.status, 304);
  const falta = await onRequestGet({ request: pedido({}), env: { DADOS }, params: { caminho: ["nada.json"] } });
  assert.equal(falta.status, 404);
  const fuga = await onRequestGet({ request: pedido({}), env: { DADOS }, params: { caminho: ["..", "x"] } });
  assert.equal(fuga.status, 404);
});

test("dados: usa a Cache API e não lê o R2 de novo", async () => {
  const { onRequestGet } = await carregar("dados/[[caminho]].js");
  const guardado = new Map();
  globalThis.caches = {
    default: {
      match: async (req) => { const r = guardado.get(req.url); return r ? r.clone() : undefined; },
      put: async (req, resp) => { guardado.set(req.url, resp); },
    },
  };
  try {
    const DADOS = r2({ "dados/a.json": "[1]" });
    const args = { request: new Request("https://x.pages.dev/dados/a.json"), env: { DADOS }, params: { caminho: ["a.json"] } };
    assert.equal(await (await onRequestGet(args)).text(), "[1]");
    const segunda = await onRequestGet(args);
    assert.equal(await segunda.text(), "[1]");
    assert.equal(segunda.headers.get("etag"), '"abc"');
    assert.equal(DADOS.pedidos.length, 1);
  } finally { delete globalThis.caches; }
});

test("politico: montarCabecalho e metasOg", async () => {
  const { montarCabecalho, metasOg, parametrosValidos } = await carregar("politico.html.js");
  const c = montarCabecalho({ nome: "FULANO DE TAL", urna: "Fulano", cargo: "Deputado Federal", partido: "ABC", uf: "SP", foto: "https://img/x.jpg" }, "https://x.pages.dev/politico.html?f=a&i=1");
  assert.equal(c.titulo, "Fulano, Deputado Federal | Minha Bancada");
  assert.match(c.descricao, /^Deputado Federal, São Paulo \(ABC\/SP\)\./);
  assert.equal(c.imagem, "https://img/x.jpg");
  const metas = metasOg(c);
  assert.match(metas, /og:title" content="Fulano, Deputado Federal/);
  assert.match(metas, /og:image" content="https:\/\/img\/x.jpg"/);
  assert.match(metas, /og:url" content="https:\/\/x.pages.dev\/politico.html\?f=a&amp;i=1"/);
  const semFoto = montarCabecalho({ nome: "Ana", cargo: "Prefeito", municipio: "Rio", uf: "RJ" }, "u");
  assert.equal(semFoto.imagem, null);
  assert.doesNotMatch(metasOg(semFoto), /og:image/);
  assert.equal(parametrosValidos("tse/ac", "5"), true);
  assert.equal(parametrosValidos("../x", "5"), false);
  assert.equal(parametrosValidos("tse", "_disputas"), false);
  assert.equal(parametrosValidos("tse", null), false);
});

function falsoRewriter() {
  const regras = [];
  class HTMLRewriter {
    on(seletor, manipulador) { regras.push([seletor, manipulador]); return this; }
    transform(resp) { resp.regras = regras; return resp; }
  }
  return { HTMLRewriter, regras };
}

test("politico: sem ficha devolve a página sem mudança; com ficha reescreve o head", async () => {
  const { onRequestGet } = await carregar("politico.html.js");
  const { HTMLRewriter, regras } = falsoRewriter();
  globalThis.HTMLRewriter = HTMLRewriter;
  try {
    const html = "<html><head><title>Político</title></head></html>";
    const ASSETS = { fetch: async () => new Response(html, { headers: { "content-type": "text/html" } }) };
    const DADOS = r2({ "dados/p/tse.json": JSON.stringify({ 7: { nome: "Beto", cargo: "Senador", partido: "XYZ", uf: "MG" } }) });
    const env = { ASSETS, DADOS };

    const semId = await onRequestGet({ request: new Request("https://x.pages.dev/politico.html"), env });
    assert.equal(await semId.text(), html);
    assert.equal(DADOS.pedidos.length, 0);

    const inexistente = await onRequestGet({ request: new Request("https://x.pages.dev/politico.html?f=tse&i=99"), env });
    assert.equal(await inexistente.text(), html);
    assert.equal(regras.length, 0);

    const ok = await onRequestGet({ request: new Request("https://x.pages.dev/politico.html?f=tse&i=7"), env });
    assert.deepEqual(ok.regras.map((r) => r[0]), ["title", 'meta[name="description"]', "head"]);
    const guardado = {};
    const elemento = { setInnerContent: (t) => { guardado.titulo = t; }, setAttribute: (n, v) => { guardado[n] = v; }, append: (h, o) => { guardado.head = h; guardado.html = o.html; } };
    for (const [, m] of ok.regras) m.element(elemento);
    assert.equal(guardado.titulo, "Beto, Senador | Minha Bancada");
    assert.match(guardado.content, /^Senador, Minas Gerais \(XYZ\/MG\)/);
    assert.match(guardado.head, /og:title/);
    assert.equal(guardado.html, true);
  } finally { delete globalThis.HTMLRewriter; }
});

test("politico: segue o redirecionamento do ASSETS para /politico", async () => {
  const { onRequestGet } = await carregar("politico.html.js");
  const pedidos = [];
  const ASSETS = {
    fetch: async (req) => {
      pedidos.push(new URL(req.url).pathname);
      if (pedidos.length === 1) return new Response(null, { status: 308, headers: { location: "/politico" } });
      return new Response("<head></head>", { status: 200 });
    },
  };
  const resp = await onRequestGet({ request: new Request("https://x.pages.dev/politico.html"), env: { ASSETS, DADOS: r2({}) } });
  assert.equal(await resp.text(), "<head></head>");
  assert.deepEqual(pedidos, ["/politico.html", "/politico"]);
});
