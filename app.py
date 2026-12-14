from pathlib import Path

from flask import Flask, render_template, request
from google.genai.errors import APIError
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from extracao import MAX_DOCUMENTS, extrair_documentos

MAX_REQUEST_SIZE = 50 * 1024 * 1024

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_SIZE


def _obter_documentos():
    arquivos = [arquivo for arquivo in request.files.getlist("documents") if arquivo.filename]
    if not arquivos:
        raise ValueError("Selecione ao menos um arquivo PDF.")
    if len(arquivos) > MAX_DOCUMENTS:
        raise ValueError(f"Envie no máximo {MAX_DOCUMENTS} arquivos PDF.")

    documentos = []
    for arquivo in arquivos:
        nome = secure_filename(Path(arquivo.filename).name)
        if not nome.lower().endswith(".pdf"):
            raise ValueError(f"'{arquivo.filename}' não é um arquivo .pdf.")

        cabecalho = arquivo.stream.read(1024)
        arquivo.stream.seek(0)
        if b"%PDF-" not in cabecalho:
            raise ValueError(f"'{nome}' não parece ser um PDF válido.")
        documentos.append((nome, arquivo.stream))

    return documentos


@app.errorhandler(RequestEntityTooLarge)
def request_muito_grande(erro):
    return (
        render_template(
            "index.html",
            error=f"{erro.description} Limite total: 50 MB.",
            max_documents=MAX_DOCUMENTS,
        ),
        413,
    )


@app.route("/", methods=["GET", "POST"])
def index():
    resultado = None
    error = None
    status = 200

    if request.method == "POST":
        try:
            resultado = extrair_documentos(_obter_documentos())
        except ValueError as exc:
            error = str(exc)
            status = 400
        except RuntimeError as exc:
            error = str(exc)
            status = 503
        except APIError as exc:
            error = f"Falha ao consultar o Gemini: {exc}"
            status = 502

    return (
        render_template(
            "index.html",
            resultado=resultado,
            error=error,
            max_documents=MAX_DOCUMENTS,
        ),
        status,
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
