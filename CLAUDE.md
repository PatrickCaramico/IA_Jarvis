# CLAUDE.md — JARVIS

Assistente pessoal full-stack: backend Python/FastAPI (`backend/`), central web React/Vite (`frontend/`),
app Windows (`desktop/`), app Android (`mobile/`), ouvido offline Vosk (`scripts/voice_listener.py`).
Roda no Windows do usuário; o CI também é Windows.

## Comandos

```bash
cd backend && ruff check .                                 # lint (configuração em backend/pyproject.toml)
cd backend && python -m pytest -q tests ../scripts/tests   # testes do backend e dos scripts
cd frontend && npm test                                    # testes do frontend
```

Os testes rodam fora do Windows (Linux) desde que as dependências de `backend/requirements.txt` estejam
instaladas (`pycaw` é só do Windows e pode ficar de fora). No PC do usuário, rode com o Python do ambiente do JARVIS
(`backend\venv\Scripts\python.exe -m pytest ...`): o Python do sistema não tem o `icalendar` e 4 testes da agenda
falhavam só por isso. O `tests/conftest.py` redireciona TODOS os arquivos
de `data/` para uma pasta temporária: um módulo novo que grava em `data/` entra na lista `_WRITABLE` dele.

## Convenções do projeto

- Tudo em **português do Brasil**: código comentado, mensagens, logs e commits. Comentário de mudança leva a
  versão na frente (`# V8.11: ...`) e explica o porquê (o que acontecia antes).
- Texto falado pelo JARVIS: curto (1 a 3 frases), sem markdown, sem emoji, tom de mordomo ("senhor"), e nunca
  diz que fez algo que não fez. Erro = calma + próximo passo, sem detalhe técnico na fala (o detalhe vai pro log).
- Cada entrega tem teste em `backend/tests/test_<assunto>_<versão>.py`.
- Versão em `backend/version.py` (+ `frontend/src/utils/version.js`, `CHANGELOG.md`, `test_v422.py`): só
  muda num lançamento, porque a atualização automática (`modules/auto_update.py`) compara esse número.
- Commit e push só no branch de trabalho combinado; PR só quando o usuário pedir.

## Mapa do backend

- `main.py`: log, middleware de segurança (rede, token, bloqueio), CORS, `lifespan` (tarefas de fundo), rotas.
- `core/turns.py`: motor de conversa (`handle_turn`). Ordem: alarme → bloqueio/Sentinela → intents especiais
  → **Skills (caminho rápido)** → `modules/tools.py` (funções locais legadas) → IA.
- `services/llm_orchestrator.py`: IA (Groq, Gemini, OpenAI, Anthropic; modo "auto" com reservas), prazo por
  chamada (`LLM_TIMEOUT_S`) e por turno (`LLM_TURN_BUDGET_S`), function calling das Skills, temperatura baixa
  (`LLM_TEMPERATURE`, V8.12).
- `core/skills/selector.py` (V9.6.6): quais Skills vão para a IA em cada pedido (até 20, pelas palavras da frase contra nome, título, exemplos e descrição). Pedida pelo nome
  e `sempre=True` entram sempre; sem acerto, só as `sempre`. Skill que a IA não acha: ponha em `examples` as palavras que o senhor usa. A OpenAI recusa mais de 128 funções.
- `modules/rota_ia.py` (V9.6.3): rota de cada pedido à IA. Dado pessoal (`privado()`) só vai para o Claude e nunca cai para outra IA;
  o Claude (pago) só entra a pedido; teto em `data/gasto_ia.json`. Pergunta avulsa de skill: use `ask_text`, que classifica sozinha.
- `services/grounding.py` (V8.12): contra alucinação. `needs_fresh_facts` manda pergunta de fato atual para a IA
  com pesquisa no Google; `RULES` (veracidade) entra no `SYSTEM_PROMPT`; a nota do pedido diz "só o que as fontes
  dizem" ou, sem pesquisa, "avise que pode estar desatualizado". Ao mexer no prompt, não tire essas regras.
- `core/speech.py` + `modules/tts.py`: voz (edge-tts em partes, pygame). `core/voice_route.py`: a voz sai no
  aparelho que pediu; também diz se o pedido é remoto (`is_remote()`).
- `core/runtime.py`: WebSockets (`manager.broadcast`, em paralelo e com prazo por aparelho), `track`/`track_service`.
- `modules/atencao.py` (V9.6.3): central de atenção. Todo aviso automático sai por `watchers.deliver_alert(tipo, texto)`
  (ou `speech.announce(texto, tipo)`), nunca por `broadcast({"type": "alert"})` próprio (há teste). Tipo novo entra em
  `CATEGORIAS` com urgência, validade e as palavras da voz.
- `modules/hoje.py` (V9.6.3): cartões da tela Hoje (`/api/hoje`), lidos do HUD, das contas e dos lembretes, já filtrados por visita/família. O menu é
  `frontend/src/utils/menu.js`; botão novo do CONTROLES (`utils/controls.js`) entra nele sozinho (diga o grupo em `GRUPO`; há teste).
