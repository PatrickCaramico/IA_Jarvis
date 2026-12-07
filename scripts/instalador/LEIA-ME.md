# Instalador do JARVIS (V9.6.2)

Um único `JARVIS-Instalador-<versão>.exe` que deixa o JARVIS pronto num PC com Windows 10/11, sem administrador e sem
exigir Python, Git ou Node.

## Por que Inno Setup

| Opção | Por que não / por que sim |
|---|---|
| **Inno Setup 6** (escolhido) | Gera um `.exe` só, instala por usuário (`PrivilegesRequired=lowest`), já traz desinstalador, telas em português, e o script (`jarvis.iss`) tem código Pascal para a tela de migração e para guardar os dados ao desinstalar. Gratuito e muito usado. |
| NSIS | Faz o mesmo, mas a linguagem de script é mais crua e as telas próprias dão mais trabalho. |
| Instalador Python empacotado (PyInstaller) | Um `.exe` novo e sem assinatura que se descompacta no TEMP: o McAfee já acusou isso como vírus no JARVIS 8.0 (ver `scripts/desktop/build_exe.ps1`). E não resolve o desinstalador. |

O Python vai junto como o **pacote oficial do python.org publicado no NuGet** (`versoes.json`, conferido pelo sha256):
é um Python completo (com `venv` e `pip`), não precisa do instalador do Python e não aparece em "Aplicativos
instalados". O pacote "embeddable" foi descartado: não tem `venv` nem `pip`.

## O que a instalação faz

1. Copia o código (só o que está commitado, filtrado por `pacote.json`) para `%LOCALAPPDATA%\JARVIS\app` e o Python
   para `%LOCALAPPDATA%\JARVIS\python`. Fora do OneDrive: a subida lenta ao entrar no Windows vinha de lá.
2. `pos_instalacao.py` (com o Python embutido): cria o `backend\venv`, instala as bibliotecas (das rodas do instalador
   ou da internet), garante a interface pronta, grava o `instalacao.json` e o manifesto do código, faz a migração
   pedida, liga com o Windows (os três gatilhos: atalho, "Run" reserva e tarefa agendada) e instala o app com a ilha
   (`desktop\.venv` com o pywebview).
3. Registra o `jarvis://` (botão LIGAR O JARVIS do site) e o Menu Iniciar: **JARVIS** (o app com a ilha),
   **JARVIS no navegador**, **Parar o JARVIS**, **Pasta dos dados** e **Desinstalar**.
