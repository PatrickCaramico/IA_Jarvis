import PerfilSettings from "./settings/PerfilSettings.jsx";

// V9.6.3: a página Memória. É a mesma lista de Configurações › O que sei de você, em tela cheia e a um clique do menu:
// duas telas com regras próprias acabariam discordando sobre o que é privado ou vencido.
export default function MemoryScreen({ api }) {
  return (
    <div className="hs-stack mem-page">
      <PerfilSettings api={api} />
    </div>
  );
}
