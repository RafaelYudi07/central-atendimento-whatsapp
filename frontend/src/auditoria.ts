import type { EventoAuditoria } from "./tipos";

export type Categoria = "acesso" | "equipe" | "atendimento" | "supervisao" | "whatsapp" | "auditoria";

/** Ações que aparecem no filtro, na ordem em que fazem sentido para o gestor. */
export const ACOES: [string, string, Categoria][] = [
  ["login", "Entrou no sistema", "acesso"],
  ["logout", "Saiu do sistema", "acesso"],
  ["login_falhou", "Tentativa de entrar falhou", "acesso"],
  ["senha_alterada", "Trocou a própria senha", "acesso"],
  ["senha_redefinida", "Redefiniu a senha de alguém", "acesso"],
  ["sessoes_encerradas", "Desconectou alguém dos aparelhos", "acesso"],
  ["usuario_criado", "Criou usuário", "equipe"],
  ["usuario_atualizado", "Alterou usuário", "equipe"],
  ["conversa_assumida", "Assumiu atendimento", "atendimento"],
  ["conversa_transferida", "Transferiu atendimento", "atendimento"],
  ["conversa_devolvida", "Devolveu para a fila", "atendimento"],
  ["participante_adicionado", "Chamou colega", "atendimento"],
  ["participante_removido", "Tirou colega / saiu", "atendimento"],
  ["conversa_encerrada", "Encerrou atendimento", "atendimento"],
  ["acompanhamento_iniciado", "Começou a acompanhar", "supervisao"],
  ["acompanhamento_encerrado", "Parou de acompanhar", "supervisao"],
  ["whatsapp_conexao_iniciada", "Conectou o WhatsApp", "whatsapp"],
  ["whatsapp_desconectado", "Desconectou o WhatsApp", "whatsapp"],
  ["auditoria_exportada", "Exportou a auditoria", "auditoria"],
];

const CATEGORIA = new Map(ACOES.map(([acao, , cat]) => [acao, cat]));
const PERFIL: Record<string, string> = { atendente: "atendente", supervisor: "supervisor", gestor: "gestor" };

export interface Descricao { texto: string; categoria: Categoria; conversaId: number | null; alerta: boolean }

/** Transforma o registro cru numa frase. "Quem" fica fora: a tela mostra o nome em destaque. */
export function descrever(e: EventoAuditoria, nomes: Map<number, string>): Descricao {
  const d = e.detalhes as Record<string, any>;
  const pessoa = (id: unknown) => (typeof id === "number" && nomes.get(id)) || (id != null ? `usuário nº ${id}` : "alguém");
  const alvo = e.alvo_tipo === "usuario" ? pessoa(Number(e.alvo_id)) : "";
  const conversaId = e.alvo_tipo === "conversa" && e.alvo_id ? Number(e.alvo_id) : null;
  const n = `o atendimento nº ${e.alvo_id}`;
  const modo = d.oculto ? "em modo oculto" : "de forma visível";
  let alerta = false;
  let texto: string;

  switch (e.acao) {
    case "login": texto = "entrou no sistema"; break;
    case "logout": texto = "saiu do sistema"; break;
    case "login_falhou":
      alerta = true;
      texto = `tentativa de entrar como ${d.email ?? alvo} falhou${d.motivo === "usuario_inativo" ? " (conta desativada)" : " (senha errada)"}`;
      break;
    case "senha_alterada": texto = "trocou a própria senha"; break;
    case "senha_redefinida": texto = `redefiniu a senha de ${alvo}`; break;
    case "sessoes_encerradas":
      texto = `desconectou ${alvo} de todos os aparelhos${d.quantidade ? ` (${d.quantidade} ${d.quantidade === 1 ? "sessão" : "sessões"})` : ""}`;
      break;
    case "usuario_criado": texto = `criou o usuário ${alvo} (${d.email ?? "?"}, ${PERFIL[d.perfil] ?? d.perfil})`; break;
    case "usuario_atualizado": {
      const partes: string[] = [];
      if (d.nome) partes.push(`nome de "${d.nome[0]}" para "${d.nome[1]}"`);
      if (d.perfil) partes.push(`perfil de ${d.perfil[0]} para ${d.perfil[1]}`);
      if (d.ativo) partes.push(d.ativo[1] ? "reativou a conta" : "desativou a conta");
      alerta = !!d.ativo && !d.ativo[1];
      texto = `alterou ${alvo}${partes.length ? `: ${partes.join(", ")}` : ""}`;
      break;
    }
    case "conversa_assumida": texto = `assumiu ${n}`; break;
    case "conversa_encerrada": texto = `encerrou ${n}`; break;
    case "conversa_transferida":
      texto = `transferiu ${n}${d.de && d.de !== e.ator_id ? ` de ${pessoa(d.de)}` : ""} para ${pessoa(d.para)}`;
      break;
    case "conversa_devolvida": texto = `devolveu ${n} para a fila`; break;
    case "participante_adicionado": texto = `chamou ${pessoa(d.usuario_id)} para ${n}`; break;
    case "participante_removido":
      texto = d.usuario_id === e.ator_id ? `saiu do atendimento nº ${e.alvo_id}`
        : `tirou ${pessoa(d.usuario_id)} do atendimento nº ${e.alvo_id}`;
      break;
    case "acompanhamento_iniciado": alerta = !!d.oculto; texto = `começou a acompanhar ${n} ${modo}`; break;
    case "acompanhamento_encerrado": texto = `parou de acompanhar ${n} (estava ${d.oculto ? "oculto" : "visível"})`; break;
    case "whatsapp_conexao_iniciada": texto = "gerou o QR Code para conectar o WhatsApp"; break;
    case "whatsapp_desconectado": alerta = true; texto = "desconectou o WhatsApp da empresa"; break;
    case "auditoria_exportada": texto = `exportou a auditoria (${d.linhas ?? 0} linhas)`; break;
    default: texto = e.acao.replaceAll("_", " ");
  }
  if (typeof d.motivo === "string" && d.motivo && e.acao.startsWith("conversa_")) texto += `. Motivo: ${d.motivo}`;
  return { texto, categoria: CATEGORIA.get(e.acao) ?? "auditoria", conversaId, alerta };
}

/** "2026-11-26" (campo date) vira o começo ou o fim daquele dia no fuso de quem está vendo. */
export function limiteDoDia(data: string, fim: boolean): string | undefined {
  if (!data) return undefined;
  const d = new Date(`${data}T${fim ? "23:59:59.999" : "00:00:00"}`);
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString();
}
