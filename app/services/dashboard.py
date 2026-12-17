"""Monta o dashboard mensal e cria links temporários assinados para acessá-lo."""

import base64
import hashlib
import hmac
import json
import time
from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import settings
from app.db.expenses import listar_gastos_mes, listar_investimentos_ate
from app.db.income import consultar_salario
from app.services.bcb import TaxaCDIIndisponivel
from app.services.investment import (  # Reúne os cálculos históricos e projetados da carteira.
    estimar_evolucao_historica,
    estimar_rendimento_historico,
    projetar_carteira_com_aportes_mensais,
)


FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")  # Usa o mesmo fuso dos registros e dos relatórios mensais.
VALIDADE_LINK_DIAS = 180  # Mantém um link de relatório acessível por seis meses.
CENTAVO = Decimal("0.01")  # Mantém os valores monetários em precisão de centavos.
NOMES_MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")  # Evita depender do idioma instalado no servidor.
ABREVIACOES_MESES = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")  # Define meses em português sem depender da localidade do sistema.
MESES_PROJECAO = 12  # Mostra um ano de projeção para tornar visível a diferença entre principal e CDI.
NOMES_CATEGORIAS = {  # Traduz os nomes internos para rótulos legíveis no painel.
    "mercado": "Mercado",  # Nome exibido para gastos de mercado.
    "investimento": "Investimentos",  # Nome exibido para aportes registrados.
    "transporte": "Transporte",  # Nome exibido para deslocamentos.
    "lazer": "Lazer",  # Nome exibido para lazer.
    "contas": "Contas",  # Nome exibido para contas recorrentes.
    "saude": "Saúde",  # Nome exibido para saúde.
    "alimentacao": "Alimentação",  # Nome exibido para alimentação.
    "vestuario": "Vestuário",  # Nome exibido para roupas e acessórios.
    "viagem": "Viagem",  # Nome exibido para viagens.
    "outros": "Outros",  # Nome exibido para categorias diversas.
}  # Finaliza o mapa de nomes de categoria.


def formatar_reais(valor: Decimal | None) -> str:  # Converte valores monetários para a convenção visual brasileira.
    """Devolve um Decimal como texto no formato R$ 1.234,56."""  # Não faz cálculos com ponto flutuante.
    if valor is None:  # Trata ausência de salário ou de rendimento CDI calculado.
        return "Não disponível"  # Evita apresentar ausência como zero.
    texto = f"{valor:,.2f}"  # Formata com duas casas e separador de milhar.
    return f"R$ {texto.replace(',', 'X').replace('.', ',').replace('X', '.')}"  # Troca separadores para o padrão brasileiro.


def _formatar_percentual(valor: float) -> str:  # Formata percentuais com vírgula decimal no padrão brasileiro.
    """Retorna um percentual visual, como 12,5, sem alterar valores financeiros."""  # O float é usado apenas para rótulos dos gráficos.
    return f"{valor:.1f}".replace(".", ",")  # Troca somente o separador decimal.


def _normalizar_data_hora(valor: datetime) -> datetime:  # Converte datas do banco para o fuso local do usuário.
    """Devolve o horário no fuso de Brasília, inclusive se o banco retornar um valor sem fuso."""  # As colunas TIMESTAMPTZ normalmente já vêm com fuso.
    if valor.tzinfo is None:  # Trata dados antigos sem informação de fuso.
        return valor.replace(tzinfo=FUSO_BRASILIA)  # Considera o horário antigo como horário local.
    return valor.astimezone(FUSO_BRASILIA)  # Converte o instante para Brasília antes de agrupar por dia.


def _nome_mes(mes_referencia: date) -> str:  # Monta o título do relatório em português.
    """Formata a referência como, por exemplo, dezembro de 2026."""  # Usa a lista local de meses para ser independente do locale do servidor.
    return f"{NOMES_MESES[mes_referencia.month - 1]} de {mes_referencia.year}"  # Devolve o mês e o ano.


