package com.patrick.jarvis;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * V9.6.7: o que o celular sabe do PC, medido.
 *
 * Antes, qualquer coisa diferente de "200" virava "PC fora do ar". Desde que o https da rede de casa foi ligado (14/11), o PC
 * respondia "use https" ao app pareado por http, e o app dizia que ele estava desligado. Uma recusa também prova que ele está
 * ligado. Sem resposta na rede, pergunta à nuvem quando o PC falou com ela pela última vez. Sem nenhuma das duas, diz que não
 * conseguiu confirmar. Nunca afirma "desligado": as decisões estão em Regras (testadas no PC).
 */
final class EstadoPc {
    private static final String KEY_ESTADO = "pc_estado";
    private static final String KEY_MOTIVO = "pc_motivo";
    private static final String KEY_VISTO = "pc_visto_em"; // último sinal do PC, pela rede ou pela nuvem
    private static final String KEY_VISTO_POR = "pc_visto_por"; // casa | nuvem
    private static final String KEY_MEDIDO = "pc_medido_em";
    private static final String KEY_VERSAO = "pc_versao";
    private static final String KEY_REGISTRO = "pc_registro";
    private static final Object TRAVA = new Object();

    private EstadoPc() {
    }

    /** O que o endereço do PC respondeu: "respondeu", "https", "chave", "certificado" ou "nada". */
    static final class Casa {
        String motivo = "nada";
        String base = "";
        String versao = "";

        boolean respondeu() {
            return "respondeu".equals(motivo);
        }
    }

    private static final class Resposta {
        String motivo;
        String versao = "";
    }

    /** Pergunta ao PC pela rede de casa e pelo Tailscale. Bloqueia: só fora da tela. */
    static Casa casa(Context ctx) {
        SharedPreferences prefs = NotifyService.prefs(ctx);
        Casa achado = new Casa();
        String url = prefs.getString("url", "");
        String base = url.isEmpty() ? null : PcAddress.base(Uri.parse(url));
        if (base == null) return achado;
        Uri salvo = Uri.parse(url);
        String chave = salvo.getQueryParameter("token");
        List<String> bases = new ArrayList<>(Arrays.asList(base));
        String longe = prefs.getString("remote_host", "");
        if (!longe.isEmpty() && base.startsWith("http://")) bases.add("http://" + longe + ":8000");
        if (!longe.isEmpty() && base.endsWith(":8443")) bases.add("https://" + longe + ":8443");
        for (String b : bases) {
            Resposta r = perguntar(b, chave);
            if ("https".equals(r.motivo)) {
                // pareado antes do https: a mesma chave vale na porta segura, se o celular confiar no certificado do PC
                String host = Uri.parse(b).getHost();
                String segura = "https://" + host + ":8443";
                Resposta s = perguntar(segura, chave);
                if ("respondeu".equals(s.motivo)) {
                    if (b.equals(base) && url.equals(prefs.getString("url", ""))) prefs.edit().putString("url", PcAddress.comHttps(salvo)).apply();
                    b = segura;
                    r = s;
                } else if (!"nada".equals(s.motivo)) {
                    r = s;
                }
            }
            if ("nada".equals(r.motivo)) continue;
            achado.motivo = r.motivo;
            achado.versao = r.versao;
            achado.base = b;
            if (achado.respondeu()) return achado;
        }
        return achado;
    }

