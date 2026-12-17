"""Cria o agente conversacional e oferece uma função simples para o bot chamar."""

from functools import lru_cache
from typing import Any

from langchain.agents import create_agent

from app.agent.llm import criar_modelo
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.tools import TOOLS


@lru_cache(maxsize=1)  # Reutiliza o agente e a conexão de modelo entre mensagens do mesmo processo.
def _obter_agente() -> Any:  # Monta o agente uma vez, apenas quando a primeira mensagem chegar.
    """Cria um agente LangChain com o modelo, as instruções e as ferramentas do projeto."""  # O cache evita reconstruir o grafo em cada pergunta.
    return create_agent(  # Conecta o ciclo modelo -> tool -> resposta.
        model=criar_modelo(),  # Usa o modelo configurado no OpenRouter.
        tools=TOOLS,  # Expõe apenas as ferramentas financeiras declaradas pelo projeto.
        system_prompt=SYSTEM_PROMPT,  # Instrui o agente a usar cálculos determinísticos e relatar premissas.
    )  # Finaliza a criação do agente.


def responder(mensagem: str) -> str:  # Expõe uma função direta para handlers e outros módulos chamarem.
    """Processa uma mensagem em português e devolve o texto final do agente."""  # O agente executa ferramentas necessárias antes de responder.
    resultado = _obter_agente().invoke(  # Executa um ciclo completo de raciocínio e chamadas de ferramenta.
        {"messages": [{"role": "user", "content": mensagem}]}  # Inicia a conversa com a mensagem recebida.
    )  # Aguarda a resposta final do grafo.
    mensagens = resultado.get("messages", [])  # Obtém as mensagens do ciclo, incluindo chamadas e resultados de tools.
    for mensagem in reversed(mensagens):  # Procura primeiro o resultado real da ferramenta de registro.
        if getattr(mensagem, "name", None) == "registrar_gasto_tool":  # Confirma que houve um lançamento nesta solicitação.
            conteudo_tool = getattr(mensagem, "content", None)  # Lê a confirmação formatada pela própria ferramenta.
            if isinstance(conteudo_tool, str) and conteudo_tool.strip():  # Aceita o retorno textual esperado.
                return conteudo_tool.strip()  # Evita que o modelo altere nome, valor, categoria ou projeções.
    for mensagem_final in reversed(mensagens):  # Procura de trás para frente a última resposta textual do modelo.
        conteudo = getattr(mensagem_final, "content", None)  # Lê o conteúdo sem depender de um tipo específico de mensagem.
        if isinstance(conteudo, str) and conteudo.strip():  # Retorna diretamente conteúdo textual comum.
            return conteudo.strip()  # Remove espaços excedentes da resposta.
        if isinstance(conteudo, list):  # Alguns provedores entregam o conteúdo como blocos multimodais.
            textos = [bloco["text"] for bloco in conteudo if isinstance(bloco, dict) and isinstance(bloco.get("text"), str)]  # Seleciona os blocos que contêm texto.
            if textos:  # Confere se pelo menos um bloco tinha texto.
                return "\n".join(textos).strip()  # Junta os trechos para formar a resposta ao Telegram.
    return "Não consegui montar uma resposta agora. Tente novamente."  # Evita devolver None quando o provedor não retorna texto.
