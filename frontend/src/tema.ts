export type Tema = "sistema" | "claro" | "escuro";
const CHAVE = "tema";

export function temaSalvo(): Tema {
  try {
    const t = localStorage.getItem(CHAVE);
    return t === "claro" || t === "escuro" ? t : "sistema";
  } catch { return "sistema"; }
}

export function aplicarTema(t: Tema) {
  document.documentElement.dataset.tema = t;
  try { localStorage.setItem(CHAVE, t); } catch { /* navegador sem armazenamento: vale só nesta visita */ }
}

/** O que está na tela agora, já resolvendo "sistema". */
export const estaEscuro = (t: Tema) =>
  t === "escuro" || (t === "sistema" && matchMedia("(prefers-color-scheme: dark)").matches);
