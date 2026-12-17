"""Carregamento centralizado das configurações da aplicação."""  # Explica a responsabilidade deste arquivo.

import os  # Permite ler variáveis definidas no sistema, na Vercel ou no arquivo .env.
from dataclasses import dataclass  # Ajuda a guardar as configurações em um objeto organizado.
from zoneinfo import ZoneInfo  # Fornece regras de fuso horário, incluindo America/Sao_Paulo.

from dotenv import load_dotenv  # Disponibiliza a função que lê o arquivo .env local.

load_dotenv()  # Carrega o .env da pasta de execução sem substituir variáveis já definidas pelo sistema.


def _ler_opcional(nome: str) -> str | None:  # Lê uma configuração que pode ainda não ter sido cadastrada.
    """Retorna o texto configurado ou None quando está ausente/vazio."""  # Assim recursos futuros podem ficar sem segredo enquanto ainda não são usados.
    valor = os.getenv(nome)  # Busca o valor pelo nome da variável de ambiente.
    if valor is None:  # Verifica se a variável nem sequer foi definida.
        return None  # None indica claramente que não há valor disponível.
    valor = valor.strip()  # Remove espaços acidentais antes e depois do valor.
    return valor or None  # Converte texto vazio em None para simplificar as verificações.


def _ler_id_telegram() -> int | None:  # Lê e converte o identificador permitido do Telegram.
    """Retorna o ID do usuário como número inteiro ou None se ainda não foi informado."""  # IDs numéricos são mais fáceis de comparar corretamente.
    valor = _ler_opcional("TELEGRAM_ALLOWED_USER_ID")  # Obtém o valor textual do arquivo .env ou do sistema.
    if valor is None:  # Se ainda não houver ID configurado, mantém o recurso opcional.
        return None  # O bot poderá exigir esse valor quando for ativado.
    try:  # Tenta converter o texto, por exemplo "123456789", para inteiro.
        return int(valor)  # Devolve o ID em formato numérico.
    except ValueError as erro:  # Trata letras ou outros caracteres que não formam um número inteiro.
        raise RuntimeError("TELEGRAM_ALLOWED_USER_ID precisa conter apenas números.") from erro  # Mostra qual variável precisa ser corrigida.


@dataclass(frozen=True)  # Cria um objeto de configurações que não pode ser alterado acidentalmente.
class Settings:  # Agrupa em um só lugar as configurações usadas pelos módulos do projeto.
    database_url: str | None  # URL privada de conexão com o PostgreSQL/Neon.
    telegram_bot_token: str | None  # Token secreto usado para chamar a Telegram Bot API.
    telegram_allowed_user_id: int | None  # ID numérico da única pessoa autorizada a usar o bot.
    telegram_webhook_secret: str | None  # Segredo usado para validar chamadas do webhook do Telegram.
    openrouter_api_key: str | None  # Chave privada usada para chamar os modelos pelo OpenRouter.
    model_1: str | None  # Primeiro modelo de IA a tentar; o nome vem da variável MODEL_1.
    model_2: str | None  # Modelo alternativo usado se o primeiro falhar.
    model_3: str | None  # Terceira opção de modelo para fallback.
    cron_secret: str | None  # Segredo que protege a rota automática do cron.
    dashboard_secret: str | None  # Segredo usado para assinar links temporários do dashboard.
    public_app_url: str | None  # URL pública de produção usada nos links enviados pelo bot.
    timezone: ZoneInfo  # Fuso padrão para datas e tarefas mensais da aplicação.

    @classmethod  # Permite criar um objeto Settings chamando Settings.from_env().
    def from_env(cls) -> "Settings":  # Lê todas as variáveis de ambiente em um só lugar.
        """Monta o objeto de configurações a partir do .env ou do ambiente do servidor."""  # Valores ausentes ficam como None até o recurso precisar deles.
        return cls(  # Cria e devolve o objeto preenchido com as configurações disponíveis.
            database_url=_ler_opcional("DATABASE_URL"),  # Lê a connection string do Neon sem exibi-la.
            telegram_bot_token=_ler_opcional("TELEGRAM_BOT_TOKEN"),  # Lê o token do bot, se já estiver configurado.
            telegram_allowed_user_id=_ler_id_telegram(),  # Lê e valida o ID autorizado como número inteiro.
            telegram_webhook_secret=_ler_opcional("TELEGRAM_WEBHOOK_SECRET"),  # Lê o segredo de validação do webhook.
            openrouter_api_key=_ler_opcional("OPENROUTER_API_KEY"),  # Lê a chave da API de IA quando disponível.
            model_1=_ler_opcional("MODEL_1"),  # Lê o identificador do modelo prioritário.
            model_2=_ler_opcional("MODEL_2"),  # Lê o identificador do segundo modelo alternativo.
            model_3=_ler_opcional("MODEL_3"),  # Lê o identificador do terceiro modelo alternativo.
            cron_secret=_ler_opcional("CRON_SECRET"),  # Lê o segredo que protegerá o endpoint de cron.
            dashboard_secret=_ler_opcional("DASHBOARD_SECRET"),  # Lê a chave usada para validar links do dashboard.
            public_app_url=_ler_opcional("PUBLIC_APP_URL"),  # Lê o domínio de produção para construir links compartilháveis.
            timezone=ZoneInfo("America/Sao_Paulo"),  # Define Brasília como fuso horário padrão do projeto.
        )  # Finaliza a criação do objeto de configurações.

    def require(self, nome: str, variavel: str) -> str | int:  # Exige uma configuração quando um recurso precisar dela.
        """Retorna uma configuração ou informa qual variável precisa ser preenchida."""  # A aplicação pode iniciar por etapas sem todos os serviços configurados.
        if not hasattr(self, nome) or nome == "timezone":  # Aceita apenas campos de configuração simples, não o objeto de fuso horário.
            raise ValueError(f"Configuração desconhecida: {nome}")  # Evita erros silenciosos por digitação incorreta no código.
        valor = getattr(self, nome)  # Busca o campo solicitado, por exemplo settings.database_url.
        if valor is None or valor == "":  # Verifica se a configuração está faltando ou vazia.
            raise RuntimeError(f"Configure a variável {variavel} no arquivo .env ou no ambiente.")  # Diz qual valor precisa ser preenchido, sem revelar segredos.
        return valor  # Devolve o valor já carregado para o módulo que precisa dele.


settings = Settings.from_env()  # Cria o objeto compartilhado que os outros módulos podem importar.

