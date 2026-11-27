# Central de Atendimento WhatsApp

Plataforma de atendimento multiatendente sobre o WhatsApp: um número da empresa, várias pessoas atendendo ao mesmo tempo, perfis de acesso, transferência de conversas, supervisão e rastreabilidade de cada ação.

> ✅ As 6 etapas planejadas estão concluídas.

![Caixa de entrada](docs/caixa-de-entrada.png)

## Etapas

| # | Etapa | Status |
|---|---|---|
| 1 | Base do backend: login com perfis, usuários, auditoria imutável, testes, Docker | ✅ |
| 2 | Conversas, fila e simulador de clientes | ✅ |
| 3 | Caixa de entrada em tempo real (React + WebSocket) | ✅ |
| 4 | Transferência, vários atendentes na conversa, notas internas, modo oculto | ✅ |
| 5 | Telas de auditoria e administração | ✅ |
| 6 | Conector WhatsApp: Evolution API (QR Code) e Cloud API oficial da Meta | ✅ |

## Perfis de acesso

| Ação | Atendente | Supervisor | Gestor |
|---|:-:|:-:|:-:|
| Ver a equipe ativa | ✅ | ✅ | ✅ |
| Ver a fila e assumir conversas | ✅ | ✅ | ✅ |
| Saber quais conversas os colegas atendem | ❌ | ✅ | ✅ |
| Ler conversas dos colegas | ❌ | registrando na auditoria | registrando na auditoria |
| Responder o cliente | se estiver na conversa | se estiver na conversa | se estiver na conversa |
| Transferir, devolver para a fila e chamar colegas | só nas próprias | ✅ | ✅ |
| Distribuir a fila | ❌ | ✅ | ✅ |
| Entrar na conversa de um colega | só se for chamado | ✅ | ✅ |
| Escrever nota interna | se estiver na conversa | também acompanhando visível | também acompanhando visível |
| Encerrar conversa | só as próprias | ✅ | ✅ |
| Ver usuários inativos | ❌ | ❌ | ✅ |
| Criar, editar e desativar usuários | ❌ | ❌ | ✅ |
| Redefinir senha de outro usuário | ❌ | ❌ | ✅ |
| Desconectar alguém de todos os aparelhos | ❌ | ❌ | ✅ |
| Consultar e exportar a auditoria | ❌ | ❌ | ✅ |
| Trocar a própria senha | ✅ | ✅ | ✅ |

As permissões são checadas no servidor, em cada rota. Cada empresa só enxerga os próprios dados: um recurso de outra empresa responde 404, como se não existisse.

## Segurança e rastreabilidade

- **Senhas com Argon2.** O login leva o mesmo tempo e devolve a mesma mensagem para e-mail inexistente e senha errada, para não revelar quem está cadastrado.
- **Sessão em cookie `HttpOnly` + `SameSite=Lax`.** No banco fica só o hash SHA-256 do token. Isso permite logout de verdade, expiração e revogação.
- **Revogação imediata.** Desativar um usuário, redefinir a senha dele ou ele trocar a própria senha derruba as outras sessões na hora.
- **Proteção contra força bruta.** Depois de 5 falhas em 15 minutos para o mesmo e-mail, o login responde `429`.
- **Auditoria somente-inserção.** Um gatilho no PostgreSQL bloqueia `UPDATE` e `DELETE` na tabela. Nem a aplicação consegue adulterar o histórico. São registrados: login, falha, bloqueio, logout, troca e redefinição de senha, criação e alteração de usuário (com antes e depois), conversa assumida, transferida, devolvida e encerrada, quem entrou e saiu dela, e cada acompanhamento (visível ou oculto).
- **O gestor não se tranca para fora.** Ele não pode desativar nem rebaixar a própria conta.
- **Exportar também deixa rastro.** Baixar a auditoria em CSV gera um evento com os filtros usados e o número de linhas. Células que começam com `=`, `+`, `-` ou `@` saem neutralizadas, para um nome de usuário malicioso não virar fórmula no Excel.

## Atendimento

```
cliente escreve ──► aguardando ──assumir──► em_atendimento ──encerrar──► encerrada
                    (fila)                  (um responsável)             (nova mensagem abre outra)
```

- **Dois cliques, um dono.** Assumir é um `UPDATE` condicional atômico: se vários atendentes clicarem juntos, só um consegue e os outros recebem `409` com o nome de quem pegou. Um teste dispara 6 cliques simultâneos para provar.
- **Uma conversa aberta por contato**, garantida por índice único parcial no banco, mesmo com mensagens chegando ao mesmo tempo.
- **Webhook repetido não duplica mensagem.** O `id_externo` é único por empresa.
- **Falha de envio fica registrada** como `falhou` e não conta como primeira resposta.
- **Canal trocável.** O atendimento conversa com um contrato (`app/canais/base.py`). Simulador, Evolution API e Cloud API oficial implementam o mesmo contrato; trocar é mudar uma variável (`CANAL`), sem tocar nas regras.
- **Horários guardados** para as métricas: abertura, assumida, primeira resposta e encerramento.

