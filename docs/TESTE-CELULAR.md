# Teste do app no celular de verdade

Os testes automáticos cobrem as regras (juntar agendas, não repetir, espera depois de falha, segurar para falar). Eles **não**
provam o que depende do Android: bateria, reinício, permissões e microfone. Este roteiro cobre isso. Leva uns 90 minutos, mais as esperas.

Antes: instale o APK novo, abra o app em casa e digite o PIN. Anote o modelo do celular e a versão do Android.

| # | Teste | Como fazer | O certo |
|---|---|---|---|
| 1 | Notificação | Feche o app. No PC, crie um lembrete para daqui a 3 min | Toca na hora, uma vez só |
| 2 | Texto genérico | Com o app fechado, espere um aviso de remédio ou do check-in | A notificação não diz o assunto |
| 3 | Toque no aviso | Toque na notificação | Abre naquele aviso, não na tela inicial |
| 4 | Alarme das duas fontes | Um alarme no PC e um lembrete pelo modo nuvem, com 5 min entre eles | Os dois tocam |
| 5 | Apagar | Agende dois, abra o app, apague um no PC e abra o app de novo | Só o outro toca |
| 6 | Reinício | Agende para daqui a 10 min e reinicie o celular. Não abra o app | Toca na hora |
| 7 | Desligado na hora | Agende para daqui a 5 min, desligue o celular e ligue depois da hora | Toca logo depois de ligar |
| 8 | Modo avião | Agende, abra o app e ligue o modo avião | Toca mesmo sem rede |
| 9 | Falha honesta | Ainda no modo avião, veja Configurações › Acessível | Diz que não conseguiu conferir e que tenta de novo |
| 10 | Bateria | Deixe o app fechado por uma noite. Veja o uso dele na tela de bateria do Android | Uso baixo; o app não aparece como sempre ativo |
| 11 | Dados móveis | Com 4G, abra e feche o app 10 vezes em 2 min. Veja os dados do app antes e depois | Quase não muda |
| 12 | Segurar e soltar | Segure o microfone, fale e solte | Envia ao soltar |
| 13 | Toque rápido | Toque uma vez no microfone | Vibra e mostra OUVINDO; outro toque envia |
| 14 | Interrupção | Segure o microfone e, falando, receba uma ligação | Fecha e não envia nada |
| 15 | Dois dedos | Segure o microfone e toque na tela com outro dedo | Continua ouvindo até soltar o primeiro |
| 16 | Celular deitado | Vire o celular e segure o microfone | A tela não rola nem seleciona texto |
| 17 | Hoje no 4G | Fora do Wi-Fi, abra a tela Hoje | Mostra agenda, contas, lembretes e clima |
| 18 | PC sem sinal | Desligue o PC, espere 10 min e abra pelo 4G | Diz desde quando o PC está sem sinal e de quando são os dados dele |
| 19 | Desconectar | Saia da nuvem ou troque de PC | Os avisos dessa fonte somem da barra e não tocam mais. Os da outra fonte continuam |
| 20 | Legenda | Toque no microfone, com o celular em pé | OUVINDO aparece inteiro acima do botão, e o botão não sai do lugar |
| 21 | Botões | Toque uma vez em cada botão do topo e do rodapé, com o polegar | Todos acertam de primeira (44 px no mínimo) |
| 22 | Tela larga | Celular deitado, dobrável aberto ou tablet em pé (761 a 900 px de largura) | Mesmos botões grandes; segurar o microfone não rola a tela |
| 23 | Permissão, desistindo | Tire a permissão do microfone no Android. Segure o botão, solte quando a pergunta aparecer e permita | Não abre sozinho nem vibra |
| 24 | Permissão, de novo | Logo depois, segure o microfone outra vez e fale | Abre e envia ao soltar |
| 25 | Permissão negada | Tire de novo, toque no microfone e negue | Uma frase só, dizendo para permitir |
| 26 | Meio segundo | Toque curto (menos de 0,4 s) e, depois, segure por mais de 0,4 s | O curto deixa aberto e vibra; o longo envia ao soltar |
| 27 | Mais detalhes | Peça "o que é um buraco negro?" e toque em Mais detalhes. Espere 10 min e veja o botão | Detalha a mesma resposta; depois de 10 min não puxa a antiga |
| 28 | Clima ou contas fora do ar | No 4G, com a tela Hoje aberta, ligue o modo avião por 20 min e volte à tela | Cada cartão diz de quando é, com a data se for de outro dia |
| 29 | Cartões | Toque em cada cartão da tela Hoje | Abre a lista; "Ver tudo" faz o pedido certo |
| 30 | Remédio e senha | Lembretes "tomar remédio" e "senha do cofre" para daqui a 3 min, app fechado | Tocam sem mostrar o texto |
| 31 | Aviso sem rede | Em modo avião, toque numa notificação na barra | Abre uma janela com o mesmo texto |
| 32 | Vencido | PC desligado e celular sem rede na hora de um lembrete. Depois, abra pelo 4G | Aparece como vencido uma vez; aberto, não volta |
| 33 | Foto de segurança | Com o Modo Família ligado no PC, toque num aviso antigo de segurança | Não mostra a foto |
| 34 | Atualizar por cima | Em casa, com o PC ligado, abra o app antigo. Aceite a atualização quando o Android perguntar | Instala sem pedir PIN de novo; Configurações › Acessível › APLICATIVO mostra 9.6.5 |
| 35 | Nada perdido | Depois de atualizar, confira o tamanho do texto, o modo leve e os avisos do app | Tudo como estava |
| 36 | Já em dia | Toque em Atualizar com a 9.6.5 instalada, em casa | Diz que o app já está na versão mais nova |
| 37 | Aviso fixo antigo | Olhe a barra do Android logo depois de abrir a 9.6.5 pela primeira vez | "PC desligado · avisos pela nuvem" some e não volta |
| 38 | Barra fora de casa | Saia do Wi-Fi por 2 horas, com o app fechado | Nenhuma notificação sobre nuvem ou estar fora |
| 39 | Ao abrir fora de casa | Abra pelo 4G e toque no aviso ☁ do topo | Diz se o PC está ligado, a última sincronização e cada pedido: esperando, executado ou falhou |
| 40 | Festa no celular | Entre 24 e 26/12, abra em casa e toque em Desligar tema | O tema some na hora, no celular e no PC |
| 41 | Ajuda para conectar | No PC, diga "como conecto no aplicativo mobile?" e siga os passos com um celular novo (ou removido em Aparelhos) | O código abre o aplicativo, o PC mostra PERMITIR, os passos 3 e 4 só ficam verdes depois de permitir e de fazer um pedido nesse celular |
| 42 | Ajuda pelo celular | Faça a mesma pergunta no aplicativo | Ele diz que o código só aparece no PC e não mostra código nenhum |
| 43 | Aviso com notificação bloqueada | Bloqueie as notificações do JARVIS no Android. No PC, crie um lembrete para daqui a 2 min e espere 20 min. Libere e espere mais 20 min | O aviso aparece uma vez, sem repetir |
| 44 | Comando com rede ruim | No 4G, marque um copo de água e ligue o modo avião no mesmo instante. Volte a rede e marque de novo | A água soma um copo só, e a lista de comandos mostra um |
| 45 | PC ligado | Em casa, com o PC em uso, abra Configurações › Acessível › ESTADO DO PC e toque em Conferir agora | "PC ligado", com a hora de agora. Nenhuma notificação de PC desligado ou de nuvem durante 1 hora |
| 46 | PC desligado | Desligue o PC, espere 10 min e toque em Conferir agora | "PC sem contato recente", com a hora em que ele parou. Nada na barra |
| 47 | PC voltando | Com o app aberto pela nuvem, ligue o PC e espere | O app volta sozinho para a central do PC, sem fechar e abrir |
| 48 | Fora de casa | No 4G, com o PC ligado, toque em Conferir agora | "PC ligado", dizendo que falou com a nuvem há pouco |
| 49 | Troca de rede | Alterne entre Wi-Fi e 4G três vezes | O estado acompanha, sem notificação; as trocas aparecem em Últimas trocas de estado |
| 50 | Sem rede | Em modo avião, com o app aberto pela nuvem, toque em Conferir agora | "PC não confirmado", com a hora da última confirmação |

