import { useEffect, useRef, useState } from "react";
import { sessao } from "./api";
import type { Evento } from "./tipos";

export type Ligacao = "conectando" | "ligado" | "caiu";

/** Mantém o WebSocket aberto, religando sozinho. A cada religada o servidor manda "pronto". */
export function useTempoReal(aoReceber: (e: Evento) => void): Ligacao {
  const [ligacao, setLigacao] = useState<Ligacao>("conectando");
  const tratar = useRef(aoReceber);
  tratar.current = aoReceber;

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let espera = 1000;
    let vivo = true;

    const ligar = () => {
      ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ws`);
      ws.onmessage = (m) => {
        const e = JSON.parse(m.data) as Evento;
        if (e.tipo === "pronto") { espera = 1000; setLigacao("ligado"); }
        tratar.current(e);
      };
      ws.onclose = (e) => {
        if (!vivo) return;
        if (e.code === 4401) { sessao.aoPerder(); return; }
        setLigacao("caiu");
        timer = setTimeout(ligar, espera + Math.random() * 500);
        espera = Math.min(espera * 2, 15000);
      };
    };
    ligar();
    return () => { vivo = false; clearTimeout(timer); ws?.close(); };
  }, []);

  return ligacao;
}
