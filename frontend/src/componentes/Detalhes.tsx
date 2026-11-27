import { api } from "../api";
import type { Conversa, Pessoa, Usuario } from "../tipos";
import { dia, duracao, hora, nomeDe, permissoes, telefone } from "../util";
import { Avatar, Icone } from "./Icones";

const quando = (iso: string | null) => iso ? `${dia(iso)}, ${hora(iso)}` : "ainda não";

interface Props {
  conversa: Conversa | null; agora: number; eu: Usuario; avisar: (t: string) => void; aoMudar: () => void;
  aoAuditar: (conversaId: number) => void;
}

export function Detalhes({ conversa: c, agora, eu, avisar, aoMudar, aoAuditar }: Props) {
  if (!c) return <p className="nada">Abra uma conversa para ver os dados do cliente.</p>;
  const pode = permissoes(c, eu);
  const espera = c.primeira_resposta_em
    ? duracao(c.aberta_em, Date.parse(c.primeira_resposta_em)).replace("agora", "menos de 1 min")
    : c.status === "encerrada" ? "sem resposta" : `esperando há ${duracao(c.aberta_em, agora).replace("agora", "menos de 1 min")}`;

  const tirar = async (p: Pessoa) => {
    try { await api.tirarColega(c.id, p.id); } catch (e) { avisar((e as Error).message); }
    aoMudar();
  };

  return (
    <div className="detalhes">
      <section className="cartao">
        <Avatar nome={nomeDe(c.contato)} chave={c.contato.id} classe="grande" />
        <h3>{nomeDe(c.contato)}</h3>
        <p className="fone">{telefone(c.contato.telefone)}</p>
      </section>
      <section className="cartao" aria-label="Quem está na conversa">
        <h4>Na conversa</h4>
        {!c.responsavel && <p className="fone">Ninguém ainda</p>}
        {c.responsavel && <div className="pessoa"><Avatar nome={c.responsavel.nome} chave={c.responsavel.id} /><span className="quem"><b>{c.responsavel.nome}</b><small>responsável</small></span></div>}
        {c.participantes.map((p) => (
          <div className="pessoa" key={p.id}><Avatar nome={p.nome} chave={p.id} /><span className="quem"><b>{p.nome}</b><small>participante</small></span>
            {c.status === "em_atendimento" && (pode.responsavel || pode.chefia || p.id === eu.id) &&
              <button className="redondo" aria-label={p.id === eu.id ? "Sair da conversa" : `Tirar ${p.nome}`} title={p.id === eu.id ? "Sair da conversa" : "Tirar da conversa"} onClick={() => void tirar(p)}><Icone nome="fechar" tam={18} /></button>}
          </div>
        ))}
        {c.acompanhantes.map((p) => (
          <div className="pessoa" key={`a${p.id}`}><Avatar nome={p.nome} chave={p.id} /><span className="quem"><b>{p.nome}</b><small>acompanhando</small></span><Icone nome="olho" tam={18} /></div>
        ))}
      </section>
      <section className="cartao">
        <h4>Atendimento nº {c.id}</h4>
        <dl>
          <dt>Tempo até a 1ª resposta</dt><dd>{espera}</dd>
          <dt>Chegou em</dt><dd>{quando(c.aberta_em)}</dd>
          <dt>Assumida em</dt><dd>{quando(c.assumida_em)}</dd>
          <dt>Encerrada em</dt><dd>{quando(c.encerrada_em)}</dd>
        </dl>
        {eu.perfil === "gestor" && <button className="bt leve" onClick={() => aoAuditar(c.id)}><Icone nome="escudo" tam={18} /> Quem fez o quê neste atendimento</button>}
      </section>
    </div>
  );
}