def carregar_dados_mes(mes_referencia: date) -> dict:  # Consulta e prepara os dados usados no painel e na mensagem mensal.
    """Carrega despesas, aportes, saldo, distribuição salarial e histórico de investimentos."""  # Investimentos são separados das despesas de consumo.
    referencia = mes_referencia.replace(day=1)  # Normaliza a referência para o primeiro dia do mês.
    gastos = listar_gastos_mes(referencia)  # Busca os lançamentos detalhados daquele mês.
    despesas = [gasto for gasto in gastos if gasto["categoria"] != "investimento"]  # Trata como despesas apenas as saídas de consumo.
    aportes = [gasto for gasto in gastos if gasto["categoria"] == "investimento"]  # Separa investimentos para contabilizá-los como patrimônio.
    total_gasto = sum((gasto["valor_gasto"] for gasto in despesas), Decimal("0.00"))  # Soma despesas sem misturar aportes.
    valor_investido = sum((gasto["valor_gasto"] for gasto in aportes), Decimal("0.00"))  # Soma o principal aportado no mês.
    salario = consultar_salario(referencia)  # Busca o salário cadastrado para o mês, se houver.
    saldo = salario - total_gasto - valor_investido if salario is not None else None  # Saldo disponível desconta despesas e aportes do salário.

    totais_por_categoria: dict[str, Decimal] = {}  # Prepara a soma das despesas de consumo por categoria.
    aportes_mes: list[tuple[Decimal, date]] = []  # Guarda os aportes do mês para calcular o rendimento exibido no card CDI.
    for gasto in despesas:  # Percorre somente os gastos que são despesas.
        categoria = gasto["categoria"]  # Lê a categoria interna do registro.
        totais_por_categoria[categoria] = totais_por_categoria.get(categoria, Decimal("0.00")) + gasto["valor_gasto"]  # Soma por categoria usando Decimal.
    for aporte in aportes:  # Percorre os aportes classificados como investimento neste mês.
        data_local = _normalizar_data_hora(aporte["data_hora"]).date()  # Converte o instante do aporte para a data local.
        aportes_mes.append((aporte["valor_gasto"], data_local))  # Guarda o principal e a data para estimar o rendimento mensal.

    ultimo_dia_mes = date(referencia.year, referencia.month, monthrange(referencia.year, referencia.month)[1])  # Descobre o fim do mês consultado.
    data_corte_mes = min(datetime.now(FUSO_BRASILIA).date(), ultimo_dia_mes)  # Usa hoje no mês atual e o fim do mês nos meses passados.
    rendimento_cdi: Decimal | None  # Inicia como indisponível até que a série CDI seja consultada.
    data_taxa_cdi: date | None  # Registra até qual data existem taxas usadas no cálculo.
    try:  # O painel continua utilizável mesmo se o serviço público CDI estiver indisponível.
        rendimento_cdi, data_taxa_cdi = estimar_rendimento_historico(aportes_mes, data_fim=data_corte_mes)  # Calcula o CDI somente até a data do mês consultado.
    except TaxaCDIIndisponivel:  # Não transforma uma falha de API em rendimento zero.
        rendimento_cdi, data_taxa_cdi = None, None  # Marca o valor como indisponível.

    historico_db = listar_investimentos_ate(ultimo_dia_mes)  # Carrega os aportes acumulados desde o primeiro registro.
    investimentos_historicos = [  # Converte os registros do banco em pares de principal e data local.
        (item["valor_gasto"], _normalizar_data_hora(item["data_hora"]).date()) for item in historico_db
    ]  # Finaliza os dados históricos para a projeção CDI.
    valor_investido_acumulado = sum((valor for valor, _ in investimentos_historicos), Decimal("0.00"))  # Soma somente os aportes feitos até o mês consultado.
    try:  # Consulta o CDI histórico para traçar a linha do saldo bruto dos investimentos.
        evolucao_investimentos, data_corte_investimentos = estimar_evolucao_historica(investimentos_historicos, ultimo_dia_mes)  # Calcula pontos mensais até o mês do relatório.
    except TaxaCDIIndisponivel:  # Mantém disponível a linha de principal mesmo se a série do Banco Central falhar.
        evolucao_investimentos = _evolucao_somente_principal(investimentos_historicos, ultimo_dia_mes)  # Monta aportes acumulados sem inventar rendimento.
        data_corte_investimentos = None  # Marca a série CDI como indisponível.

    principal_inicial = evolucao_investimentos[-1][1] if evolucao_investimentos else Decimal("0.00")  # Usa o principal real acumulado até o mês de referência.
    saldo_inicial = evolucao_investimentos[-1][2] if evolucao_investimentos and evolucao_investimentos[-1][2] is not None else principal_inicial  # Usa o valor histórico com CDI quando disponível.
    aportes_por_mes: dict[date, Decimal] = {}  # Agrupa os aportes por mês para descobrir o valor recorrente observável.
    for valor, dia_aporte in investimentos_historicos:  # Percorre os aportes até a referência do relatório.
        mes_aporte = date(dia_aporte.year, dia_aporte.month, 1)  # Normaliza cada data para o primeiro dia do mês.
        aportes_por_mes[mes_aporte] = aportes_por_mes.get(mes_aporte, Decimal("0.00")) + valor  # Soma aportes feitos no mesmo mês.
    meses_com_aporte = [(mes, valor) for mes, valor in aportes_por_mes.items() if valor > 0]  # Descarta meses sem aportes.
    aporte_mensal_projetado = max(meses_com_aporte, key=lambda item: item[0])[1] if meses_com_aporte else Decimal("0.00")  # Repete o último valor mensal observado.
    if investimentos_historicos:  # Evita desenhar uma projeção sem nenhum aporte registrado.
        try:  # Projeta um novo aporte por mês durante doze meses pela taxa CDI diária mais recente.
            projecao_investimentos, data_taxa_projecao = projetar_carteira_com_aportes_mensais(  # Gera as curvas cinza e verde.
                principal_inicial=principal_inicial,  # Começa a linha cinza pelo principal já aportado.
                saldo_bruto_inicial=saldo_inicial,  # Começa a linha verde pelo valor histórico estimado.
                aporte_mensal=aporte_mensal_projetado,  # Assume que o último aporte mensal se repetirá.
                meses=MESES_PROJECAO,  # Exibe exatamente doze pontos futuros.
            )
        except TaxaCDIIndisponivel:  # Mantém disponível a linha de aportes se o Banco Central não responder.
            projecao_investimentos = [  # Projeta o principal e deixa rendimento ausente.
                (mes, principal_inicial + aporte_mensal_projetado * mes, None)
                for mes in range(1, MESES_PROJECAO + 1)
            ]  # Finaliza os pontos sem inventar CDI.
            data_taxa_projecao = None  # Permite que o gráfico explique por que a linha verde foi omitida.
    else:  # Não há carteira histórica para projetar.
        projecao_investimentos = []  # Deixa o gráfico sem pontos até o primeiro aporte ser registrado.
        data_taxa_projecao = None  # Registra que nenhuma taxa foi usada.

    return {  # Entrega um conjunto único de dados para o dashboard e o Telegram.
        "mes_referencia": referencia,  # Mantém o mês como data para criar links e títulos.
        "mes_titulo": _nome_mes(referencia),  # Devolve o mês já formatado em português.
        "gastos": gastos,  # Preserva os detalhes dos lançamentos para a tabela.
        "total_gasto": total_gasto,  # Entrega o total calculado com Decimal.
        "salario": salario,  # Entrega o salário ou None se não cadastrado.
        "saldo": saldo,  # Entrega o saldo ou None se não houver salário.
        "totais_por_categoria": totais_por_categoria,  # Entrega os totais para o gráfico de categorias.
        "valor_investido": valor_investido,  # Informa o principal aportado no mês.
        "valor_investido_acumulado": valor_investido_acumulado,  # Informa o principal aportado desde o início até o mês consultado.
        "rendimento_cdi": rendimento_cdi,  # Informa o rendimento histórico CDI bruto ou None.
        "data_taxa_cdi": data_taxa_cdi,  # Informa a data da taxa mais recente considerada.
        "quantidade_gastos": len(despesas),  # Informa quantas despesas de consumo foram registradas.
        "quantidade_lancamentos": len(gastos),  # Informa a quantidade total de despesas e aportes.
        "projecao_investimentos": projecao_investimentos,  # Entrega os doze pontos projetados para o gráfico.
        "aporte_mensal_projetado": aporte_mensal_projetado,  # Expõe a premissa de aporte recorrente ao template.
        "data_taxa_projecao": data_taxa_projecao,  # Informa a data da taxa atual usada na projeção.
        "data_corte_investimentos": data_corte_investimentos,  # Indica a última observação CDI usada na curva.
    }  # Finaliza os dados preparados.


