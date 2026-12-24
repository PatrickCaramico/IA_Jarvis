"""V9.6.3: nomes das guias abertas em janelas do navegador, pela acessibilidade do Windows (UI Automation).

Chamado por backend/skills/modo_gamer/preset.py com os números das janelas nos argumentos; responde um JSON
{"<janela>": ["YouTube", "Netflix"]}. Roda num processo à parte de propósito: objetos COM criados e soltos dentro do
backend já o derrubaram (medidor de som, 08/12). Só lê: não ativa, não troca de guia e não abre nada.
"""
import json
import sys

TAB_ITEM = 50019  # UIA_TabItemControlTypeId
CONTROL_TYPE = 30003  # UIA_ControlTypePropertyId
DESCENDANTS = 4


def guias(hwnds: list[int]) -> dict[str, list[str]]:
    import comtypes.client

    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as uia

    api = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=uia.IUIAutomation)
    cond = api.CreatePropertyCondition(CONTROL_TYPE, TAB_ITEM)
    out = {}
    for h in hwnds:
        achadas = api.ElementFromHandle(h).FindAll(DESCENDANTS, cond)
        out[str(h)] = [achadas.GetElement(i).CurrentName or "" for i in range(achadas.Length)]
    return out


if __name__ == "__main__":
    print(json.dumps(guias([int(a) for a in sys.argv[1:]])))
