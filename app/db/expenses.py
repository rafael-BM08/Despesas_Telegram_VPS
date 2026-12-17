"""Operações de leitura e gravação na tabela gastos."""  # Este módulo concentra as consultas SQL de gastos.

from datetime import date, datetime, timedelta  # Tipos para datas de referência, horários e limites diários.
from decimal import Decimal  # Tipo exato para dinheiro; evita erros de arredondamento de float.
from typing import Any  # Tipo usado para descrever os dicionários retornados pelo Psycopg.
from zoneinfo import ZoneInfo  # Permite trabalhar com o fuso de Brasília explicitamente.

from app.db.connection import get_connection  # Reutiliza o gerenciador que abre, confirma e fecha conexões.

_FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")  # Define o fuso usado para determinar o mês atual e registrar horários.


def _limites_do_mes(mes_referencia: date | None = None) -> tuple[datetime, datetime]:  # Calcula o início e o fim exclusivo do mês.
    """Retorna o intervalo [início, fim) do mês no fuso de Brasília."""  # O início entra na busca e o fim não entra.
    hoje = datetime.now(_FUSO_BRASILIA).date()  # Descobre a data de hoje em Brasília, não no fuso do servidor.
    referencia = mes_referencia or hoje  # Usa o mês informado ou, se não houver, o mês atual.
    inicio = datetime(referencia.year, referencia.month, 1, tzinfo=_FUSO_BRASILIA)  # Cria meia-noite do primeiro dia local.
    if referencia.month == 12:  # Trata dezembro, cujo próximo mês pertence ao ano seguinte.
        fim = datetime(referencia.year + 1, 1, 1, tzinfo=_FUSO_BRASILIA)  # Define o começo de janeiro do ano seguinte.
    else:  # Trata janeiro a novembro, quando o próximo mês fica no mesmo ano.
        fim = datetime(referencia.year, referencia.month + 1, 1, tzinfo=_FUSO_BRASILIA)  # Define o começo do mês seguinte.
    return inicio, fim  # Entrega os limites para a consulta incluir todo o mês sem duplicar o instante final.


def registrar_gasto(  # Define a operação que grava um gasto novo no banco.
    nome_gasto: str,  # Recebe um nome curto, por exemplo "mercado" ou "ônibus".
    categoria: str,  # Recebe uma das categorias aceitas pela restrição do banco.
    valor_gasto: Decimal,  # Recebe o valor como Decimal para manter os centavos exatos.
    descricao: str | None = None,  # Recebe detalhes opcionais; None será salvo como SQL NULL.
    data_hora: datetime | None = None,  # Recebe a data e hora do gasto ou usa o horário atual de Brasília.
) -> dict[str, Any]:  # Retorna as colunas do gasto que o banco acabou de gravar.
    """Insere um gasto e devolve o registro criado."""  # O PostgreSQL valida categoria e valor de novo.
    if valor_gasto <= 0:  # Verifica cedo uma regra que também existe no banco.
        raise ValueError("O valor do gasto precisa ser maior que zero.")  # Explica o erro sem executar SQL.
    horario = data_hora or datetime.now(_FUSO_BRASILIA)  # Usa a data fornecida ou o momento atual no fuso correto.
    with get_connection() as conn:  # Abre uma conexão e garante que ela feche ao sair deste bloco.
        linha = conn.execute(  # Envia o comando SQL parametrizado ao PostgreSQL.
            # Inicia o SQL multilinha para facilitar a leitura.
            """
            INSERT INTO gastos (nome_gasto, categoria, valor_gasto, data_hora, descricao)  -- Escolhe as colunas que serão preenchidas.
            VALUES (%s, %s, %s, %s, %s)  -- Usa parâmetros para separar dados do comando SQL.
            RETURNING id, nome_gasto, categoria, valor_gasto, data_hora, descricao  -- Pede ao banco o registro criado.
            """  # Finaliza o texto SQL enviado ao banco.
            , (nome_gasto, categoria, valor_gasto, horario, descricao)  # Associa cada %s ao valor correspondente, na mesma ordem.
        ).fetchone()  # Lê a única linha devolvida por RETURNING como dicionário.
    return linha  # Entrega o registro novo ao código que chamou esta função.


