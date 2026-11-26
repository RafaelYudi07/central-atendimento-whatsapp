import type { Colega, Contato, Conversa, Mensagem, StatusConversa, Usuario } from "./tipos";

export class ApiErro extends Error {
  constructor(public status: number, mensagem: string) { super(mensagem); }
}

/** Avisado quando o servidor diz que a sessão não vale mais. */
export const sessao = { aoPerder: () => {} };

async function chamar<T>(caminho: string, metodo = "GET", corpo?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api${caminho}`, {
      method: metodo,
      headers: corpo === undefined ? undefined : { "Content-Type": "application/json" },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
    });
  } catch {
    throw new ApiErro(0, "Sem conexão com o servidor. Confira sua internet e tente de novo.");
  }
  if (r.ok) return (r.status === 204 ? undefined : await r.json()) as T;
  if (r.status === 401 && caminho !== "/auth/login") sessao.aoPerder();
  const detalhe = (await r.json().catch(() => null))?.detail;
  const mensagem = typeof detalhe === "string" ? detalhe
    : r.status === 422 ? "Confira os dados preenchidos." : "Algo deu errado no servidor. Tente de novo.";
  throw new ApiErro(r.status, mensagem);
}

export const api = {
  config: () => chamar<{ simulador: boolean }>("/config"),
  eu: () => chamar<Usuario>("/auth/me"),
  entrar: (email: string, senha: string) => chamar<Usuario>("/auth/login", "POST", { email, senha }),
  sair: () => chamar<void>("/auth/logout", "POST"),
  conversas: (status: StatusConversa) => chamar<Conversa[]>(`/conversas?status=${status}&limite=200`),
  conversa: (id: number) => chamar<Conversa>(`/conversas/${id}`),
  mensagens: (id: number, antesDe?: number) =>
    chamar<Mensagem[]>(`/conversas/${id}/mensagens?limite=50${antesDe ? `&antes_de_id=${antesDe}` : ""}`),
  assumir: (id: number) => chamar<Conversa>(`/conversas/${id}/assumir`, "POST"),
  responder: (id: number, texto: string) => chamar<Mensagem>(`/conversas/${id}/mensagens`, "POST", { texto }),
  encerrar: (id: number) => chamar<Conversa>(`/conversas/${id}/encerrar`, "POST"),
  equipe: () => chamar<Colega[]>("/usuarios/equipe"),
  anotar: (id: number, texto: string) => chamar<Mensagem>(`/conversas/${id}/notas`, "POST", { texto }),
  transferir: (id: number, para: number | null, motivo: string, continuar: boolean) =>
    chamar<void>(`/conversas/${id}/transferir`, "POST", { para_usuario_id: para, motivo, continuar }),
  chamarColega: (id: number, usuario: number) =>
    chamar<void>(`/conversas/${id}/participantes`, "POST", { usuario_id: usuario }),
  tirarColega: (id: number, usuario: number) => chamar<void>(`/conversas/${id}/participantes/${usuario}`, "DELETE"),
  acompanhar: (id: number, oculto: boolean) => chamar<void>(`/conversas/${id}/acompanhar`, "POST", { oculto }),
  pararDeAcompanhar: (id: number) => chamar<void>(`/conversas/${id}/acompanhar`, "DELETE"),
  simContatos: () => chamar<Contato[]>("/simulador/contatos"),
  simMensagens: (tel: string) => chamar<Mensagem[]>(`/simulador/contatos/${tel}/mensagens`),
  simLidas: (tel: string) => chamar<void>(`/simulador/contatos/${tel}/lidas`, "POST"),
  simEscrever: (telefone: string, nome: string | null, texto: string) =>
    chamar<{ conversa_id: number }>("/simulador/mensagens", "POST", { telefone, nome, texto }),
};
