"""Selección semanal determinista para uso futuro, sin ejecutar ningún batch."""
from src.comparacion import weekly_scores


def priorizar(casos):
    if casos.empty:
        return casos.copy()
    if not casos.score.between(0, 1).all():
        raise ValueError("Scores inválidos")
    # weekly_scores valida claves únicas y calcula semana y desempate compartidos.
    keys = casos.assign(fold=0, target=0, importe=0)
    ordered = weekly_scores(keys).sort_values(["semana", "score", "desempate"], ascending=[True, False, True])
    weekly = ordered.groupby("semana", sort=False)
    return ordered.loc[weekly.cumcount() < weekly.score.transform("size") // 10, casos.columns]