def _evolucao_somente_principal(investimentos: list[tuple[Decimal, date]], data_fim: date) -> list[tuple[date, Decimal, None]]:  # Prepara a curva do principal sem estimar CDI.
    """Monta os aportes acumulados quando o serviço do Banco Central está indisponível."""  # A linha CDI fica vazia para não inventar rendimento.
    if not investimentos:  # Trata ausência de investimentos históricos.
        return []  # Não cria meses artificiais para um portfólio inexistente.
    primeiro = min(dia for _, dia in investimentos)  # Encontra o mês do primeiro aporte.
    mes = date(primeiro.year, primeiro.month, 1)  # Inicia a série no primeiro mês do histórico.
    evolucao = []  # Guarda os pontos que mostram apenas o principal.
    while mes <= data_fim:  # Avança até o mês selecionado.
        fim_mes = date(mes.year, mes.month, monthrange(mes.year, mes.month)[1])  # Encontra o fim do mês corrente.
        corte = min(fim_mes, data_fim)  # Limita ao fim solicitado.
        principal = sum((valor for valor, dia in investimentos if dia <= corte), Decimal("0.00"))  # Soma o principal acumulado até este mês.
        evolucao.append((mes, principal, None))  # Deixa a linha CDI ausente, pois a taxa não pôde ser consultada.
        if mes.month == 12:  # Trata a virada de ano.
            mes = date(mes.year + 1, 1, 1)  # Avança para janeiro.
        else:  # Trata os demais meses.
            mes = date(mes.year, mes.month + 1, 1)  # Avança um mês.
    return evolucao  # Devolve somente os dados que vieram dos aportes reais.


