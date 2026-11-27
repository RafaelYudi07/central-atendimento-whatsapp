import { iniciais, matiz } from "../util";

const TRACOS = {
  busca: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  enviar: "M4 4.500l17 7.500-17 7.500 2-7.500zM6 12h8",
  transferir: "M4 8h14M14 4l4 4-4 4M20 16H6M10 12l-4 4 4 4",
  pessoas: "M10 11a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7zM3 20c0-3.500 3-6 7-6s7 2.500 7 6M19 8v6M16 11h6",
  encerrar: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12.500l3 3 5-6",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 7.800v.1",
  mais: "M12 5v.1M12 12v.1M12 19v.1",
  voltar: "M19 12H5M11 6l-6 6 6 6",
  fechar: "M6 6l12 12M18 6L6 18",
  sair: "M14 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h8M10 12h10M17 8l4 4-4 4",
  sol: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4 12H2M22 12h-2M5 5l1.500 1.500M17.500 17.500L19 19M19 5l-1.500 1.500M6.500 17.500L5 19",
  lua: "M20 14.500A8.500 8.500 0 0 1 9.500 4 8.500 8.500 0 1 0 20 14.500z",
  olho: "M2 12c2.500-4.500 6-7 10-7s7.500 2.500 10 7c-2.500 4.500-6 7-10 7s-7.500-2.500-10-7zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  oculto: "M4 4l16 16M9.500 5.500C10.300 5.200 11.100 5 12 5c4 0 7.500 2.500 10 7-.8 1.500-1.800 2.800-2.900 3.900M6 7.500C4.500 8.600 3.200 10.100 2 12c2.500 4.500 6 7 10 7 1.600 0 3.100-.4 4.500-1.100M10 10a3 3 0 0 0 4 4",
  cadeado: "M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3",
  nota: "M5 4h14v10l-5 6H5zM14 20v-6h5M9 9h6M9 13h2",
  emoji: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 14c1 1.700 2.400 2.500 4 2.500s3-.8 4-2.500M9 9.500v.1M15 9.500v.1",
  fila: "M4 12h4l2 3h4l2-3h4M6 5h12l2 7v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-6z",
  baixo: "M6 9l6 6 6-6",
  relogio: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2",
  seta: "M7 17L17 7M9 7h8v8",
  escudo: "M12 3l8 3v6c0 4.500-3.400 8-8 9-4.600-1-8-4.500-8-9V6zM9 12l2 2 4-4",
  chave: "M8 15a4 4 0 1 1 0-8 4 4 0 0 1 0 8zM11.500 11H21M18 11v3M15 11v2",
  baixar: "M12 4v11M7 10l5 5 5-5M5 20h14",
  celular: "M8 2h8a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM11 18.500h2",
} as const;

export type NomeIcone = keyof typeof TRACOS;

export function Icone({ nome, tam = 22 }: { nome: NomeIcone; tam?: number }) {
  return (
    <svg className="ic" data-nome={nome} width={tam} height={tam} viewBox="0 0 24 24" aria-hidden focusable="false">
      <path d={TRACOS[nome]} />
    </svg>
  );
}

const SITUACAO = { pendente: "Enviando", recebida: "", enviada: "Enviada", entregue: "Entregue", lida: "Lida", falhou: "Não enviada" };

/** Os risquinhos: um = enviada, dois = entregue, dois azuis = lida. */
export function Risquinhos({ status }: { status: keyof typeof SITUACAO }) {
  if (status === "pendente") return <span className="risco" role="img" aria-label="Enviando"><Icone nome="relogio" tam={14} /></span>;
  if (status === "falhou" || status === "recebida") return null;
  return (
    <svg className="risco" data-lida={status === "lida" || undefined} width="18" height="12" viewBox="0 0 18 12" role="img" aria-label={SITUACAO[status]}>
      <path d="M1 6.500l3.500 3.500L11 2" />
      {status !== "enviada" && <path d="M8.500 9l1 1L16.500 2" />}
    </svg>
  );
}

export function Avatar({ nome, chave, classe = "", online }: { nome: string; chave: number; classe?: string; online?: boolean }) {
  return (
    <span className={`avatar ${classe}`} style={{ "--h": matiz(chave) } as React.CSSProperties} aria-hidden>
      {iniciais(nome)}{online && <i className="online" />}
    </span>
  );
}
