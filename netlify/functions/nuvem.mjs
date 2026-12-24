// Função do Netlify que serve o modo nuvem do JARVIS em /api/cloud/* (lógica em ../nuvem/core.mjs).
import { getStore } from "@netlify/blobs";
import { MsEdgeTTS, OUTPUT_FORMAT } from "msedge-tts";
import { handle, HttpError } from "../nuvem/core.mjs";

function blobStore() {
  const store = getStore({ name: "jarvis-nuvem", consistency: "strong" });
  return {
    get: (key) => store.get(key, { type: "json" }),
    set: (key, value) => store.setJSON(key, value),
    // V9.6.3 (mobile): grava só se a chave não mudou desde a leitura; se mudou, refaz sobre o valor novo
    update: async (key, fn) => {
      for (let i = 0; i < 8; i += 1) {
        const atual = await store.getWithMetadata(key, { type: "json" });
        const novo = fn(atual?.data ?? null);
        const { modified } = await store.setJSON(key, novo, atual ? { onlyIfMatch: atual.etag } : { onlyIfNew: true });
        if (modified) return novo;
        await new Promise((r) => setTimeout(r, 30 + Math.random() * 60 * (i + 1)));
      }
      throw new HttpError(503, "A nuvem está ocupada agora. Tente de novo em instantes.");
    },
  };
}

// V6.6.9: mesma voz e mesmo formato do PC (edge-tts: audio-24khz-48kbitrate-mono-mp3)
async function synth(text, voice) {
  const tts = new MsEdgeTTS();
  await tts.setMetadata(voice.name, OUTPUT_FORMAT.AUDIO_24KHZ_48KBITRATE_MONO_MP3);
  const escaped = text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const { audioStream } = tts.toStream(escaped, { rate: voice.rate, pitch: voice.pitch });
  const chunks = [];
  await new Promise((resolve, reject) => {
    audioStream.on("data", (c) => chunks.push(c));
    audioStream.on("end", resolve);
    audioStream.on("close", resolve);
    audioStream.on("error", reject);
  });
  tts.close();
  if (!chunks.length) throw new Error("A voz não respondeu.");
  return Buffer.concat(chunks);
}

export default async (req) => handle(req, { store: blobStore(), env: process.env, synth });

export const config = { path: "/api/cloud/*" };
