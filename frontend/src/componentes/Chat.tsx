import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, ApiErro } from "../api";
import type { Conversa, Mensagem, Usuario } from "../tipos";
import { dia, diaCurto, hora, juntar, listar, nomeDe, permissoes, primeiroNome } from "../util";
import { Chamar, Transferir } from "./Equipe";
import { Escrever, type Modo } from "./Escrever";
import { Avatar, Icone, type NomeIcone, Risquinhos } from "./Icones";
import { Janela } from "./Janela";

export interface Guardada { conversa: Conversa; mensagens: Mensagem[]; temAntes: boolean }

interface Props {
  id: number; eu: Usuario; inicial: Conversa | null; versao: number; agora: number;
  rascunhos: Map<string, string>; guardadas: Map<number, Guardada>;
  aoDetalhe: (c: Conversa) => void; aoFechar: (motivo?: string) => void; aoMudar: () => void;
  aoAssumir: () => void; avisar: (t: string) => void; aoVoltar: () => void; aoVerLado: () => void;
}

interface Pendente { chave: number; texto: string; aposId: number }

const PAGINA = 50;
const semAcesso = (e: unknown) => e instanceof ApiErro && e.status === 403;

export function Chat(p: Props) {
  const { id, eu, aoDetalhe, aoFechar, avisar, guardadas, rascunhos } = p;
  const guardada = useRef(guardadas.get(id)).current; // conversa já visitada abre na hora
  const [conversa, setConversa] = useState<Conversa | null>(guardada?.conversa ?? p.inicial);
  const [mensagens, setMensagens] = useState<Mensagem[]>(guardada?.mensagens ?? []);
  const [carregada, setCarregada] = useState(!!guardada);
  const [temAntes, setTemAntes] = useState(guardada?.temAntes ?? false);
  const [modo, setModo] = useState<Modo>("resposta");
  const [texto, setTexto] = useState(rascunhos.get(`${id}:resposta`) ?? "");
  const [ocupado, setOcupado] = useState(false);
  const [janela, setJanela] = useState<"encerrar" | "transferir" | "chamar" | null>(null);
  const [menu, setMenu] = useState(false);
  const [novasAbaixo, setNovasAbaixo] = useState(false);
  const [pendentes, setPendentes] = useState<Pendente[]>([]);
  const rolagem = useRef<HTMLDivElement>(null);
  const colado = useRef(true);            // o usuário está no fim da conversa?
  const alturaAntes = useRef<number | null>(null);
  const ultimoId = useRef(0);
  const idInicial = useRef<number | null>(null); // o que chegar depois disto entra com animação
  const primeira = useRef(!guardada);
  const pedido = useRef(0);
  const vivo = useRef(true);
  const saindo = useRef(false);           // eu mesmo acabei de abrir mão da conversa
  const envios = useRef<Pendente[]>([]);
  const enviando = useRef(false);
  const naFila = useRef(false); naFila.current = conversa?.status === "aguardando";
  const modoAtual = useRef(modo); modoAtual.current = modo;
  useEffect(() => { vivo.current = true; return () => { vivo.current = false; }; }, []);

  const carregar = useCallback(async () => {
    const meu = ++pedido.current;
    const lerMensagens = (antes?: number) => api.mensagens(id, antes).catch((e) => { if (semAcesso(e)) return null; throw e; });
    try {
      const [c, primeiras] = await Promise.all([api.conversa(id), lerMensagens()]);
      if (!c.pode_ler || !primeiras) { // perdeu (ou ainda não tem) a leitura: nada fica na tela nem na memória
        if (!vivo.current || meu !== pedido.current) return;
        guardadas.delete(id);
        primeira.current = true; ultimoId.current = 0; idInicial.current = null; colado.current = true;
        setMensagens([]); setTemAntes(false); setCarregada(true); setNovasAbaixo(false);
        setConversa({ ...c, pode_ler: false }); aoDetalhe(c);
        return;
      }
      // se ficamos muito tempo desligados, busca páginas até encostar no que já estava na tela
      let m = primeiras;
      let cheia = primeiras.length === PAGINA;
      while (cheia && ultimoId.current > 0 && (m[0]?.id ?? 0) > ultimoId.current) {
        const antes = await lerMensagens(m[0]!.id) ?? [];
        cheia = antes.length === PAGINA;
        m = juntar(m, antes);
      }
      if (!vivo.current || meu !== pedido.current) return;
      setConversa(c); aoDetalhe(c); setCarregada(true);
      setMensagens((x) => juntar(x, m));
      if (primeira.current) { primeira.current = false; setTemAntes(primeiras.length === PAGINA); }
    } catch (e) {
      if (!vivo.current || meu !== pedido.current) return;
      if (e instanceof ApiErro && e.status === 404) {
        guardadas.delete(id);
        aoFechar(saindo.current ? undefined
          : naFila.current ? "Outra pessoa assumiu esta conversa." : "Você não está mais nesta conversa.");
      } else if (!(e instanceof ApiErro && e.status === 401)) avisar((e as Error).message);
    }
  }, [id, aoDetalhe, aoFechar, avisar, guardadas]);

  useEffect(() => { void carregar(); }, [carregar, p.versao]);

  useEffect(() => {
    if (conversa?.pode_ler && carregada && mensagens.length) guardadas.set(id, { conversa, mensagens, temAntes });
  }, [id, conversa, mensagens, temAntes, carregada, guardadas]);

  useLayoutEffect(() => {
    const el = rolagem.current;
    if (!el) return;
    const ult = mensagens[mensagens.length - 1]?.id ?? 0;
    if (idInicial.current === null && carregada) idInicial.current = ult;
    if (alturaAntes.current !== null) {          // carregou antigas: mantém o ponto de leitura
      el.scrollTop += el.scrollHeight - alturaAntes.current;
      alturaAntes.current = null;
    } else if (ult > ultimoId.current) {
      if (colado.current) el.scrollTop = el.scrollHeight;
      else setNovasAbaixo(true);
    }
    ultimoId.current = ult;
  }, [mensagens, carregada]);
  useLayoutEffect(() => { // a minha mensagem, ou o campo que cresceu, não pode esconder o fim
    const el = rolagem.current;
    if (el && colado.current) el.scrollTop = el.scrollHeight;
  }, [pendentes, texto, modo]);

  function rolou() {
    const el = rolagem.current!;
    colado.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
    if (colado.current) setNovasAbaixo(false);
  }

  async function carregarAntes() {
    const primeiro = mensagens[0]?.id;
    if (!primeiro) return;
    try {
      const antigas = await api.mensagens(id, primeiro);
      if (!vivo.current) return;
      alturaAntes.current = rolagem.current!.scrollHeight;
      setTemAntes(antigas.length === PAGINA);
      setMensagens((x) => juntar(x, antigas));
    } catch (e) { avisar((e as Error).message); }
  }

  async function agir(acao: () => Promise<unknown>) {
    setOcupado(true); setMenu(false);
    try { await acao(); }
    catch (e) {
      avisar((e as Error).message);
    } finally {
      if (vivo.current) { setOcupado(false); void carregar(); }
      p.aoMudar();
    }
  }

  const assumir = () => agir(async () => { 
    try {
      const c = await api.assumir(id);
      p.aoAssumir();
      if (vivo.current) { setConversa(c); aoDetalhe(c); } // sem esperar outra consulta para poder escrever
    } catch (e) { saindo.current = e instanceof ApiErro && e.status === 409; throw e; } // o erro já diz quem pegou
  });
  const encerrar = () => agir(async () => { setJanela(null); await api.encerrar(id); });

  // ---------- escrever ----------

  const guardarTexto = (m: Modo, t: string) => {
    if (t) rascunhos.set(`${id}:${m}`, t); else rascunhos.delete(`${id}:${m}`);
  };
  function digitar(t: string) { setTexto(t); guardarTexto(modo, t); }
  function trocarModo(m: Modo) { setModo(m); setTexto(rascunhos.get(`${id}:${m}`) ?? ""); } // cada modo tem seu rascunho

  /** A mensagem aparece na hora e segue em segundo plano, uma por vez, na ordem. Se falhar, o texto volta. */
  async function esvaziar() {
    if (enviando.current) return;
    enviando.current = true;
    while (envios.current.length) {
      const atual = envios.current[0]!;
      try {
        const m = await api.responder(id, atual.texto);
        envios.current.shift();
        if (vivo.current) setMensagens((x) => juntar(x, [m]));
      } catch (e) {
        const volta = [...envios.current.map((x) => x.texto), rascunhos.get(`${id}:resposta`)].filter(Boolean).join("\n");
        envios.current = [];
        guardarTexto("resposta", volta);
        if (vivo.current && modoAtual.current === "resposta") setTexto(volta);
        avisar((e as Error).message);
        if (vivo.current && e instanceof ApiErro && e.status !== 0) void carregar();
      }
      if (vivo.current) setPendentes([...envios.current]);
    }
    enviando.current = false;
    p.aoMudar();
  }

  function enviar() {
    const t = texto.trim();
    if (!t || ocupado) return;
    colado.current = true;
    if (modoVale === "nota") {
      void agir(async () => {
        const m = await api.anotar(id, t);
        // só limpa se a pessoa não continuou digitando enquanto salvava
        if (rascunhos.get(`${id}:nota`)?.trim() === t) guardarTexto("nota", "");
        if (!vivo.current) return;
        if (modoAtual.current === "nota") setTexto((x) => x.trim() === t ? "" : x);
        setMensagens((x) => juntar(x, [m]));
      });
      return;
    }
    const novo = { chave: Date.now() + Math.random(), texto: t, aposId: ultimoId.current };
    envios.current.push(novo);
    setPendentes([...envios.current]);
    digitar("");
    void esvaziar();
  }

  const pode = conversa && permissoes(conversa, eu);
  // quem só acompanha de forma visível escreve apenas notas
  const modoVale: Modo = pode && !pode.dentro && pode.anotar ? "nota" : modo;
  useEffect(() => { if (modoVale !== modo) trocarModo(modoVale); }); // mantém texto e modo combinados

  if (!conversa || !pode) return <main className="chat vazio"><p role="status">Carregando…</p></main>;

  const nome = nomeDe(conversa.contato);
  const outros = conversa.participantes.filter((x) => x.id !== eu.id).map((x) => primeiroNome(x.nome));
  const situacao = conversa.status === "aguardando" ? "Aguardando na fila"
    : conversa.status === "encerrada" ? `Encerrada${conversa.responsavel ? ` · ${conversa.responsavel.nome}` : ""}`
    : pode.responsavel ? `Com você${outros.length ? ` e ${listar(outros)}` : ""}`
    : `Com ${listar([conversa.responsavel?.nome ?? "", ...(pode.participante ? ["você"] : []), ...outros])}`;
  const vendo = conversa.acompanhantes.filter((x) => x.id !== eu.id).map((x) => primeiroNome(x.nome));

  const acoes: { icone: NomeIcone; nome: string; fazer: () => void }[] = [];
  if (pode.chamar) acoes.push({ icone: "pessoas", nome: "Chamar colega", fazer: () => setJanela("chamar") });
  if (pode.transferir) acoes.push({ icone: "transferir", nome: conversa.status === "aguardando" ? "Distribuir" : "Transferir", fazer: () => setJanela("transferir") });
  if (pode.encerrar) acoes.push({ icone: "encerrar", nome: "Encerrar", fazer: () => setJanela("encerrar") });

  // a versão real já chegou pelo tempo real antes da resposta do envio? então esconde a provisória
  const usadas = new Set<number>();
  const provisorias = pendentes.filter((x) => {
    const real = mensagens.find((m) => m.id > x.aposId && m.autor_id === eu.id && m.tipo === "texto" && m.conteudo === x.texto && !usadas.has(m.id));
    if (real) usadas.add(real.id);
    return !real;
  });
  const ultima = mensagens[mensagens.length - 1];

  return (
    <main className="chat" data-oculto={conversa.meu_acompanhamento === "oculto" || undefined}>
      <header>
        <button className="so-celular redondo" onClick={p.aoVoltar} aria-label="Voltar para a lista"><Icone nome="voltar" /></button>
        <Avatar nome={nome} chave={conversa.contato.id} classe="m" />
        <div className="quem"><h2>{nome}</h2><small>{situacao}{vendo.length > 0 && ` · ${listar(vendo)} ${vendo.length > 1 ? "acompanham" : "acompanha"}`}</small></div>
        {acoes.map((a) => <button key={a.nome} className="redondo so-largo" aria-label={a.nome} title={a.nome} onClick={a.fazer}><Icone nome={a.icone} /></button>)}
        {acoes.length > 0 &&
          <div className="so-celular menu-caixa" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setMenu(false); }}>
            <button className="redondo" aria-label="Mais opções" aria-expanded={menu} onClick={() => setMenu(!menu)}><Icone nome="mais" /></button>
            {menu && <div className="menu">{acoes.map((a) => <button key={a.nome} onClick={() => { setMenu(false); a.fazer(); }}><Icone nome={a.icone} tam={19} />{a.nome}</button>)}</div>}
          </div>}
        <button className="redondo" onClick={p.aoVerLado} aria-label="Ver cliente" title="Dados do cliente"><Icone nome="info" /></button>
      </header>

      {!conversa.pode_ler
        ? <Porta conversa={conversa} ocupado={ocupado} acompanhar={(oculto) => void agir(() => api.acompanhar(id, oculto))} />
        : <>
        {conversa.meu_acompanhamento && !pode.dentro && conversa.status !== "aguardando" &&
          <div className="vigia" data-modo={conversa.meu_acompanhamento} role="status">
            <Icone nome={conversa.meu_acompanhamento === "oculto" ? "oculto" : "olho"} tam={20} />
            <span><b>{conversa.meu_acompanhamento === "oculto" ? "Modo oculto." : "Você está acompanhando."}</b> {conversa.meu_acompanhamento === "oculto" ? "A equipe não vê você. A auditoria registra." : "A equipe vê que você está aqui."}</span>
            {pode.entrar && <button className="texto" disabled={ocupado} onClick={() => void agir(() => api.chamarColega(id, eu.id))}>Entrar na conversa</button>}
            <button className="texto" disabled={ocupado} onClick={() => void agir(() => api.pararDeAcompanhar(id))}>Parar</button>
          </div>}
        <div className="mensagens" role="log" aria-label="Mensagens" ref={rolagem} onScroll={rolou}>
          {temAntes && <button className="bt leve antes" onClick={() => void carregarAntes()}>Carregar mensagens anteriores</button>}
          {!carregada && <div className="esqueletos" aria-hidden><i /><i /><i /><i /></div>}
          {mensagens.map((m, i) => {
            const ant = mensagens[i - 1];
            const novoDia = !ant || dia(ant.criado_em) !== dia(m.criado_em);
            const ponta = novoDia || ant.tipo !== m.tipo || ant.direcao !== m.direcao || ant.autor_id !== m.autor_id;
            const nova = idInicial.current !== null && m.id > idInicial.current;
            return (
              <div key={m.id} className="linha" data-nova={nova || undefined} data-ponta={ponta || undefined}>
                {novoDia && <p className="dia">{diaCurto(m.criado_em, p.agora)}</p>}
                {m.tipo === "sistema" ? <p className="evento">{m.conteudo} · {hora(m.criado_em)}</p>
                  : <div className={`balao ${m.tipo === "nota" ? "nota" : m.direcao}`} data-ponta={ponta || undefined} data-falhou={m.status === "falhou" || undefined}>
                    {m.tipo === "nota" && <b className="autor"><Icone nome="nota" tam={14} />Nota interna · {m.autor_nome}</b>}
                    {m.direcao === "saida" && ponta && m.autor_id !== eu.id && <b className="autor">{m.autor_nome}</b>}
                    <p>{m.conteudo}</p>
                    <span className="meta">{m.status === "falhou" && "Não enviada · "}{hora(m.criado_em)}{m.direcao === "saida" && m.status && <Risquinhos status={m.status} />}</span>
                  </div>}
              </div>
            );
          })}
          {provisorias.map((x, i) => (
            <div key={x.chave} className="linha" data-nova data-ponta={i === 0 && ultima?.autor_id !== eu.id || undefined}>
              <div className="balao saida" data-ponta={(i === 0 && (ultima?.direcao !== "saida" || ultima.autor_id !== eu.id)) || undefined}>
                <p>{x.texto}</p><span className="meta">agora<Risquinhos status="pendente" /></span>
              </div>
            </div>
          ))}
        </div>
        {novasAbaixo && <button className="novas" aria-label="Novas mensagens" onClick={() => {
          rolagem.current!.scrollTo({ top: rolagem.current!.scrollHeight, behavior: "smooth" });
        }}><Icone nome="baixo" /></button>}
        <footer>
          {pode.anotar
            ? <Escrever modo={modoVale} texto={texto} aoDigitar={digitar} aoEnviar={enviar} ocupado={ocupado}
                aoTrocarModo={pode.dentro ? trocarModo : undefined} />
            : conversa.status === "aguardando"
            ? <button className="bt cheio" disabled={ocupado} onClick={() => void assumir()}>Assumir conversa</button>
            : <p>{conversa.status === "encerrada"
                ? "Conversa encerrada. Se o cliente escrever de novo, abre um novo atendimento na fila."
                : "Você só está lendo. Entre na conversa para escrever."}</p>}
        </footer>
      </>}

      {janela === "encerrar" &&
        <Janela titulo="Encerrar conversa?" aoFechar={() => setJanela(null)}>
          <p className="dica">{nome} pode escrever de novo quando quiser: isso abre um novo atendimento na fila.</p>
          <footer><button className="bt leve" onClick={() => setJanela(null)}>Não</button>
            <button className="bt perigo" disabled={ocupado} onClick={() => void encerrar()}>Sim, encerrar</button></footer>
        </Janela>}
      {janela === "transferir" &&
        <Transferir conversa={conversa} eu={eu} aoFechar={() => setJanela(null)} aoConfirmar={async (para, motivo, continuar) => {
          saindo.current = !continuar;
          try { await api.transferir(id, para?.id ?? null, motivo, continuar); }
          catch (e) { saindo.current = false; throw e; }
          avisar(!para ? "Conversa devolvida para a fila." : para.id === eu.id ? "A conversa agora é sua." : `Conversa transferida para ${para.nome}.`);
          if (para?.id === eu.id) p.aoAssumir();
          p.aoMudar();
          if (vivo.current) { setJanela(null); void carregar(); }
        }} />}
      {janela === "chamar" &&
        <Chamar conversa={conversa} eu={eu} aoFechar={() => setJanela(null)} aoEscolher={async (c) => {
          await api.chamarColega(id, c.id);
          avisar(`${c.nome} entrou na conversa.`);
          p.aoMudar();
          if (vivo.current) { setJanela(null); void carregar(); }
        }} />}
    </main>
  );
}

