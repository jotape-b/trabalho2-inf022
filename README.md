# Extração de unidades administrativas

Aplicação web local para enviar PDFs ao Gemini e baixar a extração em um arquivo JSON.

## Executar

1. Instale as dependências:

   ```powershell
   python -m pip install -r requirements.txt
   ```

2. Crie ou atualize `.env` na pasta do projeto:

   ```text
   GEMINI_API_KEY=sua_chave
   ```

3. Inicie o servidor:

   ```powershell
   python app.py
   ```

4. Abra `http://127.0.0.1:5000`.

A tela aceita de 1 a 5 PDFs, com limite total de 50 MB por envio. Os documentos
são enviados ao Gemini para análise e os arquivos temporários enviados à API
são removidos após a extração; o servidor local não os mantém.
Após o processamento, a tela exibe uma prévia e disponibiliza o resultado para
download como `resultado.json`. Use **Cancelar processamento** para interromper
uma extração em andamento. Se uma solicitação ao Gemini já estiver em curso, o
cancelamento é concluído quando essa solicitação retornar; os arquivos enviados
à API são removidos durante a limpeza.
