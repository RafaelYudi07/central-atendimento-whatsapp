import type { Contato, Conversa, Mensagem, Usuario } from "./tipos";

/** Junta mensagens sem repetir (a mesma pode chegar pela resposta do envio e pelo tempo real). */
export function juntar(atuais: Mensagem[], novas: Mensagem[]): Mensagem[] {
  const mapa = new Map(atuais.map((m) => [m.id, m]));
  for (const m of novas) mapa.set(m.id, m);
  return [...mapa.values()].sort((a, b) => a.id - b.id);
}

export function telefone(t: string | null): string {
  const m = t?.match(/^55(\d{2})(\d{4,5})(\d{4})$/);
  return m ? `+55 (${m[1]}) ${m[2]}-${m[3]}` : t ? `+${t}` : "Número não informado";
}

export const nomeDe = (c: Contato) => c.nome ?? telefone(c.telefone);

export function iniciais(nome: string): string {
  const p = nome.split(/\s+/).filter((x) => /^\p{L}/u.test(x));
  return ((p[0]?.[0] ?? "#") + (p.length > 1 ? (p[p.length - 1]?.[0] ?? "") : "")).toUpperCase();
}

export function duracao(deIso: string, ateMs: number): string {
  const min = Math.max(0, Math.floor((ateMs - Date.parse(deIso)) / 60000));
  if (min < 1) return "agora";
  if (min < 60) return `${min} min`;
  if (min < 1440) return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
  return `${Math.floor(min / 1440)} d`;
}

/** Quanto mais o cliente espera na fila, mais quente fica o aviso. */
export function urgencia(deIso: string, agoraMs: number): "calma" | "atencao" | "critica" {
  const min = (agoraMs - Date.parse(deIso)) / 60000;
  return min >= 15 ? "critica" : min >= 5 ? "atencao" : "calma";
}

export const hora = (iso: string) =>
  new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });

export const dia = (iso: string) =>
  new Date(iso).toLocaleDateString("pt-BR", { day: "2-digit", month: "long", year: "numeric" });

export function horaOuDia(iso: string, agoraMs: number): string {
  const d = new Date(iso);
  return d.toDateString() === new Date(agoraMs).toDateString() ? hora(iso)
    : d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
}

/** "Hoje" e "Ontem" no lugar da data, como em qualquer mensageiro. */
export function diaCurto(iso: string, agoraMs: number): string {
  const d = new Date(iso).toDateString();
  if (d === new Date(agoraMs).toDateString()) return "Hoje";
  const ontem = new Date(agoraMs); ontem.setDate(ontem.getDate() - 1);
  return d === ontem.toDateString() ? "Ontem" : dia(iso);
}

/** Cor do avatar: sempre a mesma para a mesma pessoa. */
export const matiz = (chave: number) => (chave * 137) % 360;

const semAcento = (t: string) => t.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export function combina(c: Conversa, busca: string): boolean {
  const b = semAcento(busca.trim());
  if (!b) return true;
  const digitos = b.replace(/\D/g, "");
  const ehNumero = digitos !== "" && /^[\d\s()+-]+$/.test(b);
  return (ehNumero && (c.contato.telefone ?? "").includes(digitos))
    || [c.contato.nome, c.ultima_mensagem, c.responsavel?.nome].some((t) => !!t && semAcento(t).includes(b));
}

/** Junta nomes do jeito que se fala: "Ana", "Ana e Bruno", "Ana, Bruno e Caio". */
export function listar(nomes: string[]): string {
  return nomes.length < 2 ? nomes.join("") : `${nomes.slice(0, -1).join(", ")} e ${nomes[nomes.length - 1]}`;
}

export const primeiroNome = (n: string) => n.split(" ")[0] ?? n;

/** O que esta pessoa pode fazer nesta conversa. A tela só esconde botões; quem garante é o servidor. */
export function permissoes(c: Conversa, eu: Usuario) {
  const chefia = eu.perfil !== "atendente";
  const andamento = c.status === "em_atendimento";
  const responsavel = andamento && c.responsavel?.id === eu.id;
  const participante = andamento && c.participantes.some((p) => p.id === eu.id);
  const dentro = responsavel || participante;
  return {
    chefia, responsavel, participante, dentro,
    anotar: dentro || (andamento && c.meu_acompanhamento === "visivel"),
    transferir: c.status !== "encerrada" && (responsavel || chefia),
    chamar: andamento && (responsavel || chefia),
    entrar: andamento && chefia && !dentro,
    encerrar: c.status !== "encerrada" && (responsavel || chefia),
  };
}
