package com.patrick.jarvis;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

/**
 * V9.6.3 (mobile): as decisões do app sobre avisos e lembretes, sem nada do Android dentro. Assim elas rodam num teste comum, no
 * PC e no CI (mobile/testes/RegrasTeste.java), e não só "parecem certas" lendo o código.
 */
final class Regras {
    static final long MIN = 60_000L;
    /** Folga entre o relógio do celular e o de quem mandou a lista: o que está para tocar não some por poucos segundos. */
    static final long FOLGA_MS = 2 * MIN;
    static final long ATRASADO_MS = 12 * 60 * MIN;

    private Regras() {
    }

    /** Um lembrete ou alarme agendado no celular. `origens`: quem o mandou ("pc", "nuvem" ou os dois). */
    static final class Item {
        String ref = "";
        String tipo = "lembrete";
        String titulo = "";
        String corpo = "";
        long quando;
        final List<String> origens = new ArrayList<>();
    }

    /**
     * Junta o que já estava agendado com a lista que uma fonte mandou agora. Uma fonte só tira o que é dela: o que veio da outra
     * continua, a não ser que haja prova de que foi apagado (`removidos`). Antes a lista nova trocava tudo, e a do PC apagava os
     * alarmes que tinham vindo da nuvem. `calar`: tipos que o dono mandou não tocar (null = esta fonte não sabe da regra).
     */
    static List<Item> mesclar(List<Item> antes, List<Item> vieram, String origem, Collection<String> tipos, Collection<String> removidos,
                              Collection<String> calar, long agora) {
        List<Item> fica = new ArrayList<>();
        for (Item a : antes) {
            if (a.quando < agora - ATRASADO_MS || removidos.contains(a.ref)) continue;
            if (calar != null && calar.contains(a.tipo)) continue;
            boolean listado = achar(vieram, a.ref) != null;
            if (!listado && tipos.contains(a.tipo) && a.quando > agora + FOLGA_MS) a.origens.remove(origem);
            if (a.origens.isEmpty()) continue;
            fica.add(a);
        }
        for (Item v : vieram) {
            if (v.ref.isEmpty() || v.quando <= 0 || (calar != null && calar.contains(v.tipo))) continue;
            Item ja = achar(fica, v.ref);
            if (ja == null) {
                fica.add(v);
                ja = v;
            } else {
                ja.titulo = v.titulo;
                ja.corpo = v.corpo;
                ja.quando = v.quando;
            }
            if (!ja.origens.contains(origem)) ja.origens.add(origem);
        }
        return fica;
    }

    /** Desconectou de uma fonte: o que só ela mandou sai. */
    static List<Item> semOrigem(List<Item> antes, String origem) {
        List<Item> fica = new ArrayList<>();
        for (Item a : antes) {
            a.origens.remove(origem);
            if (!a.origens.isEmpty()) fica.add(a);
        }
        return fica;
    }

    static Item achar(List<Item> itens, String ref) {
        for (Item i : itens) if (i.ref.equals(ref)) return i;
        return null;
    }

    /** Depois de `falhas` seguidas, em quanto tempo tentar de novo. Falha não conta como conferência feita. */
    static long espera(long intervalo, int falhas) {
        if (falhas <= 0) return intervalo;
        long recuo = 15 * MIN << Math.min(falhas - 1, 4); // 15 min, 30, 1 h, 2 h, 4 h
        return Math.min(recuo, 4 * 60 * MIN);
    }

    /** Abrir e fechar o app várias vezes não vira uma consulta por vez. */
    static boolean podeConferir(long ultima, long agora, long minimo) {
        return ultima <= 0 || ultima > agora || agora - ultima >= minimo;
    }

    /**
     * Quando a central esteve à vista: "de-ate;de-ate", "ate" vazio = ainda aberta. O que chegou nesse meio já foi visto nela e não
     * vira notificação. Antes o app fazia uma consulta a mais cada vez que fechava, só para saber isso.
     */
    static String abrir(String janelas, long agora) {
        return aberta(janelas) ? janelas : ultimas(janelas) + agora + "-";
    }

    static String fechar(String janelas, long agora) {
        return aberta(janelas) ? janelas + agora + ";" : janelas;
    }

    /** O app foi encerrado com a central aberta: sem saber até quando ela esteve à vista, essa janela não vale. */
    static String aoIniciar(String janelas) {
        return aberta(janelas) ? janelas.substring(0, janelas.lastIndexOf(';') + 1) : janelas;
    }

    static boolean aberta(String janelas) {
        return janelas.endsWith("-");
    }

    private static String ultimas(String janelas) {
        String[] p = janelas.isEmpty() ? new String[0] : janelas.split(";");
        StringBuilder sb = new StringBuilder();
        for (int i = Math.max(0, p.length - 19); i < p.length; i++) sb.append(p[i]).append(';');
        return sb.toString();
    }

    static boolean visto(String janelas, long quando) {
        for (String j : janelas.split(";")) {
            int t = j.indexOf('-');
            if (t <= 0) continue;
            long de = Long.parseLong(j.substring(0, t));
            long ate = t == j.length() - 1 ? Long.MAX_VALUE : Long.parseLong(j.substring(t + 1));
            if (quando >= de && quando <= ate) return true;
        }
        return false;
    }

    /** Fica com o disparo quem chegar primeiro. Devolve a lista nova, ou null se ele já tinha dono. */
    static List<String> reivindicar(List<String> avisados, String ref, int maximo) {
        if (avisados.contains(ref)) return null;
        List<String> novo = new ArrayList<>(avisados.subList(Math.max(0, avisados.size() - maximo + 1), avisados.size()));
        novo.add(ref);
        return novo;
    }
}
