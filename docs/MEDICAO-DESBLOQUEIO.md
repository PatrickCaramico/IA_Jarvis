# Medição do desbloqueio animado (V9.6.8)

Feita em 27/12/2026, das 21h50 às 22h10, no PC do Patrick: a central de verdade num Edge com janela e placa de vídeo, contra um
**PC de mentira** (sem câmera, sem backend real). Ninguém usava o PC e não havia jogo aberto.

## Tempo para abrir

Da resposta do PC (rosto ou PIN confirmado) até a central aparecer. Mediana de 3 a 5 vezes por rodada.

| Tela | Nível | PIN antes | PIN depois | Rosto antes | Rosto depois |
|---|---|---|---|---|---|
| Principal | Completo | 523 a 550 ms | **63 a 83 ms** | 525 ms | **81 a 102 ms** |
| Principal | Discreto | 594 ms | **77 ms** | 549 ms | **107 ms** |
| Segundo monitor (1920 x 1080) | Completo | 560 ms | **114 ms** | 551 ms | **71 ms** |

O "antes" do segundo monitor foi medido no nível Normal. A primeira abertura depois de ligar é mais lenta (até 0,4 s), antes e depois.

## Processador (% de um núcleo, somando todo o navegador)

| Situação | Completo antes | Completo depois | Discreto antes | Discreto depois |
|---|---|---|---|---|
| Bloqueada, sem ninguém mexer | 0 a 14 | 0 | 0 | 0 |
| Bloqueada, mexendo o mouse | 34 a 63 | 34 a 56 | 50 | 52 |
| Reconhecendo | 24 a 40 | **65 a 87** | 49 | 57 |
| Entrando (2,5 s) | 140 a 162 | 182 a 217 | 142 a 149 | 193 a 228 |

- **Reconhecendo no Completo custa mais**, só durante os poucos segundos da leitura. A primeira versão, com um movimento por byte, custava 118%; por isso os bytes andam em 3 grupos.
- "Entrando" também sobe porque a central, que custa de 120% a 200% recém-aberta, começa meio segundo mais cedo dentro da mesma janela de medida.
- Os números variam bastante de uma rodada para outra: valem como ordem de grandeza.
- A ilha não muda: a animação não existe na página dela.

## Conferido no navegador, com o PC de mentira

Rosto, PIN, PIN errado (4 e 8 números), PIN curto, cancelar, visita, bloquear no meio da animação, Desligado, modo leve, Modo Gamer, janela escondida
e movimento reduzido: `frontend/tests/bloqueioNavegador963.test.js`.

## Falta o Patrick conferir

| Passo | O que esperar | Resultado |
|---|---|---|
| Entrar com o rosto | bytes chegando; a central abre assim que reconhece | |
| Entrar com o PIN | nada se mexe ao digitar; abre na hora | |
| Outra pessoa na câmera, ou PIN errado | recuo discreto, sem vermelho, e o texto do que fazer | |
| ⚙ Mais › Modo visitante | recuo discreto e a tela de visita | |
| Modo Gamer ligado, bloquear e entrar | abre igual, sem animação | |
| Janela do JARVIS em cada um dos dois monitores | os bytes vão ao núcleo, no centro, nas duas | |

A janela do aplicativo (WebView2) e a câmera de verdade não foram medidas.
