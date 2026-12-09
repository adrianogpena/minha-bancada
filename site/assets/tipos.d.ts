// Gerado por `python -m gerar.tipos` a partir de nucleo/esquemas; não edite à mão.

export interface Agenda {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  nome?: string | null;
  cargo?: string | null;
  orgao?: string | null;
  data?: string | null;
  descricao?: string | null;
}

export interface Autor {
  nome: string;
  id_fonte?: string | null;
}

export interface Candidatura {
  id: string;
  eleicao: number;
  sequencial: string;
  pessoa?: string | null;
  cargo: string;
  uf?: string | null;
  local?: string | null;
  partido?: string | null;
  federacao?: string | null;
  numero?: number | null;
  resultado?: string | null;
  situacao?: string | null;
  votos?: number | null;
  percentual?: number | null;
  bens?: number | null;
  chapa?: string | null;
  receitas?: number | null;
  despesas?: number | null;
  origens?: Record<string, number> | null;
  custoVoto?: number | null;
}

export interface Coletor {
  chave: string;
  coletor?: string;
  uf?: string | null;
  grupo: string;
  frequencia?: "diaria" | "semanal" | "evento";
  brasil?: boolean;
  prazo_min?: number;
  fontes?: Fonte[];
}

export interface Contrato {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  orgao?: string | null;
  tipo: "contrato" | "ata" | "licitacao" | "dispensa";
  numero?: string | null;
  objeto?: string | null;
  fornecedor?: string | null;
  documento?: string | null;
  valor?: number | null;
  inicio?: string | null;
  fim?: string | null;
}

export interface Despesa {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  casa: string;
  tipo: "verba" | "diaria" | "remuneracao" | "cota" | "gabinete" | "outro";
  parlamentar?: string | null;
  nome?: string | null;
  mes?: number | null;
  data?: string | null;
  valor?: number | null;
  categoria?: string | null;
  fornecedor?: string | null;
  documento?: string | null;
}

export interface DiaEventos {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  data?: string | null;
  coleta_em?: string | null;
  coleta_anterior?: string | null;
  antes?: string | null;
  depois?: string | null;
  locais?: Record<string, string>;
  cobertura?: Record<string, Record<string, unknown>>;
}

export interface Disputa {
  id?: string | null;
  cargo: string;
  local?: string | null;
  uf?: string | null;
  vagas?: number | null;
  turnos?: unknown;
  totalVotosPartidos?: number | null;
  partidos?: Record<string, unknown[]> | null;
  coligacoes?: Record<string, unknown>[] | null;
}

export interface Emenda {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  autor?: string | null;
  numero?: string | null;
  valor_empenhado?: number | null;
  valor_pago?: number | null;
  funcao?: string | null;
  localidade?: string | null;
}

export interface Evento {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  data?: string | null;
  tipo: string;
  local: string;
  titulo: string;
  uf?: string | null;
  pessoa?: string | null;
  politicos?: Record<string, unknown>[];
  texto?: string | null;
  mudanca?: unknown[] | null;
  resumo?: string | null;
  data_do_ato?: string | null;
  aproximada?: boolean;
  fontes?: string[][];
  relevancia?: number | null;
  quantidade?: number | null;
  titulos?: string[] | null;
  ordem?: number;
}

export interface Fonte {
  id: string;
  nome: string;
  host: string;
  tipo: "REST" | "SAPL" | "CKAN" | "eloweb" | "Scriptcase" | "SUAP" | "PNCP" | "HTML" | "PDF" | "CSV" | "ZIP";
  endpoints?: string[];
  entidades?: string[];
  conexoes?: number;
  pausa?: number;
  situacao?: "ativa" | "instavel" | "fora" | "bloqueada";
  detalhe?: string;
}

export interface Fornecedor {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  id?: string | null;
  documento?: string | null;
  nome?: string | null;
  nome_chave?: string | null;
}

export interface Lei {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  nome?: string | null;
  orgao?: string | null;
  data?: string | null;
  valor?: number | null;
}

