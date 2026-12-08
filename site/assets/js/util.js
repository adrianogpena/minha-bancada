/* Utilidades puras: DOM, escape, URL segura, formatação e carga de JSON. */

/* Só devolve a URL se for http(s) (ou, com aceitaRelativa, um caminho do próprio site); senão "". Barra javascript:, data: etc. */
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

export const $ = (sel, raiz = document) => raiz.querySelector(sel);
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const reais = (n) => (n ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
export const reaisCentavos = (n) => (n ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
export const pct = (a, b) => (b ? Math.round((a / b) * 100) + "%" : "—");
export const data = (iso, longo = false) => {
  if (!iso) return "";
  const d = new Date(iso.slice(0, 10) + "T12:00:00Z");
  return d.toLocaleDateString("pt-BR", longo ? { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" } : { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
};
// Instante com offset (a hora de Brasília salva pelo coletor) mostrado no fuso de quem abre o site; sem offset, cai na data e hora como salvas.
export const dataHora = (iso, longo = false) => {
  const d = iso && new Date(iso);
  if (!d || isNaN(d)) return "";
  const dia = d.toLocaleDateString("pt-BR", longo ? { day: "numeric", month: "long", year: "numeric" } : { day: "2-digit", month: "short", year: "numeric" });
  return `${dia}, ${longo ? "às " : ""}${d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
};
export const semAcento = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
export const param = (nome) => new URLSearchParams(location.search).get(nome);

export async function carregar(caminho) {
  const r = await fetch(caminho, { cache: "no-cache" });
  if (!r.ok) throw new Error(`Não foi possível carregar ${caminho} (${r.status})`);
  return r.json();
}

/* CRC-32 padrão (igual ao zlib.crc32 do Python) do texto em UTF-8: escolhe a fatia dos dados agregados. */
let tabelaCrc;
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
let manifestoFatias;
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
export async function carregarMalha(local, remoto) {
  try { return await carregar(local); } catch { return carregar(remoto); }
}

export const pctBr = (v) => `${v.toFixed(1).replace(".", ",")}%`;

export const numeroBr = (n) => n.toLocaleString("pt-BR");
