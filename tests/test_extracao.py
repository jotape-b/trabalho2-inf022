import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from extracao import PROMPT, extrair_documentos


class ExtracaoTests(unittest.TestCase):
    def test_uploads_documents_generates_result_and_deletes_uploads(self):
        files = SimpleNamespace(
            upload=Mock(
                side_effect=[
                    SimpleNamespace(name="upload-1"),
                    SimpleNamespace(name="upload-2"),
                ]
            ),
            delete=Mock(),
        )
        models = SimpleNamespace(
            generate_content=Mock(
                return_value=SimpleNamespace(text='{"DG": "Diretoria-Geral"}')
            )
        )
        client = SimpleNamespace(files=files, models=models)
        documents = [
            ("primeiro.pdf", io.BytesIO(b"%PDF-1.7")),
            ("segundo.pdf", io.BytesIO(b"%PDF-1.7")),
        ]
        progress = Mock()

        with patch("extracao._criar_cliente", return_value=client):
            resultado = extrair_documentos(documents, on_progress=progress)

        self.assertEqual(json.loads(resultado), {"DG": "Diretoria-Geral"})
        self.assertEqual(files.upload.call_count, 2)
        conteudos = models.generate_content.call_args.kwargs["contents"]
        self.assertIn(PROMPT, conteudos)
        self.assertEqual(files.delete.call_count, 2)
        progress.assert_called_once_with("gemini-4-hydrogen", 1, 3, 8)

    def test_requires_at_least_one_document(self):
        with patch("extracao._criar_cliente") as criar_cliente:
            with self.assertRaisesRegex(ValueError, "ao menos um"):
                extrair_documentos([])

        criar_cliente.assert_not_called()


if __name__ == "__main__":
    unittest.main()
