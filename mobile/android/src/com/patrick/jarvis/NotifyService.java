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
    static final String KEY_QUANDO = "avisos_em";
    private static final String KEY_SINCE = "notify_since";
    private static final String KEY_CLOUD_SINCE = "cloud_notify_since";
    private static final String KEY_GUARDADOS = "avisos_guardados";
    private static final String KEY_FALHAS = "avisos_falhas";
    private static final int JOB = 45;
    private static final Object TRAVA = new Object();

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
                long passou = System.currentTimeMillis() - p.getLong(KEY_QUANDO, 0);
                // o Android acorda a cada 15 min; poupando, a maioria das vezes volta a dormir sem usar a rede
                if (p.getBoolean(KEY_ENABLED, true) && (passou < 0 || passou >= Economia.intervalo(ctx, p) - 2 * 60_000L)) conferir(ctx);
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

    /** Uma consulta agora, fora da tela (ao abrir e ao sair do app). */
    static void conferirAgora(Context ctx) {
        Context app = ctx.getApplicationContext();
        if (!prefs(app).getBoolean(KEY_ENABLED, true)) return;
        new Thread(() -> conferir(app), "jarvis-avisos").start();
    }

    /** Ao sair: avança a contagem sem notificar o que a central aberta já mostrou. */
    static void conferirAoSair(Context ctx) {
        Context app = ctx.getApplicationContext();
        if (!prefs(app).getBoolean(KEY_ENABLED, true)) return;
        new Thread(() -> conferir(app, true), "jarvis-avisos").start();
    }

    private static void conferir(Context ctx) {
        conferir(ctx, false);
    }

    private static void conferir(Context ctx, boolean jaVisto) {
        synchronized (TRAVA) {
            SharedPreferences prefs = prefs(ctx);
            String estado = "sem";
            try {
                if (consultarPc(ctx, prefs, jaVisto)) estado = "pc";
            } catch (Exception e) {
                // V9.6.3: o PC pode ter mudado de endereço na Wi-Fi: procura de novo de vez em quando, nunca nos dados móveis
                int falhas = prefs.getInt(KEY_FALHAS, 0) + 1;
                prefs.edit().putInt(KEY_FALHAS, falhas).apply();
                String saved = prefs.getString("url", "");
                if (falhas % 4 == 0 && !saved.isEmpty() && !Economia.estado(ctx).optBoolean("dados")) {
                    Uri u = Uri.parse(saved);
                    String host = PcFinder.find(ctx, u);
                    if (host != null) prefs.edit().putString("url", PcFinder.withHost(u, host)).apply();
                }
            }
            if ("sem".equals(estado)) {
                try {
                    if (consultarNuvem(ctx, prefs, jaVisto)) estado = "nuvem";
                } catch (Exception ignored) {
                    // sem internet: tenta na próxima vez
                }
            } else {
                prefs.edit().putInt(KEY_FALHAS, 0).apply();
            }
            SharedPreferences.Editor e = prefs.edit().putString(KEY_ESTADO, estado).putLong(KEY_QUANDO, System.currentTimeMillis());
            if (!"sem".equals(estado)) e.putLong("avisos_ok_em", System.currentTimeMillis());
            e.apply();
        }
    }

    private static boolean consultarPc(Context ctx, SharedPreferences prefs, boolean jaVisto) throws Exception {
        String saved = prefs.getString("url", "");
        if (saved.isEmpty()) return false;
        Uri u = Uri.parse(saved);
        String token = u.getQueryParameter("token");
        String base = PcAddress.base(u); // V6.5: Wi-Fi de casa (IP:8000) ou túnel (https)
        if (base == null || token == null) return false;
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
            if (code == 401) sessaoCaiu(ctx, prefs, "pc", "Este celular foi desconectado do PC. Abra o JARVIS para parear de novo.");
            return false;
        }
        JSONObject json = new JSONObject(ler(c));
        prefs.edit().remove("sessao_pc").apply();
        long latest = json.optLong("latest", 0);
        // O PC reiniciou (a fila recomeçou do zero): volta a contar dali
        if (since > latest) since = 0;
        receber(ctx, prefs, json, "pc", since, jaVisto);
        prefs.edit().putLong(KEY_SINCE, latest).apply();
        return true;
    }

    /** V6.6: avisos do modo nuvem (mesmo formato da fila do PC). */
    private static boolean consultarNuvem(Context ctx, SharedPreferences prefs, boolean jaVisto) throws Exception {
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
            if (code == 401) {
                prefs.edit().remove(MainActivity.KEY_CLOUD_TOKEN).apply();
                sessaoCaiu(ctx, prefs, "nuvem", "O acesso pela nuvem venceu. Abra o JARVIS fora de casa e digite o PIN para voltar a receber avisos.");
            }
            return false;
        }
        JSONObject json = new JSONObject(ler(c));
        prefs.edit().remove("sessao_nuvem").apply();
        receber(ctx, prefs, json, "nuvem", since, jaVisto);
        prefs.edit().putLong(KEY_CLOUD_SINCE, json.optLong("latest", 0)).apply();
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

    private static void receber(Context ctx, SharedPreferences prefs, JSONObject json, String origem, long since, boolean jaVisto) throws Exception {
        JSONArray items = json.optJSONArray("items");
        if (items != null && since >= 0) {
            for (int i = 0; i < items.length(); i++) {
                JSONObject n = items.getJSONObject(i);
                String ref = n.optString("ref", "");
                if (!ref.isEmpty()) {
                    if (Lembretes.jaAvisou(prefs, ref)) continue; // já tocou na hora, pelo próprio celular
                    Lembretes.marcar(prefs, ref);
                }
                if (jaVisto || MainActivity.mostrando() || !"importante".equals(n.optString("nivel", "importante"))) continue;
                String chave = n.optString("chave", "");
                mostrar(ctx, origem + "-" + n.optLong("id"), chave.isEmpty() ? origem + n.optLong("id") : chave, n.optString("title", "JARVIS"),
                        n.optString("body", ""), n.optString("kind", ""), n.optString("photo", ""), n.optJSONObject("pedir"),
                        n.has("ts") ? (long) (n.optDouble("ts") * 1000) : System.currentTimeMillis());
            }
        }
        JSONArray agenda = json.optJSONArray("agenda"); // sem o campo, o que já estava agendado continua valendo
        if (agenda != null) Lembretes.agendar(ctx, agenda);
    }

    /** Uma vez por queda: sem isto os avisos paravam de chegar e ninguém sabia. */
    private static void sessaoCaiu(Context ctx, SharedPreferences prefs, String qual, String texto) {
        if (prefs.getBoolean("sessao_" + qual, false)) return;
        prefs.edit().putBoolean("sessao_" + qual, true).apply();
        if (!MainActivity.mostrando()) mostrar(ctx, "sessao-" + qual, "sessao-" + qual, "JARVIS sem acesso", texto, "system", "", null, System.currentTimeMillis());
    }

    /** O aviso guardado, para a central abrir no item em que se tocou. */
    static JSONObject guardado(Context ctx, String id) {
        try {
            JSONArray todos = new JSONArray(prefs(ctx).getString(KEY_GUARDADOS, "[]"));
            for (int i = 0; i < todos.length(); i++) if (id.equals(todos.getJSONObject(i).optString("id"))) return todos.getJSONObject(i);
        } catch (Exception ignored) {
        }
        return null;
    }

    private static synchronized void guardar(Context ctx, JSONObject aviso) {
        SharedPreferences p = prefs(ctx);
        JSONArray novo = new JSONArray();
        try {
            JSONArray todos = new JSONArray(p.getString(KEY_GUARDADOS, "[]"));
            for (int i = Math.max(0, todos.length() - 29); i < todos.length(); i++) novo.put(todos.get(i));
        } catch (Exception ignored) {
        }
        p.edit().putString(KEY_GUARDADOS, novo.put(aviso).toString()).apply();
    }

    static void mostrar(Context ctx, String id, String chave, String title, String body, String kind, String photo, JSONObject pedir, long quando) {
        boolean intruder = "security".equals(kind) && photo != null && !photo.isEmpty();
        try {
            guardar(ctx, new JSONObject().put("id", id).put("titulo", title).put("corpo", body).put("tipo", kind).put("quando", quando)
                    .put("pedir", pedir == null ? JSONObject.NULL : pedir));
        } catch (Exception ignored) {
        }
        // V9.6.2: aviso de pessoa não reconhecida abre a foto dela; V9.6.3: os outros abrem no próprio aviso, não na tela inicial
        Uri destino = Uri.parse(intruder ? "jarvis://intruso?foto=" + Uri.encode(photo) : "jarvis://aviso?id=" + Uri.encode(id));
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
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        // a etiqueta é o assunto: a novidade do mesmo episódio troca a notificação em vez de empilhar outra
        ctx.getSystemService(NotificationManager.class).notify(chave, 100, b.build());
    }

    private static Notification.Builder novo(Context ctx) {
        return Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(ctx, CH_ALERTS) : new Notification.Builder(ctx);
    }
}