- `modules/festas.py` (V9.6.4): tema de Natal e Ano Novo pelas datas da preferência `festas` (pública: só datas). A mesma regra está em `frontend/src/utils/festas.js`, com casos em
  `tests/dados/festas_datas.json`: mudou uma, mude a outra. A tela usa `useFesta` (`<html data-festa>`); enfeite novo vai em `festas.css` e respeita `is-leve`, `is-parada` e movimento reduzido. No bloqueio, nada de texto.
- `modules/ausencia.py` (V9.6.3): quanto tempo o JARVIS ficou sem rodar (PC desligado, suspenso ou ele parado) e o que já foi contado na volta. Resumo automático
  passa por `o_que_perdi.montar(desde, novo)`: cada fato tem uma identidade (`ids`), e só vai para `ausencia.contar` depois de entregue. O "bom dia" curto (padrão) é montado por `briefing._curto`; assunto novo entra lá só se for importante.
- `modules/microfone.py` (V9.6.3): estado de verdade do microfone do PC (vem do ouvido, `scripts/voice_listener.py`, por `/api/voice/mic/*`) e o "falar sem chamar". Só o ouvido abre o microfone no PC:
  o 🎙 de qualquer tela passa por ele (`noPc` no `useSpeechRecognition`; há teste), e nada antes do "Jarvis" é transcrito ou vai para log. Tela nova mostra o `MicStatus.jsx`.
- `modules/fontes.py` (V9.6.3): página Fontes de dados. O estado vem do autodiagnóstico ou do último uso (`servicos.anotar`/`@servicos.anotado("nome")` em quem fala
  com o serviço). Fonte nova: entra em `INFO` com o que usa e o que se perde sem ela, e em `utils/dataSources.js` (`CONSENT`) se precisar conectar.
- `modules/espera_rosto.py` (V9.6.3): diz se a câmera pode ligar para reconhecer (alguém mexendo no PC, espera crescente depois de falha). Tentativa de
  acesso avisa por `seguranca.avisar_celular` (1x por hora) e é contada uma vez por `seguranca.resumo_da_volta`; nunca em voz com a central travada.
- `modules/diario_saude.py` (V9.6.3, Atualização Baymax): check-in, dor e humor, cifrados em `data/humor.json` (`config/cofre.py`). Nada dele vai para IA, log, conversa, nuvem ou voz:
  em `turns.py` a frase `privada()` vai direto para a skill, e texto do pedido que vai para log ou tela passa por `para_registro()`. Skill que lida com dado de saúde leva `sensivel=True`.
  Modo Sintoma: todo sintoma mora em `dores` (sem `tipo` = dor); tipo novo entra em `TIPOS`, e `nivel` e `regioes` podem vir vazios (pergunta pulada).
  Aviso pela conexão ao vivo diz só "releia"; a tela busca em `/api/diario-saude`. Emergência (`emergencia()`) tem texto fixo e expressões iguais em `netlify/nuvem/core.mjs`: mudou um, copie no outro
  (há teste; frases em `tests/dados/emergencia_frases.json`).
  V9.6.5: a pergunta da manhã (`manha`: sono, ontem, confirmar) fica num rascunho em memória e só o "sim" grava (`guardar_manha`), com a fonte de cada campo (`fontes`).
  Com a pergunta aberta, o que não é ordem (`e_pedido`) é resposta ou `repete`: nunca caminho comum. Contar da noite ou do dia é privado sempre (`fala_de_sono`, `fala_do_dia`); "?" só é pergunta se `e_pergunta` disser. Mexeu nesses padrões: rode e aumente o lote `CONTA`/`CONVERSA` de `test_pergunta_manha_965.py`. O que vem antes da vírgula quem resolve é `_miolos`, não mais um nome na lista. Campo sem fonte fica sem: não invente. Check-in aberto por ele é `avulso`: não gasta a pergunta do dia. Sono mora em `days[dia].sono`, nunca em `sono.json`.
- `modules/datas_especiais.py` (V9.6.5): que data especial é o dia (festas, aniversários da memória e as marcadas). Voz e visita usam `geral`; nome de pessoa só na tela do dono (`com_pessoas=True`). Skill de assunto só do dono que não é saúde leva `so_dono=True` (recusa com visita e de fora antes do "sim").
- `modules/calendario.py` (V9.6.5): calendário na tela (`/api/calendario`, `components/Calendario.jsx`, contas em `utils/calendario.js`). Lê por `calendar_hub.periodo` (com passados; diz `em` e `erro`, nunca completa o que não leu).
  Dia fora do que foi lido (`cobre`; na nuvem, `agenda_cobre`) nunca é dito livre: use `leitura`/`notaDoDia`. A nuvem recebe `ate` e `fim` de cada compromisso (de `calendar_hub.periodo`); sem `ate`, nenhum dia é dito livre. As festas da tela são `festasDoAno`, iguais a `datas_especiais.festas_do_ano` (casos em `tests/dados/festas_do_ano.json`: mudou uma, mude a outra).
  Só monta a prévia e o endereço do Google (`preparar`): não grava. Com visita, só `tipo` "festa". Pela nuvem, `daNuvem` usa os 7 dias que o PC mandou.
