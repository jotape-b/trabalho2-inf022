import io
from threading import Event
import unittest
from html import unescape
from unittest.mock import patch

import app
from extracao import MAX_DOCUMENTS, ProcessamentoCancelado


class AppTests(unittest.TestCase):
    def setUp(self):
        app.app.config["TESTING"] = True
        self.client = app.app.test_client()

    def test_home_page_loads(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'type="file"', response.data)
        self.assertIn("Escolher arquivos".encode(), response.data)
        self.assertIn("Nenhum arquivo escolhido".encode(), response.data)
        self.assertIn(b'id="progress"', response.data)
        self.assertIn(b'aria-busy="false"', response.data)
        self.assertIn(b'id="progress-details"', response.data)
        self.assertIn(b'id="download-result"', response.data)
        self.assertIn(b'id="cancel-button"', response.data)

    @patch("app.extrair_documentos", return_value='{"DG": "Diretoria-Geral"}')
    def test_valid_pdf_returns_extraction_text(self, extrair):
        response = self.client.post(
            "/",
            data={"documents": (io.BytesIO(b"%PDF-1.7\nconteudo"), "org.pdf")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('"DG": "Diretoria-Geral"', unescape(response.get_data(as_text=True)))
        self.assertIn("Processamento concluído. Resultado recebido.", response.get_data(as_text=True))
        extrair.assert_called_once()

    @patch("app.extrair_documentos")
    def test_streams_progress_and_uses_independent_upload_stream(self, extrair):
        observed_uploads = []
        observed_cancel_events = []

        def extrair_com_progresso(documentos, on_progress, cancel_event):
            observed_uploads.append(documentos[0][1].read())
            observed_cancel_events.append(cancel_event)
            on_progress("gemini-4-hydrogen", 2, 3, 7)
            return '{"DG": "Diretoria-Geral"}'

        extrair.side_effect = extrair_com_progresso
        response = self.client.post(
            "/processar",
            data={"documents": (io.BytesIO(b"%PDF-1.7\nconteudo"), "org.pdf")},
            content_type="multipart/form-data",
            buffered=True,
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn('"model": "gemini-4-hydrogen"', body)
        self.assertIn('"attempt": 2', body)
        self.assertIn('"attempts_remaining": 7', body)
        self.assertIn('"type": "complete"', body)
        self.assertIn('"result": "{\\"DG\\": \\"Diretoria-Geral\\"}"', body)
        self.assertEqual(observed_uploads, [b"%PDF-1.7\nconteudo"])
        self.assertTrue(observed_cancel_events[0].is_set())

    @patch("app.extrair_documentos")
    def test_closing_progress_stream_signals_processing_cancellation(self, extrair):
        started = Event()
        cancelled = Event()
        document_names = []

        def wait_for_cancellation(documentos, on_progress, cancel_event):
            document_names.append(documentos[0][0])
            on_progress("gemini-4-hydrogen", 1, 3, 8)
            started.set()
            if cancel_event.wait(2):
                cancelled.set()
                raise ProcessamentoCancelado("Processamento cancelado.")

        extrair.side_effect = wait_for_cancellation
        response = self.client.post(
            "/processar",
            data={"documents": (io.BytesIO(b"%PDF-1.7\nconteudo"), "org.pdf")},
            content_type="multipart/form-data",
            buffered=False,
        )

        try:
            self.assertTrue(started.wait(1))
            next(response.response)
            response.close()
            self.assertTrue(cancelled.wait(1))
            self.assertEqual(document_names, ["org.pdf"])
        finally:
            response.close()

    @patch("app.extrair_documentos")
    def test_rejects_non_pdf(self, extrair):
        response = self.client.post(
            "/",
            data={"documents": (io.BytesIO(b"texto"), "org.txt")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b"n\xc3\xa3o \xc3\xa9 um arquivo .pdf", response.data)
        extrair.assert_not_called()

    @patch("app.extrair_documentos")
    def test_rejects_more_than_maximum_number_of_documents(self, extrair):
        data = {
            "documents": [
                (io.BytesIO(b"%PDF-1.7\n"), f"documento-{indice}.pdf")
                for indice in range(MAX_DOCUMENTS + 1)
            ]
        }
        response = self.client.post(
            "/",
            data=data,
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(f"no máximo {MAX_DOCUMENTS}".encode(), response.data)
        extrair.assert_not_called()


if __name__ == "__main__":
    unittest.main()
