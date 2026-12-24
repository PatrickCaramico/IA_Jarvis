package com.patrick.jarvis;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.os.BatteryManager;
import android.os.PowerManager;

import org.json.JSONObject;

/** V9.6.3 (mobile): bateria e rede do celular. Decide de quanto em quanto tempo os avisos são conferidos. */
final class Economia {
    static final String KEY_ESCOLHA = "economia"; // auto | sim | nao
    static final int BATERIA_FRACA = 20;
    static final long NORMAL_MS = 15 * 60_000L; // o menor intervalo que o Android aceita para trabalho periódico
    static final long POUPANDO_MS = 60 * 60_000L;

    private Economia() {
    }

    static String escolha(SharedPreferences prefs) {
        String e = prefs.getString(KEY_ESCOLHA, "auto");
        return "sim".equals(e) || "nao".equals(e) ? e : "auto";
    }

    /** { pct, carregando, economia, dados }: pct -1 quando o aparelho não diz. */
    static JSONObject estado(Context ctx) {
        int pct = -1;
        boolean carregando = false;
        boolean poupanca = false;
        boolean dados = false;
        try {
            Intent b = ctx.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (b != null) {
                int nivel = b.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
                int max = b.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
                if (nivel >= 0 && max > 0) pct = Math.round(nivel * 100f / max);
                carregando = b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0;
            }
            PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
            poupanca = pm != null && pm.isPowerSaveMode();
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            NetworkCapabilities c = cm == null ? null : cm.getNetworkCapabilities(cm.getActiveNetwork());
            // a rede paga por uso é a que conta: com a VPN (Tailscale) ligada, o Android repassa se a de baixo é paga
            dados = c != null && !c.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED);
        } catch (Exception ignored) {
            // sem leitura: segue como se estivesse tudo bem
        }
        try {
            return new JSONObject().put("pct", pct).put("carregando", carregando).put("economia", poupanca).put("dados", dados);
        } catch (Exception e) {
            return new JSONObject();
        }
    }

    static boolean poupar(Context ctx, SharedPreferences prefs) {
        String e = escolha(prefs);
        if (!"auto".equals(e)) return "sim".equals(e);
        JSONObject s = estado(ctx);
        int pct = s.optInt("pct", -1);
        boolean fraca = pct >= 0 && pct <= BATERIA_FRACA && !s.optBoolean("carregando");
        return fraca || s.optBoolean("economia") || s.optBoolean("dados");
    }

    static long intervalo(Context ctx, SharedPreferences prefs) {
        return poupar(ctx, prefs) ? POUPANDO_MS : NORMAL_MS;
    }
}
