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

import java.util.ArrayList;
import java.util.List;

/**
 * V9.6.3 (mobile): lembretes e alarmes com hora marcada ficam agendados no próprio celular. Tocam na hora, sem internet e sem
 * consulta em fundo. Antes dependiam de um serviço sempre ligado perguntando ao PC a cada 30 segundos.
 */
public class Lembretes extends BroadcastReceiver {
    private static final String KEY_AGENDA = "agenda_celular";
    private static final String KEY_AVISADOS = "lembretes_avisados";
    private static final String KEY_CALAR = "agenda_calar";
    private static final String ANTIGO = "antigo"; // agendado por uma versão anterior do app: sai na próxima lista que chegar
    private static final String ACAO = "com.patrick.jarvis.LEMBRETE";

    /** Junta a agenda que o PC ou a nuvem mandou com a que já havia (quem decide é Regras.mesclar). */
    static synchronized void receber(Context ctx, JSONObject json, String origem) {
        JSONArray agenda = json.optJSONArray("agenda"); // sem o campo, o que já estava agendado continua valendo
        if (agenda == null) return;
        SharedPreferences prefs = NotifyService.prefs(ctx);
        List<String> tipos = textos(json.optJSONArray("tipos"));
        if (tipos.isEmpty()) tipos.add("lembrete"); // servidor antigo: só dizia dos lembretes
        if (json.has("calar")) prefs.edit().putString(KEY_CALAR, json.optJSONArray("calar") == null ? "[]" : json.optJSONArray("calar").toString()).apply();
        List<Regras.Item> antes = itens(lista(prefs, KEY_AGENDA));
        gravar(ctx, prefs, Regras.mesclar(Regras.semOrigem(antes, ANTIGO), itens(agenda), origem, tipos, textos(json.optJSONArray("removidos")),
                textos(lista(prefs, KEY_CALAR)), System.currentTimeMillis()));
    }

