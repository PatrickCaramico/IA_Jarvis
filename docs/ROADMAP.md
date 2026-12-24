# Roadmap priorizado do JARVIS

Definido por Patrick em 17 de dezembro de 2026.

## Ordem de prioridade
1. **Modo Fã** — Vingadores: Doomsday, Jarvis no personagem + relógio digital de contagem regressiva até a sessão. **Feito (V9.6.2, 17/12):** relógio da missão na central e no bloqueio, sessão por voz e em Configurações, marcos, nível de ameaça, checklist e clima verde (`skills/modo_fa.py`). **V9.6.3 (18/12):** tom de tirano e voz sombria, botão na central, escudo anti-spoiler (`modo_fa_escudo`) e pós-sessão (nota, impressão, cena favorita, memória e roteiro sem spoiler para o canal). Ficaram para depois: radar de novidades, maratona de preparação, frases temáticas na agenda e no clima, imagem compartilhável e easter eggs.
2. **Itens do dia a dia** — utilidade cotidiana (detalhados abaixo).
3. **Modo Foco** — guardião da atenção. Detalhes: `modo-foco.md` (ainda não está no projeto).
   **Feito (V9.6.3, 19/12), pela proposta aceita pelo usuário:** `skills/foco.py` + `modules/focus.py` (tarefa, avisos
   não urgentes guardados até o fim, toque gentil com distração de mais de 1 min, liberar sites, resumo no fim e no
   widget ⏱). Se o `modo-foco.md` chegar, comparar com o que foi feito.
4. **Demais ideias** — Guardião de caixa de entrada, Modo Criador/Estúdio, Guardião do PC/dados, Assistente de vagas, Segundo cérebro etc. Detalhes: `atualizacoes-produtivas.md` (ainda não está no projeto).
   **Modo Criador/Estúdio feito (V9.6.3, 19/12), pela proposta aceita pelo usuário:** `skills/estudio.py` (modo estúdio
   com foco, silêncio e OBS; banco de ideias de vídeo com etapas; títulos, descrição e tags pela IA; checklist de
   publicação). Ficou para depois: calendário de postagens. Revisão da Muse (20/12): fala só do que aconteceu, estúdio
   não religa por cima, limite só das ideias em andamento, busca de vídeo mais rígida e "sim" para voltar de etapa.
   **Camada de confiança (pedido de 20/12, antes do Segundo cérebro), recurso 1 feito:** histórico de ações e
   desfazer de verdade (`modules/acoes.py`, `skills/historico.py`, aba 🕘 HISTÓRICO). **Recurso 2 feito (22/12):** memória
   única com fonte, validade, privacidade e correção (`modules/perfil_vivo.py`, `skills/memoria_controle.py`). **Recurso 3
   feito (22/12):** central de atenção (`modules/atencao.py`, `skills/central_de_atencao.py`).
   Revisão de 22/12: 13 ajustes nos recursos 2 e 3 (`test_memoria_ajustes_963.py`, `test_atencao_ajustes_963.py`).
   **Onda de presença e utilidade (pedido de 22/12):** 1) autodiagnóstico, feito (`modules/autodiagnostico.py`); 2) rotinas
   sugeridas com prévia, feito (`modules/rotinas_sugeridas.py`, `modules/rotina_previa.py`); 3) HUD contextual no segundo monitor, feito (`modules/hud.py`, `skills/hud.py`).
   **Próximos três recursos (pedido de 22/12):** 1) voz mais natural e rápida, feito (`skills/voz_natural.py`; interromper é
   dizendo "Jarvis", decisão do usuário); 2) guardião da caixa de entrada, feito (`skills/caixa_de_entrada.py`); 3) Modo Família, feito (`skills/familia.py`; com ele ligado, quem fala é visita até mostrar o rosto).
   **Últimas três ideias da fila (pedido de 22/12):** 1) companheiro de jogo e canal, feito (`modules/partida.py`,
   `skills/companheiro.py`; na partida só a emergência e o timer falam, e o lembrete vai para o celular, decisão do usuário);
   2) treinador de inglês de 2 minutos, feito (`modules/ingles.py`, `skills/treinador_ingles.py`); 3) roteador inteligente de IA, feito (`modules/rota_ia.py`, `skills/roteador_ia.py`; o Claude só quando ele pedir ou no pedido privado; teto de R$ 20).
   **Segundo cérebro feito (V9.6.3, 22/12), pela proposta aceita:** `modules/anotacoes.py` e `skills/segundo_cerebro.py`
   (notas por assunto e ligadas, "o que eu sei sobre X", resumo pela IA, aba 🧩 CÉREBRO).
   **Guardião do PC/dados feito (V9.6.3, 20/12), pela proposta aceita:** `skills/guardiao_dados.py` (backup diário sem
   segredos em `C:\JARVIS-backups` ou no pendrive, 7 guardados, aviso de falha e de disco cheio, arquivos grandes
   esquecidos). Ficou para depois: restaurar um backup por voz (hoje é à mão, descompactando na pasta `data`).

