"""Calcula estimativas de investimento usando taxas CDI observadas no Banco Central."""

from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from app.schemas import SimulacaoCDI
from app.services.bcb import (
    TaxaCDIIndisponivel,
    obter_taxas_cdi_diarias,
    obter_ultima_taxa_cdi_diaria,
)


DIAS_UTEIS_POR_ANO = Decimal("252")  # Convenção usual para taxas de juros anualizadas no Brasil.
DIAS_CORRIDOS_POR_ANO = Decimal("365")  # Converte prazo em dias corridos para uma estimativa de dias úteis.
CENTAVO = Decimal("0.01")  # Define a precisão monetária exibida nos resultados.
PERCENTUAL_CDI_PADRAO = Decimal("100")  # O projeto assume 100% do CDI quando não há percentual salvo para o investimento.
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")  # Usa o mesmo fuso do registro de gastos ao definir a data de corte.


def _arredondar_reais(valor: Decimal) -> Decimal:  # Centraliza o arredondamento dos valores que serão exibidos.
    """Arredonda um valor monetário para centavos usando arredondamento comum."""  # ROUND_HALF_UP evita o arredondamento bancário em empates.
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)  # Mantém o resultado como Decimal com duas casas.


def _calcular_dias_uteis_estimados(prazo_dias: int) -> int:  # Converte dias corridos em dias úteis aproximados.
    """Estima dias úteis pela proporção 252/365 usada na renda fixa."""  # Não tenta adivinhar feriados futuros.
    estimativa = Decimal(prazo_dias) * DIAS_UTEIS_POR_ANO / DIAS_CORRIDOS_POR_ANO  # Aplica a proporção de dias úteis por ano.
    return max(1, int(estimativa.to_integral_value(rounding=ROUND_HALF_UP)))  # Arredonda para inteiro e exige ao menos um dia útil.


def _fator_diario(taxa_diaria_percentual: Decimal, percentual_cdi: Decimal) -> Decimal:  # Converte percentuais em fator diário de capitalização.
    """Retorna 1 mais a taxa diária proporcional ao percentual de CDI contratado."""  # A série CDI 12 informa taxa diária em porcentagem, não em fração.
    taxa_em_fracao = taxa_diaria_percentual / Decimal("100")  # Converte, por exemplo, 0,05% em 0,0005.
    percentual_em_fracao = percentual_cdi / Decimal("100")  # Converte, por exemplo, 100% em 1.
    return Decimal("1") + taxa_em_fracao * percentual_em_fracao  # Monta o fator aplicado ao saldo em cada dia útil.


def _simular_com_taxa_atual(
    aporte: Decimal,  # Recebe o principal que será aplicado.
    prazo_dias: int,  # Recebe o prazo em dias corridos.
    percentual_cdi: Decimal,  # Recebe o percentual contratado do CDI.
    data_taxa: date,  # Recebe a data da última taxa pública utilizada.
    taxa_diaria_percentual: Decimal,  # Recebe o CDI diário publicado, em porcentagem.
) -> SimulacaoCDI:  # Devolve os valores da simulação em um modelo validado.
    """Projeta um aporte mantendo a taxa CDI diária mais recente constante."""  # A taxa futura real pode subir ou cair.
    dias_uteis = _calcular_dias_uteis_estimados(prazo_dias)  # Estima quantos dias úteis de capitalização cabem no prazo.
    fator = _fator_diario(taxa_diaria_percentual, percentual_cdi)  # Calcula o fator diário da aplicação.
    montante = aporte * (fator ** dias_uteis)  # Capitaliza o principal pelos dias úteis estimados.
    rendimento = montante - aporte  # Separa o ganho do principal investido.
    return SimulacaoCDI(  # Monta o resultado e deixa Pydantic conferir seus tipos e limites.
        aporte=_arredondar_reais(aporte),  # Guarda o principal em centavos.
        percentual_cdi=percentual_cdi,  # Guarda o percentual utilizado no cálculo.
        prazo_dias=prazo_dias,  # Guarda o prazo original em dias corridos.
        dias_uteis_estimados=dias_uteis,  # Expõe a aproximação de dias úteis usada.
        data_taxa_cdi=data_taxa,  # Registra a data de referência da taxa.
        taxa_cdi_diaria_percentual=taxa_diaria_percentual,  # Registra a taxa diária observada.
        montante_bruto_estimado=_arredondar_reais(montante),  # Arredonda principal mais rendimento.
        rendimento_bruto_estimado=_arredondar_reais(rendimento),  # Arredonda somente o rendimento.
        observacao="Estimativa bruta antes de impostos e taxas; mantém a taxa CDI mais recente constante e assume o percentual informado.",  # Explica as premissas ao usuário.
    )  # Finaliza o modelo de saída.


