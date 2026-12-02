import os

from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from src.llm.exceptions import ErroConfiguracao


RAIZ = Path(__file__).resolve().parents[2]

PROVEDORES_VALIDOS = (
    "gemini",
    "groq",
    "deepseek",
    "openrouter"
)


@dataclass(frozen=True)
class ConfiguracaoProvedor:

    nome: str

    modelo: str

    api_key: str = field(repr=False)

    base_url: str | None = None

    habilitado: bool = True

    timeout: float = 45.0

    @property
    def configurado(self) -> bool:

        return bool(
            self.habilitado
            and self.api_key.strip()
            and self.modelo.strip()
        )


@dataclass(frozen=True)
class ConfiguracaoLLM:

    provedores: tuple[ConfiguracaoProvedor, ...]

    max_retries: int = 1

    espera_inicial: float = 1.0

    gemini_fallback_enabled: bool = True

    gemini_fallback_model: str = "gemini-3.5-flash"

    groq_fallback_enabled: bool = True

    groq_fallback_model: str = "openai/gpt-oss-20b"


def _booleano(nome, padrao=False):

    valor = os.getenv(nome)

    if valor is None:
        return padrao

    valor = valor.strip().lower()

    if valor in ("true", "1", "yes", "sim"):
        return True

    if valor in ("false", "0", "no", "nao"):
        return False

    raise ErroConfiguracao(
        f"Configuracao booleana invalida: {nome}"
    )


def carregar_configuracao() -> ConfiguracaoLLM:

    load_dotenv(
        RAIZ / ".env",
        override=False
    )

    ordem = os.getenv(
        "LLM_PROVIDER_ORDER",
        "gemini,groq,openrouter"
    )

    ordem = tuple(dict.fromkeys(
        item.strip().lower()
        for item in ordem.split(",")
        if item.strip()
    ))

    if not ordem:

        raise ErroConfiguracao(
            "Nenhum provedor selecionado."
        )

    if any(
        nome not in PROVEDORES_VALIDOS
        for nome in ordem
    ):

        raise ErroConfiguracao(
            "Provedor desconhecido na configuracao."
        )

    try:

        timeout = float(
            os.getenv("LLM_TIMEOUT_SECONDS", "45")
        )

        max_retries = int(
            os.getenv("LLM_MAX_RETRIES", "1")
        )

        espera_inicial = float(
            os.getenv("LLM_RETRY_DELAY", "1")
        )

    except ValueError:

        raise ErroConfiguracao(
            "Configuracao numerica invalida."
        ) from None

    import math

    if (
        not math.isfinite(timeout)
        or timeout <= 0
        or max_retries < 0
        or max_retries > 3
        or not math.isfinite(espera_inicial)
        or espera_inicial < 0
    ):

        raise ErroConfiguracao(
            "Parametros de fallback invalidos."
        )

    configuracoes = {

        "gemini": ConfiguracaoProvedor(
            nome="gemini",
            modelo=os.getenv(
                "GEMINI_MODEL",
                "gemini-3.6-flash"
            ),
            api_key=os.getenv(
                "GEMINI_API_KEY", ""
            ),
            habilitado=_booleano(
                "LLM_GEMINI_ENABLED", True
            ),
            timeout=timeout
        ),

        "groq": ConfiguracaoProvedor(
            nome="groq",
            modelo=os.getenv(
                "GROQ_MODEL", ""
            ),
            api_key=os.getenv(
                "GROQ_API_KEY", ""
            ),
            base_url=(
                "https://api.groq.com/openai/v1"
            ),
            habilitado=_booleano(
                "LLM_GROQ_ENABLED", True
            ),
            timeout=timeout
        ),
        
        "deepseek": ConfiguracaoProvedor(
            nome="deepseek",
            modelo=os.getenv(
                "DEEPSEEK_MODEL", ""
            ),
            api_key=os.getenv(
                "DEEPSEEK_API_KEY", ""
            ),
            base_url=os.getenv(
                "DEEPSEEK_BASE_URL", ""
            ),
            habilitado=_booleano(
                "LLM_DEEPSEEK_ENABLED", False
            ),
            timeout=timeout
        ),

        "openrouter": ConfiguracaoProvedor(
            nome="openrouter",
            modelo=os.getenv(
                "OPENROUTER_MODEL", ""
            ),
            api_key=os.getenv(
                "OPENROUTER_API_KEY", ""
            ),
            base_url=(
                "https://openrouter.ai/api/v1"
            ),
            habilitado=_booleano(
                "LLM_OPENROUTER_ENABLED", False
            ),
            timeout=timeout
        )
    }

    modelo_gemini_alternativo = os.getenv(
        "GEMINI_FALLBACK_MODEL",
        "gemini-3.5-flash",
    ).strip()
    fallback_gemini_habilitado = _booleano(
        "GEMINI_MODEL_FALLBACK_ENABLED",
        True,
    )
    if fallback_gemini_habilitado and not modelo_gemini_alternativo:
        raise ErroConfiguracao(
            "Modelo alternativo do Gemini nao informado."
        )

    modelo_groq_alternativo = os.getenv(
        "GROQ_FALLBACK_MODEL",
        "openai/gpt-oss-20b",
    ).strip()
    fallback_groq_habilitado = _booleano(
        "GROQ_MODEL_FALLBACK_ENABLED",
        True,
    )
    if fallback_groq_habilitado and not modelo_groq_alternativo:
        raise ErroConfiguracao(
            "Modelo alternativo do Groq nao informado."
        )

    return ConfiguracaoLLM(
        provedores=tuple(
            configuracoes[nome]
            for nome in ordem
        ),
        max_retries=max_retries,
        espera_inicial=espera_inicial,
        gemini_fallback_enabled=fallback_gemini_habilitado,
        gemini_fallback_model=modelo_gemini_alternativo,
        groq_fallback_enabled=fallback_groq_habilitado,
        groq_fallback_model=modelo_groq_alternativo,
    )
