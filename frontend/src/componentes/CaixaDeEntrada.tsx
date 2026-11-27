import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiErro } from "../api";
import { useTempoReal } from "../tempoReal";
import type { Conversa, Evento, Usuario } from "../tipos";
import { type Abrir, Administracao, MinhaSenha } from "./Administracao";
import { CelularCliente } from "./CelularCliente";
import { Chat, type Guardada } from "./Chat";
import { Detalhes } from "./Detalhes";
import { Icone } from "./Icones";
import { type Aba, ListaConversas } from "./ListaConversas";

interface Props { eu: Usuario; simulador: boolean; aoSair: () => Promise<void>; aoMudarPerfil: () => void }

export function CaixaDeEntrada({ eu, simulador, aoSair, aoMudarPerfil }: Props) {
  const [fila, setFila] = useState<Conversa[] | null>(null);
  const [andamento, setAndamento] = useState<Conversa[]>([]);
  const [encerradas, setEncerradas] = useState<Conversa[] | null>(null);
  const [aba, setAba] = useState<Aba>("fila");
  const [abertaId, setAbertaId] = useState<number | null>(null);
  const [versao, setVersao] = useState(0);            // muda quando a conversa aberta precisa recarregar
  const [versaoSim, setVersaoSim] = useState(0);
  const [painel, setPainel] = useState<"lista" | "chat" | "lado">("lista"); // só no celular
  const [lado, setLado] = useState<"cliente" | "celular">(simulador ? "celular" : "cliente");
  const [ladoAberto, setLadoAberto] = useState(true); // só no computador
  const [inicial, setInicial] = useState<Conversa | null>(null);
  const [detalhe, setDetalhe] = useState<Conversa | null>(null);
  const [toast, setToast] = useState("");
  const [admin, setAdmin] = useState<Abrir | null>(null);
  const [minhaSenha, setMinhaSenha] = useState(false);
  const [agora, setAgora] = useState(Date.now());
  const rascunhos = useRef(new Map<string, string>());
  const guardadas = useRef(new Map<number, Guardada>());
  const pedido = useRef(0);
  const abaAtual = useRef(aba); abaAtual.current = aba;
  const abertaAtual = useRef(abertaId); abertaAtual.current = abertaId;

  const avisar = useCallback((t: string) => setToast(t), []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 5000);
    return () => clearTimeout(t);
  }, [toast]);
  useEffect(() => { const t = setInterval(() => setAgora(Date.now()), 15000); return () => clearInterval(t); }, []);

  const recarregar = useCallback(async () => {
    const meu = ++pedido.current;
    try {
      const [f, a, e] = await Promise.all([
        api.conversas("aguardando"), api.conversas("em_atendimento"),
        abaAtual.current === "encerradas" ? api.conversas("encerrada") : null,
      ]);
      if (meu !== pedido.current) return; // já saiu um pedido mais novo
      setFila(f); setAndamento(a); if (e) setEncerradas(e);
      setAgora(Date.now());
    } catch (e) {
      if (meu === pedido.current && !(e instanceof ApiErro && e.status === 401)) avisar((e as Error).message);
    }
  }, [avisar]);

  useEffect(() => { void recarregar(); }, [aba, recarregar]);

  // rajada de eventos vira uma recarga só
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const agendar = useCallback(() => {
    timer.current ??= setTimeout(() => { timer.current = undefined; void recarregar(); }, 120);
  }, [recarregar]);
  useEffect(() => () => { clearTimeout(timer.current); timer.current = undefined; }, []);

  const ligacao = useTempoReal((e: Evento) => {
    if (e.tipo === "perfil") { guardadas.current.clear(); aoMudarPerfil(); }
    if (e.tipo !== "conversa" || e.conversa_id === abertaAtual.current) setVersao((v) => v + 1);
    setVersaoSim((v) => v + 1);
    agendar();
  });

  const ehMinha = (c: Conversa) => c.responsavel?.id === eu.id || c.participantes.some((x) => x.id === eu.id);
  const minhas = andamento.filter(ehMinha);
  const equipe = andamento.filter((c) => !ehMinha(c));
  const pendentes = minhas.filter((c) => c.sem_resposta > 0).length;
  const total = (fila?.length ?? 0) + pendentes;
  useEffect(() => { document.title = `${total ? `(${total}) ` : ""}Central de Atendimento`; }, [total]);

  const abrir = (c: Conversa) => { setInicial(c); setAbertaId(c.id); setDetalhe(c); setPainel("chat"); };
  const verLado = () => {
    if (matchMedia("(max-width: 900px)").matches) { setLado("cliente"); setPainel("lado"); } else setLadoAberto((v) => !v);
  };
  const fechar = useCallback((motivo?: string) => {
    setAbertaId(null); setDetalhe(null); setPainel("lista");
    if (motivo) avisar(motivo);
  }, [avisar]);

  const fecharAdmin = useCallback(() => setAdmin(null), []);

  return (
    <div className="app" data-painel={painel} data-lado={ladoAberto ? "aberto" : "fechado"}>
      <ListaConversas {...{ eu, fila, minhas, equipe, encerradas, aba, setAba, abertaId, abrir, agora, ligacao, pendentes }}
        aoSair={() => aoSair().catch((e) => avisar((e as Error).message))} aoAdmin={setAdmin} aoMinhaSenha={() => setMinhaSenha(true)} />
      {abertaId === null
        ? <main className="chat vazio"><div>
            <img src="/icone.svg" alt="" width="72" height="72" />
            <h2>Nenhuma conversa aberta</h2>
            <p>{fila?.length ? "Escolha alguém da fila para começar a atender." : "A fila está vazia. Novas mensagens aparecem aqui na hora."}</p>
          </div></main>
        : <Chat key={abertaId} id={abertaId} eu={eu} inicial={inicial} versao={versao} agora={agora} rascunhos={rascunhos.current} guardadas={guardadas.current}
            aoDetalhe={setDetalhe} aoFechar={fechar} aoMudar={agendar} avisar={avisar}
            aoAssumir={() => setAba("minhas")} aoVoltar={() => setPainel("lista")} aoVerLado={verLado} />}
      <aside className="lado" {...(!ladoAberto && painel !== "lado" ? { inert: "" } : {})}>
        <header>
          <button className="so-celular redondo" onClick={() => setPainel(abertaId ? "chat" : "lista")} aria-label="Voltar"><Icone nome="voltar" /></button>
          <div className="segmentos" role="tablist">
            <button role="tab" aria-selected={lado === "cliente"} onClick={() => setLado("cliente")}>Cliente</button>
            {simulador && <button role="tab" aria-selected={lado === "celular"} onClick={() => setLado("celular")}>Simulador</button>}
          </div>
        </header>
        {lado === "celular" && simulador
          ? <CelularCliente versao={versaoSim} telefoneAberto={detalhe?.contato.telefone ?? null}
              alheia={!!detalhe && (!detalhe.pode_ler || detalhe.meu_acompanhamento !== null)} />
          : <Detalhes conversa={detalhe} agora={agora} eu={eu} avisar={avisar} aoMudar={() => { setVersao((v) => v + 1); agendar(); }}
              aoAuditar={(id) => setAdmin({ aba: "auditoria", filtro: { atendimento: String(id) } })} />}
      </aside>
      {admin && eu.perfil === "gestor" && <Administracao eu={eu} abrir={admin} agora={agora} avisar={avisar} aoFechar={fecharAdmin} />}
      {minhaSenha && <MinhaSenha avisar={avisar} aoFechar={() => setMinhaSenha(false)} />}
      <div className="toast" role="status" data-visivel={!!toast}>{toast}</div>
    </div>
  );
}