def simular_investimento(
    aporte: Decimal,  # Recebe o valor que a pessoa quer aplicar.
    prazo_dias: int,  # Recebe o prazo desejado em dias corridos.
    percentual_cdi: Decimal = PERCENTUAL_CDI_PADRAO,  # Assume 100% do CDI se não houver percentual informado.
) -> SimulacaoCDI:  # Devolve a projeção bruta validada.
    """Projeta o valor bruto de um aporte com base na taxa CDI diária mais recente."""  # A consulta à API fornece a taxa, não a previsão futura.
    data_taxa, taxa_diaria = obter_ultima_taxa_cdi_diaria()  # Busca a última taxa disponibilizada pelo SGS do Banco Central.
    return _simular_com_taxa_atual(aporte, prazo_dias, percentual_cdi, data_taxa, taxa_diaria)  # Calcula e devolve a projeção.


def simular_prazos_padrao(aporte: Decimal) -> list[SimulacaoCDI]:  # Calcula as projeções pedidas após registrar um investimento.
    """Projeta o mesmo aporte para três meses e um ano usando uma única taxa consultada."""  # Evita chamadas duplicadas à API durante a confirmação.
    data_taxa, taxa_diaria = obter_ultima_taxa_cdi_diaria()  # Busca uma vez a taxa diária recente.
    prazos = ((90, Decimal("100")), (365, Decimal("100")))  # Representa três meses e um ano em dias corridos, ambos a 100% do CDI.
    return [  # Devolve as duas simulações em uma lista ordenada.
        _simular_com_taxa_atual(aporte, dias, percentual, data_taxa, taxa_diaria)  # Calcula cada prazo com as mesmas premissas.
        for dias, percentual in prazos  # Percorre os prazos definidos acima.
    ]  # Finaliza a lista de projeções.


def estimar_rendimento_historico(
    investimentos: list[tuple[Decimal, date]],  # Recebe pares com valor investido e data do lançamento.
    percentual_cdi: Decimal = PERCENTUAL_CDI_PADRAO,  # Assume que cada lançamento acompanha 100% do CDI.
    data_fim: date | None = None,  # Limita o cálculo ao fim do mês consultado quando necessário.
) -> tuple[Decimal, date | None]:  # Devolve o rendimento bruto acumulado e a data da última taxa usada.
    """Estima o rendimento CDI acumulado até hoje para vários aportes registrados."""  # Usa taxas diárias efetivamente publicadas desde cada lançamento.
    if not investimentos:  # Evita consultar a API quando não há lançamentos de investimento.
        return Decimal("0.00"), None  # Sem aportes, o rendimento é zero e não há taxa consultada.

    hoje = datetime.now(FUSO_BRASILIA).date()  # Define hoje em Brasília para impedir cálculo com taxas futuras.
    data_limite = min(data_fim, hoje) if data_fim is not None else hoje  # Usa o fechamento do período pedido ou hoje.
    primeira_data = min(data_aporte for _, data_aporte in investimentos) + timedelta(days=1)  # Inicia no dia após o lançamento do aporte.
    if primeira_data > data_limite:  # Trata aportes sem dias úteis dentro do período escolhido.
        return Decimal("0.00"), None  # Retorna rendimento zero sem chamar a API.

    taxas = obter_taxas_cdi_diarias(primeira_data, data_limite)  # Baixa apenas as taxas do período consultado.
    if not taxas:  # Diferencia uma resposta sem dados de um cálculo sem rendimento.
        raise TaxaCDIIndisponivel("A série CDI não retornou taxas para o período do investimento.")  # Interrompe para que o resumo mostre indisponibilidade.
    rendimento_total = Decimal("0")  # Acumula o ganho bruto calculado de cada aporte.
    for aporte, data_aporte in investimentos:  # Calcula a trajetória de cada lançamento separadamente.
        saldo = aporte  # Começa cada trajetória no principal original.
        for data_taxa, taxa_diaria in taxas:  # Percorre as observações CDI em ordem cronológica.
            if data_aporte < data_taxa <= data_limite:  # Conta as taxas somente até o corte escolhido.
                saldo *= _fator_diario(taxa_diaria, percentual_cdi)  # Capitaliza o valor pela taxa diária observada.
        rendimento_total += saldo - aporte  # Soma o ganho deste aporte ao acumulado.

    data_taxa_final = taxas[-1][0] if taxas else None  # Registra a data mais recente quando a API retornou taxas.
    return _arredondar_reais(rendimento_total), data_taxa_final  # Devolve o rendimento total arredondado e a data de corte.