    private static void gravar(Context ctx, SharedPreferences prefs, List<Regras.Item> depois) {
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        if (am == null) return;
        JSONArray antes = lista(prefs, KEY_AGENDA);
        for (int i = 0; i < antes.length(); i++) {
            JSONObject a = antes.optJSONObject(i);
            if (a != null && Regras.achar(depois, a.optString("ref")) == null) am.cancel(intencao(ctx, a.optString("ref")));
        }
        prefs.edit().putString(KEY_AGENDA, json(depois).toString()).commit();
        List<String> avisados = textos(lista(prefs, KEY_AVISADOS));
        boolean exato = exato(ctx);
        for (Regras.Item a : depois) {
            if (avisados.contains(a.ref)) continue;
            // a hora já passou e ninguém avisou (celular desligado ou o Android atrasou): toca agora
            PendingIntent pi = intencao(ctx, a.ref);
            if (exato) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, a.quando, pi);
            else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, a.quando, pi); // sem a permissão, o Android pode atrasar alguns minutos
        }
    }

    static boolean exato(Context ctx) {
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        return am != null && (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms());
    }

    /** Os alarmes do Android se perdem quando o celular reinicia: agenda de novo o que já se sabia. */
    static synchronized void reagendar(Context ctx) {
        SharedPreferences prefs = NotifyService.prefs(ctx);
        List<Regras.Item> tudo = itens(lista(prefs, KEY_AGENDA));
        List<String> nada = new ArrayList<>();
        gravar(ctx, prefs, Regras.mesclar(tudo, new ArrayList<Regras.Item>(), "", nada, nada, null, System.currentTimeMillis()));
    }

    static synchronized void cancelar(Context ctx) {
        gravar(ctx, NotifyService.prefs(ctx), new ArrayList<Regras.Item>());
    }

    /** Desconectou do PC ou da nuvem: o que só ele tinha mandado sai do celular. */
    static synchronized void esquecer(Context ctx, String origem) {
        SharedPreferences prefs = NotifyService.prefs(ctx);
        if ("pc".equals(origem)) prefs.edit().remove(KEY_CALAR).apply();
        gravar(ctx, prefs, Regras.semOrigem(itens(lista(prefs, KEY_AGENDA)), origem));
    }

    /** Fica com o disparo quem chegar primeiro: o alarme do celular ou a consulta. Olhar e marcar são um passo só. */
    static synchronized boolean reivindicar(SharedPreferences prefs, String ref) {
        List<String> novo = Regras.reivindicar(textos(lista(prefs, KEY_AVISADOS)), ref, 60);
        if (novo == null) return false;
        prefs.edit().putString(KEY_AVISADOS, new JSONArray(novo).toString()).commit();
        return true;
    }

    private static JSONArray lista(SharedPreferences prefs, String chave) {
        try {
            return new JSONArray(prefs.getString(chave, "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    private static List<String> textos(JSONArray a) {
        List<String> t = new ArrayList<>();
        for (int i = 0; a != null && i < a.length(); i++) t.add(a.optString(i));
        return t;
    }

    private static List<Regras.Item> itens(JSONArray agenda) {
        List<Regras.Item> itens = new ArrayList<>();
        for (int i = 0; i < agenda.length(); i++) {
            JSONObject a = agenda.optJSONObject(i);
            if (a == null) continue;
            Regras.Item n = new Regras.Item();
            n.ref = a.optString("ref");
            n.tipo = a.optString("tipo", "lembrete");
            n.titulo = a.optString("titulo", "Lembrete do JARVIS");
            n.corpo = a.optString("corpo");
            n.quando = a.optLong("quando", 0);
            if (a.has("origens")) n.origens.addAll(textos(a.optJSONArray("origens")));
            else n.origens.add(ANTIGO);
            itens.add(n);
        }
        return itens;
    }

    private static JSONArray json(List<Regras.Item> itens) {
        JSONArray a = new JSONArray();
        try {
            for (Regras.Item i : itens) {
                a.put(new JSONObject().put("ref", i.ref).put("tipo", i.tipo).put("titulo", i.titulo).put("corpo", i.corpo).put("quando", i.quando)
                        .put("origens", new JSONArray(i.origens)));
            }
        } catch (Exception ignored) {
        }
        return a;
    }

    private static PendingIntent intencao(Context ctx, String ref) {
        // o endereço diferente é o que faz cada lembrete ter a própria intenção. Vai só a identidade: o texto fica guardado no app
        Intent i = new Intent(ctx, Lembretes.class).setAction(ACAO).setData(Uri.parse("jarvis-lembrete:" + Uri.encode(ref)));
        return PendingIntent.getBroadcast(ctx, 0, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    @Override
    public void onReceive(Context ctx, Intent intent) {
        if (!ACAO.equals(intent.getAction()) || intent.getData() == null) return;
        SharedPreferences prefs = NotifyService.prefs(ctx);
        String ref = Uri.decode(intent.getData().getEncodedSchemeSpecificPart());
        Regras.Item item = Regras.achar(itens(lista(prefs, KEY_AGENDA)), ref);
        if (item == null || !prefs.getBoolean(NotifyService.KEY_ENABLED, true)) return;
        if (!reivindicar(prefs, ref)) return; // o mesmo lembrete vindo depois do PC ou da nuvem não avisa de novo
        if (MainActivity.mostrando()) return; // com a central aberta, ela mesma mostra e fala
        NotifyService.mostrar(ctx, "lembrete-" + ref, "lembrete-" + ref, item.titulo, item.corpo, "reminder", "", "alarme".equals(item.tipo) ? null : pedirLembretes(),
                item.quando);
    }

    private static JSONObject pedirLembretes() {
        try {
            return new JSONObject().put("rotulo", "Ver lembretes").put("frase", "quais são meus lembretes?");
        } catch (Exception e) {
            return null;
        }
    }
}