def _criar_grafico_categorias(dados: dict) -> str:  # Cria barras horizontais ordenadas das despesas por categoria.
    """Mostra até cinco categorias com valor e participação no total de despesas."""  # Investimentos não entram neste gráfico.
    categorias = sorted(dados["totais_por_categoria"].items(), key=lambda item: item[1], reverse=True)[:5]  # Ordena por valor e mantém as cinco maiores.
    nomes = [NOMES_CATEGORIAS.get(categoria, categoria.title()) for categoria, _ in categorias]  # Traduz categorias para os rótulos do painel.
    valores_decimal = [valor for _, valor in categorias]  # Preserva Decimal até a camada de visualização.
    total = dados["total_gasto"]  # Usa somente despesas de consumo como denominador.
    percentuais = [float(valor / total * Decimal("100")) if total else 0.0 for valor in valores_decimal]  # Calcula a parcela de cada categoria.
    textos = [f"{formatar_reais(valor)} · {_formatar_percentual(percentual)}%" for valor, percentual in zip(valores_decimal, percentuais)]  # Mostra valor e percentual ao lado de cada barra.
    grafico = go.Figure()  # Cria a figura das categorias.
    if categorias:  # Adiciona as barras somente quando existem despesas.
        grafico.add_trace(go.Bar(x=[float(valor) for valor in valores_decimal], y=nomes, orientation="h", marker={"color": ["#8b75ff", "#e84ca7", "#ff956b", "#4ea7ff", "#42d6c5"], "line": {"width": 0}}, text=textos, textposition="outside", cliponaxis=False, customdata=percentuais, name="Despesas", hovertemplate="%{y}<br>%{text}<extra></extra>"))  # Exibe as categorias com maiores valores primeiro.
    else:  # Informa que não há despesas para classificar.
        grafico.add_annotation(text="Nenhuma despesa neste mês", x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font={"color": "#b4b8d0", "size": 14})  # Evita gráfico vazio sem contexto.
    grafico.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", margin={"l": 8, "r": 105, "t": 10, "b": 20}, height=330, showlegend=False, font={"color": "#d7d9e8"}, xaxis={"title": "Valor em reais", "gridcolor": "rgba(180,185,220,0.12)", "zerolinecolor": "rgba(180,185,220,0.12)"}, yaxis={"autorange": "reversed"})  # Preserva o estilo escuro e ordena a maior barra no topo.
    return grafico.to_html(full_html=False, include_plotlyjs="cdn", config={"displayModeBar": False, "responsive": True})  # Devolve um gráfico de barras interativo.


