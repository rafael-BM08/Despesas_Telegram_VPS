"""Executa o bot localmente usando long polling, sem Vercel ou URL pública."""

import argparse  # Lê opções como a remoção explícita de um webhook já configurado.
import json  # Codifica os tipos de atualização solicitados ao Telegram.
import logging  # Registra andamento e falhas sem imprimir credenciais.
import time  # Aguarda antes de repetir uma chamada que falhou.

import httpx  # Faz chamadas HTTPS à Telegram Bot API.

from app.bot.handlers import processar_atualizacao  # Reutiliza os mesmos comandos do webhook da Vercel.
from app.config import settings  # Carrega o token do bot a partir do .env local.


logger = logging.getLogger("telegram_polling")  # Mantém as mensagens deste modo local identificáveis.
TEMPO_ESPERA_SEGUNDOS = 25  # Telegram segura a requisição por até 25 segundos aguardando mensagens.
TIMEOUT_HTTP_SEGUNDOS = TEMPO_ESPERA_SEGUNDOS + 10  # Dá margem para rede além do tempo de long polling.
PAUSA_APOS_FALHA_SEGUNDOS = 5  # Evita chamadas repetidas rápidas durante uma falha temporária.


def _chamar_api(cliente: httpx.Client, token: str, metodo: str, dados: dict | None = None) -> dict:  # Faz uma chamada autenticada à API.
    """Chama um método da Telegram Bot API sem revelar o token em mensagens de log."""  # Todos os erros são apresentados sem incluir a URL privada.
    url = f"https://api.telegram.org/bot{token}/{metodo}"  # Monta o endpoint com a credencial mantida somente em memória.
    try:  # Oculta a URL autenticada caso ocorra uma falha de rede ou HTTP.
        resposta = cliente.post(url, json=dados) if dados is not None else cliente.get(url)  # Usa POST para alterações e GET para consultas.
        resposta.raise_for_status()  # Interrompe em respostas HTTP de erro.
    except httpx.HTTPError:  # Não deixa a exceção original imprimir a URL que contém o token.
        raise RuntimeError("Falha de comunicação com a Telegram Bot API.") from None  # Retorna uma mensagem sem credencial.
    resultado = resposta.json()  # Converte a resposta JSON em um dicionário.
    if not resultado.get("ok"):  # Confere também os erros informados dentro de uma resposta HTTP 200.
        descricao = resultado.get("description", "erro sem descrição")  # Obtém uma explicação devolvida pelo Telegram.
        raise RuntimeError(f"Telegram Bot API: {descricao}")  # Propaga o erro sem mostrar o token.
    return resultado  # Devolve o resultado validado ao chamador.


def _preparar_webhook(cliente: httpx.Client, token: str, remover_webhook: bool) -> None:  # Garante que getUpdates não conflite com webhook.
    """Recusa polling se houver webhook ou o remove somente com opção explícita."""  # Telegram permite escolher um modo de recebimento por vez.
    informacoes = _chamar_api(cliente, token, "getWebhookInfo").get("result", {})  # Consulta se o bot já tem um webhook ativo.
    url_webhook = informacoes.get("url", "")  # Lê apenas o endereço; a API não devolve o segredo do webhook.
    if not url_webhook:  # Sem webhook, o long polling pode começar normalmente.
        return  # Não altera a configuração atual do bot.
    if not remover_webhook:  # Evita desativar um webhook sem uma instrução explícita.
        raise RuntimeError("Este bot já tem um webhook. Para trocar temporariamente para polling, rode com --remover-webhook.")  # Explica como continuar.
    _chamar_api(cliente, token, "deleteWebhook", {"drop_pending_updates": False})  # Remove o webhook e preserva mensagens ainda pendentes.
    logger.info("Webhook removido. O bot passará a receber mensagens por polling local.")  # Informa a mudança sem imprimir o endereço.


