# Medição da ilha entre telas (V9.6.8)

Feita em 28/12/2026, das 20h10 às 20h25, no PC do Patrick, com o programa de verdade numa **cópia isolada** (outra janela, outros dados,
outra porta) e os dois monitores ligados: o principal (1920 x 1080, escala 125%) e o da esquerda (1920 x 1080, 100%). Ninguém usava o PC e
não havia jogo aberto. O mouse foi movido pelo teste.

## Processador (% de um núcleo, 15 s por linha)

| Situação | Programa antes | Programa depois | Página antes | Página depois |
|---|---|---|---|---|
| Escondida no topo (em espera) | 1,0 e 1,5 | **1,4** | 0,2 e 0,6 | 0,8 |
| À vista, no principal | 0,3 | 0,5 | 11,0 | 14,5 |
| À vista, na tela da esquerda | não existia | 0,2 | não existia | 11,2 |

- A primeira versão lia todos os monitores a cada segundo e gastava 2,2% escondida. Agora ela só faz a leitura completa quando algo muda, ou a cada 10 s.
- As linhas "à vista" foram medidas antes dessa correção. A diferença entre 11,0 e 14,5 está dentro da variação de uma rodada para outra: a página não mudou.

## Conferido nos dois monitores

| Passo | Resultado |
|---|---|
| Centralizada no principal | No meio exato (antes, 52 pixels à esquerda) |
| Arrastar do principal para a esquerda | Foi, com o mesmo tamanho aparente (420 x 60 pixels a 125%, 336 x 48 a 100%) |
| Lugar e tamanho por tela | Grande só na da esquerda; ao voltar, a principal continuou média |
| Esconder e chamar pelo topo | Só o topo da tela em que ela está a chama |
| Painel aberto nas duas | Inteiro dentro da tela |
| Arrastar até a borda | Para na borda |
| Monitor que some (**simulado**) | Em até 2 s estava na principal, à vista; religado, voltou ao lugar |
| Monitor em cima do principal (**simulado**) | Some em vez de subir para a tela de cima |

## Arraste sem pulo (28/12, 21h16)

Arraste de verdade entre as duas telas, com o tamanho da janela lido a cada 30 ms.

| Passo | Resultado |
|---|---|
| Da principal (125%) para a esquerda (100%), na mão | 420 x 60 o tempo todo, com o desenho igual |
| Ao soltar | 336 x 48 em 0,01 s |
| De volta para a principal, na mão | 336 x 48 o tempo todo |
| Ao soltar | 420 x 60 em 0,01 s |
| Principal trocada no Windows (**simulado**) | A ilha sem tela escolhida foi para a nova principal, à vista, e voltou quando desfiz |

## Falta o Patrick conferir

| Passo | O que esperar | Resultado |
|---|---|---|
| Desligar o segundo monitor (ou tirar o cabo) com a ilha nele | Ela aparece na principal em até 2 segundos | |
| Trocar a tela principal nas Configurações do Windows | A ilha segue inteira à vista, fora da barra de tarefas | |
| Ligar de novo | Ela volta para onde estava | |
| "Jarvis, joga a ilha para a outra tela", por voz | Vai em até 3 segundos | |
| Entrar num jogo e ligar o Modo Gamer com a ilha na segunda tela | Ela fica recolhida | |