---

# Itens do dia a dia — detalhamento

Regras gerais para todos: comandos por voz em português, confirmação antes de qualquer ação irreversível, dados pessoais locais/cifrados quando sensíveis, funcionar offline sempre que possível e avisar com parcimônia (nada de avalanche de notificações).

## Casa e rotina

### 1. Saindo de casa / chegando
- Comandos: “Jarvis, tô saindo”, “cheguei”.
- Saindo: checklist personalizável (chaves, carteira, celular, fone, guarda-chuva se chover), clima, trânsito até o destino do próximo compromisso, hora ideal de sair, pausar música/downloads e guardar contexto do PC.
- Chegando: resumo curto do que aconteceu (e-mail importante, entrega, lembrete vencido, próximo compromisso), retomar música/contexto se quiser.
- MVP: checklist + clima + resumo de chegada. Depois: localização do celular para sugerir automaticamente.
- **Feito (V9.6.2, 18/12):** MVP em `skills/saindo_chegando.py` (checklist editável por voz, guarda-chuva pela chance de chuva, próximo compromisso, pausa e retoma da música, bloqueio e resumo de chegada). Falta: trânsito até o destino e a localização do celular.

### 2. Lista de compras inteligente
- Comandos: “adiciona leite na lista”, “o que falta comprar?”, “comprei o leite”.
- Agrupa por setor (hortifruti, frios, limpeza…), quantidades, listas por loja, itens recorrentes com sugestão quando estão acabando.
- Sincroniza com celular para usar no mercado, com modo offline e marcar comprado com um toque.
- MVP: lista por voz + celular. Depois: preço/promoção só dos itens da lista.
- **Feito (V9.6.3, 18/12):** setores, quantidade, "o que falta comprar?", "o que está acabando?" pelo histórico de
  compras e chips "Acabando?" no painel (`modules/shopping.py`, `components/ShoppingList.jsx`). Ficaram para depois:
  listas por loja, modo offline no celular e preço/promoção.

### 3. Despensa e validade
- Comandos: “guardei leite, vence dia 20”, “o que vence essa semana?”, “o que dá pra cozinhar com o que tem?”.
- Aviso 2 dias e no dia do vencimento; lista do que está acabando alimenta a lista de compras.
- MVP: cadastro por voz + avisos. Depois: leitura de código de barras pelo celular.
- **Feito (V9.6.3, 18/12):** `skills/despensa.py` (guardar com validade, consultar, usei/acabou → lista de compras,
  o que cozinhar, avisos 2 dias antes e no dia). Ficou para depois: código de barras pelo celular.

### 4. Cozinha mão-na-massa
- Timers múltiplos nomeados por voz, conversão de medidas, receita passo a passo com “próximo passo”, substituição de ingrediente e lista de compras a partir da receita.
- MVP: timers nomeados + conversão. Depois: modo receita guiado.
- **Feito (V9.6.3, 18/12):** timers com nome e conversão de volume já existiam; `skills/cozinha.py` trouxe a conversão
  por ingrediente e o modo receita guiado. Ficaram para depois: substituição de ingrediente e lista de compras a partir
  da receita.

### 5. Entregas e encomendas
- Cadastrar código de rastreio por voz/texto ou detectar em e-mail autorizado; avisar mudanças importantes (“saiu para entrega”, “entregue”).
- Guardar nota fiscal/comprovante ligado ao pedido, útil para garantia e troca.
- MVP: rastreio manual + avisos. Depois: detecção automática em e-mail.
- **Feito (V9.6.3, 18/12):** `skills/entregas.py` (código com dígito verificador, lista, abre o rastreio oficial,
  "chegou", lembrete aos 15 e 30 dias). Sem cadastro não há consulta automática legítima (captcha / app): o senhor
  escolheu conferir na página oficial. Ficaram para depois: status automático (com cadastro grátis), nota fiscal ligada
  ao pedido e detecção no e-mail.

## Saúde e bem-estar (sem diagnóstico)

### 6. Sono
- Calcula horário-alvo de dormir pelo primeiro compromisso de amanhã; rotina de desacelerar (luz/HUD suave, música baixa, resumo do dia em 30s).
- Registro simples ao acordar: dormiu bem? energia de 1 a 5. Tendência semanal sem julgamentos.
- MVP: horário-alvo + boa noite guiado. Depois: integração com relógio/celular.
- **Feito (V9.6.3, 19/12):** `skills/sono.py` (horário-alvo pelo despertador ou primeiro compromisso, lembrete opcional
  30 min antes, registro "dormi bem, energia 4" e tendência da semana). O boa noite guiado é o protocolo "vou dormir".

