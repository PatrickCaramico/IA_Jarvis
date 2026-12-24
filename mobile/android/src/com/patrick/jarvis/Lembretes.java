package com.patrick.jarvis;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * V9.6.3 (mobile): lembretes e alarmes com hora marcada ficam agendados no próprio celular. Tocam na hora, sem internet e sem
 * consulta em fundo. Antes dependiam de um serviço sempre ligado perguntando ao PC a cada 30 segundos.
 */
public class Lembretes extends BroadcastReceiver {
    private static final String KEY_AGENDA = "agenda_celular";
    private static final String KEY_AVISADOS = "lembretes_avisados";
    private static final String ACAO = "com.patrick.jarvis.LEMBRETE";

    /** Troca o que estava agendado pelo que o PC (ou a nuvem) mandou agora. */
    static synchronized void agendar(Context ctx, JSONArray agenda) {
        SharedPreferences prefs = NotifyService.prefs(ctx);
        JSONArray antes = lista(prefs, KEY_AGENDA);
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        if (am == null) return;
        for (int i = 0; i < antes.length(); i++) {
            JSONObject a = antes.optJSONObject(i);
            if (a != null) am.cancel(intencao(ctx, a));
        }
        prefs.edit().putString(KEY_AGENDA, agenda.toString()).apply();
        boolean exato = Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms();
        for (int i = 0; i < agenda.length(); i++) {
            JSONObject a = agenda.optJSONObject(i);
            long quando = a == null ? 0 : a.optLong("quando", 0);
            if (quando <= System.currentTimeMillis()) continue;
            PendingIntent pi = intencao(ctx, a);
            if (exato) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pi);
            else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quando, pi); // sem a permissão, o Android pode atrasar alguns minutos
        }
    }

    /** Os alarmes do Android se perdem quando o celular reinicia: agenda de novo o que já se sabia. */
    static void reagendar(Context ctx) {
        agendar(ctx, lista(NotifyService.prefs(ctx), KEY_AGENDA));
    }

    static void cancelar(Context ctx) {
        agendar(ctx, new JSONArray());
    }

    static boolean jaAvisou(SharedPreferences prefs, String ref) {
        JSONArray refs = lista(prefs, KEY_AVISADOS);
        for (int i = 0; i < refs.length(); i++) if (ref.equals(refs.optString(i))) return true;
        return false;
    }

    static synchronized void marcar(SharedPreferences prefs, String ref) {
        JSONArray refs = lista(prefs, KEY_AVISADOS);
        JSONArray novo = new JSONArray();
        for (int i = Math.max(0, refs.length() - 59); i < refs.length(); i++) novo.put(refs.optString(i));
        prefs.edit().putString(KEY_AVISADOS, novo.put(ref).toString()).apply();
    }

    private static JSONArray lista(SharedPreferences prefs, String chave) {
        try {
            return new JSONArray(prefs.getString(chave, "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    private static PendingIntent intencao(Context ctx, JSONObject a) {
        String ref = a.optString("ref");
        // o endereço diferente é o que faz cada lembrete ter a própria intenção (os extras não contam)
        Intent i = new Intent(ctx, Lembretes.class).setAction(ACAO).setData(Uri.parse("jarvis-lembrete:" + Uri.encode(ref)))
                .putExtra("ref", ref).putExtra("titulo", a.optString("titulo", "Lembrete do JARVIS")).putExtra("corpo", a.optString("corpo"));
        return PendingIntent.getBroadcast(ctx, 0, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    @Override
    public void onReceive(Context ctx, Intent intent) {
        if (!ACAO.equals(intent.getAction())) return;
        SharedPreferences prefs = NotifyService.prefs(ctx);
        String ref = intent.getStringExtra("ref");
        if (ref == null || !prefs.getBoolean(NotifyService.KEY_ENABLED, true) || jaAvisou(prefs, ref)) return;
        marcar(prefs, ref); // o mesmo lembrete vindo depois do PC ou da nuvem não avisa de novo
        if (MainActivity.mostrando()) return; // com a central aberta, ela mesma mostra e fala
        NotifyService.mostrar(ctx, "lembrete-" + ref.hashCode(), "lembrete|" + ref, intent.getStringExtra("titulo"), intent.getStringExtra("corpo"),
                "reminder", "", pedirLembretes(), System.currentTimeMillis());
    }

    private static JSONObject pedirLembretes() {
        try {
            return new JSONObject().put("rotulo", "Ver lembretes").put("frase", "quais são meus lembretes?");
        } catch (Exception e) {
            return null;
        }
    }
}