def _criar_grafico_distribuicao_salario(dados: dict) -> str:  # Cria a rosca com destino do salário mensal.
    """Compara despesas, aportes e saldo com o salário cadastrado."""  # Quando há déficit, mostra o valor do déficit no centro da rosca.
    salario = dados["salario"]  # Recupera o salário do mês, que é a base desta distribuição.
    grafico = go.Figure()  # Cria a rosca que mostrará os destinos do salário.
    if salario is None:  # Não calcula proporções sem uma renda de referência cadastrada.
        grafico.add_annotation(text="Cadastre o salário do mês<br>para ver a distribuição", x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font={"color": "#b4b8d0", "size": 14})  # Explica como habilitar o gráfico.
    else:  # Monta os destinos quando existe salário cadastrado.
        saldo = dados["saldo"]  # O saldo já desconta despesas e investimentos.
        destinos = [("Despesas", dados["total_gasto"], "#e84ca7"), ("Investimentos", dados["valor_investido"], "#4ea7ff")]  # Mantém os usos do dinheiro separados.
        if saldo is not None and saldo > 0:  # Só um saldo positivo pode ser representado como fatia.
            destinos.append(("Saldo", saldo, "#42d6c5"))  # Acrescenta o valor restante do salário.
        valores = [float(valor) for _, valor, _ in destinos]  # Converte apenas para que Plotly desenhe a rosca.
        labels = [nome for nome, _, _ in destinos]  # Prepara os nomes apresentados na legenda.
        cores = [cor for _, _, cor in destinos]  # Mantém a paleta coerente com os cards existentes.
        percentuais_salario = [float(valor / salario * Decimal("100")) for _, valor, _ in destinos]  # Calcula participação de cada destino sobre o salário.
        textos = [f"{formatar_reais(valor)} · {_formatar_percentual(percentual)}% do salário" for (_, valor, _), percentual in zip(destinos, percentuais_salario)]  # Rotula o valor e sua parte da renda.
        percentuais_visuais = [f"{_formatar_percentual(percentual)}%" for percentual in percentuais_salario]  # Deixa apenas o percentual legível dentro das fatias.
        grafico.add_trace(go.Pie(labels=labels, values=valores, hole=0.66, sort=False, text=percentuais_visuais, textinfo="text", textposition="inside", marker={"colors": cores, "line": {"color": "#17182b", "width": 3}}, customdata=textos, hovertemplate="%{label}<br>%{customdata}<extra></extra>"))  # Mostra a parcela do salário na fatia e o valor completo no hover.
        if saldo is not None and saldo < 0:  # Trata despesas e aportes que superaram o salário.
            texto_centro = f"Déficit<br>{formatar_reais(abs(saldo))}"  # Mostra o valor negativo em vez de desenhar uma fatia inválida.
        elif dados["total_gasto"] == 0 and dados["valor_investido"] == 0:  # Trata um mês sem nenhuma saída registrada.
            texto_centro = "Sem<br>movimentações"  # Evita divisão por zero ou percentuais sem sentido.
        else:  # Mostra o valor do salário como referência visual.
            texto_centro = f"Salário<br>{formatar_reais(salario)}"  # Identifica o total que está sendo distribuído.
        grafico.add_annotation(text=texto_centro, x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font={"color": "#f4f4fb", "size": 13})  # Coloca a referência no centro da rosca.
    grafico.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", margin={"l": 4, "r": 8, "t": 8, "b": 8}, height=330, showlegend=True, legend={"orientation": "v", "x": 1, "y": 0.5}, font={"color": "#d7d9e8"})  # Aplica a identidade visual existente.
    return grafico.to_html(full_html=False, include_plotlyjs=False, config={"displayModeBar": False, "responsive": True})  # Reutiliza o Plotly carregado pelo primeiro gráfico.


def _rotulo_mes_projetado(mes_referencia: date, numero_mes: int) -> str:  # Gera um rótulo mensal em português para o eixo X.
    """Retorna rótulos como Jan/27 sem depender do idioma ou do formato automático do Plotly."""  # Cada ponto representa um mês inteiro.
    indice = mes_referencia.year * 12 + mes_referencia.month - 1 + numero_mes  # Converte ano, mês e deslocamento em um índice contínuo.
    ano, mes_zero_based = divmod(indice, 12)  # Recupera o ano e o mês a partir do índice.
    return f"{ABREVIACOES_MESES[mes_zero_based]}/{ano % 100:02d}"  # Devolve a abreviação portuguesa e o ano curto.


