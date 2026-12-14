import io
import json
from queue import Queue
from threading import Event, Thread
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request
from google.genai.errors import APIError
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from extracao import MAX_DOCUMENTS, ProcessamentoCancelado, extrair_documentos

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


@app.post("/processar")
def processar():
    try:
        documentos = _obter_documentos()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    # Keep worker inputs independent from Flask's request-scoped upload streams.
    documentos = [(nome, io.BytesIO(arquivo.read())) for nome, arquivo in documentos]
    eventos = Queue()
    cancel_event = Event()

    def reportar_progresso(modelo, tentativa, total_tentativas_modelo, restantes):
        eventos.put(
            {
                "type": "progress",
                "model": modelo,
                "attempt": tentativa,
                "attempts_per_model": total_tentativas_modelo,
                "attempts_remaining": restantes,
            }
        )

    def executar_extracao():
        try:
            resultado = extrair_documentos(
                documentos,
                on_progress=reportar_progresso,
                cancel_event=cancel_event,
            )
            eventos.put({"type": "complete", "result": resultado})
        except ProcessamentoCancelado:
            eventos.put({"type": "cancelled"})
        except ValueError as exc:
            eventos.put({"type": "error", "message": str(exc)})
        except RuntimeError as exc:
            eventos.put({"type": "error", "message": str(exc)})
        except APIError as exc:
            eventos.put({"type": "error", "message": f"Falha ao consultar o Gemini: {exc}"})
        finally:
            for _, arquivo in documentos:
                arquivo.close()
            eventos.put(None)

    Thread(target=executar_extracao, daemon=True).start()

    def transmitir_eventos():
        try:
            while True:
                evento = eventos.get()
                if evento is None:
                    break
                yield json.dumps(evento, ensure_ascii=False) + "\n"
        finally:
            cancel_event.set()

    response = Response(
        transmitir_eventos(),
        mimetype="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
    response.call_on_close(cancel_event.set)
    return response


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
