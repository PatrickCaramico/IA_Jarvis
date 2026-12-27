package com.patrick.jarvis;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * V4.5: avisos do JARVIS no celular.
 *
 * V9.6.3 (mobile): consulta econômica. Antes era um serviço sempre ligado, com uma notificação fixa, perguntando ao PC a cada
 * 30 segundos, também na bateria fraca e nos dados móveis. Agora o Android acorda o app a cada 15 minutos (1 hora poupando
 * bateria ou dados), só com rede; o que tem hora marcada fica agendado no próprio celular (Lembretes).
 * Só o que o PC marca como importante vira notificação; o resto aparece quando o app abre.
 * V6.6: com o PC fora do alcance, consulta o modo nuvem (Netlify) com a chave do PIN da nuvem.
 */
public class NotifyService extends JobService {
    static final String CH_ALERTS = "jarvis_avisos";
    static final String KEY_ENABLED = "notify_enabled";
    static final String KEY_ESTADO = "avisos_estado"; // pc | nuvem | sem
    static final String KEY_QUANDO = "avisos_em"; // última tentativa
    static final String KEY_OK = "avisos_ok_em"; // última que deu certo
    private static final String KEY_PROXIMA = "avisos_proxima";
    static final String KEY_SEGUIDAS = "avisos_falhas_seguidas";
    private static final String KEY_VISTA = "central_vista";
    private static final long AO_ABRIR_MS = 2 * 60_000L;
    private static final int GUARDAR = 20;
    private static final long GUARDAR_MS = 3 * 24 * 60 * 60_000L;
    private static final String KEY_SINCE = "notify_since";
    private static final String KEY_CLOUD_SINCE = "cloud_notify_since";
    private static final String KEY_GUARDADOS = "avisos_guardados";
    private static final String KEY_FALHAS = "avisos_falhas";
    private static final String CHAVE_RECUSADA = "O PC está ligado, mas não aceita mais a chave deste celular. No PC, abra JARVIS no celular e leia o código de novo.";
    private static final int JOB = 45;
    private static final Object TRAVA = new Object();
    /** Guardar o que chegou e trocar de conta não se cruzam: a resposta da conta antiga não entra na nova. */
    private static final Object CONTA = new Object();

