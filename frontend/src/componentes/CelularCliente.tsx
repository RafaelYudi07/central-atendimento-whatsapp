import { type FormEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Contato, Mensagem } from "../tipos";
import { hora, nomeDe } from "../util";
import { Icone } from "./Icones";

const NOVO = "novo";

/** WhatsApp de mentira: aqui você faz o papel do cliente. */
export function CelularCliente({ versao, telefoneAberto, alheia }: { versao: number; telefoneAberto: string | null; alheia: boolean }) {
  const [contatos, setContatos] = useState<Contato[]>([]);
  const [tel, setTel] = useState<string>((!alheia && telefoneAberto) || NOVO);
  const [nome, setNome] = useState("");
  const [numero, setNumero] = useState("");
  const [mensagens, setMensagens] = useState<Mensagem[]>([]);
  const [texto, setTexto] = useState("");
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);
  const rolagem = useRef<HTMLDivElement>(null);
  const [volta, setVolta] = useState(0);

  // conversa que a chefia só acompanha não abre aqui sozinha: mostraria o conteúdo trancado e,
  // ao marcar como lida, entregaria o modo oculto
  useEffect(() => { if (telefoneAberto) setTel(alheia ? NOVO : telefoneAberto); }, [telefoneAberto, alheia]);
  // um atendente não é avisado de conversas dos colegas; o "cliente" confere sozinho
  useEffect(() => { const t = setInterval(() => setVolta((v) => v + 1), 4000); return () => clearInterval(t); }, []);

  useEffect(() => {
    let vale = true;
    api.simContatos().then((c) => vale && setContatos(c)).catch(() => {});
    return () => { vale = false; };
  }, [versao]);

  useEffect(() => {
    if (tel === NOVO) { setMensagens([]); return; }
    let vale = true;
    api.simMensagens(tel).then((m) => vale && setMensagens(m)).catch(() => {});
    return () => { vale = false; };
  }, [tel, versao, volta]);

  // o cliente com a conversa aberta na tela: as respostas viram "lidas"
  useEffect(() => {
    const novas = mensagens.some((m) => m.direcao === "saida" && m.status !== "lida");
    if (tel !== NOVO && novas && document.visibilityState === "visible") api.simLidas(tel).catch(() => {});
  }, [mensagens, tel]);

  useLayoutEffect(() => { const el = rolagem.current; if (el) el.scrollTop = el.scrollHeight; }, [mensagens.length, tel]);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    const novo = tel === NOVO;
    const destino = novo ? numero.replace(/\D/g, "") : tel;
    if (!texto.trim()) return;
    if (!/^\d{10,15}$/.test(destino)) { setErro("Informe o número com DDI e DDD, só dígitos. Ex.: 5511900000001"); return; }
    setIndo(true); setErro("");
    try {
      await api.simEscrever(destino, novo && nome.trim().length > 1 ? nome.trim() : null, texto.trim());
      setTexto(""); setNome(""); setNumero("");
      setMensagens(await api.simMensagens(destino));
      setContatos(await api.simContatos());
      setTel(destino);
    } catch (e) { setErro((e as Error).message); }
    finally { setIndo(false); }
  }

  return (
    <div className="simulador">
      <p className="dica">Aqui você é o <b>cliente</b> escrevendo para a empresa.</p>
      <label className="escolha">Celular de
        <select value={tel} onChange={(e) => { setTel(e.target.value); setErro(""); }}>
          <option value={NOVO}>Novo cliente…</option>
          {contatos.filter((c) => c.telefone).map((c) => <option key={c.id} value={c.telefone!}>{nomeDe(c)}</option>)}
        </select>
      </label>
      <form className="aparelho" onSubmit={enviar}>
        <div className="topo-aparelho"><span className="avatar m" aria-hidden><Icone nome="pessoas" tam={18} /></span><span className="quem"><b>Sua empresa</b><small>online</small></span></div>
        {tel === NOVO && <div className="novo-cliente">
          <input aria-label="Nome do cliente" placeholder="Nome do cliente" value={nome} maxLength={120} onChange={(e) => setNome(e.target.value)} />
          <input aria-label="Número do cliente" placeholder="Número: 5511900000001" inputMode="numeric" value={numero} onChange={(e) => setNumero(e.target.value)} />
        </div>}
        <div className="tela" ref={rolagem} aria-label="Celular do cliente">
          {mensagens.map((m, i) => (
            <div key={m.id} className={`balao ${m.direcao === "entrada" ? "saida" : "entrada"}`} data-ponta={mensagens[i - 1]?.direcao !== m.direcao || undefined}>
              <p>{m.conteudo}</p><span className="meta">{hora(m.criado_em)}</span>
            </div>
          ))}
        </div>
        {erro && <p className="erro" role="alert">{erro}</p>}
        <div className="envio">
          <input aria-label="Mensagem do cliente" placeholder="Mensagem do cliente" value={texto} maxLength={4096} onChange={(e) => setTexto(e.target.value)} />
          <button className="bt-enviar" aria-label="Enviar" disabled={indo || !texto.trim()}><Icone nome="enviar" tam={18} /></button>
        </div>
      </form>
    </div>
  );
}
