import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { Perfil, Usuario, UsuarioAdmin } from "../tipos";
import { horaOuDia } from "../util";
import { Avatar, Icone } from "./Icones";
import { Janela } from "./Janela";

const PERFIS: [Perfil, string][] = [
  ["atendente", "Atende a fila e as conversas em que é chamado."],
  ["supervisor", "Vê a equipe, transfere e acompanha conversas."],
  ["gestor", "Tudo, mais usuários, auditoria e o WhatsApp da empresa."],
];

/** Senha temporária legível: sem 0/O nem 1/l, que confundem quem vai digitar. */
export function gerarSenha(tamanho = 12): string {
  const letras = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789";
  const sorteio = crypto.getRandomValues(new Uint32Array(tamanho));
  return Array.from(sorteio, (n) => letras[n % letras.length]).join("");
}

interface Props { eu: Usuario; agora: number; avisar: (t: string) => void; aoAuditar: (u: UsuarioAdmin) => void }

export function Usuarios({ eu, agora, avisar, aoAuditar }: Props) {
  const [lista, setLista] = useState<UsuarioAdmin[] | null>(null);
  const [erro, setErro] = useState("");
  const [editando, setEditando] = useState<UsuarioAdmin | null>(null);
  const [criando, setCriando] = useState(false);

  const carregar = useCallback(() => {
    api.usuariosAdmin().then((l) => { setLista(l); setErro(""); }, (e: Error) => setErro(e.message));
  }, []);
  // quem está online muda sem aviso: atualiza sozinho e ao voltar para a aba
  useEffect(() => {
    carregar();
    const t = setInterval(carregar, 15_000);
    addEventListener("focus", carregar);
    return () => { clearInterval(t); removeEventListener("focus", carregar); };
  }, [carregar]);

  const ativos = lista?.filter((u) => u.ativo).length ?? 0;
  return (
    <section className="admin-secao" aria-label="Usuários">
      <div className="admin-barra">
        <p>{lista ? `${ativos} ativo${ativos === 1 ? "" : "s"}${lista.length > ativos ? ` · ${lista.length - ativos} desativado${lista.length - ativos === 1 ? "" : "s"}` : ""}` : ""}</p>
        <button className="bt" onClick={() => setCriando(true)}><Icone nome="pessoas" tam={18} /> Novo usuário</button>
      </div>
      {erro && <p className="erro" role="alert">{erro}</p>}
      {!lista && !erro && <p className="nada">Carregando…</p>}
      <ul className="usuarios">
        {lista?.map((u) => (
          <li key={u.id} data-inativo={!u.ativo || undefined}>
            <button className="usuario" onClick={() => setEditando(u)} aria-label={`Editar ${u.nome}`}>
              <Avatar nome={u.nome} chave={u.id} online={u.online} />
              <span className="quem"><b>{u.nome}{u.id === eu.id && <small> (você)</small>}</b><small>{u.email}</small></span>
              <span className={`chip ${u.perfil}`}>{u.perfil}</span>
              <span className="acesso">
                {!u.ativo ? <b className="inativo">desativado</b>
                  : u.online ? <b className="on">online agora</b>
                  : <small>{u.ultimo_acesso ? `último acesso ${horaOuDia(u.ultimo_acesso, agora)}` : "nunca entrou"}</small>}
                {u.ativo && u.sessoes_ativas > 0 && <small>{u.sessoes_ativas} {u.sessoes_ativas === 1 ? "aparelho conectado" : "aparelhos conectados"}</small>}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {criando && <NovoUsuario aoFechar={() => setCriando(false)} aoCriar={(u) => { setCriando(false); avisar(`${u.nome} foi criado(a).`); carregar(); }} />}
      {editando && <EditarUsuario u={editando} eu={eu} avisar={avisar}
        aoFechar={() => setEditando(null)} aoMudar={() => { carregar(); }} aoAuditar={() => { setEditando(null); aoAuditar(editando); }} />}
    </section>
  );
}

function EscolherPerfil({ valor, aoMudar, travado }: { valor: Perfil; aoMudar: (p: Perfil) => void; travado?: boolean }) {
  return (
    <fieldset className="perfis" disabled={travado}>
      <legend>Perfil</legend>
      {PERFIS.map(([p, ajuda]) => (
        <label key={p} className="pessoa" data-marcada={valor === p || undefined}>
          <input type="radio" name="perfil" checked={valor === p} onChange={() => aoMudar(p)} />
          <span className="quem"><b>{p}</b><small>{ajuda}</small></span>
        </label>
      ))}
    </fieldset>
  );
}

function CampoSenha({ valor, aoMudar, rotulo }: { valor: string; aoMudar: (s: string) => void; rotulo: string }) {
  return (
    <label className="campo">{rotulo}
      <span className="com-botao">
        <input value={valor} minLength={8} maxLength={200} required autoComplete="new-password" spellCheck={false}
          onChange={(e) => aoMudar(e.target.value)} />
        <button type="button" className="bt leve" onClick={() => aoMudar(gerarSenha())}>Gerar</button>
      </span>
      <small className="dica">Mínimo de 8 caracteres. Passe para a pessoa por um canal seguro.</small>
    </label>
  );
}

function NovoUsuario({ aoFechar, aoCriar }: { aoFechar: () => void; aoCriar: (u: Usuario) => void }) {
  const [nome, setNome] = useState("");
  const [email, setEmail] = useState("");
  const [perfil, setPerfil] = useState<Perfil>("atendente");
  const [senha, setSenha] = useState(gerarSenha);
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);

  async function salvar(e: FormEvent) {
    e.preventDefault();
    setIndo(true); setErro("");
    try { aoCriar(await api.criarUsuario({ nome: nome.trim(), email: email.trim(), senha, perfil })); }
    catch (e) { setErro((e as Error).message); setIndo(false); }
  }

  return (
    <Janela titulo="Novo usuário" aoFechar={aoFechar}>
      <form onSubmit={salvar}>
        <label className="campo">Nome<input value={nome} required minLength={2} maxLength={120} autoFocus onChange={(e) => setNome(e.target.value)} /></label>
        <label className="campo">E-mail<input type="email" value={email} required onChange={(e) => setEmail(e.target.value)} /></label>
        <EscolherPerfil valor={perfil} aoMudar={setPerfil} />
        <CampoSenha valor={senha} aoMudar={setSenha} rotulo="Senha inicial" />
        {erro && <p className="erro" role="alert">{erro}</p>}
        <footer><button type="button" className="bt leve" onClick={aoFechar}>Cancelar</button><button className="bt" disabled={indo}>Criar</button></footer>
      </form>
    </Janela>
  );
}

interface Editar { u: UsuarioAdmin; eu: Usuario; avisar: (t: string) => void; aoFechar: () => void; aoMudar: () => void; aoAuditar: () => void }

function EditarUsuario({ u, eu, avisar, aoFechar, aoMudar, aoAuditar }: Editar) {
  const voce = u.id === eu.id;
  const [nome, setNome] = useState(u.nome);
  const [perfil, setPerfil] = useState(u.perfil);
  const [senha, setSenha] = useState("");
  const [trocandoSenha, setTrocandoSenha] = useState(false);
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);

  async function fazer(acao: () => Promise<unknown>, ok: string, fechar = true) {
    setIndo(true); setErro("");
    try { await acao(); avisar(ok); aoMudar(); if (fechar) aoFechar(); }
    catch (e) { setErro((e as Error).message); }
    setIndo(false);
  }

  function salvar(e: FormEvent) {
    e.preventDefault();
    const dados: { nome?: string; perfil?: Perfil } = {};
    if (nome.trim() !== u.nome) dados.nome = nome.trim();
    if (perfil !== u.perfil) dados.perfil = perfil;
    if (!Object.keys(dados).length) return aoFechar();
    void fazer(() => api.atualizarUsuario(u.id, dados), "Alterações salvas.");
  }

  const ativar = () => {
    if (u.ativo && !confirm(`Desativar ${u.nome}? A pessoa sai na hora de todos os aparelhos e das conversas em que foi chamada.`)) return;
    void fazer(() => api.atualizarUsuario(u.id, { ativo: !u.ativo }), u.ativo ? `${u.nome} foi desativado(a).` : `${u.nome} foi reativado(a).`);
  };
  const derrubar = () => {
    if (!confirm(`Desconectar ${u.nome} de todos os aparelhos? A pessoa precisará entrar de novo.`)) return;
    void fazer(() => api.encerrarSessoes(u.id), `${u.nome} foi desconectado(a).`);
  };
  const redefinir = (e: FormEvent) => {
    e.preventDefault();
    void fazer(() => api.redefinirSenha(u.id, senha), `Senha de ${u.nome} redefinida. Os aparelhos dela foram desconectados.`);
  };

  return (
    <Janela titulo={voce ? "Sua conta" : u.nome} aoFechar={aoFechar}>
      <form onSubmit={salvar}>
        <p className="dica">{u.email}</p>
        <label className="campo">Nome<input value={nome} required minLength={2} maxLength={120} onChange={(e) => setNome(e.target.value)} /></label>
        <EscolherPerfil valor={perfil} aoMudar={setPerfil} travado={voce || !u.ativo} />
        {voce && <p className="dica">Você não pode mudar o próprio perfil nem desativar a própria conta.</p>}
        <footer><button type="button" className="bt leve" onClick={aoAuditar}><Icone nome="escudo" tam={18} /> Ver na auditoria</button>
          <button className="bt" disabled={indo}>Salvar</button></footer>
      </form>

      {!voce && (
        <div className="zona">
          {trocandoSenha
            ? <form onSubmit={redefinir}>
                <CampoSenha valor={senha} aoMudar={setSenha} rotulo="Nova senha" />
                <footer><button type="button" className="bt leve" onClick={() => setTrocandoSenha(false)}>Cancelar</button>
                  <button className="bt" disabled={indo}>Redefinir senha</button></footer>
              </form>
            : <div className="acoes">
                {u.ativo && <button className="bt leve" disabled={indo} onClick={() => { setSenha(gerarSenha()); setTrocandoSenha(true); }}><Icone nome="chave" tam={18} /> Redefinir senha</button>}
                {u.ativo && u.sessoes_ativas > 0 && <button className="bt leve" disabled={indo} onClick={derrubar}><Icone nome="sair" tam={18} /> Desconectar dos aparelhos</button>}
                <button className={`bt ${u.ativo ? "perigo" : ""}`} disabled={indo} onClick={ativar}>{u.ativo ? "Desativar conta" : "Reativar conta"}</button>
              </div>}
        </div>
      )}
      {erro && <p className="erro" role="alert">{erro}</p>}
    </Janela>
  );
}