## Atualizar o app sem perder nada

1. **Saber se há versão nova:** Configurações › Acessível › APLICATIVO mostra a instalada e a que o PC tem. Ao abrir em casa, o app também confere sozinho.
2. **Instalar:** com o PC ligado e o celular no Wi-Fi de casa, abra o app. Ele baixa do PC e o Android pergunta se quer atualizar. Na primeira vez,
   o Android pede para permitir que o JARVIS instale aplicativos.
3. **Se ele não atualizar sozinho:** abra `http://<endereço do PC>:8000/api/mobile` no navegador do celular e baixe o app. Instale **por cima**.
4. **Não desinstale o antigo.** Instalar por cima mantém o login, o PC pareado e as preferências; desinstalar apaga tudo. Se o Android disser que
   o pacote entra em conflito, pare e anote: a assinatura está diferente.

**Calendário (V9.6.5):** no menu do app, toque em Calendário. Em casa, confira um mês com o Google Agenda ao lado. No 4G, ele deve dizer "enviados pelo PC" e a hora. Ainda no 4G, toque num dia do mês que vem: tem de dizer "Não sei deste dia", nunca "Nenhum compromisso" (precisa da nuvem atualizada). Se houver uma viagem de vários dias na agenda, toque no segundo dia: ela tem de aparecer.

**O que sincroniza só ao abrir:** listas, agenda e o resultado do que foi pedido fora de casa. **Com o app fechado**, ele confere os avisos a cada
15 minutos (1 hora poupando bateria), e os lembretes já recebidos tocam na hora pelo próprio Android.

Fora de casa não há atualização do app: nenhuma versão está publicada no GitHub.

Falhou algum? Anote o número, a hora e o que apareceu.

## Câmera do PC: a que distância o rosto deixa de contar

Desde a 9.6.5, rosto que ocupa menos de 8% da largura da imagem conta como "ninguém na frente", e o caminho é o PIN. Pela conta, numa webcam comum
(abertura de uns 70 graus), isso dá perto de **1,3 m**. É conta, não medida: ela muda com a câmera.

1. Bloqueie a central, sente-se no lugar de sempre e deixe reconhecer. Tem de entrar pelo rosto.
2. Bloqueie de novo, afaste-se 30 cm e repita, até ela não achar o rosto e pedir o PIN. Meça da câmera ao rosto.
3. Anote aqui. Distância medida: ______ cm. Câmera: ______. Lugar de sempre: ______ cm.
4. Peça a alguém para passar atrás, mais longe que isso, com a central travada. O relatório de segurança não pode ganhar foto dessa pessoa.

Se o lugar de sempre ficar a menos de 30 cm do limite, diga: baixo o `PERTO_MIN` em `backend/modules/face.py`.
