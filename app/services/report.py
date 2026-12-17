"""Formata a mensagem de fechamento mensal enviada ao Telegram."""

from datetime import date

from app.services.dashboard import formatar_reais  # Reutiliza a formatação brasileira do painel.


def montar_mensagem_mensal(dados: dict, link_dashboard: str) -> str:  # Monta o texto curto que acompanha o link do painel.
    """Cria um resumo legível sem recalcular os valores preparados pelo dashboard."""  # Mantém um único lugar para a mensagem mensal.
    salario = dados["salario"]  # Lê o salário cadastrado para o mês.
    saldo = dados["saldo"]  # Lê o saldo já calculado pelo serviço do painel.
    rendimento = dados["rendimento_cdi"]  # Lê a estimativa CDI ou None se a taxa estiver indisponível.
    data_cdi = dados["data_taxa_cdi"]  # Lê a data da última taxa usada na estimativa.
    linhas = [  # Organiza a mensagem como uma lista para facilitar futuras alterações.
        f"📊 Resumo financeiro — {dados['mes_titulo']}",  # Identifica o mês resumido.
        f"💸 Despesas de consumo: {formatar_reais(dados['total_gasto'])}",  # Apresenta somente despesas, sem aportes de investimento.
        f"🧾 Despesas registradas: {dados['quantidade_gastos']}",  # Conta somente despesas de consumo.
        f"💰 Salário cadastrado: {formatar_reais(salario)}",  # Mostra o salário ou que ele não foi cadastrado.
        f"◈ Saldo após despesas e aportes: {formatar_reais(saldo)}",  # Mostra o saldo disponível apenas se houver salário cadastrado.
        f"📈 Aportes em investimentos: {formatar_reais(dados['valor_investido'])}",  # Mostra os aportes classificados como investimento.
        f"🏦 Total aportado acumulado até o mês: {formatar_reais(dados['valor_investido_acumulado'])}",  # Soma o principal dos aportes desde o início até o período fechado.
    ]  # Finaliza as linhas principais.
    if rendimento is None:  # Trata indisponibilidade da consulta CDI sem inventar um valor.
        linhas.append("Rendimento CDI estimado: indisponível neste momento.")  # Explica que não há estimativa válida.
    elif data_cdi is None:  # Trata aportes sem taxas publicadas até o corte do mês.
        linhas.append(f"Rendimento CDI estimado: {formatar_reais(rendimento)} bruto; ainda sem taxa diária acumulada.")  # Evita formatar uma data ausente.
    else:  # Inclui a estimativa apenas quando o serviço CDI retornou dados.
        linhas.append(f"Rendimento CDI estimado: {formatar_reais(rendimento)} bruto até {data_cdi:%d/%m/%Y}.")  # Informa o corte e que o valor é bruto.
        linhas.append("Estimativa: considera a taxa histórica consultada e não desconta impostos ou taxas do produto.")  # Resume as limitações do cálculo.
    linhas.extend(["", "📊 Abra seu painel interativo:", link_dashboard])  # Acrescenta o link que abre gráficos e lançamentos.
    return "\n".join(linhas)  # Junta tudo em uma única mensagem formatada.


def montar_resumo_solicitado(dados: dict, data_consulta: date, link_dashboard: str | None = None) -> str:
    """Monta uma resposta curta e determinística para /resumo e pedidos equivalentes."""
    mes = dados["mes_titulo"].capitalize()
    linhas = [
        f"📊 Seu resumo de {mes} até {data_consulta:%d/%m/%Y}",
        f"💸 Despesas: {formatar_reais(dados['total_gasto'])} ({dados['quantidade_gastos']} lançamento(s))",
        f"📈 Aportes em investimentos: {formatar_reais(dados['valor_investido'])}",
        f"🏦 Total aportado acumulado até {dados['mes_titulo']}: {formatar_reais(dados['valor_investido_acumulado'])}",
    ]

    if dados["valor_investido"] == 0:
        linhas.append("💹 Rendimento CDI: sem aportes registrados neste mês.")
    elif dados["rendimento_cdi"] is None:
        linhas.append("💹 Rendimento CDI: indisponível no momento; não foi possível consultar a taxa.")
    elif dados["data_taxa_cdi"] is None:
        linhas.append(
            f"💹 Rendimento CDI estimado: {formatar_reais(dados['rendimento_cdi'])} bruto; "
            "o aporte ainda não acumulou uma taxa diária."
        )
    else:
        linhas.append(
            f"💹 Rendimento CDI estimado: {formatar_reais(dados['rendimento_cdi'])} bruto "
            f"até {dados['data_taxa_cdi']:%d/%m/%Y}."
        )

    if dados["salario"] is None:
        linhas.append("💰 Salário: ainda não cadastrado para este mês.")
        linhas.append("➕ Use /salario valor para informar o salário do mês.")
    else:
        linhas.append(f"💰 Salário: {formatar_reais(dados['salario'])}")
        linhas.append(f"✅ Saldo após despesas e aportes: {formatar_reais(dados['saldo'])}")

    if dados["quantidade_lancamentos"] == 0 and dados["salario"] is None:
        linhas.append("Ainda não há movimentações ou salário registrados neste mês.")
    else:
        linhas.append("Resumo atualizado com os registros salvos na sua conta.")

    if link_dashboard:
        linhas.extend(["", "📊 Abra seu dashboard interativo:", link_dashboard])
    return "\n".join(linhas)
