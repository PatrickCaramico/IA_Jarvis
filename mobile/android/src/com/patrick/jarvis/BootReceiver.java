package com.patrick.jarvis;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;

/** V4.5: religa os avisos do JARVIS depois que o celular reinicia (se estiverem ligados). V9.6.3: também depois de atualizar o app. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent intent) {
        String acao = intent.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(acao) && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(acao)) return;
        SharedPreferences prefs = NotifyService.prefs(ctx);
        if (!prefs.getBoolean(NotifyService.KEY_ENABLED, false) || prefs.getString("url", "").isEmpty()) return;
        NotifyService.createChannels(ctx);
        NotifyService.start(ctx);
        Lembretes.reagendar(ctx);
    }
}