def executar_polling(remover_webhook: bool = False) -> None:  # Inicia o ciclo de recebimento local.
    """Busca mensagens do Telegram e encaminha cada uma ao handler existente."""  # O processo fica ativo até ser interrompido com Ctrl+C.
    token = str(settings.require("telegram_bot_token", "TELEGRAM_BOT_TOKEN"))  # Exige o token novo guardado no .env local.
    timeout = httpx.Timeout(TIMEOUT_HTTP_SEGUNDOS)  # Define um timeout maior que o long polling do Telegram.
    offset: int | None = None  # Telegram começa pelas atualizações ainda não confirmadas.

    with httpx.Client(timeout=timeout) as cliente:  # Reutiliza conexões e as fecha ao encerrar.
        _preparar_webhook(cliente, token, remover_webhook)  # Confere a exclusividade entre webhook e polling.
        logger.info("Bot local ativo. Envie /start no Telegram; use Ctrl+C para encerrar.")  # Orienta o usuário sem exibir credenciais.

        while True:  # Mantém o bot consultando o Telegram enquanto o processo estiver aberto.
            try:  # Captura falhas de rede para permitir nova tentativa.
                parametros = {  # Define o long polling e os tipos de atualização processados pelo projeto.
                    "timeout": TEMPO_ESPERA_SEGUNDOS,  # Faz a chamada aguardar novas mensagens por até 25 segundos.
                    "allowed_updates": json.dumps(["message", "edited_message"]),  # Limita a resposta aos tipos já tratados pelo handler.
                }  # Finaliza os parâmetros da consulta.
                if offset is not None:  # Inclui um offset depois de receber a primeira mensagem.
                    parametros["offset"] = offset  # Confirma as atualizações anteriores e solicita as seguintes.
                atualizacoes = _chamar_api(cliente, token, "getUpdates", parametros).get("result", [])  # Busca mensagens pendentes.
                for atualizacao in atualizacoes:  # Processa cada mensagem devolvida pelo Telegram.
                    identificador = atualizacao.get("update_id")  # Lê o identificador usado para confirmar a atualização.
                    try:  # Encaminha a mensagem ao mesmo fluxo usado no endpoint da Vercel.
                        processar_atualizacao(atualizacao)  # Executa comandos e texto respeitando o usuário autorizado.
                    except Exception as erro:  # Evita que uma mensagem com falha derrube o processo local inteiro.
                        logger.error("Falha ao processar uma atualização (%s).", type(erro).__name__)  # Não imprime tracebacks que possam expor URLs ou dados sensíveis.
                    finally:  # Avança o offset para não processar a mesma mensagem indefinidamente.
                        if isinstance(identificador, int):  # Confere se o Telegram enviou um identificador válido.
                            offset = identificador + 1  # Na próxima consulta, pede somente atualizações posteriores.
            except (httpx.HTTPError, ValueError, RuntimeError):  # Trata erros HTTP, JSON ou rejeição da Bot API.
                logger.warning("Não consegui consultar o Telegram. Vou tentar novamente em alguns segundos.")  # Evita registrar URLs com token.
                time.sleep(PAUSA_APOS_FALHA_SEGUNDOS)  # Espera antes de fazer outra tentativa.


def main() -> None:  # Prepara a execução pela linha de comando.
    """Permite iniciar polling e remover webhook somente quando a opção for fornecida."""  # A opção evita alterar o webhook por acidente.
    analisador = argparse.ArgumentParser(description="Executa o bot Telegram localmente por long polling.")  # Cria a interface simples do comando.
    analisador.add_argument("--remover-webhook", action="store_true", help="Remove o webhook ativo e muda para polling local.")  # Torna a troca de modo uma decisão explícita.
    argumentos = analisador.parse_args()  # Lê as opções informadas pelo usuário.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")  # Exibe instruções e erros sem dados secretos.
    logging.getLogger("httpx").setLevel(logging.WARNING)  # Evita que URLs da Bot API com o token apareçam nos logs HTTP.
    logging.getLogger("httpcore").setLevel(logging.WARNING)  # Evita logs detalhados de transporte HTTP.
    executar_polling(remover_webhook=argumentos.remover_webhook)  # Inicia o recebimento das mensagens.


if __name__ == "__main__":  # Executa este código quando o módulo é iniciado diretamente.
    main()  # Inicia o bot local por polling.