/** Supervisor e gestor escolhem como entrar antes de ler. Não existe leitura sem registro. */
function Porta({ conversa, ocupado, acompanhar }: { conversa: Conversa; ocupado: boolean; acompanhar: (oculto: boolean) => void }) {
  const encerrada = conversa.status === "encerrada";
  return (
    <div className="porta"><div>
      <span className="selo"><Icone nome="cadeado" tam={30} /></span>
      <h3>{encerrada ? "Conversa encerrada" : `Conversa com ${conversa.responsavel?.nome}`}</h3>
      <p>{encerrada ? "Abrir o histórico fica registrado na auditoria." : "Escolha como acompanhar. Nos dois modos, a auditoria registra."}</p>
      {encerrada
        ? <button className="bt" disabled={ocupado} onClick={() => acompanhar(true)}>Abrir histórico</button>
        : <div className="escolhas">
            <button disabled={ocupado} onClick={() => acompanhar(false)}><Icone nome="olho" tam={26} /><b>Acompanhar</b><small>A equipe vê você e suas notas internas.</small></button>
            <button disabled={ocupado} onClick={() => acompanhar(true)}><Icone nome="oculto" tam={26} /><b>Modo oculto</b><small>Ninguém na conversa fica sabendo.</small></button>
          </div>}
    </div></div>
  );
}
