"""Consulta a série diária do CDI publicada pelo Banco Central no SGS."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx


CODIGO_SERIE_CDI_DIARIO = 12  # A série 12 do SGS fornece CDI diário em percentual ao dia.
URL_BASE_SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs"  # Endpoint público de séries temporais do Banco Central.
TIMEOUT_SEGUNDOS = 20  # Limita o tempo de espera para a consulta não travar o bot.
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")  # Mantém as datas da taxa alinhadas ao calendário local do usuário.


class TaxaCDIIndisponivel(RuntimeError):  # Identifica falhas ao consultar ou interpretar a taxa pública.
    """Erro amigável usado quando não há taxa CDI acessível para o cálculo."""


def obter_taxas_cdi_diarias(data_inicio: date, data_fim: date) -> list[tuple[date, Decimal]]:  # Consulta a série diária em partes seguras.
    """Devolve pares (data, taxa diária em percentual) no intervalo informado."""  # A API limita o tamanho de algumas consultas diárias.
    if data_inicio > data_fim:  # Evita uma requisição inválida quando o intervalo estiver invertido.
        return []  # Nenhuma observação pode existir em um intervalo vazio.

    observacoes: list[tuple[date, Decimal]] = []  # Acumula as taxas de cada janela consultada.
    inicio_janela = data_inicio  # Começa a primeira consulta na data solicitada.
    while inicio_janela <= data_fim:  # Continua até cobrir todo o período pedido.
        fim_janela = min(data_fim, inicio_janela + timedelta(days=365 * 9))  # Mantém cada consulta abaixo do limite de dez anos do SGS.
        url = f"{URL_BASE_SGS}.{CODIGO_SERIE_CDI_DIARIO}/dados"  # Forma o endereço da série diária CDI.
        parametros = {  # Define os parâmetros que o SGS espera para responder em JSON.
            "formato": "json",  # Solicita uma lista de objetos JSON.
            "dataInicial": inicio_janela.strftime("%d/%m/%Y"),  # Envia a data inicial no padrão brasileiro do SGS.
            "dataFinal": fim_janela.strftime("%d/%m/%Y"),  # Envia a data final no padrão brasileiro do SGS.
        }  # Finaliza os parâmetros da requisição.

        try:  # Separa problemas de rede e de formato da resposta em uma mensagem entendível.
            resposta = httpx.get(url, params=parametros, timeout=TIMEOUT_SEGUNDOS)  # Faz a consulta HTTP com limite de espera.
            resposta.raise_for_status()  # Converte respostas HTTP de erro em exceções.
            dados = resposta.json()  # Converte o corpo JSON em dados Python.
            for item in dados:  # Percorre as observações de taxa devolvidas pelo SGS.
                data_observacao = date.fromisoformat("-".join(reversed(item["data"].split("/"))))  # Converte DD/MM/AAAA para date.
                valor_observacao = Decimal(item["valor"].replace(",", "."))  # Converte o texto da taxa em decimal sem usar float.
                observacoes.append((data_observacao, valor_observacao))  # Guarda data e taxa com precisão decimal.
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as erro:  # Captura falha HTTP, JSON e campos inesperados.
            raise TaxaCDIIndisponivel("Não foi possível consultar a série CDI do Banco Central.") from erro  # Informa ao chamador que não deve inventar uma taxa.

        inicio_janela = fim_janela + timedelta(days=1)  # Começa a janela seguinte no dia posterior, sem duplicar observações.

    observacoes.sort(key=lambda observacao: observacao[0])  # Deixa as observações em ordem cronológica.
    return observacoes  # Devolve as taxas consultadas no intervalo.


def obter_ultima_taxa_cdi_diaria() -> tuple[date, Decimal]:  # Busca a observação mais recente que a série possui.
    """Retorna a data e o valor CDI diário mais recente publicado no SGS."""  # Dias sem expediente não têm observação, então consulta uma janela recente.
    hoje = datetime.now(FUSO_BRASILIA).date()  # Usa a data corrente de Brasília como limite da consulta.
    inicio = hoje - timedelta(days=20)  # Vinte dias cobrem fins de semana e feriados sem pedir muitos dados.
    observacoes = obter_taxas_cdi_diarias(inicio, hoje)  # Obtém as taxas recentes já validadas.
    if not observacoes:  # Trata a possibilidade de o Banco Central ainda não ter publicado uma observação.
        raise TaxaCDIIndisponivel("A série CDI não retornou nenhuma taxa recente.")  # Evita simular com taxa inventada.
    return observacoes[-1]  # As observações já estão ordenadas, então a última é a mais recente.
