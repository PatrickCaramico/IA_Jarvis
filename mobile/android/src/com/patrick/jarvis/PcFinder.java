package com.patrick.jarvis;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/**
 * V9.6.3: acha o PC do JARVIS na Wi-Fi de casa quando o endereço dele mudou.
 *
 * O roteador dá outro endereço ao PC de tempos em tempos (em dezembro ele foi .3, .4, .5, .6 e .7). O app guardava o
 * endereço do pareamento e, depois da troca, achava que o JARVIS estava desligado: ficava na nuvem ou em
 * "reconectando" para sempre. Agora, quando o endereço salvo não responde, o app pergunta aos outros endereços da
 * mesma Wi-Fi (porta 8000, /api/health com a chave do pareamento). Só aceita quem responde como o JARVIS com a chave
 * deste celular (200, ou 403 com a central bloqueada), então outro aparelho da rede não é confundido com o PC.
 */
final class PcFinder {
    private PcFinder() {
    }

    static final int THREADS = 32;
    static final int CONNECT_MS = 450;
    static final int READ_MS = 1500;
    static final long LIMIT_S = 25;

    /** "192.168.15." da Wi-Fi atual (null fora da Wi-Fi ou sem endereço de rede local). */
    static String lanPrefix(Context ctx) {
        try {
            ConnectivityManager cm = ctx.getSystemService(ConnectivityManager.class);
            if (cm == null) return null;
            Network n = cm.getActiveNetwork();
            NetworkCapabilities caps = n == null ? null : cm.getNetworkCapabilities(n);
            if (caps == null || !(caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    || caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) return null;
            LinkProperties lp = cm.getLinkProperties(n);
            if (lp == null) return null;
            for (LinkAddress la : lp.getLinkAddresses()) {
                InetAddress a = la.getAddress();
                if (a instanceof Inet4Address && a.isSiteLocalAddress() && !a.isLoopbackAddress()) {
                    return prefixOf(a.getHostAddress());
                }
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    /** "192.168.15.6" -> "192.168.15." (null se não for IPv4). */
    static String prefixOf(String ip) {
        if (ip == null || !ip.matches("\\d{1,3}\\.\\d{1,3}\\.\\d{1,3}\\.\\d{1,3}")) return null;
        return ip.substring(0, ip.lastIndexOf('.') + 1);
    }

    /** Responde como o JARVIS deste celular? */
    static boolean jarvisAt(String host, String token) {
        java.net.HttpURLConnection c = null;
        try {
            String q = token == null || token.isEmpty() ? "" : "?token=" + Uri.encode(token);
            c = (java.net.HttpURLConnection) new java.net.URL("http://" + host + ":8000/api/health" + q).openConnection();
            c.setConnectTimeout(CONNECT_MS);
            c.setReadTimeout(READ_MS);
            if (token != null && !token.isEmpty()) c.setRequestProperty("X-Jarvis-Token", token);
            int code = c.getResponseCode();
            String type = c.getHeaderField("content-type");
            return (code == 200 || code == 403) && type != null && type.contains("json");
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /**
     * Procura o PC nos endereços 1 a 254 da Wi-Fi (menos o salvo, que já falhou). Devolve o endereço novo ou null.
     * Roda fora da tela (thread do app), com 32 perguntas ao mesmo tempo e no máximo 25 s.
     */
    static String find(Context ctx, Uri saved) {
        if (saved == null || saved.getQueryParameter("api") != null) return null; // pelo túnel o endereço não muda
        String prefix = lanPrefix(ctx);
        if (prefix == null) return null;
        String token = saved.getQueryParameter("token");
        String old = saved.getHost();
        AtomicReference<String> found = new AtomicReference<>(null);
        ExecutorService pool = Executors.newFixedThreadPool(THREADS);
        try {
            for (int i = 1; i < 255; i++) {
                final String host = prefix + i;
                if (host.equals(old)) continue;
                pool.submit(() -> {
                    if (found.get() == null && jarvisAt(host, token)) found.compareAndSet(null, host);
                });
            }
            pool.shutdown();
            long end = System.currentTimeMillis() + LIMIT_S * 1000;
            while (found.get() == null && System.currentTimeMillis() < end && !pool.isTerminated()) {
                pool.awaitTermination(200, TimeUnit.MILLISECONDS);
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } finally {
            pool.shutdownNow();
        }
        return found.get();
    }

    /** O endereço salvo com o host trocado (mantém porta, token e o resto). */
    static String withHost(Uri saved, String host) {
        int port = saved.getPort();
        return saved.buildUpon().encodedAuthority(host + (port > 0 ? ":" + port : "")).build().toString();
    }
}
