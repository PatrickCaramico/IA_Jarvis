; V9.6.2: instalador do JARVIS (Inno Setup 6). Gerado por scripts\instalador\gerar_instalador.py, que monta antes a
; pasta de preparo (build\instalador: app\, python\, rodas\). Não compile este arquivo sozinho sem a pasta pronta.
;
; O que ele faz (sem pedir administrador):
;   - instala em %LOCALAPPDATA%\JARVIS (fora do OneDrive: a lentidão ao entrar no Windows vinha de lá);
;   - leva um Python 3.12 completo (python\), cria o ambiente e instala as bibliotecas (pos_instalacao.py);
;   - registra o atalho jarvis:// (botão LIGAR O JARVIS do site), o Menu Iniciar e, se marcado, liga com o Windows
;     pelos três gatilhos (atalho, "Run" reserva e tarefa agendada);
;   - oferece trazer os dados de um JARVIS que já roda em outra pasta (migrar.py: copia, nunca apaga);
;   - o desinstalador desliga o JARVIS, tira os gatilhos e pergunta se apaga também os dados (padrão: guardar).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Preparo
  #define Preparo "..\..\build\instalador"
#endif

[Setup]
AppId={{6E7B2C41-9A3D-4F1E-8C55-3B0A9D2F7E10}
AppName=JARVIS
AppVersion={#AppVersion}
AppVerName=JARVIS {#AppVersion}
AppPublisher=Patrick Caramico
AppPublisherURL=https://projeto-jarvis-ia.netlify.app
DefaultDirName={localappdata}\JARVIS
DisableDirPage=yes
DefaultGroupName=JARVIS
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist-instalador
OutputBaseFilename=JARVIS-Instalador-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=no
UninstallDisplayName=JARVIS
UninstallDisplayIcon={app}\python\pythonw.exe

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "inicializacao"; Description: "Ligar o JARVIS junto com o Windows (recomendado)"
Name: "areadetrabalho"; Description: "Atalho do JARVIS na Área de Trabalho"; Flags: unchecked

[Files]
Source: "{#Preparo}\app\*"; DestDir: "{app}\app"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Preparo}\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Preparo}\rodas\*"; DestDir: "{app}\rodas"; Flags: recursesubdirs createallsubdirs ignoreversion skipifsourcedoesntexist

[Dirs]
Name: "{app}\app\data"; Flags: uninsneveruninstall
Name: "{app}\app\logs"

[Registry]
; O botão LIGAR O JARVIS da central do site (o endereço só escolhe "ligar" ou "atualizar e ligar": ligar_jarvis.py)
Root: HKCU; Subkey: "Software\Classes\jarvis"; ValueType: string; ValueName: ""; ValueData: "URL:JARVIS"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\jarvis"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\jarvis\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\python\pythonw.exe"" ""{app}\app\scripts\ligar_jarvis.py"" --url ""%1"""

[Icons]
; O atalho JARVIS abre o app com a ilha (o mesmo do Gerar-App-Windows.bat; o AppUserModelID casa com o do app, para
; fixar na barra de tarefas). A central no navegador fica no atalho "JARVIS no navegador".
Name: "{autoprograms}\JARVIS\JARVIS"; Filename: "{app}\app\desktop\.venv\Scripts\pythonw.exe"; Parameters: """{app}\app\desktop\jarvis_desktop.py"""; WorkingDir: "{app}\app\desktop"; IconFilename: "{app}\app\desktop\jarvis.ico"; AppUserModelID: "JARVIS.Assistente"; Comment: "JARVIS com a ilha"
Name: "{autoprograms}\JARVIS\JARVIS no navegador"; Filename: "{app}\app\Iniciar-JARVIS.bat"; WorkingDir: "{app}\app"; Flags: runminimized; Comment: "Liga o JARVIS e abre a central no navegador"
Name: "{autoprograms}\JARVIS\Parar o JARVIS"; Filename: "{app}\app\Parar-JARVIS.bat"; WorkingDir: "{app}\app"; Flags: runminimized
Name: "{autoprograms}\JARVIS\Pasta dos dados do JARVIS"; Filename: "{app}\app\data"
Name: "{autoprograms}\JARVIS\Desinstalar o JARVIS"; Filename: "{uninstallexe}"
Name: "{autodesktop}\JARVIS"; Filename: "{app}\app\desktop\.venv\Scripts\pythonw.exe"; Parameters: """{app}\app\desktop\jarvis_desktop.py"""; WorkingDir: "{app}\app\desktop"; IconFilename: "{app}\app\desktop\jarvis.ico"; AppUserModelID: "JARVIS.Assistente"; Tasks: areadetrabalho

[Run]
Filename: "{app}\app\desktop\.venv\Scripts\pythonw.exe"; Parameters: """{app}\app\desktop\jarvis_desktop.py"""; WorkingDir: "{app}\app\desktop"; Description: "Abrir o JARVIS agora (o app com a ilha)"; Flags: postinstall nowait skipifsilent; Check: AppInstalado
Filename: "{app}\app\Iniciar-JARVIS.bat"; WorkingDir: "{app}\app"; Description: "Abrir o JARVIS agora (no navegador)"; Flags: postinstall nowait skipifsilent runminimized; Check: not AppInstalado

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: """{app}\app\scripts\instalador\pos_instalacao.py"" --app ""{app}\app"" --desinstalar"; Flags: runhidden waituntilterminated; RunOnceId: "DesligarJarvis"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app\backend\venv"
Type: filesandordirs; Name: "{app}\app\desktop\.venv"
Type: files; Name: "{app}\app\desktop\jarvis.ico"
Type: filesandordirs; Name: "{app}\app\frontend\dist"
Type: filesandordirs; Name: "{app}\app\logs"
Type: filesandordirs; Name: "{app}\app\.atualizacao"
Type: files; Name: "{app}\app\instalacao.json"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\rodas"
Type: files; Name: "{app}\ligar.log"
Type: files; Name: "{app}\instalacao.log"

[Code]
var
  MigrarPage: TInputDirWizardPage;
  MigrarCheck: TNewCheckBox;
  ApagarDados: Boolean;

{ A pasta de um JARVIS antigo, lida do atalho jarvis:// ou da entrada reserva do Windows (antes de o instalador
  trocar os dois). Vazio se não houver. }
function PastaDoComando(Cmd: String): String;
var
  P: Integer;
begin
  Result := '';
  P := Pos('\scripts\ligar_jarvis.py', Lowercase(Cmd));
  if P = 0 then Exit;
  Result := Copy(Cmd, 1, P - 1);
  if (Length(Result) > 0) and (Result[1] = '"') then Delete(Result, 1, 1);
  P := Pos('" "', Result);
  if P > 0 then Result := Copy(Result, P + 3, Length(Result));
end;

function DetectarAntigo(): String;
var
  Cmd, Pasta: String;
begin
  Result := '';
  if RegQueryStringValue(HKCU, 'Software\Classes\jarvis\shell\open\command', '', Cmd) then begin
    Pasta := PastaDoComando(Cmd);
    if (Pasta <> '') and FileExists(Pasta + '\backend\main.py') and DirExists(Pasta + '\data')
       and (CompareText(Pasta, ExpandConstant('{localappdata}\JARVIS\app')) <> 0) then begin
      Result := Pasta;
      Exit;
    end;
  end;
  if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'JARVIS (reserva)', Cmd) then begin
    Pasta := PastaDoComando(Cmd);
    if (Pasta <> '') and FileExists(Pasta + '\backend\main.py') and DirExists(Pasta + '\data')
       and (CompareText(Pasta, ExpandConstant('{localappdata}\JARVIS\app')) <> 0) then
      Result := Pasta;
  end;
end;

procedure InitializeWizard();
var
  Antigo: String;
begin
  Antigo := DetectarAntigo();
  MigrarPage := CreateInputDirPage(wpSelectTasks,
    'Trazer seus dados', 'Você já usa o JARVIS em outra pasta?',
    'O instalador pode COPIAR rosto, perfis, PIN, preferências, memória, listas, contas conectadas e chaves da ' +
    'pasta antiga (nada é apagado lá; o JARVIS antigo é desligado durante a cópia). As chaves do .env vão para o ' +
    'cofre do Windows.', False, '');
  MigrarPage.Add('Pasta do JARVIS antigo:');
  MigrarPage.Values[0] := Antigo;
  MigrarCheck := TNewCheckBox.Create(MigrarPage);
  MigrarCheck.Parent := MigrarPage.Surface;
  MigrarCheck.Top := MigrarPage.Edits[0].Top + MigrarPage.Edits[0].Height + ScaleY(16);
  MigrarCheck.Width := MigrarPage.SurfaceWidth;
  MigrarCheck.Caption := 'Sim, trazer os dados desta pasta';
  MigrarCheck.Checked := Antigo <> '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  P: String;
begin
  Result := True;
  if (CurPageID = MigrarPage.ID) and MigrarCheck.Checked then begin
    P := RemoveBackslashUnlessRoot(MigrarPage.Values[0]);
    if not (FileExists(P + '\backend\main.py') and DirExists(P + '\data')) then begin
      MsgBox('Não achei um JARVIS nessa pasta (ela precisa ter backend\main.py e data\).', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

{ Instalando por cima de uma versão anterior: desliga o JARVIS desta instalação para o Python ficar livre. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\python\python.exe')) and
     FileExists(ExpandConstant('{app}\app\scripts\instalador\pos_instalacao.py')) then
    Exec(ExpandConstant('{app}\python\python.exe'),
         '"' + ExpandConstant('{app}\app\scripts\instalador\pos_instalacao.py') + '" --app "' +
         ExpandConstant('{app}\app') + '" --parar', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Params: String;
  Code: Integer;
begin
  if CurStep <> ssPostInstall then Exit;
  WizardForm.StatusLabel.Caption := 'Preparando o JARVIS: ambiente Python, bibliotecas e interface. ' +
    'Pode levar alguns minutos (precisa de internet, a menos que o instalador traga as bibliotecas).';
  WizardForm.ProgressGauge.Style := npbstMarquee;
  Params := '"' + ExpandConstant('{app}\app\scripts\instalador\pos_instalacao.py') + '" --app "' +
            ExpandConstant('{app}\app') + '" --rodas "' + ExpandConstant('{app}\rodas') + '"';
  if MigrarCheck.Checked and (Trim(MigrarPage.Values[0]) <> '') then
    Params := Params + ' --migrar-de "' + RemoveBackslashUnlessRoot(MigrarPage.Values[0]) + '"';
  if WizardIsTaskSelected('inicializacao') then
    Params := Params + ' --inicializacao';
  if not Exec(ExpandConstant('{app}\python\python.exe'), Params, ExpandConstant('{app}\app'), SW_HIDE,
              ewWaitUntilTerminated, Code) or (Code <> 0) then
    MsgBox('O JARVIS foi copiado, mas a preparação não terminou (veja ' +
           ExpandConstant('{localappdata}\JARVIS\instalacao.log') + '). Confira a internet e rode o instalador ' +
           'de novo: seus dados não são apagados.', mbError, MB_OK);
  WizardForm.ProgressGauge.Style := npbstNormal;
end;

function AppInstalado(): Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\app\desktop\.venv\Scripts\pythonw.exe'));
end;

{ O Windows não deixa um programa se fixar sozinho na barra de tarefas: a última tela ensina como. }
procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpFinished then
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + #13#10#13#10 +
      'Para fixar o JARVIS na barra de tarefas: abra o app, clique com o botão direito no ícone dele na barra e ' +
      'escolha "Fixar na barra de tarefas". O que abre ao entrar no Windows (nada, a central ou o app com a ' +
      'ilha) se escolhe na central, no primeiro uso ou em Configurações.';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Rec: TFindRec;
  Base: String;
begin
  if CurUninstallStep = usUninstall then
    ApagarDados := MsgBox('Apagar também os seus dados do JARVIS (rosto, perfis, preferências, memória e chaves)?' +
      #13#10#13#10 + 'Escolha "Não" para guardar: uma instalação nova usa de novo.', mbConfirmation,
      MB_YESNO or MB_DEFBUTTON2) = IDYES;
  if CurUninstallStep <> usPostUninstall then Exit;
  Base := ExpandConstant('{app}\app');
  { O código que as atualizações trouxeram depois da instalação também sai; os dados ficam (a menos que pedido). }
  if FindFirst(Base + '\*', Rec) then begin
    try
      repeat
        if (Rec.Name <> '.') and (Rec.Name <> '..') then begin
          if ApagarDados or ((CompareText(Rec.Name, 'data') <> 0) and (CompareText(Rec.Name, '.env') <> 0)) then begin
            if (Rec.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
              DelTree(Base + '\' + Rec.Name, True, True, True)
            else
              DeleteFile(Base + '\' + Rec.Name);
          end;
        end;
      until not FindNext(Rec);
    finally
      FindClose(Rec);
    end;
  end;
  if ApagarDados then begin
    RemoveDir(Base);
    RemoveDir(ExpandConstant('{app}'));
  end;
end;
