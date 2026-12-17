"""Tools que permitem ao agente consultar e alterar os dados financeiros."""

from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal
from html import escape
from zoneinfo import ZoneInfo

from langchain.tools import tool

from app.db.expenses import (
    consultar_por_categoria,
    consultar_total_mes,
    listar_investimentos_mes,
    listar_investimentos_ate,
    registrar_gasto
)
from app.db.income import consultar_salario
from app.config import settings
from app.schemas import GastoIn, ResumoMensal, SimulacaoIn
from app.services.bcb import TaxaCDIIndisponivel
from app.services.investment import (
    estimar_rendimento_historico,
    simular_investimento,
    simular_prazos_padrao,
)


def _mes_corrente() -> date:
    """Retorna o primeiro dia do mês atual no fuso configurado para o projeto."""
    hoje = datetime.now(settings.timezone).date()
    return hoje.replace(day=1)


def _primeiro_dia(mes_referencia: date | None) -> date:
    """Normaliza uma data para o primeiro dia do mesmo mês."""
    referencia = mes_referencia or _mes_corrente()
    return referencia.replace(day=1)


def _reais(valor: Decimal) -> str:
    """Formata um Decimal como valor monetário brasileiro para a resposta ao agente."""
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


_ROTULOS_CATEGORIA = {  # Traduz os identificadores internos para nomes amigáveis no Telegram.
    "mercado": "Mercado", "investimento": "Investimentos", "transporte": "Transporte",
    "lazer": "Lazer", "contas": "Contas", "saude": "Saúde", "alimentacao": "Alimentação",
    "vestuario": "Vestuário", "viagem": "Viagem", "outros": "Outros",
}
_ICONES_CATEGORIA = {  # Escolhe um emoji que combine com o tipo de despesa.
    "mercado": "🛒", "investimento": "📈", "transporte": "🚌", "lazer": "🎮",
    "contas": "🧾", "saude": "🩺", "alimentacao": "🍔", "vestuario": "👕",
    "viagem": "✈️", "outros": "💸",
}


@tool(args_schema=GastoIn)
def registrar_gasto_tool(
    nome_gasto: str,
    categoria: str,
    valor_gasto: Decimal,
    descricao: str | None = None,
    data_hora: datetime | None = None,
) -> str:
    """Registra imediatamente uma despesa ou aporte quando nome, categoria e valor foram identificados; não peça confirmação."""
    gasto = registrar_gasto(
        nome_gasto=nome_gasto,
        categoria=categoria,
        valor_gasto=valor_gasto,
        descricao=descricao,
        data_hora=data_hora,
    )
    nome_seguro = escape(str(gasto["nome_gasto"]))  # Protege caracteres especiais no nome ao enviar HTML ao Telegram.
    categoria_legivel = escape(_ROTULOS_CATEGORIA.get(categoria, categoria.title()))  # Usa um rótulo amigável para a categoria.
    valor_formatado = escape(_reais(gasto["valor_gasto"]))  # Mantém o valor brasileiro em negrito.
    icone_categoria = _ICONES_CATEGORIA.get(categoria, "💸")  # Usa um símbolo coerente com a categoria do lançamento.
    if categoria == "investimento":  # Investimentos são exibidos como aportes, não como despesas.
        confirmacao = f"📈 <b>Investimento registrado!</b>\n\n💰 <b>{valor_formatado}</b> em <b>{nome_seguro}</b>\n\n🏷️ Categoria: <i>{categoria_legivel}</i>"
    else:  # Despesas recebem a confirmação curta no estilo solicitado.
        confirmacao = f"✅ <b>Despesa registrada!</b>\n\n{icone_categoria} <b>{nome_seguro}</b> — <b>{valor_formatado}</b>\n\n🏷️ Categoria: <i>{categoria_legivel}</i>"
    if categoria != "investimento":  # Só oferece projeção CDI para lançamentos que a pessoa classificou como investimento.
        return confirmacao  # Mantém a confirmação normal para as demais categorias.

    try:  # A API pública pode ficar temporariamente indisponível após o registro ser salvo.
        simulacoes = simular_prazos_padrao(gasto["valor_gasto"])  # Projeta o aporte a 100% do CDI em três meses e um ano.
    except TaxaCDIIndisponivel:  # Evita que uma falha externa apague ou esconda a confirmação do lançamento.
        return confirmacao + "\nNão consegui consultar o CDI agora; tente pedir a simulação novamente mais tarde."  # Explica por que faltou a projeção.

    linhas = [confirmacao, "", "📊 <b>Projeção bruta (100% do CDI):</b>"]  # Destaca a projeção e a premissa usada.
    for simulacao, periodo in zip(simulacoes, ("3 meses", "1 ano")):  # Associa cada simulação ao período pedido.
        nome_periodo = "3 meses" if periodo == "3 meses" else "1 ano"  # Usa o rótulo curto exibido na mensagem.
        linhas.append(  # Acrescenta rendimento e montante final estimado para o período.
            f"• <b>{nome_periodo}:</b> {_reais(simulacao.montante_bruto_estimado)} "
            f"(<i>+{_reais(simulacao.rendimento_bruto_estimado)}</i>)"
        )
    linhas.append(  # Expõe a base CDI e limitações sem tratar a projeção como garantia.
        f"\n\n<i>ℹ️ Base CDI diária: {simulacoes[0].taxa_cdi_diaria_percentual}% "
        f"({simulacoes[0].data_taxa_cdi:%d/%m/%Y}). Valores brutos; a taxa pode variar e "
        "não há desconto de impostos ou taxas.</i>"
    )
    return "\n".join(linhas)  # Devolve a confirmação acompanhada das projeções.


