"""Funções pequenas para enviar mensagens pela Telegram Bot API."""

import httpx

from app.config import settings


TIMEOUT_SEGUNDOS = 15  # Limita o tempo de espera para a API do Telegram.
LIMITE_MENSAGEM = 4000  # Mantém cada parte abaixo do limite de texto do Telegram.


def enviar_mensagem(chat_id: int, texto: str, parse_mode: str | None = None) -> None:  # Envia uma mensagem de texto a um chat autorizado.
    """Envia texto ao Telegram, dividindo respostas longas em mensagens menores."""  # A função não imprime URL nem token nos logs.
    token = settings.require("telegram_bot_token", "TELEGRAM_BOT_TOKEN")  # Exige o token apenas quando for enviar algo.
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"  # Monta o endpoint privado do bot.
    partes = [texto[indice:indice + LIMITE_MENSAGEM] for indice in range(0, len(texto), LIMITE_MENSAGEM)] or [""]  # Fatia respostas que ultrapassarem o limite.
    try:  # Converte erros de rede em uma falha de envio identificável.
        with httpx.Client(timeout=TIMEOUT_SEGUNDOS) as cliente:  # Reutiliza um cliente e fecha a conexão ao terminar.
            for parte in partes:  # Envia as partes em ordem para preservar o texto.
                dados = {"chat_id": chat_id, "text": parte}  # Prepara o destino e o conteúdo da mensagem.
                if parse_mode:  # Ativa formatação somente nas respostas que usam HTML seguro.
                    dados["parse_mode"] = parse_mode  # Solicita ao Telegram que renderize negrito e itálico.
                resposta = cliente.post(endpoint, json=dados)  # Faz o POST para a Telegram Bot API.
                resposta.raise_for_status()  # Detecta respostas HTTP de erro da Telegram Bot API.
    except httpx.HTTPError as erro:  # Trata falha de rede ou resposta HTTP sem expor o token.
        raise RuntimeError("Não foi possível enviar a resposta pelo Telegram.") from erro  # Informa ao handler que o envio falhou.
