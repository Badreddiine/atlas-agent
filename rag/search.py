from rag.ingest import embed, indexes
from security.masking import mask

ROLE_SCOPES = {
    "client": ("public",),
    "conseiller": ("public", "conseiller"),
    "conformite": ("public", "conformite"),
}
TOP_K = 4
THRESHOLD = 0.84  # voir python -m rag.calibrate


def search(query, role, *, k=TOP_K, threshold=None):
    """Passages autorisés pour ce rôle. Liste vide : hors contexte, ne pas répondre.

    role vient de ctx, jamais du LLM. Rôle inconnu : rien.
    """
    scopes = ROLE_SCOPES.get(role, ())
    if not scopes or not query.strip():
        return []
    threshold = THRESHOLD if threshold is None else threshold
    vector = embed([mask(query)], "query: ")
    found = []
    for scope in scopes:  # seuls les index autorisés sont interrogés
        index, part = indexes()[scope]
        scores, ids = index.search(vector, min(k, len(part)))
        for score, i in zip(scores[0], ids[0]):
            if score >= threshold:
                c = part[i]
                found.append({"text": mask(c["text"]), "source": c["source"],
                              "section": c["section"], "score": float(score)})
    return sorted(found, key=lambda r: r["score"], reverse=True)[:k]


def document_sections(source, role, score):
    """Toutes les sections d'un document déjà trouvé, si le rôle y a droit."""
    return [{"text": mask(c["text"]), "source": c["source"], "section": c["section"],
             "score": score}
            for scope in ROLE_SCOPES.get(role, ())
            for c in indexes()[scope][1] if c["source"] == source]
