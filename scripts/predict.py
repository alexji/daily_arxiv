"""Where the classifier plugs in (PLAN.md step 1). Until a model exists this does nothing.

Contract with the triage page: each queued paper may carry
    "relevance": 0..1                          sorts the list
    "suggested": [{"board": name, "score": 0..1, "select": bool}]
                                               select=True pre-selects, False is only suggested
"""


def annotate(papers, model_dir):
    """Add predictions to queue entries in place. Returns True if a model was used."""
    if not (model_dir / "model.joblib").exists():
        return False
    raise NotImplementedError("model.joblib found, but predict.annotate is not written yet")
