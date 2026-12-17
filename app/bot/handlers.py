"""Autentica e encaminha atualizações recebidas do Telegram."""

import re  # Valida entradas monetárias em formato brasileiro antes de gravar.
import logging  # Registra falhas do agente sem expor mensagens que possam conter dados sensíveis.
import unicodedata  # Permite reconhecer nomes de meses com ou sem acentos.
from datetime import date, datetime, timedelta  # Determina a competência atual e períodos relativos.
from calendar import monthrange  # Calcula o último dia ao montar resumo de um mês já encerrado.
from decimal import Decimal, InvalidOperation  # Lê valores de salário sem imprecisão de ponto flutuante.

from app.bot.telegram import enviar_mensagem
from app.config import settings
from app.db.income import registrar_salario
from app.services.dashboard import carregar_dados_mes, criar_link_dashboard
from app.services.report import montar_resumo_solicitado


_PADRAO_VALOR_SALARIO = re.compile(r"^(?:R\$)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?$", re.IGNORECASE)  # Aceita 5200, 5200,50 e 5.200,50.
logger = logging.getLogger(__name__)  # Identifica os avisos emitidos por este módulo.
_MESES = {  # Mapeia nomes de mês em português para números de calendário.
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}


def _pedido_de_resumo(texto: str) -> bool:
    """Reconhece /resumo e pedidos escritos de resumo ou balanço mensal."""
    normalizado = unicodedata.normalize("NFD", texto.casefold())
    normalizado = "".join(caractere for caractere in normalizado if unicodedata.category(caractere) != "Mn")
    return comando_inicial(texto) == "/resumo" or bool(re.search(r"\b(resumo|balanco|dashboard|painel|mes passado|mes anterior)\b", normalizado))


def comando_inicial(texto: str) -> str:
    """Extrai o primeiro comando, ignorando eventual @nome_do_bot."""
    return texto.strip().split(maxsplit=1)[0].split("@", maxsplit=1)[0].lower()


def _mes_solicitado(texto: str, hoje: date) -> date:
    """Lê período relativo, mês/ano ou nome do mês; se não houver, usa o mês atual."""
    normalizado = unicodedata.normalize("NFD", texto.casefold())
    normalizado = "".join(caractere for caractere in normalizado if unicodedata.category(caractere) != "Mn")
    primeiro_dia_atual = hoje.replace(day=1)
    if re.search(r"\b(mes passado|mes anterior|ultimo mes)\b", normalizado):
        return (primeiro_dia_atual - timedelta(days=1)).replace(day=1)
    if re.search(r"\b(mes retrasado|dois meses atras)\b", normalizado):
        mes_anterior = (primeiro_dia_atual - timedelta(days=1)).replace(day=1)
        return (mes_anterior - timedelta(days=1)).replace(day=1)
    ano_mes = re.search(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])\b", texto)
    if ano_mes:
        return date(int(ano_mes.group(1)), int(ano_mes.group(2)), 1)
    correspondencia = re.search(r"\b(0?[1-9]|1[0-2])[/.-](20\d{2})\b", texto)
    if correspondencia:
        return date(int(correspondencia.group(2)), int(correspondencia.group(1)), 1)
    for nome_mes, numero_mes in _MESES.items():
        if re.search(rf"\b{nome_mes}\b", normalizado):
            ano = re.search(r"\b(20\d{2})\b", texto)
            ano_referencia = int(ano.group(1)) if ano else hoje.year
            if ano is None and numero_mes > hoje.month:
                ano_referencia -= 1
            return date(ano_referencia, numero_mes, 1)
    return primeiro_dia_atual