- `modules/so_no_pc.py` (V9.6.3, mobile): o que só este PC abre (saúde, memória, fontes, câmera, microfone). Vale para rota, skill, preferência e aviso ao vivo; rota nova com esse assunto
  entra em `ROTAS` (há teste que varre todas). Resposta privada vai com `"so_pc": True` no `broadcast`; habilidade daqui pedida no PC marca o turno inteiro (`runtime.marcar_so_neste_pc`) e fica na conversa com `so_pc`: leia a conversa por `session.conversa()`, nunca por `session.history`. Preferência nova é classificada em `PREFS_SO_PC` ou no teste. Memória para fora só por `perfil_vivo.pode_sair` (lista do que pode: `SAI_DAQUI`, e todas as palavras em `modules/palavras_de_fora.py`: a desconhecida pode ser um nome). Passo de rotina novo que abra algo ou fale conteúdo entra em `protocols.SO_PC`. Fala que junta 192/CVV com dado de saúde: para fora só `diario_saude.orientacao`. Preferência com texto livre ou coisas dentro é filtrada em `prefs_para_fora`. Trecho de fundo que chama habilidade roda em `with runtime.turno_proprio()`: a marca acaba com ele. Fala de saúde fora de um pedido leva `privada=True`; o 192 (`diario_saude.e_socorro`) nunca é calado. Na tela, `TELA_REMOTA` (`utils/api.js`) e `SO_NO_PC` (`utils/menu.js`).
- Nuvem e celular (V9.6.3, mobile): operação nova da nuvem entra em `apply` e em `describeOp` (`netlify/nuvem/core.mjs`, há teste) e, se puder não caber, em `_NAO_COUBE` (`modules/cloud_sync.py`): o celular mostra
  o resultado de cada uma. A nuvem nunca manda no PC (`isPcCommand`). Listas, fila do PC e removidos moram num documento só (`estado`): mude por `change`/`mudarEstado`. Quem muda outra chave que outro pedido também muda usa `mudar(store, chave, fn)`, nunca `get` seguido de `set`. Rota que muda algo recebe `chave` (identidade do comando, `frontend/src/utils/chaveDoComando.js`: entra em `MUDA`) e a passa a `change`/`recordOp` por `chaveDe`: a segunda tentativa não vale de novo. Sessão: 30 dias sem usar, na chave do aparelho (`device_access.SESSAO_DIAS`) e no token da nuvem (`TOKEN_DAYS`, com `geracao` para o "sair de todos").
- `modules/celular.py` (V9.6.3, mobile): diz se o aviso do celular notifica ("importante") ou espera o app abrir ("resumo"), junta o mesmo episódio e manda a agenda de lembretes para o próprio Android tocar (`Lembretes.java`).
  Texto de saúde, senha ou documento sai genérico também em lembrete e agenda (`texto_sensivel`, igual a `SENSIVEL` em `core.mjs`; casos em `tests/dados/lembretes_sensiveis.json`: mudou um, mude o outro). Aviso sem categoria só sai inteiro nos tipos de `TIPO_ABERTO`. `para_o_app` diz `ate` quando a lista vale.
  Quem avisa passa `categoria` ao `runtime.notify`; categoria nova que valha notificação ou botão entra em `TAMBEM_IMPORTANTE`/`PEDIR`. O texto só sai inteiro nas categorias de `TEXTO_ABERTO` (há teste que obriga a classificar). A agenda do PC e a da nuvem se juntam no app (`Regras.mesclar`, Java puro, testado por `test_android_regras_963.py`): item só some com prova (`removidos`). A identidade do disparo é `celular.ref`, igual a `refDe` na nuvem. O cursor de avisos do app só anda por `Regras.percorrer`: para no que não pôde aparecer. O app não tem serviço sempre ligado: `NotifyService` é um trabalho periódico de 15 min. Na nuvem, o aviso leva `nivel` e `ref`.
- Estado do PC no celular (V9.6.7): `EstadoPc.java` mede (rede de casa, depois `/api/cloud/pc`) e `Regras.leitura`/`estadoPc` decidem. Recusa (401, 403 `https_required`) prova que o PC está ligado; falta de resposta nunca vira "desligado". Recusa nova do middleware leva `code` no JSON, senão o app não reconhece o PC. Textos em `utils/estadoPc.js`; o prazo de 5 min é o mesmo em `Regras.SEM_SINAL_MIN`, `cloudStatus.js` e `falaDoPc` (`core.mjs`). Estado nunca é notificação.
- Tela Hoje no celular (V9.6.3, mobile): em casa é a mesma `/api/hoje` (com `pc`, só para outro aparelho); pela nuvem, `utils/cloudHoje.js` monta o mesmo formato. Cartão novo entra nos dois, se a nuvem tiver o dado. `/api/hoje` do shim diz de quando é o que veio do PC. Fonte lenta passa por `utils/buscaLenta.js` (espera crescente e prazo; diz a idade em `em`/`velho`). Microfone do navegador: `utils/falaWeb.js`, uma tentativa por toque (a cancelada não abre, não erra e não segura a próxima). "Mais detalhes" usa `session.ultima_curta()`. Mudou aviso, alarme ou microfone do app: refaça `docs/TESTE-CELULAR.md` no aparelho.
- `modules/consumo.py` (V9.6.3): quanto o JARVIS e o PC usam do processador, por parte (`PARTES`). Um vigia só (`system_guard.watch_loop`) mede e avisa: não crie outro.
  Serviço novo entra na conta sozinho pelo nome (`parte_do_servico`); trabalho que abre threads próprias leva `@consumo.conta("parte")`; ali a câmera conta a própria thread e as vivas que não são do Python; programa novo do JARVIS entra em `SCRIPTS` com o caminho dentro do projeto. Não use `psutil.process_iter` com
  tempos em laço: custa de 1 a 5 s de processador (a `foto()` custa 7 ms). Causa de aviso é sempre a medida; sem culpado claro, a frase diz isso. Medida que falhou inteira vem com `pc` None (nunca 0%); na leitura parcial, o autodiagnóstico sem conferir agora diz "só o total".
