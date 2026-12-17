"""Rotas HTTP do webhook, dashboard financeiro e envio mensal na Vercel."""

from datetime import date, datetime, timedelta  # Tipos para datas mensais e verificação do fechamento.
import hmac

from fastapi import FastAPI, Header, HTTPException, Query  # FastAPI define rotas e valida cabeçalhos e parâmetros.
from fastapi.responses import HTMLResponse  # Permite devolver o painel como página HTML.

from app.bot.telegram import enviar_mensagem  # Reutiliza o cliente do bot para enviar o resumo mensal.
from app.bot.handlers import processar_atualizacao
from app.config import settings
from app.services.dashboard import (  # Centraliza a consulta, renderização e validação dos links do painel.
    carregar_dados_mes,
    criar_link_dashboard,
    renderizar_dashboard,
    validar_token_dashboard,
)
from app.services.report import montar_mensagem_mensal  # Formata a mensagem de fechamento para o Telegram.


app = FastAPI(title="Assistente de despesas")  # Cria a aplicação ASGI que a Vercel importa.


@app.get("/api/health")  # Expõe uma verificação simples para confirmar que a função da Vercel iniciou.
def verificar_saude() -> dict[str, str]:  # Devolve somente o estado do serviço, sem revelar configurações.
    """Confirma que a aplicação está respondendo após a publicação."""
    return {"status": "ok"}  # Mantém a rota pública sem expor chaves, IDs ou dados do banco.


@app.post("/api/webhook")  # Expõe a rota que recebe mensagens e comandos do Telegram.
def receber_webhook(
    atualizacao: dict,  # FastAPI converte o corpo JSON enviado pelo Telegram em dicionário.
    segredo_recebido: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),  # Lê o cabeçalho secreto configurado no webhook.
) -> dict[str, bool]:  # Devolve uma confirmação JSON simples ao Telegram.
    """Valida o cabeçalho secreto e encaminha a atualização para o handler."""  # O segredo não é incluído na resposta.
    segredo_configurado = settings.telegram_webhook_secret  # Lê o segredo esperado do ambiente.
    if not segredo_configurado:  # Evita aceitar chamadas quando o webhook não foi configurado com segurança.
        raise HTTPException(status_code=503, detail="Webhook não configurado.")  # Indica que a rota ainda não está pronta.
    if not segredo_recebido or not hmac.compare_digest(segredo_recebido, segredo_configurado):  # Compara em tempo constante para reduzir vazamento por tempo.
        raise HTTPException(status_code=403, detail="Acesso negado.")  # Rejeita requisições sem o segredo correto.

    processar_atualizacao(atualizacao)  # Aplica o filtro de usuário e processa a mensagem.
    return {"ok": True}  # Confirma que a atualização foi tratada.


@app.get("/api/dashboard", response_class=HTMLResponse)  # Entrega o dashboard interativo para o link temporário do Telegram.
def abrir_dashboard(token: str = Query(min_length=1, max_length=2048)) -> HTMLResponse:  # Recebe o token assinado pela query string.
    """Valida o link e mostra somente o mês que foi assinado nele."""  # O navegador nunca pode escolher livremente o mês.
    mes_referencia = validar_token_dashboard(token)  # Confere assinatura, usuário vinculado e validade do link.
    if mes_referencia is None:  # Interrompe o acesso se o token tiver sido alterado ou vencido.
        raise HTTPException(status_code=403, detail="Link inválido ou expirado.")  # Não revela qual verificação falhou.
    return HTMLResponse(content=renderizar_dashboard(mes_referencia))  # Devolve o painel HTML com gráficos interativos.


@app.get("/api/cron/monthly")  # Rota consultada automaticamente pelo cron configurado em vercel.json.
def enviar_resumo_mensal(autorizacao: str | None = Header(default=None, alias="Authorization")) -> dict[str, str | bool]:  # Lê o token Bearer enviado pelo agendador.
    """No último dia do mês, envia o resumo e o link do dashboard ao usuário do bot."""  # O agendador pode chamar a rota diariamente.
    segredo_configurado = settings.cron_secret  # Lê o segredo definido no ambiente da Vercel.
    if not segredo_configurado:  # Mantém a rota fechada se o segredo não foi configurado.
        raise HTTPException(status_code=503, detail="CRON_SECRET não configurado.")  # Explica a variável ausente sem expor credenciais.
    segredo_recebido = autorizacao.removeprefix("Bearer ") if autorizacao else ""  # Extrai o valor do cabeçalho Authorization.
    if not autorizacao or not autorizacao.startswith("Bearer ") or not hmac.compare_digest(segredo_recebido, segredo_configurado):  # Valida o formato e o segredo em tempo constante.
        raise HTTPException(status_code=403, detail="Acesso negado.")  # Recusa chamadas que não vieram autorizadas.

    agora = datetime.now(settings.timezone)  # Usa o fuso de São Paulo para decidir qual é o dia atual.
    amanha = agora.date() + timedelta(days=1)  # Calcula a data seguinte para reconhecer a virada do mês.
    if amanha.month == agora.month:  # Se amanhã ainda estiver no mesmo mês, hoje não é o fechamento.
        return {"sent": False, "reason": "not_month_end"}  # Confirma que a chamada foi válida, mas não enviou relatório.

    usuario_id = settings.telegram_allowed_user_id  # O projeto envia o relatório ao usuário permitido do bot.
    if usuario_id is None:  # Não tenta enviar se ainda não há destino configurado.
        raise HTTPException(status_code=503, detail="TELEGRAM_ALLOWED_USER_ID não configurado.")  # Aponta a configuração necessária.
    mes_referencia = date(agora.year, agora.month, 1)  # Usa o primeiro dia do mês recém-fechado como referência.
    dados = carregar_dados_mes(mes_referencia)  # Consulta os gastos, salário e estimativa CDI daquele mês.
    link_dashboard = criar_link_dashboard(mes_referencia, usuario_id)  # Cria um link assinado e temporário para o mesmo mês.
    mensagem = montar_mensagem_mensal(dados, link_dashboard)  # Prepara o resumo curto que acompanha o link.
    enviar_mensagem(usuario_id, mensagem)  # Envia a mensagem ao Telegram configurado.
    return {"sent": True, "month": mes_referencia.strftime("%Y-%m")}  # Devolve um resultado simples para os logs da Vercel.
