"""Operações de leitura e gravação na tabela salarios."""  # Este módulo concentra as consultas SQL de salários.

from datetime import date  # Tipo usado para representar o mês de referência.
from decimal import Decimal  # Tipo exato para valores monetários, com precisão de centavos.
from typing import Any  # Tipo usado para descrever o dicionário retornado pelo Psycopg.

from app.db.connection import get_connection  # Reutiliza o gerenciador que abre, confirma e fecha conexões.


def _validar_mes(mes_referencia: date) -> None:  # Confere que a data representa o primeiro dia de um mês.
    """Garante que mes_referencia esteja no formato YYYY-MM-01."""  # Esse formato é exigido pelo esquema da tabela.
    if mes_referencia.day != 1:  # Verifica o dia do mês recebido.
        raise ValueError("A data de referência precisa ser o primeiro dia do mês.")  # Interrompe antes de enviar SQL inválido.


def registrar_salario(mes_referencia: date, valor_salario: Decimal) -> dict[str, Any]:  # Cria ou atualiza o salário de um mês.
    """Salva o salário do mês e retorna o registro armazenado."""  # Se o mês já existir, o valor será atualizado.
    _validar_mes(mes_referencia)  # Verifica o formato da data antes de abrir conexão.
    if valor_salario <= 0:  # Confere a regra de valor positivo também no código Python.
        raise ValueError("O valor do salário precisa ser maior que zero.")  # Dá uma mensagem direta antes da consulta.
    with get_connection() as conn:  # Abre uma conexão e fecha automaticamente ao sair do bloco.
        linha = conn.execute(  # Executa o comando SQL para inserir ou atualizar o salário.
            # Inicia o SQL multilinha para facilitar a leitura.
            """
            INSERT INTO salarios (mes_referencia, valor_salario)  -- Define as colunas preenchidas no novo salário.
            VALUES (%s, %s)  -- Usa parâmetros para enviar data e valor sem concatenar texto SQL.
            ON CONFLICT (mes_referencia) DO UPDATE  -- Se já houver salário no mês, atualiza o registro existente.
            SET valor_salario = EXCLUDED.valor_salario  -- Substitui o valor antigo pelo novo valor informado.
            RETURNING id, mes_referencia, valor_salario, criado_em  -- Devolve o registro que foi criado ou atualizado.
            """  # Finaliza o texto SQL enviado ao PostgreSQL.
            , (mes_referencia, valor_salario)  # Associa os valores aos marcadores %s na ordem em que aparecem.
        ).fetchone()  # Lê a linha devolvida por RETURNING como um dicionário.
    return linha  # Entrega o salário salvo ao código que chamou a função.


def consultar_salario(mes_referencia: date) -> Decimal | None:  # Busca o salário registrado para um mês.
    """Retorna o valor do salário ou None se ainda não foi cadastrado."""  # None significa que a consulta não encontrou linha.
    _validar_mes(mes_referencia)  # Garante que a busca use o primeiro dia do mês.
    with get_connection() as conn:  # Abre uma conexão para fazer a consulta e fecha ao terminar.
        linha = conn.execute(  # Envia a consulta SQL com a data como parâmetro.
            # Inicia o SQL multilinha.
            """
            SELECT valor_salario  -- Pede ao banco somente o valor do salário.
            FROM salarios  -- Procura esse valor na tabela de salários.
            WHERE mes_referencia = %s  -- Restringe a busca ao mês informado.
            """  # Finaliza o texto SQL.
            , (mes_referencia,)  # Passa a data como tupla de um elemento para o marcador %s.
        ).fetchone()  # Lê uma linha ou retorna None caso o mês ainda não tenha salário.
    if linha is None:  # Verifica se a consulta não encontrou salário cadastrado.
        return None  # Informa a ausência sem inventar ou usar um valor padrão.
    return linha["valor_salario"]  # Retorna o valor como Decimal, preservando os centavos.