@tool
def consultar_total_mes_tool(mes_referencia: date | None = None) -> str:
    """Consulta despesas de consumo do mês; aportes de investimento não são somados como gastos."""
    referencia = _primeiro_dia(mes_referencia)
    total = consultar_total_mes(referencia)
    return f"Total de despesas em {referencia:%m/%Y}, sem contar investimentos: {_reais(total)}."


@tool(args_schema=SimulacaoIn)
def simular_cdi_tool(
    aporte: Decimal,
    prazo_dias: int,
    percentual_cdi: Decimal = Decimal("100"),
) -> str:
    """Estima o rendimento bruto de um aporte pelo CDI atual para o prazo informado em dias corridos."""
    try:  # Trata uma indisponibilidade externa sem inventar a taxa CDI.
        simulacao = simular_investimento(aporte, prazo_dias, percentual_cdi)  # Busca CDI atual e calcula a projeção em Python.
    except TaxaCDIIndisponivel:  # A taxa atual é necessária para uma estimativa útil.
        return "Não consegui consultar a taxa CDI agora. Tente novamente mais tarde."
    return simulacao.model_dump_json()  # Entrega ao agente o principal, rendimento, montante e premissas em JSON.


@tool
def resumo_mensal_tool(mes_referencia: date | None = None) -> str:
    """Resume despesas de consumo, aportes, rendimento CDI, salário e saldo disponível."""
    referencia = _primeiro_dia(mes_referencia)
    total = consultar_total_mes(referencia)
    categorias = consultar_por_categoria(referencia)
    salario = consultar_salario(referencia)
    aportes = listar_investimentos_mes(referencia)  # Busca os valores e datas dos aportes classificados no mês.
    valor_investido = sum((aporte["valor_gasto"] for aporte in aportes), Decimal("0"))  # Soma o principal investido naquele mês.
    ultimo_dia_mes = date(referencia.year, referencia.month, monthrange(referencia.year, referencia.month)[1])  # Define o fim do período consultado.
    historico_investimentos = listar_investimentos_ate(ultimo_dia_mes)  # Busca somente aportes até o mês pedido para calcular o acumulado.
    valor_investido_acumulado = sum((item["valor_gasto"] for item in historico_investimentos), Decimal("0"))  # Soma o principal histórico, sem somar despesas nem rendimento.
    fuso_brasilia = ZoneInfo("America/Sao_Paulo")  # Converte horários do banco para o mesmo fuso usado pelos limites mensais.
    aportes_com_data_local = [  # Converte cada data de aporte para a competência correta em Brasília.
        (aporte["valor_gasto"], (aporte["data_hora"].replace(tzinfo=fuso_brasilia) if aporte["data_hora"].tzinfo is None else aporte["data_hora"].astimezone(fuso_brasilia)).date())
        for aporte in aportes
    ]  # Finaliza os pares de principal e data local.
    data_corte = min(datetime.now(fuso_brasilia).date(), ultimo_dia_mes)  # Usa hoje no mês atual e o fim do mês nos meses anteriores.
    try:  # O resumo de gastos continua disponível mesmo se o serviço externo falhar.
        rendimento_investido, data_taxa_cdi = estimar_rendimento_historico(  # Calcula o CDI bruto acumulado desde cada aporte.
            aportes_com_data_local, data_fim=data_corte  # Passa somente os aportes do mês e limita o CDI à competência solicitada.
        )
    except TaxaCDIIndisponivel:  # Indica que o rendimento não pôde ser atualizado pela API.
        rendimento_investido, data_taxa_cdi = None, None  # None diferencia indisponibilidade de um rendimento calculado igual a zero.

    resumo = ResumoMensal(
        mes_referencia=referencia,
        valor_gasto_mes=total,
        gastos_por_categoria={
            linha["categoria"]: linha["total"] for linha in categorias
        },
        valor_salario=salario,
        saldo=salario - total - valor_investido if salario is not None else None,
        valor_investido_mes=valor_investido,
        valor_investido_acumulado=valor_investido_acumulado,
        rendimento_estimado_investimentos_mes=rendimento_investido,
        data_taxa_cdi=data_taxa_cdi,
    )
    return resumo.model_dump_json()


TOOLS = [
    registrar_gasto_tool,
    consultar_total_mes_tool,
    simular_cdi_tool,
    resumo_mensal_tool,
]
