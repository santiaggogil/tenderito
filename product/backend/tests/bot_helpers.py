"""Constructores de updates de Telegram para probar el bot con dispatch real."""
from itertools import count

TG_USER = {"id": 123, "is_bot": False, "first_name": "Admin"}
TG_EMPLEADO = {"id": 456, "is_bot": False, "first_name": "Empleado"}
_seq = count(1)


def _chat(user):
    return {"id": user["id"], "type": "private"}


def _callback(data: str, user: dict = TG_USER) -> dict:
    n = next(_seq)
    return {"update_id": n, "callback_query": {
        "id": str(n), "from": user, "chat_instance": "ci", "data": data,
        "message": {"message_id": 50, "date": 0, "chat": _chat(user),
                    "from": {"id": 1, "is_bot": True, "first_name": "Bot"}, "text": "menu"},
    }}


def _texto(text: str, user: dict = TG_USER) -> dict:
    n = next(_seq)
    return {"update_id": n, "message": {"message_id": 100 + n, "date": 0, "chat": _chat(user), "from": user, "text": text}}


def _foto(file_id: str, user: dict = TG_USER) -> dict:
    n = next(_seq)
    tamanos = [
        {"file_id": f"{file_id}_small", "file_unique_id": f"u{n}s", "width": 90, "height": 90},
        {"file_id": file_id, "file_unique_id": f"u{n}b", "width": 800, "height": 800},
    ]
    return {"update_id": n, "message": {"message_id": 100 + n, "date": 0, "chat": _chat(user), "from": user, "photo": tamanos}}


def ultimo(api) -> tuple[str, list[str]]:
    """Texto y callback_data del último mensaje enviado o editado por el bot."""
    kwargs = api["log"][-1]
    markup = kwargs.get("reply_markup")
    botones = [b.callback_data for fila in markup.inline_keyboard for b in fila] if markup else []
    return kwargs.get("text", ""), botones