## Equipe na mesma conversa

- **Transferir** para um colega ou devolver para a fila, com motivo. Quem transfere pode continuar ajudando. A tela mostra quem está online e quantas conversas cada um tem.
- **Devolvida não perde o lugar.** A fila segue a ordem de chegada do cliente; só o relógio de espera recomeça.
- **Vários atendentes, um responsável.** Quem é chamado vê o histórico e responde, mas não transfere nem encerra. Tirado da conversa, perde o acesso na hora.
- **Nota interna não tem caminho até o cliente.** Ela não passa pelo canal, e uma restrição no banco impede que uma nota tenha direção, status de envio ou id do WhatsApp. Também não mexe na prévia, na ordem da lista nem no contador de mensagens sem resposta.
- **Linha do tempo.** Assumiu, transferiu, chamou, saiu e encerrou aparecem na conversa, só para a equipe.

### Modo oculto, com responsabilidade

Supervisor e gestor podem acompanhar uma conversa sem que a equipe perceba. Para isso não virar espionagem sem controle, vale uma regra:

> **Não existe leitura sem rastro.** Antes de escolher *Acompanhar* ou *Modo oculto*, o servidor não entrega as mensagens (`403`) nem a prévia na lista. A escolha vai para a auditoria, que ninguém consegue apagar. Vale também para o histórico das encerradas.

- Oculto não gera aviso na conversa, evento de tempo real para os outros, nem muda a ordem da lista. Um teste compara o que a equipe vê antes, durante e depois.
- Oculto não escreve: a nota revelaria a presença. Para falar, é preciso entrar de verdade, e aí todos veem.
- Quem já está na conversa não consegue sumir dela.

| Escolha antes de ler | Transferência |
|---|---|
| ![](docs/modo-oculto.png) | ![](docs/transferir.png) |

## Administração

Pelo menu ⋮, o gestor abre uma tela cheia por cima do atendimento. O tempo real continua funcionando por baixo.

**Usuários.** Criar com senha inicial gerada na hora, mudar o perfil, redefinir a senha, desconectar de todos os aparelhos, desativar e reativar. A lista mostra quem está online, o último acesso e quantos aparelhos estão conectados. Desativar ou desconectar derruba a pessoa na hora, sem esperar ela recarregar a página.

**Auditoria.** Cada registro vira uma frase ("Ana assumiu o atendimento nº 12"), agrupada por dia. Os filtros são por ação, pessoa (o que ela fez e o que fizeram com ela), período e atendimento. Desativações, leitura em modo oculto, falhas de login e WhatsApp desconectado aparecem em destaque. No painel do cliente, o gestor tem o botão *Quem fez o quê neste atendimento*.

Todos podem trocar a própria senha. Os outros aparelhos são desconectados e o atual continua.

| Usuários | Auditoria |
|---|---|
| ![](docs/usuarios.png) | ![](docs/auditoria.png) |

## WhatsApp de verdade

![Conectar o WhatsApp por QR Code](docs/conectar-whatsapp.png)

Dois conectores prontos, escolhidos por `CANAL`:

| | Evolution API | Cloud API (Meta) |
|---|---|---|
| Custo | grátis | cobra por conversa iniciada pela empresa |
| Como conecta | o gestor lê um QR Code na própria central | app no Meta for Developers |
| Oficial | não: use um número dedicado (risco de bloqueio) | sim |
| Para quê | demonstração, testes, operação pequena | uso real em empresa |

- **Webhooks autenticados.** A Evolution manda um segredo em cabeçalho, comparado em tempo constante. Na Meta, cada aviso tem a assinatura HMAC-SHA256 do corpo conferida com o App Secret. Sem credencial válida, nada entra.
- **Mesmo caminho do simulador.** Cada provedor traduz o próprio formato para `MensagemRecebida` ou `StatusRecebido`, e daí em diante valem as mesmas regras: fila, uma conversa por contato, webhook repetido não duplica.
- **Risquinhos de verdade.** Entregue e lida chegam pelo webhook. Um aviso atrasado nunca faz o risquinho voltar (lida não vira entregue), e "lida" vale também para as mensagens anteriores, como no WhatsApp.
- **Só o que é conversa.** Grupos, status, canais, reações e mensagens enviadas pelo próprio celular ficam de fora. Foto, áudio e documento aparecem como aviso, com a legenda, porque a central ainda não mostra arquivos.
- **Número caiu, todo mundo sabe.** Se a Evolution desconectar, a equipe vê um aviso vermelho e o gestor reconecta pelo QR. Conectar e desconectar vão para a auditoria.

