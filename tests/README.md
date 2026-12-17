# Prévia visual do dashboard

Para gerar a prévia com dados fictícios, sem conectar ao banco:

```powershell
& .\.venv\Scripts\python.exe .\tests\test_dashboard_preview.py
```

O teste grava `dashboard_preview.html` nesta pasta. Abra o arquivo no navegador para visualizar os gráficos. O HTML é gerado localmente e está ignorado pelo Git.
