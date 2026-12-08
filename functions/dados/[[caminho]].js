/* Serve dados/<caminho> do bucket R2 (binding DADOS), com cache de borda e ETag. */
const CABECALHOS = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "public, max-age=300",
};

export function caminhoDoObjeto(parametro) {
  const partes = Array.isArray(parametro) ? parametro : [parametro];
  const caminho = partes.filter(Boolean).join("/");
  if (!caminho || caminho.split("/").some((p) => p === ".." || p === ".")) return null;
  return "dados/" + caminho;
}

export function respostaDe(etag, cabecalhoCondicional, corpo) {
  const cabecalhos = { ...CABECALHOS };
  if (etag) cabecalhos.etag = etag;
  const mesmo = etag && cabecalhoCondicional && cabecalhoCondicional.split(",").some((e) => e.trim().replace(/^W\//, "") === etag);
  if (mesmo) return new Response(null, { status: 304, headers: cabecalhos });
  return new Response(corpo, { status: 200, headers: cabecalhos });
}

export async function onRequestGet({ request, env, params, waitUntil }) {
  const chave = caminhoDoObjeto(params.caminho);
  if (!chave) return new Response("Não encontrado", { status: 404 });
  const condicional = request.headers.get("If-None-Match");

  const cache = typeof caches !== "undefined" ? caches.default : null;
  const chaveCache = new Request(new URL(request.url).origin + "/" + chave, { method: "GET" });
  if (cache) {
    const guardada = await cache.match(chaveCache);
    if (guardada) return respostaDe(guardada.headers.get("etag"), condicional, guardada.body);
  }

  const objeto = await env.DADOS.get(chave);
  if (!objeto) return new Response("Não encontrado", { status: 404 });
  const etag = objeto.httpEtag || (objeto.etag ? `"${objeto.etag}"` : null);
  const texto = await objeto.text();

  if (cache) {
    const paraGuardar = new Response(texto, { headers: { ...CABECALHOS, ...(etag ? { etag } : {}) } });
    const tarefa = cache.put(chaveCache, paraGuardar);
    if (waitUntil) waitUntil(tarefa); else await tarefa;
  }
  return respostaDe(etag, condicional, texto);
}