- `modules/recuperacao.py` (V9.6.3): supervisor de toda tarefa de fundo (`@service` e `runtime.track_service(funcao)`: passe a função, não a chamada). Religa a que cai, trava ou pesa e religa o ouvido.
  Tarefa nova com nome feio entra em `NOMES` (é o que o senhor ouve); a que não pode descansar por peso, em `ESSENCIAIS`. Espera longa de propósito use `asyncio.sleep`, um `Event` ou `wait_for`: outra parada de 15 min conta como travada. Trabalho comprido chama `consumo.batida()` enquanto anda (obrigatório atrás de `asyncio.shield`, que o supervisor não enxerga; `gather` e tarefa filha ele segue sozinho); se passar de 1 h, entra em `TRABALHO_LONGO`.
- `modules/modo_leve.py` (V9.6.3): decide sozinho se o JARVIS deve pesar menos (jogo, gravação, bateria, pico, PC fraco ou pedido). Trabalho pesado de fundo novo
  roda dentro de `async with modo_leve.trabalho("nome", espera) as pode:` (um de cada vez; `"leve"` ou `"jogo"` = pode esperar; `urgente=True` passa na frente) e o laço dorme com `modo_leve.descansar("nome", s)`, que volta em minutos se foi adiado; laço adiável dorme `modo_leve.ritmo(s)`. Segurança, lembrete e
  alarme não passam por ele. Na tela é `html.is-leve` (`utils/lite.js`), só no PC; consulta periódica usa `startPolling`, que já fica mais lenta.
- `frontend/src/utils/slowSpin.js` (V9.6.3): na ilha, toda animação sem fim anda a 10 quadros/s, e escondida (`is-app-hidden`, posta por `Bridge._mark` no `desktop/jarvis_desktop.py`; `_conferir_janela` acerta quando a janela muda por fora do app)
  nada desenha. Antes ela custava 60% de um núcleo parada. Medir a ilha: só numa janela WebView2 (navegador sem janela para de desenhar sozinho e engana).
- Ilha entre telas (V9.6.8): a escolha mora em `desk.json` (`ilha.tela`, `ilha.telas[id]`); `modules/ilha_telas.py` resolve o que vale agora e a janela anda no app (`Bridge.island_config`, por `IslandApp.jsx`). O id do monitor (`id_do_monitor`) é calculado
  igual em `desktop/jarvis_desktop.py` e `skills/workspace/desktop.py` (há teste). Posição da ilha é sempre em pixels reais, dentro de `pixels_reais()`: não use `move`/`resize` do pywebview, que erram com escalas diferentes. O app grava a ilha por `_gravar` (uma por vez) e, logo depois, confere a config que a página trouxe (`_conferir_config`, uma por vez, com `_geracao`: sem resposta, a ilha fica onde está): não use `patch_json` direto. Config da página só vale por `_aplicar_config`, que reconfere sob a trava (arrastando ou gravando, fica para depois); `_mode` e `_hidden` mudam sob `_modo_trava`; o que não deu para gravar é dito na ilha (`_avisar`). O 409 de `/api/desk` recusa só a troca de tela: o resto do pedido é guardado. Escolha de monitor no backend passa por `ilha_telas.escolher` (a rota, por `conferir`); compare monitores com `mesma`, nunca pela tupla; para outro aparelho, `para_fora`. O app se religa só quando `jarvis_desktop.py` muda: não o divida em arquivos.
- `modules/telao.py` (V9.6.8): cartões na segunda tela. Aqui mora o estado e o "pode?" (`impede`, reconferido a cada 3 s; motivo novo entra em `MOTIVOS`). A janela é do app (`abrir_telao`): só existe com cartão à vista, nasce fora da tela e sem poder receber o teclado;
  quem a pede é a página da ilha (`telao` em `/api/desk/island`), e ela só conta como aberta depois que a página dela pergunta (`/api/telao?olhando=<id>`). Evento novo do briefing sai por `briefing_flow._emitir`. A central recebe tudo sempre: `telao` no App só decide se o palco aparece. Tela compartilhada é palpite: títulos, programas e quem usa microfone, câmera ou captura agora (`_em_uso`, no registro do Windows).
  O fundo é o da central: toda regra de fundo de `.hl-root` vale também para `.tl-papel` (há teste que compara tema por tema). Aparência nova da central entra em `telao._APARENCIA` e em `hooks/useTema.js`. A cena (`TelaoCena.jsx`) é a mesma na janela e na prévia das Configurações.
  O briefing nunca parece pedir escolha: nada de assunto como botão na abertura, e só um movimento por cartão (há testes). Cada briefing tem um dono (o que `preparar` devolve): passe-o a `acompanhar` e `terminou`, senão o cancelado derruba o novo. Assunto pessoal nunca vai por extenso (`_sem_pessoal`): aba nova do briefing é pessoal até entrar em `ABAS_ABERTAS` (há teste). Categoria alta ou crítica nova é classificada em `TEXTO_ABERTO` (há teste). `/api/telao` só entrega com o número da janela.
  Forma: `_forma` decide "cheia" ou "canto" (preferência `telao_lugar`) e o app põe a janela em `lugar_do_telao` (mudou a medida do canto, mude em `TelaoPrevia.jsx`). Programa em tela cheia nesse monitor só não conta como jogo se estiver em `VIDEO`.