def consultar_total_mes(mes_referencia: date | None = None) -> Decimal:  # Soma as despesas do mês, sem incluir aportes de investimento.
    """Retorna despesas de consumo do mês; investimentos são patrimônio, não despesas."""  # A soma é feita pelo PostgreSQL com tipo numérico exato.
    inicio, fim = _limites_do_mes(mes_referencia)  # Converte o mês em duas datas/horas de Brasília.
    with get_connection() as conn:  # Abre uma conexão para a consulta e a fecha ao terminar.
        linha = conn.execute(  # Executa a soma usando os limites como parâmetros.
            # Inicia o SQL multilinha da consulta.
            """
            SELECT COALESCE(SUM(valor_gasto), 0) AS total  -- Soma os valores; se não houver gastos, devolve zero.
            FROM gastos  -- Lê os registros da tabela de gastos.
            WHERE categoria <> 'investimento'  -- Exclui aportes, que serão apresentados separadamente.
              AND data_hora >= %s AND data_hora < %s  -- Inclui desde o início e exclui o início do mês seguinte.
            """  # Finaliza o texto SQL.
            , (inicio, fim)  # Envia os limites em separado para o Psycopg fazer o escape corretamente.
        ).fetchone()  # Lê a linha que contém o total calculado.
    return linha["total"]  # Devolve o total como Decimal, sem converter para float.


def consultar_por_categoria(mes_referencia: date | None = None) -> list[dict[str, Any]]:  # Agrupa despesas de consumo, excluindo investimentos.
    """Retorna despesa por categoria; aportes de investimento ficam fora deste agrupamento."""  # Cada item representa uma categoria encontrada naquele mês.
    inicio, fim = _limites_do_mes(mes_referencia)  # Calcula o intervalo mensal no fuso de Brasília.
    with get_connection() as conn:  # Abre conexão para buscar os dados agrupados.
        linhas = conn.execute(  # Executa consulta que soma valores em cada categoria.
            # Inicia o SQL multilinha.
            """
            SELECT categoria, SUM(valor_gasto) AS total  -- Retorna o nome da categoria e a soma dos seus gastos.
            FROM gastos  -- Lê os registros salvos.
            WHERE categoria <> 'investimento'  -- Mantém a consulta focada em despesas de consumo.
              AND data_hora >= %s AND data_hora < %s  -- Limita o agrupamento ao mês escolhido.
            GROUP BY categoria  -- Junta os registros que têm a mesma categoria.
            ORDER BY total DESC, categoria ASC  -- Mostra primeiro as categorias de maior gasto.
            """  # Finaliza o texto SQL.
            , (inicio, fim)  # Informa ao Psycopg os limites mensais da consulta.
        ).fetchall()  # Lê todas as categorias encontradas como uma lista de dicionários.
    return linhas  # Devolve os resultados sem alterar a precisão dos valores.


def listar_investimentos_mes(mes_referencia: date) -> list[dict[str, Any]]:  # Busca aportes classificados como investimento no mês.
    """Retorna valor e data de cada lançamento da categoria investimento no mês informado."""  # Esses dados permitem estimar o CDI desde cada aporte.
    inicio, fim = _limites_do_mes(mes_referencia)  # Reutiliza os limites mensais no fuso de Brasília.
    with get_connection() as conn:  # Abre uma conexão apenas durante a consulta.
        linhas = conn.execute(  # Executa a consulta parametrizada sem concatenar dados no SQL.
            # Inicia o SQL multilinha para selecionar apenas os campos necessários.
            """
            SELECT valor_gasto, data_hora  -- O valor é o principal e a data define quando começa a estimativa.
            FROM gastos  -- Consulta os lançamentos financeiros existentes.
            WHERE categoria = 'investimento'  -- Considera somente os lançamentos classificados como investimento.
              AND data_hora >= %s AND data_hora < %s  -- Restringe os aportes ao mês de referência.
            ORDER BY data_hora ASC, id ASC  -- Mantém uma ordem estável, do aporte mais antigo ao mais novo.
            """  # Finaliza o SQL enviado ao PostgreSQL.
            , (inicio, fim)  # Associa os limites calculados aos marcadores %s.
        ).fetchall()  # Lê todos os aportes daquele mês.
    return linhas  # Devolve os aportes para o serviço de simulação CDI.


def listar_gastos_mes(mes_referencia: date) -> list[dict[str, Any]]:  # Busca os lançamentos detalhados de um mês.
    """Retorna nome, categoria, valor, horário e descrição dos gastos do mês."""  # O dashboard usa as linhas para a tabela e os gráficos.
    inicio, fim = _limites_do_mes(mes_referencia)  # Reaproveita o intervalo mensal no fuso de Brasília.
    with get_connection() as conn:  # Abre uma conexão para ler os registros.
        linhas = conn.execute(  # Seleciona os campos necessários com consulta parametrizada.
            # Inicia o SQL multilinha que alimenta a tabela de gastos do painel.
            """
            SELECT nome_gasto, categoria, valor_gasto, data_hora, descricao  -- Campos que serão apresentados no painel.
            FROM gastos  -- Lê os registros financeiros armazenados.
            WHERE data_hora >= %s AND data_hora < %s  -- Restringe os lançamentos ao mês solicitado.
            ORDER BY data_hora DESC, id DESC  -- Mostra primeiro os gastos mais recentes.
            """  # Finaliza a consulta SQL.
            , (inicio, fim)  # Envia os limites como parâmetros ao Psycopg.
        ).fetchall()  # Lê todas as linhas do mês.
    return linhas  # Devolve os dados sem converter os valores Decimal.


