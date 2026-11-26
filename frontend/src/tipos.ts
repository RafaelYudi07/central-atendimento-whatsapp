export type Perfil = "atendente" | "supervisor" | "gestor";
export type StatusConversa = "aguardando" | "em_atendimento" | "encerrada";

export interface Usuario { id: number; nome: string; email: string; perfil: Perfil }

export interface Contato { id: number; nome: string | null; telefone: string | null }

export interface Pessoa { id: number; nome: string }

export interface Colega extends Pessoa { perfil: Perfil; online: boolean; em_atendimento: number }

export interface Conversa {
  id: number;
  status: StatusConversa;
  contato: Contato;
  responsavel: Pessoa | null;
  aberta_em: string;
  na_fila_desde: string;
  assumida_em: string | null;
  primeira_resposta_em: string | null;
  encerrada_em: string | null;
  ultima_mensagem_em: string;
  ultima_mensagem: string | null;
  ultima_direcao: "entrada" | "saida" | null;
  sem_resposta: number;
  participantes: Pessoa[];
  acompanhantes: Pessoa[];
  meu_acompanhamento: "visivel" | "oculto" | null;
  pode_ler: boolean;
}

export interface Mensagem {
  id: number;
  conversa_id: number;
  tipo: "texto" | "nota" | "sistema";
  direcao: "entrada" | "saida" | null;
  autor_id: number | null;
  autor_nome: string | null;
  conteudo: string;
  status: "recebida" | "enviada" | "entregue" | "lida" | "falhou" | null;
  criado_em: string;
}

export type Evento =
  | { tipo: "pronto" }
  | { tipo: "perfil" }
  | { tipo: "conversa"; evento: string; conversa_id: number };
