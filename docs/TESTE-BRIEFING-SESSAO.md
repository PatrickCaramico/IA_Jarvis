# Teste no PC: briefing na segunda tela e abertura da central (V9.6.8, 28/12/2026)

Feito no PC do senhor, com o programa deste branch separado do JARVIS em uso e dados de teste.

## Bloquear e desbloquear
Backend e central de verdade. PIN de teste; a câmera foi simulada.

| O que | Resultado |
|---|---|
| Entrar pelo PIN, 5 vezes seguidas | abriu e disse "Aberta pelo PIN às 22:48." |
| F5 com a sessão valendo, 5 vezes | abriu e disse "Aberta sem nova leitura: a entrada pelo PIN, às 22:48, vale até 10:48 de 29/12." |
| Rosto lido sozinho ao abrir, 3 vezes | abriu e disse "Aberta pelo rosto, lido sozinho, às 22:48." |
| F5 com a sessão de mais de 12 h | ficou bloqueada |
| Sessão que vence com a central aberta | voltou ao bloqueio |
| Central fechada por 3 min, com bloqueio automático de 1 min | ficou bloqueada |
| Barra de espaço logo depois de bloquear | falhou 1 vez; não se repetiu nas 11 tentativas seguintes |

## Briefing inteiro, ninguém tocando em nada
Janela de verdade no segundo monitor, com a voz muda (cada fala durou o tempo dela).

- **Tela livre:** a janela apareceu em 1,2 s, e a abertura, os três cartões e o encerramento passaram sozinhos, na ordem. Sumiu no fim e não tirou o foco do que estava aberto.
- **Com o Minecraft aberto lá:** os cartões não foram para a segunda tela, como combinado para jogo, e a leitura seguiu até o fim.

## Briefing rápido e que não se perde (antes e depois)
Nos dois monitores, com a janela de verdade. Voz muda e Spotify simulado, com os tempos medidos no PC (0,9 s para responder e 2,4 s para reunir o conteúdo), num dia em que o Spotify demora 12 s para abrir. Segundos desde o pedido:

| O que | Antes | Depois |
|---|---|---|
| Cartões na segunda tela | 13,0 | 0,3 |
| Primeira fala | 3,9 ("Conectando ao Spotify, senhor.") | 0,9 (o cumprimento) |
| Primeira fala com conteúdo | 12,9 | 0,9 |
| Primeiro assunto | 14,7 | 4,3 |
| Fim da leitura | 20,9 | 10,5 |

- **Clique na central no meio:** a janela ficou e o foco continuou onde estava.
- **Digitar durante todo o briefing:** 426 de 426 teclas chegaram; a janela nunca pegou o foco.
- **Cancelar no segundo assunto:** disse que pausou, os cartões ficaram e, no Continuar, voltou ao mesmo assunto e foi até o fim. A música que ainda abria desistiu.
- O log anota os tempos de cada briefing: procure "Tempo do briefing" em `logs/jarvis.log`.

## Falta conferir com o senhor
- [ ] O rosto de verdade na câmera.
- [ ] O briefing com a voz e o Spotify, nos três casos. Em todos, cartões e fala começam na hora:
  - [ ] Spotify fechado: ele abre, a música de abertura entra baixinho e sobe no fim.
  - [ ] Spotify aberto e pausado: a de abertura entra baixinho e sobe no fim.
  - [ ] Ouvindo outra música: a sua pausa, a de abertura toca baixinho e, no fim, a sua volta do mesmo ponto e no mesmo volume.
  - Se não tocar, `logs/jarvis.log` tem a linha "Música do briefing:" com a etapa, o erro e o tempo.
- [ ] A janelinha do canto por cima de um vídeo (testada só no navegador de teste).
