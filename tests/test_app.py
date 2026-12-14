import io
import unittest
from html import unescape
from unittest.mock import patch

import app
from extracao import MAX_DOCUMENTS


class AppTests(unittest.TestCase):
    def setUp(self):
        app.app.config["TESTING"] = True
        self.client = app.app.test_client()

    def test_home_page_loads(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'type="file"', response.data)
        self.assertIn(b'id="progress"', response.data)
        self.assertIn(b'aria-busy="true"', response.data)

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