def _criar_grafico_investimentos(dados: dict) -> str:  # Cria a projeção de aportes e saldo bruto CDI para doze meses.
    """Compara o principal projetado e o principal acrescido do CDI mais recente."""  # O preenchimento verde fica entre as duas curvas.
    pontos = dados["projecao_investimentos"]  # Recupera os pontos mensais de projeção.
    grafico = go.Figure()  # Cria o gráfico de área.
    if pontos:  # Adiciona as linhas quando há aportes registrados.
        meses = [_rotulo_mes_projetado(dados["mes_referencia"], ponto[0]) for ponto in pontos]  # Usa exatamente uma categoria por mês futuro.
        principal = [float(ponto[1]) for ponto in pontos]  # Converte o principal acumulado para o formato do Plotly.
        montante = [float(ponto[2]) if ponto[2] is not None else None for ponto in pontos]  # Converte o saldo projetado mantendo lacunas se a taxa falhar.
        grafico.add_trace(go.Scatter(x=meses, y=principal, name="Aportes sem rendimento", mode="lines", legendrank=1, line={"color": "#c4c8d3", "width": 2, "dash": "dash"}, hovertemplate="%{x}<br>Aportado: R$ %{y:,.2f}<extra></extra>"))  # Insere a linha cinza primeiro para deixá-la visível.
        if any(valor is not None and valor > 0 for valor in montante):  # Só mostra CDI quando existe uma taxa utilizável.
            grafico.add_trace(go.Scatter(x=meses, y=montante, name="Aportes + rendimento CDI", mode="lines", legendrank=2, line={"color": "#42d6c5", "width": 3}, fill="tonexty", fillcolor="rgba(66,214,197,0.18)", connectgaps=False, hovertemplate="%{x}<br>Aportes + CDI: R$ %{y:,.2f}<extra></extra>"))  # Preenche apenas a diferença acima da linha cinza.
    else:  # Informa que ainda não existem aportes.
        grafico.add_annotation(text="Registre um lançamento na categoria investimentos para ver a evolução", x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font={"color": "#b4b8d0", "size": 13})  # Explica como começar a série.
    if pontos and dados["data_taxa_projecao"] is None:  # Deixa clara a indisponibilidade da taxa CDI atual.
        grafico.add_annotation(text="CDI indisponível; a linha verde não foi projetada", x=0.5, y=1.02, xref="paper", yref="paper", showarrow=False, font={"color": "#a4a8c1", "size": 11})  # Não inventa rendimento para preencher a área.
    grafico.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", margin={"l": 12, "r": 12, "t": 42, "b": 64}, height=390, hovermode="x unified", hoverlabel={"bgcolor": "#202139", "bordercolor": "#42d6c5", "font": {"color": "#ffffff", "size": 12}}, legend={"orientation": "h", "x": 0.5, "xanchor": "center", "y": 1.16, "yanchor": "bottom", "traceorder": "normal", "font": {"color": "#ffffff", "size": 11}}, font={"color": "#f4f4fb", "size": 11}, xaxis={"title": {"text": "Mês", "font": {"color": "#ffffff", "size": 12}}, "type": "category", "categoryorder": "array", "categoryarray": meses if pontos else [], "tickangle": -35, "tickfont": {"color": "#ffffff", "size": 10}, "automargin": True, "gridcolor": "rgba(180,185,220,0.12)"}, yaxis={"title": {"text": "Valor bruto (R$)", "font": {"color": "#ffffff", "size": 12}}, "tickfont": {"color": "#ffffff", "size": 10}, "gridcolor": "rgba(180,185,220,0.12)"})  # Fixa meses legíveis e aumenta o contraste da legenda, dos eixos e das dicas.
    return grafico.to_html(full_html=False, include_plotlyjs=False, config={"displayModeBar": False, "responsive": True})  # Reutiliza a biblioteca Plotly carregada anteriormente.