## Tempo real

```
ação na API ──commit──► NOTIFY (PostgreSQL) ──► LISTEN na API ──WebSocket──► navegadores
                                                                  └─► busca o conteúdo pela API
```

- **Sem notícia falsa.** O `NOTIFY` faz parte da transação: se ela for desfeita, ninguém é avisado. Dispensa Redis.
- **O aviso leva só o id.** O conteúdo é buscado pela API, que checa as permissões de novo. O atendente não é avisado do que acontece nas conversas dos colegas, e quem acaba de perder o acesso recebe o último aviso para a tela fechar.
- **Perdeu a sessão, caiu na hora.** Logout, desativação, troca ou redefinição de senha fecham o WebSocket do usuário imediatamente. Mudança de perfil vale na conexão já aberta.
- **Só a própria origem conecta.** WebSocket não passa por CORS, então o cabeçalho `Origin` é conferido.
- **Religa sozinho.** Caindo a internet do usuário ou a conexão com o banco, a tela avisa, reconecta e recupera o que perdeu.

## Interface

Familiar para quem já usa um mensageiro no computador.

| Tema escuro | Celular |
|---|---|
| ![](docs/caixa-escura.png) | ![](docs/celular.png) |

- A fila mostra há quanto tempo cada cliente espera, e a cor esquenta em 5 e 15 minutos.
- A mensagem aparece na hora e segue em segundo plano, uma por vez, na ordem. Se falhar, o texto volta para o campo.
- Resposta e nota têm rascunhos separados: uma nota nunca reaparece no campo que vai para o cliente.
- Conversa já visitada abre instantaneamente. Ao perder o acesso, o conteúdo sai da tela e da memória.
- Um risquinho: enviada. Dois: entregue. Dois azuis: lida.
- Mensagem nova não arranca quem está lendo o histórico.

## API

| Método | Rota | Quem |
|---|---|---|
| `POST` | `/api/auth/login` | todos |
| `POST` | `/api/auth/logout` | logado |
| `GET` | `/api/auth/me` | logado |
| `POST` | `/api/auth/senha` | logado |
| `GET` | `/api/usuarios` | logado |
| `GET` | `/api/usuarios/equipe` | logado |
| `POST` | `/api/usuarios` | gestor |
| `PATCH` | `/api/usuarios/{id}` | gestor |
| `POST` | `/api/usuarios/{id}/redefinir-senha` | gestor |
| `GET` | `/api/usuarios/admin` | gestor |
| `POST` | `/api/usuarios/{id}/encerrar-sessoes` | gestor |
| `GET` | `/api/auditoria?acao=&ator_id=&pessoa_id=&alvo_tipo=&alvo_id=&desde=&ate=&antes_de_id=&limite=` | gestor |
| `GET` | `/api/auditoria/exportar` (mesmos filtros, CSV) | gestor |
| `GET` | `/api/conversas?status=&minhas=&limite=` | logado (conforme o perfil) |
| `GET` | `/api/conversas/{id}` | quem pode ver |
| `GET` | `/api/conversas/{id}/mensagens?antes_de_id=&limite=` | quem pode ver |
| `POST` | `/api/conversas/{id}/assumir` | logado |
| `POST` | `/api/conversas/{id}/mensagens` | responsável, participante |
| `POST` | `/api/conversas/{id}/notas` | responsável, participante, quem acompanha visível |
| `POST` | `/api/conversas/{id}/transferir` | responsável, supervisor, gestor |
| `POST` | `/api/conversas/{id}/participantes` | responsável, supervisor, gestor |
| `DELETE` | `/api/conversas/{id}/participantes/{usuario_id}` | a própria pessoa, responsável, supervisor, gestor |
| `POST` | `/api/conversas/{id}/acompanhar` | supervisor, gestor |
| `DELETE` | `/api/conversas/{id}/acompanhar` | supervisor, gestor |
| `POST` | `/api/conversas/{id}/encerrar` | responsável, supervisor, gestor |
| `POST` | `/api/simulador/mensagens` | logado, com o simulador ligado |
| `GET` | `/api/simulador/contatos` | logado, com o simulador ligado |
| `GET` | `/api/simulador/contatos/{telefone}/mensagens` | logado, com o simulador ligado |
| `POST` | `/api/simulador/contatos/{telefone}/lidas` | logado, com o simulador ligado |
| `GET` | `/api/canal` | logado, da empresa do número |
| `POST` | `/api/canal/conectar` | gestor (Evolution) |
| `POST` | `/api/canal/desconectar` | gestor (Evolution) |
| `POST` | `/api/webhooks/evolution` | Evolution, com o segredo `WEBHOOK_TOKEN` |
| `GET` `POST` | `/api/webhooks/meta` | Meta, com assinatura HMAC |
| `WS` | `/api/ws` | logado |
| `GET` | `/api/config` | todos |
| `GET` | `/api/saude` | todos |

