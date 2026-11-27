import { type Browser, type Page, expect, test } from "@playwright/test";

let contador = Date.now() % 1_000_000;
const novoCliente = () => { const n = ++contador; return { nome: `Cliente ${n}`, tel: `5511${String(n).padStart(9, "9")}` }; };

const paginas: Page[] = [];
const erros: string[] = [];

/** Cada pessoa usa um navegador separado, com os próprios cookies. */
async function entrar(browser: Browser, email: string, tamanho = { width: 1400, height: 860 }, senha = "demo12345"): Promise<Page> {
  const page = await (await browser.newContext({ viewport: tamanho })).newPage();
  paginas.push(page);
  page.on("pageerror", (e) => erros.push(`${email}: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && /Content Security|Uncaught|Warning:/.test(m.text())) erros.push(m.text()); });
  await page.goto("/");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Senha").fill(senha);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await expect(page.getByRole("tab", { name: /^Fila/ })).toBeVisible();
  return page;
}

async function clienteNovoEscreve(page: Page, c: { nome: string; tel: string }, texto: string) {
  await page.getByLabel("Celular de").selectOption("novo");
  await page.getByLabel("Nome do cliente").fill(c.nome);
  await page.getByLabel("Número do cliente").fill(c.tel);
  await clienteEscreve(page, texto);
}

async function clienteEscreve(page: Page, texto: string) {
  await page.getByLabel("Mensagem do cliente").fill(texto);
  await page.locator(".aparelho").getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByLabel("Celular do cliente").getByText(texto, { exact: true })).toBeVisible();
}

const naLista = (p: Page, nome: string) => p.locator(".lista .item", { hasText: nome });
const noChat = (p: Page, texto: string) => p.getByRole("log").getByText(texto, { exact: true });

async function responder(p: Page, texto: string) {
  await p.getByRole("textbox", { name: "Resposta" }).fill(texto);
  await p.getByRole("textbox", { name: "Resposta" }).press("Enter");
  await expect(noChat(p, texto)).toBeVisible();
}

test.afterEach(async () => {
  await Promise.all(paginas.splice(0).map((p) => p.context().close()));
  expect(erros.splice(0)).toEqual([]);
});

test("atendimento completo em tempo real, sem recarregar a página", async ({ browser }) => {
  const c = novoCliente();
  const ana = await entrar(browser, "ana@demo.example");
  const bruno = await entrar(browser, "bruno@demo.example");
  const gestor = await entrar(browser, "gestor@demo.example"); // faz o papel do cliente

  await clienteNovoEscreve(gestor, c, "Meu pedido atrasou");
  await expect(naLista(ana, c.nome)).toBeVisible();
  await expect(naLista(bruno, c.nome)).toBeVisible();
  await expect(ana).toHaveTitle(/^\(\d+\)/);

  await naLista(ana, c.nome).click();
  await expect(noChat(ana, "Meu pedido atrasou")).toBeVisible();
  await ana.getByRole("button", { name: "Assumir conversa" }).click();
  await expect(naLista(bruno, c.nome)).toHaveCount(0); // saiu da fila do colega

  await responder(ana, "Vou verificar!");
  await expect(gestor.getByLabel("Celular do cliente").getByText("Vou verificar!")).toBeVisible();
  await clienteEscreve(gestor, "Obrigada");
  await expect(noChat(ana, "Obrigada")).toBeVisible();

  await gestor.getByRole("tab", { name: "Equipe" }).click();
  await naLista(gestor, c.nome).click();
  await expect(gestor.getByRole("heading", { name: "Conversa com Ana Atendente" })).toBeVisible();

  await ana.getByRole("button", { name: "Encerrar" }).click();
  await ana.getByRole("button", { name: "Sim, encerrar" }).click();
  await expect(ana.getByText("Conversa encerrada.", { exact: false })).toBeVisible();

  await gestor.getByLabel("Celular de").selectOption({ label: c.nome }); // a conversa trancada não abre sozinha
  await clienteEscreve(gestor, "Voltei");
  await ana.getByRole("tab", { name: /^Fila/ }).click();
  await expect(naLista(ana, c.nome)).toBeVisible();
});

test("dois atendentes olhando a mesma conversa: só um assume", async ({ browser }) => {
  const c = novoCliente();
  const ana = await entrar(browser, "ana@demo.example");
  const bruno = await entrar(browser, "bruno@demo.example");
  await clienteNovoEscreve(ana, c, "Alguém?");
  for (const p of [ana, bruno]) await naLista(p, c.nome).click();
  const botoes = [ana, bruno].map((p) => p.getByRole("button", { name: "Assumir conversa" }));
  for (const b of botoes) await expect(b).toBeVisible();

  await Promise.all(botoes.map((b) => b.click()));
  await expect.poll(async () => (await Promise.all([ana, bruno].map((p) => p.getByRole("textbox", { name: "Resposta" }).count())))
    .sort().join()).toBe("0,1");
  // quem perdeu não fica preso numa conversa que não é dele
  await expect.poll(async () => (await Promise.all([ana, bruno].map((p) => p.getByText("Nenhuma conversa aberta").count())))
    .sort().join()).toBe("0,1");
});

test("rascunho sobrevive ao trocar de conversa", async ({ browser }) => {
  const [a, b] = [novoCliente(), novoCliente()];
  const ana = await entrar(browser, "ana@demo.example");
  for (const c of [a, b]) {
    await clienteNovoEscreve(ana, c, `Oi de ${c.nome}`);
    await ana.getByRole("tab", { name: /^Fila/ }).click();
    await naLista(ana, c.nome).click();
    await ana.getByRole("button", { name: "Assumir conversa" }).click();
    await expect(ana.getByRole("textbox", { name: "Resposta" })).toBeVisible();
  }
  await ana.getByRole("textbox", { name: "Resposta" }).fill("texto pela metade");
  await naLista(ana, a.nome).click();
  await expect(noChat(ana, `Oi de ${a.nome}`)).toBeVisible();
  await expect(ana.getByRole("textbox", { name: "Resposta" })).toHaveValue("");
  await naLista(ana, b.nome).click();
  await expect(ana.getByRole("textbox", { name: "Resposta" })).toHaveValue("texto pela metade");
});

test("internet cai e volta: avisa, não perde o texto e recupera as mensagens", async ({ browser }) => {
  const c = novoCliente();
  const ana = await entrar(browser, "ana@demo.example");
  const gestor = await entrar(browser, "gestor@demo.example");

  // controla o WebSocket da Ana: "cortar" derruba o atual e impede novos
  let cortado = false;
  const abertos: { close: () => Promise<void> }[] = [];
  await ana.routeWebSocket(/\/api\/ws/, (ws) => {
    if (cortado) { void ws.close({ code: 1001 }); return; }
    abertos.push(ws); ws.connectToServer();
  });
  await ana.reload();
  await clienteNovoEscreve(gestor, c, "Oi");
  await naLista(ana, c.nome).click();
  await ana.getByRole("button", { name: "Assumir conversa" }).click();

  cortado = true;
  await ana.context().setOffline(true);
  await Promise.all(abertos.map((w) => w.close()));
  await expect(ana.getByText("Sem conexão em tempo real")).toBeVisible();
  await ana.getByRole("textbox", { name: "Resposta" }).fill("não pode sumir");
  await ana.getByRole("textbox", { name: "Resposta" }).press("Enter");
  await expect(ana.getByText("Sem conexão com o servidor", { exact: false })).toBeVisible();
  await expect(ana.getByRole("textbox", { name: "Resposta" })).toHaveValue("não pode sumir");
  await clienteEscreve(gestor, "mandei durante a queda");

  cortado = false;
  await ana.context().setOffline(false);
  await expect(noChat(ana, "mandei durante a queda")).toBeVisible({ timeout: 20_000 });
  await expect(ana.getByText("Sem conexão em tempo real")).toHaveCount(0);
});

test("sair numa aba derruba a outra na hora", async ({ browser }) => {
  const aba1 = await entrar(browser, "bruno@demo.example");
  const aba2 = await aba1.context().newPage();
  await aba2.goto("/");
  await expect(aba2.getByRole("tab", { name: /^Fila/ })).toBeVisible();
  await aba1.getByRole("button", { name: "Sair" }).click();
  await expect(aba2.getByText("Sua sessão foi encerrada", { exact: false })).toBeVisible();
});

test("texto do cliente aparece como texto, nunca como HTML", async ({ browser }) => {
  const c = novoCliente();
  const ana = await entrar(browser, "ana@demo.example");
  const golpe = `<img src=x onerror="document.title='invadido'"> <b>oi</b>`;
  await clienteNovoEscreve(ana, c, golpe);
  await naLista(ana, c.nome).click();
  await expect(noChat(ana, golpe)).toBeVisible();
  await expect(ana).not.toHaveTitle("invadido");
});

test("conversa longa: carrega as anteriores e não puxa quem está lendo", async ({ browser }) => {
  const c = novoCliente();
  const ana = await entrar(browser, "ana@demo.example");
  await clienteNovoEscreve(ana, c, "m1");
  for (let i = 2; i <= 70; i++)
    await ana.request.post("/api/simulador/mensagens", { data: { telefone: c.tel, texto: `m${i}` } });
  await naLista(ana, c.nome).click();
  await expect(noChat(ana, "m70")).toBeInViewport();
  await expect(noChat(ana, "m1")).toHaveCount(0);
  await ana.getByRole("button", { name: "Carregar mensagens anteriores" }).click();
  await expect(noChat(ana, "m1")).toHaveCount(1);

  await ana.getByRole("log").evaluate((el) => { el.scrollTop = 0; });
  await expect(noChat(ana, "m1")).toBeInViewport();
  await ana.request.post("/api/simulador/mensagens", { data: { telefone: c.tel, texto: "m71" } });
  await expect(ana.getByRole("button", { name: "Novas mensagens" })).toBeVisible();
  await expect(noChat(ana, "m1")).toBeInViewport();
  await ana.getByRole("button", { name: "Novas mensagens" }).click();
  await expect(noChat(ana, "m71")).toBeInViewport();
});

test("no celular: uma tela por vez, sem rolagem lateral", async ({ browser }) => {
  const c = novoCliente();
  const gestor = await entrar(browser, "gestor@demo.example");
  await clienteNovoEscreve(gestor, c, "Oi pelo celular");
  const ana = await entrar(browser, "ana@demo.example", { width: 375, height: 740 });
  const semRolagem = async () => expect(await ana.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  await semRolagem();
  await naLista(ana, c.nome).click();
  await ana.getByRole("button", { name: "Assumir conversa" }).click();
  await responder(ana, "Olá!");
  await ana.getByRole("button", { name: "Mais opções" }).click();
  await ana.getByRole("button", { name: "Encerrar" }).click();
  await semRolagem();
  await expect(ana.getByRole("button", { name: "Sim, encerrar" })).toBeInViewport({ ratio: 1 });
  await ana.getByRole("button", { name: "Não", exact: true }).click();
  await ana.getByRole("button", { name: "Ver cliente" }).click();
  await expect(ana.getByRole("heading", { name: c.nome })).toBeVisible();
  await semRolagem();
  await ana.getByRole("tab", { name: "Simulador" }).click();
  await expect(ana.getByLabel("Celular do cliente").getByText("Olá!")).toBeVisible();
  await semRolagem();
});

// ---------- etapa 4: equipe ----------

const campo = (p: Page) => p.getByRole("textbox", { name: "Resposta" });

async function comAna(browser: Browser, texto = "Oi") {
  const c = novoCliente();
  const ana = await entrar(browser, "ana@demo.example");
  await clienteNovoEscreve(ana, c, texto);
  await naLista(ana, c.nome).click();
  await ana.getByRole("button", { name: "Assumir conversa" }).click();
  await expect(campo(ana)).toBeVisible();
  return { c, ana };
}

test("transferir: some de quem passou, aparece para quem recebeu, com o motivo", async ({ browser }) => {
  const { c, ana } = await comAna(browser);
  const bruno = await entrar(browser, "bruno@demo.example");
  await ana.getByRole("button", { name: "Transferir" }).click();
  const janela = ana.getByRole("dialog", { name: "Transferir conversa" });
  await expect(janela.getByRole("button", { name: "Transferir" })).toBeDisabled();
  await janela.getByText("Bruno Atendente").click();
  await janela.getByLabel("Motivo").fill("Assunto financeiro");
  await janela.getByRole("button", { name: "Transferir" }).click();

  await expect(ana.getByText("Nenhuma conversa aberta")).toBeVisible();
  await expect(ana.getByText("Conversa transferida para Bruno Atendente.")).toBeVisible();
  await expect(naLista(ana, c.nome)).toHaveCount(0);
  await bruno.getByRole("tab", { name: /^Minhas/ }).click();
  await naLista(bruno, c.nome).click();
  await expect(bruno.getByRole("log")).toContainText("Ana Atendente transferiu a conversa para Bruno Atendente. Motivo: Assunto financeiro");
  await responder(bruno, "Agora é comigo");
});

test("devolver para a fila: todos veem de novo", async ({ browser }) => {
  const { c, ana } = await comAna(browser);
  const bruno = await entrar(browser, "bruno@demo.example");
  await expect(naLista(bruno, c.nome)).toHaveCount(0);
  await ana.getByRole("button", { name: "Transferir" }).click();
  await ana.getByText("Devolver para a fila").click();
  await ana.getByRole("dialog").getByRole("button", { name: "Transferir" }).click();
  await expect(naLista(bruno, c.nome)).toBeVisible();
});

test("dois atendentes na mesma conversa, e um sai na hora quando é tirado", async ({ browser }) => {
  const { c, ana } = await comAna(browser);
  const bruno = await entrar(browser, "bruno@demo.example");
  await ana.getByRole("button", { name: "Chamar colega" }).click();
  await ana.getByRole("dialog").getByRole("button", { name: /Bruno/ }).click();
  await expect(ana.getByText("Com você e Bruno")).toBeVisible();

  await bruno.getByRole("tab", { name: /^Minhas/ }).click();
  await naLista(bruno, c.nome).click();
  await expect(bruno.getByRole("button", { name: "Transferir" })).toHaveCount(0);
  await responder(bruno, "Oi, sou o Bruno");
  await expect(noChat(ana, "Oi, sou o Bruno")).toBeVisible();
  await responder(ana, "E eu a Ana");
  await expect(noChat(bruno, "E eu a Ana")).toBeVisible();

  await ana.getByRole("tab", { name: "Cliente" }).click();
  await ana.getByRole("button", { name: "Tirar Bruno Atendente" }).click();
  await expect(bruno.getByText("Você não está mais nesta conversa.")).toBeVisible();
  await expect(bruno.locator(".chat, .lista").getByText("Oi, sou o Bruno")).toHaveCount(0); // (o simulador, à direita, é outra história)
});

test("nota interna: a equipe vê, o cliente não, e o rascunho não troca de lugar", async ({ browser }) => {
  const { c, ana } = await comAna(browser);
  const nota = ana.getByRole("textbox", { name: "Nota interna" });
  await campo(ana).fill("resposta pela metade");
  await ana.getByRole("button", { name: "Nota interna" }).click();
  await expect(nota).toHaveValue("");
  await nota.fill("cliente inadimplente");
  // sair e voltar com a nota escrita: nunca pode reaparecer no campo de resposta
  await ana.getByRole("button", { name: "Responder", exact: true }).click();
  await expect(campo(ana)).toHaveValue("resposta pela metade");
  await ana.getByRole("button", { name: "Nota interna" }).click();
  await expect(nota).toHaveValue("cliente inadimplente");
  await nota.press("Enter");
  await expect(noChat(ana, "cliente inadimplente")).toBeVisible();
  await expect(nota).toHaveValue("");

  await ana.getByRole("button", { name: "Responder", exact: true }).click();
  await campo(ana).press("Enter");
  const celular = ana.getByLabel("Celular do cliente");
  await expect(celular.getByText("resposta pela metade")).toBeVisible();
  await expect(celular.getByText("cliente inadimplente")).toHaveCount(0);
  await expect(celular.getByText("assumiu")).toHaveCount(0);
  await expect(naLista(ana, c.nome)).toContainText("resposta pela metade");
});

test("modo oculto: lê em tempo real sem aparecer, e a auditoria registra", async ({ browser }) => {
  const { c, ana } = await comAna(browser, "assunto delicado");
  const chefe = await entrar(browser, "supervisor@demo.example");
  await chefe.getByRole("tab", { name: "Equipe" }).click();
  await expect(naLista(chefe, c.nome)).not.toContainText("assunto delicado"); // nem a prévia
  await naLista(chefe, c.nome).click();
  await expect(chefe.getByRole("log")).toHaveCount(0);
  await expect(chefe.getByText("assunto delicado")).toHaveCount(0); // nem no simulador ao lado
  await chefe.getByRole("button", { name: /Modo oculto/ }).click();
  await expect(noChat(chefe, "assunto delicado")).toBeVisible();
  await expect(chefe.getByText("Modo oculto.", { exact: true })).toBeVisible();
  await expect(chefe.getByRole("textbox", { name: /Resposta|Nota/ })).toHaveCount(0);

  await responder(ana, "respondendo");
  await expect(noChat(chefe, "respondendo")).toBeVisible();
  await ana.getByRole("tab", { name: "Cliente" }).click();
  await expect(ana.getByRole("heading", { name: "Na conversa" })).toBeVisible();
  await expect(ana.locator(".chat, .lado").getByText(/Sérgio/)).toHaveCount(0);

  const gestor = await entrar(browser, "gestor@demo.example");
  const trilha = await (await gestor.request.get("/api/auditoria?acao=acompanhamento_iniciado&limite=1")).json();
  expect(trilha[0]).toMatchObject({ ator_nome: "Sérgio Supervisor", detalhes: { oculto: true } });

  await chefe.getByRole("button", { name: "Parar" }).click();
  await expect(chefe.getByRole("heading", { name: "Conversa com Ana Atendente" })).toBeVisible();
  await expect(chefe.getByText(/assunto delicado|respondendo/)).toHaveCount(0);
});

test("acompanhar visível: a equipe vê, dá para deixar nota, e entrar de verdade", async ({ browser }) => {
  const { c, ana } = await comAna(browser);
  const chefe = await entrar(browser, "supervisor@demo.example");
  await chefe.getByRole("tab", { name: "Equipe" }).click();
  await naLista(chefe, c.nome).click();
  await chefe.getByRole("button", { name: /^Acompanhar/ }).click();
  await expect(ana.getByText("Sérgio acompanha")).toBeVisible();
  await expect(chefe.getByRole("textbox", { name: "Resposta" })).toHaveCount(0);
  await chefe.getByRole("textbox", { name: "Nota interna" }).fill("ofereça desconto");
  await chefe.getByRole("textbox", { name: "Nota interna" }).press("Enter");
  await expect(noChat(ana, "ofereça desconto")).toBeVisible();

  await chefe.getByRole("button", { name: "Entrar na conversa" }).click();
  await expect(ana.getByText("Com você e Sérgio")).toBeVisible();
  await chefe.getByRole("button", { name: "Responder", exact: true }).click();
  await responder(chefe, "Aqui é o Sérgio");
  await expect(ana.getByLabel("Celular do cliente").getByText("Aqui é o Sérgio")).toBeVisible();
});

test("envio rápido: aparece na hora, na ordem, sem repetir, e os risquinhos ficam azuis", async ({ browser }) => {
  const { ana } = await comAna(browser);
  await ana.route("**/api/conversas/*/mensagens", async (r) => { // rede lenta só no envio
    if (r.request().method() === "POST") await new Promise((ok) => setTimeout(ok, 400));
    await r.continue();
  });
  for (const t of ["um", "dois", "três"]) { await campo(ana).fill(t); await campo(ana).press("Enter"); }
  await expect(ana.getByRole("img", { name: "Enviando" })).toHaveCount(3);
  await expect(campo(ana)).toHaveValue("");
  await expect(ana.getByRole("img", { name: "Lida" })).toHaveCount(3);
  await expect(ana.getByRole("log").locator(".balao.saida p")).toHaveText(["um", "dois", "três"]);
});

test("envio que falha devolve todos os textos, na ordem", async ({ browser }) => {
  const { ana } = await comAna(browser);
  await ana.route("**/api/conversas/*/mensagens", async (r) => {
    if (r.request().method() !== "POST") return r.continue();
    await new Promise((ok) => setTimeout(ok, 500));
    await r.abort();
  });
  for (const t of ["um", "dois"]) { await campo(ana).fill(t); await campo(ana).press("Enter"); }
  await campo(ana).fill("três");
  await expect(campo(ana)).toHaveValue("um\ndois\ntrês");
  await expect(ana.getByRole("img", { name: "Enviando" })).toHaveCount(0);
});

test("pesquisa, tema e painel lateral", async ({ browser }) => {
  const { c, ana } = await comAna(browser, "palavra rara");
  const busca = ana.getByRole("searchbox", { name: "Pesquisar conversas" });
  await busca.fill("PALAVRA RARA");
  await expect(naLista(ana, c.nome)).toBeVisible();
  await busca.fill("nada com isto");
  await expect(ana.getByText("Nada encontrado.")).toBeVisible();

  await ana.getByRole("button", { name: "Usar tema escuro" }).click();
  const fundo = () => ana.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(await fundo()).toBe("rgb(11, 20, 26)");
  await ana.reload();
  expect(await fundo()).toBe("rgb(11, 20, 26)");

  await ana.getByRole("tab", { name: /^Minhas/ }).click();
  await naLista(ana, c.nome).click();
  const largura = () => ana.locator(".lado").evaluate((el) => el.clientWidth);
  expect(await largura()).toBeGreaterThan(300);
  await ana.getByRole("button", { name: "Ver cliente" }).click();
  await expect.poll(largura).toBe(0);
});

// ---------- etapa 5: administração ----------

async function abrirAdmin(p: Page, item: "Usuários" | "Auditoria") {
  await p.getByRole("button", { name: "Mais opções" }).first().click();
  await p.getByRole("menuitem", { name: item }).click();
  await expect(p.getByRole("region", { name: "Administração" })).toBeVisible();
}

test("gestor cria usuário, a pessoa entra, e desativar derruba na hora", async ({ browser }) => {
  const n = ++contador;
  const nome = `Carla Teste ${n}`, email = `carla${n}@demo.example`;
  const gestor = await entrar(browser, "gestor@demo.example");
  await abrirAdmin(gestor, "Usuários");
  await gestor.getByRole("button", { name: "Novo usuário" }).click();
  const janela = gestor.getByRole("dialog", { name: "Novo usuário" });
  await janela.getByLabel("Nome").fill(nome);
  await janela.getByLabel("E-mail").fill(email);
  await janela.getByLabel("Senha inicial").fill("senha-e2e-123");
  await janela.getByRole("button", { name: "Criar" }).click();
  const linha = gestor.getByRole("button", { name: `Editar ${nome}` });
  await expect(linha).toContainText("nunca entrou");

  const carla = await entrar(browser, email, undefined, "senha-e2e-123");
  await gestor.evaluate(() => dispatchEvent(new Event("focus"))); // gestor volta para a aba
  await expect(linha).toContainText(/online agora|aparelho conectado/);
  await expect(carla.getByRole("menuitem")).toHaveCount(0);

  await linha.click();
  gestor.once("dialog", (d) => void d.accept());
  await gestor.getByRole("button", { name: "Desativar conta" }).click();
  await expect(carla.getByLabel("E-mail")).toBeVisible(); // caiu para a tela de login sem recarregar
  await expect(linha).toContainText("desativado");

  await gestor.getByRole("tab", { name: "Auditoria" }).click();
  await gestor.getByLabel("Pessoa").selectOption({ label: `${nome} (desativado)` });
  const eventos = gestor.locator(".eventos");
  await expect(eventos).toContainText(`alterou ${nome}: desativou a conta`);
  await expect(eventos).toContainText(`${nome} entrou no sistema`);
  await expect(eventos).toContainText(`criou o usuário ${nome} (${email}, atendente)`);
  await expect(eventos.locator("li[data-alerta]")).toContainText("desativou a conta");
});

test("administração e trocar senha também funcionam no celular", async ({ browser }) => {
  const gestor = await entrar(browser, "gestor@demo.example", { width: 390, height: 844 });
  await abrirAdmin(gestor, "Auditoria");
  await expect(gestor.locator(".registro").first()).toBeVisible();
  await gestor.getByRole("button", { name: "Voltar ao atendimento" }).click();
  await gestor.getByRole("button", { name: "Mais opções" }).first().click();
  await gestor.getByRole("menuitem", { name: "Trocar minha senha" }).click();
  await expect(gestor.getByRole("dialog", { name: "Trocar minha senha" }).getByLabel("Senha atual")).toBeVisible();
});

test("atendente não vê administração e o servidor também recusa", async ({ browser }) => {
  const ana = await entrar(browser, "ana@demo.example");
  await ana.getByRole("button", { name: "Mais opções" }).first().click();
  await expect(ana.getByRole("menuitem")).toHaveText(["Trocar minha senha"]);
  expect((await ana.request.get("/api/usuarios/admin")).status()).toBe(403);
  expect((await ana.request.get("/api/auditoria/exportar")).status()).toBe(403);
});

test("auditoria de um atendimento pelo painel lateral, e exportar fica registrado", async ({ browser }) => {
  const c = novoCliente();
  const ana = await entrar(browser, "ana@demo.example");
  const gestor = await entrar(browser, "gestor@demo.example");
  await clienteNovoEscreve(gestor, c, "Preciso de ajuda");
  await naLista(ana, c.nome).click();
  await ana.getByRole("button", { name: "Assumir conversa" }).click();
  await responder(ana, "Pois não?");

  await gestor.getByRole("tab", { name: "Equipe" }).click();
  await naLista(gestor, c.nome).click();
  await gestor.getByRole("tab", { name: "Cliente" }).click();
  await gestor.getByRole("button", { name: "Quem fez o quê neste atendimento" }).click();
  const eventos = gestor.locator(".eventos");
  await expect(eventos).toContainText(/Ana Atendente assumiu o atendimento nº \d+/);
  await expect(eventos.locator(".registro")).toHaveCount(1); // só deste atendimento

  const [arquivo] = await Promise.all([gestor.waitForEvent("download"), gestor.getByRole("link", { name: "Exportar CSV" }).click()]);
  const csv = (await (await arquivo.createReadStream()).toArray()).join("");
  expect(csv).toContain("id;data_hora_utc;quem");
  expect(csv).toContain("conversa_assumida");
  await gestor.getByRole("button", { name: "Limpar" }).click();
  await expect(eventos).toContainText("Gabriela Gestora exportou a auditoria (1 linhas)");
});

test("trocar a própria senha desconecta os outros aparelhos, não este", async ({ browser }) => {
  const n = ++contador;
  const email = `troca${n}@demo.example`;
  const gestor = await entrar(browser, "gestor@demo.example");
  expect((await gestor.request.post("/api/usuarios", { data: { nome: `Troca ${n}`, email, senha: "senha-velha-1", perfil: "atendente" } })).status()).toBe(201);
  const aqui = await entrar(browser, email, undefined, "senha-velha-1");
  const outro = await entrar(browser, email, undefined, "senha-velha-1");

  await aqui.getByRole("button", { name: "Mais opções" }).first().click();
  await aqui.getByRole("menuitem", { name: "Trocar minha senha" }).click();
  const janela = aqui.getByRole("dialog", { name: "Trocar minha senha" });
  await janela.getByLabel("Senha atual").fill("senha-velha-1");
  await janela.getByLabel("Nova senha", { exact: true }).fill("senha-nova-22");
  await janela.getByLabel("Repita a nova senha").fill("senha-nova-2X");
  await janela.getByRole("button", { name: "Trocar senha" }).click();
  await expect(janela.getByRole("alert")).toHaveText("A confirmação não bate com a nova senha.");
  await janela.getByLabel("Repita a nova senha").fill("senha-nova-22");
  await janela.getByRole("button", { name: "Trocar senha" }).click();
  await expect(aqui.locator(".toast")).toContainText("Senha trocada");

  await expect(outro.getByLabel("E-mail")).toBeVisible();          // o outro aparelho caiu
  await expect(aqui.getByRole("tab", { name: /^Fila/ })).toBeVisible(); // este continua
  await entrar(browser, email, undefined, "senha-nova-22");
});

