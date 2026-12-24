"""V4.3: triagem de e-mail para o briefing (IMAP, somente leitura).

Lê só os cabeçalhos (remetente, assunto, data) das últimas horas com BODY.PEEK, então nada é
marcado como lido. A senha fica no .env (EMAIL_IMAP_PASSWORD) e nunca vai para a tela nem para o log.
"""
import imaplib
import logging
import re
import unicodedata
from datetime import datetime
from email.header import decode_header, make_header
from contextlib import contextmanager
from email.utils import parseaddr

from config import settings

log = logging.getLogger("jarvis.email_triage")


# Assuntos que pedem uma ação sua (pagamento, prazo, confirmação, segurança)
_ACTION_WORDS = (
    "fatura", "boleto", "pagamento", "vencimento", "vence", "prazo", "urgente", "acao necessaria",
    "confirme", "confirmar", "verifique", "assinatura", "renovacao", "pendente", "atrasad",
    "seguranca", "senha", "acesso", "codigo", "aprovacao", "responder", "convite",
)
# Remetentes automáticos que quase nunca pedem ação (promoções, redes sociais)
_NOISE_WORDS = ("newsletter", "promo", "oferta", "desconto", "noreply-marketing", "no-reply@marketing")


def do_dono() -> bool:
    """V9.6.3: a conta do .env é do dono do PC; em outro perfil o e-mail dele não existe."""
    from modules import profiles

    return profiles.is_owner_active()


def configured() -> bool:
    return do_dono() and conectado()


def conectado() -> bool:
    """A conta está no .env, seja quem for que está na central (a conferência de fundo avisa o celular do dono)."""
    return bool(settings.EMAIL_IMAP_HOST and settings.EMAIL_IMAP_USER and settings.EMAIL_IMAP_PASSWORD)


def _decode(value: str) -> str:
    try:
        return str(make_header(decode_header(value or ""))).strip()
    except Exception:  # noqa: BLE001 - cabeçalho malformado
        return (value or "").strip()


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _sender_name(raw_from: str) -> str:
    name, addr = parseaddr(_decode(raw_from))
    if name:
        return name.strip('"')
    domain = addr.split("@")[-1] if "@" in addr else addr
    return domain.split(".")[0].capitalize() if domain else "Remetente"


def classify(sender: str, subject: str) -> bool:
    """True quando o e-mail parece exigir uma ação sua."""
    text = _norm(f"{sender} {subject}")
    if any(w in text for w in _NOISE_WORDS):
        return False
    return any(w in text for w in _ACTION_WORDS)


def summarize(headers: list[dict]) -> dict:
    """Monta a triagem a partir de cabeçalhos já lidos: {received, to_act, items}."""
    action = [h for h in headers if h.get("agir", classify(h["sender"], h["subject"]))]
    action.sort(key=lambda h: h.get("date") or "", reverse=True)
    items = [
        {"sender": h["sender"], "summary": re.sub(r"\s+", " ", h["subject"])[:110] or "(sem assunto)"}
        for h in action
    ]
    return {"received": len(headers), "to_act": len(action), "items": items}


@contextmanager
def conectar():
    """Conexão IMAP com prazo (a mesma para o briefing e para modules/caixa_entrada.py)."""
    from modules import servicos

    try:
        conn = imaplib.IMAP4_SSL(settings.EMAIL_IMAP_HOST, timeout=12)
    except Exception as exc:
        servicos.anotar("email", exc)  # V9.6.3: a página Fontes de dados diz se o e-mail responde
        raise
    try:
        try:
            conn.login(settings.EMAIL_IMAP_USER, settings.EMAIL_IMAP_PASSWORD)
        except Exception as exc:
            servicos.anotar("email", exc)
            raise
        servicos.anotar("email")
        yield conn
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


def fetch_recent_headers() -> list[dict]:
    """Cabeçalhos da caixa de entrada nas últimas EMAIL_LOOKBACK_HOURS horas.
    V9.6.3: já com a classificação do guardião da caixa, para o briefing e "como está meu e-mail?" não discordarem."""
    from modules import caixa_entrada

    return [{"sender": m["de"], "subject": m["assunto"], "date": datetime.fromtimestamp(m["ts"]).isoformat() if m["ts"] else "",
             "agir": caixa_entrada.interrompe(m)} for m in caixa_entrada.ler(settings.EMAIL_LOOKBACK_HOURS / 24)]


def triage() -> dict:
    """Triagem pronta para o card: {connected, received, to_act, items, error?}."""
    if not configured():
        return {"connected": False, "received": 0, "to_act": 0, "items": []}
    try:
        return {"connected": True, **summarize(fetch_recent_headers())}
    except (imaplib.IMAP4.error, OSError) as exc:
        log.warning("Falha na triagem de e-mail: %s", type(exc).__name__)
        return {"connected": True, "received": 0, "to_act": 0, "items": [], "error": "Não consegui acessar a caixa de entrada."}
