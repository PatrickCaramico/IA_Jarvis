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
     * alarmes que tinham vindo da nuvem. `ate`: até quando a lista que veio está completa; depois disso (corte de 7 dias e 30 itens),
     * faltar nela não prova nada. O que o dono mandou calar continua aqui, só não toca (Lembretes.gravar): ao desconectar do PC, ou
     * mudar a regra, volta a tocar.
     */
    static List<Item> mesclar(List<Item> antes, List<Item> vieram, String origem, Collection<String> tipos, Collection<String> removidos,
                              long ate, long agora) {
        List<Item> fica = new ArrayList<>();
        for (Item a : antes) {
            if (a.quando < agora - ATRASADO_MS || removidos.contains(a.ref)) continue;
            boolean listado = achar(vieram, a.ref) != null;
            if (!listado && tipos.contains(a.tipo) && a.quando > agora + FOLGA_MS && a.quando <= ate) a.origens.remove(origem);
            if (a.origens.isEmpty()) continue;
            fica.add(a);
        }
        for (Item v : vieram) {
            if (v.ref.isEmpty() || v.quando <= 0) continue;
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

    /** Até quando a lista está completa. Servidor antigo não diz: 30 itens é o corte dele, e 7 dias também. */
    static long prazo(long ate, List<Item> vieram, long agora) {
        if (ate > 0) return ate;
        long ultimo = 0;
        for (Item v : vieram) ultimo = Math.max(ultimo, v.quando);
        return vieram.size() >= 30 ? ultimo - 1 : agora + 7 * 24 * 60 * MIN;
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

    /** Ao abrir o app: com falhas seguidas, vale a mesma espera da consulta em fundo (`proxima`). */
    static boolean podeAoAbrir(long ultima, long agora, long minimo, int falhas, long proxima) {
        if (falhas > 0 && proxima > agora && proxima - agora <= 5 * 60 * MIN) return false;
        return podeConferir(ultima, agora, minimo);
    }

    /** A chave da nuvem é "vencimento.geração.assinatura": renovar muda o vencimento; "sair de todos" muda a geração. */
    static boolean outraConta(String antes, String depois) {
        if (antes.isEmpty() || depois.isEmpty() || antes.equals(depois)) return false;
        String[] a = antes.split("\\.");
        String[] d = depois.split("\\.");
        return a.length != 3 || d.length != 3 || !a[1].equals(d[1]);
    }

    /**
     * Desconectou de `origem`: este aviso guardado sai junto? O lembrete que as duas fontes mandaram continua, sem ela.
     */
    static boolean sai(String id, List<String> origens, String origem) {
        if (id.startsWith(origem + "-")) return true;
        if (!id.startsWith("lembrete-")) return false;
        origens.remove(origem);
        return origens.isEmpty();
    }

    /** Uma consulta: `tratar` diz se o aviso i ficou resolvido (apareceu, ou não era para aparecer); `andou` grava o cursor. */
    interface Fila {
        boolean tratar(int i);

        void andou(long id);
    }

    /**
     * Passa pelos avisos na ordem e para no primeiro que não pôde aparecer (notificações bloqueadas no Android): o cursor fica antes
     * dele, e ele volta na próxima consulta. Antes o cursor andava, e o aviso sumia sem ninguém ver. Devolve se passou por todos.
     */
    static boolean percorrer(long[] ids, long desde, Fila fila) {
        for (int i = 0; i < ids.length; i++) {
            if (!fila.tratar(i)) return false;
            if (ids[i] > desde) fila.andou(ids[i]);
        }
        return true;
    }

    /** Aviso guardado ainda vale? Relógio que voltou no tempo não o faz expirar. */
    static boolean naValidade(long quando, long agora, long prazo) {
        return agora - quando < prazo;
    }

    /** Hora do aviso em ms; sem hora (ou estragada), agora. */
    static long hora(double ts, long agora) {
        return Double.isNaN(ts) || ts <= 0 ? agora : (long) (ts * 1000);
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
            try {
                long de = Long.parseLong(j.substring(0, t));
                long ate = t == j.length() - 1 ? Long.MAX_VALUE : Long.parseLong(j.substring(t + 1));
                if (quando >= de && quando <= ate) return true;
            } catch (NumberFormatException e) {
                // anotação estragada: não esconde aviso nenhum
            }
        }
        return false;
    }

    // ------------------------------------------------------------------ V9.6.7: estado do PC
    /** O PC manda sinal à nuvem a cada 1 min (3 no modo leve). O mesmo prazo de SEM_SINAL_MIN em cloudStatus.js. */
    static final long SEM_SINAL_MIN = 5;
    static final int REGISTRO_MAX = 30;

    /**
     * O que a resposta de /api/health prova. Recusar também é responder: o PC que pede https, ou que não aceita a chave, está
     * ligado. Resposta que não é a do JARVIS (portal de Wi-Fi, outro aparelho no mesmo endereço) não prova nada.
     */
    static String leitura(int codigo, String tipo, String corpo) {
        if (tipo == null || !tipo.contains("json") || corpo == null) return "nada";
        if (codigo == 200) return corpo.contains("\"boot_id\"") ? "respondeu" : "nada";
        if (!corpo.contains("\"code\"")) return "nada";
        if (codigo == 403) return corpo.contains("https_required") ? "https" : "respondeu"; // 403 comum: a central está bloqueada
        return codigo == 401 || codigo == 429 ? "chave" : "nada";
    }

    /** `idadeMin`: há quantos minutos a nuvem recebeu o último sinal do PC; negativo = não deu para saber. */
    static String estadoPc(String casa, long idadeMin) {
        if (!"nada".equals(casa)) return "ligado";
        if (idadeMin < 0) return "nao_confirmado";
        return idadeMin <= SEM_SINAL_MIN ? "ligado" : "sem_contato";
    }

    /** Uma linha por troca ("quando|estado|motivo"), as 30 últimas. Sem troca, devolve a mesma lista. */
    static List<String> registrar(List<String> antes, String estado, String motivo, long agora) {
        String fim = "|" + estado + "|" + motivo;
        if (!antes.isEmpty() && antes.get(antes.size() - 1).endsWith(fim)) return antes;
        List<String> novo = new ArrayList<>(antes.subList(Math.max(0, antes.size() - REGISTRO_MAX + 1), antes.size()));
        novo.add(agora + fim);
        return novo;
    }

    /** A notificação diz "pela nuvem" quando veio de lá, menos com o PC ligado: aí isso só confundiria, e fica na tela do aviso. */
    static boolean dizNuvem(String origem, boolean pcLigado) {
        return "nuvem".equals(origem) && !pcLigado;
    }

    /** A agenda vai a 7 dias e o aviso pode chegar da fila bem depois do toque: passado isto, a identidade não volta mais. */
    static final long AVISADO_MS = 10 * 24 * 60 * MIN;
    static final int AVISADOS_MAX = 400;

    /** Os disparos que já avisaram, "ref|quando". Sem prazo, a lista só tinha o corte por quantidade, que esquecia os recentes. */
    static List<String> emDia(List<String> avisados, long agora) {
        List<String> fica = new ArrayList<>();
        for (String a : avisados) {
            int t = a.indexOf('|');
            long em = agora;
            try {
                if (t > 0) em = Long.parseLong(a.substring(t + 1));
            } catch (NumberFormatException e) {
                // sem hora legível: conta a partir de agora
            }
            if (agora - em < AVISADO_MS) fica.add((t > 0 ? a.substring(0, t) : a) + "|" + Math.min(em, agora));
        }
        return new ArrayList<>(fica.subList(Math.max(0, fica.size() - AVISADOS_MAX), fica.size()));
    }

    static boolean avisado(List<String> avisados, String ref) {
        for (String a : avisados) if (a.equals(ref) || a.startsWith(ref + "|")) return true;
        return false;
    }

    /** Fica com o disparo quem chegar primeiro. Devolve a lista nova, ou null se ele já tinha dono. */
    static List<String> reivindicar(List<String> avisados, String ref, long agora) {
        if (avisado(avisados, ref)) return null;
        List<String> novo = emDia(avisados, agora);
        novo.add(ref + "|" + agora);
        return novo;
    }

    /** Não deu para mostrar: o disparo volta a ficar livre. */
    static List<String> soltar(List<String> avisados, String ref) {
        List<String> novo = new ArrayList<>();
        for (String a : avisados) if (!a.equals(ref) && !a.startsWith(ref + "|")) novo.add(a);
        return novo;
    }
}