- `core/briefing_flow.py` (V9.6.8): o briefing emite `briefing_start` duas vezes (na hora, com `preparando`, e de novo com a pauta). Nada pode segurar a leitura: a música roda por fora (`Music`) e só toca enquanto há briefing.
  Pedido novo no meio passa por `chegou_pedido` (de outro aparelho ou de rotina, espera o assunto acabar), a emergência por `socorro` (cala sem anunciar e não volta sozinha), e o `/api/cancel`, por `cancelar`: os dois pausam (`briefing_pausado`), e só `encerrar` ou o fim emitem `briefing_fim`. O que precisa sobreviver ao Cancelar roda com `runtime.manter`, não com `track`. `Medida` anota no log os tempos desde o pedido.
  Todo evento leva o `id` do briefing: o atrasado de um não mexe no outro. Visita que chega no meio encerra (`_com_gente`), e ao voltar ele reconfere a idade dos dados. A música do senhor, se tocava, é guardada (`briefing_music._foto`) e devolvida no fim por `devolver`; sem conseguir guardá-la, a de abertura não entra. Etapa nova da música vai no `Registro` (`morning_music`), sem nome de faixa nem de aparelho; motivo que não é falha entra em `SEM_AVISO`. Música: antes de tocar, pausar ou subir o volume, confira se é a dele (`_e_dela`) e se ninguém desistiu.
  Na tela, quem decide é `utils/briefingEstado.js`. Na segunda tela, só há um dono por vez (`_abrir`), a janela só conta como vista com `na_tela=1`, e falta de resposta não é "feche".
- `modules/modo_gamer.py` (V9.6.3): com o Modo Gamer ligado, `atencao.contexto()` é "gamer" e nada fala nem aparece no PC. Evento novo que
  apareça sozinho na tela entra em `SEGURA`; a notificação do Windows (`notificar`) leva só o nome da categoria.
- Tela de bloqueio (V9.6.3): uma só, `components/LockScreen.jsx` + `PinPad.jsx` + `bloqueio.css`, com as regras puras em `utils/bloqueio.js` (estado do núcleo, o que fazer depois do rosto, quando parar de se mover).
  Bloqueada mostra só relógio, data, clima sem cidade e estado do Jarvis: nada novo entra ali sem o senhor pedir. As rotas que alimentavam os cartões saíram de `_PUBLIC_EXACT` (`modules/access.py`; há teste). Nenhum botão dela abre o microfone. O critério vale no conteúdo: rota pública que tenha algo do dono filtra com `access.is_restricted()` (clima sem cidade, timer sem rótulo, diagnóstico sem detalhe) e tem teste em `test_bloqueio_revisao_963.py`; a Sentinela não monta cartão nem repete a pergunta. Aviso ao vivo de preferência passa por `prefs.evento_publico`, e o ouvido recebe o microfone escolhido na resposta de `/api/voice/mic/ouvido` (não nas preferências públicas). Jeito novo de entrar marca `entradaRef` (`pin`/`lendo` e `fechaTentativa`): é o que decide se um rosto cancelado que confirma depois tranca o PC de novo. Janela por cima usa `usePrendeFoco`. Janela nova do App entra em `fecharJanelas` (bloquear e entrar passam por ela). Teclado, foco e tamanho são testados num Edge de verdade (`tests/bloqueioNavegador963.test.js`, PC de mentira em `tests/navegador/`). Animação sem fim só com `is-parada` desligando depois de `PARADA_MS`.
- Luz do bloqueio (V9.6.8): o brilho do fundo é `--luz` em `bloqueio.css`, e o modo noturno (`is-noite`) só muda ela: nunca um véu por cima do que se lê. Relógio, núcleo e botões são um bloco no centro e cabem sem rolar em 1536x864, 1920x1080 e 1000x620 (há teste). Contraste em `tests/bloqueioClaro968.test.js`.
- Desbloqueio animado (V9.6.8): `components/Desbloqueio.jsx` (no `main.jsx`, porque atravessa a troca de tela) obedece a `animar(fase, intensidade)` de `utils/desbloqueio.js`; quem decide a fase é `faseDaMudanca`, só pelo estado do núcleo: não passe nota do rosto, motivo nem número de dígitos. A central nunca espera por ela (os 34 ms do App são só para os bytes chegarem à placa de vídeo; `requestAnimationFrame` ali trancaria a entrada com a janela escondida). Só CSS com transform e opacity: montar a Hoje trava a página, e um canvas congelaria. A escolha é a `lock_motion` de sempre (forte = Completo, normal = Discreto, leve = Desligado).
- `core/confirm.py`: ações que esperam "sim" (`offer(kind, data)` / `answer(norm)`).
- `modules/access.py` + `modules/sentinel.py`: bloqueio real; rotas não listadas como públicas exigem a central liberada.
  V9.6.8: a sessão vence em `SESSAO_MAX_S` a partir da prova (rosto, PIN ou digital); reabrir (`/api/access/retomar`) e a volta da atualização nunca a renovam. Em outro aparelho, `retomar` exige que o PIN ou a digital tenham entrado NELE (`device_access.entrou`). Passou do tempo fechada, `retomar` bloqueia ali mesmo; com a central parada, quem confere é o serviço `vigiar_prazo`. Tempo de sessão se mede por `_passou` (dois relógios), nunca só por `time.time()`. O motivo da abertura sai só por `access.abertura()` em rota que exige a central liberada, nunca no `snapshot`. Jeito novo de entrar passa por `access.unlock(jeito)`, com nome em `lock_log.METHODS` e em `JEITO` (`utils/session.js`).
