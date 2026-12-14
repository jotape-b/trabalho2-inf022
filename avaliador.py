import re
import unicodedata
import json
from pathlib import Path
from difflib import SequenceMatcher


def normalizar_texto(texto: str) -> str:
  texto = unicodedata.normalize("NFKD", texto)
  texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
  texto = texto.lower().replace("-", " ")
  texto = re.sub(r"[^\w\s]", " ", texto)
  return re.sub(r"\s+", " ", texto).strip()


def avaliar_extracao(
    predito: dict[str, str],
    gabarito: dict[str, str],
    limiar_similaridade: float = 0.85,
) -> dict[str, float | int | list[str]]:
  """Avalia objetivamente um dicionário {"SIGLA": "Nome"} contra um gabarito."""
  if not isinstance(predito, dict):
    raise ValueError("A saída do modelo deve ser um objeto JSON (dict).")

  # Mapeia nome normalizado -> sigla para comparar independentemente de pequenas variações de sigla
  pred_por_nome = {normalizar_texto(nome): sigla for sigla, nome in predito.items()}
  gab_por_nome = {normalizar_texto(nome): sigla for sigla, nome in gabarito.items()}

  tp = 0
  falsos_positivos: list[str] = []
  similaridades: list[float] = []
  siglas_exatas = 0

  for nome_pred, sigla_pred in pred_por_nome.items():
    melhor_score = 0.0
    melhor_gab_nome = None

    for nome_gab in gab_por_nome:
      score = SequenceMatcher(None, nome_pred, nome_gab).ratio()
      if score > melhor_score:
        melhor_score = score
        melhor_gab_nome = nome_gab

    if melhor_score >= limiar_similaridade and melhor_gab_nome is not None:
      tp += 1
      similaridades.append(melhor_score)
      if sigla_pred.strip().upper() == gab_por_nome[melhor_gab_nome].strip().upper():
        siglas_exatas += 1
    else:
      falsos_positivos.append(f"{sigla_pred}: {predito[sigla_pred]}")

  total_pred = len(pred_por_nome)
  total_gab = len(gab_por_nome)
  fn = max(total_gab - tp, 0)

  precisao = (tp / total_pred) if total_pred > 0 else 0.0
  recall = (tp / total_gab) if total_gab > 0 else 0.0
  f1 = (2 * precisao * recall / (precisao + recall)) if (precisao + recall) > 0 else 0.0
  acuracia_sigla = (siglas_exatas / tp) if tp > 0 else 0.0
  similaridade_media_nome = (sum(similaridades) / len(similaridades)) if similaridades else 0.0

  return {
      "total_predito": total_pred,
      "total_gabarito": total_gab,
      "verdadeiros_positivos": tp,
      "falsos_positivos_qtd": len(falsos_positivos),
      "falsos_negativos_qtd": fn,
      "precisao": round(precisao, 4),
      "recall": round(recall, 4),
      "f1_score": round(f1, 4),
      "similaridade_media_nome": round(similaridade_media_nome, 4),
      "acuracia_sigla_nos_tp": round(acuracia_sigla, 4),
      "falsos_positivos": falsos_positivos,
  }