### 7. Corpo em dia
- Água (já existe), pausas de tela, alongamento guiado curto, remédios com confirmação “já tomei” e histórico.
- Diário rápido de humor/energia por voz em 10 segundos; retrospectiva mostra padrões.
- MVP: remédios + pausas. Depois: metas e gráficos.
- **Feito (V9.6.3, 19/12):** `skills/remedios.py` (remédios com horários, lembrete na hora e 30 min depois, "já tomei",
  consulta; pausas de tela opcionais). Ficaram para depois: alongamento guiado e gráficos (o diário de humor
  entrou na Atualização Baymax).

### 8. Consulta preparada
- Antes: reunir sintomas/anotações que Patrick ditou, perguntas e exames guardados; lembrete com o que levar.
- Depois: ditar orientações e próximos passos; criar lembretes de retorno/exame.
- Privacidade máxima: local, cifrado, nunca compartilhar sem ordem explícita.

## Dinheiro do dia a dia

### 9. Contas sem susto
- Cadastro por voz: “conta de luz vence dia 10, uns 180 reais”. Avisos 3 dias, 1 dia e no dia; confirmar “paguei”.
- Visão de parcelas: o que termina quando e quanto libera por mês; total fixo mensal estimado.
- Só organização e lembrete — nenhuma movimentação de dinheiro.
- **Feito (V9.6.3, 18/12):** `skills/contas.py` (cadastro, "paguei", consulta, total fixo, parcelas e avisos 3 dias /
  véspera / no dia / 1 dia depois, das 9h às 21h).

### 10. Preço justo
- Lista de desejos (jogos/produtos) com preço-alvo; avisar só quando cair de verdade, com histórico simples.
- Histórico de compras ligado a garantia/troca (“quando comprei o controle?”).

### 11. Assinaturas sob controle
- Lista do que renova, quando e quanto; aviso antes de renovar com opção “manter/cancelar depois”.
- Total mensal de assinaturas e alerta de aumento de preço.
- **Feito (V9.6.3, 19/12):** `skills/assinaturas.py` (cadastro mensal/anual, aumento com histórico, total por mês,
  aviso 3 dias antes de renovar). O JARVIS não cancela nada; "cancelei" só tira da lista.

## Pessoas e memória social

### 12. Não esquecer ninguém
- Aniversários e datas importantes com aviso antecipado; sugestão de mensagem no tom certo.
- “Faz tempo que não fala com X” apenas para pessoas que Patrick marcar, sem vigiar conversas.
- **Feito (V9.6.3, 18/12):** `skills/aniversarios.py` (anotar no perfil, consultar, aviso uma semana antes e no dia,
  mensagem de parabéns no tom certo). Ficou para depois: "faz tempo que não fala com X".

### 13. Memória de conversas
- “Anota que combinei com fulano de…” → depois, “o que combinei com fulano?” com data e contexto.
- Só guarda o que Patrick mandar guardar; apagar fácil por pessoa/assunto.

### 14. Presentes e ocasiões
- Ideias por pessoa a partir de gostos anotados, orçamento, lembrete com antecedência e registro do que já deu em anos anteriores.

## Lazer e cultura

### 15. Cinema, séries e jogos
- “Tenho 1 hora, o que assisto/jogo?” conforme tempo, humor e o que já viu/jogou; maratonas com progresso.
- Contagens regressivas reutilizáveis (base do Modo Fã) e escudo anti-spoiler.

### 16. Modo Torcedor ampliado
- Além do Palmeiras: outros times/esportes, lembrete de jogo, onde assistir, placar ao vivo no HUD e resumo pós-jogo.

### 17. Música pelo momento
- Playlists por contexto (foco, treino, faxina, dormir, dirigir), “toca algo parecido”, volume inteligente por horário/atividade.

### 18. Viagem leve
- Checklist de mala por clima e dias, documentos no cofre, roteiro dia a dia, câmbio, frases úteis e modo offline no celular.

## Segurança e tranquilidade

### 19. Cofre de documentos
- Documentos, comprovantes, garantias e contratos com busca rápida (“cadê a garantia da TV?”).
- Acesso por rosto/PIN, backup cifrado, registro de quem abriu e quando.

### 20. Sentinela da casa/PC
- Avisar armazenamento cheio, backup atrasado, login estranho, programa pesado e saúde do Jarvis, sempre com ação sugerida em linguagem simples.
- Relatório semanal curto: “tudo certo” ou lista do que pede atenção.

### 21. Emergência
- Contatos importantes, informações médicas básicas escolhidas por Patrick e comando rápido para exibir/ligar.
- Tela de emergência acessível mesmo com a central bloqueada, só com o essencial.

## Aprendizado contínuo

