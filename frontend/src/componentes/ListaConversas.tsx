import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Ligacao } from "../tempoReal";
import { aplicarTema, estaEscuro, temaSalvo } from "../tema";
import type { Canal, Conversa, Usuario } from "../tipos";
import { combina, duracao, horaOuDia, nomeDe, primeiroNome, urgencia } from "../util";
import { type Abrir, Menu } from "./Administracao";
import { ConectarWhatsapp } from "./ConectarWhatsapp";
import { Avatar, Icone } from "./Icones";

export type Aba = "fila" | "minhas" | "equipe" | "encerradas";

interface Props {
  eu: Usuario; fila: Conversa[] | null; minhas: Conversa[]; equipe: Conversa[]; encerradas: Conversa[] | null;
  aba: Aba; setAba: (a: Aba) => void; abertaId: number | null; abrir: (c: Conversa) => void;
  agora: number; ligacao: Ligacao; pendentes: number; aoSair: () => void;
  aoAdmin: (a: Abrir) => void; aoMinhaSenha: () => void;
}

const VAZIO: Record<Aba, string> = {
  fila: "Ninguém esperando.", minhas: "Você não tem conversas em andamento.",
  equipe: "Nenhum colega em atendimento.", encerradas: "Nenhuma conversa encerrada.",
};

/** Quando a ordem muda, cada item desliza do lugar antigo para o novo. */
function useDeslizar(ids: string) {
  const ul = useRef<HTMLUListElement>(null);
  const antes = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    const agora = new Map<string, number>();
    const parado = matchMedia("(prefers-reduced-motion: reduce)").matches;
    for (const li of ul.current!.querySelectorAll<HTMLElement>("li[data-id]")) {
      const id = li.dataset.id!;
      agora.set(id, li.offsetTop);
      const de = antes.current.get(id);
      if (parado || antes.current.size === 0) continue;
      if (de === undefined) li.animate([{ opacity: 0, transform: "translateY(-10px)" }, { opacity: 1, transform: "none" }], { duration: 220, easing: "ease-out" });
      else if (de !== li.offsetTop) li.animate([{ transform: `translateY(${de - li.offsetTop}px)` }, { transform: "none" }], { duration: 260, easing: "cubic-bezier(.2,.8,.2,1)" });
    }
    antes.current = agora;
  }, [ids]);
  return ul;
}

const FORA = new Set<Canal["estado"]>(["close", "connecting", "inexistente", "erro"]);

/** Situação do número de WhatsApp. Só existe para a empresa dona do número (as outras recebem 404). */
function useCanal() {
  const [canal, setCanal] = useState<Canal | null>(null);
  useEffect(() => {
    let vale = true;
    const conferir = () => api.canal().then((c) => vale && setCanal(c), () => {});
    void conferir();
    const t = setInterval(conferir, 60_000);
    return () => { vale = false; clearInterval(t); };
  }, []);
  return [canal, setCanal] as const;
}

