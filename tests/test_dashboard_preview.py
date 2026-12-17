"""Gera uma prévia local do dashboard usando dados fictícios, sem acessar o banco."""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

# Inclui a raiz do projeto quando o arquivo é executado diretamente pelo Python.
RAIZ_PROJETO = Path(__file__).resolve().parents[1]
if str(RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROJETO))

from app.services import dashboard


def test_gerar_preview_dashboard(monkeypatch) -> None:
    """Renderiza um mês de exemplo e grava o HTML para abrir no navegador."""
    fuso = ZoneInfo("America/Sao_Paulo")
    mes = date(2026, 12, 1)
    gastos = [
        {
            "nome_gasto": "Compras do mês",
            "categoria": "mercado",
            "valor_gasto": Decimal("485.70"),
            "data_hora": datetime(2026, 12, 2, 18, 30, tzinfo=fuso),
            "descricao": "Mercado e itens para casa",
        },
        {
            "nome_gasto": "Aporte mensal",
            "categoria": "investimento",
            "valor_gasto": Decimal("300.00"),
            "data_hora": datetime(2026, 12, 5, 10, 0, tzinfo=fuso),
            "descricao": "Simulação ilustrativa de investimento",
        },
        {
            "nome_gasto": "Ônibus e metrô",
            "categoria": "transporte",
            "valor_gasto": Decimal("126.40"),
            "data_hora": datetime(2026, 12, 9, 8, 15, tzinfo=fuso),
            "descricao": "Transporte público",
        },
        {
            "nome_gasto": "Conta de energia",
            "categoria": "contas",
            "valor_gasto": Decimal("218.90"),
            "data_hora": datetime(2026, 12, 12, 14, 0, tzinfo=fuso),
            "descricao": "Conta mensal",
        },
        {
            "nome_gasto": "Almoço",
            "categoria": "alimentacao",
            "valor_gasto": Decimal("54.50"),
            "data_hora": datetime(2026, 12, 15, 12, 20, tzinfo=fuso),
            "descricao": "Refeição fora de casa",
        },
        {
            "nome_gasto": "Consulta odontológica",
            "categoria": "saude",
            "valor_gasto": Decimal("180.00"),
            "data_hora": datetime(2026, 12, 16, 9, 0, tzinfo=fuso),
            "descricao": "Consulta de rotina",
        },
        {
            "nome_gasto": "Assinatura de música",
            "categoria": "lazer",
            "valor_gasto": Decimal("39.90"),
            "data_hora": datetime(2026, 12, 16, 18, 0, tzinfo=fuso),
            "descricao": "Plano mensal",
        },
    ]
    gastos.sort(key=lambda gasto: gasto["data_hora"], reverse=True)
    dados_exemplo = {
        "mes_referencia": mes,
        "mes_titulo": "dezembro de 2026",
        "gastos": gastos,
        "total_gasto": Decimal("1105.40"),
        "salario": Decimal("5200.00"),
        "saldo": Decimal("3794.60"),
        "totais_por_categoria": {
            "mercado": Decimal("485.70"),
            "transporte": Decimal("126.40"),
            "contas": Decimal("218.90"),
            "alimentacao": Decimal("54.50"),
            "saude": Decimal("180.00"),
            "lazer": Decimal("39.90"),
        },
        "valor_investido": Decimal("300.00"),
        "valor_investido_acumulado": Decimal("1500.00"),
        "rendimento_cdi": Decimal("2.14"),
        "data_taxa_cdi": date(2026, 12, 15),
        "quantidade_gastos": 6,
        "quantidade_lancamentos": len(gastos),
        "projecao_investimentos": [
            (mes_numero, Decimal("1500.00") + Decimal("300.00") * mes_numero, Decimal("1522.14") + Decimal("300.00") * mes_numero + Decimal("2.50") * mes_numero * mes_numero)
            for mes_numero in range(1, 13)
        ],
        "aporte_mensal_projetado": Decimal("300.00"),
        "data_taxa_projecao": date(2026, 12, 15),
    }

    # Substitui a consulta real por dados de demonstração para não exigir banco nem API CDI.
    monkeypatch.setattr(dashboard, "carregar_dados_mes", lambda _mes: dados_exemplo)

    # Usa a mesma função de renderização chamada pela rota web do dashboard.
    html = dashboard.renderizar_dashboard(mes)

    # Salva a página dentro de tests para que possa ser aberta no navegador.
    arquivo_preview = Path(__file__).with_name("dashboard_preview.html")
    arquivo_preview.write_text(html, encoding="utf-8")

    # Confere que a página foi gerada com o título, os gráficos e os dados de exemplo.
    assert arquivo_preview.exists()
    assert "Seu dinheiro, em perspectiva." in html
    assert "Despesas por categoria" in html
    assert "Destino do salário" in html
    assert "Projeção de aportes e CDI" in html
    assert "Evolução dos gastos" not in html
    assert "Compras do mês" in html
    assert "R$ 1.105,40" in html
    assert "Jan\\u002f27" in html
    assert "Dez\\u002f27" in html
    assert '"fill":"tonexty"' in html
    assert 'Ver todos (7)' in html
    assert 'class="additional-row" hidden' in html
    assert "hoverlabel" in html


if __name__ == "__main__":
    # Permite executar este arquivo diretamente sem precisar digitar pytest à parte.
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))