def renderizar_dashboard(mes_referencia: date) -> str:  # Gera uma página HTML completa para o mês solicitado.
    """Monta o dashboard responsivo com cartões, gráficos e tabela de lançamentos."""  # A página consulta novamente o banco quando o link é aberto.
    dados = carregar_dados_mes(mes_referencia)  # Carrega os dados atualizados do mês pedido.
    diretorio_template = Path(__file__).resolve().parents[1] / "templates"  # Localiza a pasta de templates ao lado dos serviços.
    ambiente = Environment(loader=FileSystemLoader(diretorio_template), autoescape=select_autoescape(["html", "xml"]))  # Ativa escape para os textos vindos do banco.
    template = ambiente.get_template("dashboard.html")  # Carrega o modelo HTML do dashboard.
    linhas_gastos = []  # Prepara linhas seguras para renderizar a tabela.
    for gasto in dados["gastos"]:  # Prepara todos os lançamentos do mês para a tabela expansível.
        horario = _normalizar_data_hora(gasto["data_hora"])  # Converte a data para exibição local.
        categoria = gasto["categoria"]  # Lê a categoria para aplicar o rótulo amigável.
        linhas_gastos.append({  # Prepara os dados já formatados da linha.
            "nome": gasto["nome_gasto"],  # Nome original do lançamento.
            "categoria": NOMES_CATEGORIAS.get(categoria, categoria.title()),  # Categoria traduzida para o painel.
            "categoria_css": categoria,  # Classe visual associada à categoria.
            "valor": formatar_reais(gasto["valor_gasto"]),  # Formata o valor sem mudar a precisão do cálculo.
            "data": horario.strftime("%d/%m/%Y · %H:%M"),  # Apresenta horário no padrão brasileiro.
            "descricao": gasto["descricao"] or "—",  # Mostra um traço quando não há descrição.
        })  # Finaliza os dados da linha.

    return template.render(  # Preenche e devolve o HTML final.
        mes_titulo=dados["mes_titulo"],  # Informa o mês no cabeçalho.
        total_gasto=formatar_reais(dados["total_gasto"]),  # Mostra o total gasto.
        salario=formatar_reais(dados["salario"]),  # Mostra salário ou texto de indisponibilidade.
        saldo=formatar_reais(dados["saldo"]),  # Mostra saldo ou texto de indisponibilidade.
        saldo_negativo=dados["saldo"] is not None and dados["saldo"] < 0,  # Seleciona cor de alerta para saldo negativo.
        valor_investido=formatar_reais(dados["valor_investido"]),  # Mostra o principal investido naquele mês.
        valor_investido_acumulado=formatar_reais(dados["valor_investido_acumulado"]),  # Mostra aportes acumulados até o mês selecionado.
        rendimento_cdi=formatar_reais(dados["rendimento_cdi"]),  # Mostra rendimento CDI ou indisponibilidade.
        data_taxa_cdi=dados["data_taxa_cdi"].strftime("%d/%m/%Y") if dados["data_taxa_cdi"] else None,  # Exibe a data de corte quando há cálculo.
        quantidade_gastos=dados["quantidade_gastos"],  # Mostra quantos lançamentos estão na tabela.
        grafico_categorias=_criar_grafico_categorias(dados),  # Injeta a divisão interativa por categoria.
        grafico_distribuicao_salario=_criar_grafico_distribuicao_salario(dados),  # Injeta a rosca com o destino do salário.
        grafico_investimentos=_criar_grafico_investimentos(dados),  # Injeta a projeção de doze meses dos aportes e do CDI.
        aporte_mensal_projetado=formatar_reais(dados["aporte_mensal_projetado"]),  # Exibe o último aporte mensal usado como recorrente.
        data_taxa_projecao=dados["data_taxa_projecao"].strftime("%d/%m/%Y") if dados["data_taxa_projecao"] else None,  # Exibe a data da taxa CDI da projeção.
        linhas_gastos=linhas_gastos,  # Injeta as linhas da tabela, com textos escapados pelo Jinja.
        sem_gastos=not dados["gastos"],  # Mostra uma mensagem de estado vazio se o mês não tiver lançamentos.
        quantidade_lancamentos=dados["quantidade_lancamentos"],  # Mostra quantas despesas e aportes existem no mês.
        mes_ano=dados["mes_referencia"].strftime("%m/%Y"),  # Exibe a referência compacta usada no rodapé.
    )  # Finaliza a renderização do dashboard.


