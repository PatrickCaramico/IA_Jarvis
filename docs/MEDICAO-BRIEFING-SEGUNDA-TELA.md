# Teste do briefing na segunda tela (V9.6.8)

Feito em 28/12/2026, das 20h34 às 20h45, no PC do Patrick, com os dois monitores ligados (principal a 125%, o da esquerda a 100%). O programa
era o de verdade, numa **cópia isolada**: outros dados, outra porta, cartões inventados e **sem voz**.

## Foco e teclado

Uma janela de texto ficou na frente, no monitor principal, com o teste digitando nela, e o programa da frente foi conferido a cada 3 ms.

| Passo | Resultado |
|---|---|
| Briefing inteiro na segunda tela | Apareceu em 0,8 s, no meio do monitor da esquerda; nenhuma troca de foco |
| Digitação durante o briefing | 194 teclas enviadas, 193 lidas (a última foi enviada junto com a leitura) |
| Fim do briefing | Sumiu sozinha e a central foi avisada |
| Novidade importante | Apareceu no alto, à direita; sumiu sozinha 11 s depois; nenhuma troca de foco |
| Clique nos cartões | Fechou em 0,4 s; a janela de texto continuou com o teclado |

## Quando não pode ir

| Passo | Resultado |
|---|---|
| Visita antes do briefing (**simulada**) | Nenhuma janela, nem para a novidade |
| Visita no meio (**simulada**) | Sumiu em 1,1 s e o briefing voltou para a central |
| Jogo aberto (**uma janela em tela cheia no lugar do jogo**) | Nenhuma janela; o "jogo" continuou na frente |
| Modo Gamer, gravação, reunião, tela compartilhada, bloqueada, um monitor só | Só nos testes automáticos |

## Processador (% de um núcleo, 12 s em espera)

| Situação | Programa | Página da ilha |
|---|---|---|
| Em espera, antes | 1,2 | 0,5 |
| Em espera, depois de um briefing ter passado | 1,4 | 1,3 |
| Durante o briefing na segunda tela | 1,0 | 33,0 |

A diferença em espera está dentro da variação entre rodadas (ver `MEDICAO-ILHA-TELAS.md`). A janela criada para o briefing não deixou nenhum processo aberto.

## Limite conhecido

O Windows não informa se alguém está vendo a sua tela. O JARVIS reconhece Teams, Zoom, Webex, Skype e Slack abertos na tela, o Meet no título do navegador, a barra "compartilhando sua tela" e o modo de apresentação. Discord e outros jeitos de compartilhar podem passar.

## Falta o Patrick conferir

| Passo | O que esperar | Resultado |
|---|---|---|
| "Jarvis, bom dia" com a central no principal | Os cartões voam para a esquerda e aparecem lá com a voz | |
| Botão **Trazer para cá** no meio | Voltam para a central sem parar a voz | |
| Um jogo de verdade aberto, sem o Modo Gamer | O briefing fica na central | |
| Modo Família ligado | Nada vai para a segunda tela | |
| Desligar o segundo monitor no meio | O briefing segue na central | |