    private static Resposta perguntar(String base, String chave) {
        Resposta r = new Resposta();
        r.motivo = "nada";
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(base + "/api/health").openConnection();
            c.setConnectTimeout(3000);
            c.setReadTimeout(4000);
            c.setInstanceFollowRedirects(false);
            if (chave != null && !chave.isEmpty()) c.setRequestProperty("X-Jarvis-Token", chave);
            int codigo = c.getResponseCode();
            String corpo = ler(codigo >= 400 ? c.getErrorStream() : c.getInputStream());
            r.motivo = Regras.leitura(codigo, c.getHeaderField("content-type"), corpo);
            if ("respondeu".equals(r.motivo) && codigo == 200) r.versao = new JSONObject(corpo).optString("version", "");
        } catch (javax.net.ssl.SSLException e) {
            // há algo na porta segura, mas o celular não confia nele: só é o JARVIS se a porta comum responder como ele (sem mandar a chave)
            String host = Uri.parse(base).getHost();
            if (!"nada".equals(perguntar("http://" + host + ":8000", null).motivo)) r.motivo = "certificado";
        } catch (Exception ignored) {
            // sem resposta: não prova nada
        } finally {
            if (c != null) c.disconnect();
        }
        return r;
    }

    private static String ler(InputStream de) throws Exception {
        if (de == null) return "";
        StringBuilder sb = new StringBuilder();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(de, "UTF-8"))) {
            String linha;
            while ((linha = r.readLine()) != null && sb.length() < 65_536) sb.append(linha);
        }
        return sb.toString();
    }

    /** Há quantos minutos o PC falou com a nuvem; -1 = não deu para saber. */
    private static JSONObject nuvem(Context ctx) {
        String chave = NotifyService.prefs(ctx).getString(MainActivity.KEY_CLOUD_TOKEN, "");
        if (chave.isEmpty()) return new JSONObject();
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL("https://" + MainActivity.CLOUD_HOST + "/api/cloud/pc").openConnection();
            c.setConnectTimeout(6000);
            c.setReadTimeout(8000);
            c.setRequestProperty("Authorization", "Bearer " + chave);
            return c.getResponseCode() == 200 ? new JSONObject(ler(c.getInputStream())) : new JSONObject();
        } catch (Exception e) {
            return new JSONObject();
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** Fecha a medição com o que a rede de casa já disse; sem resposta de lá, pergunta à nuvem. Bloqueia. */
    static void concluir(Context ctx, Casa casa) {
        boolean vivo = !"nada".equals(casa.motivo);
        JSONObject n = vivo ? new JSONObject() : nuvem(ctx);
        long idade = n.isNull("idade_min") ? -1 : Math.max(0, n.optLong("idade_min", -1));
        String estado = Regras.estadoPc(casa.motivo, idade);
        long agora = System.currentTimeMillis();
        synchronized (TRAVA) {
            SharedPreferences p = NotifyService.prefs(ctx);
            SharedPreferences.Editor e = p.edit().putString(KEY_ESTADO, estado).putString(KEY_MOTIVO, casa.motivo).putLong(KEY_MEDIDO, agora);
            long sinal = vivo ? agora : idade < 0 ? 0 : agora - idade * Regras.MIN;
            if (sinal > p.getLong(KEY_VISTO, 0)) e.putLong(KEY_VISTO, sinal).putString(KEY_VISTO_POR, vivo ? "casa" : "nuvem");
            String versao = vivo ? casa.versao : n.optString("versao", "");
            if (!versao.isEmpty()) e.putString(KEY_VERSAO, versao);
            List<String> antes = linhas(p);
            List<String> depois = Regras.registrar(antes, estado, casa.motivo, agora);
            if (depois != antes) e.putString(KEY_REGISTRO, String.join("\n", depois));
            e.apply();
        }
    }

    static void medir(Context ctx) {
        concluir(ctx, casa(ctx));
    }

    /** Com a tela aberta na nuvem, a conferência da rede é a cada 20 s; a pergunta à nuvem, no máximo uma por minuto. */
    static boolean velho(Context ctx) {
        long em = NotifyService.prefs(ctx).getLong(KEY_MEDIDO, 0);
        return Regras.podeConferir(em, System.currentTimeMillis(), Regras.MIN);
    }

    static boolean ligado(Context ctx) {
        return "ligado".equals(NotifyService.prefs(ctx).getString(KEY_ESTADO, ""));
    }

    static String motivo(Context ctx) {
        return NotifyService.prefs(ctx).getString(KEY_MOTIVO, "");
    }

    /** Trocou de PC: o que se sabia era do outro. */
    static void esquecer(Context ctx) {
        synchronized (TRAVA) {
            NotifyService.prefs(ctx).edit().remove(KEY_ESTADO).remove(KEY_MOTIVO).remove(KEY_VISTO).remove(KEY_VISTO_POR).remove(KEY_MEDIDO).remove(KEY_VERSAO).apply();
        }
    }

    private static List<String> linhas(SharedPreferences p) {
        String t = p.getString(KEY_REGISTRO, "");
        return t.isEmpty() ? new ArrayList<>() : new ArrayList<>(Arrays.asList(t.split("\n")));
    }

    /** Para a tela. O registro só tem hora, estado e motivo: nada de endereço, rede ou conteúdo. */
    static JSONObject paraTela(Context ctx) throws Exception {
        SharedPreferences p = NotifyService.prefs(ctx);
        JSONArray registro = new JSONArray();
        for (String l : linhas(p)) {
            String[] c = l.split("\\|", -1);
            if (c.length == 3) registro.put(new JSONObject().put("em", Long.parseLong(c[0])).put("estado", c[1]).put("motivo", c[2]));
        }
        String host = p.getString("url", "").isEmpty() ? null : Uri.parse(p.getString("url", "")).getHost();
        return new JSONObject().put("estado", p.getString(KEY_ESTADO, "nao_confirmado")).put("motivo", p.getString(KEY_MOTIVO, ""))
                .put("visto_em", p.getLong(KEY_VISTO, 0)).put("visto_por", p.getString(KEY_VISTO_POR, "")).put("medido_em", p.getLong(KEY_MEDIDO, 0))
                .put("pc_versao", p.getString(KEY_VERSAO, "")).put("pareado", host != null).put("host", host == null ? "" : host).put("registro", registro);
    }
}
