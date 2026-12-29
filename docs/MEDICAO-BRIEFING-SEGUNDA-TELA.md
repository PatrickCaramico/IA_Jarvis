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

## Papel de parede da central (28/12, das 21h às 21h20)

A bateria de foco foi repetida com o fundo novo, com o PC parado: nenhuma troca de foco no briefing, na novidade, no clique, na visita e no "jogo".

| Processador em espera (12 s cada) | Programa | Página |
|---|---|---|
| Antes dos cartões na segunda tela (3 medidas) | 1,0, 1,6 e 2,1 | 0,5, 1,2 e 2,6 |
| Depois, com o fundo novo (3 medidas) | 1,0, 1,2 e 1,7 | 0,1, 2,1 e 2,7 |
| Durante o briefing (2 medidas) | 1,2 e 1,4 | 28,9 e 35,7 |

- Em espera, antes e depois ficam na mesma faixa. Durante o briefing, 33,0 antes do fundo novo.
- **Igual à central:** comparado num Edge de verdade em 11 temas, junto com o contraste de cada texto sobre o que está pintado atrás dele. O menor foi 4,8 (o texto comum pede 4,5) e 3,8 num ícone (pede 3).
- No monitor de verdade só foi fotografada a planta à noite. Os outros temas foram vistos no Edge.

## Canto, tela cheia e vídeo aberto (28/12, das 21h20 às 21h35)

Mesma cópia isolada, sem voz, com cartões inventados e o PC parado.

| Passo | Resultado |
|---|---|
| Vídeo tocando em tela cheia na segunda tela (Edge) | Cartões no canto, 600 x 625 pixels, no alto, à direita; o meio ficou livre |
| Novidade importante sobre o vídeo | No canto, com "⚠ URGENTE"; sumiu em 11,7 s |
| Visita no meio (**simulada**) | Sumiu em 1,1 s |
| Visita antes (**simulada**) | Nenhuma janela |
| Segunda tela livre | Papel de parede na área livre inteira (1920 x 1032), em 2,2 s |
| Janela maximizada aberta no meio | Os cartões foram para o canto em 2,8 s |
| Fim | A tela voltou como estava (0,2% dos pixels diferentes) |
| Digitação na outra tela | 628 de 628 teclas com vídeo e 206 de 206 sem; nenhuma troca de foco |

O Chrome do Patrick estava maximizado na segunda tela. Para ver a tela cheia, o teste ignorou essa janela; no uso normal ela levaria os cartões para o canto.

| Processador (% de um núcleo) | Programa | Página |
|---|---|---|
| Em espera, antes dos cartões na segunda tela (2 medidas) | 0,9 e 2,3 | 1,6 e 2,0 |
| Em espera, versão final (2 medidas) | 1,4 e 2,7 | 1,0 e 3,9 |
| Durante o briefing em tela cheia | 1,2 | 33,9 |

Em espera, as faixas se sobrepõem e variam de uma medida para outra. Durante o briefing, o mesmo de antes (29 a 36).

Só nos testes automáticos: troca da tela principal com os cartões à vista, letra maior, movimento reduzido e "traz tudo de volta".

## Limite conhecido

O Windows não informa se alguém está vendo a sua tela. O JARVIS segura os cartões quando algum programa (Discord, navegador, WhatsApp...) está usando o microfone, a câmera ou a captura de tela, o que o próprio Windows registra, e também com Teams, Zoom, Webex, Skype e Slack abertos na tela, reunião no título do navegador, a barra "compartilhando sua tela" e o modo de apresentação. Quem compartilha a tela com microfone e câmera desligados, por um programa que não usa a captura do Windows, ainda pode passar.

## Falta o Patrick conferir

| Passo | O que esperar | Resultado |
|---|---|---|
| "Jarvis, bom dia" com a central no principal | Os cartões voam para a esquerda e aparecem lá com a voz | |
| Botão **Trazer para cá** no meio | Voltam para a central sem parar a voz | |
| Olhar o fundo da segunda tela de manhã e à noite | Igual ao da central, com os cartões legíveis | |
| "Jarvis, traz tudo de volta", com a ilha na segunda tela | Ilha e cartões voltam para a principal, com a confirmação na central | |
| Trocar a tela principal no Windows durante o briefing | Os cartões passam para o outro monitor | |
| Um jogo de verdade aberto, sem o Modo Gamer | O briefing fica na central | |
| Modo Família ligado | Nada vai para a segunda tela | |
| Desligar o segundo monitor no meio | O briefing segue na central | |
