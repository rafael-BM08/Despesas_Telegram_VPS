"""Funções para abrir e fechar conexões com PostgreSQL, incluindo o Neon."""  # Explica o objetivo geral deste módulo.

import os  # Permite ler configurações guardadas nas variáveis de ambiente.
from contextlib import contextmanager  # Cria um gerenciador para usar a conexão com `with`.
from typing import Iterator  # Descreve o tipo de objeto entregue pelo gerenciador.

import psycopg  # Biblioteca Psycopg 3 que conversa com o PostgreSQL.
from psycopg import Connection  # Tipo usado para indicar que o objeto é uma conexão Psycopg.
from psycopg.rows import dict_row  # Faz cada linha retornada pelo banco funcionar como um dicionário.
from dotenv import load_dotenv  # Lê variáveis locais do arquivo .env durante o desenvolvimento.

load_dotenv()  # Carrega o .env, se existir; na Vercel, as variáveis são configuradas no painel.


@contextmanager  # Permite usar a função com `with` e garante a limpeza ao sair do bloco.
def get_connection() -> Iterator[Connection]:  # Define uma função que fornece uma conexão temporária.
    """Abre conexão, entrega ao chamador, confirma ou desfaz a transação e fecha."""  # Resume o ciclo de vida da conexão.
    database_url = os.getenv("DATABASE_URL")  # Lê a URL do banco sem gravá-la neste arquivo.
    if not database_url:  # Verifica se a variável está ausente ou vazia.
        raise RuntimeError(  # Interrompe a operação com um erro que aponta a configuração faltante.
            "A variável DATABASE_URL não está definida. Configure-a no ambiente."  # Mensagem sem revelar credenciais.
        )  # Finaliza a criação do erro de configuração.

    conn = psycopg.connect(  # Abre a conexão com o PostgreSQL usando a URL lida acima.
        database_url,  # Contém endereço, nome do banco e credenciais; mantenha-a privada.
        connect_timeout=10,  # Desiste de conectar após 10 segundos para evitar espera indefinida.
        row_factory=dict_row,  # Faz consultas retornarem linhas acessíveis por nome de coluna, como linha["id"].
    )  # Finaliza a abertura da conexão.

    try:  # Inicia o bloco que controla o sucesso, os erros e o fechamento da conexão.
        yield conn  # Pausa aqui e entrega a conexão ao código que usou `with get_connection()`.
        conn.commit()  # Confirma no banco as alterações feitas se o bloco terminou sem erro.
    except Exception:  # Executa este trecho se uma consulta ou o próprio bloco causar um erro.
        conn.rollback()  # Desfaz as alterações desta transação para não deixar gravações parciais.
        raise  # Relança o mesmo erro para que o código chamador possa tratá-lo.
    finally:  # Este trecho roda tanto no sucesso quanto no erro.
        conn.close()  # Fecha a conexão e libera recursos do banco.