- Inicialização (V8.11): `modules/autostart.py` (atalho na Inicialização do Windows → `scripts/ligar_jarvis.py`, sem
  janela), `scripts/guardiao.py` (religa o backend se cair; respeita `logs/iniciando.flag`, que o
  `Iniciar-JARVIS.bat` deixa enquanto liga/atualiza) e a atualização ao abrir a central (`auto_on_open` em
  `/api/system/update/status`, regra em `frontend/src/utils/updateCheck.js`). O `Parar-JARVIS.bat` encerra o
  guardião primeiro. V9.5.2: o `.bat` reinstala as bibliotecas quando o `requirements.txt` muda (hash em
  `venv\.jarvis-req.sha`), o `run_server.py` grava a queda em `logs/backend-erro.log` e, sem resposta, o
  `scripts/socorro_subida.py` lê o motivo e resolve (biblioteca faltando: instala e religa). V9.6.1 (avalanche de
  26/11): só um Iniciar por vez (`logs\iniciar.lock`, um `mkdir` no começo do `.bat`), só um guardião
  (`logs/guardiao.lock`) e religadas contadas para todos em `logs/guardiao.religadas` (3 em 10 min; depois desiste e
  o backend avisa ao voltar). V9.6.8: só é encerrado na porta 8000 o que `ligar_jarvis.e_o_jarvis` reconhecer (linha de comando e pasta); outro programa ali: avisa, espera e não gasta tentativa. Sem resposta mas ainda aberto (`ligar_jarvis.backend_aberto`) é lentidão: espera `SLOW_FOR_S`; a queda do próprio Python fica em `logs/backend-queda.log` (últimas 5 subidas, podado sozinho; tem caminhos com o nome do usuário do Windows: não compartilhe sem revisar). Outro programa na porta 8000 conta como fechado (`dono_da_porta`, pela linha de comando) e vai nomeado para o `guardiao.log`.
  Quem liga processo de subida respeita essas travas. Além do atalho, há o gatilho reserva
  "JARVIS (reserva)" em `HKCU\...\Run` (`ligar_jarvis.py --logon --via run`: só liga se o atalho não ligou e não
  estiver desativado), e o `ligar_jarvis.py` anota tudo também em `%LOCALAPPDATA%\JARVIS\ligar.log`, fora do OneDrive.
  V9.6.2: os gatilhos abrem o `pythonw.exe` do Python instalado (fora do OneDrive; em 02/12 o Windows não abriu os que
  apontavam para o do venv) e há um terceiro, a tarefa agendada "JARVIS - ligar ao entrar no Windows" (`--via tarefa`).
  Nos testes, o `conftest` troca a tarefa e o registro por falsos e manda o `LOCALAPPDATA` para a pasta temporária. Mudou o `.bat`? Mantenha CRLF (há teste) e não use `echo texto%var%> arquivo` (vira `2>`). V9.6.2 (ligar/desligar o PC): só o
  `ligar_jarvis.py --logon` deixa `logs/entrada_windows.json`; o backend (`modules/ligar_desligar.py`) lê, bloqueia a
  central e fala uma vez por entrada. Ao desligar, uma janela invisível do backend recebe `WM_QUERYENDSESSION`, grava
  `logs/desligando.flag` (guardião e ouvido não religam: `ligar_jarvis.pc_desligando()`) e toca o áudio já pronto.
- `core/safe_io.py`: gravação segura (V9.6.3: um temporário por gravação; ler-mudar-gravar de quem recebe mudanças simultâneas vai sob uma trava, como em `prefs.update`); **`read_json`/`write_json`** (cache por data/tamanho, atômico, guarda cópia
  de arquivo corrompido).

## Regras de engenharia (obrigatórias)

1. **Nada bloqueante no event loop.** Rede, disco pesado, PowerShell, câmera: `await asyncio.to_thread(...)`.
   Laços de fundo: `runtime.track_service(...)` com `try/except` e `log.exception`.
2. **Todo I/O externo tem timeout** (HTTP, subprocess, IA). Nada de esperar sem limite.
3. **JSON de `data/`: use `safe_io.read_json` / `safe_io.write_json`**, nunca `Path.write_text` direto.
4. **Falha visível**: `log.exception` (com o stack trace), `event_log.add("error", ...)` quando o usuário deve
   saber, e uma frase honesta para ele. Proibido `except Exception: pass` em caminho de ação.
