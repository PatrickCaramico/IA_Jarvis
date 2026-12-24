import { useEffect, useRef } from "react";

// V9.6.3: janela por cima de tudo (alarme, Diagnóstico): o foco entra nela, o Tab não sai para os botões de trás e, ao
// fechar, volta para onde estava. Havendo duas, manda a que abriu por último.
const pilha = [];

export default function usePrendeFoco(ativo = true) {
  const ref = useRef(null);
  useEffect(() => {
    if (!ativo) return undefined;
    const antes = document.activeElement;
    const botoes = () => [...(ref.current?.querySelectorAll("button:not(:disabled), a[href], input, select, textarea") || [])];
    if (!ref.current?.contains(antes)) botoes()[0]?.focus();
    const tecla = (e) => {
      if (e.key !== "Tab" || pilha[pilha.length - 1] !== ref) return;
      const lista = botoes();
      if (!lista.length) return;
      const i = lista.indexOf(document.activeElement);
      const passo = e.shiftKey ? -1 : 1;
      e.preventDefault();
      e.stopPropagation();
      lista[i < 0 ? 0 : (i + passo + lista.length) % lista.length].focus();
    };
    pilha.push(ref);
    window.addEventListener("keydown", tecla, true);
    return () => {
      pilha.splice(pilha.indexOf(ref), 1);
      window.removeEventListener("keydown", tecla, true);
      if (antes?.isConnected && antes !== document.body) antes.focus();
    };
  }, [ativo]);
  return ref;
}