def criar_token_dashboard(mes_referencia: date, usuario_id: int) -> str:  # Assina um token de acesso temporário.
    """Cria um token HMAC que não permite alterar o mês ou o usuário do link."""  # O token inclui somente mês, usuário autorizado e vencimento.
    segredo = str(settings.require("dashboard_secret", "DASHBOARD_SECRET")).encode("utf-8")  # Obtém a chave privada do ambiente.
    conteudo = {"mes": mes_referencia.strftime("%Y-%m"), "usuario": usuario_id, "expira": int(time.time()) + VALIDADE_LINK_SEGUNDOS}  # Prepara os dados assinados.
    payload = base64.urlsafe_b64encode(json.dumps(conteudo, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")  # Codifica o conteúdo como texto seguro para URL.
    assinatura = hmac.new(segredo, payload.encode("ascii"), hashlib.sha256).digest()  # Assina o conteúdo com HMAC-SHA256.
    assinatura_url = base64.urlsafe_b64encode(assinatura).decode("ascii").rstrip("=")  # Codifica a assinatura para usar em links.
    return f"{payload}.{assinatura_url}"  # Devolve conteúdo e assinatura separados por um ponto.


def validar_token_dashboard(token: str) -> date | None:  # Confere assinatura, vencimento e usuário do token.
    """Retorna o primeiro dia do mês se o link for válido; caso contrário, retorna None."""  # Links expirados ou adulterados são recusados.
    if len(token) > 2048 or "." not in token:  # Rejeita tokens muito longos ou com formato inválido.
        return None  # Não tenta processar conteúdo sem forma válida.
    payload, assinatura_recebida = token.rsplit(".", 1)  # Separa o texto assinado da assinatura.
    try:  # Trata base64, JSON e campos ausentes como token inválido.
        segredo = str(settings.require("dashboard_secret", "DASHBOARD_SECRET")).encode("utf-8")  # Lê a mesma chave usada para assinar.
        assinatura_esperada = base64.urlsafe_b64encode(hmac.new(segredo, payload.encode("ascii"), hashlib.sha256).digest()).decode("ascii").rstrip("=")  # Recalcula a assinatura.
        if not hmac.compare_digest(assinatura_recebida, assinatura_esperada):  # Compara assinaturas em tempo constante.
            return None  # Rejeita conteúdo modificado.
        padding = "=" * (-len(payload) % 4)  # Recompõe o padding opcional do base64.
        conteudo = json.loads(base64.urlsafe_b64decode(payload + padding))  # Decodifica os dados assinados.
        usuario_configurado = settings.telegram_allowed_user_id  # O projeto atualmente opera com um usuário autorizado.
        if usuario_configurado is None or conteudo["usuario"] != usuario_configurado:  # Vincula o link ao usuário do bot configurado.
            return None  # Recusa links de outro usuário.
        if int(conteudo["expira"]) < int(time.time()):  # Confere se o link ainda está dentro da validade.
            return None  # Recusa links expirados.
        ano, mes = (int(parte) for parte in conteudo["mes"].split("-"))  # Lê ano e mês sem aceitar datas arbitrárias.
        return date(ano, mes, 1)  # Devolve sempre o primeiro dia do mês assinado.
    except (RuntimeError, ValueError, TypeError, KeyError, json.JSONDecodeError):  # Trata erro de segredo, formato ou valores inválidos.
        return None  # Não deixa dados de erro escaparem para a resposta HTTP.


VALIDADE_LINK_SEGUNDOS = VALIDADE_LINK_DIAS * 24 * 60 * 60  # Converte a duração do link em segundos para o vencimento assinado.


def criar_link_dashboard(mes_referencia: date, usuario_id: int) -> str:  # Cria um link HTTPS para o mês solicitado.
    """Gera o URL público a enviar no Telegram."""  # O domínio é configurado no ambiente de produção.
    base_url = str(settings.require("public_app_url", "PUBLIC_APP_URL")).rstrip("/")  # Lê e limpa a URL pública do projeto.
    if not base_url.startswith("https://"):  # Exige HTTPS para não transmitir o token em texto aberto.
        raise RuntimeError("PUBLIC_APP_URL precisa começar com https://")  # Indica como corrigir a variável no Vercel.
    token = criar_token_dashboard(mes_referencia.replace(day=1), usuario_id)  # Assina o mês e o usuário que podem acessar o painel.
    return f"{base_url}/api/dashboard?token={token}"  # Devolve o link para o endpoint HTML.