def estimar_evolucao_historica(
    investimentos: list[tuple[Decimal, date]],  # Recebe cada aporte como valor e data do lançamento.
    data_fim: date,  # Limita a curva ao mês escolhido no dashboard.
) -> tuple[list[tuple[date, Decimal, Decimal | None]], date | None]:  # Devolve mês, principal acumulado e saldo bruto estimado.
    """Calcula a evolução mensal dos aportes e do principal corrigido pelo CDI histórico."""  # A curva é bruta e usa taxas observadas, não uma previsão futura.
    aportes = sorted(  # Ordena os lançamentos para manter o cálculo determinístico.
        ((valor, dia) for valor, dia in investimentos if dia <= data_fim),  # Ignora aportes posteriores à data final pedida.
        key=lambda aporte: aporte[1],  # Ordena pela data em que cada aporte foi feito.
    )  # Finaliza a ordenação dos aportes válidos.
    if not aportes:  # Trata mês sem investimentos conhecidos até a referência.
        return [], None  # A curva ficará vazia e o template exibirá uma explicação.

    hoje = datetime.now(FUSO_BRASILIA).date()  # Usa o calendário local para não consultar taxas futuras.
    data_corte = min(data_fim, hoje)  # Limita os dados ao mês selecionado ou ao dia atual, o que vier primeiro.
    primeiro_dia = min(dia for _, dia in aportes)  # Descobre quando começou o histórico de aportes.
    if primeiro_dia > data_corte:  # Trata registros futuros em relação ao corte do painel.
        return [], None  # Não há trajetória observável para mostrar.

    taxas: list[tuple[date, Decimal]] = []  # Guarda as taxas CDI disponíveis no período.
    inicio_taxas = primeiro_dia + timedelta(days=1)  # O aporte começa a render a partir do dia seguinte.
    if inicio_taxas <= data_corte:  # Só consulta o BCB quando existe período para capitalização.
        taxas = obter_taxas_cdi_diarias(inicio_taxas, data_corte)  # Baixa a série histórica uma única vez.
        if not taxas:  # Distingue resposta vazia de um aporte feito hoje.
            raise TaxaCDIIndisponivel("A série CDI não retornou taxas para a evolução dos investimentos.")  # Não cria valores estimados sem observações.

    primeiro_mes = date(primeiro_dia.year, primeiro_dia.month, 1)  # Inicia o eixo no mês do primeiro aporte.
    evolucao: list[tuple[date, Decimal, Decimal | None]] = []  # Prepara os pontos mensais para o gráfico de área.
    mes_atual = primeiro_mes  # Começa no primeiro mês com investimento.
    indice_aporte = 0  # Acompanha quais lançamentos já entraram na linha do tempo.
    indice_taxa = 0  # Acompanha quais taxas CDI já foram aplicadas.
    aportes_ativos: list[list[Decimal | date]] = []  # Guarda a data e o saldo corrente de cada aporte ativo.
    while mes_atual <= data_corte:  # Cria um ponto para cada mês até o corte.
        fim_mes = date(mes_atual.year, mes_atual.month, monthrange(mes_atual.year, mes_atual.month)[1])  # Descobre o último dia do mês.
        checkpoint = min(fim_mes, data_corte)  # Usa a data atual no mês em andamento e o fim do mês nos demais.
        while indice_aporte < len(aportes) and aportes[indice_aporte][1] <= checkpoint:  # Ativa os aportes que já aconteceram neste ponto.
            valor, dia_aporte = aportes[indice_aporte]  # Lê o principal e a data deste novo lançamento.
            aportes_ativos.append([dia_aporte, valor, valor])  # Guarda data, principal fixo e saldo que será capitalizado.
            indice_aporte += 1  # Avança para o próximo lançamento ainda não ativado.
        while indice_taxa < len(taxas) and taxas[indice_taxa][0] <= checkpoint:  # Processa somente as taxas até este mês.
            data_taxa, taxa_diaria = taxas[indice_taxa]  # Lê a data e a taxa diária da observação corrente.
            for aporte_ativo in aportes_ativos:  # Capitaliza cada investimento que já existia antes desta taxa.
                if aporte_ativo[0] < data_taxa:  # Impede render antes do dia seguinte ao aporte.
                    aporte_ativo[2] *= _fator_diario(taxa_diaria, PERCENTUAL_CDI_PADRAO)  # Atualiza o saldo bruto daquele principal.
            indice_taxa += 1  # Marca a taxa como aplicada para não repeti-la no próximo mês.
        principal = sum((aporte[1] for aporte in aportes_ativos), Decimal("0.00"))  # Soma o principal já aportado até este mês.
        saldo_bruto = sum((aporte[2] for aporte in aportes_ativos), Decimal("0.00"))  # Soma os aportes após a capitalização CDI.
        evolucao.append((mes_atual, principal, _arredondar_reais(saldo_bruto)))  # Guarda o ponto mensal calculado.
        if mes_atual.month == 12:  # Avança corretamente da competência de dezembro.
            mes_atual = date(mes_atual.year + 1, 1, 1)  # Passa para janeiro do próximo ano.
        else:  # Avança de janeiro a novembro.
            mes_atual = date(mes_atual.year, mes_atual.month + 1, 1)  # Passa para o mês seguinte.

    data_taxa_final = taxas[-1][0] if taxas else None  # Registra a observação mais recente usada no gráfico.
    return evolucao, data_taxa_final  # Devolve pontos para as linhas de principal e saldo CDI.


