package com.patrick.jarvis;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

/** Testes das decisões do app. Rodam no PC, sem Android: backend/tests/test_android_regras_963.py compila e executa. */
public class RegrasTeste {
    private static final long AGORA = 1_800_000_000_000L;
    private static final List<String> TODOS = Arrays.asList("lembrete", "alarme");
    private static final List<String> NADA = Collections.emptyList();
    private static final long LONGE = AGORA + 7 * 24 * 60 * Regras.MIN;
    private static int feitos = 0;

    private static void ok(boolean certo, String oque) {
        if (!certo) throw new AssertionError(oque);
        feitos++;
    }

    private static Regras.Item item(String ref, String tipo, long emMin, String... origens) {
        Regras.Item i = new Regras.Item();
        i.ref = ref;
        i.tipo = tipo;
        i.quando = AGORA + emMin * Regras.MIN;
        i.origens.addAll(Arrays.asList(origens));
        return i;
    }

    private static List<Regras.Item> lista(Regras.Item... i) {
        return new ArrayList<>(Arrays.asList(i));
    }

    private static String refs(List<Regras.Item> itens) {
        StringBuilder sb = new StringBuilder();
        for (Regras.Item i : itens) sb.append(i.ref).append(i.origens).append(' ');
        return sb.toString().trim();
    }