5. **Segurança**: nada de `shell=True`; argumentos em lista; dados vindos da voz/IA/web nunca viram comando sem
   validação. Ação irreversível sempre passa por confirmação.

## Skills (habilidades plug-and-play) — padrão obrigatório

**Toda habilidade nova é uma Skill em `backend/skills/`.** Não adicione handler novo em `modules/tools.py`,
nem `if` novo em `core/turns.py`, nem rota específica, nem texto de capacidade no `SYSTEM_PROMPT`.
O motor (`backend/core/skills/`) descobre o arquivo sozinho e liga a skill no caminho rápido, na IA
(function calling), no Sentinela (se pública), no "sim" das críticas, no catálogo e nos serviços de fundo.

### Como criar

1. Copie `backend/skills/_template.py` para `backend/skills/<nome>.py` (ou uma pasta `<nome>/__init__.py`
   quando precisar de mais de um arquivo). Arquivos que começam com `_` não são carregados.
2. Declare com o decorador:

```python
from core.skills import Permission, SkillContext, SkillResult, service, skill

@skill(
    name="workspace_layout",                 # minúsculas_com_underscore, único (vira nome de função na IA)
    title="organizar janelas",               # como o JARVIS fala dela ("Não consegui concluir organizar janelas")
    description="Organiza as janelas abertas entre os monitores num layout nomeado.",  # a IA lê isto
    permission=Permission.ACTION,            # READ | ACTION | CRITICAL
    timeout=8,                               # segundos (máx. 120)
    triggers=[r"\b(?:organiza|arruma)\b.*\bjanelas?\s+(?P<layout>lado a lado|foco)\b"],  # regex na frase normalizada
    params={"type": "object",
            "properties": {"layout": {"type": "string", "enum": ["foco", "lado a lado"]}},
            "required": ["layout"]},
    public=False,                            # True = vale com a central bloqueada (só sem dado pessoal)
    examples=["organiza as janelas lado a lado"],   # V9.6.6: também decidem se a IA recebe a skill (selector.py)
    # sempre=True,                          # vai para a IA em TODO pedido: só para o que serve a qualquer conversa
)
async def workspace_layout(ctx: SkillContext, layout: str) -> SkillResult:
    ...
    return SkillResult(speech="Janelas organizadas, senhor.", cards=[...])
```

### Contrato

- Primeiro parâmetro sempre `ctx: SkillContext` (frase, origem, aparelho, `remote`, `ctx.call(...)` para usar
  outra skill, `ctx.broadcast(...)`). Os demais são os `params` (JSON Schema `type: object`).
- Devolve `SkillResult(speech, cards, data, url)`: `speech` curta e pronta para falar; `data` quando a IA deve
  explicar o resultado; `url` abre no aparelho que pediu.
- Gatilhos: regex sobre a frase **normalizada** (minúsculas, sem acentos). Grupos nomeados viram parâmetros.
  Precisam ser específicos (rodam antes das funções legadas). Para extração complexa, use `parse=fn(norm, original)`.
  Se faltar parâmetro obrigatório, a frase segue para a IA.
- Função `async` para I/O assíncrono; função comum (sem `async`) roda numa thread automaticamente.
- Tarefa de fundo: `@service("nome")` numa função `async` com laço e `await asyncio.sleep(...)`; o motor religa
  se ela cair.
- Dados persistentes: `settings.DATA_DIR / "<arquivo>.json"` num atributo `_PATH` do módulo, com
  `safe_io.read_json`/`write_json`, e o caminho entra no `_WRITABLE_SKILLS` do `tests/conftest.py`.
- Grupo na aba ⚡ HABILIDADES: o módulo vira o grupo; dê nome e ícone em `GROUPS` de
  `frontend/src/utils/skillsCatalog.js` (sem isso aparece com o nome do arquivo).
- Cartão na tela: use o cartão genérico `{"type": "skill", "data": {"tag": "TÍTULO", "source": "resumo",
  "rows": [{"label": "...", "value": "..."}]}}` (renderizado por `ReactiveCard.jsx`). Componente próprio só se
  a skill realmente precisar de interação.
- Uma skill pode usar outra com `await ctx.call("nome", ...)` (passa pelas mesmas regras) e oferecer uma ação com
  `confirm.offer("skill", {"name": ..., "args": {...}})` (o "sim" do usuário executa).
- Skill demorada (mais que o prazo do turno da IA, `LLM_TURN_BUDGET_S`) fica com `llm=False` e mostra o progresso
  com `ctx.broadcast({"type": "agent", "agent": ..., "label": ..., "icon": ..., "status": "working|done|error",
  "text": ...})`. Skill que só deve rodar depois de um "sim" vindo de outro código: sem `triggers` e `llm=False`.
- Gatilho que depende do estado do PC (ex.: programa aberto) vai num `parse` rápido e com cache; se não
  reconhecer, devolve `None` para a frase seguir para as funções legadas e a IA.

### Permissões (aplicadas pelo executor, nunca pela IA)

| Nível | Quando usar | O que o motor faz |
|---|---|---|
| `READ` | só consulta, sem efeito colateral | executa direto |
| `ACTION` | efeito local reversível (abrir, mover, tocar) | executa e registra; bloqueado com a central travada |
| `CRITICAL` | irreversível ou sensível (apagar, fechar processo, enviar mensagem) | pergunta antes (`confirm_text`), só executa depois do "sim"; recusa pedido remoto por padrão (`allow_remote`) |

