import json
import os
import time
import unicodedata
from pathlib import Path
from threading import Event
from typing import BinaryIO, Callable, Optional, Sequence

from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError

MAX_DOCUMENTS = 5
MAX_TENTATIVAS_POR_MODELO = 3

MODELOS_DISPONIVEIS = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]

PROMPT = """
Analise todos os documentos em PDF anexados e utilize o conteúdo deles como fonte exclusiva de verdade. Caso haja mais de um documento, considere os papéis, relações e complementariedades entre eles conforme o próprio texto anexado.

Extraia as unidades administrativas que possuem atuação direta no ciclo de vida da estrutura organizacional descrita nos documentos. Inclua cargos individuais e coordenadorias quando forem relevantes e de alta hierarquia dentro da estrutura apresentada.

Regras de formatação e organização:
1. Retorne APENAS um objeto JSON válido (sem texto introdutório, explicações ou blocos de markdown fora do JSON), no formato {"SIGLA": "Nome da Unidade ou Cargo"}.
2. Ordene os itens por ordem decrescente de hierarquia (do nível mais alto para o mais baixo) de acordo com a estrutura organizacional descrita nos PDFs.
3. Utilize a sigla predefinida quando existir nos documentos. Caso não exista, crie uma sigla em letras maiúsculas usando as iniciais do nome oficial, ignorando conectivos (como preposições, artigos e conjunções), evitando siglas duplicadas.
4. Não inclua vírgula após o último par chave-valor do objeto JSON.

Exemplo ilustrativo de formato de saída:
{
  "DG": "Diretoria-Geral",
  "SA": "Secretaria de Administração",
  "SOF": "Secretaria de Orçamento e Finanças",
  "CLC": "Coordenadoria de Licitações e Contratos"
}
"""

SYSTEM_INSTRUCTION = (
    "Você é um assistente especializado em análise normativa e organizacional. "
    "Responda estritamente com base nos PDFs fornecidos e retorne apenas "
    "um objeto JSON válido, sem textos explicativos adicionais."
)


class ProcessamentoCancelado(Exception):
    pass


def sanitizar_ascii(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def _criar_cliente() -> genai.Client:
    load_dotenv(Path(__file__).with_name(".env"))
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY não encontrada. Defina-a no ambiente ou no arquivo .env."
        )
    return genai.Client(api_key=api_key)


def extrair_documentos(
    documentos: Sequence[tuple[str, BinaryIO]],
    on_progress: Optional[Callable[[str, int, int, int], None]] = None,
    cancel_event: Optional[Event] = None,
) -> str:
    if not documentos:
        raise ValueError("Selecione ao menos um arquivo PDF.")
    if len(documentos) > MAX_DOCUMENTS:
        raise ValueError(f"Envie no máximo {MAX_DOCUMENTS} arquivos PDF.")

    def verificar_cancelamento():
        if cancel_event is not None and cancel_event.is_set():
            raise ProcessamentoCancelado("Processamento cancelado.")

    verificar_cancelamento()
    client = _criar_cliente()
    arquivos_enviados = []

    try:
        conteudos = []
        for nome_arquivo, arquivo in documentos:
            verificar_cancelamento()
            upload = client.files.upload(
                file=arquivo,
                config=types.UploadFileConfig(
                    display_name=sanitizar_ascii(nome_arquivo),
                    mime_type="application/pdf",
                ),
            )
            arquivos_enviados.append(upload)
            verificar_cancelamento()
            conteudos.extend((f"Documento anexado: {nome_arquivo}", upload))

        conteudos.append(PROMPT)
        configuracao = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
        )

        response = None
        numero_tentativa = 0
        total_tentativas = len(MODELOS_DISPONIVEIS) * MAX_TENTATIVAS_POR_MODELO
        for modelo in MODELOS_DISPONIVEIS:
            for tentativa in range(1, MAX_TENTATIVAS_POR_MODELO + 1):
                verificar_cancelamento()
                numero_tentativa += 1
                if on_progress is not None:
                    on_progress(
                        modelo,
                        tentativa,
                        MAX_TENTATIVAS_POR_MODELO,
                        total_tentativas - numero_tentativa,
                    )
                try:
                    response = client.models.generate_content(
                        model=modelo,
                        contents=conteudos,
                        config=configuracao,
                    )
                    verificar_cancelamento()
                    break
                except APIError as exc:
                    verificar_cancelamento()
                    if exc.code not in (429, 503):
                        raise
                    if tentativa < MAX_TENTATIVAS_POR_MODELO:
                        if cancel_event is not None:
                            if cancel_event.wait(10):
                                verificar_cancelamento()
                        else:
                            time.sleep(10)
            if response is not None:
                break

        if response is None or not response.text:
            raise RuntimeError(
                "Os modelos estão temporariamente indisponíveis. Tente novamente."
            )

        try:
            resultado = json.loads(response.text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("A API retornou uma resposta que não é JSON válido.") from exc

        if not isinstance(resultado, dict):
            raise RuntimeError("A API não retornou um objeto JSON.")

        return json.dumps(resultado, ensure_ascii=False, indent=2)
    finally:
        for arquivo_api in arquivos_enviados:
            client.files.delete(name=arquivo_api.name)
