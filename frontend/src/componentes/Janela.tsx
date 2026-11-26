import { type ReactNode, useEffect, useRef } from "react";
import { Icone } from "./Icones";

/** Janela modal nativa: prende o foco, fecha no Esc e ao clicar fora. */
export function Janela({ titulo, aoFechar, children }: { titulo: string; aoFechar: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const d = ref.current!; if (!d.open) d.showModal(); return () => d.close(); }, []);
  return (
    <dialog ref={ref} className="janela" aria-label={titulo} onCancel={(e) => { e.preventDefault(); aoFechar(); }}
      onMouseDown={(e) => { if (e.target === ref.current) aoFechar(); }}>
      <div className="janela-corpo">
        <header><h2>{titulo}</h2><button className="redondo" onClick={aoFechar} aria-label="Fechar"><Icone nome="fechar" /></button></header>
        {children}
      </div>
    </dialog>
  );
}
