import { type FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import type { Colega, Conversa, Usuario } from "../tipos";
import { primeiroNome } from "../util";
import { Avatar, Icone } from "./Icones";
import { Janela } from "./Janela";

const FILA = "fila";

function useEquipe() {
  const [equipe, setEquipe] = useState<Colega[] | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    let vale = true;
    api.equipe().then((e) => vale && setEquipe(e), (e: Error) => vale && setErro(e.message));
    return () => { vale = false; };
  }, []);
  // quem está online vem primeiro
  return { equipe: equipe?.slice().sort((a, b) => Number(b.online) - Number(a.online)) ?? null, erro };
}

const carga = (c: Colega) => `${c.perfil} · ${c.em_atendimento ? `${c.em_atendimento} em atendimento` : "livre"}${c.online ? "" : " · offline"}`;

interface Base { conversa: Conversa; eu: Usuario; aoFechar: () => void }

export function Transferir({ conversa, eu, aoFechar, aoConfirmar }:
  Base & { aoConfirmar: (para: Colega | null, motivo: string, continuar: boolean) => Promise<void> }) {
  const { equipe, erro } = useEquipe();
  const [destino, setDestino] = useState<number | typeof FILA | null>(null);
  const [motivo, setMotivo] = useState("");
  const [continuar, setContinuar] = useState(false);
  const [falha, setFalha] = useState("");
  const [indo, setIndo] = useState(false);
  const meu = conversa.responsavel?.id === eu.id;

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (destino === null) return;
    const para = destino === FILA ? null : equipe!.find((c) => c.id === destino)!;
    setIndo(true); setFalha("");
    try { await aoConfirmar(para, motivo.trim(), continuar && !!para); }
    catch (e) { setFalha((e as Error).message); setIndo(false); }
  }

  return (
    <Janela titulo="Transferir conversa" aoFechar={aoFechar}>
      <form onSubmit={enviar}>
        <div className="pessoas" role="radiogroup" aria-label="Para quem">
          {!equipe && !erro && <p className="nada">Carregando equipe…</p>}
          {erro && <p className="erro" role="alert">{erro}</p>}
          {conversa.status === "em_atendimento" &&
            <Opcao marcada={destino === FILA} aoMarcar={() => setDestino(FILA)} nome="Devolver para a fila" detalhe="qualquer pessoa pode assumir"
              figura={<span className="avatar neutro" aria-hidden><Icone nome="fila" /></span>} />}
          {equipe?.filter((c) => c.id !== conversa.responsavel?.id).map((c) => (
            <Opcao key={c.id} marcada={destino === c.id} aoMarcar={() => setDestino(c.id)}
              nome={c.id === eu.id ? "Eu mesmo(a)" : c.nome} detalhe={carga(c)}
              figura={<Avatar nome={c.nome} chave={c.id} online={c.online} />} />
          ))}
        </div>
        <label className="campo">Motivo (só a equipe vê)
          <input value={motivo} maxLength={300} placeholder="Ex.: assunto financeiro" onChange={(e) => setMotivo(e.target.value)} />
        </label>
        {meu && typeof destino === "number" &&
          <label className="marca"><input type="checkbox" checked={continuar} onChange={(e) => setContinuar(e.target.checked)} />
            Continuar na conversa para ajudar</label>}
        {falha && <p className="erro" role="alert">{falha}</p>}
        <footer><button type="button" className="bt leve" onClick={aoFechar}>Cancelar</button>
          <button className="bt" disabled={destino === null || indo}>Transferir</button></footer>
      </form>
    </Janela>
  );
}

function Opcao(p: { marcada: boolean; aoMarcar: () => void; nome: string; detalhe: string; figura: React.ReactNode }) {
  return (
    <label className="pessoa" data-marcada={p.marcada || undefined}>
      <input type="radio" name="destino" checked={p.marcada} onChange={p.aoMarcar} />
      {p.figura}<span className="quem"><b>{p.nome}</b><small>{p.detalhe}</small></span>
    </label>
  );
}

export function Chamar({ conversa, eu, aoFechar, aoEscolher }: Base & { aoEscolher: (c: Colega) => Promise<void> }) {
  const { equipe, erro } = useEquipe();
  const [falha, setFalha] = useState("");
  const [indo, setIndo] = useState(false);
  const ja = new Set([conversa.responsavel?.id, eu.id, ...conversa.participantes.map((p) => p.id)]);
  const livres = equipe?.filter((c) => !ja.has(c.id));

  async function escolher(c: Colega) {
    setIndo(true); setFalha("");
    try { await aoEscolher(c); } catch (e) { setFalha((e as Error).message); setIndo(false); }
  }

  return (
    <Janela titulo="Chamar para a conversa" aoFechar={aoFechar}>
      <p className="dica">Quem entra vê o histórico e responde ao cliente. O responsável continua sendo {conversa.responsavel?.id === eu.id ? "você" : primeiroNome(conversa.responsavel?.nome ?? "")}.</p>
      <div className="pessoas">
        {!equipe && !erro && <p className="nada">Carregando equipe…</p>}
        {livres?.length === 0 && <p className="nada">Todos já estão na conversa.</p>}
        {livres?.map((c) => (
          <button key={c.id} className="pessoa" disabled={indo} onClick={() => void escolher(c)}>
            <Avatar nome={c.nome} chave={c.id} online={c.online} />
            <span className="quem"><b>{c.nome}</b><small>{carga(c)}</small></span><Icone nome="pessoas" />
          </button>
        ))}
      </div>
      {(erro || falha) && <p className="erro" role="alert">{erro || falha}</p>}
    </Janela>
  );
}
