"""Configura o modelo de linguagem servido pelo OpenRouter."""

from langchain_openai import ChatOpenAI
from dotenv import load_dotenv
from app.config import settings

load_dotenv()


OPENROUTER_URL = "https://openrouter.ai/api/v1"
TIMEOUT_SEGUNDOS = 30  # Evita deixar uma chamada ao modelo aguardando indefinidamente.


def criar_modelo() -> ChatOpenAI:  # Cria o cliente de modelo usando as configurações do ambiente.
    """Monta o cliente ChatOpenAI com a chave e o primeiro modelo configurado."""  # A chave não é exibida nem gravada em logs.
    chave = settings.require("openrouter_api_key", "OPENROUTER_API_KEY")  # Exige a chave antes de ativar o agente.
    modelo = settings.require("model_1", "MODEL_1")  # Exige o identificador prioritário configurado no OpenRouter.
    return ChatOpenAI(  # Devolve um modelo compatível com as tools do LangChain.
        model=str(modelo),  # Informa o modelo selecionado nas variáveis de ambiente.
        api_key=str(chave),  # Passa a credencial em memória para o cliente HTTP.
        base_url=OPENROUTER_URL,  # Direciona as chamadas ao OpenRouter.
        temperature=0,  # Favorece respostas consistentes para operações financeiras.
        timeout=TIMEOUT_SEGUNDOS,  # Define o limite de espera por resposta.
        max_retries=1,  # Faz uma tentativa adicional em falhas temporárias de rede.
    )  # Finaliza a configuração do modelo.
