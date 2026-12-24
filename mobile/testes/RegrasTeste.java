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
        ok("a[nuvem] b[pc]".equals(refs(Regras.mesclar(lista(item("a", "alarme", 60, "nuvem")), lista(item("b", "lembrete", 30)), "pc", TODOS, NADA, NADA, AGORA))), "PC apagou o alarme da nuvem");
        // com prova de remoção, cancela
        ok("".equals(refs(Regras.mesclar(lista(item("a", "alarme", 60, "nuvem")), lista(), "pc", TODOS, Arrays.asList("a"), NADA, AGORA))), "removido continuou");
        // a própria fonte deixou de listar o que só ela tinha mandado
        ok("".equals(refs(Regras.mesclar(lista(item("a", "lembrete", 60, "pc")), lista(), "pc", TODOS, NADA, NADA, AGORA))), "sobrou item que a fonte tirou");
        // a fonte que não fala daquele tipo não tira nada
        ok("a[pc]".equals(refs(Regras.mesclar(lista(item("a", "alarme", 60, "pc")), lista(), "pc", Arrays.asList("lembrete"), NADA, NADA, AGORA))), "tipo que a fonte não conhece");
        // o mesmo item nas duas fontes é um só, e sair de uma não o cancela
        List<Regras.Item> dois = Regras.mesclar(lista(item("a", "lembrete", 60, "nuvem")), lista(item("a", "lembrete", 60)), "pc", TODOS, NADA, NADA, AGORA);
        ok("a[nuvem, pc]".equals(refs(dois)), "duplicou o mesmo item");
        ok("a[nuvem]".equals(refs(Regras.semOrigem(dois, "pc"))), "desconectar do PC apagou o da nuvem");
        // a regra de lembrete não cala alarme, de nenhuma fonte
        ok("b[nuvem]".equals(refs(Regras.mesclar(lista(item("a", "lembrete", 60, "nuvem"), item("b", "alarme", 60, "nuvem")), lista(), "pc", TODOS, NADA, Arrays.asList("lembrete"), AGORA))), "regra de lembrete calou alarme");
        // o que está para tocar agora não some porque a lista já não o traz; o de ontem sai
        ok("a[pc]".equals(refs(Regras.mesclar(lista(item("a", "lembrete", 1, "pc"), item("v", "lembrete", -13 * 60, "pc")), lista(), "pc", TODOS, NADA, NADA, AGORA))), "cancelou o que ia tocar");
        ok("a[pc]".equals(refs(Regras.mesclar(lista(item("a", "lembrete", -30, "pc")), lista(), "pc", TODOS, NADA, NADA, AGORA))), "perdeu o atrasado (celular desligado na hora)");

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
                    List<String> novo = Regras.reivindicar(guardado.get(0), "x", 60);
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
        for (int i = 0; i < 80; i++) cheia = Regras.reivindicar(cheia, "r" + i, 60);
        ok(cheia.size() == 60 && cheia.contains("r79") && !cheia.contains("r0"), "limite da lista");
        // "Aa" e "BB" têm o mesmo hashCode: antes viravam a mesma notificação
        ok("Aa".hashCode() == "BB".hashCode() && Regras.reivindicar(Arrays.asList("Aa"), "BB", 60) != null, "colisão de hashCode");
        System.out.println("ok " + feitos);
    }
}
