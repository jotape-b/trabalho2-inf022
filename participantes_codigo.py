import json
from pathlib import Path

from extracao import extrair_documentos


def main() -> None:
    caminho_pdf = Path(
        "arquivos/1.2. Entendimento do objeto- Registro de atos de pessoal no sistema e-Pessoal no TCU. .pdf"
    )
    arquivo_saida = Path("respostas/resposta_modelo.json")

    with caminho_pdf.open("rb") as arquivo:
        resposta = extrair_documentos([(caminho_pdf.name, arquivo)])

    dados_json = json.loads(resposta)
    with arquivo_saida.open("w", encoding="utf-8") as arquivo:
        json.dump(dados_json, arquivo, ensure_ascii=False, indent=2)
    print(f"Arquivo salvo com sucesso em: {arquivo_saida.resolve()}")


if __name__ == "__main__":
    main()