    public static void main(String[] args) throws Exception {
        // uma fonte não cancela o que veio da outra
        ok("a[nuvem] b[pc]".equals(refs(Regras.mesclar(lista(item("a", "alarme", 60, "nuvem")), lista(item("b", "lembrete", 30)), "pc", TODOS, NADA, LONGE, AGORA))), "PC apagou o alarme da nuvem");
        // com prova de remoção, cancela
        ok("".equals(refs(Regras.mesclar(lista(item("a", "alarme", 60, "nuvem")), lista(), "pc", TODOS, Arrays.asList("a"), LONGE, AGORA))), "removido continuou");
        // a própria fonte deixou de listar o que só ela tinha mandado
        ok("".equals(refs(Regras.mesclar(lista(item("a", "lembrete", 60, "pc")), lista(), "pc", TODOS, NADA, LONGE, AGORA))), "sobrou item que a fonte tirou");
        // a fonte que não fala daquele tipo não tira nada
        ok("a[pc]".equals(refs(Regras.mesclar(lista(item("a", "alarme", 60, "pc")), lista(), "pc", Arrays.asList("lembrete"), NADA, LONGE, AGORA))), "tipo que a fonte não conhece");
        // o mesmo item nas duas fontes é um só, e sair de uma não o cancela
        List<Regras.Item> dois = Regras.mesclar(lista(item("a", "lembrete", 60, "nuvem")), lista(item("a", "lembrete", 60)), "pc", TODOS, NADA, LONGE, AGORA);
        ok("a[nuvem, pc]".equals(refs(dois)), "duplicou o mesmo item");
        ok("a[nuvem]".equals(refs(Regras.semOrigem(dois, "pc"))), "desconectar do PC apagou o da nuvem");
        // fora do que a lista cobre (30 itens, 7 dias), faltar nela não é prova; com a prova, sai
        long ate = AGORA + 60 * Regras.MIN;
        ok("a[pc]".equals(refs(Regras.mesclar(lista(item("a", "lembrete", 90, "pc")), lista(item("b", "lembrete", -900)), "pc", TODOS, NADA, ate, AGORA)).replaceAll(" ?b\\[pc\\]", "")), "o corte da lista cancelou um lembrete");
        ok("".equals(refs(Regras.mesclar(lista(item("a", "lembrete", 90, "pc")), lista(), "pc", TODOS, Arrays.asList("a"), ate, AGORA))), "a prova não cancelou além do corte");
        List<Regras.Item> trinta = new ArrayList<>();
        for (int n = 0; n < 30; n++) trinta.add(item("t" + n, "lembrete", 10 + n));
        ok(Regras.prazo(0, trinta, AGORA) == AGORA + 39 * Regras.MIN - 1 && Regras.prazo(0, lista(), AGORA) == LONGE && Regras.prazo(5, trinta, AGORA) == 5, "prazo do servidor antigo");
        // o que está para tocar agora não some porque a lista já não o traz; o de ontem sai
        ok("a[pc]".equals(refs(Regras.mesclar(lista(item("a", "lembrete", 1, "pc"), item("v", "lembrete", -13 * 60, "pc")), lista(), "pc", TODOS, NADA, LONGE, AGORA))), "cancelou o que ia tocar");
        ok("a[pc]".equals(refs(Regras.mesclar(lista(item("a", "lembrete", -30, "pc")), lista(), "pc", TODOS, NADA, LONGE, AGORA))), "perdeu o atrasado (celular desligado na hora)");

        // falha: espera crescente, com teto
        ok(Regras.espera(15 * Regras.MIN, 0) == 15 * Regras.MIN, "sem falha");
        ok(Regras.espera(60 * Regras.MIN, 1) == 15 * Regras.MIN && Regras.espera(60 * Regras.MIN, 3) == 60 * Regras.MIN, "recuo");
        ok(Regras.espera(15 * Regras.MIN, 50) == 240 * Regras.MIN, "teto do recuo");
        ok(!Regras.podeConferir(AGORA - 30_000, AGORA, 2 * Regras.MIN) && Regras.podeConferir(AGORA - 3 * Regras.MIN, AGORA, 2 * Regras.MIN), "abrir e fechar");
        ok(Regras.podeConferir(AGORA + 999_999, AGORA, 2 * Regras.MIN), "relógio do celular voltou no tempo");

        // visto com a central aberta
        String j = Regras.fechar(Regras.abrir("", 100), 200);
        ok(Regras.visto(j, 150) && !Regras.visto(j, 250) && !Regras.visto(j, 50), "janela fechada");
        j = Regras.abrir(j, 300);
        ok(Regras.visto(j, 999) && !Regras.visto(j, 250) && j.equals(Regras.abrir(j, 400)), "janela aberta");
        ok(!Regras.visto(Regras.aoIniciar(j), 999) && Regras.visto(Regras.aoIniciar(j), 150) && Regras.aoIniciar("5-").isEmpty(), "janela de um app encerrado");
        ok(Regras.fechar("", 10).isEmpty() && !Regras.visto("", 10), "sem janela");
        for (int i = 0; i < 100; i++) j = Regras.abrir(Regras.fechar(j, 1000 + i * 10), 1005 + i * 10);
        ok(j.split(";").length <= 20 && Regras.visto(j, 5000), "janelas sem limite");

        // reivindicação: o alarme local e a consulta chegam juntos, só um avisa
        final Object trava = new Object();
        final List<List<String>> guardado = new ArrayList<>();
        guardado.add(new ArrayList<>());
        final AtomicInteger avisos = new AtomicInteger();
        Thread[] t = new Thread[16];
        for (int i = 0; i < t.length; i++) {
            t[i] = new Thread(() -> {
                synchronized (trava) {
                    List<String> novo = Regras.reivindicar(guardado.get(0), "x", AGORA);
                    if (novo != null) {
                        guardado.set(0, novo);
                        avisos.incrementAndGet();
                    }
                }
            });
            t[i].start();
        }
        for (Thread x : t) x.join();
        ok(avisos.get() == 1, "avisou mais de uma vez");
        List<String> cheia = new ArrayList<>();
        for (int i = 0; i < 80; i++) cheia = Regras.reivindicar(cheia, "r" + i, AGORA + i);
        ok(Regras.avisado(cheia, "r0") && Regras.reivindicar(cheia, "r0", AGORA + 90) == null, "esqueceu um disparo recente");
        ok(!Regras.avisado(Regras.emDia(cheia, AGORA + 11 * 24 * 60 * Regras.MIN), "r0"), "disparo antigo não expirou");
        ok(Regras.avisado(Regras.emDia(Arrays.asList("velho"), AGORA), "velho"), "lista da versão anterior se perdeu");
        ok(!Regras.avisado(Regras.soltar(cheia, "r5"), "r5") && Regras.avisado(Regras.soltar(cheia, "r5"), "r50"), "soltar o que não apareceu");
        // "Aa" e "BB" têm o mesmo hashCode: antes viravam a mesma notificação
        ok("Aa".hashCode() == "BB".hashCode() && Regras.reivindicar(Arrays.asList("Aa"), "BB", AGORA) != null, "colisão de hashCode");

        // abrir o app não fura a espera das falhas; sem falha, vale o mínimo de sempre
        ok(!Regras.podeAoAbrir(AGORA - 10 * Regras.MIN, AGORA, 2 * Regras.MIN, 3, AGORA + 50 * Regras.MIN), "abrir furou a espera");
        ok(Regras.podeAoAbrir(AGORA - 10 * Regras.MIN, AGORA, 2 * Regras.MIN, 0, AGORA + 50 * Regras.MIN), "sem falha, abrir confere");
        ok(Regras.podeAoAbrir(AGORA - 10 * Regras.MIN, AGORA, 2 * Regras.MIN, 3, AGORA - 1), "a espera acabou");
        ok(Regras.podeAoAbrir(0, AGORA, 2 * Regras.MIN, 3, AGORA + 99 * 60 * Regras.MIN), "relógio que voltou no tempo prendeu a consulta");

        // renovar a entrada da nuvem não é outra conta; entrar depois de "sair de todos" é
        ok(!Regras.outraConta("10.1.a", "20.1.b") && Regras.outraConta("10.1.a", "20.2.b") && Regras.outraConta("10.a", "20.1.b"), "outra conta");
        ok(!Regras.outraConta("", "20.1.b") && !Regras.outraConta("10.1.a", "10.1.a"), "primeira entrada");

        // desconectar tira só o que é daquela fonte
        List<String> duas = new ArrayList<>(Arrays.asList("pc", "nuvem"));
        ok(Regras.sai("pc-3", new ArrayList<>(), "pc") && !Regras.sai("nuvem-3", new ArrayList<>(), "pc") && !Regras.sai("sessao-pc", new ArrayList<>(), "pc"), "tirou aviso da outra fonte");
        ok(!Regras.sai("lembrete-x", duas, "pc") && duas.size() == 1 && Regras.sai("lembrete-x", duas, "nuvem"), "lembrete das duas fontes");

        ok(Regras.naValidade(AGORA - 1, AGORA, 10) && !Regras.naValidade(AGORA - 10, AGORA, 10), "prazo do aviso guardado");
        ok(Regras.hora(Double.NaN, AGORA) == AGORA && Regras.hora(1_800_000_000.0, 5) == AGORA, "aviso sem hora");
        ok(!Regras.visto("lixo-x;-;5-;", 1), "janela estragada");
        // notificações bloqueadas: nada anda nem se perde; liberadas, cada aviso aparece uma vez
        final boolean[] livre = {false};
        final long[] cursor = {4};
        final List<Long> apareceu = new ArrayList<>();
        final long[] fila = {5, 6, 7}; // o 5 é "resumo": não vira notificação e não prende a fila
        for (int volta = 0; volta < 5; volta++) {
            if (volta == 2) livre[0] = true;
            final long desde = cursor[0];
            int n = 0;
            for (long id : fila) if (id > desde) n++;
            final long[] vieram = Arrays.copyOfRange(fila, fila.length - n, fila.length);
            boolean todos = Regras.percorrer(vieram, desde, new Regras.Fila() {
                @Override
                public boolean tratar(int i) {
                    if (vieram[i] == 5) return true;
                    if (livre[0]) apareceu.add(vieram[i]);
                    return livre[0];
                }

                @Override
                public void andou(long id) {
                    cursor[0] = id;
                }
            });
            ok(todos == livre[0] && cursor[0] == (livre[0] ? 7 : 5), "cursor com as notificações " + (livre[0] ? "liberadas" : "bloqueadas"));
        }
        ok(apareceu.equals(Arrays.asList(6L, 7L)), "aviso perdido ou repetido depois de liberar: " + apareceu);
        // V9.6.7: recusar também prova que o PC está ligado; quem não é o JARVIS não prova nada
        final String json = "application/json";
        ok(Regras.leitura(200, json, "{\"status\":\"ok\",\"boot_id\":\"x\"}").equals("respondeu"), "PC respondendo");
        ok(Regras.leitura(403, json, "{\"code\":\"https_required\"}").equals("https"), "PC que pede https está ligado");
        ok(Regras.leitura(403, json, "{\"code\":\"locked\"}").equals("respondeu"), "central bloqueada");
        ok(Regras.leitura(401, json, "{\"code\":\"unauthorized\"}").equals("chave") && Regras.leitura(429, json, "{\"code\":\"blocked\"}").equals("chave"), "chave recusada");
        ok(Regras.leitura(200, "text/html", "boot_id").equals("nada") && Regras.leitura(200, json, "{}").equals("nada")
                && Regras.leitura(401, json, "{}").equals("nada") && Regras.leitura(500, json, "{\"code\":1}").equals("nada") && Regras.leitura(200, null, null).equals("nada"), "outro aparelho no endereço do PC");
        for (String m : new String[]{"respondeu", "https", "chave", "certificado"}) ok(Regras.estadoPc(m, 600).equals("ligado"), "nuvem velha não desmente a rede: " + m);
        ok(Regras.estadoPc("nada", 0).equals("ligado") && Regras.estadoPc("nada", 5).equals("ligado"), "PC falando com a nuvem");
        ok(Regras.estadoPc("nada", 6).equals("sem_contato") && Regras.estadoPc("nada", -1).equals("nao_confirmado"), "sem sinal e sem medida");
        List<String> reg = new ArrayList<>();
        reg = Regras.registrar(reg, "ligado", "respondeu", 1);
        ok(Regras.registrar(reg, "ligado", "respondeu", 2) == reg, "sem troca, sem linha nova");
        for (int i = 0; i < 100; i++) reg = Regras.registrar(reg, i % 2 == 0 ? "sem_contato" : "ligado", "nada", 10 + i);
        ok(reg.size() == Regras.REGISTRO_MAX && reg.get(reg.size() - 1).equals("109|ligado|nada"), "registro curto, o mais novo no fim");
        ok(Regras.dizNuvem("nuvem", false) && !Regras.dizNuvem("nuvem", true) && !Regras.dizNuvem("pc", false) && !Regras.dizNuvem("", false), "rótulo da nuvem");
        System.out.println("ok " + feitos);
    }
}