Outras garantias: parâmetros validados contra o schema; prazo (`timeout`); 3 falhas seguidas = 5 min de pausa;
skills não são oferecidas à IA na pesquisa na internet, na rotina nem com imagem da câmera; o usuário liga e
desliga em `/api/skills/{nome}/toggle` (preferência `skills_disabled`).

### Teste obrigatório de cada skill

`backend/tests/test_skill_<nome>.py`, com o fixture `real_skills` (catálogo só com as skills reais, central
liberada) e trocando o que toca o sistema (Windows, psutil, agenda, Spotify) por falsos via `monkeypatch`.
Cobre: frases → skill e parâmetros, frases legadas que NÃO podem ser capturadas, execução feliz, erro e (se
crítica) o fluxo do "sim". Referências: `tests/test_skill_workspace.py` e `tests/test_skills_engine_811.py`.
Atualize também a tabela da skill em `docs/COMANDOS.md` (seção "Skills").

### Ao entregar uma skill, explique

O que ela faz, como o JARVIS a aciona (frases de exemplo e/ou chamada pela IA) e quais arquivos foram
criados/afetados.

## Roadmap combinado (auditoria V8.11)

Feito: Q1 a Q4 (prazo da IA, JSON atômico com cache, broadcast em paralelo, ouvido sem travar com
"Jarvis, para"), Q8 ("abrir" desconhecido ou de sistema só com "sim": `skills/abrir_programa.py`), o motor de
Skills e as skills Workspace (`skills/workspace/`), System Guard (`skills/system_guard.py`), Context Autopilot
(`skills/context_autopilot.py`), Deep Brief (`skills/deep_brief.py`; pesquisa com fontes por chamada via
`llm_orchestrator.ask_web`), Clipboard AI (`skills/clipboard_ai.py`), conversor e senha (`skills/dia_a_dia.py`),
"quais são suas habilidades" (`skills/habilidades.py`), Q5 a Q7 e a aba ⚡ HABILIDADES da Central de Agentes
(`frontend/src/components/SkillsPanel.jsx` + `utils/skillsCatalog.js`).

V9.0: memória pesquisável (`modules/memory_index.py`, SQLite + FTS5, e `skills/memoria_busca.py`), copiados por
voz (`skills/copiados.py`), tempo de tela (`skills/tempo_de_tela.py`), OCR offline (`skills/ocr_tela.py`),
navegador por CDP (`skills/navegador/`), voz que começa antes (`core/early_voice.py` + `speech.speak_after`),
fila de pedidos (`core/turn_queue.py` no backend, `utils/turnQueue.js` na central), paleta Ctrl+K
(`components/CommandPalette.jsx` + `utils/palette.js`) e o clima por hora (`utils/mood.js`, `v9.css`).

V9.1: vidro em toda a interface (`frontend/src/glass.css`: use as variáveis `--g-*` em superfície nova, não
um gradiente próprio), janela do Spotify (`SpotifyWidget.jsx`), Configurações com menu lateral e o Branding Book
3.0 (`docs/branding-book.html`: atualize o capítulo e o histórico a cada lançamento visual).

V9.1.2/V9.2: desempenho da central (vidro pintado nas superfícies fixas — não ponha `backdrop-filter` em algo
que fica sempre na tela; animações só com transform/opacity; `utils/frameWatch.js` + `utils/slowSpin.js` = modo
econômico automático) e a auto-análise do PC (`skills/auto_analise.py`, aviso calmo no `system_guard`).
V9.3: segurança (`skills/seguranca/`: vigia da câmera com `face.look_once`, pendrive, otimização do dia; relatório em
`/api/security/report` + `components/SecurityReport.jsx`). A câmera é única: use `session.auth_lock` para usá-la.
V9.4: bloqueio pessoal — avatar holográfico da foto do rosto (`modules/holo_avatar.py`, `/api/lock/avatar`,
`components/HoloAvatar.jsx`), tecla de acesso (`modules/lock_key.py`; `/api/auth/verify` exige a tecla quando ligada),
widgets do bloqueio por voz com clima animado (`skills/tela_de_bloqueio.py`, `components/WeatherScene.jsx`), foto de
quem erra PIN/teclas (`routes/access.py: snap_attempt`), `skills/analisar_imagem.py` (+ Ctrl+V na central) e o modo
gravar (`skills/modo_gravar.py`, que ouve `core/skills/executor.observe`/`notify`; `turns.py` avisa as frases das
funções legadas). Frontend: `utils/lockExtras.js` e `v94.css`.

Próximos: o roadmap priorizado pelo usuário em 17/12/2026 está em `docs/ROADMAP.md` (Modo Fã → itens do dia a
dia, Fase A primeiro → Modo Foco → demais ideias). Siga essa ordem. Pendências técnicas antigas:
- Skills: Quick Capture com escrita no Google Agenda.
- Estruturais: logs estruturados com latência por etapa, desmontar `handle_turn` em skills, barramento de eventos.
- Migração gradual: ao mexer num handler de `tools.py` ou num bloco de `turns.py`, prefira movê-lo para uma Skill.