    static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences("jarvis", MODE_PRIVATE);
    }

    /** Liga a consulta periódica (se já estiver ligada, não recomeça a contagem). */
    static void start(Context ctx) {
        JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        if (js == null || js.getPendingJob(JOB) != null) return;
        js.schedule(new JobInfo.Builder(JOB, new ComponentName(ctx, NotifyService.class))
                .setPeriodic(Economia.NORMAL_MS)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true) // continua depois de reiniciar o celular
                .build());
    }

    static void stop(Context ctx) {
        JobScheduler js = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        if (js != null) js.cancel(JOB);
        Lembretes.cancelar(ctx);
    }

    static void createChannels(Context ctx) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        NotificationChannel alerts = new NotificationChannel(CH_ALERTS, "Avisos importantes do JARVIS", NotificationManager.IMPORTANCE_HIGH);
        alerts.setDescription("Lembretes, segurança, entregas, contas e problema no PC");
        alerts.enableLights(true);
        alerts.setLightColor(Color.parseColor("#22D3EE"));
        nm.createNotificationChannel(alerts);
        nm.deleteNotificationChannel("jarvis_conexao"); // o "conectado ao PC" fixo na barra não existe mais
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        Context ctx = getApplicationContext();
        new Thread(() -> {
            try {
                SharedPreferences p = prefs(ctx);
                long falta = p.getLong(KEY_PROXIMA, 0) - System.currentTimeMillis();
                // o Android acorda a cada 15 min; poupando, a maioria das vezes volta a dormir sem usar a rede
                if (p.getBoolean(KEY_ENABLED, true) && (falta <= 2 * 60_000L || falta > 5 * 60 * 60_000L)) conferir(ctx, false);
            } finally {
                jobFinished(params, false);
            }
        }, "jarvis-avisos").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return false; // a próxima vez já está marcada
    }

    /** Uma consulta ao abrir o app, fora da tela. Abrir e fechar várias vezes não vira uma consulta por vez. */
    static void conferirAgora(Context ctx) {
        Context app = ctx.getApplicationContext();
        if (!prefs(app).getBoolean(KEY_ENABLED, true)) return;
        new Thread(() -> conferir(app, true), "jarvis-avisos").start();
    }

    static synchronized void aoIniciar(Context ctx) {
        SharedPreferences p = prefs(ctx);
        p.edit().putString(KEY_VISTA, Regras.aoIniciar(p.getString(KEY_VISTA, ""))).apply();
    }

    /** A central ficou à vista (ou saiu): o que chega nesse meio já foi visto nela. */
    static synchronized void central(Context ctx, boolean aberta) {
        SharedPreferences p = prefs(ctx);
        String antes = p.getString(KEY_VISTA, "");
        long agora = System.currentTimeMillis();
        p.edit().putString(KEY_VISTA, aberta ? Regras.abrir(antes, agora) : Regras.fechar(antes, agora)).apply();
    }

    private static void conferir(Context ctx, boolean aoAbrir) {
        synchronized (TRAVA) {
            SharedPreferences prefs = prefs(ctx);
            if (prefs.getString("url", "").isEmpty() && prefs.getString(MainActivity.KEY_CLOUD_TOKEN, "").isEmpty()) {
                prefs.edit().putString(KEY_ESTADO, "sem").putInt(KEY_SEGUIDAS, 0).apply(); // não há a quem perguntar: não é falha
                return;
            }
            if (aoAbrir && !Regras.podeAoAbrir(prefs.getLong(KEY_QUANDO, 0), System.currentTimeMillis(), AO_ABRIR_MS, prefs.getInt(KEY_SEGUIDAS, 0),
                    prefs.getLong(KEY_PROXIMA, 0))) return;
            String estado = "sem";
            EstadoPc.Casa casa = EstadoPc.casa(ctx); // V9.6.7: primeiro mede; recusar também é estar ligado
            try {
                if ("chave".equals(casa.motivo)) sessaoCaiu(ctx, prefs, "pc", CHAVE_RECUSADA);
                else if (casa.respondeu() && consultarPc(ctx, prefs, casa.base)) estado = "pc";
            } catch (Exception e) {
                android.util.Log.w("JARVIS", "o PC respondeu, mas a consulta de avisos falhou", e);
            }
            if ("nada".equals(casa.motivo)) {
                // V9.6.3: o PC pode ter mudado de endereço na Wi-Fi: procura de novo de vez em quando, nunca nos dados móveis
                int falhas = prefs.getInt(KEY_FALHAS, 0) + 1;
                prefs.edit().putInt(KEY_FALHAS, falhas).apply();
                String saved = prefs.getString("url", "");
                if (falhas % 4 == 0 && !saved.isEmpty() && !Economia.estado(ctx).optBoolean("dados")) {
                    Uri u = Uri.parse(saved);
                    String host = PcFinder.find(ctx, u);
                    if (host != null) {
                        prefs.edit().putString("url", PcFinder.withHost(u, host)).apply();
                        casa = EstadoPc.casa(ctx);
                    }
                }
            }
            EstadoPc.concluir(ctx, casa); // antes dos avisos da nuvem: eles dependem de o PC estar ligado
            if ("sem".equals(estado)) {
                try {
                    if (consultarNuvem(ctx, prefs)) estado = "nuvem";
                } catch (Exception ignored) {
                    // sem internet: tenta na próxima vez
                }
            } else {
                prefs.edit().putInt(KEY_FALHAS, 0).apply();
            }
            // falhou: tenta de novo com espera crescente, e a tela continua dizendo quando foi a última que deu certo
            boolean ok = !"sem".equals(estado);
            long agora = System.currentTimeMillis();
            int seguidas = ok ? 0 : prefs.getInt(KEY_SEGUIDAS, 0) + 1;
            SharedPreferences.Editor e = prefs.edit().putString(KEY_ESTADO, estado).putLong(KEY_QUANDO, agora).putInt(KEY_SEGUIDAS, seguidas)
                    .putLong(KEY_PROXIMA, agora + Regras.espera(Economia.intervalo(ctx, prefs), seguidas));
            if (ok) e.putLong(KEY_OK, agora).putString("avisos_fonte", estado);
            e.apply();
        }
    }

    private static boolean consultarPc(Context ctx, SharedPreferences prefs, String base) throws Exception {
        String saved = prefs.getString("url", "");
        if (saved.isEmpty()) return false;
        Uri u = Uri.parse(saved);
        String token = u.getQueryParameter("token");
        if (base.isEmpty() || token == null) return false;
        long since = prefs.getLong(KEY_SINCE, -1);
        HttpURLConnection c = (HttpURLConnection) new URL(base + "/api/mobile/notifications?since=" + since).openConnection();
        c.setConnectTimeout(5000);
        c.setReadTimeout(8000);
        c.setRequestProperty("Accept", "application/json");
        c.setRequestProperty("X-Jarvis-Token", token); // V9.6.3: no cabeçalho; no endereço, a chave ficava nos registros do caminho
        try {  // V6.5.9: o PC registra qual versão do app está instalada (diagnóstico de atualização)
            c.setRequestProperty("X-Jarvis-App", ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0).versionName);
        } catch (Exception ignored) {
        }
        int code = c.getResponseCode();
        if (code != 200) {
            c.disconnect();
            if (code == 401) sessaoCaiu(ctx, prefs, "pc", CHAVE_RECUSADA);
            return false;
        }
        JSONObject json = new JSONObject(ler(c));
        synchronized (CONTA) {
            String agora = prefs.getString("url", "");
            if (agora.isEmpty() || !token.equals(Uri.parse(agora).getQueryParameter("token"))) return false; // trocou de PC no meio
            prefs.edit().remove("sessao_pc").apply();
            long latest = json.optLong("latest", 0);
            // O PC reiniciou (a fila recomeçou do zero): volta a contar dali
            if (since > latest) {
                since = 0;
                prefs.edit().putLong(KEY_SINCE, 0).commit(); // se parar num aviso bloqueado, a próxima consulta também conta dali
            }
            if (receber(ctx, prefs, json, "pc", since, KEY_SINCE)) prefs.edit().putLong(KEY_SINCE, latest).commit();
        }
        return true;
    }

    /** V6.6: avisos do modo nuvem (mesmo formato da fila do PC). */
    private static boolean consultarNuvem(Context ctx, SharedPreferences prefs) throws Exception {
        String token = prefs.getString(MainActivity.KEY_CLOUD_TOKEN, "");
        if (token.isEmpty()) return false;
        long since = prefs.getLong(KEY_CLOUD_SINCE, -1);
        HttpURLConnection c = (HttpURLConnection) new URL("https://" + MainActivity.CLOUD_HOST
                + "/api/cloud/notifications?since=" + since).openConnection();
        c.setConnectTimeout(8000);
        c.setReadTimeout(15000);
        c.setRequestProperty("Accept", "application/json");
        c.setRequestProperty("Authorization", "Bearer " + token);
        int code = c.getResponseCode();
        if (code != 200) {
            c.disconnect();
            if (code == 401 && token.equals(prefs.getString(MainActivity.KEY_CLOUD_TOKEN, ""))) {
                prefs.edit().remove(MainActivity.KEY_CLOUD_TOKEN).apply();
                sessaoCaiu(ctx, prefs, "nuvem", "O acesso pela nuvem venceu. Abra o JARVIS fora de casa e digite o PIN para voltar a receber avisos.");
            }
            return false;
        }
        JSONObject json = new JSONObject(ler(c));
        synchronized (CONTA) {
            String agora = prefs.getString(MainActivity.KEY_CLOUD_TOKEN, "");
            if (agora.isEmpty() || Regras.outraConta(token, agora)) return false; // saiu, ou entrou de novo, no meio
            prefs.edit().remove("sessao_nuvem").apply();
            if (receber(ctx, prefs, json, "nuvem", since, KEY_CLOUD_SINCE)) prefs.edit().putLong(KEY_CLOUD_SINCE, json.optLong("latest", 0)).commit();
        }
        return true;
    }

    private static String ler(HttpURLConnection c) throws Exception {
        StringBuilder sb = new StringBuilder();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), "UTF-8"))) {
            String line;
            while ((line = r.readLine()) != null) sb.append(line);
        } finally {
            c.disconnect();
        }
        return sb.toString();
    }

    /** Falso = parou num aviso que não pôde aparecer (notificações bloqueadas): quem chamou não avança o cursor até o fim. */
    private static boolean receber(Context ctx, SharedPreferences prefs, JSONObject json, String origem, long since, String cursor) {
        String vista = prefs.getString(KEY_VISTA, "");
        JSONArray items = json.optJSONArray("items");
        long[] ids = new long[items == null || since < 0 ? 0 : items.length()];
        for (int i = 0; i < ids.length; i++) ids[i] = items.optJSONObject(i) == null ? 0 : items.optJSONObject(i).optLong("id");
        boolean todos = Regras.percorrer(ids, since, new Regras.Fila() {
            @Override
            public boolean tratar(int i) {
                JSONObject n = items.optJSONObject(i);
                try {
                    return n == null || receberUm(ctx, prefs, n, origem, vista);
                } catch (Exception e) {
                    // um aviso estragado não segura os outros, nem a agenda, nem faz os anteriores tocarem de novo
                    android.util.Log.w("JARVIS", "aviso ignorado", e);
                    return true;
                }
            }

            @Override
            public void andou(long id) {
                prefs.edit().putLong(cursor, id).commit(); // se o app parar no meio, continua do próximo
            }
        });
        try {
            Lembretes.receber(ctx, json, origem);
        } catch (Exception e) {
            android.util.Log.w("JARVIS", "agenda ignorada", e);
        }
        return todos;
    }

    /** Resolvido? Falso só quando era para aparecer e o Android está com as notificações do app bloqueadas. */
    private static boolean receberUm(Context ctx, SharedPreferences prefs, JSONObject n, String origem, String vista) {
        if (!"importante".equals(n.optString("nivel", "importante"))) return true;
        String kind = n.optString("kind", "");
        if ("reminder".equals(kind) && Lembretes.calado(prefs, "lembrete")) return true; // a nuvem não sabe da regra do dono
        String ref = n.optString("ref", "");
        if (!ref.isEmpty() && !Lembretes.reivindicar(prefs, ref)) return true; // já tocou na hora, pelo próprio celular
        long quando = Regras.hora(n.optDouble("ts"), System.currentTimeMillis());
        // só a central do PC mostra o aviso na hora em que ele chega; a da nuvem não
        if ("pc".equals(origem) && (Regras.visto(vista, quando) || MainActivity.mostrandoPc())) return true;
        String chave = n.optString("chave", "");
        boolean mostrou = false;
        try {
            mostrou = mostrar(ctx, origem + "-" + n.optLong("id"), chave.isEmpty() ? origem + n.optLong("id") : chave, n.optString("title", "JARVIS"),
                    n.optString("body", ""), kind, n.optString("photo", ""), n.optJSONObject("pedir"), quando, null, origem);
        } finally {
            if (!mostrou && !ref.isEmpty()) Lembretes.soltar(prefs, ref);
        }
        return mostrou || !bloqueadas(ctx); // recusado só este (texto estragado): segue para o próximo
    }

    /** Uma vez por queda: sem isto os avisos paravam de chegar e ninguém sabia. */
    private static void sessaoCaiu(Context ctx, SharedPreferences prefs, String qual, String texto) {
        if (prefs.getBoolean("sessao_" + qual, false)) return;
        esquecer(ctx, qual);
        boolean viu = MainActivity.mostrando() || mostrar(ctx, "sessao-" + qual, "sessao-" + qual, "JARVIS sem acesso", texto, "system", "", null, System.currentTimeMillis(), null);
        if (viu) prefs.edit().putBoolean("sessao_" + qual, true).apply(); // bloqueado, tenta de novo na próxima consulta
    }

    /** Desconectou: o que o PC (ou a nuvem) tinha deixado no celular sai, junto com as notificações dele na barra. O que veio da
     * outra fonte continua (antes a barra inteira era limpa). */
    static void esquecer(Context ctx, String origem) {
        SharedPreferences p = prefs(ctx);
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        synchronized (CONTA) {
            synchronized (NotifyService.class) {
                JSONArray fica = new JSONArray();
                JSONArray todos = guardados(p);
                for (int i = 0; i < todos.length(); i++) {
                    JSONObject a = todos.optJSONObject(i);
                    if (a == null) continue;
                    java.util.List<String> origens = Lembretes.textos(a.optJSONArray("origens"));
                    if (Regras.sai(a.optString("id"), origens, origem)) {
                        if (nm != null) nm.cancel(a.optString("etiqueta", a.optString("id")), 100);
                        continue;
                    }
                    try {
                        if (a.has("origens")) a.put("origens", new JSONArray(origens));
                    } catch (Exception ignored) {
                    }
                    fica.put(a);
                }
                p.edit().putString(KEY_GUARDADOS, fica.toString()).putLong("pc".equals(origem) ? KEY_SINCE : KEY_CLOUD_SINCE, -1).commit();
            }
            Lembretes.esquecer(ctx, origem);
        }
    }

    /** Pareou (ou entrou na nuvem) de novo: a próxima queda avisa outra vez, e a consulta não espera a pausa das falhas. */
    static void refeito(Context ctx, String origem) {
        prefs(ctx).edit().remove("sessao_" + origem).apply();
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        if (nm != null) nm.cancel("sessao-" + origem, 100);
        respondeu(ctx);
    }

    /** A central abriu: a rede voltou, e as falhas de antes não seguram mais a consulta. */
    static void respondeu(Context ctx) {
        SharedPreferences p = prefs(ctx);
        if (p.getInt(KEY_SEGUIDAS, 0) == 0) return;
        p.edit().putInt(KEY_SEGUIDAS, 0).putInt(KEY_FALHAS, 0).putLong(KEY_PROXIMA, 0).putLong(KEY_QUANDO, 0).apply();
        conferirAgora(ctx);
    }

    private static JSONArray guardados(SharedPreferences p) {
        try {
            return new JSONArray(p.getString(KEY_GUARDADOS, "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    /** O aviso guardado, para a central abrir no item em que se tocou. */
    static JSONObject guardado(Context ctx, String id) {
        JSONArray todos = guardados(prefs(ctx));
        for (int i = 0; i < todos.length(); i++) {
            JSONObject a = todos.optJSONObject(i);
            // tocada dias depois, a notificação antiga diz que expirou (antes o prazo só valia quando chegava outra)
            if (a != null && id.equals(a.optString("id"))) return Regras.naValidade(a.optLong("quando"), System.currentTimeMillis(), GUARDAR_MS) ? a : null;
        }
        return null;
    }

    /** Só o que ainda pode ser tocado na barra: os últimos 20, por 3 dias. */
    private static synchronized void guardar(Context ctx, JSONObject aviso) {
        SharedPreferences p = prefs(ctx);
        JSONArray novo = new JSONArray();
        JSONArray todos = guardados(p);
        for (int i = Math.max(0, todos.length() - GUARDAR + 1); i < todos.length(); i++) {
            JSONObject a = todos.optJSONObject(i);
            if (a != null && Regras.naValidade(a.optLong("quando"), System.currentTimeMillis(), GUARDAR_MS)) novo.put(a);
        }
        p.edit().putString(KEY_GUARDADOS, novo.put(aviso).toString()).apply();
    }

    /** O senhor (ou o Android) bloqueou as notificações do app, ou só o canal dos avisos? */
    private static boolean bloqueadas(Context ctx) {
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        if (nm == null || !nm.areNotificationsEnabled()) return true;
        if (Build.VERSION.SDK_INT < 26) return false;
        NotificationChannel canal = nm.getNotificationChannel(CH_ALERTS);
        return canal != null && canal.getImportance() == NotificationManager.IMPORTANCE_NONE;
    }

    /** Falso = não apareceu (notificações bloqueadas no Android). `origens`: de quem é o lembrete, para sair da barra ao desconectar. */
    static boolean mostrar(Context ctx, String id, String chave, String title, String body, String kind, String photo, JSONObject pedir, long quando,
                           java.util.List<String> origens) {
        return mostrar(ctx, id, chave, title, body, kind, photo, pedir, quando, origens, "");
    }

    /** `origem`: de onde o aviso veio de verdade ("pc" ou "nuvem"); vazio = do próprio celular. */
    private static boolean mostrar(Context ctx, String id, String chave, String title, String body, String kind, String photo, JSONObject pedir, long quando,
                           java.util.List<String> origens, String origem) {
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        if (nm == null || bloqueadas(ctx)) return false;
        boolean intruder = "security".equals(kind) && photo != null && !photo.isEmpty();
        // V9.6.3: abre no próprio aviso (ou na foto de quem não foi reconhecido). No endereço vai só o número dele
        Uri destino = Uri.parse("jarvis://aviso?id=" + Uri.encode(id));
        Intent open = new Intent(ctx, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP).setAction(Intent.ACTION_VIEW).setData(destino);
        PendingIntent pi = PendingIntent.getActivity(ctx, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        int cor = Color.parseColor(intruder ? "#F87171" : "#22D3EE");
        // na tela bloqueada do celular aparece só que há um aviso; o conteúdo é de quem desbloqueia
        Notification oculto = novo(ctx).setSmallIcon(R.mipmap.ic_launcher).setContentTitle("JARVIS").setContentText("Você tem um aviso.").setColor(cor).build();
        Notification.Builder b = novo(ctx).setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setColor(cor)
                .setWhen(quando)
                .setShowWhen(true)
                .setAutoCancel(true)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setPublicVersion(oculto)
                .setContentIntent(pi);
        if (Regras.dizNuvem(origem, EstadoPc.ligado(ctx))) b.setSubText("pela nuvem"); // a hora já sai ao lado (setWhen)
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        // a etiqueta é o assunto: a novidade do mesmo episódio troca a notificação em vez de empilhar outra
        try {
            nm.notify(chave, 100, b.build());
        } catch (RuntimeException e) {
            android.util.Log.w("JARVIS", "notificação recusada", e);
            return false;
        }
        // só depois de aparecer: guardado antes, o que o Android recusou ocupava o lugar de um que está na barra
        try {
            guardar(ctx, new JSONObject().put("id", id).put("etiqueta", chave).put("origens", origens == null ? null : new JSONArray(origens)).put("titulo", title).put("corpo", body).put("tipo", kind).put("quando", quando)
                    .put("foto", intruder ? photo : "").put("origem", origem).put("pedir", pedir == null ? JSONObject.NULL : pedir));
        } catch (Exception ignored) {
        }
        return true;
    }

    private static Notification.Builder novo(Context ctx) {
        return Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(ctx, CH_ALERTS) : new Notification.Builder(ctx);
    }
}
