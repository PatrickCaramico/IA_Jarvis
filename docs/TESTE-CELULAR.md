# Teste do app no celular de verdade

Os testes automáticos cobrem as regras (juntar agendas, não repetir, espera depois de falha, segurar para falar). Eles **não**
provam o que depende do Android: bateria, reinício, permissões e microfone. Este roteiro cobre isso. Leva uns 40 minutos, mais as esperas.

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
| 19 | Desconectar | Saia da nuvem ou troque de PC | Os avisos dessa fonte somem da barra e não tocam mais |

Falhou algum? Anote o número, a hora e o que apareceu.
