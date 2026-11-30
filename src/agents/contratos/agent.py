import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

from .prompts import SYSTEM_PROMPT

from .tools import (
    consultar_contratos,
    resumir_contratos,
    consultar_contrato_por_chave,
)

from .auditoria import (
    analisar_aditivos,
    analisar_vigencias,
    auditar_contratos,
)

from src.llm.exceptions import RespostaInvalida


RAIZ = Path(__file__).resolve().parents[3]

load_dotenv(RAIZ / ".env")


FERRAMENTAS = [
    consultar_contratos,
    resumir_contratos,
    consultar_contrato_por_chave,
    analisar_aditivos,
    analisar_vigencias,
    auditar_contratos,
]


class AgenteContratos:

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
