import { type FormEvent, useState } from "react";
import { api } from "../api";
import type { Usuario } from "../tipos";

const CONTAS_DEMO = [
  ["Ana", "atendente", "ana@demo.example"], ["Bruno", "atendente", "bruno@demo.example"],
  ["Sérgio", "supervisor", "supervisor@demo.example"], ["Gabriela", "gestor", "gestor@demo.example"],
] as const;

export function Login({ aviso, demo, aoEntrar }: { aviso?: string; demo: boolean; aoEntrar: (u: Usuario) => void }) {
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    setIndo(true); setErro("");
    try { aoEntrar(await api.entrar(email, senha)); }
    catch (e) { setErro((e as Error).message); setIndo(false); }
  }

  return (
    <main className="login">
      <form onSubmit={enviar}>
        <img src="/icone.svg" alt="" width="40" height="40" />
        <h1>Central de Atendimento</h1>
        {aviso && <p className="aviso" role="status">{aviso}</p>}
        <label>E-mail<input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>Senha<input type="password" autoComplete="current-password" required value={senha} onChange={(e) => setSenha(e.target.value)} /></label>
        {erro && <p className="erro" role="alert">{erro}</p>}
        <button className="bt cheio" disabled={indo}>{indo ? "Entrando…" : "Entrar"}</button>
        {demo && (
          <fieldset>
            <legend>Contas de demonstração</legend>
            {CONTAS_DEMO.map(([nome, perfil, mail]) => (
              <button type="button" key={mail} onClick={() => { setEmail(mail); setSenha("demo12345"); }}>
                {nome} <small>{perfil}</small>
              </button>
            ))}
          </fieldset>
        )}
      </form>
    </main>
  );
}