def _ler_valor_salario(texto: str) -> Decimal:  # Converte o argumento do comando em Decimal.
    """Lê um valor em reais no padrão brasileiro e rejeita valores inválidos."""  # Não aceita texto adicional para evitar interpretar o valor errado.
    valor_limpo = re.sub(r"\s+", "", texto.strip()).replace("R$", "").replace("r$", "")  # Remove espaços e símbolo monetário opcional.
    correspondencia = _PADRAO_VALOR_SALARIO.fullmatch(valor_limpo)  # Confere o formato inteiro, incluindo separadores.
    if correspondencia is None:  # Rejeita formatos incompletos, negativos ou ambíguos.
        raise ValueError("Use o formato /salario 5200 ou /salario 5.200,50.")  # Mostra exemplos compatíveis com reais.
    parte_inteira, centavos = correspondencia.groups()  # Separa reais e centavos.
    reais_sem_separador = parte_inteira.replace(".", "")  # Remove pontos usados como separador de milhar.
    texto_decimal = f"{reais_sem_separador}.{(centavos or '00').ljust(2, '0')}"  # Converte a vírgula decimal para o formato aceito pelo Decimal.
    try:  # Faz a conversão com precisão decimal exata.
        valor = Decimal(texto_decimal)  # Cria o valor monetário sem usar float.
    except InvalidOperation as erro:  # Protege contra qualquer texto que ainda não possa virar número.
        raise ValueError("Não consegui interpretar esse valor. Exemplo: /salario 5.200,50.") from erro  # Retorna uma instrução clara.
    if valor <= 0:  # Salário deve ser maior que zero conforme a tabela.
        raise ValueError("O salário precisa ser maior que zero.")  # Evita tentar gravar um valor inválido.
    return valor  # Devolve o valor validado para a gravação.


def _formatar_reais(valor: Decimal) -> str:  # Formata o salário no padrão monetário brasileiro.
    """Retorna um valor como R$ 5.200,00."""  # A formatação é apenas visual e não altera o Decimal.
    formatado = f"{valor:,.2f}"  # Formata com duas casas e separadores padrão em inglês.
    return f"R$ {formatado.replace(',', 'X').replace('.', ',').replace('X', '.')}"  # Converte os separadores para o padrão brasileiro.


def _responder_comando_salario(texto: str) -> str:  # Registra ou atualiza o salário do mês atual.
    """Salva o salário para a competência atual sem exigir dia ou mês no comando."""  # A tabela continua usando o primeiro dia como chave mensal.
    partes = texto.strip().split(maxsplit=1)  # Separa o comando do valor informado.
    if len(partes) < 2 or not partes[1].strip():  # Detecta quando o usuário enviou somente /salario.
        return "Informe o valor do salário. Exemplo: /salario 5.200,50"  # Orienta o formato que o comando espera.
    try:  # Valida e grava o salário informado.
        valor_salario = _ler_valor_salario(partes[1])  # Converte a quantia para Decimal.
    except ValueError as erro:  # Trata erros de formato ou de valor com uma resposta amigável.
        return str(erro)  # Devolve a orientação sem chamar o banco.
    mes_atual = datetime.now(settings.timezone).date().replace(day=1)  # Associa o salário ao mês atual no fuso do projeto.
    registro = registrar_salario(mes_atual, valor_salario)  # Insere ou atualiza o salário desse mês.
    return f"✅ <b>Salário de {_formatar_reais(registro['valor_salario'])} salvo em {registro['mes_referencia']:%m/%Y}.</b>"  # Confirma a competência e o valor no estilo do Telegram.


