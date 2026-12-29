import { useEffect, useLayoutEffect } from "react";
import { startMood } from "../utils/mood.js";
import { applyAccessibility, applyBackground, applyFanMode, applyModoFa, applyTheme, modoFaLigado } from "../utils/theme.js";
import useFesta from "./useFesta.js";

/** V9.6.8: o tema da central numa janela que não é ela. `tema` são as preferências de aparência que o PC manda junto com os cartões
 *  (telao._tema): fundo, cores, torcedor, Modo Fã, festas e acessibilidade. Devolve a festa de agora. */
export default function useTema(tema) {
  const chave = tema ? JSON.stringify(tema) : "";
  useLayoutEffect(() => { // antes de desenhar: o fundo já nasce certo
    if (!chave) return;
    const t = JSON.parse(chave);
    applyTheme(t.theme_colors);
    applyBackground(t.background_style);
    applyAccessibility(t);
    applyFanMode(Boolean(t.fan_mode_enabled && t.fan_team), t.fan_team);
    applyModoFa(modoFaLigado(t));
  }, [chave]);
  useEffect(() => startMood(), []); // claro de dia, só o brilho do fundo mais baixo à noite
  return useFesta(tema, tema?.modo);
}
