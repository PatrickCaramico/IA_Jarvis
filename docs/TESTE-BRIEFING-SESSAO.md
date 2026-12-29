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

## Falta conferir com o senhor
- [ ] O rosto de verdade na câmera.
- [ ] O briefing com a voz e o Spotify.
- [ ] A janelinha do canto por cima de um vídeo (testada só no navegador de teste).
