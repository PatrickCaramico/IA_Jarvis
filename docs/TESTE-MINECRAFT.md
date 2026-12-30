# Teste no PC: Minecraft e os cartões da segunda tela (V9.6.8, 29/12/2026)

Janelas de verdade no segundo monitor, em janela (sem tela cheia). A pergunta é se o JARVIS vê um jogo ali: se vê, os cartões do briefing ficam na central.

| O que estava aberto lá | Visto como jogo? | Cartões |
|---|---|---|
| Só o iniciador (Minecraft Launcher, da loja) | não | vão para a segunda tela |
| Java do Minecraft (o `javaw.exe` da pasta da loja), com uma janela de teste chamada "Minecraft 1.21.4" | sim | ficam na central |
| O mesmo Java com outro título | sim, pela pasta (a regra ficou mais exigente depois: veja abaixo) | ficam na central |
| Bedrock (`Minecraft.Windows.exe`) | sim | ficam na central |

O que foi conferido é a decisão, com as janelas reais; o briefing não foi tocado durante o teste. Falta: uma partida do Java Edition de verdade, aberta pelo iniciador.

**Iniciadores de terceiros** (Prism, MultiMC, TLauncher) e Java escolhido à mão são reconhecidos pelo título que o jogo põe na janela ("Minecraft 1.21.4", "Minecraft* 1.20.1"). Um cliente que troca o título e usa Java próprio só conta como jogo em tela cheia.

**Servidor e outros programas em Java (30/12):** a pasta do Java do Minecraft sozinha não basta mais. O JARVIS também olha se aquele Java foi aberto como o jogo (com `--gameDir`); um servidor ou outro `.jar` rodando com ele não conta. Se o Windows não deixar ver, vale a pasta. O Modo Foco usa a mesma regra. Conferido só com testes automáticos.

## Falta fazer depois de juntar: partida de verdade

Com o Minecraft Java aberto pelo iniciador, **em janela, na segunda tela**, e um mundo carregado:

| Passo | O que deve acontecer | Resultado |
|---|---|---|
| 1. Clique na tela principal e peça "bom dia, resumo do dia" | os cartões ficam na central; nada cobre o jogo | ☐ |
| 2. Feche o jogo, deixe só o iniciador e peça de novo | os cartões vão para a segunda tela | ☐ |
| 3. Abra o jogo no meio do briefing | em poucos segundos os cartões voltam para a central | ☐ |
| 4. "Foco em relatório por 25 minutos", com o jogo na frente por mais de 1 minuto | um lembrete gentil, uma vez | ☐ |
