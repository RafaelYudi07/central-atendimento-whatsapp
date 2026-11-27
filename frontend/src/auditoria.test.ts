import { describe, expect, it } from "vitest";
import { consulta } from "./api";
import { ACOES, descrever, limiteDoDia } from "./auditoria";
import type { EventoAuditoria } from "./tipos";

const nomes = new Map([[1, "Gabriela"], [3, "Ana"], [4, "Bruno"]]);
const ev = (acao: string, extra: Partial<EventoAuditoria> = {}): EventoAuditoria => ({
  id: 1, acao, ator_id: 1, ator_nome: "Gabriela", alvo_tipo: null, alvo_id: null, detalhes: {}, ip: null,
  criado_em: "2026-11-26T12:00:00Z", ...extra,
});
const texto = (e: EventoAuditoria) => descrever(e, nomes).texto;

describe("descrever", () => {
  it("usuário pelo nome, não pelo número", () => {
    expect(texto(ev("senha_redefinida", { alvo_tipo: "usuario", alvo_id: "3" }))).toBe("redefiniu a senha de Ana");
    expect(texto(ev("senha_redefinida", { alvo_tipo: "usuario", alvo_id: "99" }))).toBe("redefiniu a senha de usuário nº 99");
  });

  it("alteração de usuário lista o que mudou e destaca desativação", () => {
    const d = descrever(ev("usuario_atualizado", { alvo_tipo: "usuario", alvo_id: "3",
      detalhes: { perfil: ["atendente", "supervisor"], ativo: [true, false] } }), nomes);
    expect(d.texto).toBe("alterou Ana: perfil de atendente para supervisor, desativou a conta");
    expect(d.alerta).toBe(true);
  });

  it("transferência com de, para e motivo, e aponta a conversa", () => {
    const d = descrever(ev("conversa_transferida", { alvo_tipo: "conversa", alvo_id: "12",
      detalhes: { de: 3, para: 4, motivo: "financeiro" } }), nomes);
    expect(d.texto).toBe("transferiu o atendimento nº 12 de Ana para Bruno. Motivo: financeiro");
    expect(d.conversaId).toBe(12);
    expect(d.categoria).toBe("atendimento");
    // quem passa a própria conversa não repete o nome
    expect(texto(ev("conversa_transferida", { ator_id: 3, ator_nome: "Ana", alvo_tipo: "conversa", alvo_id: "12", detalhes: { de: 3, para: 4 } })))
      .toBe("transferiu o atendimento nº 12 para Bruno");
  });

  it("sair da conversa é diferente de tirar alguém", () => {
    const base = { alvo_tipo: "conversa", alvo_id: "5" };
    expect(texto(ev("participante_removido", { ...base, ator_id: 4, detalhes: { usuario_id: 4 } }))).toBe("saiu do atendimento nº 5");
    expect(texto(ev("participante_removido", { ...base, detalhes: { usuario_id: 4 } }))).toBe("tirou Bruno do atendimento nº 5");
  });

  it("modo oculto aparece com destaque: é a leitura que precisa de rastro", () => {
    const oculto = descrever(ev("acompanhamento_iniciado", { alvo_tipo: "conversa", alvo_id: "7", detalhes: { oculto: true } }), nomes);
    expect(oculto.texto).toBe("começou a acompanhar o atendimento nº 7 em modo oculto");
    expect(oculto.alerta).toBe(true);
    expect(descrever(ev("acompanhamento_iniciado", { alvo_tipo: "conversa", alvo_id: "7", detalhes: { oculto: false } }), nomes).alerta).toBe(false);
  });

  it("login falhou diz o motivo sem precisar de quem fez", () => {
    expect(texto(ev("login_falhou", { ator_id: null, detalhes: { email: "ana@x", motivo: "credenciais_invalidas" } })))
      .toBe("tentativa de entrar como ana@x falhou (senha errada)");
    expect(texto(ev("login_falhou", { ator_id: null, detalhes: { email: "ana@x", motivo: "usuario_inativo" } })))
      .toContain("conta desativada");
  });

  it("toda ação do filtro tem frase própria (nenhuma cai no texto cru)", () => {
    for (const [acao] of ACOES) expect(texto(ev(acao, { alvo_tipo: "conversa", alvo_id: "1" }))).not.toBe(acao.replaceAll("_", " "));
  });

  it("ação desconhecida não quebra a tela", () => expect(texto(ev("algo_novo"))).toBe("algo novo"));
});

describe("limiteDoDia", () => {
  it("começo e fim do dia no fuso local", () => {
    const ini = new Date(limiteDoDia("2026-11-26", false)!);
    const fim = new Date(limiteDoDia("2026-11-26", true)!);
    expect([ini.getDate(), ini.getHours(), ini.getMinutes()]).toEqual([26, 0, 0]);
    expect([fim.getDate(), fim.getHours(), fim.getMinutes()]).toEqual([26, 23, 59]);
  });
  it("vazio ou inválido não filtra", () => {
    expect(limiteDoDia("", false)).toBeUndefined();
    expect(limiteDoDia("lixo", true)).toBeUndefined();
  });
});

describe("consulta", () => {
  it("ignora vazios e codifica", () => {
    expect(consulta({ acao: "login", pessoa_id: undefined, alvo_id: "", desde: "2026-01-01T00:00:00.000Z" }))
      .toBe("?acao=login&desde=2026-01-01T00%3A00%3A00.000Z");
    expect(consulta({})).toBe("");
  });
});