export function ListaConversas(p: Props) {
  const [busca, setBusca] = useState("");
  const [tema, setTema] = useState(temaSalvo);
  const todos = { fila: p.fila, minhas: p.fila && p.minhas, equipe: p.fila && p.equipe, encerradas: p.encerradas }[p.aba];
  const itens = todos?.filter((c) => combina(c, busca));
  const abas: [Aba, string, number][] = [["fila", "Fila", p.fila?.length ?? 0], ["minhas", "Minhas", p.pendentes]];
  if (p.eu.perfil !== "atendente") abas.push(["equipe", "Equipe", 0]);
  abas.push(["encerradas", "Encerradas", 0]);
  const escuro = estaEscuro(tema);
  const [canal, setCanal] = useCanal();
  const [conectando, setConectando] = useState(false);
  const gestor = p.eu.perfil === "gestor";
  const evolution = canal?.provedor === "evolution";

  function trocarTema() {
    const novo = escuro ? "claro" : "escuro";
    aplicarTema(novo); setTema(novo);
  }

  return (
    <nav className="lista" aria-label="Conversas">
      <header>
        <Avatar nome={p.eu.nome} chave={p.eu.id} online={p.ligacao === "ligado"} />
        <div className="quem"><strong>{p.eu.nome}</strong><small>{p.eu.perfil}</small></div>
        {gestor && evolution &&
          <button className="redondo" onClick={() => setConectando(true)} aria-label="WhatsApp da empresa" title="WhatsApp da empresa"
            data-alerta={FORA.has(canal.estado) || undefined}><Icone nome="celular" /></button>}
        <button className="redondo" onClick={trocarTema} aria-label={escuro ? "Usar tema claro" : "Usar tema escuro"} title={escuro ? "Tema claro" : "Tema escuro"}><Icone nome={escuro ? "sol" : "lua"} /></button>
        <button className="redondo" onClick={p.aoSair} aria-label="Sair" title="Sair"><Icone nome="sair" /></button>
        <Menu itens={[
          ...(gestor ? [["Usuários", () => p.aoAdmin({ aba: "usuarios" })], ["Auditoria", () => p.aoAdmin({ aba: "auditoria" })]] as [string, () => void][] : []),
          ["Trocar minha senha", p.aoMinhaSenha],
        ]} />
      </header>
      {p.ligacao === "caiu" && <p className="faixa" role="alert">Sem conexão em tempo real. Reconectando…</p>}
      {evolution && FORA.has(canal.estado) && (gestor
        ? <button className="faixa perigo" onClick={() => setConectando(true)}>WhatsApp desconectado: as mensagens dos clientes não estão chegando. <u>Conectar</u></button>
        : <p className="faixa perigo" role="alert">WhatsApp desconectado: as mensagens dos clientes não estão chegando. Avise o gestor.</p>)}
      {conectando && <ConectarWhatsapp aoFechar={() => setConectando(false)} aoMudar={setCanal} />}
      <label className="busca"><Icone nome="busca" tam={18} />
        <input type="search" aria-label="Pesquisar conversas" placeholder="Pesquisar nome, número ou mensagem" value={busca} onChange={(e) => setBusca(e.target.value)} />
      </label>
      <div className="abas" role="tablist">
        {abas.map(([id, nome, n]) => (
          <button key={id} role="tab" aria-selected={p.aba === id} onClick={() => p.setAba(id)}>
            {nome}{n > 0 && <span className="conta">{n}</span>}
          </button>
        ))}
      </div>
      <Itens key={p.aba} {...p} itens={itens ?? null} vazio={busca ? "Nada encontrado." : VAZIO[p.aba]} />
    </nav>
  );
}

function Itens({ itens, vazio, aba, abertaId, abrir, agora }: Props & { itens: Conversa[] | null; vazio: string }) {
  const ul = useDeslizar(itens?.map((c) => c.id).join() ?? "");
  return (
    <ul ref={ul}>
      {!itens && [0, 1, 2, 3].map((i) => <li key={i} className="esqueleto" aria-hidden><i /><b /><s /></li>)}
      {itens?.length === 0 && <li className="nada">{vazio}</li>}
      {itens?.map((c) => {
        const esperando = c.status === "aguardando";
        return (
          <li key={c.id} data-id={c.id}>
            <button className="item" aria-current={c.id === abertaId} onClick={() => abrir(c)}
              data-urgencia={esperando ? urgencia(c.na_fila_desde, agora) : undefined}
              data-pendente={(c.status === "em_atendimento" && c.sem_resposta > 0) || undefined}>
              <Avatar nome={nomeDe(c.contato)} chave={c.contato.id} classe="m" />
              <span className="nome">{nomeDe(c.contato)}</span>
              <span className="tempo">{esperando
                ? duracao(c.na_fila_desde, agora).replace(/^(?!agora)/, "espera ").replace("agora", "chegou agora")
                : horaOuDia(c.ultima_mensagem_em, agora)}</span>
              <span className="previa">{c.pode_ler
                ? <>{c.ultima_direcao === "saida" && <Icone nome="seta" tam={14} />}<span>{c.ultima_mensagem}</span></>
                : <><Icone nome="cadeado" tam={14} /><span>{c.responsavel ? `Com ${c.responsavel.nome}` : "Encerrada direto da fila"}</span></>}</span>
              <span className="marcas">
                {c.meu_acompanhamento && <span title={c.meu_acompanhamento === "oculto" ? "Você acompanha em modo oculto" : "Você acompanha"}><Icone nome={c.meu_acompanhamento === "oculto" ? "oculto" : "olho"} tam={16} /></span>}
                {c.participantes.length > 0 && !esperando && <span title={`Também na conversa: ${c.participantes.map((x) => x.nome).join(", ")}`}><Icone nome="pessoas" tam={16} /></span>}
                {c.status === "em_atendimento" && c.sem_resposta > 0 &&
                  <span className="conta" aria-label={`${c.sem_resposta} sem resposta`}>{c.sem_resposta}</span>}
              </span>
              {c.pode_ler && (aba === "equipe" || aba === "encerradas") &&
                <span className="dono">{c.responsavel ? primeiroNome(c.responsavel.nome) : "encerrada direto da fila"}</span>}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
