"""Modelos Pydantic que validam os dados recebidos pela aplicação."""  # Explica que este módulo concentra os formatos e as regras das entradas.

from datetime import date, datetime  # Importa os tipos usados nas datas de referência e nos lançamentos.
from decimal import Decimal  # Usa números decimais exatos para valores monetários.
from typing import Literal  # Permite restringir um campo a um conjunto fixo de textos.

from pydantic import BaseModel, Field, field_validator  # Importa a base dos modelos, metadados/restrições e validação customizada.

CATEGORIAS = (  # Define em um único lugar as categorias aceitas pelo domínio e pelo agente.
    "mercado",  # Categoria de compras de mercado.
    "investimento",  # Categoria de aplicações e investimentos.
    "transporte",  # Categoria de deslocamentos e transporte.
    "lazer",  # Categoria de atividades de lazer.
    "contas",  # Categoria de contas e despesas recorrentes.
    "saude",  # Categoria de despesas de saúde.
    "alimentacao",  # Categoria de alimentação fora ou dentro de casa.
    "vestuario",  # Categoria de roupas e acessórios.
    "viagem",  # Categoria de viagens.
    "outros",  # Categoria para gastos que não se encaixam nas demais.
)  # Fecha a tupla; outros módulos podem importá-la para manter a lista sincronizada.

Categoria = Literal[*CATEGORIAS]  # Constrói a união literal usando a mesma tupla, sem manter uma segunda lista manual.


class GastoIn(BaseModel):  # Define e valida os dados de uma despesa ou aporte financeiro.
    nome_gasto: str = Field(min_length=1, description="Nome curto derivado do item citado pelo usuário, por exemplo 'Gasto mercado', 'Ônibus' ou 'Aporte mensal'.")  # Exige um nome não vazio e ajuda o agente a formar o rótulo sem pedir confirmação.
    categoria: Categoria = Field(description="Categoria permitida que melhor corresponde ao item informado; investimento representa um aporte, não uma despesa.")  # Rejeita categorias fora da lista fixa e orienta o agente a classificar descrições claras.
    valor_gasto: Decimal = Field(gt=0, description="Valor do lançamento em reais, maior que zero.")  # Exige valor positivo sem perder precisão monetária.
    descricao: str | None = Field(default=None, description="Detalhes opcionais do gasto.")  # Permite omitir a descrição ou informar texto.
    data_hora: datetime | None = Field(default=None, description="Data e hora do gasto; se omitida, o serviço usa o horário atual.")  # Permite data opcional; a camada de banco fornece o padrão atual.


class SalarioIn(BaseModel):  # Define e valida os dados usados para registrar o salário de um mês.
    mes_referencia: date = Field(description="Data de referência no primeiro dia do mês, por exemplo 2026-12-01.")  # Recebe uma data completa, cujo dia será validado abaixo.
    valor_salario: Decimal = Field(gt=0, description="Valor do salário em reais, maior que zero.")  # Exige salário positivo com precisão decimal.

    @field_validator("mes_referencia")  # Executa o método abaixo ao validar o campo mes_referencia.
    @classmethod  # Declara o validador como método da classe, conforme a API do Pydantic 2.
    def validar_primeiro_dia(cls, valor: date) -> date:  # Recebe a data já convertida e devolve-a se for válida.
        if valor.day != 1:  # Confere a mesma regra exigida pela tabela salarios no PostgreSQL.
            raise ValueError("A data de referência precisa ser o primeiro dia do mês.")  # Faz o Pydantic retornar um erro de validação claro.
        return valor  # Mantém a data validada no modelo.


class SimulacaoIn(BaseModel):  # Define e valida as premissas recebidas para uma simulação de investimento.
    aporte: Decimal = Field(gt=0, description="Valor inicial aplicado em reais, maior que zero.")  # Exige aporte positivo e preserva centavos.
    percentual_cdi: Decimal = Field(default=Decimal("100"), gt=0, description="Percentual do CDI; o padrão é 100%.")  # Usa 100% do CDI quando a pessoa não informa outro percentual.
    prazo_dias: int = Field(ge=1, description="Prazo em dias corridos; seis anos correspondem aproximadamente a 2190 dias.")  # Exige prazo positivo e deixa o modelo converter anos para dias.


class SimulacaoCDI(BaseModel):  # Representa o resultado estimado de uma aplicação atrelada ao CDI.
    aporte: Decimal = Field(gt=0, description="Valor inicial aplicado em reais.")  # Registra o principal usado no cálculo.
    percentual_cdi: Decimal = Field(gt=0, description="Percentual do CDI considerado na estimativa.")  # Registra a proporção CDI usada.
    prazo_dias: int = Field(ge=1, description="Prazo projetado em dias corridos.")  # Registra o prazo informado.
    dias_uteis_estimados: int = Field(ge=1, description="Quantidade aproximada de dias úteis no prazo.")  # Expõe a conversão usada para capitalização.
    data_taxa_cdi: date = Field(description="Data da última taxa diária CDI publicada consultada.")  # Permite saber a data da taxa de referência.
    taxa_cdi_diaria_percentual: Decimal = Field(gt=0, description="Taxa CDI diária publicada, em percentual ao dia.")  # Mantém a unidade devolvida pela série do BCB.
    montante_bruto_estimado: Decimal = Field(gt=0, description="Valor total estimado antes de impostos e taxas.")  # Mostra principal mais rendimento bruto.
    rendimento_bruto_estimado: Decimal = Field(ge=0, description="Rendimento estimado antes de impostos e taxas.")  # Mostra apenas o ganho bruto projetado.
    observacao: str = Field(description="Premissas e limitações da estimativa.")  # Explica que a taxa futura pode mudar e o valor líquido será diferente.

class ResumoMensal(BaseModel):  # Representa os dados calculados e consultados para um resumo mensal.
    mes_referencia: date = Field(description="Primeiro dia do mês resumido.")  # Identifica a qual mês pertencem os valores.
    valor_gasto_mes: Decimal = Field(ge=0, description="Total das despesas de consumo no mês, sem aportes de investimento.")  # Aceita mês sem despesas e exclui aportes.
    gastos_por_categoria: dict[Categoria, Decimal] = Field(default_factory=dict, description="Total de despesas de consumo por categoria, sem investimentos.")  # Guarda os totais calculados pelo banco por categoria.
    valor_salario: Decimal | None = Field(default=None, description="Salário cadastrado para o mês, se houver.")  # None indica que não existe salário cadastrado.
    saldo: Decimal | None = Field(default=None, description="Salário menos despesas de consumo e aportes; None quando não há salário cadastrado.")  # Investimentos reduzem o saldo disponível, mas não entram como despesa.
    valor_investido_mes: Decimal = Field(ge=0, default=Decimal("0"), description="Principal classificado como investimento neste mês.")  # Soma os lançamentos na categoria investimento do mês.
    valor_investido_acumulado: Decimal = Field(ge=0, default=Decimal("0"), description="Principal de todos os aportes até o último dia do mês resumido.")  # Soma os aportes mês a mês, sem incluir rendimento.
    rendimento_estimado_investimentos_mes: Decimal | None = Field(default=None, description="Rendimento CDI bruto dos aportes deste mês até o fim do mês consultado ou hoje, se o mês ainda estiver aberto; None se a API estiver indisponível.")  # Diferencia rendimento calculado de rendimento ainda indisponível.
    data_taxa_cdi: date | None = Field(default=None, description="Data da última taxa CDI usada no cálculo histórico, quando disponível.")  # Informa até que data a série pública foi consultada.