### 22. Inglês no bolso
- Palavra/frase do dia ligada aos interesses (games, tecnologia), treino de 2 minutos por voz, revisão espaçada dos erros.

### 23. Aprenda qualquer coisa
- Trilha curta diária sobre um tema, quiz rápido, progresso e “me ensina como se eu tivesse 12 anos”.

### 24. Leitura assistida
- Resumir artigo/PDF, ler em voz alta, guardar destaques e buscar depois (“onde li sobre…”).

---

## Fases sugeridas dentro dos itens do dia a dia
- **Fase A (impacto imediato, esforço baixo):** saindo/chegando, lista de compras, contas sem susto, aniversários, entregas.
- **Fase B:** despensa/validade, cozinha, sono, corpo em dia, assinaturas, preço justo.
- **Fase C:** memória de conversas, presentes, lazer completo, viagem, aprendizado.
- **Fase D (sensível, com cuidado extra):** cofre de documentos, consulta preparada, emergência, sentinela avançada.

## Sugestões extras da Muse
- **Central de avisos inteligente:** um único lugar que decide o que interrompe, o que espera e o que vira resumo — base para todos os itens sem virar spam.
- **Modo visita/família:** HUD simplificado e comandos básicos para outras pessoas usarem sem acessar dados pessoais.
- **Acessibilidade:** letras grandes, alto contraste, comandos por gestos e leitura de tela.
- **Exportar/importar tudo:** backup completo e portátil das listas, memórias e configurações, para nunca ficar refém de um PC só.

---

## Atualização pelo uso real (23/12/2026)

Em PRs separados, nesta ordem: 1) Modo Gamer silencioso com preset de janelas (**feito**, `modules/modo_gamer.py`, `skills/modo_gamer/`);
2) segurança sem repetir aviso nem tentar reconhecer quem só passa (**feito**, `skills/seguranca/`, `modules/espera_rosto.py`); 3) tela Hoje, menu por intenção e estado legível (**feito**, `modules/hoje.py`, `utils/menu.js`);
4) "enquanto eu estava fora" e briefing sem repetição (**feito**, `modules/ausencia.py`, `skills/o_que_perdi.py`); 5) páginas de Memória e Fontes de dados (**feito**, `modules/fontes.py`, `components/MemoryScreen.jsx`).

**Ideia futura, só com pedido dele:** E.D.I.T.H., uma IA de sugestões só no celular, companheira leve do Jarvis do PC, e modos Fã novos
(Miranha e Homem de Ferro em Guerras Secretas).

---

## Base que já existe no JARVIS

Antes de começar um item, veja o que já dá para reaproveitar (toda habilidade nova é uma Skill em `backend/skills/`,
conforme o `CLAUDE.md`):

| Item do roadmap | O que já existe |
|---|---|
| 1. Saindo / chegando | "O que eu perdi?" (`skills/o_que_perdi.py`), rotinas por voz e por contexto (`skills/rotinas.py`), clima e agenda do briefing |
| 4. Cozinha | timers por voz (`skills/timer_controle.py`), conversor de medidas (`skills/dia_a_dia.py`) |
| 6. Sono | briefing do dia, horário de silêncio, agenda (iCal) |
| 7. Corpo em dia | água de hoje (cartão do bloqueio), tempo de tela (`skills/tempo_de_tela.py`) |
| 12. Não esquecer ninguém | contagens regressivas (`modules/countdowns.py`), calculadora de datas (`skills/datas.py`) |
| 13. Memória de conversas | memória pesquisável (`modules/memory_index.py`, `skills/memoria_busca.py`), "onde guardei" (`skills/onde_guardei.py`) |
| 15. Cinema, séries e jogos | contagens regressivas (base do Modo Fã) |
| 16. Modo Torcedor ampliado | Modo Torcedor do Palmeiras e escalação (`skills/escalacao.py`) |
| 17. Música pelo momento | Spotify (`skills/spotify_playlist.py`), música de entrada |
| 19. Cofre de documentos | biblioteca e leitor de PDF (`skills/biblioteca_pdf.py`, `skills/leitor_pdf.py`), bloqueio por rosto/PIN |
| 20. Sentinela da casa/PC | System Guard, auto-análise, saúde do JARVIS, relatório de segurança (`skills/seguranca/`) |
| 21. Emergência | tela de bloqueio com widgets públicos (`skills/tela_de_bloqueio.py`) |
| 24. Leitura assistida | leitor de PDF por voz e resumo pela IA |
| Central de avisos inteligente | avisos guardados com a central travada, "me avisa quando…" (`skills/me_avisa.py`) |
| Modo visita/família | visitante no bloqueio (`lock_guest_enabled`) |
| Acessibilidade | escala de texto, alto contraste, menos animação |
| Exportar/importar tudo | `/api/prefs/export` e `/api/prefs/import` (só as preferências, ainda não as listas e memórias) |
