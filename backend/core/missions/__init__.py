"""V9.6.2: Missões do JARVIS (fase 1, MVP).

O usuário dá um objetivo ("me deixa pronto para trabalhar"); o JARVIS planeja os passos com as próprias Skills
(planner), roda um por um mostrando o progresso no cartão MISSÃO (runner), pede o "sim" só no que é sensível e
fala um relatório no fim. O estado fica em data/missoes_jarvis.json (state) para sobreviver a um reinício.
As receitas prontas ficam em recipes. As Skills de controle estão em skills/missoes/.
"""
