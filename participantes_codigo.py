import json
import os
import time
from pathlib import Path
from google import genai
from google.genai import types
from google.genai.errors import APIError
import unicodedata
from avaliador import avaliar_extracao
from dotenv import load_dotenv


def sanitizar_ascii(texto: str) -> str:
    sem_acentos = unicodedata.normalize("NFKD", texto).encode(
        "ascii", "ignore").decode("ascii")
    return sem_acentos


# Carrega a chave do arquivo .env ao lado deste script, sem sobrescrever o ambiente.
load_dotenv(Path(__file__).with_name(".env"))
api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError(
        "GEMINI_API_KEY não encontrada. Defina-a no ambiente ou no arquivo .env."
    )

client = genai.Client(api_key=api_key)

# Caminhos dos documentos PDF e do arquivo de saída
arquivos_pdf = [
    "arquivos/1.2. Entendimento do objeto- Registro de atos de pessoal no sistema e-Pessoal no TCU. .pdf"
]
arquivo_saida = Path("respostas/resposta_modelo.json")

# Fila de modelos gratuitos caso o principal esteja sobrecarregado
modelos_disponiveis = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]

arquivos_enviados = []

try:
    # 1. Upload dos PDFs via Files API
    for caminho in arquivos_pdf:
        arquivo_path = Path(caminho)
        if not arquivo_path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")

        print(f"Enviando {arquivo_path.name}...")
        with arquivo_path.open("rb") as arquivo:
            upload = client.files.upload(
                file=arquivo,
                config=types.UploadFileConfig(
                    display_name=sanitizar_ascii(arquivo_path.name),
                    mime_type="application/pdf",
                ),
            )
        arquivos_enviados.append((arquivo_path.name, upload))

    # 2. Monta a lista de conteúdos rotulando cada PDF antes do arquivo enviado
    conteudos = []
    for nome_arquivo, arquivo_api in arquivos_enviados:
        conteudos.append(f"Documento anexado: {nome_arquivo}")
        conteudos.append(arquivo_api)

    prompt = (
        """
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
    )
    conteudos.append(prompt)

    configuracao = types.GenerateContentConfig(
        system_instruction=(
            "Você é um assistente especializado em análise normativa e organizacional. "
            "Responda estritamente com base nos PDFs fornecidos e retorne apenas "
            "um objeto JSON válido, sem textos explicativos adicionais."
        ),
        response_mime_type="application/json",
    )

    # 3. Chamada ao modelo com retentativas e fallback automático
    response = None
    for modelo in modelos_disponiveis:
        for tentativa in range(1, 4):
            try:
                print(
                    f"Gerando resposta com {modelo} (tentativa {tentativa}/3)...")
                response = client.models.generate_content(
                    model=modelo,
                    contents=conteudos,
                    config=configuracao,
                )
                break
            except APIError as e:
                if e.code in (503, 429):
                    print(
                        f"Modelo {modelo} indisponível (erro {e.code}). Aguardando 10s...")
                    time.sleep(10)
                else:
                    raise
        if response is not None:
            break

    if response is None:
        raise RuntimeError(
            "Todos os modelos estão temporariamente sobrecarregados. Tente novamente em alguns minutos."
        )

    # 4. Valida e salva a resposta no arquivo .json preservando acentuação
    dados_json = json.loads(response.text)

    with arquivo_saida.open("w", encoding="utf-8") as f:
        json.dump(dados_json, f, ensure_ascii=False, indent=2)

    print(f"Arquivo salvo com sucesso em: {arquivo_saida.resolve()}")

finally:
    # 5. Remove os arquivos temporários dos servidores
    for _, arquivo_api in arquivos_enviados:
        client.files.delete(name=arquivo_api.name)

# 1. Converte a resposta JSON do modelo em dicionário Python (este é o seu 'predito')
dados_json = json.loads(response.text)

# Salva a saída do modelo em disco
with arquivo_saida.open("w", encoding="utf-8") as f:
    json.dump(dados_json, f, ensure_ascii=False, indent=2)

# 2. Carrega o gabarito correspondente aos PDFs analisados
caminho_gabarito = Path("gabaritos/gabarito.json")
with caminho_gabarito.open("r", encoding="utf-8") as f:
    gabarito = json.load(f)

# 3. Insere 'dados_json' como 'predito' na função de avaliação
resultado_avaliacao = avaliar_extracao(
    predito=dados_json,
    gabarito=gabarito,
    limiar_similaridade=0.85,
)

print("\n=== AVALIAÇÃO DA EXTRAÇÃO ===")
print(json.dumps(resultado_avaliacao, ensure_ascii=False, indent=2))