def projetar_carteira_com_aportes_mensais(
    principal_inicial: Decimal,  # Recebe o total já aportado até o mês de referência.
    saldo_bruto_inicial: Decimal,  # Recebe o valor atual estimado incluindo rendimentos anteriores.
    aporte_mensal: Decimal,  # Recebe o aporte mensal recorrente usado na projeção.
    meses: int = 12,  # Define o horizonte padrão solicitado para o gráfico.
) -> tuple[list[tuple[int, Decimal, Decimal]], date]:  # Devolve mês projetado, principal e saldo bruto.
    """Projeta aportes recorrentes por meses usando a última taxa CDI diária consultada."""  # A taxa é mantida constante apenas como hipótese de projeção.
    if meses < 1:  # Exige pelo menos um ponto futuro.
        raise ValueError("A projeção precisa ter pelo menos um mês.")  # Evita retornar uma série sem horizonte.
    if principal_inicial < 0 or saldo_bruto_inicial < 0 or aporte_mensal < 0:  # Rejeita valores negativos que não representam aportes.
        raise ValueError("Principal, saldo e aporte mensal não podem ser negativos.")  # Explica a regra antes da consulta CDI.

    data_taxa, taxa_diaria = obter_ultima_taxa_cdi_diaria()  # Busca uma única observação recente no Banco Central.
    fator_mensal = _fator_diario(taxa_diaria, PERCENTUAL_CDI_PADRAO) ** _calcular_dias_uteis_estimados(30)  # Aproxima cada mês por 30 dias corridos e taxa constante.
    principal = principal_inicial  # Inicializa a linha cinza com o que já foi efetivamente aportado.
    saldo_bruto = saldo_bruto_inicial  # Inicializa a linha verde com o valor bruto histórico estimado.
    pontos: list[tuple[int, Decimal, Decimal]] = []  # Prepara os doze pontos mensais da projeção.
    for numero_mes in range(1, meses + 1):  # Avança mês a mês até completar o horizonte.
        principal += aporte_mensal  # Aumenta apenas a linha sem rendimento pelo novo aporte.
        saldo_bruto = (saldo_bruto + aporte_mensal) * fator_mensal  # Considera o aporte no início do mês e capitaliza pelo CDI aproximado.
        pontos.append((numero_mes, principal, saldo_bruto))  # Guarda os valores sem arredondar o cálculo intermediário.
    return pontos, data_taxa  # Devolve a curva e a data da taxa usada como premissa.
