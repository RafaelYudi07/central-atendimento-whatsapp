import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Canal } from "../tipos";
import { Icone } from "./Icones";
import { Janela } from "./Janela";

const RENOVAR_QR_MS = 30_000; // o QR da Evolution vale ~40s
const CONFERIR_MS = 2_500;

/** Gestor lê o QR Code no celular do número da empresa, como no WhatsApp Web. */
export function ConectarWhatsapp({ aoFechar, aoMudar }: { aoFechar: () => void; aoMudar: (c: Canal) => void }) {
  const [canal, setCanal] = useState<Canal | null>(null);
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);
  const ultimoQr = useRef(0);
  const querQr = useRef(true);   // depois de desconectar, só gera QR se o gestor pedir
  const ocupado = useRef(false); // uma conferência por vez, mesmo se a Evolution demorar
  const [, renovar] = useState(0);
  const avisar = useRef(aoMudar);
  avisar.current = aoMudar;

  useEffect(() => {
    let vale = true;
    async function rodada() {
      if (ocupado.current) return;
      ocupado.current = true;
      try {
        let atual = await api.canal();
        const precisaQr = querQr.current && atual.estado !== "open" && Date.now() - ultimoQr.current > RENOVAR_QR_MS;
        if (precisaQr) { atual = await api.conectarCanal(); ultimoQr.current = Date.now(); }
        if (!vale) return;
        setErro("");
        setCanal((antes) => ({ ...atual, qr: !querQr.current || atual.estado === "open" ? null : atual.qr ?? antes?.qr ?? null }));
        avisar.current(atual);
      } catch (e) { if (vale) setErro((e as Error).message); }
      ocupado.current = false;
    }
    void rodada();
    const t = setInterval(rodada, CONFERIR_MS);
    return () => { vale = false; clearInterval(t); };
  }, []);

  async function desconectar() {
    if (!confirm("Desconectar o número? As mensagens dos clientes deixam de chegar até alguém conectar de novo.")) return;
    setIndo(true);
    try {
      await api.desconectarCanal();
      querQr.current = false;
      ultimoQr.current = 0;
      setCanal((c) => c && { ...c, estado: "close", qr: null });
    } catch (e) { setErro((e as Error).message); }
    setIndo(false);
  }

  const conectado = canal?.estado === "open";
  return (
    <Janela titulo="WhatsApp da empresa" aoFechar={aoFechar}>
      {!canal && !erro && <p className="nada">Falando com o WhatsApp…</p>}
      {conectado && (
        <div className="conectado" role="status">
          <span className="selo"><Icone nome="encerrar" tam={40} /></span>
          <b>Número conectado</b>
          <small>As mensagens dos clientes já chegam na fila.</small>
          <button className="bt perigo" disabled={indo} onClick={() => void desconectar()}>Desconectar</button>
        </div>
      )}
      {canal && !conectado && (
        <div className="qr">
          {!querQr.current ? <button className="bt" onClick={() => { querQr.current = true; setCanal({ ...canal, qr: null }); renovar((n) => n + 1); }}>Conectar de novo</button>
            : canal.qr ? <img src={canal.qr} alt="QR Code para conectar o WhatsApp" width={264} height={264} />
            : <span className="qr-espera" aria-label="Gerando QR Code" />}
          <ol>
            <li>Abra o WhatsApp no celular do <b>número da empresa</b>.</li>
            <li>Toque em <b>Mais opções</b> ou <b>Configurações</b> e depois em <b>Dispositivos conectados</b>.</li>
            <li>Toque em <b>Conectar dispositivo</b> e aponte para este código.</li>
          </ol>
          <p className="dica">Use um número só para o atendimento: esta conexão não é a API oficial da Meta.</p>
        </div>
      )}
      {erro && <p className="erro" role="alert">{erro}</p>}
    </Janela>
  );
}
