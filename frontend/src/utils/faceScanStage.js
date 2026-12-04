// V9.6.2: etapa real do escaneamento facial antes do primeiro quadro da câmera.
// O backend avisa "preparing" (o reconhecimento ainda está carregando; a câmera já abre junto) e "camera"
// (só falta o driver do Windows abrir a webcam, de 1 a 3 s medidos). Antes, a tela dizia sempre
// "LIGANDO A CÂMERA…", mesmo quando o que demorava era o modelo.

export const STAGE_TEXT = {
  preparing: "PREPARANDO O RECONHECIMENTO…",
  camera: "LIGANDO A CÂMERA…",
};

export function scanWaitText(stage) {
  return STAGE_TEXT[stage] || STAGE_TEXT.camera;
}

// Aplica o aviso face_scan_stage ao estado do escaneamento. Só vale enquanto o vídeo não começou:
// um aviso atrasado nunca apaga o quadro nem muda um resultado que já saiu.
export function applyScanStage(prev, msg) {
  if (!prev || prev.status !== "scanning" || prev.frame) return prev;
  if (!STAGE_TEXT[msg?.stage]) return prev;
  return { ...prev, stage: msg.stage };
}
