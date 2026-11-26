import { describe, expect, it } from "vitest";
import type { Conversa, Mensagem, Usuario } from "./tipos";
import { combina, diaCurto, duracao, iniciais, juntar, listar, permissoes, telefone, urgencia } from "./util";

const m = (id: number, conteudo = "x") => ({ id, conteudo }) as Mensagem;
const T0 = "2026-01-01T12:00:00Z";
const depois = (min: number) => Date.parse(T0) + min * 60000;

describe("juntar", () => {
  it("não repete e mantém a ordem", () =>
    expect(juntar([m(2), m(3)], [m(1), m(3)]).map((x) => x.id)).toEqual([1, 2, 3]));
  it("a versão nova substitui a antiga", () =>
    expect(juntar([m(1, "velha")], [m(1, "nova")])[0]?.conteudo).toBe("nova"));
});

describe("telefone", () => {
  it("formata celular e fixo", () => {
    expect(telefone("5511900000001")).toBe("+55 (11) 90000-0001");
    expect(telefone("551130000001")).toBe("+55 (11) 3000-0001");
  });
  it("estrangeiro e ausente", () => {
    expect(telefone("14155550100")).toBe("+14155550100");
    expect(telefone(null)).toBe("Número não informado");
  });
});

describe("espera na fila", () => {
  it.each([[0, "agora"], [4, "4 min"], [65, "1 h 05"], [3000, "2 d"]])("%i min", (min, txt) =>
    expect(duracao(T0, depois(min))).toBe(txt));
  it.each([[4.9, "calma"], [5, "atencao"], [15, "critica"]])("urgência em %d min", (min, u) =>
    expect(urgencia(T0, depois(min))).toBe(u));
  it("relógio do navegador atrasado não dá tempo negativo", () =>
    expect(duracao(T0, depois(-3))).toBe("agora"));
});

it("iniciais", () => {
  expect(iniciais("Ana Maria Souza")).toBe("AS");
  expect(iniciais("+55 (11) 9")).toBe("#");
});

const conversa = (x: Partial<Conversa> = {}) => ({
  status: "em_atendimento", responsavel: { id: 1, nome: "Ana Lima" }, participantes: [], meu_acompanhamento: null,
  contato: { id: 9, nome: "José Conceição", telefone: "5511900000001" }, ultima_mensagem: "Meu boleto venceu", ...x,
}) as Conversa;
const quem = (id: number, perfil: Usuario["perfil"] = "atendente") => ({ id, nome: "X", email: "x", perfil }) as Usuario;

describe("pesquisa", () => {
  it.each(["jose", "CONCEICAO", "boleto", "ana", "90000-0001", "(11) 9", "  "])("acha %s", (b) =>
    expect(combina(conversa(), b)).toBe(true));
  it.each(["maria", "99999", "boleto 2"])("não acha %s", (b) => expect(combina(conversa(), b)).toBe(false));
  it("não quebra sem nome e sem prévia", () =>
    expect(combina(conversa({ contato: { id: 1, nome: null, telefone: null }, ultima_mensagem: null, responsavel: null }), "x")).toBe(false));
});

describe("permissões na tela", () => {
  it("responsável faz tudo menos entrar", () => expect(permissoes(conversa(), quem(1))).toMatchObject(
    { dentro: true, anotar: true, transferir: true, chamar: true, encerrar: true, entrar: false }));
  it("participante só escreve", () => expect(permissoes(conversa({ participantes: [{ id: 2, nome: "B" }] }), quem(2))).toMatchObject(
    { dentro: true, anotar: true, transferir: false, chamar: false, encerrar: false }));
  it("modo oculto não escreve; visível só anota", () => {
    expect(permissoes(conversa({ meu_acompanhamento: "oculto" }), quem(3, "supervisor"))).toMatchObject({ anotar: false, dentro: false, entrar: true });
    expect(permissoes(conversa({ meu_acompanhamento: "visivel" }), quem(3, "supervisor"))).toMatchObject({ anotar: true, dentro: false });
  });
  it("encerrada: ninguém faz nada", () => {
    const c = conversa({ status: "encerrada", participantes: [{ id: 2, nome: "B" }], meu_acompanhamento: "visivel" });
    for (const u of [quem(1), quem(2), quem(3, "gestor")])
      expect(permissoes(c, u)).toMatchObject({ dentro: false, anotar: false, transferir: false, chamar: false, encerrar: false, entrar: false });
  });
  it("na fila, só a chefia distribui", () => {
    const c = conversa({ status: "aguardando", responsavel: null });
    expect(permissoes(c, quem(1)).transferir).toBe(false);
    expect(permissoes(c, quem(3, "supervisor")).transferir).toBe(true);
  });
});

it("hoje e ontem", () => {
  const agora = new Date(2026, 2, 1, 0, 30).getTime();
  expect(diaCurto(new Date(2026, 2, 1, 0, 1).toISOString(), agora)).toBe("Hoje");
  expect(diaCurto(new Date(2026, 1, 28, 23, 59).toISOString(), agora)).toBe("Ontem");
  expect(diaCurto(new Date(2026, 1, 27).toISOString(), agora)).toContain("27");
});

it("lista de nomes", () => {
  expect([[], ["A"], ["A", "B"], ["A", "B", "C"]].map(listar)).toEqual(["", "A", "A e B", "A, B e C"]);
});
