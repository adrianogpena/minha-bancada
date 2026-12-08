// @ts-check
/* Sobre os dados: lista das APIs e fontes que o site consulta, com o resultado do último checkup (dados/status_apis.json). */
import { $, esc, carregar, urlSegura } from "./util.js";

/** Entrada de dados/status_apis.json ({nome: entrada}).
 * @typedef {{ url: string, grupo: string, ok: boolean, detalhe?: string, verificadoEm?: string, ultimoOk?: string }} StatusApi */
/** dados/cobertura.json.
 * @typedef {{ estados: string[], capitais?: Record<string, string> }} Cobertura */

const quando = (/** @type {string | undefined} */ iso) => (!iso ? "—" : iso.length === 10 ? new Date(iso + "T12:00:00Z").toLocaleDateString("pt-BR", { dateStyle: "short", timeZone: "UTC" }) : new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" }));
const host = (/** @type {string} */ u) => { try { return new URL(u).hostname; } catch { return u; } };

/** @param {[string, StatusApi]} entrada */
function linha([nome, a]) {
  const link = urlSegura(a.url) ? `<a href="${esc(a.url)}" rel="noopener">${esc(host(a.url))}</a>` : esc(host(a.url));
  const estado = a.ok ? `<span class="estado-api ok">Funcionando</span>` : `<span class="estado-api erro">${a.ultimoOk ? "Fora do ar" : "Nunca funcionou"}</span>`;
  return `<tr><td>${esc(nome)}<br><span class="quando">${esc(a.grupo)}<br>${link}</span></td><td><span>${estado}${a.ok ? "" : `<br><span class="quando">${esc(a.detalhe)}</span>`}</span></td><td>${quando(a.verificadoEm)}</td><td>${a.ultimoOk ? quando(a.ultimoOk) : "nunca"}</td></tr>`;
}

async function cobertura() {
  try {
    const c = /** @type {Cobertura} */ (await carregar("dados/cobertura.json"));
    const capitais = Object.values(c.capitais || {});
    $("#n-assembleias").textContent = `${c.estados.length} Assembleias: ${c.estados.join(", ")}`;
    if (capitais.length) $("#n-capitais").textContent = ` (${capitais.join(", ")})`;
  } catch { /* o texto fixo da página basta */ }
}

export async function paginaSobre() {
  cobertura();
  const alvo = $("#status-apis");
  /** @type {Record<string, StatusApi>} */
  let status;
  try { status = await carregar("dados/status_apis.json"); } catch { alvo.innerHTML = `<p class="quando">O status das APIs ainda não foi gerado.</p>`; return; }
  const ordem = (/** @type {StatusApi} */ a) => (a.ok ? 2 : a.ultimoOk ? 1 : 0);
  const todas = Object.entries(status).sort((x, y) => (ordem(x[1]) - ordem(y[1])) || x[0].localeCompare(y[0], "pt-BR"));
  const fora = todas.filter(([, a]) => !a.ok);
  const tabela = (/** @type {[string, StatusApi][]} */ itens) => `<div class="rolagem"><table class="tabela"><thead><tr><th>API ou fonte</th><th>Status</th><th>Último checkup</th><th>Último funcionamento</th></tr></thead><tbody>${itens.map(linha).join("")}</tbody></table></div>`;
  alvo.innerHTML = `<p>${todas.length - fora.length} de ${todas.length} funcionando no último checkup (${quando(todas.map(([, a]) => a.verificadoEm).sort().pop())}).</p>
    <h3>Todas as APIs e fontes</h3>${tabela(todas)}`;
}
