import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types


from .prompts import SYSTEM_PROMPT


from .tools import (
    resumo_divida_ativa,
    divida_por_mes,
    distribuicao_faixas,
    analisar_concentracao,
    consultar_inscricoes,
    auditar_divida_ativa,
    verificar_protecao_iptu_social,
)

from src.llm.exceptions import RespostaInvalida


RAIZ = Path(__file__).resolve().parents[3]

load_dotenv(RAIZ / ".env")

from functools import wraps
import json


def monitorar_ferramenta(funcao):

    @wraps(funcao)
    def executar(*args, **kwargs):

        print(f"\n[TOOL CALL] {funcao.__name__}")
        print(f"[ARGUMENTOS] {args}, {kwargs}")

        resultado = funcao(*args, **kwargs)

        print(
            "[RESULTADO]",
            json.dumps(
                resultado,
                ensure_ascii=False,
                default=str,
            ),
        )

        return resultado

    return executar

FERRAMENTAS = [
    monitorar_ferramenta(resumo_divida_ativa),
    monitorar_ferramenta(divida_por_mes),
    monitorar_ferramenta(distribuicao_faixas),
    monitorar_ferramenta(analisar_concentracao),
    monitorar_ferramenta(consultar_inscricoes),
    monitorar_ferramenta(auditar_divida_ativa),
    monitorar_ferramenta(verificar_protecao_iptu_social),
]

class AgenteDividaAtiva:

    def __init__(self):
        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY não configurada."
            )

        self.modelo = os.getenv(
            "GEMINI_MODEL",
            "gemini-3.6-flash",
        )

        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=int(
                    float(
                        os.getenv("GEMINI_TIMEOUT_SECONDS", "45")
                    ) * 1000
                ),
                retry_options=types.HttpRetryOptions(
                    attempts=1
                )
            )
        )

        self.config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=FERRAMENTAS,
            automatic_function_calling=(
                types.AutomaticFunctionCallingConfig(
                    maximum_remote_calls=6
                )
            ),
            temperature=0.1,
        )

        self.chat = self.client.chats.create(
            model=self.modelo,
            config=self.config,
        )


    def responder(self, pergunta: str) -> str:
    
        if not isinstance(pergunta, str):
            raise TypeError(
                "A pergunta deve ser uma string."
            )
    
        pergunta = pergunta.strip()
    
        if not pergunta:
            raise ValueError(
                "A pergunta não pode estar vazia."
            )
    
        resposta = self.chat.send_message(pergunta)
    
        texto = resposta.text
    
        if not isinstance(texto, str) or not texto.strip():
            raise RespostaInvalida(
                "O modelo não produziu resposta textual válida."
            )
    
        return texto