def processar_atualizacao(atualizacao: dict) -> None:  # Processa uma atualização JSON recebida pelo webhook.
    """Ignora remetentes não autorizados e responde a comandos ou texto livre."""  # O identificador é conferido antes de chamar o agente.
    mensagem = atualizacao.get("message") or atualizacao.get("edited_message")  # Aceita mensagem nova ou editada.
    if not isinstance(mensagem, dict):  # Atualizações sem mensagem de texto não precisam de resposta.
        return  # Encerra sem enviar mensagens.

    remetente = mensagem.get("from", {})  # O Telegram informa quem escreveu em `from`.
    chat = mensagem.get("chat", {})  # O destino da resposta vem do objeto `chat`.
    texto = mensagem.get("text")  # Este handler atende texto; arquivos e stickers são ignorados.
    if not isinstance(texto, str) or not texto.strip():  # Rejeita mensagens sem texto útil.
        return  # Encerra sem chamar o modelo.

    usuario_permitido = settings.telegram_allowed_user_id  # Obtém a única conta autorizada a usar o bot.
    if usuario_permitido is None or remetente.get("id") != usuario_permitido:  # Nega por padrão quando o ID não está configurado ou diverge.
        return  # Não revela a existência nem o estado do bot a outros usuários.

    chat_id = chat.get("id")  # Recupera o destino para a resposta.
    if not isinstance(chat_id, int):  # Confere se a atualização tem um destino válido.
        return  # Encerra para evitar chamada inválida à API do Telegram.

    comando = comando_inicial(texto)  # Extrai o comando, removendo eventual sufixo do nome do bot.
    modo_parse_mensagem = None  # Mensagens simples continuam em texto puro por padrão.
    if comando == "/start":  # Responde ao comando inicial sem gastar uma chamada de IA.
        resposta = "Olá! Posso registrar despesas e investimentos, salvar o salário do mês com /salario 5.200,50, consultar o resumo com /resumo e estimar rendimentos pelo CDI."  # Explica os principais comandos e inclui o formato do salário.
    elif comando == "/salario":  # Registra o salário do mês corrente sem chamar o modelo de IA.
        modo_parse_mensagem = "HTML"  # Permite renderizar o destaque da confirmação.
        resposta = _responder_comando_salario(texto)  # Valida o valor e salva a competência atual.
    elif _pedido_de_resumo(texto):  # Consulta o resumo diretamente para que a data e os valores não dependam da IA.
        hoje = datetime.now(settings.timezone).date()  # Usa a data real no fuso configurado para o projeto.
        mes_referencia = _mes_solicitado(texto, hoje)  # Aceita mês/ano ou nome do mês; por padrão usa o mês atual.
        ultimo_dia = date(mes_referencia.year, mes_referencia.month, monthrange(mes_referencia.year, mes_referencia.month)[1])  # Descobre o fechamento do mês solicitado.
        data_consulta = min(hoje, ultimo_dia) if mes_referencia.year == hoje.year and mes_referencia.month == hoje.month else ultimo_dia  # Mostra a data de hoje no mês atual ou o fechamento nos meses passados.
        etapa_resumo = "consulta dos dados"  # Ajuda a localizar falhas sem registrar valores ou credenciais.
        try:  # Consulta registros salvos na mesma base que alimenta o dashboard.
            dados = carregar_dados_mes(mes_referencia)  # Obtém totais, salário, aportes e rendimento calculados pelo projeto.
            link_dashboard = None  # O link só pode ser criado quando o domínio público e os segredos estiverem configurados.
            if settings.public_app_url and settings.dashboard_secret and usuario_permitido:
                try:  # Um link indisponível não impede o envio do resumo em texto.
                    link_dashboard = criar_link_dashboard(mes_referencia, usuario_permitido)  # Cria o link do mesmo mês consultado.
                except Exception as erro:  # Mantém o resumo disponível se houver configuração incompleta do painel.
                    logger.warning("Não foi possível gerar o link do dashboard (%s).", type(erro).__name__)  # Não registra tokens ou configurações.
            etapa_resumo = "formatação da resposta"  # Diferencia erros de formatação de falhas na consulta ao banco.
            resposta = montar_resumo_solicitado(dados, data_consulta, link_dashboard)  # Formata a resposta sem pedir ao modelo para inventar ou reescrever números.
        except Exception as erro:  # Falhas de consulta ou formatação são apresentadas sem inventar valores.
            logger.error("Falha no resumo durante %s (%s).", etapa_resumo, type(erro).__name__)  # Registra etapa e tipo, sem dados pessoais.
            resposta = "Não consegui montar seu resumo agora. Tente novamente em instantes."
    else:  # Trata texto livre, incluindo perguntas como quanto rende R$ 200 em seis anos.
        from app.agent.agent import responder  # Adia os pacotes de IA para mensagens que serão processadas pelo agente.

        modo_parse_mensagem = "HTML"  # O agente segue as regras de formatação compatíveis com o Telegram.
        try:  # Evita que uma indisponibilidade do modelo encerre o processamento sem resposta.
            resposta = responder(texto.strip())  # O agente decide se precisa simular, consultar ou registrar.
        except Exception as erro:  # Trata falhas do OpenRouter, do modelo ou do agente.
            logger.error("Falha no agente ao processar texto livre (%s).", type(erro).__name__)  # Registra somente o tipo, sem URL, chave ou texto financeiro.
            resposta = "Não consegui processar sua mensagem porque o modelo de IA configurado está indisponível ou falhou. Confira MODEL_1 no .env. Se era um lançamento, consulte /resumo antes de reenviar para evitar duplicidade."

    enviar_mensagem(chat_id, resposta, parse_mode=modo_parse_mensagem)  # Entrega o resultado com a formatação adequada ao tipo de mensagem.
