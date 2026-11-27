import { type FormEvent, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Usuario } from "../tipos";
import { Auditoria, type FiltroTela, SEM_FILTRO } from "./Auditoria";
import { Icone } from "./Icones";
import { Janela } from "./Janela";
import { Usuarios } from "./Usuarios";

export type AbaAdmin = "usuarios" | "auditoria";
export interface Abrir { aba: AbaAdmin; filtro?: Partial<FiltroTela> }

interface Props { eu: Usuario; abrir: Abrir; agora: number; avisar: (t: string) => void; aoFechar: () => void }

/** Tela cheia por cima do atendimento: o tempo real continua rodando por baixo. */
export function Administracao({ eu, abrir, agora, avisar, aoFechar }: Props) {
  const [aba, setAba] = useState<AbaAdmin>(abrir.aba);
  const [filtro, setFiltro] = useState<FiltroTela>({ ...SEM_FILTRO, ...abrir.filtro });
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setAba(abrir.aba);
    setFiltro({ ...SEM_FILTRO, ...abrir.filtro });
  }, [abrir]);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>("[aria-selected=true]")?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector("dialog[open]")) aoFechar(); };
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [aoFechar]);

  return (
    <div className="admin" ref={ref} role="region" aria-label="Administração">
      <header>
        <button className="redondo" onClick={aoFechar} aria-label="Voltar ao atendimento" title="Voltar ao atendimento"><Icone nome="voltar" /></button>
        <h2>Administração</h2>
        <div className="segmentos" role="tablist">
          <button role="tab" aria-selected={aba === "usuarios"} onClick={() => setAba("usuarios")}>Usuários</button>
          <button role="tab" aria-selected={aba === "auditoria"} onClick={() => setAba("auditoria")}>Auditoria</button>
        </div>
      </header>
      <div className="admin-corpo">
        {aba === "usuarios"
          ? <Usuarios eu={eu} agora={agora} avisar={avisar}
              aoAuditar={(u) => { setFiltro({ ...SEM_FILTRO, pessoa: String(u.id) }); setAba("auditoria"); }} />
          : <Auditoria filtro={filtro} setFiltro={setFiltro} agora={agora} />}
      </div>
    </div>
  );
}

export function MinhaSenha({ aoFechar, avisar }: { aoFechar: () => void; avisar: (t: string) => void }) {
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [repetir, setRepetir] = useState("");
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (nova !== repetir) return setErro("A confirmação não bate com a nova senha.");
    if (nova === atual) return setErro("A nova senha precisa ser diferente da atual.");
    setIndo(true); setErro("");
    try {
      await api.trocarMinhaSenha(atual, nova);
      avisar("Senha trocada. Seus outros aparelhos foram desconectados.");
      aoFechar();
    } catch (e) { setErro((e as Error).message); setIndo(false); }
  }

  return (
    <Janela titulo="Trocar minha senha" aoFechar={aoFechar}>
      <form onSubmit={salvar}>
        <label className="campo">Senha atual<input type="password" value={atual} required autoComplete="current-password" autoFocus onChange={(e) => setAtual(e.target.value)} /></label>
        <label className="campo">Nova senha<input type="password" value={nova} required minLength={8} maxLength={200} autoComplete="new-password" onChange={(e) => setNova(e.target.value)} /></label>
        <label className="campo">Repita a nova senha<input type="password" value={repetir} required autoComplete="new-password" onChange={(e) => setRepetir(e.target.value)} /></label>
        <p className="dica">Os outros aparelhos em que você entrou serão desconectados. Este continua.</p>
        {erro && <p className="erro" role="alert">{erro}</p>}
        <footer><button type="button" className="bt leve" onClick={aoFechar}>Cancelar</button><button className="bt" disabled={indo}>Trocar senha</button></footer>
      </form>
    </Janela>
  );
}

/** Menu dos três pontinhos: abre embaixo do botão, fecha no Esc, ao clicar fora ou ao escolher. */
export function Menu({ itens }: { itens: [string, () => void][] }) {
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    ref.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    const fora = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setAberto(false); };
    const tecla = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setAberto(false); ref.current?.querySelector<HTMLElement>("button")?.focus(); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const opcoes = [...(ref.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])];
        const i = opcoes.indexOf(document.activeElement as HTMLElement);
        opcoes[(i + (e.key === "ArrowDown" ? 1 : -1) + opcoes.length) % opcoes.length]?.focus();
      }
    };
    addEventListener("mousedown", fora); addEventListener("keydown", tecla);
    return () => { removeEventListener("mousedown", fora); removeEventListener("keydown", tecla); };
  }, [aberto]);
  return (
    <div className="menu-caixa" ref={ref}>
      <button className="redondo" aria-haspopup="menu" aria-expanded={aberto} aria-label="Mais opções" title="Mais opções"
        onClick={() => setAberto(!aberto)}><Icone nome="mais" /></button>
      {aberto && (
        <ul className="menu" role="menu">
          {itens.map(([rotulo, fazer]) => (
            <li key={rotulo} role="none"><button role="menuitem" onClick={() => { setAberto(false); fazer(); }}>{rotulo}</button></li>
          ))}
        </ul>
      )}
    </div>
  );
}
