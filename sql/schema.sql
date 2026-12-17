-- ATENÇÃO: os comandos DROP abaixo estão comentados porque apagam tabelas e todos os seus dados.
-- Remova os dois hífens de cada comando somente se quiser excluir as tabelas antigas em inglês.
-- DROP TABLE IF EXISTS income; -- Apaga a tabela antiga de salários em inglês e seus dados.
-- DROP TABLE IF EXISTS expenses; -- Apaga a tabela antiga de gastos em inglês e seus dados.

-- Cria a tabela de salários; IF NOT EXISTS evita erro se ela já existir.
CREATE TABLE IF NOT EXISTS salarios (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, -- Gera um identificador numérico único para cada salário.
    mes_referencia DATE NOT NULL UNIQUE CHECK (EXTRACT(DAY FROM mes_referencia) = 1), -- Guarda um único salário por mês e exige que a data seja o primeiro dia do mês.
    valor_salario NUMERIC(12, 2) NOT NULL CHECK (valor_salario > 0), -- Armazena o salário com precisão de centavos e exige valor positivo.
    criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW() -- Registra automaticamente quando o salário foi cadastrado.
); -- Finaliza a criação da tabela salarios.

-- Cria a tabela de gastos; IF NOT EXISTS evita erro se ela já existir.
CREATE TABLE IF NOT EXISTS gastos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, -- Gera um identificador numérico único para cada gasto.
    nome_gasto TEXT NOT NULL, -- Guarda o nome curto do gasto, como mercado ou passagem.
    categoria TEXT NOT NULL CHECK (categoria IN ('mercado', 'investimento', 'transporte', 'lazer', 'contas', 'saude', 'alimentacao','vestuario','viagem', 'outros')), -- Aceita somente as categorias definidas para o projeto.
    valor_gasto NUMERIC(12, 2) NOT NULL CHECK (valor_gasto > 0), -- Armazena o gasto com precisão de centavos e exige valor positivo.
    data_hora TIMESTAMPTZ NOT NULL DEFAULT NOW(), -- Guarda a data e hora do gasto; usa o momento atual quando não informado.
    descricao TEXT -- Guarda detalhes adicionais do gasto; pode ficar vazia (NULL).
); -- Finaliza a criação da tabela gastos.

-- Cria um índice pela data e hora do gasto; IF NOT EXISTS permite executar este comando novamente.
CREATE INDEX IF NOT EXISTS idx_gastos_data_hora ON gastos (data_hora); -- Acelera consultas que filtram gastos por data ou período.

