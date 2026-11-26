import { useEffect, useState } from "react";
import { api, ApiErro, sessao } from "./api";
import { CaixaDeEntrada } from "./componentes/CaixaDeEntrada";
import { Login } from "./componentes/Login";
import type { Usuario } from "./tipos";

type Estado = { fase: "carregando" } | { fase: "erro"; texto: string }
  | { fase: "fora"; aviso?: string } | { fase: "dentro"; eu: Usuario };

export function App() {
  const [estado, setEstado] = useState<Estado>({ fase: "carregando" });
  const [simulador, setSimulador] = useState(false);

  const iniciar = async () => {
    try {
      setSimulador((await api.config()).simulador);
      const eu = await api.eu();
      setEstado({ fase: "dentro", eu });
    } catch (e) {
      const semLogin = e instanceof ApiErro && e.status === 401;
      setEstado(semLogin ? { fase: "fora" } : { fase: "erro", texto: (e as Error).message });
    }
  };

  useEffect(() => {
    sessao.aoPerder = () => setEstado((s) => s.fase === "dentro"
      ? { fase: "fora", aviso: "Sua sessão foi encerrada. Entre de novo para continuar." } : s);
    void iniciar();
  }, []);

  if (estado.fase === "carregando") return <div className="centro" role="status">Carregando…</div>;
  if (estado.fase === "erro") return (
    <div className="centro"><p>{estado.texto}</p><button className="bt" onClick={() => void iniciar()}>Tentar de novo</button></div>
  );
  if (estado.fase === "fora") return (
    <Login aviso={estado.aviso} demo={simulador} aoEntrar={(eu) => setEstado({ fase: "dentro", eu })} />
  );
  return (
    <CaixaDeEntrada key={estado.eu.id} eu={estado.eu} simulador={simulador}
      aoMudarPerfil={() => void iniciar()}
      aoSair={async () => {
        // só mostra a tela de login se o servidor confirmou (ou se a sessão já não existia)
        try { await api.sair(); } catch (e) { if (!(e instanceof ApiErro && e.status === 401)) throw e; }
        setEstado({ fase: "fora" });
      }} />
  );
}
