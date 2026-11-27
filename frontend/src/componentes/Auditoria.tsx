import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { ACOES, type Categoria, descrever, limiteDoDia } from "../auditoria";
import type { EventoAuditoria, FiltrosAuditoria, UsuarioAdmin } from "../tipos";
import { diaCurto, hora } from "../util";
import { Icone, type NomeIcone } from "./Icones";

export interface FiltroTela { acao: string; pessoa: string; de: string; ate: string; atendimento: string }
export const SEM_FILTRO: FiltroTela = { acao: "", pessoa: "", de: "", ate: "", atendimento: "" };

const GRUPOS: [Categoria, string][] = [
  ["acesso", "Acesso"], ["equipe", "Equipe"], ["atendimento", "Atendimento"],
  ["supervisao", "Supervisão"], ["whatsapp", "WhatsApp"], ["auditoria", "Auditoria"],
];
const ICONE: Record<Categoria, NomeIcone> = {
  acesso: "chave", equipe: "pessoas", atendimento: "transferir", supervisao: "olho", whatsapp: "celular", auditoria: "escudo",
};

function paraApi(f: FiltroTela): FiltrosAuditoria {
  const n = Number(f.atendimento);
  return {
    acao: f.acao || undefined,
    pessoa_id: f.pessoa ? Number(f.pessoa) : undefined,
    ...(f.atendimento && Number.isInteger(n) && n > 0 ? { alvo_tipo: "conversa", alvo_id: String(n) } : {}),
    desde: limiteDoDia(f.de, false),
    ate: limiteDoDia(f.ate, true),
  };
}

interface Props { filtro: FiltroTela; setFiltro: (f: FiltroTela) => void; agora: number }

export function Auditoria({ filtro, setFiltro, agora }: Props) {
  const [eventos, setEventos] = useState<EventoAuditoria[] | null>(null);
  const [temMais, setTemMais] = useState(false);
  const [erro, setErro] = useState("");
  const [carregando, setCarregando] = useState(false);
  const [usuarios, setUsuarios] = useState<UsuarioAdmin[]>([]);
  const [atendimento, setAtendimento] = useState(filtro.atendimento); // digitado: espera parar de digitar
  const pedido = useRef(0);
  const filtros = useMemo(() => paraApi(filtro), [filtro]);

  useEffect(() => { api.usuariosAdmin().then(setUsuarios, () => {}); }, []);
  const nomes = useMemo(() => new Map(usuarios.map((u) => [u.id, u.nome])), [usuarios]);

  const buscar = useCallback(async (antesDe?: number) => {
    const meu = ++pedido.current;
    setCarregando(true); setErro("");
    try {
      const lote = await api.auditoria(filtros, antesDe);
      if (meu !== pedido.current) return; // filtro mudou no meio: descarta a resposta velha
      setEventos((atuais) => antesDe ? [...(atuais ?? []), ...lote] : lote);
      setTemMais(lote.length === 50);
    } catch (e) { if (meu === pedido.current) setErro((e as Error).message); }
    if (meu === pedido.current) setCarregando(false);
  }, [filtros]);

  useEffect(() => { setEventos(null); void buscar(); }, [buscar]);
  useEffect(() => { setAtendimento(filtro.atendimento); }, [filtro.atendimento]);
  useEffect(() => {
    if (atendimento === filtro.atendimento) return;
    const t = setTimeout(() => setFiltro({ ...filtro, atendimento }), 400);
    return () => clearTimeout(t);
  }, [atendimento, filtro, setFiltro]);

  const mudar = (campo: keyof FiltroTela, valor: string) => setFiltro({ ...filtro, [campo]: valor });
  const filtrando = Object.values(filtro).some(Boolean);

  let diaAnterior = "";
  return (
    <section className="admin-secao" aria-label="Auditoria">
      <form className="filtros" onSubmit={(e) => e.preventDefault()} aria-label="Filtros">
        <label className="campo">O quê
          <select value={filtro.acao} onChange={(e) => mudar("acao", e.target.value)}>
            <option value="">Todas as ações</option>
            {GRUPOS.map(([cat, nome]) => (
              <optgroup key={cat} label={nome}>
                {ACOES.filter(([, , c]) => c === cat).map(([acao, rotulo]) => <option key={acao} value={acao}>{rotulo}</option>)}
              </optgroup>
            ))}
          </select>
        </label>
        <label className="campo">Pessoa
          <select value={filtro.pessoa} onChange={(e) => mudar("pessoa", e.target.value)}>
            <option value="">Todas</option>
            {usuarios.map((u) => <option key={u.id} value={u.id}>{u.nome}{u.ativo ? "" : " (desativado)"}</option>)}
          </select>
        </label>
        <label className="campo">De<input type="date" value={filtro.de} max={filtro.ate || undefined} onChange={(e) => mudar("de", e.target.value)} /></label>
        <label className="campo">Até<input type="date" value={filtro.ate} min={filtro.de || undefined} onChange={(e) => mudar("ate", e.target.value)} /></label>
        <label className="campo curto">Atendimento nº
          <input inputMode="numeric" pattern="[0-9]*" value={atendimento} placeholder="todos" onChange={(e) => setAtendimento(e.target.value.replace(/\D/g, ""))} /></label>
        <div className="filtro-acoes">
          {filtrando && <button type="button" className="bt leve" onClick={() => setFiltro(SEM_FILTRO)}>Limpar</button>}
          <a className="bt leve" href={api.urlExportar(filtros)} download
            onClick={() => setTimeout(() => void buscar(), 1200)} title="Baixa o que está filtrado, em planilha (CSV). Exportar também fica registrado.">
            <Icone nome="baixar" tam={18} /> Exportar CSV</a>
        </div>
      </form>

      <p className="dica nota-auditoria"><Icone nome="cadeado" tam={16} /> Registro permanente: nem o gestor consegue apagar ou alterar um evento, o banco bloqueia.</p>
      {erro && <p className="erro" role="alert">{erro}</p>}
      {eventos === null && !erro && <p className="nada">Carregando…</p>}
      {eventos?.length === 0 && <p className="nada">{filtrando ? "Nada encontrado com esses filtros." : "Nenhum evento ainda."}</p>}

      <ol className="eventos">
        {eventos?.map((e) => {
          const d = descrever(e, nomes);
          const diaEvento = diaCurto(e.criado_em, agora);
          const cabecalho = diaEvento !== diaAnterior ? (diaAnterior = diaEvento) : null;
          return (
            <li key={e.id} data-alerta={d.alerta || undefined}>
              {cabecalho && <h3 className="dia-evento">{cabecalho}</h3>}
              <div className="registro" data-categoria={d.categoria}>
                <span className="ic-evento" aria-hidden><Icone nome={ICONE[d.categoria]} tam={18} /></span>
                <div className="o-que">
                  <p><b>{e.ator_nome ?? "Alguém"}</b> {d.texto}</p>
                  <small>
                    <time dateTime={e.criado_em}>{hora(e.criado_em)}</time>
                    {e.ip && <> · IP {e.ip}</>}
                    {d.conversaId && filtro.atendimento !== String(d.conversaId) &&
                      <> · <button className="link" onClick={() => setFiltro({ ...SEM_FILTRO, atendimento: String(d.conversaId) })}>tudo do atendimento nº {d.conversaId}</button></>}
                  </small>
                </div>
              </div>
            </li>
          );
        })}
      </ol>
      {temMais && <button className="bt leve mais-eventos" disabled={carregando} onClick={() => void buscar(eventos?.at(-1)?.id)}>{carregando ? "Carregando…" : "Carregar mais"}</button>}
    </section>
  );
}
