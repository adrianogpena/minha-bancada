// @ts-check
/* Utilidades puras: DOM, escape, URL segura, formatação e carga de JSON. */

/* Só devolve a URL se for http(s) (ou, com aceitaRelativa, um caminho do próprio site); senão "". Barra javascript:, data: etc. */
/** @param {unknown} u
 * @returns {string} */
export function urlSegura(u, aceitaRelativa = false) {
  const s = String(u ?? "").trim();
  if (!s) return "";
  let x, absoluta = true;
  try { x = new URL(s); } catch {
    absoluta = false;
    try { x = new URL(s, "https://base.invalido/"); } catch { return ""; }
  }
  if (x.protocol !== "http:" && x.protocol !== "https:") return "";
  return absoluta || aceitaRelativa ? s : "";
}

/** Devolve HTMLElement; campo de formulário, link etc. levam cast JSDoc para o tipo certo (HTMLInputElement, HTMLSelectElement...).
 * @type {(sel: string, raiz?: ParentNode) => HTMLElement} */
export const $ = (sel, raiz = document) => raiz.querySelector(sel);
/** @type {(s: unknown) => string} */
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
/** @type {(n: number | null | undefined) => string} */
export const reais = (n) => (n ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
/** @type {(n: number | null | undefined) => string} */
export const reaisCentavos = (n) => (n ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
/** @type {(a: number, b: number) => string} */
export const pct = (a, b) => (b ? Math.round((a / b) * 100) + "%" : "—");
/** @type {(iso: string | null | undefined, longo?: boolean) => string} */
export const data = (iso, longo = false) => {
  if (!iso) return "";
  const d = new Date(iso.slice(0, 10) + "T12:00:00Z");
  return d.toLocaleDateString("pt-BR", longo ? { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" } : { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
};
// Instante com offset (a hora de Brasília salva pelo coletor) mostrado no fuso de quem abre o site; sem offset, cai na data e hora como salvas.
/** @type {(iso: string | null | undefined, longo?: boolean) => string} */
export const dataHora = (iso, longo = false) => {
  const d = iso && new Date(iso);
  if (!d || isNaN(d.getTime())) return "";
  const dia = d.toLocaleDateString("pt-BR", longo ? { day: "numeric", month: "long", year: "numeric" } : { day: "2-digit", month: "short", year: "numeric" });
  return `${dia}, ${longo ? "às " : ""}${d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
};
/** @type {(s: unknown) => string} */
export const semAcento = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
/** @type {(nome: string) => string | null} */
export const param = (nome) => new URLSearchParams(location.search).get(nome);

/** JSON do próprio site (ou de uma URL). O formato é o `T` que quem chama declara num `@typedef` local; sem ele, `any`.
 * @template [T=any]
 * @param {string} caminho
 * @returns {Promise<T>} */
export async function carregar(caminho) {
  const r = await fetch(caminho, { cache: "no-cache" });
  if (!r.ok) throw new Error(`Não foi possível carregar ${caminho} (${r.status})`);
  return r.json();
}

/* CRC-32 padrão (igual ao zlib.crc32 do Python) do texto em UTF-8: escolhe a fatia dos dados agregados. */
/** @type {Uint32Array | undefined} */
let tabelaCrc;
/** @param {unknown} texto
 * @returns {number} */
export function crc32(texto) {
  if (!tabelaCrc) {
    tabelaCrc = new Uint32Array(256);
    for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; tabelaCrc[n] = c >>> 0; }
  }
  let c = 0xFFFFFFFF;
  for (const b of new TextEncoder().encode(String(texto))) c = tabelaCrc[(c ^ b) & 0xFF] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

/* dados/fatias.json ({pasta: N}) lido uma vez; sem o arquivo, nenhuma pasta é fatiada. */
/** @type {Promise<Record<string, number>> | undefined} */
let manifestoFatias;
/** Item `id` de uma pasta de dados (fatiada ou um arquivo por id), com o mesmo `T` de `carregar`.
 * @template [T=any]
 * @param {string} pasta
 * @param {string | number} id
 * @returns {Promise<T>} */
export function carregarItem(pasta, id) {
  manifestoFatias ??= carregar("dados/fatias.json").catch(() => ({}));
  return manifestoFatias.then(async (m) => {
    const n = m[pasta];
    if (!n) return carregar(`dados/${pasta}/${encodeURIComponent(id)}.json`);
    const fatia = (crc32(id) % n).toString(16).padStart(2, "0");
    const obj = await carregar(`dados/${pasta}/${fatia}.json`);
    if (!obj || !Object.prototype.hasOwnProperty.call(obj, id)) throw new Error(`Não foi possível carregar ${pasta}/${id} (não consta na fatia ${fatia})`);
    return obj[id];
  });
}

/* Malha do mapa: cópia local em geo/ (scripts/atualizar_malhas_mapa.py); se faltar, cai na API do IBGE. */
/** @param {string} local
 * @param {string} remoto
 * @returns {Promise<any>} */
export async function carregarMalha(local, remoto) {
  try { return await carregar(local); } catch { return carregar(remoto); }
}

/** @type {(v: number) => string} */
export const pctBr = (v) => `${v.toFixed(1).replace(".", ",")}%`;

/** @type {(n: number) => string} */
export const numeroBr = (n) => n.toLocaleString("pt-BR");
