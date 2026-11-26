import { type KeyboardEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Icone } from "./Icones";

const EMOJIS = "😀 😄 😉 😊 🙂 😍 😅 😂 🤔 😐 😕 😢 😮 😴 🙏 👍 👎 👏 🙌 👋 💪 🤝 ✌️ 👌 ❤️ 💚 💙 ⭐ 🎉 🔥 ✅ ❌ ⚠️ ❗ ❓ ⏰ 📅 📍 📞 📧 📎 📦 🚚 💳 💰 🧾 🛒 🎁".split(" ");

export type Modo = "resposta" | "nota";

interface Props {
  modo: Modo; texto: string; aoDigitar: (t: string) => void; aoEnviar: () => void;
  aoTrocarModo?: (m: Modo) => void; ocupado: boolean;
}

export function Escrever({ modo, texto, aoDigitar, aoEnviar, aoTrocarModo, ocupado }: Props) {
  const campo = useRef<HTMLTextAreaElement>(null);
  const caixa = useRef<HTMLDivElement>(null);
  const [emojis, setEmojis] = useState(false);
  const nota = modo === "nota";

  useLayoutEffect(() => {
    const el = campo.current!;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [texto, modo]);
  // no celular, focar sozinho abriria o teclado por cima da conversa
  useEffect(() => { if (matchMedia("(hover: hover)").matches) campo.current!.focus(); }, [modo]);
  useEffect(() => {
    if (!emojis) return;
    const fora = (e: MouseEvent) => { if (!caixa.current?.contains(e.target as Node)) setEmojis(false); };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [emojis]);

  function tecla(e: KeyboardEvent) {
    if (e.key === "Escape" && emojis) { setEmojis(false); return; }
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); aoEnviar(); }
  }

  function inserir(emoji: string) {
    const el = campo.current!;
    const [i, f] = [el.selectionStart, el.selectionEnd];
    const novo = texto.slice(0, i) + emoji + texto.slice(f);
    if (novo.length > 4096) return;
    aoDigitar(novo);
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(i + emoji.length, i + emoji.length); });
  }

  return (
    <div className="escrever" data-modo={modo}>
      {aoTrocarModo &&
        <div className="modos" role="group" aria-label="Tipo de mensagem">
          <button aria-pressed={!nota} onClick={() => aoTrocarModo("resposta")}>Responder</button>
          <button aria-pressed={nota} onClick={() => aoTrocarModo("nota")}><Icone nome="nota" tam={16} />Nota interna</button>
        </div>}
      <form onSubmit={(e) => { e.preventDefault(); aoEnviar(); }}>
        <div className="emojis-caixa" ref={caixa}>
          <button type="button" className="redondo" aria-label="Emojis" aria-expanded={emojis} onClick={() => setEmojis(!emojis)}><Icone nome="emoji" tam={25} /></button>
          {emojis && <div className="emojis">{EMOJIS.map((e) => <button type="button" key={e} onClick={() => inserir(e)}>{e}</button>)}</div>}
        </div>
        <textarea ref={campo} aria-label={nota ? "Nota interna" : "Resposta"} rows={1} maxLength={4096}
          placeholder={nota ? "O cliente não vê esta nota" : "Digite uma mensagem"}
          value={texto} onChange={(e) => aoDigitar(e.target.value)} onKeyDown={tecla} />
        <button className="bt-enviar" aria-label={nota ? "Salvar nota" : "Enviar"} disabled={ocupado || !texto.trim()}><Icone nome="enviar" /></button>
      </form>
    </div>
  );
}
