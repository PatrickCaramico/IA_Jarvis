import { useCallback, useEffect, useState } from "react";

// V9.6.3 (Modo Família): só o que alguém mandou para a casa, com quem pôs cada item. O PC já entrega filtrado:
// surpresa e "só meu" nunca chegam aqui.
const COLUNAS = [
  { key: "compras", title: "LISTA DA CASA", empty: "Diga: adiciona leite na lista da casa." },
  { key: "filmes", title: "PARA VER JUNTOS", empty: "Diga: a gente quer ver Duna." },
  { key: "planos", title: "COMBINADOS", empty: "Diga: a gente combinou pizza no sábado." },
];

export default function FamilyBoard({ api }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api("/api/familia")
      .then((d) => { setData(d); setError(""); })
      .catch(() => setError("Não consegui carregar o que é da casa."));
  }, [api]);

  useEffect(() => {
    load();
    window.addEventListener("jarvis-familia", load);
    return () => window.removeEventListener("jarvis-familia", load);
  }, [load]);

  if (error) return <p className="gs-family-error" role="alert">{error}</p>;
  if (!data) return null;
  return (
    <div className="gs-grid gs-family">
      {COLUNAS.map(({ key, title, empty }) => (
        <section className="gs-card" key={key} aria-label={title}>
          <div className="gs-label">{title}</div>
          {data[key].length === 0 && <p className="gs-family-empty">{empty}</p>}
          <ul className="gs-family-list">
            {data[key].map((i) => (
              <li key={i.id}>
                <span>{i.qtd ? `${i.qtd} · ` : ""}{i.texto}{i.dia && <em> · {i.dia}</em>}</span>
                <small>{i.autor}{i.mudado ? ` · corrigido por ${i.mudado}` : ""}</small>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