def listar_investimentos_ate(data_limite: date) -> list[dict[str, Any]]:  # Busca aportes desde o início até o mês escolhido.
    """Retorna aportes históricos para montar a curva de principal e rendimento CDI."""  # A data limite é inclusiva no calendário local.
    limite_exclusivo = datetime(data_limite.year, data_limite.month, data_limite.day, tzinfo=_FUSO_BRASILIA) + timedelta(days=1)  # Converte o fim do dia local para um limite exclusivo.
    with get_connection() as conn:  # Abre uma conexão apenas durante a consulta histórica.
        linhas = conn.execute(  # Busca todos os aportes anteriores ao limite, sem carregar descrições desnecessárias.
            # Inicia o SQL multilinha que alimenta o gráfico de investimentos.
            """
            SELECT valor_gasto, data_hora  -- Valor investido e data a partir da qual começa a capitalização.
            FROM gastos  -- Os aportes continuam guardados na tabela comum de lançamentos.
            WHERE categoria = 'investimento'  -- Separa investimentos das despesas de consumo.
              AND data_hora < %s  -- Inclui qualquer horário do último dia do mês solicitado.
            ORDER BY data_hora ASC, id ASC  -- Mantém a trajetória dos aportes em ordem cronológica.
            """  # Finaliza o SQL parametrizado.
            , (limite_exclusivo,)  # Envia o limite como parâmetro, sem concatenar no SQL.
        ).fetchall()  # Lê todos os investimentos até a data de corte.
    return linhas  # Devolve os aportes para o serviço que calcula a curva CDI.


def listar_ultimos_gastos(limite: int = 10) -> list[dict[str, Any]]:  # Lista os gastos mais recentes.
    """Retorna até `limite` gastos, do mais recente para o mais antigo."""  # O padrão é mostrar os dez últimos registros.
    if limite < 1:  # Impede pedir zero ou uma quantidade negativa de linhas.
        raise ValueError("O limite precisa ser pelo menos 1.")  # Informa como corrigir o parâmetro.
    with get_connection() as conn:  # Abre conexão para ler os últimos gastos.
        linhas = conn.execute(  # Envia a consulta ordenada e parametrizada.
            # Inicia o SQL multilinha.
            """
            SELECT id, nome_gasto, categoria, valor_gasto, data_hora, descricao  -- Escolhe os campos úteis para exibição.
            FROM gastos  -- Lê os registros da tabela gastos.
            ORDER BY data_hora DESC, id DESC  -- Ordena do mais recente ao mais antigo, desempatando pelo id.
            LIMIT %s  -- Limita a quantidade de registros retornados.
            """  # Finaliza o texto SQL.
            , (limite,)  # Passa limite como parâmetro; a vírgula indica uma tupla de um elemento.
        ).fetchall()  # Lê todos os registros solicitados.
    return linhas  # Devolve a lista de gastos em formato de dicionário.


def apagar_ultimo_gasto() -> dict[str, Any] | None:  # Apaga o gasto mais recente que está salvo.
    """Apaga e retorna o gasto mais recente; retorna None se a tabela estiver vazia."""  # Evita erro quando ainda não há gastos.
    with get_connection() as conn:  # Abre conexão para executar a remoção dentro de uma transação.
        linha = conn.execute(  # Executa a remoção atômica e recupera os dados apagados.
            # Inicia o SQL multilinha.
            """
            DELETE FROM gastos  -- Remove o registro escolhido na condição abaixo.
            WHERE id = (  -- Restringe a remoção ao identificador do gasto mais recente.
                SELECT id FROM gastos  -- Procura qual registro deve ser removido.
                ORDER BY data_hora DESC, id DESC  -- Define o mais recente e desempata pelo id.
                LIMIT 1  -- Escolhe apenas um registro.
            )  -- Fecha a subconsulta que escolhe o identificador.
            RETURNING id, nome_gasto, categoria, valor_gasto, data_hora, descricao  -- Devolve os dados do gasto removido.
            """  # Finaliza o texto SQL.
        ).fetchone()  # Lê o gasto removido ou None se não havia nenhum.
    return linha  # Devolve o gasto para confirmação ou None para indicar tabela vazia.