export interface Mandato {
  id: string;
  pessoa?: string | null;
  cargo: string;
  uf?: string | null;
  municipio?: string | null;
  inicio?: string | null;
  fim?: string | null;
  condicao?: string | null;
  eleicao?: number | null;
  status?: string | null;
  partidoEleicao?: string | null;
  partido?: string | null;
  confirmado?: boolean | null;
  inicioAproximado?: boolean | null;
  mudouPartido?: boolean | null;
  titularDe?: string | null;
  pasta?: string | null;
  semPrazo?: boolean | null;
  fontes?: Record<string, unknown> | null;
}

export interface Ministro {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  nome: string;
  cargo?: string | null;
  orgao?: string | null;
  inicio?: string | null;
  fim?: string | null;
}

export interface MinistroTribunal {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  nome: string;
  cargo?: string | null;
  orgao?: string | null;
  inicio?: string | null;
  fim?: string | null;
}

export interface Norma {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  casa: string;
  tipo?: string | null;
  numero?: string | null;
  data?: string | null;
  ementa?: string | null;
  proposicao?: string | null;
}

export interface Obra {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  nome?: string | null;
  orgao?: string | null;
  data?: string | null;
  valor?: number | null;
}

export interface OrcamentoOrgao {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano: number;
  detalhes?: Record<string, unknown>;
  orgao: string;
  valor?: number | null;
}

export interface Parlamentar {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  casa: string;
  uf?: string | null;
  nome: string;
  nome_civil?: string | null;
  partido?: string | null;
  foto?: string | null;
  situacao?: string | null;
  legislatura?: string | null;
  nascimento?: string | null;
  email?: string | null;
}

export interface Partido {
  id: string;
  sigla: string;
  nome?: string | null;
  numero?: number | null;
  outrasSiglas?: string[] | null;
  sucessor?: string | null;
  atual?: string | null;
  conhecido?: boolean | null;
}

export interface Pauta {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  casa: string;
  data?: string | null;
  hora?: string | null;
  tipo?: string | null;
  orgao?: string | null;
  orgao_nome?: string | null;
  situacao?: string | null;
  titulo?: string | null;
  local?: string | null;
  itens?: Record<string, unknown>[];
  itens_em?: string | null;
}

export interface Pessoa {
  id: string;
  nome: string;
  nascimento?: string | null;
  genero?: string | null;
  nomes?: string[] | null;
  partido?: string | null;
  fontes?: Record<string, unknown> | null;
  ligacao?: unknown;
  semNome?: boolean | null;
}

export interface Presenca {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  parlamentar?: string | null;
  nome?: string | null;
  mes?: number | null;
  data?: string | null;
  sessoes?: number | null;
  presencas?: number | null;
  ausencias?: number | null;
}

export interface Proposicao {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  casa: string;
  tipo?: string | null;
  numero?: string | null;
  ementa?: string | null;
  data?: string | null;
  situacao?: string | null;
  autores?: Autor[];
}

export interface Registro {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
}

export interface Servidor {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  orgao?: string | null;
  matricula?: string | null;
  nome: string;
  cargo?: string | null;
  lotacao?: string | null;
  gabinete_de?: string | null;
  mes?: number | null;
  remuneracao?: number | null;
}

export interface Sessao {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  casa: string;
  data?: string | null;
  tipo?: "pauta" | "ata" | "sessao";
  titulo?: string | null;
}

export interface Tramitacao {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  proposicao: string;
  casa: string;
  data?: string | null;
  orgao?: string | null;
  descricao?: string | null;
  situacao?: string | null;
}

export interface Transferencia {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  origem?: string | null;
  destino?: string | null;
  data?: string | null;
  valor?: number | null;
  finalidade?: string | null;
}

export interface Viagem {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  nome?: string | null;
  cargo?: string | null;
  orgao?: string | null;
  data?: string | null;
  destino?: string | null;
  valor?: number | null;
}

export interface Votacao {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  casa: string;
  data?: string | null;
  descricao?: string | null;
  proposicao?: string | null;
  resultado?: string | null;
}

export interface Voto {
  fonte_id: string;
  id_fonte: string;
  url?: string | null;
  ano?: number | null;
  detalhes?: Record<string, unknown>;
  votacao: string;
  parlamentar?: string | null;
  nome?: string | null;
  voto?: string | null;
  partido?: string | null;
}
