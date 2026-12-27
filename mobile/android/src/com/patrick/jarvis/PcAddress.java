package com.patrick.jarvis;

import android.net.Uri;

/**
 * V6.5: onde está o backend do PC a partir do endereço salvo do app.
 * - Rede de casa: http://IP:5173/?token=X           -> http://IP:8000
 * - Rede de casa com https (V7.7): https://IP:5443/?token=X -> https://IP:8443
 * - De longe (túnel): https://site/app/?api=https://xxx.trycloudflare.com&token=X -> https://xxx.trycloudflare.com
 */
final class PcAddress {
    private PcAddress() {
    }

    static String base(Uri saved) {
        if (saved == null) return null;
        String api = saved.getQueryParameter("api");
        if (api != null && api.matches("https://[A-Za-z0-9-]+\\.trycloudflare\\.com/?")) {
            return api.endsWith("/") ? api.substring(0, api.length() - 1) : api;
        }
        String host = saved.getHost();
        if (host == null || host.isEmpty()) return null;
        if ("https".equals(saved.getScheme()) && saved.getPort() == 5443) return "https://" + host + ":8443"; // V7.7
        return "http://" + host + ":8000";
    }

    /** V9.6.7: o endereço pareado por http, na porta segura do mesmo PC. */
    static String comHttps(Uri saved) {
        return saved.buildUpon().scheme("https").encodedAuthority(saved.getHost() + ":5443").build().toString();
    }

    /** "?token=X" (ou "") para as rotas que pelo túnel exigem a chave. */
    static String tokenQuery(Uri saved) {
        String token = saved == null ? null : saved.getQueryParameter("token");
        return token == null || token.isEmpty() ? "" : "?token=" + Uri.encode(token);
    }
}
