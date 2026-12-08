/* Prévia de link do político: reescreve o <head> da página estática com título e og: da ficha.
   A ficha fica em dados/p/<f>.json ({id: ficha}); a página usa ?f=<f>&i=<id> (site/assets/js/politico.js). */
const UFS = { AC: "Acre", AL: "Alagoas", AP: "Amapá", AM: "Amazonas", BA: "Bahia", CE: "Ceará", DF: "Distrito Federal",
  ES: "Espírito Santo", GO: "Goiás", MA: "Maranhão", MT: "Mato Grosso", MS: "Mato Grosso do Sul", MG: "Minas Gerais", PA: "Pará",
  PB: "Paraíba", PR: "Paraná", PE: "Pernambuco", PI: "Piauí", RJ: "Rio de Janeiro", RN: "Rio Grande do Norte", RS: "Rio Grande do Sul",
  RO: "Rondônia", RR: "Roraima", SC: "Santa Catarina", SP: "São Paulo", SE: "Sergipe", TO: "Tocantins" };

export function parametrosValidos(f, i) {
  if (!f || !i || !/^[\w/-]+$/.test(f) || f.includes("..") || i === "_disputas") return false;
  return true;
}

export function montarCabecalho(ficha, url) {
  const nome = ficha.urna || ficha.nome;
  const local = ficha.municipio ? `${ficha.municipio} (${ficha.uf})` : ficha.uf === "BR" ? "Brasil" : UFS[ficha.uf] || ficha.uf || "";
  const partido = ficha.partido ? ` (${ficha.partido}${ficha.uf && ficha.uf !== "BR" ? "/" + ficha.uf : ""})` : "";
  const titulo = `${nome}, ${ficha.cargo} | Minha Bancada`;
  const descricao = `${ficha.cargo}${local ? ", " + local : ""}${partido}. Ficha, bens declarados e dados públicos com a fonte de cada informação.`;
  const imagem = /^https:\/\//.test(ficha.foto || "") ? ficha.foto : null;
  return { titulo, descricao, url, imagem };
}

export function metasOg(c) {
  const meta = (p, v) => `<meta property="${p}" content="${escapar(v)}">`;
  return [meta("og:type", "profile"), meta("og:site_name", "Minha Bancada"), meta("og:title", c.titulo), meta("og:description", c.descricao), meta("og:url", c.url), ...(c.imagem ? [meta("og:image", c.imagem)] : [])].join("\n");
}

export function escapar(s) {
  return String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

async function paginaEstatica(request, env) {
  let resposta = await env.ASSETS.fetch(request);
  if (resposta.status >= 300 && resposta.status < 400) {
    const destino = new URL(resposta.headers.get("location"), request.url);
    resposta = await env.ASSETS.fetch(new Request(destino, request));
  }
  return resposta;
}

async function lerFicha(env, f, i) {
  const objeto = await env.DADOS.get(`dados/p/${f}.json`);
  if (!objeto) return null;
  const fichas = JSON.parse(await objeto.text());
  const ficha = fichas[i];
  return ficha && typeof ficha === "object" ? ficha : null;
}

export async function onRequestGet({ request, env }) {
  const url = new URL(request.url);
  const pagina = await paginaEstatica(request, env);
  const f = url.searchParams.get("f"), i = url.searchParams.get("i");
  if (!pagina.ok || !parametrosValidos(f, i)) return pagina;

  let ficha;
  try { ficha = await lerFicha(env, f, i); } catch { return pagina; }
  if (!ficha || !(ficha.urna || ficha.nome)) return pagina;

  const c = montarCabecalho(ficha, url.href);
  return new HTMLRewriter()
    .on("title", { element(e) { e.setInnerContent(c.titulo); } })
    .on('meta[name="description"]', { element(e) { e.setAttribute("content", c.descricao); } })
    .on("head", { element(e) { e.append(metasOg(c), { html: true }); } })
    .transform(pagina);
}
