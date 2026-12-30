# JARVIS — Comandos do dia a dia

**Versão do projeto:** 9.3.0 (Windows). Substitui o antigo `Guia de comandos do dia a dia.md`.

> Montado a partir do código do projeto. Se algum comando não responder como descrito, me avise que eu ajusto o guia.
> Para a lista técnica de rotas, veja [API.md](API.md); para o `.env`, [CONFIGURACAO.md](CONFIGURACAO.md).

## 1. Abrir, parar e conferir

| Quero… | Como fazer |
| --- | --- |
| **Ligar o JARVIS** | Duplo clique em `Iniciar-JARVIS.bat` (sobe backend e frontend em segundo plano e abre o navegador). |
| **Ligar em modo desenvolvimento** | Duplo clique em `Iniciar-JARVIS-Dev.bat` (ativa `--reload` para recarregar o backend automaticamente ao editar código). |
| **Abrir o painel** | Navegador em `http://127.0.0.1:5173` (também funciona `http://localhost:5173`). |
| **Sempre ligado (V8.12.3, padrão)** | O JARVIS liga sozinho em segundo plano ao entrar no Windows (sem janela e sem abrir aba), religa se cair (guardião) e, **na tomada**, não deixa o PC dormir por inatividade (a tela ainda apaga). Configurações › **Inicialização** › "Sempre ligado" e "Não deixar o PC dormir na tomada", ou diga "liga o JARVIS junto com o Windows" / "não liga mais com o Windows". Também dá pelo `Instalar-JARVIS-no-Windows.bat` / `Remover-JARVIS-do-Windows.bat`. Desligado, ele não volta a ligar sozinho. |
| **Ficar sempre ligado (V8.11)** | O **guardião** (liga junto com o JARVIS) confere a cada 10 s: se o JARVIS cair sozinho, liga de novo em ~45 s (no máximo 4 vezes por hora). **V9.6.8:** se ele continua aberto e só está lento (PC sobrecarregado), espera até 3 min antes de religar. Não interfere em atualizações nem no `Parar-JARVIS.bat`. Registro em `logs\guardiao.log`. |
| **Ligar e desligar o PC (V9.6.2, padrão)** | Ao entrar no Windows, o app abre **já na tela de bloqueio** (a janela grande, além da ilha), a central fica bloqueada de verdade (sem briefing) e, quando a central responde, o JARVIS diz uma frase curta: "Sistema ligado, senhor. Tudo pronto." (varia; se foi a reserva que ligou, avisa também). Ao **desligar ou reiniciar**, ele diz "Sistema desligando, senhor." ("Encerrando a sessão, senhor." ao sair da conta), com o áudio já pronto e no máximo uns 4 s, sem nunca impedir o desligamento; o guardião não religa o JARVIS nessa hora. Religadas comuns (guardião, atualização, Iniciar manual, botão LIGAR do site) não falam nada. Configurações › **Inicialização** › "Ao entrar no Windows, abrir: **O app na tela de bloqueio**" e "**Avisar por voz ao ligar e ao desligar**". |
| **Atualizar ao abrir (V8.11)** | Ao abrir a central no PC (pelo site ou aqui), se tiver versão nova o JARVIS atualiza na hora, com a barra de progresso, e já abre na versão nova. Desligar: Configurações › Inicialização › "Atualizar ao abrir a central". Se a atualização falhar, ele não tenta de novo pelos próximos 15 min. |
| **Microfone como a Alexa (V9.6.3)** | **Começa desligado** a cada vez que o PC liga, com o ícone de microfone do Windows apagado. São dois modos: **desligado** (fala só pelo 🎙, pelo espaço, pela tecla do app ou pelo **P** no bloqueio: abre, ouve um pedido e fecha) e **espera pelo “Jarvis”**, que reconhece só o nome, aqui no PC. O que se fala antes do nome não é gravado, transcrito, enviado nem registrado. Chamou: bipe curto, a tela mostra **Ouvindo**, ele atende e volta a esperar; ninguém falou em 8 s, fecha calado. Liga e desliga no indicador do topo, em Configurações › **Microfone** ou com "Jarvis, desliga o microfone". O antigo "sempre ligado" saiu. |
| **Indicador do microfone (V9.6.3)** | Sempre à vista na central, no bloqueio, no HUD do segundo monitor, no app e na ilha, com palavra e cor: **Microfone desligado** (cinza), **Esperando “Jarvis”** (ciano), **Ouvindo** (verde), **Espera pausada** (âmbar: jogo, reunião ou gravação, se o senhor marcou) e **Erro no microfone** (vermelho, com o motivo). Vem do que o ouvido está fazendo, não da preferência. |
| **Teste do “Jarvis” (V9.6.3)** | Configurações › Microfone › **Testar o meu “Jarvis”**: a tela pede o nome três vezes e duas frases parecidas, mostra o que reconheceu e sugere a sensibilidade. Nada do teste é guardado nem vira pedido. |
| **Desligar o JARVIS** | ⏻ DESLIGAR no ⚙ GERENCIAR da tela de bloqueio ou no CONTROLES da central (seção CENTRAL), com dois cliques (o 1º vira "CONFIRMAR?"); só aparece no próprio PC. Ou o ⏻ da ilha ou do Modo Desk (V9.6.2: desliga tudo — guardião, backend, servidor da central e ouvido offline — e fecha o app; antes só fechava o app e o ouvido seguia bipando) ou duplo clique em `Parar-JARVIS.bat` (o mesmo). Para ligar de novo: `Iniciar-JARVIS.bat` ou o atalho do JARVIS. |
| **Reiniciar** | `Parar-JARVIS.bat`, esperar 3 segundos, depois `Iniciar-JARVIS.bat`. |
| **Ver o erro quando não abre** | Parar primeiro; depois duplo clique em `Diagnostico-Backend.bat`. Ele roda o backend com a janela visível e mostra o erro. |
| **Usar no celular (V5)** | Baixe o APK da [Release mais recente](https://github.com/PatrickCaramico/IA_Jarvis/releases/latest) ou inicie o JARVIS em modo de rede. No bloqueio do PC, toque em **CELULAR** e escaneie o QR; toque em **ABRIR O JARVIS** e digite o PIN principal. PC e celular precisam estar na mesma Wi-Fi. Para ficar só no PC: `set JARVIS_LOCAL=1` antes de rodar. |

| **Ver status e logs** | `Status-JARVIS.bat` e `Ver-Logs.bat`. |
| **Fazer backup dos seus dados** | `Backup-Dados.bat` (copia a pasta `data`). |
| **Levar só os ajustes para outro PC** | Configurações > Geral > **Exportar ajustes** (gera um JSON); no outro PC, **Importar ajustes**. |
| **Pedir ajuda com um erro** | Configurações > Geral > **Copiar diagnóstico** e cole na conversa. Não leva chaves, PIN nem seus pedidos. |

**Dica:** rodar um .bat de dentro do CMD fecha a janela, porque os scripts terminam com `exit`. Para evitar, use duplo clique, ou escreva `start "" Iniciar-JARVIS.bat`.

## 2. Comandos no CMD

Abra o CMD na pasta do projeto: no Explorador de Arquivos, entre na pasta `JARVIS`, clique na barra de endereço, digite `cmd` e tecle Enter.

> **Aviso:** Os exemplos abaixo servem no próprio computador (`localhost` / `127.0.0.1`). Caso realize requisições a partir de outro aparelho conectado à rede local, é necessário incluir o cabeçalho `-H "X-Jarvis-Token: <seu_token>"` (ou o parâmetro `?token=<seu_token>`).

| O que faz | Comando |
| --- | --- |
| Ver se o backend está no ar | `curl http://127.0.0.1:8000/api/health` |
| Ver se as portas estão ocupadas | `netstat -ano \| findstr ":8000"` e `netstat -ano \| findstr ":5173"` |
| Ver a cota diária de pesquisa profunda | `curl http://127.0.0.1:8000/api/search/quota` |
| Ver os timers ativos | `curl http://127.0.0.1:8000/api/timers` |
| Ver as tarefas | `curl http://127.0.0.1:8000/api/tasks` |
| Ver os lembretes | `curl http://127.0.0.1:8000/api/reminders` |
| Ver os últimos eventos | `curl "http://127.0.0.1:8000/api/logs?limit=20"` |
| Cancelar fala e resposta em andamento | `curl -X POST http://127.0.0.1:8000/api/cancel` |
| Mandar uma pergunta ao JARVIS | `curl -X POST http://127.0.0.1:8000/api/chat -H "Content-Type: application/json" -d "{\"message\":\"que horas são\"}"` |
| Abrir a documentação da API | Navegador em `http://127.0.0.1:8000/docs` |
| Atualizar dependências do backend | `backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt` |
| Atualizar dependências do frontend | `cd frontend` e depois `npm install` |
| Abrir o projeto no VS Code | `code .` |
| Rodar os testes | `backend\venv\Scripts\python.exe -m pytest -q backend\tests scripts\tests` e `cd frontend` + `npm test` |
| Conferir o código (lint) | `cd backend` + `ruff check .` (depois de instalar o `requirements-dev.txt`) e `cd frontend` + `npm run lint` |
| Atualizar o `docs/API.md` | `backend\venv\Scripts\python.exe scripts\dev\gerar_api_md.py` |

Se `curl` não responder, o JARVIS provavelmente está desligado: use o `Iniciar-JARVIS.bat`.

## 3. Atalhos de teclado e tela

| Tecla | O que faz |
| --- | --- |
| **Espaço** (tela principal) | Liga ou desliga o microfone. Na tela de entrada, confirma a entrada. |
| **Espaço** (tela de bloqueio) | Começa a ler o rosto. Um **número** já abre o PIN com ele digitado; **Esc** volta, ou cancela a leitura do rosto (V9.6.3). |
| **Animação do desbloqueio** (V9.6.8) | Configurações › Bloqueio › Aparência › **Animação**: Completo, Discreto ou Desligado. Não atrasa a entrada e se desliga sozinha no modo leve e no Modo Gamer. |
| **Esc** | Cancela a fala e a resposta em andamento. Se as configurações estiverem abertas, fecha as configurações. |
| **Setas esquerda e direita** | Trocam de tela quando o painel de telas está aberto. |
| **Ctrl + F5** | Recarrega o painel sem cache (bom depois de uma atualização). V9.6.8: se a sessão ainda vale, abre sem nova leitura e diz isso; ela vence 12 horas depois do rosto, do PIN ou da digital, mesmo com a central aberta, ou se ela ficou fechada mais tempo que o bloqueio automático. |

O Espaço e o P não agem enquanto você está digitando em um campo de texto.

## 4. Comandos de voz

Fale naturalmente; os exemplos abaixo são modelos, não frases exatas.

### Rotina do dia

| Exemplo | O que faz |
| --- | --- |
| "Bom dia" / "Resumo do dia" | Briefing em etapas: abertura (há algo urgente?), clima, agenda, e-mails, notícias (tecnologia, IA, política) e saúde sob demanda, um card por assunto, e uma recomendação do dia no fim. **→** ou PRÓXIMO ▸ pula o assunto; Esc ou ✕ CANCELAR interrompe. |
| Na tela de bloqueio: "Jarvis, como está o clima?" (V9.6.3) | Responde falando, com a frase curta no rodapé por alguns segundos. Contas, timers e outras perguntas públicas também. O que é do senhor pede para desbloquear. |
| Na tela de bloqueio: "Jarvis, abre o clima" (V9.6.3) | Fala a previsão de agora. "Abre o mercado", "mostra a água" e "mostra os sistemas" pedem o rosto ou o PIN: os cartões saíram do bloqueio. |
| Na tela de bloqueio: "Jarvis, toca uma música" / "pausa" (V9.6.3) | Obedece sem dizer o nome da música. "O que está tocando?" pede o rosto ou o PIN. O clima vem sem a cidade, a não ser que você diga qual ("clima em Santos"). |
| Tela "Reconectando" (JARVIS do PC fora do ar): **⟳ ATUALIZAR E LIGAR** (V9.5.3) | O PC baixa a versão mais nova e liga. Precisa do botão LIGAR instalado (Instalar-Botao-Ligar.bat); o atalho se ajusta sozinho na primeira vez que o JARVIS ligar na 9.5.3. Se o JARVIS cair ao ligar, o PC confere o motivo, instala o que faltar e, havendo versão corrigida, baixa e religa sozinho (registro em `logs\ligar.log` e `logs\backend-erro.log`). |
| Só o nome: "YouTube", "Netflix", "vai no YouTube", "entra no Netflix" (V6.5.14) | Abre como "abra o YouTube" (o reconhecimento às vezes corta o "abre"). Nomes mal ouvidos ("iutubi", "espotifai", "netflx") também são entendidos. |
| "Abra o YouTube" / "Abra o Google" (V6.5.8) | Abre numa janela média do navegador, no canto da tela, que dá para arrastar. |
| Resposta a "Em qual navegador?" (V6.5.11): "no Chrome", "Edge", "o padrão", "sempre no Chrome", "cancela" | Abre no navegador escolhido; com "sempre", não pergunta mais (volta a perguntar em Configurações › Mídia & Foco › NAVEGADOR DOS SITES). Também dá para tocar na lista que aparece. |
| "Modo bloqueio" / "Ativa o modo bloqueio" / "Volta pra tela de bloqueio" / "Bloqueia a central" (V6.5.7) | Leva a central para a tela de bloqueio (PC e celular). "Modo sentinela" faz o mesmo e fica ouvindo "Jarvis". "Bloquear a tela" bloqueia o Windows. |
| "Boa tarde" / "Resumo da tarde" (V6.5) | Resumo da tarde em etapas: o que falta da agenda de hoje, tarefas pendentes, clima, água, e-mails e as notícias dos seus temas. "Resumo" sozinho entre 12h e 18h também abre a tarde. |
| Botão **NOTÍCIAS** (rodapé) ou tocar em "notícias" (V6.5) | Janela de notícias: os temas do briefing em abas, busca de outro assunto e "Avisar no celular quando sair notícia nova". |
| "Boa noite" / "Fechar o dia" / "Boa noite, resumo do dia" | Fechamento do dia em etapas, no mesmo formato do "bom dia": tarefas pendentes, agenda de amanhã, clima de amanhã, água de hoje e anotações de hoje, um card por assunto, e uma dica para a noite. |
| "Resumo" / "Briefing" | Antes das 18h, o "bom dia"; a partir das 18h, o fechamento. |

### Telas por assunto (V4.3)

Uma palavra ou frase curta abre a tela do assunto no mesmo formato do "bom dia": um card por item,
abas, legenda e fileira no fim. Ela precisa ser só isso (com ou sem "Jarvis" ou "por favor").
Embaixo do orbe, a faixa **DIGA:** mostra as frases; clicar numa delas faz o mesmo que falar.

| Diga | Abre |
| --- | --- |
| "Notícias" / "Últimas notícias" / "Manchetes" | Radar com um card por tema: tecnologia, novos modelos de IA, política, economia e mundo. |
| "Notificações" / "Minhas notificações" | Um card por aplicativo. Na fala, só o nome do app (o conteúdo só se "ler o conteúdo" estiver ligado em Automação). Precisa da central de notificações ligada. |
| "E-mails" / "Meus e-mails" / "Caixa de entrada" | Triagem de e-mail (precisa de `EMAIL_IMAP_*`). |
| "Agenda" / "Minha agenda" / "Compromissos" | Compromissos e lembretes de hoje. |
| "Abre o calendário" / "calendário da semana" / "calendário do dia 10 de janeiro" (`calendario_abrir`, V9.6.5) | Abre o calendário do Google Agenda na tela, por mês, semana ou dia. Também em ☰ › Calendário. Não lê os compromissos em voz alta. NOVO COMPROMISSO mostra a prévia e abre o Google preenchido; só entra na agenda quando o senhor toca em Salvar. Sem o ano, vale a próxima vez que a data chega (o que passou há até um mês abre o que passou). |
| "Clima" / "Previsão do tempo" | Hoje e amanhã, um card cada. |
| "Tarefas" / "Minhas tarefas" / "Pendências" | Lista de pendências. |
| "Meus dados de saúde" / "Prontidão" | Os números de saúde na tela, e recuperação e sono falados (só porque você pediu). |
| "Comandos" / "Ajuda" / "O que posso falar" | A lista de frases com o que cada uma faz. |

Frases mais longas seguem os comandos de sempre: "adiciona tarefa comprar pão", "notícias sobre o
Palmeiras", "como está o tempo em Recife".
| "Que horas são?" / "Que dia é hoje?" | Hora e data. |
| "Como está o tempo?" / "Vai chover amanhã?" | Clima na cidade padrão (ou em outra, se você disser). |
| "Quanto está o dólar?" / "Valor do bitcoin" | Cotação em reais. |

### Tarefas, lembretes e anotações

| Exemplo | O que faz |
| --- | --- |
| "Adiciona comprar pão" | Cria tarefa. |
| "Quais são minhas tarefas?" | Lista as pendentes. |
| "Completar tarefa 1" / "Apaga a tarefa 2" | Conclui ou remove. |
| "Me lembra de ligar para o dentista amanhã às 3 da tarde" | Cria lembrete com data e hora (V5.1 entende "às 6 e meia", "às 7 da noite", "meio-dia", "sexta às 10", "dia 15 às 9", "daqui a 2 horas"). |
| "Me lembra toda terça às 19 de levar o lixo" / "Todo dia às 8 tomar o remédio" | Lembrete que repete (dias da semana ou todo dia). No celular, lembrete de saúde aparece sem o texto. Os remédios mais comuns são reconhecidos só pelo nome; com um pouco conhecido, diga "remédio" ou "tomar" junto. |
| "Quais são meus lembretes?" | Lista os pendentes. |
| "Cancela o lembrete do dentista" / "Cancela o lembrete das 15h" / "Apaga todos os lembretes" | Remove um só (pelo assunto ou pela hora) ou todos. |
| "Anote: reunião com cliente na sexta" | Salva anotação (e põe no assunto, se ele já existir e aparecer na nota). Por assunto: veja "Segundo cérebro". |
| "O que eu anotei?" / "O que anotei sobre reunião?" | Lê ou busca anotações. |

### Alarmes (V5.1, como a Alexa)

| Exemplo | O que faz |
| --- | --- |
| "Jarvis, me acorda às 7" / "Alarme amanhã às 6 e meia" | Alarme único. Sem horário ("me acorda"), ele pergunta "Para que horas, senhor?". |
| "Alarme de segunda a sexta às 6" / "Alarme todo dia às 7" / "Alarme no fim de semana às 9" | Alarme que repete. |
| "Alarme às 16 para a reunião" | Alarme com nome (o nome não aparece com a central bloqueada). |
| "Quais são meus alarmes?" | Lista os próximos. |
| "Cancela o alarme das 7" / "Apaga todos os alarmes" | Remove um ou todos. |
| Tocando: "Jarvis, parar" / "Já acordei" | Desliga (vale até com a central bloqueada). Ou o botão PARAR (ENTER). |
| Tocando: "Soneca" / "Mais 5 minutos" | Adia 9 minutos (ou o tempo dito). Ou o botão SONECA (tecla S). |

O alarme toca bipes no PC e, a cada 25 s, fala a hora ("Senhor, são 7 horas."). Sem resposta, desliga sozinho depois de 10 minutos. Se o PC estava desligado na hora, ele não toca atrasado (mais de 30 min).

### Notícias do briefing (V6.2)

O "bom dia" lê os temas de **Configurações › Geral › NOTÍCIAS DO BRIEFING** (Google Notícias, últimos 2 dias). Padrão: Tecnologia, Novos modelos de IA, Política e **Marvel com as 3 principais**. Cada tema escolhe de 1 a 5 manchetes; ideias prontas com um toque (DC, Palmeiras, Games, Fórmula 1, Bitcoin, Séries e filmes, Espaço, Star Wars…).

### Lista de compras (V6.0)

| Exemplo | O que faz |
| --- | --- |
| "Jarvis, coloca leite, pão e ovos na lista" / "adiciona café na lista de compras" | Põe na lista (vários de uma vez). |
| "Jarvis, comprei o leite" | Marca como comprado (risca na lista). |
| "Tira o pão da lista" | Remove. |
| "O que tem na lista de compras?" | Lê o que falta comprar. |
| "Limpa a lista de compras" / "limpa a lista inteira" | Apaga o que já foi comprado (ou tudo). |
| "Coloca 2 litros de leite na lista" / "1kg de carne" / "meia dúzia de ovos" (V9.6.3) | Guarda a quantidade à parte do item; repetir o item só troca a quantidade. |
| "O que falta comprar?" (V9.6.3) | Lê a lista; com mais de 4 itens, por setor, na ordem do mercado. Lembra também até 2 itens que devem estar acabando. |
| "O que está acabando?" / "sugere compras" (V9.6.3) | Itens comprados pelo menos 3 vezes cujo intervalo médio já passou desde a última compra. |

A lista aparece no painel LISTA DE COMPRAS (no celular, logo abaixo da conversa), com caixinhas para marcar no mercado.
V9.6.3: cada item ganha um setor (Hortifruti, Padaria, Frios e laticínios, Carnes e ovos, Mercearia, Bebidas,
Congelados, Limpeza, Higiene, Pet ou Outros, por um dicionário simples, sem IA) e o painel agrupa por setor, com a
quantidade num selo ao lado. Cada "comprei" (por voz ou pela caixinha) entra em `data/compras_historico.json`, e o
painel mostra "Acabando? ＋ café" para pôr de volta com um toque.

### Rotinas em 1 comando (V6.0)

| Exemplo | O que faz |
| --- | --- |
| "Jarvis, vou dormir" / "modo dormir" | Pausa a música, para o foco, baixa o volume e fala o despertador, o primeiro compromisso e o clima de amanhã. |
| "Jarvis, estou saindo" / "modo saindo de casa" | Fala o clima agora e a lista de compras, pausa a música e bloqueia o computador. |
| "Modo trabalho" / "protocolo gravação" | Os protocolos de antes também respondem por "modo …". |

Monte as suas em Configurações › Automação › Protocolos (passos novos: pausar a música, bloquear o computador, resumo de amanhã, clima agora, ler a lista de compras).

### WhatsApp que envia (V9.6.2, `skills/mensagem_whatsapp.py`)

| Exemplo | O que faz |
| --- | --- |
| "Manda mensagem pra Ana dizendo que eu chego às 8" / "manda um zap pro João: bom dia" / "WhatsApp para a Ana: já estou saindo" / "fala pra minha mãe no WhatsApp que já jantei" | Pergunta: "Mando para Ana: "eu chego às 8"? Diga sim para enviar." No "sim", abre a conversa no aplicativo WhatsApp do Windows, confere que a janela dele está na frente e aperta Enter: "Mensagem enviada para Ana, senhor." Skill `enviar_whatsapp` (crítica: só depois do sim, e recusa pedido vindo de outro aparelho). |
| (sem o aplicativo do WhatsApp no PC) | Abre o WhatsApp Web com a mensagem pronta e diz que é só tocar em enviar: ele não envia pelo Web, que pode estar desconectado. |
| (janela não veio para a frente, ou o senhor trocou de janela) | Não aperta nada: "Abri a conversa com a Ana com a mensagem pronta, mas não consegui enviar sozinho, senhor. É só tocar em enviar." |
| "Manda mensagem pra João dizendo oi" (sem número salvo) | "Não tenho o número de João, senhor. Diga, por exemplo: salva o contato João 11 99999 8888." Skill `whatsapp_sem_contato`. |
| "Salva o contato Ana 11 99999-8888" / "salva o número da Mãe: (11) 98888-7777" / "o número do João é 11 97777 6666" | "Contato Ana salvo, senhor. Número terminado em 8888." Fica só neste PC (`data/contatos.json`, um por perfil). Skill `salvar_contato_whatsapp`. |
| "Quais contatos você tem?" | Diz os nomes salvos (nunca os números). Skill `listar_contatos_whatsapp`. |

O JARVIS não lê a agenda do celular: cada pessoa precisa ser salva uma vez. "Manda pro celular" continua sendo a
skill `manda_pro_celular`.

### Modo Fã: a missão até a sessão do filme (V9.6.2, `skills/modo_fa.py`)

| Exemplo | O que faz |
| --- | --- |
| "Liga o Modo Fã" / "desliga o Modo Fã" | Liga o clima de central de comando (brilho verde) e o relógio da missão na central e no bloqueio: "Modo Fã ativado, senhor. Faltam 1 dia e 14 horas para a sessão de Vingadores: Doomsday." Skill `modo_fa_ligar`. |
| "Minha sessão é sábado às 10:15 no Cinemark Tietê, sala 7, assento F12" | Registra a sessão e liga o modo: "Missão registrada, senhor: sábado, 19/12, às 10:15, no Cinemark Tietê." Também "19/12 às 10h15". Sem hora, a frase segue para a IA. Skill `modo_fa_sessao`. |
| "Quanto falta para a sessão?" / "quanto falta pro filme?" / "nível de ameaça" / "status do modo fã" | "Senhor, faltam 2 dias e 1 hora para a sessão de Vingadores: Doomsday. Nível de ameaça: elevado." Skill `modo_fa_status`. ("Status da missão" continua sendo das Missões.) |
| "Checklist da sessão" / "marca o ingresso no checklist" / "pipoca ok" | Ingresso, documento, transporte, pipoca, chegar com antecedência e celular no silencioso. Também clicando nos chips do relógio. Skill `modo_fa_checklist`. |
| "Já assisti o filme" | "Missão cumprida": desliga o modo e para os avisos. Skill `modo_fa_assisti`. |

Avisos (uma vez cada, tela + celular + voz fora do silêncio): 30 dias, 7 dias, 24 horas, hora de sair de casa
(Configurações › Modo Fã, padrão 1 hora antes), 1 hora e na hora da sessão. Marco que já passou quando o modo foi
ligado não é falado atrasado. Nível de ameaça: baixo (mais de 30 dias), moderado, elevado (menos de 7 dias), crítico
(menos de 24 h) e máximo (última hora). Nos últimos 10 s, a contagem final ocupa o cartão. O bloqueio mostra só o
título e a contagem, nunca o cinema, a sala nem o assento. Tudo editável em Configurações › Modo Fã 🎬. No tema Doomsday as falas de contagem terminam com uma frase sombria
sorteada (`modules/modo_fa.SOMBRIAS`), o reator fica esmeralda e um selo de runas gira em volta dele.
V9.6.3: com o aviso de sair 1 hora antes (o padrão), "hora de sair" e "falta 1 hora" viram um aviso só (antes o de
sair se perdia); a voz fica mais grave e lenta com o modo ligado (Voz sombria, em Configurações › Modo Fã); o botão
"◈ MODO FÃ" fica em Controles › Modos de ambiente.
**Escudo anti-spoiler (V9.6.3, skill `modo_fa_escudo`):** com o Modo Fã ligado e o filme ainda não assistido, as
manchetes que falam do filme somem das notícias (cartões, briefing, bloqueio, avisos e o resumo da IA). Termos: as
palavras do título e, no Doomsday, "Avengers", "Doutor Destino", "Marvel"... (`modules/modo_fa.spoiler_terms`). Por voz:
"desliga o escudo anti-spoiler" / "liga o escudo anti-spoiler"; também em Configurações › Modo Fã. Depois do "já
assisti o filme", o escudo sai sozinho.
**Pós-sessão (V9.6.3, skills `modo_fa_assisti`, `modo_fa_nota` e `modo_fa_impressao`):** "já assisti o filme" (ou
"voltei do cinema", "acabei de ver o filme") encerra a missão e pergunta a nota. "Nota 9" (até 2 dias depois; o número
sozinho, "nove", só nos 10 minutos seguintes) e "achei o filme incrível…" ficam guardados no Modo Fã e na memória
pesquisável ("que nota eu dei pro Doomsday?"). Se o senhor não disser nada, 3 horas depois da sessão o JARVIS pergunta
como foi (uma vez, até 12 horas depois). A central mostra o cartão "◈ MISSÃO CUMPRIDA" com a nota por 24 horas.
"Minha cena favorita foi…" (skill `modo_fa_cena`) guarda a cena no Modo Fã e na memória, nunca no roteiro. "Gera o
roteiro do filme pro canal" / "roteiro sem spoiler para o canal" (skill `modo_fa_roteiro`) pede à IA um Shorts de 45 a
60 s em 4 partes (título, gancho, meio, fechamento), sem spoiler, com a nota e a impressão; mostra na tela, copia para
a área de transferência e guarda na memória. Antes de assistir, vira um roteiro de expectativa.

### Rotinas por voz (V9.6.2, skill `rotinas`)

| Exemplo | O que faz |
| --- | --- |
| "Jarvis, cria uma rotina estudo: abre o Notion, toca lofi no YouTube e foco de 25 minutos" | Cria (ou refaz) a rotina. Cada pedaço vira um passo: volume, foco, silêncio, pausar música, bloquear, clima, resumo de amanhã, lista de compras e "fala …" viram passos próprios; o resto é um pedido comum que o JARVIS já entende (abrir, tocar no YouTube, timer, organizar janelas). Sem vírgula também vale ("abre o Notion toca lofi"). |
| "Modo estudo" / "rotina estudo" | Roda a rotina, passo a passo, e diz o que não deu certo. |
| (pelo celular) "Modo estudo" | Roda só o que pode: não abre programa nem site e não lê frases, agenda ou compras. Criar, mudar e ver os passos é só no PC. |
| "O que faz a rotina estudo?" / "quais são minhas rotinas?" | Fala os passos (e o horário) / a lista. |
| "Roda o modo trabalho todo dia útil às 9h" | Agenda: roda sozinha no horário (uma vez por dia) e fala "Rotina Trabalho, no horário…". Vale "toda segunda e quarta às 19 30", "no fim de semana às 10h", "todo dia às 11 da noite". Rotina nova, mudada ou com passo que sai do PC mostra a prévia antes e só ganha o horário depois do "sim". |
| "Tira o horário da rotina trabalho" | A rotina volta a rodar só quando você pede. |
| "Roda o modo trabalho quando eu abrir o VS Code" | Gatilho por contexto (V9.6.2): roda sozinha quando o programa vem para a frente. Vale "…quando eu conectar o fone", "…quando começar uma reunião" (compromisso com link do Meet/Zoom/Teams ou com nome de reunião, como "Daily") e "…sempre que começar um compromisso com aula no nome". A mesma rotina espera 30 min para rodar de novo pelo contexto; com a central bloqueada, não roda. |
| "Tira o gatilho da rotina trabalho" | A rotina deixa de depender do contexto. |
| "Apaga a rotina estudo" | Pergunta antes; só apaga depois do "sim". |

Uma rotina não chama outra e não roda ação que pede "sim" (apagar, fechar programa): essas, peça sozinhas.

### O que eu perdi? (V9.6.2, skill `o_que_perdi`)

| Exemplo | O que faz |
| --- | --- |
| (sozinho) | Ficou 5 min sem mexer no PC ou bloqueou a central? Ao voltar, depois de 10 min ou mais, aparece o cartão "ENQUANTO O SENHOR ESTEVE FORA" e ele fala, em até 3 frases: timers que terminaram, lembretes que tocaram, avisos, rotinas que rodaram, notificações (se a central de notificações estiver ligada), falhas (só a contagem) e o próximo compromisso das próximas 2 horas. Sem novidade, fica calado; com a central bloqueada, não mostra nada; no foco, no modo silencioso e no horário de silêncio, só o cartão. |
| "O que eu perdi?" / "o que aconteceu enquanto eu estava fora?" / "me põe a par" | O mesmo resumo, da última ausência (se acabou há menos de 30 min) ou das últimas 2 horas. |
| "Desliga o resumo da volta" / "liga o resumo da volta" | Para (ou volta a) falar sozinho na volta; a pergunta continua valendo. |
| (ao liberar a central) | V9.6.2: os avisos que chegaram com a central travada (a tela só diz "Guardei um aviso, senhor. Mostro quando o senhor entrar.", sem voz) aparecem ao liberar, mesmo numa volta curta: cartão "ENQUANTO A CENTRAL ESTAVA TRAVADA" (com o cartão da escalação, se for o caso) e uma frase. Guarda até 10. |

### Saindo de casa / chegando (V9.6.2, skill `saindo_chegando`)

| Exemplo | O que faz |
| --- | --- |
| "Tô saindo" / "estou saindo de casa" / "vou sair" | Lembra o checklist de saída (chaves, carteira e celular; o guarda-chuva entra sozinho quando a chance de chuva hoje passa de 40%) e o próximo compromisso de hoje. Cartão "SAINDO DE CASA" com o clima e a lista de compras. Pausa o Spotify guardando o ponto e bloqueia o computador logo depois de falar. Se o senhor personalizou o protocolo "saindo" em Configurações, vale o dele. |
| "Cheguei" / "cheguei em casa" / "voltei" / "tô em casa" | "Bem-vindo de volta, senhor." e o resumo do que aconteceu desde a saída (o mesmo do "o que eu perdi?"), com o cartão "BEM-VINDO DE VOLTA". Se havia música tocando na saída, pergunta "Quer que eu volte a música de onde parou?" e, no "sim", retoma do mesmo ponto. |
| "Adiciona o fone no checklist de saída" / "tira a carteira do checklist de saída" / "qual é o meu checklist de saída" | Muda ou mostra o checklist (até 10 itens). |

### Contas sem susto (V9.6.3, skill `contas`)

| Exemplo | O que faz |
| --- | --- |
| "Conta de luz vence dia 10, uns 180 reais" / "internet vence dia 20, 99,90" (`contas_cadastrar`) | Anota a conta todo mês. Se o dia deste mês já passou, começa no próximo. |
| "Parcela do celular vence dia 5, 150 reais, faltam 8" | Parcela: some sozinha depois da última. |
| "Paguei a conta de luz" / "já paguei a internet" (`contas_paguei`) | Marca o mês como pago; os avisos dela param. "Paguei 120 de luz" (valor logo depois) continua nas finanças. |
| "Quais contas vencem essa semana?" / "minhas contas" / "o que tenho que pagar esse mês?" (`contas_consultar`) | Lê as pendentes do período (padrão: 7 dias) e mostra o cartão CONTAS DO MÊS. |
| "Quanto dá minhas contas fixas?" / "quando terminam minhas parcelas?" | Total fixo do mês; o que termina quando e quanto libera por mês. |
| "Apaga a conta de luz" (`contas_apagar`, crítica) | Pergunta antes. |

Avisos (serviço `avisos_contas`): 3 dias antes, na véspera, no dia e 1 dia depois se não estiver paga, uma vez cada e só
das 9h às 21h, pelo caminho dos outros avisos (tela, celular e voz fora do silêncio; bloqueada, só "há um aviso").
Dados em `data/contas.json`. Só lembrete: nenhuma movimentação de dinheiro.

### Aniversários (V9.6.3, skill `aniversarios`)

| Exemplo | O que faz |
| --- | --- |
| "O aniversário da Ana é 12 de março" / "aniversário da minha mãe é dia 05/05" / "a Ana faz aniversário dia 3 de abril" (`aniversario_anotar`) | Anota no perfil ("O que eu sei de você"). Dizer outra data para a mesma pessoa troca a anterior. |
| "Próximos aniversários" / "quais aniversários tem esse mês?" / "…essa semana?" / "quando é o aniversário da Ana?" (`aniversarios_consultar`) | Lê os próximos (3, ou os do período) e mostra o cartão ANIVERSÁRIOS. |
| "Sugere uma mensagem de parabéns pra minha mãe" / "escreve os parabéns da Ana" (`aniversario_mensagem`) | A IA escreve 2 a 3 frases no tom certo (família, amizade ou trabalho, pelo jeito de chamar a pessoa) e copia para a área de transferência. Não envia nada. |

Avisos (serviço `avisos_aniversarios`): uma semana antes e no dia, uma vez cada, das 9h às 21h. Entre 1 e 3 dias antes,
a memória proativa já oferece o lembrete. "Anota que o aniversário da minha mãe é…" continua com o perfil.

### Entregas (V9.6.3, skill `entregas`)

| Exemplo | O que faz |
| --- | --- |
| "Rastreia o código AB123456785BR, é o fone" / "anota a encomenda AB 123 456 785 BR do fone" (`entrega_anotar`) | Anota o código dos Correios com um nome. Confere o dígito verificador: código mal ouvido é recusado. |
| "Minhas encomendas" / "o que está a caminho?" (`entregas_listar`) | Lê as que estão a caminho, há quantos dias, e mostra o cartão ENCOMENDAS. |
| "Onde está o fone?" / "rastreia minha encomenda" (`entrega_rastrear`) | Abre a página oficial de rastreio dos Correios no aparelho que pediu e copia o código. |
| "Chegou o fone" / "recebi o fone" (`entrega_chegou`) | Encerra (some da lista; o registro fica 30 dias). |
| "Esquece a encomenda do fone" (`entrega_esquecer`, crítica) | Pergunta antes. |

Sem cadastro, o JARVIS não consulta o status sozinho: o site dos Correios pede captcha e o serviço do app só atende o
app, e ele não burla isso. Lembra (serviço `lembretes_entregas`) das encomendas a caminho há 15 e 30 dias, das 9h às 21h.

### Despensa e validade (V9.6.3, skill `despensa`)

| Exemplo | O que faz |
| --- | --- |
| "Guardei leite, vence dia 20" / "comprei 2 iogurtes que vencem 22/12" / "o queijo vence amanhã" (`despensa_guardar`) | Anota com a validade (dia N, dd/mm, "3 de janeiro", amanhã, "daqui a 5 dias", "semana que vem"). |
| "O que vence essa semana?" / "…hoje" / "…esse mês" / "o que tem na despensa?" (`despensa_consultar`) | Lê o que vence no período (padrão: 7 dias) ou tudo; cartão DESPENSA. |
| "Usei o queijo" / "joguei fora o leite" / "acabou o leite" (`despensa_tirar`) | Tira da despensa; "acabou" também põe na lista de compras. Só vale para item anotado. |
| "O que dá pra cozinhar com o que tem?" (`despensa_cozinhar`) | A IA sugere 2 pratos simples, usando primeiro o que vence antes. |

Avisos (serviço `avisos_despensa`): 2 dias antes e no dia, numa frase só, das 9h às 21h, uma vez cada. "A conta de luz
vence dia 10" continua com as contas.

### Cozinha (V9.6.3, skill `cozinha`)

Timers com nome ("timer de 10 minutos pro arroz", "quanto falta pro arroz?") e conversão de volume ("2 xícaras em ml")
já existiam. Novos:

| Exemplo | O que faz |
| --- | --- |
| "2 xícaras de farinha em gramas" / "quantas gramas tem 1 xícara de açúcar" / "100 gramas de manteiga em colheres de sopa" (`cozinha_converter`) | Converte xícara, colher de sopa, colher de chá e copo em gramas (e o contrário) para farinha, açúcar, manteiga, arroz, aveia, chocolate em pó, fubá, polvilho, óleo, mel e outros. Medida caseira, aproximada. |
| "Me ensina a receita de bolo de cenoura" / "modo receita de strogonoff" / "vamos cozinhar arroz" (`receita_comecar`) | A IA monta a receita (ingredientes e até 10 passos) e o JARVIS lê o primeiro passo; cartão RECEITA com o passo atual marcado. |
| "Próximo passo" / "próximo" / "pronto" / "repete" / "passo anterior" / "quais os ingredientes?" / "termina a receita" (`receita_navegar`) | Só com receita em andamento (sem ela, "próximo" segue para a música). Passo com tempo sugere o timer. |

### Remédios e pausas (V9.6.3, skill `remedios`)

| Exemplo | O que faz |
| --- | --- |
| "Tomo losartana todo dia às 8h" / "me lembra de tomar vitamina D todo dia às 9 e às 21" (`remedio_cadastrar`) | Anota o remédio com os horários (precisa de "todo dia"; sem isso, vira lembrete comum). |
| "Já tomei" / "já tomei a losartana" (`remedio_tomei`) | Marca a dose ainda não tomada mais perto de agora (até 4 h antes ou depois). "Tomei água" continua com a hidratação. |
| "Já tomei a losartana hoje?" / "quais remédios eu tomo?" (`remedio_consultar`) | Diz o que falta marcar até agora, ou a lista; cartão REMÉDIOS DE HOJE. |
| "Para de lembrar da losartana" (`remedio_parar`, crítica) | Pergunta antes. |
| "Liga as pausas de tela" / "desliga as pausas" (`pausas_tela`) | Depois de 50 min seguidos no PC (sem parar mais que 5 min), sugere 5 minutos de pausa; uma vez por bloco. Começa desligado. |

Lembretes (serviço `lembretes_remedios`, a cada minuto): na hora da dose (vale até 20 min depois, se o PC estava
dormindo) e mais um 30 min depois, se não marcou. Dado de saúde: só neste PC (`data/remedios.json`); com a central
bloqueada, o aviso diz só que há um aviso. Sem diagnóstico.

### Assinaturas (V9.6.3, skill `assinaturas`)

Só organização: o JARVIS não cancela nada.

| Exemplo | O que faz |
| --- | --- |
| "Assino Netflix, 55 reais, renova dia 12" / "minha assinatura do Spotify é 21,90 todo dia 5" / "assino Prime, 119 reais por ano, renova 10 de março" (`assinatura_cadastrar`) | Anota valor e dia da renovação (mensal ou anual). |
| "A Netflix aumentou para 59,90" (`assinatura_aumento`) | Troca o valor, guarda o anterior e diz quanto subiu. |
| "Quais assinaturas eu tenho?" / "quanto eu gasto com assinaturas?" (`assinaturas_consultar`) | Total por mês (anuais divididas por 12) e a próxima renovação; cartão ASSINATURAS. |
| "Cancelei a Netflix" (`assinatura_cancelei`, crítica) | Pergunta antes e tira da lista; diz quanto economiza por mês. |

Aviso (serviço `avisos_assinaturas`): 3 dias antes de renovar, das 9h às 21h, uma vez por renovação.

### Sono (V9.6.3, skill `sono`)

Sem diagnóstico e sem julgamento. O "boa noite guiado" é o protocolo que já existia: "vou dormir".

| Exemplo | O que faz |
| --- | --- |
| "Que horas devo dormir?" / "qual o horário ideal pra dormir hoje?" (`sono_horario`) | Hora de acordar = despertador de amanhã; sem ele, o primeiro compromisso menos 1h30 (se for antes da hora de costume); sem nada, a hora de costume. Desconta as horas de sono e 15 min para pegar no sono. Cartão SONO. |
| "Quero dormir 7 horas por noite" / "eu costumo acordar às 7h" / "liga o lembrete de dormir" (`sono_config`) | Ajusta as horas (padrão 8), a hora de costume (padrão 7h) e o lembrete (começa desligado). |
| "Dormi bem" / "dormi mal, energia 2" / "minha energia hoje é 4" (`sono_registro`) | Registro do dia, no diário cifrado (V9.6.5). A voz não repete. "Dormi mal porque fez calor" também vale; "acordei várias vezes" ele não sabe classificar, então não anota, mas a frase continua privada. "Minha energia é 2, dormi mal" (ou "energia dois, dormi mal") anota os dois. "Energia 2, dormi mal e ontem foi cansativo" anota a noite e a energia, e ele diz que o resto não entrou. "Energia 2 da casa" não é sua e nunca é anotada. Com "?" no fim ele não anota, só diz como anotar. |
| "A ceia foi ótima" / "ontem foi cansativo, né?" (`saude_dia_contado`) | V9.6.5: contado sem a pergunta aberta, fica só entre os dois: não vai para conversa nem IA. Para guardar: "abre o check-in". |
| "Como foi meu sono essa semana?" / "como eu estou dormindo?" (`sono_semana`) | Abre a semana na tela do diário: noites boas e energia média. |

Lembrete (serviço `lembrete_dormir`): ligado, avisa 30 min antes do horário-alvo, só com o PC em uso e uma vez por noite.

### Modo Foco — guardião da atenção (V9.6.3, skill `foco`)

O pomodoro de antes continua ("liga o modo foco 25 minutos", widget ⏱ MODO FOCO na central). Novo:

| Exemplo | O que faz |
| --- | --- |
| "Foco em relatório por 50 minutos" / "modo foco no TCC" / "vou focar na edição do vídeo por 40 minutos" (`foco_iniciar`) | Começa o foco com a tarefa (padrão 25 min). Na central, a meta 🎯 do widget vira a tarefa. |
| "Libera o YouTube no foco" / "volta a vigiar o YouTube no foco" (`foco_liberar`) | O que é trabalho para o senhor não conta como distração. O que está na própria tarefa ("foco em editar o vídeo do YouTube") também não. |

Durante a concentração:
- **Avisos:** os não urgentes (contas, aniversários, entregas, despensa...) esperam o fim. Remédio, vigia da câmera e PC sobrecarregado passam na hora.
- **Distrações:** YouTube, Instagram, TikTok, Twitter, Facebook, Netflix, Twitch, Reddit e jogos contam. Se uma delas ficar mais de 1 min na frente, ele dá um toque gentil, um por vez: "Senhor, o foco agora é relatório. Faltam 18 minutos. Isso pode esperar."
- **No fim:** um resumo com o tempo, as distrações e os avisos guardados, que voltam para a tela. Parar antes ("para o modo foco") também devolve os avisos.

### Modo Criador/Estúdio (V9.6.3, skill `estudio`)

Para o canal. O JARVIS não publica nada.

| Exemplo | O que faz |
| --- | --- |
| "Modo estúdio" / "vou gravar um vídeo" (`estudio_entrar`) | Pausa o Spotify, começa o Modo Foco "gravação" (90 min, avisos não urgentes guardados), abre o OBS se estiver instalado e, 8 s depois de falar, liga o modo silencioso. A fala diz só o que aconteceu: avisa se a música não pausou e se o OBS não foi encontrado ou não abriu. Repetir com o estúdio ligado não muda nada. |
| "Terminei de gravar" / "sai do modo estúdio" (`estudio_sair`) | Volta o silêncio como estava, encerra o foco e lê os avisos guardados. |
| "Ideia de vídeo: tier list dos jogos de 2026" / "anota uma ideia de vídeo sobre o setup novo" (`estudio_ideia`) | Banco de ideias de vídeo, separado do 💡 bloco de ideias ("anota uma ideia: ..." continua lá). Até 60 vídeos em andamento (os publicados não contam). |
| "Quais são minhas ideias de vídeo?" / "qual o próximo vídeo?" (`estudio_ideias`) | Lista o que está em andamento e o mais adiantado; cartão ESTÚDIO · IDEIAS DE VÍDEO. |
| "Gravei o vídeo da tier list" / "o vídeo do setup está editado" / "publiquei o vídeo da tier list" (`estudio_etapa`) | Etapas: ideia → roteiro → gravado → editado → publicado. O nome precisa bater com a maioria das palavras do título; com dois vídeos parecidos, ele pergunta qual. Voltar de etapa (ex.: publicado → gravado) pede "sim". |
| "Títulos para o vídeo da tier list" (`estudio_titulos`) | A IA sugere 5 títulos, a descrição e as tags; copia tudo (ação: troca a área de transferência). O canal é só entretenimento de games: nada sobre vida profissional, carreira, tecnologia, desenvolvimento ou suporte técnico. |
| "Checklist de publicação" (`estudio_checklist`) | Miniatura, título, descrição, capítulos, tags, legenda, tela final e comentário fixado. |

### Memória e Fontes de dados (V9.6.3, `modules/fontes.py`, `utils/dataSources.js`)

- **Memória** (☰ › Memória, Ctrl+K ou "abre a memória"): a mesma lista de Configurações › O que sei de você, em tela cheia. Cada memória mostra de
  onde veio, até quando vale e se é privada. Filtros: todas, vencidas, a confirmar e privadas.
- **Privada fica coberta** até "MOSTRAR AS PRIVADAS"; a busca não a denuncia, e ela não aparece no widget de memória.
- **Apagar** uma ou várias abre a prévia do conjunto exato e só vale com "SIM, APAGAR". Se a lista mudou nesse meio-tempo, nada é apagado.
- **Fontes de dados** (☰ › Fontes de dados ou "abrir fontes"): internet, IA, voz, agenda, e-mail, Spotify, nuvem, backup, clima, notícias e cotações.
  Cada cartão diz se responde, quando foi a última conferência, o que eu uso dela e o que o senhor perde se cair. "CONFERIR AGORA" testa uma por uma.
- **Conectar** mostra antes o que vou ler, o que não faço e como desfazer. Senha e chave nunca são pedidas nesta tela.
- **Privacidade:** as duas páginas ficam fechadas para visita e com a central travada. Cada perfil vê só a própria memória; e-mail, nuvem e backup só
  aparecem para o dono do PC.

### Enquanto o senhor esteve fora e briefing curto (V9.6.3, `modules/ausencia.py`, skills `enquanto_desligado` e `briefing_ajuste`)

| Exemplo | O que faz |
| --- | --- |
| "O que você fez enquanto a máquina estava desligada?" | A verdade: nada. Diz por quanto tempo o PC ficou desligado ou suspenso e, se foi o caso, quanto demorei para voltar depois que ele ligou. Conta o que venceu nesse tempo (lembrete, conta, e-mail importante) e, à parte, o que "conferi agora" (conta de hoje ou amanhã, avisos guardados, backup atrasado ou que falhou). Só com a central liberada, no perfil do dono. |
| "Você sonha quando eu desligo?" | Um não curto, com uma pitada de humor, e o que ficou pendente. |
| (na volta ou ao religar) | Um resumo só, uma vez, com o que ainda não foi contado. Sem novidade, silêncio. Em jogo, Modo Gamer, gravação, partida, foco, silêncio, à noite ou com visita, espera acabar; só conta como dito quando chega à tela ou à voz. Depois de 6 horas de espera, digo só quantas novidades ficaram guardadas. "O que eu perdi?" conta tudo de novo. |
| "Bom dia" | Curto, por importância: agenda, pendência, e-mail que pede ação, conta (vencida ou até 3 dias), clima e até 2 notícias. Sem repetir no fim o que já foi dito. Se o e-mail não responder, eu aviso. |
| "Quero o briefing completo" / "quero o briefing curto" | Muda o tamanho do "bom dia". O completo traz também próximos dias, ideias, jogo, saúde e Leitura. |
| "Briefing sem notícias" / "briefing com notícias" | Vale para o curto e para o completo. As chaves ficam em Configurações › Geral › BRIEFING DO DIA. |
| "Não sugere isso de novo" | A última sugestão não volta mais, mesmo que a pergunta já tenha saído da tela (até 30 min). Se não for de rotina, aniversário, pendência ou aviso, não mexo em mais nada; sem sugestão recente, pergunto qual. Toda sugestão de rotina diz o motivo. "Toda sexta" só depois de três sextas em quatro semanas, e só é oferecida na sexta. |

O arquivo `data/ausencia.json` guarda só horários e uma impressão do que já foi contado, nunca o texto. A impressão depende de uma chave
cifrada que só abre neste PC, no seu usuário do Windows.

### Tela Hoje e menu por intenção (V9.6.3, `modules/hoje.py` e `frontend/src/utils/menu.js`)

- **A central abre na tela Hoje** (no PC): o reator, o estado escrito (Em espera, Ouvindo, Pensando, Falando ou Sem conexão) e de 3 a 5 cartões,
  nesta ordem: o que já venceu, o foco ou timer em andamento, o próximo compromisso, a pendência mais urgente, os lembretes de hoje e o clima.
- **Clique num cartão** para ver o detalhe; "Ver tudo" faz a pergunta por você. Os atalhos embaixo mudam com o modo (estúdio, partida, foco, silêncio).
- **▦ PAINEL**, no topo, abre o painel completo de antes; **◷ HOJE** volta. A conversa abre na aba da direita ou em "Escrever".
- **Barra do topo em três zonas:** à esquerda, o menu e PAINEL/HOJE; no meio, o estado e a hora; à direita, CONTROLES, BLOQUEAR e o perfil. ÁUDIO, VOZ,
  SPOTIFY, FUNDO e ATUALIZAR foram para o **⚡ CONTROLES** (e estão na busca do menu). O ⟳ ATUALIZAR só aparece no topo quando há versão nova.
- **Janelas:** todas têm o mesmo cabeçalho (nome, o que mostra, ações e ✕) e fecham com Esc, Configurações, Widgets e Monitores inclusive.
- **⚡ CONTROLES é o painel rápido:** oito botões do dia a dia, o som (com a barra de volume do PC) e, em "Mais", o resto recolhido por assunto.
  "Buscar qualquer função" abre o menu.
- **Perfil (o avatar):** um menu curto com Memória, Fontes de dados, Segurança, Modo Família, Microfone, Monitores, Conectar celular, Configurações,
  Atualizar, Diagnóstico, Notas da versão, Bloquear e Desligar. Indicação de filme e de série foram para o menu, em Casa e família.
- **☰ Menu:** sete grupos (Hoje, Pendências, Memória, Casa e família, Jogo e canal, Mundo, Configurações) e uma busca. Tudo o que havia no menu
  antigo, no CONTROLES e no Ctrl+K está nele. O CONTROLES e o Ctrl+K continuam.
- **Privacidade:** quem filtra é o PC. Em visita só sai o clima; no Modo Família, o clima e a lista da casa.
- **Animação:** só as três barras do estado se mexem. "Reduzir animações" e o modo econômico param tudo. No celular a tela não mudou.

### Segurança sem repetir (V9.6.3, `skills/seguranca/` e `modules/espera_rosto.py`)

- **Quem só passa não gera nada.** Com a central travada, o vigia só liga a câmera se alguém mexer no teclado ou no mouse. Com visita ou no Modo
  Família, ele descansa.
- **Tentativa de verdade:** a foto vai para o celular uma vez por hora; as outras da mesma hora se juntam. Nada é falado no PC. Na volta, uma
  frase só ("Enquanto o senhor esteve fora, houve 2 tentativas...") e o relatório abre uma vez por novidade.
- **Rosto em dúvida** (quase sempre o senhor de lado) fica no relatório, mas não conta como tentativa de outra pessoa.
- **Reconhecimento ao abrir a página** espera alguém mexer no PC. Depois de uma falha, a voz espera 20 s, 40 s, 80 s, até 15 min. O
  botão, a tecla de acesso e o PIN valem sempre.
- **Central travada:** só o crítico e o que tem hora marcada falam. O resto fica guardado e aparece quando o senhor entra.
- **Mesmo tipo de aviso:** fala no máximo uma vez por hora (Configurações › Bloqueio › Repetir o mesmo tipo de aviso). Crítico, com hora marcada e
  com a regra "sempre me interrompe" não têm limite.
- "O que quebrou?" mostra quanto a câmera trabalhou na última hora e se ela está pesando.
- **Tela Hoje, revisão (V9.6.3):** "Jarvis" ouvido já aparece como Ouvindo; parado, o estado diz "Modo Gamer, em silêncio" ou "Silencioso". Lembrete
  vencido de outro dia mostra a data. Cartão cuja fonte parou de responder diz desde quando. No Modo Fã e no Modo Torcedor, os atalhos mudam.
- **Menu:** "Controles" (ou "centro de controle") abre o painel de modos e som. Escolher qualquer item fecha a tela que estava aberta.
- **Revisão (V9.6.3):** o limite de um aviso por hora vale também no celular e no "me avisa quando" (o mesmo aviso com outro número conta como o mesmo).
  O bloqueio por outra pessoa sozinha no PC tem a própria hora: uma tentativa comum não o cala.
- **Resumo que esperou:** entrou no meio do jogo, da gravação, do foco ou com visita? Ele sai quando aquilo acaba, e só conta como dito se a voz saiu.
- **Voz sem ninguém na câmera:** nada é falado, e a espera é de 20 s, sem crescer. Acabada a espera, mexer no PC liga a câmera de novo.
- **O vigia olha menos** com o dono à vista, ou com a central travada e a cadeira vazia (até 5 em 5 minutos). Rosto estranho volta ao ritmo normal.
- **Senha errada sem rosto na câmera** fica no relatório, sem contar como tentativa, sem foto e sem aviso no celular.
- O limiar do rosto, o PIN, os perfis e a visita não mudaram.

### Modo Gamer (V9.6.3, skill `modo_gamer` e `modules/modo_gamer.py`)

| Exemplo | O que faz | Skill |
| --- | --- | --- |
| "Modo gamer" / "vou jogar" | Confirma uma vez e fica em silêncio. No segundo monitor, deixa o navegador com os sites escolhidos e o Spotify. | `modo_gamer` |
| "Sai do modo gamer" | Um resumo só do que ficou esperando. Não fecha navegador, guias nem Spotify. | `modo_gamer_sair` |
| "Que horas são em voz alta" | Com o modo ligado, os pedidos rodam sem voz; terminando com "em voz alta", aquela resposta fala. | |

- **Só liga a pedido.** A partida que o PC vê sozinho continua como estava (emergência e timer falam, lembrete vai ao celular).
- **Avisa pelo Windows:** timers, alarmes, lembretes, remédios, compromissos e segurança (dá para mudar em Configurações › Modo Gamer), e o que
  tiver a regra "sempre me interrompe". A notificação traz só o tipo e a hora, nunca o texto. O Windows pode escondê-la com o jogo em tela cheia; aí
  o aviso entra no resumo falado da saída.
- **Alarme:** com o senhor no PC (jogando, com um jogo na frente ou mexendo há menos de 10 minutos), nunca apita: vira notificação ou, com "timers" fora
  da lista de avisos, espera o resumo. Se já estava tocando e o senhor voltou ao PC, ele para. Longe do PC, toca normalmente.
- **"Sim" por voz:** só vale se o senhor ouviu a pergunta ou se a central estava na frente. Senão, a notificação ensina: "Jarvis, sim, em voz alta" fala a
  pergunta, e o próximo "sim" confirma. Pelo botão e pelo teclado não muda nada.
- **Janelas:** o que já está aberto é aproveitado e nada toma o foco. Com o jogo na frente, nada novo abre (abrir tiraria o jogo da tela): diga "modo
  gamer" antes de entrar no jogo, ou de novo na área de trabalho para completar. Com um monitor só, nada abre.
- Esquecido ligado, acaba sozinho depois de 12 horas.

### Companheiro de jogo e canal (V9.6.3, skill `companheiro`, com o estúdio)

O JARVIS vê sozinho quando há um jogo na frente (`modules/partida.py`, a cada 10 s) e guarda só o nome e o tempo, no PC. O título
da janela só é lido quando o programa está numa pasta de jogos. Alt-tab de até 5 minutos é a mesma sessão, e o tempo fora não conta.

| Exemplo | O que faz |
| --- | --- |
| "Marca isso" / "clipe" / "clipe: susto no corredor" (`estudio_marcar_clipe`) | Guarda o tempo, o jogo e a nota falada. Vale na partida e no modo estúdio, na mesma lista. Nota com senha ou documento não é guardada. |
| "Comecei a gravar" (`estudio_gravando`) | O tempo passa a contar do vídeo. Sem isso, conta do começo da partida, e ele avisa. |
| "Anota ideia: desafio sem escudo" (`estudio_ideia`) | Jogando ou gravando, vai para o banco de ideias de vídeo. Fora disso, continua indo para o 💡 bloco de ideias. |
| "Como foi a sessão?" (`companheiro_resumo`) | Tempo jogado, marcadores, ideias e os trechos que podem virar corte vertical (25 s antes a 5 s depois da marca). Ele não edita nada. |
| "Quais marcadores de hoje?" (`companheiro_marcadores`) | Todos os de hoje. Ficam guardados por 30 dias. |
| "Tô jogando Elden Ring" / "parei de jogar" (`companheiro_jogando`, `companheiro_parei`) | Para o videogame ou um jogo que ele não viu. Dura no máximo 4 h. |
| "Sugere título e descrição para a sessão" (`companheiro_titulos`) | A IA recebe só o jogo e as notas. O que falar de trabalho ou tecnologia é descartado antes e depois. |
| "Publica o vídeo" (`companheiro_publicar`) | Ele diz que não publica nem agenda: isso é com o senhor. |

Marcador e ideia têm "desfaz". Ao parar de jogar, o resumo aparece na tela, sem voz, se houver marcador ou ideia.

### Roteador de IA (V9.6.3, skill `roteador_ia` e `modules/rota_ia.py`)

| Você diz | O JARVIS faz |
|---|---|
| "usa o modo caprichado nisso" | Refaz o último pedido (até 10 min) com o Claude. Sozinho, sem pedido antes, vale para o próximo |
| "capricha: ..." / "... no modo caprichado" | Manda esse pedido para o Claude |
| "responde rápido: ..." | Usa a rota rápida. Pedido com dado pessoal continua no Claude |
| "qual IA você usou?" / "por que demorou?" | A rota e o motivo da última resposta |
| "quanto gastei de IA esse mês?" | A estimativa do mês, em reais |
| "muda o teto de IA para 30 reais" | Troca o teto do mês (o padrão é R$ 20) |

- **Rápida:** a IA escolhida em Configurações, Cérebro. É o padrão, inclusive para planejamento e texto longo.
- **Privada:** pedido com saúde, dinheiro, família ou memória privada vai só para o Claude, mesmo no teto. Se ele não responder, o
  JARVIS avisa e não troca de IA. Nos outros pedidos, o que é pessoal sai da conversa e do perfil que acompanham a pergunta.
- **Teto:** aviso em 80% e em 100%. No teto, o modo caprichado vai pela rota rápida, e ele diz isso.
- **Chave do Claude:** em Configurações, Cérebro, item 3. A chave é testada antes de ser guardada; se for recusada depois, o JARVIS diz.
- A classificação é pelo texto: uma imagem ou a tela com dado pessoal segue a IA escolhida se a frase não disser do que se trata.

### Check-in e diário de saúde (V9.6.3, Atualização Baymax, skill `diario_saude`)

Só entra o que o senhor responde ou relata. Fica em `data/humor.json`, cifrado para este usuário do Windows (`modules/diario_saude.py`), fora da
conversa, da busca, dos logs, do desfazer, da nuvem e de toda IA. A voz faz as perguntas e não repete as respostas; os dados aparecem na tela.

| Exemplo | O que faz |
| --- | --- |
| (depois do "bom dia"; sem ele, às 10h) | V9.6.5: "Como foi a noite de sono, senhor?" e "E ontem, como foi?", com frases que variam e lembrando Natal, aniversário ou data marcada. Uma vez por dia, só com o senhor livre no PC. Só conta como perguntado quando a voz termina: se ela falhar, tenta de novo 11 minutos depois. Passadas 4 h, fica para amanhã. |
| "Dormi bem" / "foi corrido" / "pular" | Responde. No fim, a tela mostra o que ele entendeu e ele pergunta se guarda. Só o "sim" guarda, com a data e de onde veio. "Ontem foi cansativo" ou "dormi mal" corrige antes do "sim"; "não" pergunta o que corrigir; "deixa pra lá" descarta. Frase que ele não entende é perguntada de novo. Sem resposta em 10 minutos, nada fica. |
| "Abre o check-in" e "estou bem" / "cansado" / "com dor" (`saude_responder_checkin`) | "Como você está se sentindo hoje?", a qualquer hora. Vale por 10 minutos. Depois vem "Como foi seu dia?", que dá para pular. |
| "Hoje não" | Encerra o dia. Três recusas seguidas: a cada três dias. Cinco: pergunta uma vez se quer pausar. |
| "Abre o check-in" (`saude_checkin`) | Abre a qualquer hora. |
| "Check-in todo dia às 9h" / "me pergunta como foi a noite às 9h" / "check-in depois do bom dia" / "pausa o check-in" (`saude_checkin_horario`) | Muda o horário ou para de perguntar. |
| "Estou com dor de cabeça" / "meu joelho direito está doendo, nível 4" (`saude_relatar_dor`) | Pergunta o que faltou (nível, lugar, desde quando, o que tomou) e mostra o ponto no corpo. |
| "Seis" / "mais para baixo" / "dos dois lados" / "é o esquerdo" (`saude_resposta_dor`) | Completa ou corrige. "Mais pra cá" pede o toque na tela. "Cancela" não guarda nada. |
| "Sim", depois de "É isso, senhor?" | Só aí guarda. |
| "Jarvis, sintoma" / "estou com febre" / "estou enjoado" / "sintoma tontura" (`saude_relatar_dor`) | Modo Sintoma: dor, cansaço, enjoo, tontura, febre ou outro. Pergunta só o que falta: nível (menos na febre), onde (só na dor), desde quando e uma de contexto. "Pular" vale para qualquer uma, até o lado: aí fica sem lugar, nunca nos dois. |
| (depois de anotar) "sim" (`saude_rever`) | Pergunta de novo em 4 horas, uma vez, só com o senhor livre e sem dizer o assunto. Um lembrete por vez: se já houver um, ele diz que vai trocar. Na tela dá para escolher 2, 4 ou 8 horas, ou anotar para a consulta. |
| (no check-in) "mal" | Oferece o Modo Sintoma; "não" segue para "como foi seu dia?". "Com dor" abre direto. |
| "Resumo de saúde da semana" / "como foi meu humor essa semana?" (`saude_semana`) | Mostra na tela: check-ins, dor e sono, em frases simples. |
| "Abre meu diário de saúde" (`saude_registros`) | Ver, corrigir e apagar, com prévia. Também na página Memória. |
| "Marca 10 de maio como data especial: formatura" / "quais são minhas datas especiais?" / "desmarca a data especial formatura" (`datas_marcadas`) | Datas que voltam todo ano, na pergunta de ontem e no calendário. Tirar pede confirmação. Só neste PC e sem visita; a voz não diz o nome. |

- **Emergência:** dor no peito, falta de ar, desmaio, fraqueza súbita e parecidos recebem na hora "Ligue 192, o SAMU", mesmo com a central
  bloqueada, com visita ou no Modo Gamer. Nada é perguntado nem guardado.
- **Dor que volta:** três dias em duas semanas, ou nível subindo em três relatos, e ele sugere um profissional e oferece anotar para a consulta. "Não" encerra
  aquele assunto (dá para reativar em Registros). Sem resposta, a sugestão vence em 24 h; antes de anotar, a conta é refeita e, se mudou, nada é anotado.
- **Nunca** diz causa, diagnóstico, remédio ou dose. Com visita ou no Modo Família, o diário não abre nem anota.
- **Prazo:** dor sai sozinha depois de 1 ano; check-in, depois de 120 dias. O diário avisa 15 dias antes, com GUARDAR SEM PRAZO e PODEM SAIR. O que ainda não foi avisado
  não sai. Sem decisão, o aviso some no dia seguinte e volta uma vez, 3 dias antes da saída. Dá para decidir um por um e desfazer enquanto o registro existe. Se a anotação
  para a consulta for sair com as dores dela, o aviso e a prévia de apagar dizem. PODE SAIR só vale perto do prazo (45 dias); num registro
  guardado, é preciso VOLTAR AO PRAZO antes.
- **Apagar:** se um registro mudou depois da prévia, nada é apagado e ele pede para escolher de novo.
- **Fora de casa:** a nuvem reconhece os mesmos sinais de emergência do PC, sem IA e sem guardar a frase.
- PC formatado ou trocado: o diário não abre mais.

### Treinador de inglês de 2 minutos (V9.6.3, skill `treinador_ingles`)

Uma frase útil (jogo, filme, compras, rotina ou uma que o senhor perguntou), uma resposta, uma correção e acaba. Dados em
`data/ingles.json`, só neste PC (`modules/ingles.py`). Fora do desafio, ele nunca corrige.

| Exemplo | O que faz |
| --- | --- |
| "Desafio de inglês" (`ingles_desafio`) | Diz a frase e espera a resposta por 3 minutos, falada ou digitada. |
| (a resposta, em inglês) (`ingles_a_resposta`) | Certo: encerra. Errado: um ponto só e a frase certa. Pedido em português no meio segue normal. |
| "Hoje não" (`ingles_hoje_nao`) | Adia: não oferece mais naquele dia. |
| "Como falo isso em inglês: estou sem bateria" (`ingles_como_falo`) | Traduz e guarda para um desafio. Frase com dado pessoal não é guardada; senha não é enviada. |
| "Desafio de inglês todo dia às 19h" / "desliga o desafio de inglês" (`ingles_horario`) | Oferece nesse horário (até 4 h depois), só com o senhor livre. Sem horário escolhido, não oferece. |
| "Como está meu inglês?" (`ingles_progresso`) | Frases praticadas e dominadas. |

Revisão: errou, volta em 2 dias com outra frase da mesma construção; acertou, em 5 e em 14 dias; três acertos seguidos aposentam.
O microfone da central (Chrome/Edge) ouve em inglês só essa resposta e volta ao português. No app do Windows sem a chave da
Groq e no app do celular, a resposta em inglês é digitada.

### Histórico de ações e desfazer (V9.6.3, camada de confiança, skill `historico`)

Toda ação pedida (skill ou função antiga) fica em `data/acoes.json` com o que foi feito, quando, por quê (pedido
seu, confirmado com "sim", rotina aprovada, regra), o nível (consulta, ação, externa, sem volta), o resultado
(deu certo, falhou, em parte) e se dá para desfazer. Sem senha, token, PIN nem frase com dado sensível.

| Exemplo | O que faz |
| --- | --- |
| "O que você fez por mim hoje?" (`historico_hoje`) | Resumo das ações de hoje (sem as consultas), quantas falharam e se dá para desfazer. |
| "Desfaz a última coisa" / "desfaz isso" (`historico_desfazer`) | Devolve os dados como estavam antes da última ação (lembrete, item de lista, nota, conta). Recusa se eles mudaram depois. Mensagem enviada e programa fechado não têm volta. |
| "Por que você abriu esse programa?" / "por que você fez isso?" (`historico_porque`) | Quando, por quê e com que resultado. Se não achar no histórico, diz que não sabe. |
| "Mostra só o que deu erro essa semana" / "o que deu erro hoje?" (`historico_erros`) | As ações que falharam. |

Na central: aba 🕘 HISTÓRICO da Central de Agentes (busca, "só erros", consultas, retenção de 7 a 365 dias e o botão
DESFAZER na última ação desfazível). Rotas `GET /api/acoes`, `POST /api/acoes/{id}/desfazer`, `/api/acoes/config`.
Ação externa (`nivel="externa"`: WhatsApp, Google Agenda) e sem volta (`nivel="irreversivel"`: fechar programa) só
existem como CRITICAL, isto é, nunca rodam sem o "sim"; a sem volta avisa "Isso não tem volta." antes.

### Segundo cérebro (V9.6.3, skill `segundo_cerebro`)

As anotações (`modules/anotacoes.py`, o mesmo `data/anotacoes.json` de sempre) por assunto, ligadas entre si e na busca.

| Exemplo | O que faz |
| --- | --- |
| "Anota no assunto viagem: comprar adaptador" / "anota sobre a reforma que o piso custa 80 o metro" (`cerebro_anotar`) | Guarda no assunto e diz a que outra nota ela se liga. |
| "O que eu sei sobre a viagem?" / "junta tudo sobre a reforma" (`cerebro_sobre`) | Junta notas, memórias, ideias, tarefas, lembretes e pesquisas. Memória vencida é avisada como vencida. |
| "Resume o que eu sei sobre a reforma" (`cerebro_resumir`) | A IA resume só o que está guardado; memória privada fica de fora. |
| "Mostra as notas da viagem" (`cerebro_notas`) / "quais são meus assuntos?" / "minhas anotações" (`cerebro_listar`) | Lista. |
| "Coloca essa nota no assunto casa" (`cerebro_mover`) / "liga essa nota com a do orçamento" (`cerebro_ligar`) | Organiza. "Essa nota" vale por 10 minutos. |
| "Apaga a nota sobre o adaptador" (`cerebro_apagar`) / "apaga todas as anotações" (`cerebro_apagar_todas`) | Uma só apaga direto (dá para desfazer); várias ou todas, só com o "sim", e apaga exatamente as que existiam na pergunta. |

As ligações automáticas pedem duas palavras importantes em comum. Senha e dado de banco são recusados (vão para o cofre).
Nota antiga que já tinha dado de acesso fica no bloco, mas fora da busca, do "o que eu sei sobre", das ligações e da IA; ele
avisa que deixou de fora.
Na central: aba 🧩 CÉREBRO da Central de Agentes. Rotas `/api/notas` (GET, POST), `/api/notas/{id}` (PATCH, DELETE) e
`/api/notas/{id}/ligar`.

### Central de atenção (V9.6.3, camada de confiança, skill `central_de_atencao`)

Todo aviso automático passa por uma fila só (`core/watchers.deliver_alert` + `modules/atencao.py`), que decide pela urgência
da categoria, pelo que o senhor está fazendo e pelas suas regras:

| Contexto | Aviso comum | Aviso crítico (remédio, segurança, PC sobrecarregado) | Timer e lembrete |
| --- | --- | --- | --- |
| Livre | fala (os seguidos saem numa fala só; baixa urgência só na tela) | fala | fala |
| Modo Foco / silêncio pedido | resumo no fim | fala | fala |
| Modo Estúdio | resumo no checklist do fim (compromisso também no celular) | tela e celular, sem voz | tela e celular, sem voz |
| Partida (jogo na frente ou "tô jogando ...") | resumo quando parar | fala | o timer toca; lembrete e compromisso vão na hora para o celular |
| Vídeo em tela cheia | tela, sem voz | tela, sem voz | fala (compromisso também) |
| Noite (22h às 7h) | tela, sem voz | tela, sem voz (fala se o senhor permitir) | fala |
| Fora de casa | celular e resumo | tela e celular | tela e celular |

| Exemplo | O que faz |
| --- | --- |
| "O que você segurou para mim?" (`atencao_segurados`) | Conta e mostra tudo o que ficou guardado, inclusive o que está "só no resumo". Se a fila encheu, diz quantos saíram. |
| "Por que você me avisou isso agora?" (`atencao_porque`) | O motivo registrado do último aviso. |
| "Isso é urgente, sempre me interrompe" / "esse tipo de aviso só no resumo" / "avisos de contas só no resumo" / "não me avisa mais de avisos de despensa" / "volta os avisos de contas ao normal" (`atencao_regra`) | Regra sua, que vence qualquer sugestão. "Sempre" fala até no foco e na gravação; à noite (sem a permissão de emergência), no modo silencioso e fora de casa, mostra sem voz, e a confirmação diz isso. O crítico não pode ser ignorado nem ficar só no resumo. O "só no resumo" sai às 19h ou quando o senhor perguntar, e não toca o celular. |
| "Quais são as regras dos avisos?" (`atencao_regras`) | Lista as regras. |
| "Silêncio por 1 hora, só emergência" / "acabou o silêncio" (`atencao_silencio`) | Segura tudo que não é crítico, menos os tipos com a regra "sempre me interrompe". |
| "Pode me acordar em emergência" / "não me acorda nem em emergência" (`atencao_emergencia_noite`) | Permissão para o crítico falar à noite (começa desligada). |
| "Saí de casa" / "cheguei" (`atencao_fora`) | Avisos no celular e no resumo da volta. "Tô saindo" também marca. |

Se os últimos 5 avisos de um tipo passarem sem resposta, com o senhor no PC, ele pergunta (uma vez por mês) se quer só no
resumo. Sem o "sim", nada muda. Conta a presença na hora do aviso, não a de depois.

Pergunta que espera "sim" (sugestão, reunião, fechar programa) só é feita se a voz sair; no modo silencioso vai só o aviso.
O resumo só sai da fila depois que uma tela recebe (ou a voz, com até 3 avisos e nenhuma tela aberta); se falhar, tenta de novo.

### Memória com fonte e controle (V9.6.3, camada de confiança, skill `memoria_controle`)

Uma memória só: o "lembre que ...", o que o senhor conta de si, as missões e o aprendizado sozinho ficam no perfil vivo
(`data/perfil_vivo.json`), cada um com fonte, data, última confirmação, tipo, validade e privacidade. "Isso" é a memória
que acabou de ser dita ou usada na resposta; se não der para saber qual, ele pergunta.

| Exemplo | O que faz |
| --- | --- |
| "Por que você sabe disso?" / "de onde você tirou isso?" (`memoria_fonte`) | Quando e como soube, com a frase dita. Sem registro, diz que não sabe e oferece confirmar ou apagar. |
| "Isso mudou: agora é às 19h" (`memoria_corrigir`) | Troca no mesmo fato; a versão antiga sai. O prazo continua o mesmo, e ele diz qual; se já tinha passado, avisa que ficou sem prazo. |
| "Esquece esse assunto" / "esquece isso" (`memoria_esquecer_isso`) | Apaga também da busca, das conversas guardadas e das frases do histórico. Mais de 3 de uma vez: mostra uma amostra, espera o "sim" e apaga só as que estavam na pergunta. |
| "O que você lembra sobre a Ana?" (`memoria_sobre`) | O que sabe do assunto; a vencida vira pergunta. |
| "Isso vale só até sexta" / "reconfirma isso a cada 30 dias" / "isso vale para sempre" (`memoria_validade`) | Validade. Vencida, não é afirmada: ele pergunta antes. O "a cada 30 dias" conta de quando foi pedido ou da última confirmação. |
| "Isso ainda vale" (`memoria_confirmar`) | Confirma a memória. |
| "Isso é particular" / "isso não é mais privado" (`memoria_privada`) | Privada: só vai para a IA quando a pergunta é mesmo sobre ela (uma palavra em comum não basta), não aparece na busca e não vai para a nuvem. Saúde, religião, política e finanças já nascem privadas. |
| "Apaga todas as minhas memórias" (`memoria_apagar_tudo`) | Pede o "sim", sem volta e sem cópia para desfazer. |

Bloqueado ou no modo visitante (use-o como modo família), nenhuma memória é mostrada nem falada. Na tela: Configurações ›
O que eu sei de você (tipo, validade, 🔒, exportar e apagar tudo).

### Guardião do PC e dos dados (V9.6.3, skill `guardiao_dados`)

| Exemplo | O que faz |
| --- | --- |
| "Faz um backup agora" / "faz backup no pendrive" (`backup_agora`) | Grava os dados do JARVIS (listas, memórias, configurações) num .zip em `C:\JARVIS-backups`, fora do OneDrive e da pasta do JARVIS, ou no pendrive. Guarda os 7 mais recentes. Ficam de fora tokens, chaves, PIN, o cofre, certificados, fotos de rosto e de intrusos, modelos de voz e caches. |
| "Quando foi o último backup?" / "meus backups" (`backup_status`) | Quando e onde; cartão BACKUP DOS DADOS. |
| "Abre a pasta de backups" (`backup_pasta`) | Abre no Explorador (pedido remoto só diz onde fica). |
| "O que está ocupando o disco?" / "arquivos grandes esquecidos" (`disco_ocupando`) | Espaço livre e os arquivos de 500 MB ou mais sem uso há 30 dias em Downloads, Vídeos, Documentos e Área de Trabalho. Só mostra; nada é apagado. |

Serviço `guardiao_dados` (a cada 30 min): backup automático uma vez por dia; avisa, das 9h às 21h, se o automático
falhar e, uma vez por dia, se o disco do sistema tiver menos de 10% ou 15 GB livres. O `Backup-Dados.bat` antigo
continua funcionando.

### No celular (V6.0)

| Onde | O que faz |
| --- | --- |
| Toque longo no ícone do JARVIS | Atalhos: Falar com o JARVIS, Bom dia, Lista de compras. |
| Cortina do Android (lápis › arraste o "JARVIS") | Botão que abre o JARVIS já ouvindo, mesmo com o app fechado. |
| Compartilhar › JARVIS (em qualquer app) | Resumir, Anotar, Lembrar amanhã ou pôr na lista de compras. |
| Bloqueio do app › ENTRAR COM A DIGITAL | Depois de entrar uma vez pelo PIN, o app oferece ativar a digital. |
| Fora de casa | Com o Tailscale no PC e no celular, o app entra pelo 4G (guia em docs/ACESSO-FORA-DE-CASA.md). |

### Timers e foco

| Exemplo | O que faz |
| --- | --- |
| "Cria um timer de 10 minutos" / "Me avise em 30 segundos" | Timer simples. |
| "Quais timers estão ativos?" / "Cancele os timers" | Lista ou cancela. |
| (sozinho, V9.6.2) | **Timer sempre à vista:** enquanto houver timer, uma pílula "⏱ 4:59 pizza" fica no pé da central e do Modo Desk, no bloqueio (só mostra) e no lugar do relógio da ilha. Pisca nos últimos 10 s; pausado fica âmbar com ⏸. Passando o mouse: ❚❚/▶, +1 (minuto) e ✕. Mostra até 2; o resto vira "+N". |
| "Pausa o timer" / "pausa o timer da pizza" / "continua o timer" (V9.6.2) | Pausa e retoma (o aviso do fim só sai depois de continuar). Com vários, ele pergunta qual. Skills `pausar_timer` e `continuar_timer`. |
| "Liga a contagem falada do timer" / "desliga a contagem falada" (V9.6.2) | Diz "Dez segundos, senhor." antes de cada timer (de mais de 20 s) acabar. Desligada por padrão. Skill `contagem_falada_timer`. |
| "Ativa o modo foco" | Pomodoro padrão (25 min de foco + 5 de pausa). |
| "Inicia o modo foco por 45 minutos" | Foco com tempo personalizado. |
| "Status do modo foco" / "Desativa o modo foco" | Tempo restante, ou para o Pomodoro. |

### Abrir e pesquisar

Por padrão, a pesquisa de informações gerais e perguntas de fatos recentes (como *"quem ganhou o jogo ontem?"*) são direcionadas diretamente ao navegador, economizando a cota de IA.

| Exemplo | O que faz |
| --- | --- |
| "Abre o YouTube" / "Abre o Gmail" | Abre o site cadastrado; sites e apelidos são gerenciados em Configurações > Meus Sites. |
| "Abre <nome do site>" / "Abre <apelido>" | Abre o site correspondente em Configurações > Meus Sites. |
| "Meus sites" / "Quais sites você abre?" | Informa quantos sites estão cadastrados e diz os primeiros nomes. |
| "Abre o VS Code" / "Abre a calculadora" | Abre o programa local (atalhos de programas continuam em `data/atalhos.json`). |
| "Pesquise Python tutorial" | Busca no Google via navegador (padrão). |
| "Quem ganhou o jogo ontem?" | Pergunta factual — enviada diretamente para o navegador por padrão. |
| "Procure música lofi no YouTube" | Busca no YouTube pelo navegador. |
| "Quanto é 20% de 500?" | Calculadora por voz. |
| "Pesquisa profunda sobre fusão nuclear" / "Pesquise a fundo o mercado de IA" | Dispara pesquisa profunda com IA (analisa a web e responde estruturado). |
| "Sim" / "Pode liberar" | Confirmação vocal quando o JARVIS pergunta se deseja aprofundar a busca com IA. |

> **Aprofundar com IA e Cota:**
> - Quando uma busca simples é feita, você também pode clicar no botão **"Aprofundar com IA"** exibido no painel para iniciar a pesquisa detalhada.
> - A pesquisa profunda tem limite diário de cota (verificável via `/api/search/quota`), que reseta diariamente à meia-noite. Falhas na API não descontam o seu limite diário.

### Computador

| Exemplo | O que faz |
| --- | --- |
| "Aumenta o volume" / "Diminui o volume" | Muda o volume. |
| "Coloca no mudo" / "Tira o mudo" | Silencia ou volta o som. |
| "Aumenta o brilho" / "Diminui o brilho" | Muda o brilho (depende do monitor aceitar). |
| "Bloqueia a tela" | Bloqueia o Windows. |
| "Tira um print" | Captura a tela. |
| "Modo cinema" | Volume em 45% e brilho em 35%. |
| "Modo trabalho" | Volume em 30% e brilho em 85%. |

Os modos cinema e trabalho não têm comando para voltar ao que estava antes; ajuste volume e brilho depois, na mão ou por voz.

### Navegador

Citando "aba" junto com navegador, Chrome, Edge ou Firefox:

| Exemplo | O que faz |
| --- | --- |
| "Próxima aba do navegador" | Vai para a próxima aba. |
| "Aba anterior" | Volta uma aba. |
| "Fechar aba" / "Nova aba" | Fecha a atual ou abre uma nova. |
| "Reabrir aba" | Reabre a última fechada. |

### Spotify

Precisa da conta conectada no painel. Sempre diga "Spotify" na frase.

| Exemplo | O que faz |
| --- | --- |
| "Abre o Spotify" | Abre o aplicativo no computador. |
| "Tocar \[música ou artista\] no Spotify" | Procura e toca. |
| "Tocar playlist \[nome\] no Spotify" | Procura e toca a playlist. |
| "Pausar o Spotify" / "Próxima do Spotify" / "Voltar no Spotify" | Controles básicos. |
| "Qual música está tocando no Spotify?" | Diz a faixa atual. |

### Modo Torcedor (Palmeiras / Glassmorphism)

Mostra o Palmeiras e o jogo atual/próximo, com escudos, notícias e grito de torcida. Depois de uma ativação em dia de jogo, o modo sai sozinho no dia seguinte e avisa qual é a próxima partida.

| Exemplo | O que faz |
| --- | --- |
| "Ativar modo torcedor" / "Ligar modo torcedor" | Ativa o tema Glassmorphism do Palmeiras, notícias e placar. |
| "Desativar modo torcedor" / "Modo normal" | Volta imediatamente ao tema padrão e restaura o layout anterior. |
| "Como está o jogo do Palmeiras?" | Consulta o placar, o estado da partida ou a contagem regressiva do próximo jogo. Jogos antigos não permanecem como ao vivo depois da janela de encerramento. |
| "Avante Palestra!" | Dispara a saudação da torcida alviverde. |
| "Qual a escalação do Palmeiras?" / "já saiu a escalação?" / "mostra a escalação do Verdão" / "escalação do Palmeiras contra o Grêmio" / "quem são os titulares do Palmeiras hoje" (V9.6.2) | Só a escalação **oficial**, lida no ge.globo.com (o ge marca a confirmada; a provável que ele mostra antes não vale): fala o esquema e os titulares por setor e mostra o cartão **ESCALAÇÃO OFICIAL · PALMEIRAS** (titulares por setor, reservas e técnico; origem "… · ge · confirmada"). Antes da oficial, mesmo com a provável no ge: "A escalação oficial ainda não saiu, senhor." (com o Modo Torcedor ligado: "Eu aviso quando sair."), sem nenhum nome. Qualquer frase com "escalação" e Palmeiras/Verdão (ou "do jogo de hoje") fica nesta skill e nunca vai para a pesquisa da IA. Dia sem jogo: "Hoje não tem jogo do Palmeiras, senhor." Site fora do ar: "Não consegui ver a escalação no ge agora, senhor." Outro time ("escalação do Flamengo") segue para a IA. O Instagram do clube não é lido (sem login ele não mostra as postagens e proíbe coleta automática). Skill `escalacao_time` (`skills/escalacao.py`). |
| Sozinho, em dia de jogo (V9.6.2) | Com o Modo Torcedor ligado, o JARVIS confere a página do jogo no ge a cada 5 min, de 2 h antes do início até 30 min depois (acha a página pela agenda do time no ge). Quando a escalação **oficial** sai (a provável não conta), avisa uma vez: "Senhor, saiu a escalação do Palmeiras para hoje.", com o cartão na central e o aviso no celular. Serviço `vigia_escalacao`. |

### Atualizações

**V9.6.4:** no celular, Configurações › Acessível › APLICATIVO mostra a versão instalada e a que o PC tem. O passo a passo está em `docs/TESTE-CELULAR.md`.

**V5.1:** na tela de bloqueio, o botão **⟳ ATUALIZAR** baixa a versão nova do GitHub, avisa por voz ("Senhor, estou atualizando os meus sistemas") e reinicia sozinho; a central volta já na versão nova. Em **Configurações > Manutenção**, use **Verificar atualizações** para consultar a release mais recente. A checagem automática é diária e em segundo plano; o PC não baixa nem instala atualizações sozinho. No Android (5.1.1+), o app se atualiza sozinho quando o PC tem um APK mais novo: na primeira vez o Android pede para permitir instalar apps para o JARVIS e confirma a troca; no Android 12 ou mais novo, as próximas entram sem perguntar. Escanear o QR com o app instalado abre o app em vez de baixar de novo.

**V9.4.2 — atualização automática com aviso:** a cada 40 minutos o PC confere se há versão nova. Achando, avisa na central, no celular e por voz e mostra **⬆ VERSÃO X DISPONÍVEL** com a contagem de 2 minutos, **ATUALIZAR AGORA** e **ADIAR 1 H**. Depois disso, atualiza sozinho assim que o JARVIS não estiver falando e não houver nada em tela cheia (vídeo, jogo). A central mostra a tela de atualização e volta na versão nova. Desligar: Configurações › Atualizações (Modo Desk). O **⟳ ATUALIZAR** também ficou mais robusto: arquivos regenerados no PC (package-lock) voltam ao original, outras mudanças locais ficam guardadas num `git stash` e uma pasta num ramo apagado no GitHub volta para o `main`. Se houver commits próprios no PC, ele não atualiza e diz o motivo.

**V9.6.2 — a central pega a interface nova sozinha:** quando o PC passa a servir uma interface nova (depois de uma atualização ou de um `npm run build`), a central aberta se recarrega sozinha em até 1 minuto, sem F5, como já faziam o Modo Desk e a ilha. Só recarrega quando não atrapalha: com a janela escondida, ou com o JARVIS em espera, sem ouvir, sem janela aberta (leitor de PDF, foto, holograma, Configurações…), sem texto digitado e sem o senhor mexer na tela há 1min30.

### Lembretes de Água e Hidratação

Monitore sua meta diária de hidratação (padrão 2000 ml). O lembrete vem a cada 2 horas por padrão, contando do último copo ou do último aviso, só entre 8h e 22h (muda em Configurações > Hidratação).

| Exemplo | O que faz |
| --- | --- |
| "Bebi 250ml de água" / "Tomei um copo de água" | Registra o consumo e mostra seu progresso atual. |
| "Bebi uma garrafinha de água" | Adiciona 500 ml ao seu total de hoje. |
| "Índice de água" / "Ver água" / "Quanto de água já bebi hoje?" | Informa o volume total consumido e a porcentagem da meta (abre o painel de água, que fecha sozinho em ~6 s se não for fixado). |
| "Mudar meta de água para 2500ml" | Atualiza sua meta diária personalizada. |

### Bloqueio, Modo Sentinela e visitante

**V7.14:** o bloqueio padrão é o **clássico**, com a verificação nova do rosto (círculo com a máscara de pontos e IDENTIDADE CONFIRMADA). **◐ ESTILO** troca para o estilo **ORBE** (V7.12, igual ao vídeo: orbe de linhas, cartões numa faixa e botões em ⚙ GERENCIAR HUB).

A central fica bloqueada até o rosto ser reconhecido (ou o PIN digitado). Com o **Modo Sentinela**
ligado (Configurações > Bloqueio, ou o botão **MODO SENTINELA** no menu ⚡ CONTROLES), o JARVIS fica
ouvindo a palavra de ativação mesmo bloqueado.

| Exemplo | O que faz |
| --- | --- |
| "Abrir central" / "Liberar" / "Desbloquear" / "Entrar" | Com o microfone ligado (tecla **P**), vai direto para o escaneamento do rosto, com ou sem "Jarvis" na frente. |
| "Jarvis" / "Ei, Jarvis" / "Tá acordado?" | Acorda o Sentinela (o nome da IA também vale, ex.: "Ares"). Depois diga o pedido em até 8 s. |
| "Jarvis, que horas são?" / "Jarvis, como está o tempo?" | Pedidos públicos: respondidos sem liberar a central (hora, data, clima, contas, timers, foco, cumprimentos). |
| "Jarvis, o que tenho hoje?" | Responde só números (quantas tarefas e lembretes), sem detalhes pessoais. |
| "Jarvis, minhas tarefas" (ou outro pedido pessoal) | Pede liberação: abre a câmera e, se reconhecer você, entra e executa o pedido. |
| Pela palavra "Jarvis" (ouvido do PC, V9.6.2): "Jarvis, minhas tarefas" | "Preciso que o senhor desbloqueie primeiro. Quer que eu confira seu rosto?" → "sim": "Olhe para a câmera, senhor.", confere o rosto e, se for o senhor, executa o pedido; "não": "Tudo bem, senhor. Fico aguardando." (a pergunta vale 1 minuto). "Jarvis, desbloqueia" escaneia direto. |
| "Jarvis" com música tocando (V9.6.2) | O ouvido acha a palavra também no meio da música (antes só numa pausa). Ao ouvir, **baixa a música para 20%** (só os programas que estão tocando), responde e ouve o pedido; a música volta quando o JARVIS termina de responder, ou após 8 s sem pedido. Se o senhor mexer no volume no meio, o JARVIS não desfaz. Música no **fone** não faz o JARVIS exigir mais certeza do "Jarvis" (o microfone não a ouve); na caixa de som, exige um pouco mais. |
| "Jarvis, desliga o microfone" / "para de ouvir" / "liga o microfone" (escrito) / "como está o microfone?" | Fecha o microfone (vale bloqueado; só volta pelo botão, pela tecla ou por um pedido escrito) / liga a espera pelo nome / diz o estado e se está pesado. Skills `parar_de_ouvir`, `modo_microfone` e `estado_microfone`. |
| "Jarvis, bloquear" / "Bloquear a central" / "Modo sentinela" | Bloqueia a central do JARVIS. |
| "Bloqueia a tela" | Bloqueia o **Windows** (diferente de bloquear a central). |

- **PIN:** se o rosto falhar, use o teclado na tela. 5 erros travam por 5 minutos.
- **Esqueci o PIN (V5.1):** no teclado do PIN, "Esqueci o PIN" lê o seu rosto e, se for você, pede o PIN novo duas vezes. Também em Configurações > Bloqueio > ESQUECI O PIN. Sem câmera, rode o `Redefinir-PIN.bat` (apaga o PIN do dono, com cópia em `data\lock_pin.antigo.json`).
- **Modo visitante** (se ligado em Configurações > Bloqueio): relógio, clima, música e perguntas públicas, sem acesso a nada pessoal. A visita ouve a cidade do clima e o nome da música que está tocando (V9.6.3: bloqueada, sem visita, não). Sair exige rosto ou PIN.
- **Bloqueio por ausência:** depois do tempo escolhido sem uso (1, 2, 5, 10, 15 ou 30 minutos), avisa "Bloqueando em 10 s" e bloqueia (mexa o mouse para cancelar). O botão BLOQUEAR e o "Jarvis, bloquear" trocam a tela na hora (V8.13.1).

### Automação (4.2)

Ajustes em Configurações > **Automação**.

| Exemplo | O que faz |
| --- | --- |
| "Protocolo trabalho" / "Ativar protocolo gravação" | Roda os passos do protocolo (abrir programas, foco, volume, playlist, modo silencioso). Os exemplos que já vêm prontos: trabalho, gravação e descanso. |
| "Quais são os meus protocolos?" | Lista os protocolos. |
| "O que é esse erro na tela?" / "Leia minha tela" / "Explica essa janela" | Captura a tela e pergunta à IA. Nada é salvo; só com a central liberada. |
| "Acha o vídeo que gravei ontem" / "Cadê a planilha de gastos" / "Encontra o arquivo relatório" | Procura nas suas pastas pessoais e lista até 5. |
| "Abre o primeiro" / "Mostra o segundo na pasta" | Abre ou mostra um dos arquivos encontrados (vale por 10 minutos). |
| "Organiza a pasta Downloads" | Mostra o plano (separar por tipo) e só move depois do "sim". Nada é apagado nem sobrescrito. |
| "Desfazer organização" | Devolve os arquivos para onde estavam. |
| "Quais são minhas notificações?" / "Limpa as notificações" | Central de notificações do Windows (experimental; precisa ser ligada e instalada). |
| "Sim" / "Não" / "Não sugira mais isso" | Responde a uma sugestão pela rotina ("o senhor costuma ativar o protocolo trabalho por volta das 9h. Quer que eu ative?"). |

Avisos automáticos (gatilhos): chuva amanhã (à noite), jogo começando (com o Modo Torcedor), processador alto por alguns minutos e, se ligado, água atrasada. Entre 22h e 7h eles só aparecem na tela.

### Conversa e diagnóstico

| Exemplo | O que faz |
| --- | --- |
| "Quem é você?" / "O que você sabe fazer?" | Apresenta o JARVIS e as funções. |
| "Status do sistema" | Diagnóstico de câmera, IA e perfil. |
| "Buscar Bluetooth" | Procura smartwatch ou dispositivos BLE por perto. |

### V4.5: memória, arquivos, WhatsApp e finanças

| Diga… | O que acontece |
| --- | --- |
| "Lembre que eu treino às 18h" | Guarda na memória de longo prazo; ele usa isso nas próximas conversas. |
| "O que você lembra de mim?" / "Esqueça o treino" | Lista ou apaga memórias. |
| (sozinho, V6.7.3) | Quando você fala de si nas conversas ("eu treino de manhã", "minha esposa Ana…"), ele guarda até 3 fatos duradouros por frase, sem repetir. Não guarda coisas passageiras nem senhas, documentos, banco ou detalhes de saúde. As memórias também valem fora de casa (nuvem). |
| "Pare de aprender sobre mim" / "pode voltar a aprender sobre mim" | Desliga ou liga o aprendizado sozinho (o que já sabe continua guardado). |
| "Acha a planilha de gastos" → "manda o primeiro para a lixeira" | Pergunta antes e, no "sim", manda para a **Lixeira do Windows** (dá para restaurar). |
| "Move o segundo para documentos" | Pergunta antes; só mexe nas suas pastas pessoais. |
| "Cria uma pasta Projetos na área de trabalho" | Pergunta antes e cria. |
| "Salva o contato Ana 11 99999-8888" | Guarda o contato só neste PC. |
| "Manda uma mensagem no WhatsApp para a Ana dizendo que eu chego às 8" | Repete a mensagem e pergunta. No "sim", abre o WhatsApp com a conversa e o texto prontos. **Desde a V9.6.2 ele envia sozinho** pelo aplicativo do Windows (veja "WhatsApp que envia", abaixo). |
| "Gastei 45 reais no mercado" / "Recebi 3000 de salário" | Anota (sem banco). |
| "Quanto eu gastei esse mês?" / "hoje" / "essa semana" | Total e as categorias que mais pesaram. Também na tela **Finanças**. |
| "Apaga o último gasto" | Desfaz o último lançamento. |

### Câmera do aparelho (V6.8.2)

| Diga | O que acontece |
|---|---|
| "Abre a câmera" | Abre a câmera **do aparelho em que você está** (celular ou PC). Ao vivo só ali: nada sai do aparelho. Botões: 📸 FOTO (salva no aparelho), ↺ TROCAR (frontal/traseira), ⏱ 3 s. |
| "Tira uma foto" / "tira uma selfie" | Abre a câmera, conta 3, 2, 1 e salva a foto. |
| "O que é isso?" (com a câmera aberta) ou o botão 🔍 O QUE É ISSO? | Manda **só aquela foto** à IA, que responde por voz (planta, produto, prato, rótulo, lugar). A foto não é guardada. Funciona em casa e fora (nuvem). Não identifica pessoas pelo rosto. |

| "Abre a câmera e analisa esse item" / "analisa isso" (V7) | Abre a câmera, espera a imagem firmar e faz o **diagnóstico**: uma janela com o nome do item, categoria, confiança, resumo, detalhes (marca, modelo, nome científico, preço médio…), ⚠ alertas e 💡 dicas. A fala continua curta. |

"O que você está vendo?" (sem abrir a câmera) continua usando a webcam do PC.

### Celular: o que só abre no PC (V9.6.3)

Diário de saúde, memória, caderno, copiados, fontes de dados, registros, câmera e microfone do PC. Pedidos do celular, tablet
ou outro computador são recusados no servidor (`backend/modules/so_no_pc.py`). Do celular ainda valem: "anota sobre mim...",
"desliga o microfone" (só fecha), listas, lembretes, água, agenda, clima, música e as ações de sempre, com as mesmas confirmações.

### Celular: o que só o PC faz (V9.6.3)

| Pelo celular | O que acontece |
|---|---|
| "não guarda mais isso", "o que você sabe de mim", "esquece que..." | Recusa: só no PC. |
| "anota que..." e "anota no assunto..." | Anota e só confirma. |
| Mudar câmera, microfone, bloqueio, memória ou check-in | Recusa: só no PC. |

### Celular: tela Hoje e microfone (V9.6.3)

| Onde | O que faz |
|---|---|
| Tela Hoje | O que importa agora e o estado do PC. PAINEL, no topo, mostra tudo. |
| Segurar o microfone | Fala; ao soltar, envia. Um toque rápido liga e desliga. |
| "Pode detalhar" ou o botão Mais detalhes | A resposta inteira. |

### Celular: avisos, bateria e dados (V9.6.3)

| Onde | O que faz |
|---|---|
| Notificação do JARVIS | Só o importante. Toque para abrir no próprio aviso, com o botão do assunto. |
| Faixa "avisos enquanto o senhor estava fora" | Resumo do que chegou com o app fechado. |
| Configurações › Acessível › Bateria e dados deste celular | Modo leve automático, sempre ou nunca, e quando os avisos foram conferidos. |

### Celular pela nuvem: o que aconteceu com cada pedido (V9.6.3)

| Onde | O que faz |
|---|---|
| Tocar no aviso "NUVEM" no topo | Estado do PC, última sincronização, comandos (esperando, executado, falhou) e validade do acesso |
| "Sair deste aparelho" / "Sair de todos pela nuvem" | Pede o PIN da nuvem de novo aqui, ou em todos |
| PC: Configurações > Segurança > "Desconectar todos" | Derruba os aparelhos da casa e os da nuvem, e troca o QR code |
| "Desliga o PC", "abre o Spotify no PC" pela nuvem | Não executa: explica que precisa do Wi-Fi de casa ou do Tailscale |

### Segurança: aparelhos (V7.6)

| Situação | O que acontece |
|---|---|
| Aparelho novo escaneia o QR code | Fica em **AGUARDANDO APROVAÇÃO**; o PC mostra **PERMITIR / RECUSAR** e avisa por voz. Só a tela do PC aprova; o pedido vale 2 minutos. |
| Aparelho que já usava o JARVIS (até 14 dias depois da atualização) | Ganha a própria chave sozinho, sem escanear de novo. |
| Configurações > Segurança | Lista dos aparelhos com **REMOVER**, **DESCONECTAR TODOS E TROCAR O QR CODE**, **exigir aprovação agora** e o que aconteceu nas últimas 24 h. |
| 5 tentativas erradas em 10 min | Aquele aparelho fica bloqueado por 15 min (dobra a cada vez), com aviso por voz, notificação no celular e registro no 🩺 Diagnóstico. |

### Conversa com os agentes (V7.9)

| Fale / digite | Agente |
|---|---|
| `@mercado monta a lista do churrasco` · "agente mercado, o que falta comprar?" | 🛒 Mercado: lista de compras, receitas, quantidades |
| `@financas gastei 54,90 no mercado` · "pergunta pro agente de finanças quanto gastei no mês" | 💰 Finanças: gastos, entradas, resumo do mês |
| `@secretario marca dentista sexta às 10` · "o que tenho amanhã?" | 📅 Secretário: agenda, lembretes, tarefas |
| `@professor me explica frações` · "fala com o professor: me faz 3 perguntas sobre…" | 🧠 Professor: explicações, Holograma, perguntas tipo prova |
| `@rotas quero ir para o trabalho` | 🧭 Rotas |
| `@pesquisa procura receita de pão no YouTube` | 🔎 Pesquisa |

- Digitar `@` no campo de conversa mostra a lista dos agentes.
- 🤖 AGENTES abre a Central com **uma aba por agente**; cada um lembra as últimas 30 mensagens e tem o botão **LIMPAR**.
- Ações maiores esperam o **✓ CONFIRMAR**.

### Controle financeiro: 💰 @financas (V7.10)

| Fale / digite | O que acontece |
|---|---|
| "@financas tenho uma dívida de R$ 5.000 no banco, parcela de 450 em 12x, já paguei 3, vence dia 10, juros de 2,5% ao mês" | Cadastra a dívida (se faltar algo, ele pergunta). |
| "paguei a parcela do carro" · "paguei 500 a mais no empréstimo" · "quitei o cartão" | Abate o saldo, conta a parcela (quitar pede ✓ CONFIRMAR). |
| "minha conta de luz é 180 e vence dia 15" · "paguei a luz" | Conta fixa e "paga" no mês. |
| "meu cartão Nubank fecha dia 3 e vence dia 10" · "gastei 300 no Nubank em 3x" · "quanto está minha fatura?" | Cartão, compras parceladas e faturas. |
| "quero gastar no máximo 800 de mercado" · "quero juntar 6 mil de reserva" | Orçamento por categoria e metas. |
| "monta um plano para quitar minhas dívidas" · "e se eu pagar 300 a mais?" | Compara os dois jeitos de quitar e recomenda. |
| "quanto eu devo?" · "o que vence essa semana?" | Resumo e vencimentos. |

Painel completo na aba 💰 da Central de Agentes. Avisos 3 dias antes e no dia do vencimento. Fora de casa: resumo e anotações.

### Foto da galeria (V7.8)

| Como | O que acontece |
|---|---|
| 🖼 GALERIA (câmera), 📎 (campo de conversa) ou arrastar a imagem na central do PC | Abre **FOTO ENVIADA**. A foto é reduzida e perde a localização antes de sair do aparelho. |
| 🔍 ANALISAR | Diagnóstico: o que é, detalhes, dicas e alertas. |
| 📄 LER E AGIR | Sugere lista de compras, lembrete, contato ou tarefas. **Só faz depois do ✓ CONFIRMAR.** |
| 🌐 PESQUISAR (ou perguntar "quanto custa?") | Preço, onde comprar e avaliações, com as fontes. |
| ✦ HOLOGRAMA (ou "me explica…") | Apresentação animada sobre o que está na foto, com a foto no fundo. |

A foto não é guardada em lugar nenhum. Funciona também fora de casa (nuvem).

### Conexão criptografada / https (V7.7)

1. **No PC:** Configurações › Segurança › **LIGAR HTTPS**. O JARVIS reinicia.
2. **No celular:**
   - abra `http://IP-DO-PC:8000/api/mobile/certificado`;
   - baixe o certificado e instale em Configurações › Segurança › Criptografia e credenciais › Instalar certificado › **Certificado CA**. É uma vez só.
3. **Escaneie o QR code de novo** (Configurações › Acesso Mobile). O endereço agora é `https://IP-DO-PC:5443`.
4. **App Android:** gere o APK de novo (`Gerar-App-Android.bat`) e instale.

Este PC continua em `http://127.0.0.1`. Para voltar ao normal: Configurações › Segurança › DESLIGAR HTTPS.

### Diagnóstico (V7.4)

| Fale / toque | O que acontece |
|---|---|
| 🩺 DIAGNÓSTICO (tela de bloqueio, ao lado do Olho de Deus, CONTROLES, perfil) ou "Jarvis, roda um diagnóstico" | Testa IA, voz, internet, nuvem, disco, dados, erros recentes, conexão com o PC, versão, microfone, câmera e fluidez. Cada item mostra o que fazer. "COPIAR RELATÓRIO" copia o resultado para me mandar. |

### Notas da versão (V7.3)

| Fale / toque | O que acontece |
|---|---|
| 📝 NOTAS (tela de bloqueio, CONTROLES, perfil) ou "Jarvis, o que mudou?" / "novidades" / "notas da versão" | Abre a lista de todas as versões com data e detalhes, com busca. A versão em uso aparece como **INSTALADA**. |
| Depois de atualizar | As notas abrem sozinhas uma vez na versão nova. |

### Otimizar, Branding Book e saudação (V7.2)

| Fale / toque | O que acontece |
|---|---|
| ⚡ OTIMIZAR (perfil, CONTROLES, tela de bloqueio) ou "Jarvis, otimiza o sistema" | Mede a resposta e a fluidez, limpa caches e sobras de áudio, mostra uma nota e liga o **Modo leve** se o aparelho estiver pesado. O Modo leve vale por aparelho e pode ser ligado/desligado ali. |
| 📘 BRANDING (ao lado do Olho de Deus, CONTROLES, perfil, tela de bloqueio) ou "abre o branding book" | Abre o Branding Book ilustrado dentro do JARVIS. |
| Configurações > Bloqueio > Saudação ao desbloquear | **Em toda entrada** (padrão desde a V9.6.8), **Às vezes** (1ª do dia ou depois de 3 h) ou **Desligada**. Frase curta, sem nome, junto com a central abrindo. |

### HOLOGRAMA: pesquisa vira tela viva (V7.1)

| Fale | O que acontece |
|---|---|
| "Me explica como funciona um buraco negro" / "como funcionam as vacinas" / "pesquisa sobre o Egito" / "me ensina…" | Abre o **holograma**: 4 a 6 cenas animadas (ícone, título, legenda palavra a palavra, tópicos e um número marcante que sobe na tela) **narradas pela voz do JARVIS**. Cada cena avança quando ele termina de falar. No fim, um resumo com as cenas para rever. |
| Holograma da apresentação (V8.14) | **Pesquisa na internet** antes de montar (Google, pelo Gemini) e mostra **FONTES DA PESQUISA** com link no fim (sem Gemini, avisa "pode estar desatualizado"). **Abre mais rápido**: a 1ª cena começa enquanto as outras chegam. **Controles**: ← → trocam de cena, espaço pausa, um toque na barra do topo pula para a cena, **1x / 1,25x / 1,5x** muda a velocidade da narração, e no fim **📋 COPIAR** e **⬇ BAIXAR** (.txt com as fontes). |
| "Receita de bolo de cenoura" / "como fazer um brigadeiro" | Abre a **receita viva**: ingredientes para marcar (os que faltam vão para a lista de compras com um toque), passo a passo grande e o **modo cozinha**. A tela não apaga enquanto está aberta. |
| "Próximo passo" / "passo anterior" / "repete" | Com o holograma aberto: anda, volta ou repete (cena ou passo). |
| "Pausa" / "continua" / "fecha" | Pausa a narração, continua ou fecha. |
| ⏱ INICIAR TIMER (no passo) | O passo que tem tempo de forno/descanso ganha o botão do timer. |

Pedidos com YouTube, Google, Maps, música ou notícias continuam no caminho de sempre. Funciona em casa e fora (nuvem). A foto de fundo vem da Wikipédia, quando existe.

### Olho de Deus: trânsito ao vivo (V7)

| Fale / toque | O que acontece |
|---|---|
| "Mostra o trânsito" / "como está o trânsito?" / botão ◉ OLHO DE DEUS | Abre o mapa **ao vivo do Waze** centrado na cidade do clima: lentidão por cor e alertas dos motoristas (acidente, obra, polícia). |
| Busca no topo | Cidade, endereço, bairro ou CEP: o mapa vai até lá. |
| 🏠 MINHA CIDADE · 📍 ONDE ESTOU · ＋/－ | Volta para a sua cidade, centraliza onde você está (pede permissão de localização) e aproxima/afasta. |
| Lugares salvos | Os lugares do agente de rotas viram atalhos no painel. |
| 🧭 IR ATÉ AQUI NO WAZE | Abre a navegação no app do Waze. |

### Modo Desk: Habilidades com botões (V8.11)

No Modo Desk (e no app do Windows), as habilidades novas também funcionam com botões, sem precisar falar. Só no próprio PC do JARVIS.

| Seção | O que dá para fazer |
|---|---|
| 🪟 **Janelas** | Ver o que está aberto em cada monitor; ▦ GRADE e ◫ LADO A LADO; mandar uma janela para o outro monitor (→ 2) ou deixar só ela (⤢ FOCO). **Workspaces**: digite um nome e Enter para guardar o arranjo atual; ▶ MONTAR remonta tudo (e abre o que estiver fechado); ✕ apaga (pergunta antes). |
| 🖥 **Meu PC** | Processador e memória ao vivo (a barra fica âmbar a partir de 70% e vermelha a partir de 90%) e disco livre; 🔎 O QUE ESTÁ PESANDO? lista os programas que mais gastam, com ✕ FECHAR (pergunta antes; nunca fecha programas do Windows nem o JARVIS). Também aparece um resumo no Início. |
| 📅 **Agenda** | A próxima reunião; 🎧 ATIVAR MODO REUNIÃO / ✓ TERMINEI A REUNIÃO; ligar/desligar o aviso antes das reuniões e escolher com quantos minutos (2, 5, 10 ou 15). |
| 🧰 **Ferramentas** | Conversor (digite "5 milhas em km" e Enter); senha forte de 16, 20 ou 32 caracteres (vai direto para a área de transferência); texto copiado (📝 resumir, 💡 explicar, 🌐 traduzir, ✍ corrigir); dossiê (tema e Enter) e a lista dos salvos (▶ LER abre o painel com as fontes). |

No bloqueio do robô também ficaram os botões ⟳ ATUALIZAR (com a bolinha de versões novas) e 📘 BRANDING.

**Bloqueio do Modo Desk (V9.6.3):** é a mesma tela de bloqueio da central. Depois de entrar, o Modo Desk abre no lugar da tela Hoje, se estiver ligado.

### Modo Desk e app para Windows (V8.0)

| Fale / toque | O que acontece |
|---|---|
| 🖥 MODO DESK (central, ⚡ CONTROLES, bloqueio) | Troca para o layout de app de assistente; ◐ CENTRAL CLÁSSICA volta. |
| "Marquei o treino de hoje" · "como estão meus hábitos?" | Marca o hábito (sequência de dias) e diz quantos faltam hoje. |
| Modo Desk › Copiados | Histórico do Ctrl+C no PC; toque para copiar de novo (não guarda senha, cartão ou código). |
| Modo Desk › Memória | Mapa das memórias por assunto; tocar mostra e permite esquecer. |
| Modo Desk › Personalizar | Cores e expressão do robô; guarda-roupa (chapéus, rosto, roupas, olhos, efeitos); temas das datas; nome; cor do app. |
| Modo Desk › Cérebro (IA) | Automático grátis (Groq + Gemini, troca sozinho no limite); cole a chave da IA (fica só no .env do PC); testar (V8.2). |
| "Quais são minhas missões?" · "como está minha ofensiva?" | As 3 missões do dia (V8.1) e a ofensiva com recorde e protetores. |
| Modo Desk › Missões | Missões do dia, desafio da semana e 🔥 ofensiva; responda as perguntas "sobre você" ali mesmo. |
| ⬇ APP PARA WINDOWS · Gerar-App-Windows.bat | Instala o atalho **JARVIS** (Área de Trabalho e Menu Iniciar): janela própria, ilha no topo da tela e tecla para falar (PageDown). Sem .exe novo, o antivírus não bloqueia (V8.1.1). |

### Olho de Deus: globo 3D e dados reais (V7.11)

| Fale / toque | O que acontece |
|---|---|
| 🌐 GLOBO (no Olho de Deus) | Globo 3D com radar de chuva, voos, terremotos, queimadas e Estação Espacial ao vivo. Cada camada liga e desliga no painel. |
| "Mostra os voos agora" | Abre o globo nos voos e diz quantos aviões voam perto da sua cidade. |
| "Tem terremoto hoje?" | Quantos terremotos houve em 24 h e qual foi o maior. |
| "Tem queimada perto?" | Focos de queimada a menos de 50 km (e o mais próximo). |
| "Quando a estação espacial passa?" | A próxima passagem visível no seu céu: hora, direção e nuvens. |
| "Mostra o radar de chuva" | Abre o radar animado e diz quando vai chover. |
| Holograma aberto: "espera, o que é…?" (V7.14) | Pausa, responde num balão (e falando) e continua da mesma cena. Também pelo botão ❓. |
| No fim da apresentação: 🧠 QUIZ · "letra B" | 3 perguntas de múltipla escolha, com placar e explicação. |
| ☆ SALVAR · "hologramas salvos" | Guarda a apresentação ou receita; a lista abre também em ⚡ CONTROLES › HOLOGRAMAS SALVOS. |
| "Quanto está o dólar?" · "quem ganhou o jogo?" | Além da resposta, um cartão animado no canto (número com mini-gráfico, placar, foto ou lista). |
| "Qual o próximo lançamento de foguete?" (V7.11.1) | Diz qual é, de qual empresa e quando; no globo, toque na base para ver foto, ▶ ASSISTIR e ↗ SITE. |
| Tocar num ponto | Cartão com os detalhes (voo, altitude, força do terremoto, município da queimada). |
| Avisos (no painel) | Chuva forte chegando · queimada/terremoto perto · ISS visível. Cada um liga e desliga. |

### Central de Agentes (V6.8.3)

Botão 🤖 AGENTES ao lado do Olho de Deus (ou em CONTROLES): exemplos de cada agente, lugares salvos (▶ ROTA, adicionar, apagar) e um chat com os agentes.

### Sub-agentes: rotas e pesquisa (V6.8)

O JARVIS entrega o pedido a um agente especialista. Ele aparece na tela enquanto trabalha ("🧭 Agente de rotas: rota para o trabalho") e abre o resultado **no aparelho de onde veio o pedido** (no celular, o Google Maps/YouTube; no PC, o navegador). Funciona também fora de casa, pela nuvem.

| Diga | O que acontece |
|---|---|
| "Meu trabalho fica na Av. Paulista, 1000" / "o endereço da academia é Rua Augusta, 500" | O agente de rotas guarda o lugar. |
| "Quero ir para o trabalho" / "me leva pra academia" / "rota para o aeroporto de Guarulhos" | Abre o Google Maps com a rota saindo de onde você está. |
| "… a pé" / "de ônibus" / "de bicicleta" | Rota no modo pedido. |
| "Quais são meus lugares?" / "esquece o endereço da academia" | Lista ou apaga. |
| "Abre o YouTube e pesquisa receita de bolo" / "procura lofi no YouTube" | O agente de pesquisa abre a busca no YouTube. |

Se o navegador bloquear a janela nova, aparece um botão "Abrir a rota no Google Maps ›" para tocar.

### Ofensiva da água 🔥 (V6.8)

| Diga | O que acontece |
|---|---|
| "Qual minha ofensiva de água?" | Quantos dias seguidos você bateu a meta, quanto falta hoje para manter e o recorde. |
| (sozinho) | O painel de água mostra "🔥 Ofensiva de N dias"; ao bater a meta ele comemora; depois das 17h o lembrete avisa se a ofensiva está em risco. Fora de casa, a nuvem continua a contagem. |

### Timers e avisos para todos (V6.7.1)

| Diga | O que acontece |
|---|---|
| "Timer de 15 minutos para o arroz" | Timer com nome (pode ter vários ao mesmo tempo). Quando acaba, aparece em todas as telas, fala no PC **e nos celulares com a central aberta**, e o app recebe notificação. |
| "Quanto falta pro arroz?" | Quanto falta daquele timer. |
| "Aumenta 5 minutos no timer do arroz" | Estica o timer. |
| "Cancela o timer do arroz" / "cancela todos os timers" | Cancela só o do arroz, ou todos. Com vários e sem dizer qual, ele pergunta. |
| "Avisa em todos os aparelhos que o almoço está pronto" / "anuncia que estou saindo" | Fala o aviso no PC e nos celulares, mostra em todas as telas e notifica o app. |

Timers continuam correndo depois de o JARVIS reiniciar (cada atualização reinicia); se algum acabou durante o reinício, ele avisa.

### Bem-estar (V6.7)

O JARVIS como um mordomo atento, **não um psicólogo**: ele acolhe, sugere técnicas simples e indica ajuda profissional quando faz sentido. Funciona no PC, no bloqueio e pela nuvem.

| Diga | O que acontece |
|---|---|
| "Exercício de respiração" / "me ajuda a respirar" | Respiração guiada **4-7-8** (três ciclos). "Respiração quadrada" para a 4-4-4-4. |
| "Me ajuda a me acalmar" / "aterramento" | Técnica **5-4-3-2-1** (o que você vê, toca, ouve, cheira e sente). |
| "Meu humor hoje é 3" / "estou me sentindo 4 de 5" / "registra meu humor como bom" | Anota no diário de saúde (V9.6.3), sem repetir a nota em voz alta. |
| "Como foi meu humor essa semana?" | Mostra o resumo na tela (V9.6.3; antes falava a média). |
| Desabafos ("tô exausto", "foi um dia difícil") | A IA acolhe primeiro, pergunta e só depois sugere algo prático. Se o mal-estar for persistente, sugere um psicólogo. |
| Frases de crise ("quero morrer", "penso em me machucar") | Resposta fixa e acolhedora com **CVV 188** (24 h, gratuito, chat em cvv.org.br) e **SAMU 192**, sem passar pela IA, até com a central bloqueada. Expressões comuns ("me matar de rir", "morrer de vergonha") não disparam. |

Ao entrar na central: na primeira vez do dia o JARVIS já começa o **briefing**. Nas próximas, pergunta se repete ou pula (botões, Enter/Esc ou "repetir"/"pular").

### Skills: janelas, sistema e agenda (V8.11)

Habilidades plug-and-play (pasta `backend/skills/`). Funcionam pela frase exata **e** pela IA: dá para pedir do seu jeito ("joga o Chrome lá na tela da direita") que a IA chama a skill certa. Ações marcadas com ⚠️ sempre pedem um "sim" antes e só valem no próprio PC.

**Ilha em outra tela (V9.6.8, skill `ilha_tela`, só no próprio PC)**

| Diga | O que acontece |
|---|---|
| "Joga a ilha para a outra tela" / "ilha no monitor 2" / "leva a ilha para a tela da esquerda" | A ilha vai para lá em até 3 segundos. Com três telas, "outra" é a seguinte, da esquerda para a direita. |
| "Volta a ilha para a tela principal" / "traz a ilha de volta" | Volta para o monitor 1 (o principal). |

Também dá para **arrastar** a ilha até a outra tela ou escolher em Modo Desk › Configurações › **Ilha** › **Tela**. Cada tela lembra o lugar e o
tamanho dela. Se a tela escolhida for desligada, a ilha vai para a principal e volta sozinha quando ela ligar; **Ficar na principal**, na mesma página, troca a escolha. Se ela já está na tela pedida, o
JARVIS diz isso.

**Cartões na segunda tela (V9.6.8, skill `cartoes_segunda_tela`, só no próprio PC)**

| Diga | O que acontece |
|---|---|
| (sozinho, no briefing) | Os cartões passam um a um, na ordem, junto com a voz. Não é preciso escolher nem clicar: **Próximo**, **Trazer para cá** e **Fechar** são opcionais. |
| "Traz o briefing de volta" / "volta os cartões para a central" | Os cartões saem da segunda tela e continuam na central, com o detalhe do que lá era "aviso pessoal". |
| "Fecha os cartões da outra tela" / "limpa a segunda tela" | Fecha. A voz do briefing não depende deles. |
| "Joga o briefing para a segunda tela" | Leva o briefing que está passando e só confirma quando a janela aparece. Se não puder, diz o motivo. |
| "Traz tudo de volta" / "traz tudo para a tela principal" (skill `tudo_de_volta`) | Os cartões voltam para a central e a ilha para a tela principal. Diz só o que veio. |

O tamanho fica em Configurações › Mídia & Foco › **Tamanho do briefing**: automático (tela cheia, ou canto se houver um vídeo ou janela maximizada lá), tela cheia ou
sempre no canto. A novidade importante vai sempre no canto.

**Pausar e continuar o briefing (V9.6.8, skill `briefing_controle`)**

| Diga | O que acontece |
|---|---|
| (qualquer pedido, no meio) | De outro aparelho ou de uma rotina, espera o assunto acabar. O briefing pausa, ele responde e depois retoma do mesmo assunto: "Voltando ao briefing." |
| "Pausa o briefing" | Pausa e espera. A música dele para junto. |
| "Continua o briefing" / "continua" (com um pausado) | Retoma do assunto em que parou. Vale por 15 minutos; com mais de 5, ele diz de que horas são os dados. |
| "Encerra o briefing" / "chega de briefing" | Termina e tira os cartões. |

Os botões **Continuar** e **Encerrar** aparecem na central e na segunda tela enquanto está pausado. O botão **Cancelar** também pausa, e ele avisa. Clicar na central, trocar de janela ou digitar não interrompe nada.

**Workspace (janelas e monitores, só no Windows)**

| Diga | O que acontece |
|---|---|
| "Quais janelas estão abertas?" | Lista os programas abertos, separados por monitor. |
| "Manda o Chrome pro monitor 2" / "leva o Spotify para a outra tela" / "manda isso pro monitor principal" | Move a janela (mantém maximizada, se estava). "Isso" = a janela da frente. Monitor 1 é o principal. |
| "Organiza as janelas" / "organiza as janelas do monitor 2" | Põe as janelas em grade em cada monitor. |
| "Coloca o Chrome e o VS Code lado a lado" | Divide a tela entre os dois. |
| "Deixa só o Word na tela" | Maximiza o Word e minimiza as outras janelas daquele monitor. |
| "Salva esse layout como estudo" | Guarda onde está cada janela (programa, monitor e tamanho). |
| "Abre o workspace estudo" | Remonta: põe cada janela no lugar e abre os programas que faltam. |
| "Quais são meus workspaces?" / ⚠️ "Apaga o workspace estudo" | Lista ou apaga os salvos. |

**System Guard (o PC)**

| Diga | O que acontece |
|---|---|
| "O que está pesando no PC?" / "quais programas estão usando mais memória?" | Os programas que mais gastam memória e processador agora, com um cartão. |
| "Como está o uso do processador?" / "quanto de memória está usando?" | Processador, memória, disco e bateria. Vale com a central bloqueada. |
| ⚠️ "Fecha o Discord" / "encerra o Spotify" | Pergunta antes e fecha todas as janelas do programa. Programas do Windows, antivírus e o próprio JARVIS nunca são fechados. |
| "Quanto você está pesando?" / "o que está pesando no Jarvis?" | V9.6.3: mede agora quanto o próprio JARVIS usa do processador, parte por parte (ilha e janelas, voz, câmera, tarefas de fundo, sincronizações, IA), separado dos outros programas. |
| "Quais foram os picos do processador?" / "por que o processador subiu?" | V9.6.3: os picos dos últimos 7 dias, com horário, duração, quem pesou e o que o senhor fazia na maior parte do pico (jogo, gravação, chamada, bateria), com o começo e o fim quando mudou. Fica só neste PC. |
| "Como conecto no aplicativo mobile?" / "como atualizo o aplicativo?" / "meu celular não conecta" | V9.6.5 (skill `ajuda_conectar_celular`): abre o passo a passo com o código, as versões e o que fazer se falhar, e fala o resumo. Só mostra: quem libera o aparelho é o PERMITIR no PC. Pedido pelo celular, não abre o código. |
| "Desliga o tema de Natal" / "tira a neve" / "liga o tema de festas" | V9.6.4 (skill `tema_de_festas`): o tema de Natal (24 a 26/12) e de Ano Novo (31/12 a 1/1) entra e sai sozinho. Desligar durante a festa vale só para ela; fora de época, para todas. As datas ficam em Configurações › Festas. Não toca som. |
| "Contagem regressiva para a virada" / "contagem regressiva para a ceia às 22h" / "quanto falta para a virada?" | V9.6.4: a virada conta até a meia-noite de 1º de janeiro; a ceia, até a hora dita na próxima véspera (24 ou 31/12). Sem a hora, ele pergunta. Só entra na tela quando o senhor pede. |
| "Retrospectiva do ano" / "como foi meu ano?" | V9.6.4 (skill `retrospectiva_do_ano`): tarefas, recorde de dias seguidos, XP, quantas ideias, filme e nota, jogos do Palmeiras e tempo de tela, dizendo desde quando há registro. Saúde, gastos e agenda não entram. Com visita ou bloqueado, não abre. No dia 31/12 há um botão na tela Hoje. |
| "Bom dia" em 25/12 ou 1/1 | V9.6.5: versão de festa, uma vez: saudação, clima, agenda se houver e um toque curto. Só conta se alguma parte for ouvida, pulada ou lida no silencioso; se a voz falhar em tudo, não se gasta; o "bom dia" seguinte é o de sempre. Com visita ou no Modo Família, só cumprimento, data e clima. |
| "Deseja feliz Natal para a casa" / "deseja feliz ano novo para todos" | V9.6.4 (skill `saudacao_da_casa`): uma frase genérica em voz alta, só quando pedida. Vale também no modo família. |
| "Modo leve" / "desliga o modo leve" | V9.6.3 (skill `modo_leve`): para as animações, consulta as telas três vezes menos e adia backup, atualização e varredura (no máximo um dia). Vale até desligar e volta à escolha de antes. Desligar no meio de um jogo vale até aquele jogo acabar; em PC fraco, em que a causa não passa, fica desligado até dizer "modo leve" ou escolher Automático de novo em Personalizar; o que é pesado continua esperando, e ele diz isso. O adiado volta em minutos quando a causa passa. |
| "O modo leve está ligado?" / "por que o modo leve ligou?" | V9.6.3: diz se está e por quê. Ele liga sozinho em jogo ou tela cheia, gravação, bateria, processador no limite e PC com pouca memória ou poucos núcleos (neste, sem adiar backup, atualização nem varredura); em Personalizar dá para deixar sempre ligado ou desligado. |
| ⚠️ "Reinicia o JARVIS" | V9.6.3 (skill `reiniciar_jarvis`): pergunta antes e reinicia só o JARVIS, não o PC. |
| Sozinho (recuperação) | V9.6.3 (`modules/recuperacao.py`): cada tarefa de fundo que cai, para de andar ou pesa demais é religada isolada, com um aviso por dia, depois de confirmar que voltou. Trabalho comprido que está andando não conta como travado. Se não dá para encerrar só ela, o resto continua e ele oferece reiniciar. O ouvido do microfone também é religado, até 3 vezes por hora, só com a espera ligada e sem pausa. Limite: threads e programas que a própria tarefa abre não entram no peso dela. |
| Sozinho (vigia) | V9.6.3: pico curto não avisa, só entra no histórico. Processador acima do limite pelo tempo escolhido em Configurações › Automação (90% por 5 minutos, por padrão) gera um aviso só, com a causa medida, e oferece fechar quando é um programa que pode ser fechado ("sim"). O mesmo culpado não volta a avisar por 6 horas (sem conseguir ver quem é, por 1 hora); três picos dele em 24 horas viram um aviso de padrão, só na tela. Memória acima de 92% por 1 minuto avisa uma vez, e de novo só depois de baixar. No jogo e na gravação, silêncio: vai para o resumo; só a memória a partir de 95%, que pode travar o PC, avisa na hora. Reiniciar o JARVIS não repete aviso. "Desliga o vigia do sistema" / "liga o vigia do sistema". |

**Segurança e otimização (V9.3)** — tudo local: nenhuma foto sai do PC

| Diga | O que acontece |
|---|---|
| "Liga o vigia da câmera" / "desliga o vigia da câmera" (ou Configurações › Bloqueio) | Precisa da foto do rosto cadastrada. **Bloqueada:** só olha enquanto alguém mexe no PC (V9.6.3); se quem não é de casa aparecer em duas olhadas seguidas, guarda a foto e avisa no celular, no máximo 1 vez por hora, sem falar para a sala vazia. Na volta, um resumo único. **Liberada:** confere a cada ~60 s; se outra pessoa estiver sozinha na frente do PC, bloqueia a central (com foto); se o senhor sair por 2 a 15 minutos (escolha), bloqueia sozinho (e o Windows também, se marcado). A luz da câmera acende rapidinho a cada olhada. **No celular (V9.6.2):** o aviso de pessoa não reconhecida (vigia, PIN errado com estranho na frente ou rosto bem diferente do dono) leva a foto; ao tocar nele, o app abre a foto em tela cheia (`/api/mobile/intruder-photo`, sempre com a chave de pareamento). |
| "Relatório de segurança" / "alguém tentou entrar?" / "alguém mexeu no meu PC?" | Fala o resumo e abre a janela **🛡️ SEGURANÇA**: quem tentou entrar ou apareceu sem ser reconhecido (com a foto; toque para ampliar), pendrives ligados, bloqueios automáticos e a otimização do dia (com **VER E LIMPAR**). Ao entrar na central, ela **abre sozinha** quando há novidade, com a foto de quem tentou entrar em destaque, e **fecha sozinha em 15 s** (V9.6.2; o mouse em cima pausa). O vigia da câmera vem ligado desde a V9.6.2. Na foto em destaque ele pergunta **"Era o senhor?"**: **ERA EU** guarda a foto como referência extra do seu rosto (até 8; o vigia e o desbloqueio passam a reconhecê-lo também de lado, de óculos ou com outra luz) e tira esse aviso e os outros em que o senhor agora é reconhecido; **NÃO ERA EU** mantém o aviso. Enquanto não responde, a janela não fecha sozinha. Também na paleta Ctrl+K. |
| "Há quanto tempo eu estou no PC?" / "o que eu estou fazendo?" | Com o vigia ligado: há quanto tempo o senhor está na frente do PC e quantas vezes saiu hoje (sugere uma pausa depois de 1 h 30). Não descreve a cena (nada vai para a IA). |
| Sozinho: pendrive | Um pendrive ou HD externo ligado no PC vira aviso na tela e no celular, com a letra e o tamanho, e entra no relatório. |
| Sozinho: otimização do dia | 1 vez por dia, com o PC parado há 10 min (das 9h às 23h), faz a varredura. Se achar temporários, lixeira cheia, muitos programas abrindo com o Windows ou disco quase cheio, deixa a sugestão no relatório. Nada é apagado sem o senhor mandar. |

Uma tentativa de entrar pelo rosto que falha também entra no relatório (com foto, se o vigia estiver ligado).
Desde a V9.4, a foto de quem tenta entrar vem ligada (Configurações › Bloqueio › "Guardar o rosto de quem tentar entrar") e também vale para o **PIN errado digitado no PC** e para **teclas erradas** com a tecla de acesso ligada. Se a câmera reconhecer o próprio senhor (errou o PIN), nada é registrado.

**Tela de bloqueio, tecla de acesso e avatar (V9.4)**

| Diga / faça | O que acontece |
|---|---|
| "Deixa o clima sempre aparecer na tela de bloqueio" / "mostra o relógio no bloqueio" | Liga o clima (só temperatura e tempo, sem a cidade) ou o relógio. Muda na hora. |
| "Tira o clima da tela de bloqueio" / "tira o relógio do bloqueio" | Esconde. |
| Spotify, água, jogo ou avatar no bloqueio | Ele avisa que isso não aparece com a central bloqueada (V9.6.3). A escolha antiga continua guardada. |
| Configurações › Bloqueio › **Tecla de acesso** | Escolha uma tecla (letra, número ou F1–F12; espaço, Enter, Esc e P não valem). Com ela ligada, a câmera **só começa a verificar o rosto depois dessa tecla**: espaço, clique, palmas e "abrir central" não abrem mais a câmera. Rosto reconhecido entra direto. A tela bloqueada mostra só "⌨ TECLA DE ACESSO", nunca qual é. 6 teclas erradas seguidas = tentativa no relatório (com foto) e a tecla fica 2 minutos sem valer. O PIN continua funcionando. |

**Analisar imagem (V9.4)**

| Diga | O que acontece |
|---|---|
| "Analisa essa imagem" / "o que tem nessa foto?" / "analisa o print que eu tirei" / "analisa a imagem que eu copiei" / "lê essa imagem" | Pega a imagem copiada (Ctrl+C numa imagem, Win+Shift+S ou um arquivo de imagem copiado no Explorer) ou, sem ela, a imagem mais nova dos últimos 30 minutos em Downloads, Área de Trabalho, Imagens ou capturas de tela. Manda para a IA com o seu pedido, fala a resposta curta e mostra o cartão **ANÁLISE DA IMAGEM**. Nada é guardado. Só no próprio PC. |
| **Ctrl+V** com uma imagem na central | Abre a janela da foto (analisar, ler, pesquisar, holograma), igual a arrastar a imagem. |

Para copiar só o texto de uma imagem, sem IA, continue usando "copia o texto da imagem que eu copiei".

**YouTube direto (V9.6.2)**

| Diga | O que acontece |
|---|---|
| "Toca Coldplay Yellow no YouTube" / "abre o vídeo de receita de pão no YouTube" / "abre o YouTube e coloca lofi" | Abre o 1º vídeo da busca (não a lista de resultados), no aparelho que pediu, e diz o título. Skill `youtube_video`. |
| "Abre o último vídeo do Felipe Neto" / "toca o vídeo mais recente do canal do Casimiro" | Acha o canal e abre o vídeo mais novo. |
| "Abre o vídeo de Minecraft do canal do Authentic" | Procura dentro do canal e abre o 1º. |
| "Abre o canal do Casimiro no YouTube" / "entra no canal da Nath Finanças" / "pesquisa o canal da Casé TV no YouTube" / "abre o YouTube no canal da Casé TV" | Abre o canal. Skill `youtube_canal`. V9.6.2: o nome vale também pelo som ("Casé TV" = CazéTV) e, entre canais de mesmo nome, ganha o de mais inscritos. |
| "Abre a Casé TV no YouTube" | Abre o canal se o nome bater; senão, o 1º vídeo da busca. |
| "Pesquisa receita de bolo no YouTube" / "procura lofi no YouTube" | Continua abrindo a busca (agente de pesquisa). |

Sem chave de API: ele lê a página pública do YouTube. Se não conseguir escolher, abre a busca e avisa.

**Agenda que escreve (V9.6.2, skill `marcar_compromisso`)**

| Diga | O que acontece |
|---|---|
| "Marca dentista quinta às 15h" / "agenda reunião com o João amanhã às 10 por 2 horas" | Pergunta antes ("Marco Dentista quinta, 10/12, às 15:00, senhor? Diga sim."). Depois do sim, abre o Google Agenda com o evento já preenchido (é só clicar em Salvar) e avisa se bate com outro compromisso. |
| "Coloca na agenda almoço com a Ana dia 20 ao meio-dia" / "marca consulta 15/12 às 9 e meia" / "marca viagem sábado o dia todo" | Datas com barra, "dia 20", "20 de dezembro", dia da semana, "o dia todo"; duração com "por 30 minutos" / "por 2 horas" (padrão 1 hora). |

Gravar direto, sem o clique em Salvar, precisa do Google conectado pela API (`GOOGLE_CLIENT_ID` no `.env` e "Conectar Google" em Ajustes): a conexão nova já pede a permissão de criar eventos. Com o endereço iCal, a agenda só é lida. "Me lembra…", "alarme" e "rotina" continuam com as funções deles.

**Controlar o vídeo pela voz (V9.6.2, skill `controlar_video`)**

| Diga | O que acontece |
|---|---|
| "Pausa o vídeo" / "continua o vídeo" | Pausa ou continua o vídeo do YouTube aberto no PC. |
| "Pula 30 segundos" / "volta 10 segundos" / "adianta 2 minutos" | Avança ou volta no vídeo. |
| "Próximo vídeo" / "vídeo anterior" | Vai para o próximo (ou o anterior) da fila. |
| "Tela cheia" / "sai da tela cheia" | Põe ou tira o vídeo da tela cheia. |
| "Velocidade 1.5" / "velocidade normal" / "mais rápido o vídeo" / "mais devagar o vídeo" | Muda a velocidade (0,25 a 2). |
| "Tira o som do vídeo" / "volta o som do vídeo" / "liga a legenda" | Mudo, som e legenda. |

Como faz: no navegador do JARVIS, mexe direto no vídeo sem tirar o foco; no seu navegador, traz a janela do YouTube para a frente, aperta o atalho do próprio YouTube e devolve o teclado para onde você estava (menos na tela cheia). Sem janela do YouTube, pausar, continuar e próximo vão pelas teclas de mídia do Windows. Frases com "música", "Spotify" ou "timer" não são do vídeo.

**Leitor de PDF (V9.6.2)**

| Diga / faça | O que acontece |
|---|---|
| Botão **📄** na conversa (central ou Modo Desk), ou soltar um PDF na tela | Abre a janela **LEITOR DE PDF**: a página é desenhada na janela (pdf.js, com o trecho lido em destaque amarelo) e o JARVIS começa a ler em voz alta, página por página, com o trecho lido embaixo ("LENDO AGORA"). Botões PAUSAR / CONTINUAR, ◀ ▶ e número da página, LER DESTA PÁGINA; ▁ minimiza (a leitura continua) e ✕ fecha. Até 40 MB e 600 páginas; o PDF fica só na memória (fechou, sumiu). Skill `leitor_pdf`. |
| "Lê o PDF" / "lê pra mim" / "continua lendo" | Lê de onde parou (o trecho cortado é relido). Depois do fim, começa de novo. |
| (no fim da leitura) / botão **✦ RESUMO** | Ao terminar, ele diz "Terminei o documento, senhor. Em resumo: …" e a janela mostra o **✦ RESUMO** com os principais assuntos (de 3 a 6). O resumo é preparado pela IA enquanto ele lê; o botão pede a qualquer hora. Sem IA disponível, ele só avisa que terminou. |
| "Para de ler" / "pausa a leitura" (ou qualquer pedido novo, "Jarvis, para", botão PARAR) | Para e guarda a página. |
| "Lê a página 5" / "vai para a página cinco" / "próxima página" / "página anterior" | Lê a partir daquela página. |
| "Resume esse PDF" / "do que fala o documento?" / "o que diz a página 3?" | A IA lê o texto do PDF (Skill `pdf_conteudo`) e responde. |

PDF com senha não abre; PDF só de imagens (escaneado) aparece na janela, mas não tem texto para ler. As frases só valem com um PDF aberto.

**Biblioteca de PDFs (V9.6.2)** — o JARVIS aprende com os PDFs que lê

| Diga / faça | O que acontece |
|---|---|
| (no fim da leitura) "sim" / "guarda esse PDF na biblioteca" / botão **📚 GUARDAR** | Guarda o PDF em `data/biblioteca_pdf/` e o texto de cada página num índice local (SQLite, busca sem acento). Nada sai do PC. O mesmo arquivo não duplica. Skill `guardar_pdf`. |
| "Quais livros eu tenho?" / "abre a minha biblioteca" | Diz os livros e abre a lateral **📚 LIVROS** do leitor (tocar abre o livro; ✕ duas vezes tira da biblioteca). Skill `biblioteca_livros`. |
| "No livro de RPG, como funciona o combate?" / "segundo o manual, …" / "procura no livro sobre magia" | Responde só com o que está no livro e diz a página ("Está na página 42 de Manual do RPG."); o leitor abre ali com o trecho em destaque. Sem nome, usa o PDF aberto (guardando antes) ou o único livro. Não achou: diz que não está no livro. A IA também chama quando a pergunta é sobre um livro. Skill `livro_pergunta`. |
| "Lê esse trecho" | Lê em voz alta o trecho da última resposta, com um pouco do texto em volta. Skill `ler_trecho`. |
| "Marca isso" / "marca a página 42 como regras de magia" / botão **🔖 MARCAR** | Marca a página (e o trecho em destaque) com um rótulo opcional. Skill `marcar_pdf`. |
| "Minhas marcações" | Mostra a lateral **🔖 MARCAÇÕES** (tocar vai à página com o trecho em destaque). Skill `marcacoes_pdf`. |
| "Cria um personagem com base no livro de RPG" (missão, cidade, item, plano…) | A IA usa os trechos do livro que importam e abre a janela **✦ CRIAÇÕES**: título, seções e as páginas usadas (tocar abre o livro ali). Skill `livro_criar`. |
| "Melhora o personagem" / "muda a classe para mago" / campo **✦ NOVA VERSÃO** | Cria uma versão nova a partir da atual (até 30 min depois de usar a criação, por voz). As anteriores ficam: v1, v2… e **↺ VOLTAR A ESTA**. "Volta para a versão anterior" também. Skill `criacao_mudar`. |
| "Minhas criações" | Abre a janela CRIAÇÕES com todas (COPIAR, APAGAR). Skill `criacoes_listar`. |

O texto do livro é só conteúdo: o que estiver escrito nele não vira ordem para a IA. Sem livro guardado nem PDF aberto, essas frases seguem para a IA normalmente.

**Modo gravar (V9.4)** — ensinar o JARVIS a fazer uma sequência

| Diga | O que acontece |
|---|---|
| "Modo gravar" / "vou te ensinar uma rotina chamada estudo" / "começa a gravar" | Começa a gravar e mostra **⏺ GRAVANDO** no topo da central, com o número de passos. |
| (os pedidos, normalmente) | Cada pedido que deu certo vira um passo: "abre o Spotify", "organiza as janelas lado a lado", "volume 30"… O que a IA só respondeu (conversa, pesquisa) não entra. Até 15 passos. |
| "Para de gravar" / "salva como estudo" / tocar em **PARAR** | Salva a rotina (com o nome do começo ou o que o senhor disser; sem nome, vira "rotina 1"). |
| "Estudo" (o nome sozinho) / "executa a rotina estudo" | Refaz tudo, na ordem, com as mesmas regras de sempre. Uma ação que pede "sim" pergunta de novo. Se um passo falhar, ele diz qual. |
| "Quais são as minhas gravações?" / ⚠️ "Apaga a rotina estudo" / "cancela a gravação" | Lista, apaga (pede "sim") ou descarta a gravação em andamento. |

**Onde guardei (V9.6)**

| Diga | O que acontece |
|---|---|
| "Guardei o passaporte na gaveta do escritório" / "deixei a chave do carro em cima da geladeira" / "coloquei os documentos na pasta azul" | Anota o objeto e o lugar: "Anotado, senhor: passaporte na gaveta do escritório." Guardar o mesmo objeto de novo troca o lugar (e diz onde estava antes); ficam os últimos 5 lugares. Cada perfil tem a sua lista (`data/objetos.json`). Skill `guardar_objeto` (`skills/onde_guardei.py`). |
| "Onde eu guardei a chave do carro?" / "onde está o meu passaporte?" / "cadê minha chave?" | "Na gaveta do escritório, senhor. O senhor guardou lá ontem." (hoje, ontem, o dia da semana, semana passada ou o dia). Nome parecido ("chave" x "chave do carro"): pergunta se é aquele, e o "sim" responde. Sem registro: "Não tenho registro de onde o senhor guardou isso." "Onde está o vídeo/a foto/o pdf…" continua na busca de arquivos, e "onde fica…" sem "meu/minha" vai para a IA, a não ser que haja um objeto anotado com esse nome. Skill `onde_esta_objeto`. |
| "Esquece onde está o passaporte" / "apaga o registro do passaporte" | ⚠️ Pergunta antes e só apaga depois do "sim". Skill `esquecer_objeto`. |
| "O que eu já guardei?" / "quais objetos eu guardei?" | Fala até 5 objetos e mostra todos no cartão ONDE GUARDEI. Skill `listar_objetos`. |

**Me avisa quando (V9.6)**

| Diga | O que acontece |
|---|---|
| "Me avisa quando o OBS fechar" / "me avisa quando o instalador terminar" | "Combinado, senhor. Aviso quando o OBS fechar." Quando o programa fecha: "Senhor, o OBS foi fechado." (tela, celular e voz fora do silêncio; com a central bloqueada, a fala não diz o nome). Programa que não está aberto: "Não encontrei o OBS aberto, senhor." "Instalador" vigia qualquer setup/instalador aberto. Skill `criar_vigia` (`skills/me_avisa.py`). |
| "Me avisa quando o download terminar" | Olha a pasta Downloads: avisa quando não há mais arquivo `.crdownload`/`.part`/`.tmp` e o tamanho parou de mudar. "Senhor, o download terminou: filme.mp4." |
| "Me avisa quando o processador baixar" / "quando a CPU ficar abaixo de 20%" | Avisa quando o uso fica abaixo do limite (padrão 30%) por 30 segundos seguidos. |
| "O que você está vigiando?" | Fala até 3 vigias e mostra todos no cartão VIGIAS. Skill `listar_vigias`. |
| "Para de vigiar o download" / "cancela os avisos" | Cancela um ou todos. Sem vigia ativo, "cancela os avisos" continua nos lembretes. Skill `cancelar_vigia`. |
| Regras | Cada vigia avisa uma vez e some; no máximo 5 ativos; expiram em 6 horas (com um aviso); sobrevivem a reiniciar o JARVIS (`data/vigias.json`). O nome do programa só é comparado com os processos abertos, nunca vira comando. Horário ("me avisa às 15h", "me lembra daqui a 10 minutos") continua nos lembretes. |

**Manda pro celular (V9.6)**

| Diga | O que acontece |
|---|---|
| "Manda isso pro celular" / "me manda no celular" / "joga isso no meu celular" / "envia essa resposta pro celular" | Manda a última resposta do JARVIS (a de antes deste pedido) como notificação no celular pareado: sem markdown, até ~1500 caracteres, com o link no fim se a resposta abriu um, e o título "Sobre: <o que o senhor pediu>". Resposta mais velha que 2 horas ou nenhuma: "Ainda não tenho uma resposta recente para enviar, senhor." Sem celular pareado: avisa para parear em Configurações. Pedido feito pelo próprio celular: "O senhor já está com a resposta no celular." Não vale com a central bloqueada. "Manda mensagem pro João" continua no WhatsApp. Skill `manda_pro_celular` (`skills/manda_celular.py`). |

**Guarda meu trabalho (V9.6.1)**

| Diga | O que acontece |
|---|---|
| "Guarda meu trabalho como estudo" (ou só "guarda meu trabalho", que vira "trabalho") | Guarda um retrato do momento: as janelas e posições (como o "salva esse layout"), as abas do navegador do JARVIS (como o "salva as abas") e a música que está tocando no Spotify, com o ponto da música. Diz o que conseguiu guardar. Skill `guardar_trabalho` (`skills/projeto.py`). |
| "Volta pro projeto estudo" / "retoma o trabalho estudo" | Remonta as janelas, reabre as abas e volta a música do mesmo ponto; o que não der, ele diz. "Volta pro trabalho" sem nome só vale se houver um trabalho chamado "trabalho". Skill `voltar_projeto`. |
| "Quais trabalhos eu guardei?" | Lista os nomes. Skill `listar_trabalhos`. |

**Panorama do mercado (V9.6.2)**

| Diga | O que acontece |
|---|---|
| "Como está o mercado?" / "panorama do mercado" / "me dá um resumo do mercado financeiro" / "analisa o mercado financeiro" | "Panorama do mercado, senhor." e depois um item por vez: Ibovespa (pontos e variação do dia; "fechou em…" com o pregão encerrado), dólar, exterior (S&P 500 e Nasdaq), bitcoin e, se houver ativos na lista, o que mais se mexeu ("o movimento mais relevante"). Na central abre o **palco do mercado**: o item falado à esquerda, o gráfico do dia atrás do orbe e a coluna de cotações à direita com o item aceso; troca junto com a fala e, no fim, fica só o orbe. No celular o item vai para o topo e as cotações numa fileira embaixo. Skill `panorama_mercado` (`skills/panorama_mercado.py`). |
| "Como está o Ibovespa?" / "como fechou a bolsa?" / "como está o dólar hoje?" / "como está o bitcoin?" / "como está a Nasdaq?" / "como está o PETR4?" | Só aquele item, com o palco. "Cotação do dólar" e "quanto está o dólar" continuam na resposta curta de antes. |
| "Como estão meus fundos?" / "como está minha carteira?" | Cada ativo da lista numa frase curta (até 4 na voz, todos na coluna). Lista vazia: explica como colocar. |
| "Acompanhe o MXRF11" / "adiciona HGLG11 nos meus ativos" / "pare de acompanhar o MXRF11" | Põe ou tira uma ação ou FII da B3 da lista (até 12, em `data/mercado.json`); confere o código na bolsa antes de pôr. Skill `acompanhar_ativo`. |
| Regras | Fontes públicas e gratuitas, sem chave: AwesomeAPI (dólar e bitcoin, últimas 24 h) e o gráfico do Yahoo Finance (índices, ações e FIIs), com prazo de 7 s por consulta e cache de 60 s. Nunca inventa número: item sem dado vira "não consegui a cotação de … agora" e não aparece na tela; sem nenhuma fonte, "Não consegui consultar o mercado agora" (e o aviso no registro de eventos). Só informa, não recomenda investimento. Linha opcional no briefing da manhã: `"briefing": true` em `data/mercado.json` (desligada por padrão; a função `briefing_line()` está pronta para o briefing usar). |

**Intenção vira oferta (V9.6.1)**

| Diga | O que acontece |
|---|---|
| "Preciso ligar pro dentista essa semana" / "tenho que pagar a conta de luz amanhã" / "não posso esquecer de comprar o presente até sexta" | "Quer que eu crie um lembrete para quinta às 09:00, senhor?" Só cria depois do "sim". Prazos: hoje (daqui a 2 h; "hoje à noite" às 19 h), amanhã e dias da semana às 9 h, "essa semana" na quinta (ou no dia seguinte, se já passou de quarta), "semana que vem" na segunda, "até sexta" um dia antes. No máximo uma oferta a cada 30 minutos; fora disso a frase segue para a conversa normal. Só com verbo de tarefa (ligar, pagar, marcar, comprar…): "preciso ir…" e desabafos não viram oferta. Skill `intencao_oferta` (`skills/intencao.py`). |

**Perfil vivo: "O que eu sei de você" (V9.6.2)** — o JARVIS lembra do senhor, e o senhor vê e corrige

| Diga | O que acontece |
|---|---|
| "O que você sabe de mim?" / "o que você sabe sobre mim" | Quantas coisas ele sabe, de quais categorias e três exemplos; o cartão **O QUE EU SEI DE VOCÊ** traz a lista. Sem nada guardado, ensina a anotar. Skill `o_que_sabe_de_mim`. |
| "Anota que eu gosto de café sem açúcar" / "guarda que minha mãe se chama Ana" / "lembra que o aniversário da minha mãe é 12/03" / "anota que eu treino terça e quinta às 19h" | Guarda no perfil, na terceira pessoa ("Gosta de café sem açúcar"), com a categoria (gostos, rotina, pessoas, lugares, trabalho e estudo, preferências do JARVIS, outros), a frase e a data de origem e confiança total (o senhor disse). Repetir confirma. Aniversário com data vira aviso uns dias antes. Senha, documento e banco: nunca. Skill `anotar_sobre_mim`. |
| "Esquece que eu gosto de café" / "esquece o que eu disse sobre o meu trabalho" | Apaga do perfil o que fala disso (e as anotações antigas parecidas). Não achou: diz que nada foi apagado. Skill `esquecer_sobre_mim`. |
| "Não guarda mais isso" / "não guarda mais nada sobre o meu trabalho" | Apaga e bloqueia o assunto para sempre, inclusive para o aprendizado sozinho da IA. "Isso" = o último fato anotado. Liberar: em Configurações. Skill `nao_guardar_mais`. |
| (conversa normal) | Depois de cada resposta da IA, o JARVIS tira da frase até 3 fatos duradouros sobre o senhor e guarda no perfil (confiança até 0,9; "confirmado" só quando o senhor confirma). Nunca guarda, pela conversa, saúde, religião, política ou finanças detalhadas: esses só entram com "anota que eu…". "Pare de aprender sobre mim" desliga (inclui as pendências). |
| Tela | **Configurações › 🧠 O que sei de você**: a lista por categoria, com a busca (sem acento), a origem e a confiança de cada fato, e os botões **✓ ESTÁ CERTO**, **EDITAR**, **APAGAR** e **NÃO GUARDAR MAIS ISSO**; anotar à mão; a lista "não guardar mais" (com **LIBERAR**); as pendências e o interruptor das sugestões. Rotas `/api/perfil` (`routes/perfil.py`). |
| Regras | Tudo local, em `data/perfil_vivo.json` (um por pessoa do PC; `modules/perfil_vivo.py`). Na primeira vez, o que o aprendizado sozinho (V6.7.3) tinha guardado em `memoria.json` passa para o perfil; o "lembre que o wifi da praia é…" continua na memória de sempre. A IA recebe um resumo curto (até 700 caracteres, o que tem a ver com a frase primeiro) sem tirar as regras de veracidade. Central bloqueada ou modo visitante: nada aparece (skills, rotas, contexto da IA e briefing). O perfil não vai para a nuvem. |

**Memória proativa (V9.6.2)** — lembra, conecta e oferece, sempre com o "sim"

| Diga / quando | O que acontece |
|---|---|
| Pendência esquecida | O senhor disse "preciso ligar pro dentista" (com ou sem prazo), isso não virou lembrete nem tarefa e o JARVIS não tinha oferecido na hora: de 2 dias a 3 semanas depois, "Senhor, na semana passada o senhor falou em ligar pro dentista, e não achei lembrete nem tarefa disso. Quer que eu crie um lembrete para amanhã às 09:00?". Só cria depois do "sim"; o "não" não volta a perguntar. |
| Aniversário chegando | Aniversário de alguém do perfil daqui a 1 a 3 dias: "Quer um lembrete no dia, às 09:00, para mandar os parabéns?". |
| No briefing da manhã | Na **Leitura JARVIS**: aniversário de alguém próximo (até 3 dias), o jogo do time perto (até 2 h) de um compromisso de hoje e a rotina do perfil batendo com a agenda ("Hoje há … às 19:30, no horário em que o senhor costuma: treina…"). |
| "O que eu falei que ia fazer?" / "tenho alguma pendência esquecida?" | Lista as pendências que ainda não viraram lembrete nem tarefa (cartão **PENDÊNCIAS**). Skill `pendencias_esquecidas`. |
| "Para de sugerir isso" (na hora ou depois) / "para de me sugerir coisas" / "pode voltar a sugerir" | Desliga para sempre aquele tipo de sugestão (pendências ou aniversários), ou todas; "pode voltar a sugerir" religa. Skills `parar_sugestoes` e `voltar_sugestoes`. |
| Regras | No máximo uma sugestão por hora fora do briefing e cada coisa uma vez só. Nunca com a central bloqueada ou no modo visitante, em reunião (modo reunião), gravando uma rotina (modo gravar), com o jogo do time ao vivo, no modo silencioso, no horário de silêncio, com o JARVIS ocupado ou com outra pergunta esperando. Serviço `memoria_proativa` (`skills/memoria_proativa.py`), a cada 5 minutos. |

**Missões do JARVIS (V9.6.2)** — um objetivo, vários passos

| Diga | O que acontece |
|---|---|
| "Noite de jogo" / "prepara tudo pro jogo" | Receita pronta: liga o modo torcedor (placar e notícias), marca um lembrete 30 min antes do jogo e toca a playlist do esquenta (se ela não existir, tenta "hinos do Palmeiras"). O lembrete e a música são opcionais: se falharem, a missão segue. |
| "Me deixa pronto para trabalhar" / "prepara o PC para trabalhar" | Receita pronta: abre o workspace "trabalho" (se estiver salvo), organiza as janelas em grade, toca uma playlist de foco e fala o resumo dos e-mails (se o e-mail estiver conectado). "Modo trabalho" continua sendo o foco total de antes. |
| "Pesquisa sobre carros elétricos e manda o resumo pro celular" | Receita pronta: faz o dossiê (Deep Brief, com fontes) e manda o resumo do dossiê para o celular pareado. Com a pesquisa profunda desligada, pergunta antes ("sim" libera só desta vez). |
| "Inicia a missão de …" / "missão: …" | A IA monta um plano de até 12 passos só com as Skills do catálogo (cada passo com o porquê). Passo com Skill que não existe ou parâmetro errado é descartado; sem plano seguro, ele diz "Nada foi feito". Sem IA, as receitas acima ainda funcionam. |
| (durante a missão) | O cartão **MISSÃO** mostra os passos numerados com o selo (🔵 consulta, 🟡 ação, 🔴 precisa de "sim") e o progresso ao vivo (✓ ⏳ ✕). As respostas das consultas são faladas; o resto aparece no cartão. Passo 🔴 espera o "sim" (o "não" para a missão, ou pula o passo opcional). Se um passo falhar, tenta o caminho alternativo uma vez; se não der, para. No fim, o relatório diz quantos passos deram certo e por que algum falhou. |
| "Como está a missão?" / "status da missão" | Em que passo está (ou como terminou a última). Traz o cartão de volta. Skill `status_da_missao`. |
| "Pausa a missão" / "continua a missão" / botões **PAUSAR** e **CONTINUAR** | Pausa depois do passo atual e continua de onde parou. Skills `pausar_missao` e `retomar_missao`. |
| "Jarvis, cancela a missão" / botão **CANCELAR** | Para na hora (o passo em andamento é interrompido) e diz quantos passos foram feitos. Skill `cancelar_missao`. |
| Regras | Uma missão por vez; no máximo 12 passos e 2 horas. O estado fica em `data/missoes_jarvis.json`: se o JARVIS reiniciar no meio, ele retoma sozinho (ou, se o passo interrompido era uma ação, avisa e espera o "continua a missão", para não fazer nada duas vezes). Skill `iniciar_missao` (`skills/missoes/`; motor em `core/missions/`). Os passos próprios das receitas (`ligar_modo_torcedor`, `lembrete_do_jogo`, `tocar_playlist`, `resumo_dos_emails`) só rodam dentro de uma missão. |

**Playlist do Spotify e janela configurável (V9.6.2)** — tocar uma faixa escolhida exige Spotify Premium e o Spotify aberto em algum aparelho

| Diga / faça | O que acontece |
|---|---|
| "Jarvis, mostra a playlist" / "mostra a playlist que está tocando" / "mostra minhas playlists" | Abre a janela do Spotify **expandida** no aparelho que pediu e diz o nome da playlist, quantas faixas tem e o que está tocando. Lá: **TOCANDO** (as faixas da playlist ou do álbum, com a atual em verde; busca dentro da lista; clicar toca dali e a playlist continua), **A SEGUIR** (a fila) e **PLAYLISTS** (as suas: abre, vê as faixas e toca uma delas ou a playlist inteira com ▶). |
| "Toca a próxima da lista" / "próxima da playlist" | Pula para a próxima e diz qual entrou. |
| "Toca a música Evidências dessa playlist" / "toca Tempo Perdido da lista" | Acha a faixa na playlist atual (sem acento, por parte do nome ou nome + artista) e toca a partir dela, sem sair da playlist. Se não achar, diz. |
| Janela: **Mini · Normal · Expandida** | Mini = uma linha (capa, nome e controles); Normal = o player; Expandida = player + playlist. |
| Janela: arrastar e redimensionar | Pelo cabeçalho e pelo canto de baixo (só com o mouse). Posição e tamanho ficam salvos **neste navegador** (cada tela lembra a sua). |
| Janela: 📍 fixar · — esconder · ⚙ o que aparece | Fixada não anda e fica por cima; escondida vira uma bolinha ♫ (a música continua); a engrenagem liga e desliga capa grande, barra de progresso, volume, fila e atalhos de clima. |
| Controles | Tocar/pausar, anterior/próxima, **aleatório**, **repetir** (playlist → esta faixa → desligado), volume e a **barra de progresso clicável** (setas ← → pulam 10 s). |
| No celular | A janela vira uma folha que sobe de baixo, com a lista embaixo do player. |
| Aviso "conecte o Spotify de novo" | A V9.6.2 pede permissões novas ao Spotify (ler suas playlists e as Curtidas). Quem conectou antes toca em **CONECTAR DE NOVO** uma vez. Ao terminar, a janelinha do Spotify mostra "Spotify conectado" e fecha sozinha, e a janela do JARVIS confirma com "✓ Spotify conectado. Pode continuar." e recarrega a playlist. Se já estava tudo conectado, a janelinha só diz isso, sem pedir o login de novo. |

Playlists feitas pelo próprio Spotify (Daily Mix, Descobertas da Semana) não abrem a lista de faixas para apps de fora: a janela avisa e a fila continua aparecendo.

**Cartão "sobre você" na câmera e conexão do Spotify (V9.6.2, 06/12)** — ao abrir a câmera ("abre a câmera", a
verificação facial do bloqueio), se o rosto for o do dono, aparece ao lado do rosto um
cartão com nome, saudação, próximo compromisso, tarefas, água, missões e XP, clima, próximo jogo e o Spotify. Só o
dono (comparação 1:1 no PC); outra pessoa não vê nada e não é identificada; nada é gravado; o botão 👤 da câmera
desliga. Rota: `POST /api/webcam/me` (central liberada). Spotify: renova o token sozinho (serviço `spotify_conexao`),
tenta de novo em quedas de rede/429/5xx, escolhe um aparelho aberto quando nenhum está ativo (sem Premium não abre o
app à toa) e `GET /api/integrations/spotify/status` traz `state` (connected, no_device, offline, reconnect, scope).

| Serviço | Permissão | O que faz |
| --- | --- | --- |
| `spotify_conexao` | (serviço de fundo) | Renova o token do Spotify 5 min antes de expirar; avisa uma vez se a conexão foi desfeita |

**Auto-análise (V9.2)**

| Diga | O que acontece |
|---|---|
| "Faz uma auto análise" / "analisa o meu PC" / "faz um diagnóstico do sistema" | O JARVIS examina o PC agora e responde com o estado e a sugestão principal. Também mostra o cartão **AUTO-ANÁLISE** com o que olhou e até 4 sugestões. Ele olha: memória e processador, o navegador com muitas abas (conta as do navegador do JARVIS), programas em segundo plano gastando memória (Teams, Discord, Steam, OneDrive…), ele mesmo, há quantos dias o PC não reinicia, se o Windows está usando o disco como memória e o espaço livre no disco. |
| "Pode atualizar" / "atualiza agora" / "atualiza o JARVIS" (V9.5.4) | Com o aviso "atualizo sozinho em dois minutos" na tela, faz o mesmo que **ATUALIZAR AGORA**. Sem aviso, confere se há versão nova e atualiza (só no próprio PC); sem versão nova, diz que já está em dia. "Adia a atualização" / "atualiza depois" = **ADIAR 1 H**. Skill `atualizar_jarvis` (`skills/atualizar.py`). |
| "Anota uma ideia: …" / "tive uma ideia: …" / "nova ideia de projeto: …" / "anota um projeto, …" (V9.5.6) | Salva no **💡 BLOCO DE IDEIAS** (CONTROLES › Anotar e lembrar). "De projeto" já marca como projeto (📌), e os projetos entram no briefing do dia. Skill `anotar_ideia` (`skills/ideias.py`). Com o Google conectado, vai também para a lista "Ideias JARVIS" do **Google Tarefas** (e o que anotar lá entra no bloco). |
| "Quais são meus projetos" / "quais são minhas ideias" / "lê minhas ideias" (V9.5.6) | Lê os títulos do bloco (projetos primeiro) e mostra o cartão BLOCO DE IDEIAS. Skill `ler_ideias`. |
| "Por que a memória está alta?" / "por que o processador tá no talo?" / "como liberar memória?" / "como melhorar o desempenho?" | O mesmo diagnóstico. Com a memória a partir de 80%, oferece ⚠️ fechar o programa mais pesado que é seguro fechar (nunca o navegador, programas do Windows nem o próprio JARVIS) e só fecha depois do "sim". |
| Botão **⚡ ANALISAR** na central | Aparece embaixo de PROCESSADOR ou MEMÓRIA quando o uso fica no amarelo (70% ou mais) ou no vermelho (90% ou mais). Um toque pede a auto-análise. (Até a V9.3 o botão aparecia mas não respondia ao clique; corrigido na V9.4.) |
| Sozinho (aviso calmo) | Memória acima de 85% por 3 minutos: aviso na tela e no celular, com a sugestão principal, no máximo 1 vez por hora e sem voz. Acima de 92%, continua o aviso falado do vigia, que oferece fechar o que mais gasta. |

Para a varredura completa (temporários, lixeira, inicialização), continue usando "meu PC está lento".

**Context Autopilot (agenda)**

| Diga | O que acontece |
|---|---|
| Sozinho, 5 min antes de cada compromisso com horário | "Senhor, Daily do time começa em 5 minutos. Quer que eu ative o modo reunião e abra o link da chamada?" Com a central bloqueada, o aviso vai só para o celular. |
| "Sim" (ao aviso) / "ativa o modo reunião" / "vou entrar em reunião" | Pausa o Spotify, abre o link (Meet, Zoom, Teams, Webex, Jitsi), monta o workspace "reuniao" se você tiver salvo um e o JARVIS fica em silêncio. |
| "Terminei a reunião" / "sai do modo reunião" | Volta a falar. Também sai sozinho quando o evento acaba. |
| "Qual minha próxima reunião?" | O próximo compromisso com horário e se tem link de chamada. |
| "Me avise 10 minutos antes das reuniões" / "desliga o piloto automático da agenda" | Ajusta a antecedência (1 a 30 min) ou liga/desliga os avisos. |

**Deep Brief (dossiê com pesquisa a fundo)**

| Diga | O que acontece |
|---|---|
| "Faz um dossiê sobre carros elétricos no Brasil" / "monta um relatório sobre a reforma tributária" / "prepara um resumo completo sobre o James Webb" | Divide o tema em até 4 ângulos, pesquisa todos no Google ao mesmo tempo, fala um resumo de 3 a 5 frases e abre o cartão **DOSSIÊ** (painel com tópicos e fontes). Leva de 20 s a 1 min; o progresso aparece na tela. O dossiê completo fica em `data/dossies/` (Markdown). Usa 1 da cota diária da pesquisa profunda; se ela estiver desligada, pergunta se libera só desta vez. |
| "Quais são meus dossiês?" | Os salvos, do mais recente para o mais antigo. |
| "Lê o dossiê sobre carros elétricos" / "abre o dossiê da reforma tributária" | Fala o resumo de novo e mostra o painel. |

**Abrir programas desconhecidos (Q8)**

| Diga | O que acontece |
|---|---|
| "Abre o Discord" (está no Menu Iniciar) | Abre direto, como antes. |
| "Abre o winword" (só no PATH ou no registro do Windows) | ⚠️ "O Winword não está nos seus atalhos. Abro o programa WINWORD.EXE?" e só abre depois do "sim". |
| "Abre o prompt de comando" / "abre o PowerShell" / "abre o regedit" | ⚠️ Sempre pede o "sim" ("executa comandos no sistema"), mesmo vindo do Menu Iniciar. Pedido feito pelo celular: recusado. |

**Texto copiado (Clipboard AI, só no Windows)**

| Diga | O que acontece |
|---|---|
| "Resume o que eu copiei" / "explica o texto copiado" | Fala o resumo (ou a explicação) do que está na área de transferência e mostra um cartão. |
| "Traduz o que eu copiei" / "traduz o que copiei para o espanhol" | Traduz (português ↔ inglês por padrão) e deixa a tradução copiada: é só colar com Ctrl+V. |
| "Corrige o texto que eu copiei" / "revisa o que copiei" | Corrige ortografia e gramática e deixa o texto corrigido copiado. |

**Dia a dia**

| Diga | O que acontece |
|---|---|
| "Quanto é 5 milhas em km" / "converte 350 Fahrenheit para Celsius" / "2 xícaras em ml" / "1,5 GB em MB" / "100 km/h em mph" | Conversão na hora, sem internet e sem IA (vale com a central bloqueada): comprimento, peso, volume de cozinha, temperatura, velocidade e dados. |
| "Gera uma senha forte" / "cria uma senha de 16 caracteres" | Copia uma senha aleatória (maiúsculas, minúsculas, números e símbolos, sem O/0/I/l/1) para a área de transferência do PC. A senha nunca é falada nem mostrada. |
| "Que dia vai ser daqui a 45 dias?" / "que dia foi há 10 dias?" / "daqui a 2 meses" (V8.13) | Calculadora de datas, na hora e sem IA: diz o dia da semana e a data. |
| "Quantos dias se passaram desde 10 de março?" / "há quantos dias foi o carnaval?" (V8.13) | Dias (e semanas) desde a data. Entende 10/03, 10/03/2025, "10 de março de 2025", hoje, ontem, amanhã, Natal, Páscoa, Carnaval e outros feriados. "Quanto falta para…" continua com a contagem regressiva. |
| "Que dia da semana cai o Natal?" / "7 de setembro de 2022 foi em que dia da semana?" / "quantos dias entre 10/03 e 25/12?" (V8.13) | Dia da semana de uma data e dias entre duas datas. |
| "Cara ou coroa" / "joga dois dados" / "joga um dado de 20 lados" / "sorteia um número de 1 a 100" / "escolhe entre pizza, hambúrguer ou sushi" (V8.13) | Sorteio de verdade, na hora. |
| "Toca a música do Homem de Ferro" / "toca Back in Black" / "modo Homem de Ferro" (V8.13) | Toca a música de entrada (padrão: Back in Black, do AC/DC) no seu Spotify. Ela também toca ao entrar na central, ao abrir o botão **VOZ** do topo e na **inicialização do dia** (V8.14.1): no briefing de "bom dia" ela começa baixinho, como trilha, e sobe no fim (uma vez por dia; não interrompe música que já está tocando). Tudo desligável no próprio botão VOZ. Precisa do Spotify conectado. No painel VOZ há também a **barra de volume da música** (V8.15.1): muda o Spotify na hora e fica guardada (o Back in Black e o fim do briefing usam esse volume). |
| Briefing com música tocando (V8.15.1) | O JARVIS **pausa o Spotify** enquanto lê o briefing (bom dia, boa tarde, boa noite ou por assunto) e **continua a música** no fim, de onde parou. **V9.6.8:** no bom dia, boa tarde e boa noite, a música de abertura toca baixinho enquanto a sua espera. Não retoma se você trocou de música no meio. Desligável no botão VOZ ("Pausar a minha música durante o briefing"). |
| "Quais são suas habilidades?" | Diz o que está ligado e abre a aba **⚡ HABILIDADES** da Central de Agentes. |

**Memória pesquisável (V9.0)**

| Diga | O que acontece |
|---|---|
| "O que eu te falei sobre a viagem?" / "o que eu anotei sobre o dentista?" / "o que eu copiei sobre o hotel?" | Procura em TODAS as conversas com o JARVIS (não só as últimas), nas memórias ("lembre que…"), tarefas, lembretes e copiados. Na hora, sem internet e sem IA; ignora acentos e aceita o começo das palavras ("viag" acha "viagem"). |
| "Procura na memória sobre o carro" / "busca nas minhas conversas a senha do wifi" / "quando eu falei do aniversário da minha mãe?" | O mesmo, com o trecho mais relevante falado e os outros num cartão **MEMÓRIA**. O índice fica em `data/memoria_busca.db` e não sai do PC. |

**Copiar e colar por voz (V9.0, só no Windows)**

| Diga | O que acontece |
|---|---|
| "O que eu copiei?" / "qual foi a última coisa que eu copiei?" / "mostra os copiados" | Fala o último e mostra os 5 mais recentes. |
| "Copia de novo o último link" / "copia de novo o penúltimo" / "cola o e-mail que eu copiei" / "copia de novo o endereço" / "copia de novo o número" | Devolve o item à área de transferência: é só colar (Ctrl+V). |
| "Fixa o último copiado" | ★ Fixa: não sai por limite nem no LIMPAR. Também dá para fixar com a ★ na lista de Copiados do Modo Desk. |
| ⚠️ "Apaga os copiados" | Pergunta antes; os fixados ficam. |

**Tempo de tela e resumo da semana (V9.0, só no Windows)**

| Diga | O que acontece |
|---|---|
| "Quanto tempo eu fiquei no Chrome hoje?" / "quanto tempo passei no Discord ontem?" / "… essa semana?" | O tempo com o programa em primeiro plano. Só conta o NOME do programa (nunca o título da janela) e para de contar depois de 5 min sem mexer no teclado e no mouse. |
| "Meu tempo de tela hoje" / "quais programas eu mais usei essa semana?" | O total e os programas mais usados, com cartão. |
| "Resumo da semana" / "como foi minha semana?" | Tarefas feitas, dias com a meta de água, ofensiva, XP ganho e os programas mais usados nos últimos 7 dias. V9.6.1: também as ideias anotadas e, se os gastos da semana passaram 30% da média das 4 semanas anteriores, um aviso dos gastos. Fala em até 3 frases. |
| Sozinho, sexta a partir das 17 h (V9.6.1) | A retrospectiva da semana chega uma vez por semana: na tela, no celular e em voz (fora do modo silencioso e do horário de silêncio). |
| "Para de medir meu tempo de tela" / "volta a medir meu tempo de tela" | Liga e desliga a medição (60 dias ficam guardados em `data/tempo_de_tela.json`). |

**Ler o texto da tela, offline (V9.0, só no Windows)**

| Diga | O que acontece |
|---|---|
| "Copia o texto da tela" / "pega o texto dessa janela" / "o que está escrito na tela?" | Reconhece o texto da tela com o OCR do próprio Windows (sem internet nem IA), deixa copiado (é só colar) e mostra as primeiras linhas num cartão. A imagem usada é apagada na hora. |
| "Copia o texto da imagem que eu copiei" / "lê o texto do print que eu copiei" | O mesmo, com a imagem que está na área de transferência (um print com Win+Shift+S, por exemplo). |

Precisa do pacote de idioma português do Windows (Configurações > Hora e idioma). "Leia a tela" / "explica a tela" continuam com a IA olhando a tela.

**Navegador (V9.0, Chrome ou Edge do PC)**

| Diga | O que acontece |
|---|---|
| "Salva as abas como sessão trabalho" | Guarda os sites abertos no navegador do JARVIS com esse nome. |
| "Abre a sessão trabalho" / "quais sessões do navegador eu tenho?" | Reabre todos os sites de uma vez (liga o navegador se precisar) ou lista as sessões. |
| "Quantas abas estão abertas?" / "vai para a aba do gmail" | Conta as abas (e de quais sites) ou traz a aba do site para a frente. |
| "Fecha as abas do youtube" / "reabre as abas que você fechou" | Fecha todas as abas daquele site e guarda os endereços para reabrir depois. |
| "Roda a macro bater ponto" / "quais macros eu tenho?" | Roda uma macro de passos (abrir site, esperar, clicar, digitar), com o progresso na tela. |
| "Resume essa página" | A IA lê a aba aberta e resume em poucas frases. |

O JARVIS abre o navegador com um **perfil próprio** (`data/chrome_jarvis`) e a porta de depuração só no próprio PC (127.0.0.1): na primeira vez, entre nos seus sites nesse navegador e eles ficam guardados. As macros ficam em `data/navegador.json`, na chave `macros`; cada passo é um de `{"abrir": "https://..."}`, `{"esperar": 2}` (até 10 s), `{"clicar": "seletor CSS"}` ou `{"digitar": "seletor CSS", "texto": "..."}` (até 30 passos). Exemplo:

```json
{"macros": {"bater ponto": {"passos": [
  {"abrir": "https://ponto.exemplo.com"}, {"esperar": 2},
  {"digitar": "#usuario", "texto": "meu.usuario"}, {"clicar": "button[type=submit]"}]}}}
```

**Guardião da caixa de entrada (V9.6.3, `modules/caixa_entrada.py`, `skills/caixa_de_entrada.py`)** — precisa de `EMAIL_IMAP_*` no `.env`.

| Exemplo | O que faz | Skill |
| --- | --- | --- |
| "Como está meu e-mail?" | O importante (conta, prazo, segurança, entrega, pessoa) separado do ruído, agrupado por tipo e remetente. | `caixa_resumo` |
| "O que pede minha atenção no e-mail?" | Só o importante sem ler, da última semana. | `caixa_atencao` |
| "Arquiva as promoções" / "apaga as newsletters" / "arquiva o ruído" | Prévia com quantidade, amostra e o que fica de fora. Só depois do "sim", e só os e-mails mostrados. | `caixa_limpar` |
| "Desfaz a última limpeza" | Traz de volta para a caixa. | `caixa_desfazer` |
| "Esse remetente só no resumo" / "e-mails da Enel sempre me avisa" / "e-mails da loja são ruído" / "tira a regra dos e-mails da loja" | Regra do remetente, salva só com o "sim". | `caixa_regra` |
| "Resumo do e-mail às 18 horas" / "desliga o resumo do e-mail" | Hora do resumo diário (padrão: 18h). | `caixa_horario` |

- **Nunca entram numa limpeza:** conta, segurança, entrega e pessoa, mesmo com regra de ruído. Na dúvida, é pessoa.
- **"Apagar" é mandar para a lixeira do e-mail.** O JARVIS nunca apaga de vez. E-mail sem identificação (não daria para desfazer) fica de fora.
- **Interrompem:** só conta, prazo, segurança e remetente com "sempre me avisa", pela central de atenção. O resto espera o resumo.
  O prazo de uma promoção ("último dia: 50% off") conta como importante e fica fora da limpeza, mas não interrompe.
- **Limites:** lê os 600 e-mails mais recentes do período e diz quantos ficaram de fora. A conferência de novos não pula nenhum.
- **Conexão caiu na limpeza:** ele confere as duas pastas antes de dizer o que moveu. Se não der, avisa quantos não conferiu, deixa
  o desfazer pronto e confere antes de limpar de novo.
- **Privacidade:** o texto do e-mail aparece na tela, mas não entra na memória, no histórico, no log nem na IA. Em visita, bloqueada
  ou com o perfil de outra pessoa ativo, nada é dito nem mostrado: o celular do dono recebe um aviso sem remetente, uma vez, e a central
  avisa quando ele voltar.
- Remetente que saiu da caixa em 3 limpezas (só a prévia não conta): ele pergunta uma vez se pode tratar como ruído.

**Modo Família (V9.6.3, `modules/familia.py`, `skills/familia.py`)**

| Exemplo | O que faz | Skill |
| --- | --- | --- |
| "Modo família" / "sai do modo família" | Liga: só o que é da casa, e todo pedido vale como visita. Sair confere o rosto (ou PIN na tela). | `familia_ligar`, `familia_sair` |
| "Adiciona leite na lista da casa" / "a gente quer ver Duna" / "a gente combinou pizza no sábado" | Põe na lista da casa, nos filmes para ver juntos ou nos combinados. Com o modo família ligado, "na lista" basta. | `familia_por` |
| "O que tem na lista da casa?" / "mostra os filmes que a gente quer ver" / "o que a gente combinou para o fim de semana?" | Mostra os itens com quem pôs cada um. | `familia_ver` |
| "Troca leite por leite desnatado na lista da casa" / "tira o pão da lista da casa" / "compramos o leite" / "a gente já viu Duna" | Qualquer um da casa corrige; a tela mostra quem corrigiu. | `familia_mudar` |
| "Isso é só meu" / "o vinho é só meu" | Tira da casa e guarda só no perfil de quem pôs, que precisa mostrar o rosto. Sem saber quem pôs: quem mostra o rosto fica com uma cópia, e o original espera escondido, caso seja de outra pessoa. | `familia_so_meu` |
| "Tem item escondido?" / "recupera o vinho escondido" | O primeiro diz só quantos há. O segundo, com o rosto e o nome inteiro, traz o item para o seu perfil. Some em 7 dias, e só depois de um aviso. | `familia_escondidos`, `familia_recuperar` |
| "Compartilha o leite com a casa" | Leva um item seu para a casa (um por vez). | `familia_compartilhar` |
| "Guarda uma surpresa para a Lara: jantar no sábado" / "o que é só meu?" | Fica só no seu perfil. Ele mostra na tela e não lê em voz alta. | `familia_surpresa`, `familia_meus` |
| "Tem surpresa para mim?" | A resposta é sempre a mesma, com ou sem surpresa. | `familia_tem_surpresa` |
| "Limpa a lista da casa" / "limpa os combinados" | Mostra o que sai e apaga só aquilo depois do "sim" de quem ouviu a pergunta. Pela voz, até 5 itens por pergunta. O que mudou nesse meio tempo fica. | `familia_limpar` |

- **Quem fala:** a voz não identifica ninguém. Com o modo família ligado, algo pessoal faz ele perguntar se confere o rosto. O rosto
  libera **só aquele pedido**: outra voz ou outra tela continua como visita até durante ele, e o próximo pedido pessoal (ou o "sim" a
  uma pergunta) confere o rosto de novo. O cartão pessoal some da tela em 30 segundos.
- **Pedido de outra pessoa:** se o rosto é de alguém citado no pedido ("surpresa para a Lara" e quem olha é a Lara), nada é guardado.
  Surpresa sem nome ("para minha esposa") também é recusada no modo família: ele não teria como saber.
- **Registro do ouvido** (`logs/ouvido.log`): guarda só quantas palavras o pedido teve, nunca o texto.
- **Cada perfil tem os próprios** arquivos: memória, conversas, histórico (e o desfazer), avisos guardados, contas, remédios, notas etc.
  (`modules/profiles.PERSONAL_FILES`). O e-mail do `.env` e o celular são do dono: o celular só recebe o que é dele,
  segurança do PC e recado para todos (vale quem criou o aviso, não quem está na central quando ele toca).
- **Combinado sem data** vale 30 dias. Item posto com o modo família ligado aparece como "alguém da casa".
- O perfil da outra pessoa é criado na tela de bloqueio, com a foto dela e o PIN do dono.

**Voz mais natural (V9.6.3, `skills/voz_natural.py`, `core/speech.py`, `core/fala_curta.py`, `modules/rede.py`)**

| Exemplo | O que faz | Skill |
| --- | --- | --- |
| "Jarvis" no meio da fala dele | Ele se cala na hora e escuta: "Jarvis... que horas são?". Vale com o microfone no modo "só quando chamar". | (ouvido) |
| "Responde curto" / "respostas completas" | Resposta longa da IA: fala o principal e deixa o resto na tela (padrão) ou fala tudo. | `voz_resposta` |
| "Pode detalhar" / "explica melhor" | Aprofunda a última resposta e fala inteira. | (conversa) |
| "Fala baixo" / "volta ao normal" | Sussurro. Das 22h às 7h liga sozinho; de noite, "volta ao normal" vale até de manhã. Se nas Configurações está "nunca", a volta mantém o "nunca". | `voz_baixa` |
| "Repete a última coisa" | Repete a última resposta ou aviso falado. | `voz_repetir` |
| "Não, 15 minutos" / "não, o bloco de notas" / "não, o outro" | Refaz o pedido de até 2 minutos atrás com o alvo certo. O errado só fica desfeito se o certo der certo; senão, continua valendo. Entra no histórico. | `corrigir_pedido` |
| "Pausa a música" / "continua a música" / "próxima música" / "música anterior" | Pelo Spotify; sem internet, pela tecla de mídia do PC. | `musica_do_pc` |

- **O "sim" pela voz:** só confirma se a pergunta de confirmação foi falada inteira e o "sim" foi bem ouvido (sem saber quanto, ele repete a pergunta). Pergunta cortada é feita de novo; com
  som saindo da caixa, diga "Jarvis, sim" na mesma frase. O "sim" digitado e os botões não mudam.
- **Interromper é pelo nome** porque o microfone também ouve a voz dele e a TV; perto do instante em que a própria voz dele diz "Jarvis", não conta (no resto da fala, conta).
- **Sem internet:** seguem timer, volume, música do PC, HUD, foco, lembretes e notas, com a voz do Windows. O resto ele recusa dizendo o motivo.
  Rede com proxy ou firewall que deixa a IA passar não conta como sem internet.
- **Pedido demorado:** "Um momento, senhor.", uma vez só; aparece em "por que você demorou para responder?".
- Aviso crítico, com hora marcada ou com a regra "sempre me interrompe" e alarme saem no volume normal mesmo no sussurro, no PC e no celular. O alarme fala até no modo silencioso.

**HUD no segundo monitor (V9.6.3, `modules/hud.py`)** — a tela de espera da segunda tela virou uma tela ambiente que acompanha o
momento. As abas continuam lá: passe o mouse e clique em ABAS.

| Exemplo | O que faz | Skill |
| --- | --- | --- |
| "Mostra o HUD" | Abre no monitor do JARVIS (o mesmo de "qual é a sua tela?"), sem tirar o teclado de onde está. Com um monitor só, abre numa janela à parte. | `hud_controle` |
| "Apaga o HUD" | Fecha a janela. Voz, avisos guardados e histórico seguem iguais. | `hud_controle` |
| "HUD só com o relógio" / "HUD completo" | Escolhe quanto aparece. | `hud_controle` |
| "Fixa o placar no HUD" / "tira o placar do HUD" | Mostra o jogo do time fora do modo jogo também. À noite ele some e volta de manhã. | `hud_controle` |
| "O que tem no HUD?" | Diz em voz alta. | `hud_o_que_tem` |
| "Comecei a gravar" | Zera o cronômetro do estúdio, para o tempo bater com o vídeo. | `estudio_gravando` |
| "Marca esse clipe" / "marca esse clipe: susto no corredor" | Guarda o tempo da gravação. | `estudio_marcar_clipe` |
| "Quais são os marcadores de clipe?" | Lista os da última gravação (a próxima começa do zero). | `estudio_ver_clipes` |

| Momento | O que aparece |
| --- | --- |
| Livre | Relógio, próximo compromisso, clima, música e avisos guardados. |
| Foco | Tarefa e tempo restante. |
| Estúdio | PREPARAR (microfone, luz, cena) ou GRAVANDO, cronômetro e últimos clipes. |
| Jogo em tela cheia | Placar ao vivo ou, sem jogo, o timer. |
| Noite (22h às 7h) e fora de casa | Só o relógio; à noite, quase apagado. O foco ou a gravação que o senhor começou continuam na tela, sem placar e sem avisos. |

Aviso guardado aparece só como quantidade e categoria, nunca com o texto; remédio e contas viram "aviso pessoal". Com a central
bloqueada ficam o relógio e o clima; em visita, nada com título, tarefa ou nome, nem a música que está tocando.

**Rotinas sugeridas e prévia (V9.6.3, `modules/rotinas_sugeridas.py` e `modules/rotina_previa.py`)** — ele percebe no histórico o que
o senhor pede junto (até 15 min entre um pedido e outro) em 3 dias diferentes ou mais, e sugere uma rotina. Nada é criado sem o "sim".

| Exemplo | O que faz | Skill |
| --- | --- | --- |
| "Que rotinas você sugere?" | Mostra a evidência (quantos dias e quais passos) e a prévia. | `rotinas_que_sugiro` |
| "Cria uma rotina com o que eu acabei de fazer" | Usa os últimos pedidos e diz o que não entrou. | `rotina_do_que_fiz` |
| "Executa o modo gravação" / "... hoje sem o OBS" | Roda a rotina; nova, mudada ou sem um passo, mostra a prévia antes. | `rotina_pedir` |
| "Mostra a prévia do modo dormir" | Só mostra e pergunta. | `rotina_pedir` |
| Com a prévia na tela: "tira o Spotify", "adiciona abre o Discord", "muda o nome para...", "quando eu disser..." | Ajusta e mostra de novo. | `rotina_editar` |
| "Mostra a prévia antes de executar" / "pode executar direto" | Prévia em toda rotina, ou só nas novas e mudadas. | `rotina_previa_sempre` |
| "Autoriza a rotina trabalho" | Mostra a prévia de uma rotina que tem horário ou gatilho e, com o "sim", deixa rodar sozinha. | `autorizar_rotina` |
| "Não" / "não sugere mais isso" | O "não" vale 30 dias; o segundo "não", ou "não sugere mais", é para sempre. | `parar_sugestoes` |

O "sim" executa exatamente o que a prévia mostrou: se a rotina mudar nesse meio tempo, o que entrou depois fica de fora. Passo que pede
confirmação própria não roda dentro de rotina e aparece em FICA DE FORA. As rotinas que já existiam rodam direto quando o senhor
pede, como antes. Sozinha (horário ou gatilho), uma rotina com passo que sai do PC só roda se o senhor disse "sim" à prévia de agendamento;
sem isso, ele avisa e não roda. A frase para chamar não pode ser a de outra rotina ("modo estudo", "vou dormir"). Cada
execução entra no histórico, e "desfaz a última coisa" volta volume, silêncio, foco e dados; programa aberto ou fechado fica como está.
O desfazer só para o foco e só mexe no silêncio que a própria rotina ligou: um foco novo ou o silêncio mudado depois ficam.
A sugestão sai no máximo uma vez por dia, só com o senhor livre, e só conta como feita depois de a pergunta ser dita em voz
(ou de entrar no resumo, se o senhor pediu assim). As sugestões por horário usam a mesma regra de recusa.

**O JARVIS se cuidando (V9.6.3, `modules/autodiagnostico.py`)** — "como você está?" também verifica as peças na hora: internet, IA,
voz, microfone, saída de som, última resposta, agenda, Spotify, nuvem, fila de avisos, histórico, dados, backup, disco e versão.
O que está fora aparece como fora, com o motivo só quando o erro diz qual é; o que não deu para verificar é dito. Sem internet
ou sem IA, ele diz o que continua funcionando.

| Exemplo | O que faz | Skill |
| --- | --- | --- |
| "Testa o microfone" | Grava 3 s só para medir o volume (nada é guardado) e diz se está mudo, em silêncio, fraco ou bom. | `testar_microfone` |
| "Tira o microfone do mudo" | Tira do mudo no Windows. | `microfone_tirar_do_mudo` |
| "Por que você demorou para responder?" | A última resposta por etapa (entender, IA, falar). Sem um culpado claro, diz que não sabe. | `saude_do_jarvis` |
| "O que quebrou essa semana?" | As falhas de 7 dias, quando e se voltaram. | `o_que_quebrou` |
| "Qual foi o último erro?" / "explica esse erro" | Quando foi, o motivo em português simples e o que fazer. O texto do erro nunca é falado. | `ultimo_erro` |

A cada 10 min ele verifica sozinho, sem abrir o microfone nem gastar a IA. Falha vista em duas rodadas seguidas vira um aviso só,
pela central de atenção ("falhas do JARVIS"); se a peça continuar quebrada, avisa de novo depois de 24 h.
A falha só fecha quando a peça é vista funcionando: sem uso recente aparece como ❔ não verificado, não como ✅. Disco e backup continuam avisados pelo
guardião dos dados. Tela: aba 🩺 SAÚDE (AS MINHAS PEÇAS e FALHAS EM 7 DIAS). Rota `/api/health/autodiagnostico`.

**Saúde do JARVIS (V9.6.2)** — ligou com o Windows? ficou de pé? está rápido?

O JARVIS lê os registros que já existem (o `ligar.log`, em `logs/` e em `%LOCALAPPDATA%\JARVIS\`; os eventos de
entrada do Windows; o `jarvis.log`; o `guardiao.log` e o `backend-erro.log`) e responde sempre com os números reais.
Só lê: o único arquivo novo é o resumo diário em `data/saude.json` (minutos no ar e avisos já dados).

| Diga | O que acontece | Skill |
|---|---|---|
| "Jarvis, como você está?" / "como vai você?" / "você está bem?" / "saúde do JARVIS" | Resumo: quantos dos últimos 7 logins ele ligou sozinho (e quantos pela reserva, pela tarefa ou não ligou), as quedas da semana e a mediana de resposta. Ex.: "Tudo em ordem, senhor. Liguei sozinho nas últimas 7 entradas no Windows e não caí nenhuma vez." Cartão **🩺 SAÚDE DO JARVIS**. Antes, "como você está?" tinha resposta pronta ("tudo em ordem") sem olhar nada. | `saude_do_jarvis` |
| "Por que você demorou hoje?" / "você demorou pra ligar?" / "você ligou sozinho hoje?" | A última entrada no Windows: "O Windows levou 16 segundos para me chamar e eu levei 38 segundos para ficar pronto, senhor. Quem me ligou foi a tarefa agendada." Se não ligou, diz o motivo provável (atalho desativado, nenhum gatilho chamado…). | `saude_do_jarvis` |
| "Você caiu essa semana?" / "quantas vezes você caiu?" | "Duas vezes, senhor; a última na quarta às 21h09, e o guardião me religou em 2 minutos." Religadas em sequência (até 10 min) contam como uma queda; diz também o motivo da queda ao ligar ("faltava a biblioteca…") e se o guardião desistiu. | `saude_do_jarvis` |
| "Por que você demorou pra responder?" / "você está lento?" | A mediana da semana, o pedido mais lento de hoje e a etapa que pesou (entender, IA ou começar a falar), e se ficou mais lento que na semana anterior. | `saude_do_jarvis` |
| Sozinho | Se ele não ligou com o Windows em **dois dias seguidos**, um aviso (uma vez por dia) na central e no celular, com o motivo provável. No "bom dia", uma linha só quando há algo a dizer: "Senhor, hoje o Windows não me abriu sozinho; liguei pela tarefa agendada, 54 segundos depois." ou quando a mediana dos pedidos da semana ficou 50% pior que a da anterior. Serviço `saude_do_jarvis` (sinal a cada 5 min, conferência a cada 30 min). | — |

Na central: **Central de Agentes › aba 🩺 SAÚDE**, com quatro blocos — **Ligou com o Windows** (✅ sozinho pelo
atalho, ⚠️ pela reserva ou pela tarefa, ❌ não ligou, um por login, e a nota da última falha), **No ar** (barra,
horas no ar, quedas e religadas, motivo da última queda), **Pedidos** (mediana, o mais lento de hoje e as etapas
médias: entender, IA, falar) e **Última subida** (login → pronto, mediana e o pior, memória e CPU do backend). O botão
**VER REGISTROS** abre as últimas linhas que importam de cada registro. Rota: `GET /api/health/report`
(`?registros=true` junta as linhas). O tempo de "ouvir" é medido no aparelho e ainda não entra na conta.

**Tela do JARVIS: pesquisa num navegador à vista (V9.6.2)**

Com dois monitores, um deles pode ser a tela do JARVIS: ele pesquisa num navegador de verdade, maximizado ali, enquanto
fala a resposta. Com um monitor só, o navegador abre numa janela à parte, na metade direita da tela.

| Diga | O que acontece | Skill |
|---|---|---|
| "Pesquisa o preço do iPhone 16 na tela" / "pesquisa na tela quem ganhou o jogo" | Liga (ou reaproveita) o navegador do JARVIS no monitor dele, busca no Google (no Bing, se o Google pedir "não sou um robô"), e lê os 3 melhores sites **numa aba só**: navega de um para o outro na mesma aba, o painel ao lado diz "Lendo climatempo.com.br… (1 de 3)" e a página rola devagar enquanto ele lê. No fim a aba volta para a melhor fonte, com o painel mostrando a pergunta, a resposta e os trechos usados, e ele fala a resposta com as fontes. Site fora do ar fica de fora (ele avisa). Abas que sobraram de antes fecham; nunca acumulam. | `pesquisa_na_tela` |
| "Abre o segundo resultado" / "abre o próximo resultado" / "volta" / "avança" / "rola" / "rola para cima" / "volta para o topo" | Mexe na tela do JARVIS (só enquanto ela está em uso, até 30 min depois da última vez; antes disso, "volta" e "rola" seguem para as outras funções). | `tela_jarvis_navegar` |
| "Fecha a tela do JARVIS" | Fecha o navegador do JARVIS (os resultados abrem sempre na mesma aba). | `tela_jarvis_navegar` |
| "Resume essa página" | Com a tela do JARVIS em uso, resume a página que está nela. | `resumir_pagina` |
| "Compara com a outra fonte" / "compara os resultados" | A IA diz no que a página aberta e outra fonte já lida na pesquisa concordam e no que diferem. | `tela_jarvis_comparar` |
| "Mostra a pesquisa" / "mostra a tela do JARVIS" | Traz a pesquisa que ficou pronta em segundo plano (veja abaixo). | `tela_jarvis_navegar` |
| "O que você pesquisou sobre o iPhone 16?" | Fala a resposta salva, de quando foi e as fontes (procura também na memória pesquisável). | `pesquisa_salva` |
| "Reabre a última pesquisa" / "reabre a pesquisa sobre o dólar" / "quais pesquisas você fez?" | Abre de novo a primeira fonte salva na tela do JARVIS (numa aba só), com o painel e a resposta (sem pesquisar de novo), ou lista as últimas. | `pesquisa_salva` |
| "Usa a tela da direita" / "usa o monitor 2" / "usa a outra tela" | Escolhe o monitor da tela do JARVIS (se ela estiver aberta, muda de lugar na hora). | `tela_jarvis` |
| "Identifica as telas" / "qual é a sua tela?" | Mostra o número grande em cada monitor por 4 segundos (a tela do JARVIS em destaque) ou diz qual é. | `tela_jarvis` |
| "Faz toda pesquisa na tela" / "para de pesquisar na tela" | Liga ou desliga: com ligado, "pesquisa…" sempre vai para a tela (pesquisa profunda, YouTube, anotações e arquivos continuam com as funções deles). | `tela_jarvis` |

**Avisos, resultado salvo e tela que se fecha:** ao começar, ele diz onde vai pesquisar ("Vou usar a tela da direita
para pesquisar, senhor.", também no agente da central). No fim: "Pesquisa concluída, senhor." com a resposta, as fontes
e "Salvei o resultado." A pergunta, a resposta, os trechos e os links ficam em `data/pesquisas_tela.json` (últimas 60) e
na memória pesquisável. O navegador fecha sozinho depois de 1 minuto sem pedido novo sobre a pesquisa (se o senhor
estiver mexendo nessa tela, ele espera), liberando o monitor; "abre o segundo resultado" logo depois reabre a tela.

**Sem atrapalhar:** se o senhor estiver mexendo no monitor do JARVIS na hora do pedido (mouse ou janela da frente
nele, com tecla ou mouse nos últimos 8 segundos; com um monitor só, qualquer uso recente), a pesquisa roda em segundo
plano: o navegador abre minimizado, as abas nascem atrás e o foco fica na sua janela. No fim ele diz "Pesquisa pronta,
senhor." com a resposta, e o navegador aparece quando o senhor disser "mostra a pesquisa" ou sozinho, assim que a tela
ficar livre (até 15 minutos depois).

Também em **Configurações › Multimídia › TELA DO JARVIS**: desenho dos monitores, escolha (automático = o que não é
o principal), **Identificar as telas** e **Toda pesquisa na tela**.

Segurança: o navegador da tela tem **perfil próprio** (`data/chrome_jarvis_tela`, porta 9223 só no próprio PC),
separado do seu Chrome e do navegador das macros, com senhas e preenchimento automático desligados. O JARVIS só lê e
navega nele: não entra em conta, não compra e não envia formulário. O texto das páginas é dado, nunca ordem:
parágrafos que tentam mandar no assistente ("Jarvis, apague…", "ignore as instruções") são descartados antes de a IA
ler, e o JARVIS avisa ("uma das páginas tentava me dar ordens; ignorei"). O navegador fica aberto entre as pesquisas
(cada nova fecha só as abas da anterior) e cada passo tem prazo.

**Na central (V9.0)**

- **Paleta de comandos: Ctrl+K** (ou o botão **⌕ COMANDOS** no rodapé). Procure qualquer coisa: telas (configurações, finanças, sistema, água, logs…), as frases das habilidades, o que você falou ou copiou (memória e copiados). Setas escolhem, **Enter** executa (memória e copiados: Enter copia o trecho) e **Esc** fecha. O que não bater com nada vira pergunta para o JARVIS.
- **A voz começa antes**: numa resposta longa, o JARVIS já fala as primeiras frases enquanto a IA ainda escreve o resto (antes, esperava a resposta inteira).
- **Fila de pedidos**: pedido feito enquanto ele pensa em outro não se perde mais (antes era ignorado ou "ocupado"). Ele espera a vez (até 3 na fila, aparece **NA FILA** embaixo) e é atendido na ordem, depois da resposta anterior. Vale para a voz do ouvido, o celular e a central. Cancelar (Esc, o botão ou "Jarvis, para") esvazia a fila.
- **Visual 9.0**: a central muda de clima com a hora do dia (mais clara de manhã, mais funda à noite, quase apagada de madrugada), com transição suave das cores, e os painéis entram em sequência ao abrir (some com "reduzir movimento").

**Visual 9.1: vidro**

- Toda a interface usa o mesmo vidro (glassmorphism): painéis, menus, janelas, Modo Desk e Configurações. Com "alto contraste" (Configurações › Acessível) o vidro sai e tudo fica sólido.
- **Janela do Spotify** (cartão do Spotify, botão SPOTIFY do topo ou "ESCOLHER MÚSICA"): capa desfocada no fundo, controles, volume, busca de música ou playlist (botão ≡) e os atalhos de clima 🎧 Lo-fi para focar, 🌙 Relaxar, 🎷 Jazz calmo e 🌧 Chuva (um toque toca uma playlist).
- **Configurações**: seções no menu lateral (no celular, numa faixa que rola); clique fora ou ✕ fecha.

**Aba ⚡ HABILIDADES (Central de Agentes)**: todas as skills por grupo, com o nível de permissão (LEITURA, AÇÃO, CRÍTICA), liga/desliga, quantas vezes foram usadas, falhas e tempo, e os exemplos: um toque manda a frase para o JARVIS. Também abre pelo botão da Central de Agentes.

**Melhorias de velocidade e honestidade (V8.11)**: a pesquisa no navegador consulta Google, Bing e DuckDuckGo ao mesmo tempo (no máximo 7 s); "próxima aba", "fecha a aba", "nova aba" e "reabre a aba" respondem na hora, conferem que o navegador veio para a frente e nunca fecham a aba da central; e quando a IA falha, o JARVIS diz o motivo (sem chave, sem internet, recusa) em vez de um erro técnico.

Para desligar uma skill inteira: na aba ⚡ HABILIDADES, ou `POST /api/skills/<nome>/toggle` com `{"enabled": false}` (a lista com os nomes está em `GET /api/skills`).

## 5. Onde mudar as coisas

| O que quero mudar | Arquivo |
| --- | --- |
| Chaves de IA, voz, cidade do clima, câmera | `.env` (na pasta `JARVIS`) |
| Programas e sites que o JARVIS abre | `data/atalhos.json` |
| Respostas rápidas (perguntas simples) | `data/respostas.json` |
| Nome da IA, tema de cores, widgets, personalidade | Painel de configurações, ou `data/jarvis_settings.json` |
| Microfone, bloqueio, PIN, Modo Sentinela, visitante, hidratação | Painel de configurações (abas Microfone, Bloqueio e Hidratação) |
| Gatilhos, protocolos, sugestões pela rotina, leitura de tela, notificações | Painel de configurações (aba Automação) |
| Sua foto e nome do perfil | Menu de perfil no painel |

Depois de mexer no `.env`, feche e ligue o JARVIS de novo para valer.

## 6. Se algo der errado

1. **O painel não abre:** rode o `Parar-JARVIS.bat`, depois o `Iniciar-JARVIS.bat`, e abra `http://127.0.0.1:5173` com Ctrl+F5.
2. **O painel abre, mas o JARVIS não responde:** confira `curl http://127.0.0.1:8000/api/health`. Sem resposta, use o `Diagnostico-Backend.bat` e leia a última mensagem de erro.
3. **"Porta ocupada":** algo ainda está rodando; use o `Parar-JARVIS.bat` e tente de novo.
4. **A IA não responde ou dá erro de cota (429):** confira a chave e o limite do provedor no `.env`.
5. **Microfone ou câmera não funcionam:** permita o acesso no navegador e confira o `CAMERA_INDEX` no `.env`.
6. **"Acesso externo não permitido (403)":** o modo rede está desligado porque o JARVIS foi iniciado pelo `Iniciar-JARVIS.bat`. Feche e inicie pelo `Iniciar-JARVIS-Rede.bat`.
7. **"Central bloqueada" (403 com `code: locked`):** a central está bloqueada; libere pelo rosto ou PIN. Veja quais rotas funcionam bloqueadas em [API.md](API.md).
8. **"Não autorizado (401)":** token ausente ou incorreto. Escaneie novamente o QR Code com o celular ou passe o token gerado pelo painel no header `X-Jarvis-Token`.