A documentação interativa (Swagger) fica em http://localhost:3000/api/docs.

## Stack

Python 3.12 · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL 16 · Argon2 · React 18 · TypeScript · Vite · WebSocket · nginx · pytest · Vitest · Playwright · Docker Compose · GitHub Actions

## Como rodar

```bash
cp .env.example .env
docker compose up -d --build
```

- Sistema: http://localhost:3000 (a tela de login preenche as contas de demonstração)
- API: http://localhost:3000/api/docs
- Usuários de demonstração (senha `demo12345`):

| E-mail | Perfil |
|---|---|
| `gestor@demo.example` | gestor |
| `supervisor@demo.example` | supervisor |
| `ana@demo.example` | atendente |
| `bruno@demo.example` | atendente |

### Simulador de clientes

Com `SIMULADOR_ATIVO=true` dá para testar sem número de WhatsApp: a aba **Simulador**, à direita, é o celular do cliente. Escreva por ali e atenda no meio. Para ver duas pessoas ao mesmo tempo, abra uma janela anônima e entre com outra conta.

Deixe desligado em produção: qualquer usuário logado pode ler o celular de qualquer cliente por ele, inclusive sem passar pela auditoria. Desligado, as rotas respondem 404.

### Ligar um número de WhatsApp (Evolution API)

Use um número só para o atendimento, nunca o pessoal ou o principal da empresa. No `.env`:

```bash
CANAL=evolution
SIMULADOR_ATIVO=false
EVOLUTION_API_KEY=   # openssl rand -hex 32
WEBHOOK_TOKEN=       # openssl rand -hex 32 (outro)
```

```bash
docker compose --profile whatsapp up -d --build
```

Entre como gestor, clique no ícone do celular no topo da lista e leia o QR Code em **Dispositivos conectados**. A Evolution não fica exposta para fora: só a API da central fala com ela.

### Cloud API oficial

Crie um app no Meta for Developers com o produto WhatsApp e preencha `CANAL=cloud_api`, `META_TOKEN`, `META_PHONE_NUMBER_ID`, `META_APP_SECRET` e `META_VERIFY_TOKEN`. A URL do webhook é `https://SEU-DOMINIO/api/webhooks/meta`: a Meta exige HTTPS público, então a central precisa estar publicada atrás de um domínio.

## Testes

Os testes rodam contra um PostgreSQL real, porque o gatilho da auditoria e o JSONB dependem dele. Eles usam um banco separado, `central_test`, recriado a cada execução.

```bash
docker compose run --rm -e DATABASE_URL=postgresql+psycopg://central:central@db:5432/central_test api pytest
```

Testes de ponta a ponta, com navegadores de verdade, num ambiente separado (não mexe nos seus dados):

```bash
WEB_PORT=3100 docker compose -p central-e2e up -d --build --wait
cd e2e && npm ci && npm test        # usa o Chrome instalado
cd .. && docker compose -p central-e2e down -v
```

Tudo isso também roda a cada push no GitHub Actions, junto com os testes do frontend.

## Estrutura

```
backend/
├── app/
│   ├── main.py            # aplicação FastAPI
│   ├── models.py          # empresas, usuários, sessões, auditoria, contatos, conversas, mensagens, participantes
│   ├── deps.py            # usuário logado e checagem de perfil
│   ├── security.py        # Argon2 e tokens de sessão
│   ├── audit.py           # registro de eventos
│   ├── eventos.py         # tempo real: NOTIFY/LISTEN e WebSocket
│   ├── canais/            # contrato do canal: simulador, Evolution API e Cloud API
│   ├── servicos/          # regras de atendimento
│   ├── routers/           # auth, usuários, auditoria, conversas, simulador, canal, webhooks
│   └── seed.py            # empresa de demonstração
├── alembic/versions/      # migrações (inclui o gatilho da auditoria)
└── tests/                 # testes de API contra PostgreSQL
frontend/                  # React + TypeScript, servido por nginx (que também é o proxy da API)
e2e/                       # Playwright
```

## Licença

MIT