4. O desinstalador desliga o JARVIS desta instalação (só os processos do Python dela), tira os gatilhos e pergunta se
   apaga também os dados (padrão: **guardar** `data\` e `.env`).

Registro de tudo: `%LOCALAPPDATA%\JARVIS\instalacao.log`.

## Atualização

A instalação não tem Git (exigir Git de quem só quer usar seria mais uma coisa para instalar e para quebrar). Por isso
o `self_update` passa para `backend/modules/pacote_update.py` quando acha o `instalacao.json`: confere a
`backend/version.py` publicada no `main`, baixa o zip do canal pelo https do GitHub, confere que é o JARVIS e que não é
mais antigo, troca só o código (nunca `data/`, `.env`, cofre, ambientes e interface montada), apaga o código que saiu
da versão nova, guarda o que trocou em `.atualizacao\anterior` e desfaz tudo se falhar no meio. O botão ATUALIZAR, a
atualização automática e o `jarvis://atualizar` funcionam igual. A pasta de desenvolvimento (clone) continua no
`git pull` seguro.

## Gerar o instalador

Requisitos no PC que gera: este repositório, o Python do JARVIS e o [Inno Setup 6](https://jrsoftware.org/isdl.php)
(`winget install JRSoftware.InnoSetup`).

```powershell
backend\venv\Scripts\python.exe scripts\instalador\gerar_instalador.py
```

- `--so-preparar`: só monta `build\instalador` (sem compilar), para conferir o que vai dentro.
- `--com-bibliotecas`: leva as bibliotecas junto (instala sem internet; o `.exe` fica bem maior).
- Saída: `dist-instalador\JARVIS-Instalador-<versão>.exe` (ignorado pelo Git).

O instalador leva o que está **commitado** (`git archive HEAD`). A interface pronta vem do site quando a impressão
digital do código bate (gere a partir do `main` já publicado); senão, o script roda o `npm run build`.

## Teste em máquina limpa (Windows Sandbox)

O Windows Sandbox é um Windows descartável (Windows 10/11 Pro; em "Ativar ou desativar recursos do Windows", marque
"Área Restrita do Windows"). Tudo some ao fechar.

1. Gere o instalador e copie para uma pasta só com ele, por exemplo `C:\JARVIS-teste\JARVIS-Instalador-9.6.1.exe`.
2. Crie `C:\JARVIS-teste\jarvis.wsb` com:

   ```xml
   <Configuration>
     <MappedFolders>
       <MappedFolder><HostFolder>C:\JARVIS-teste</HostFolder><ReadOnly>true</ReadOnly></MappedFolder>
     </MappedFolders>
     <Networking>Enable</Networking>
   </Configuration>
   ```

3. Abra o `jarvis.wsb`. Dentro da Sandbox, confira que **não há Python**: `python --version` deve abrir a Loja ou
   falhar.
4. Rode `C:\Users\WDAGUtilityAccount\Desktop\JARVIS-teste\JARVIS-Instalador-*.exe`. Deve:
   - não pedir administrador;
   - mostrar a tela **Trazer seus dados** vazia (não há JARVIS antigo) e as tarefas com "Ligar o JARVIS junto com o
     Windows" marcada;
   - terminar sem a mensagem de erro (se aparecer, abra `%LOCALAPPDATA%\JARVIS\instalacao.log`).
5. Confira:
   - `%LOCALAPPDATA%\JARVIS\app\backend\venv\Scripts\python.exe`, `...\desktop\.venv\Scripts\pythonw.exe` e
     `...\frontend\dist\index.html` existem;
   - `%LOCALAPPDATA%\JARVIS\app\instalacao.json` tem a versão;
   - Menu Iniciar › JARVIS tem os cinco atalhos;
   - `Get-ScheduledTask -TaskName "JARVIS - ligar ao entrar no Windows"` existe e a pasta Inicializar tem `JARVIS.lnk`.
6. Abra **JARVIS** no Menu Iniciar: aparece a ilha no topo; clicar nela abre a janela grande. Abra de novo o atalho:
   não nasce outra ilha (a janela grande vem para a frente).
7. Na central: o **primeiro uso** aparece. Faça nome e voz; pule o rosto (a Sandbox não tem câmera); cole uma chave
   da Groq de teste (deve dizer "funcionando") e uma inválida (deve recusar sem guardar); em "O que ligar", deixe
   "O app com a ilha"; conclua. Confira que `%LOCALAPPDATA%\JARVIS\app\data\cofre.json` **não** contém a chave.
8. Faça logoff e entre de novo na Sandbox (Iniciar › usuário › Sair não existe na Sandbox: em vez disso, rode
   `Start-ScheduledTask "JARVIS - ligar ao entrar no Windows"` depois de `Parar o JARVIS`). O JARVIS liga e, quando
   responde, abre só a ilha; `ligar.log` em `%LOCALAPPDATA%\JARVIS` diz "abri o app com a ilha". Rode a tarefa de novo:
   o log diz que outro gatilho já abriu.
9. Mude para "Nada" em Configurações › Inicialização, repita o passo 8: nada abre.
10. Desinstale pelo Menu Iniciar e responda **Não** à pergunta dos dados: só `%LOCALAPPDATA%\JARVIS\app\data` (e o
    `.env`, se houver) fica; `jarvis://`, o atalho da Inicialização, a entrada "JARVIS (reserva)" e a tarefa agendada
    somem. Instale de novo: o primeiro uso não aparece de novo se o rosto e a IA já estavam feitos.

### Migração (no PC de quem já usa o JARVIS)

**Não rode no PC de uso sem combinar antes.** O teste: numa Sandbox, copie uma pasta de JARVIS antigo (com `data\` e
`.env` de teste) e rode o instalador; aponte a pasta em **Trazer seus dados**. Depois, `data\migracao.json` na
instalação nova mostra o que foi copiado; a pasta antiga continua igual e ganha `JARVIS-MIGRADO.txt`; arquivos que já
existiam diferentes ficam como `<nome>.instalacao-nova`. A migração também pode rodar sozinha:

```powershell
& "$env:LOCALAPPDATA\JARVIS\app\backend\venv\Scripts\python.exe" "$env:LOCALAPPDATA\JARVIS\app\scripts\instalador\migrar.py" --detectar
```

## Testes automatizados

`backend/tests/test_instalador_962.py` (cofre, primeiro uso, atualização por pacote, migração, pós-instalação, o
script do Inno e "ao entrar no Windows, abrir") e `frontend/tests/primeiroUso962.test.js`.
