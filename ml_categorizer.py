"""ML merchant categorizer: character n-gram TF-IDF + logistic regression.

Trained on labelled seed merchants (derived from the rule keywords plus extra real-world names), so it
generalises to merchants the rules have never seen (typos, new brands). Falls back to rules when unsure.
"""
from functools import lru_cache

from categorizer import CATEGORY_RULES, categorize

EXTRA = {
    "Streaming": ["CRUNCHYROLL", "TWITCH", "AUDIBLE", "TIDAL", "PEACOCK", "NETFLX", "SPOTFY", "SHOWTIME"],
    "Software": ["ZOOM", "SLACK", "FIGMA", "CANVA", "DIGITALOCEAN", "AWS", "LASTPASS", "ANTHROPIC", "JETBRAINS"],
    "Health": ["ORANGETHEORY", "EQUINOX", "24 HOUR FITNESS", "STRAVA", "NOOM", "ANYTIME FITNESS"],
    "Groceries": ["PUBLIX", "WEGMANS", "SPROUTS", "TARGET GROCERY", "WALMART GROCERY", "H-E-B", "ALBERTSONS"],
    "Dining": ["PANERA", "SUBWAY", "DOMINOS", "PIZZA HUT", "TACO BELL", "DUNKIN", "CHICK-FIL-A", "SWEETGREEN"],
    "Transport": ["MTA", "BART", "CITIBIKE", "LIME", "PARKING", "AMTRAK", "DELTA AIR", "SPEEDWAY"],
    "Utilities": ["XFINITY", "SPECTRUM", "CON EDISON", "DUKE ENERGY", "NATIONAL GRID", "SPRINT"],
}
CONFIDENCE = 0.45


@lru_cache(maxsize=1)
def _model():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    X, y = [], []
    for cat, names in CATEGORY_RULES.items():
        for n in names + EXTRA.get(cat, []):
            X.append(n)
            y.append(cat)
    for cat, names in EXTRA.items():
        if cat not in CATEGORY_RULES:
            for n in names:
                X.append(n)
                y.append(cat)
    return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)),
                         LogisticRegression(max_iter=2000, C=20)).fit(X, y)


def predict(merchant: str) -> tuple[str, float]:
    m = _model()
    probs = m.predict_proba([merchant.upper()])[0]
    i = probs.argmax()
    return str(m.classes_[i]), float(probs[i])


def smart_categorize(merchant: str) -> str:
    """Rules first (exact, explainable); ML for anything the rules miss; 'Uncategorized' if unsure."""
    cat = categorize(merchant)
    if cat != "Uncategorized":
        return cat
    cat, p = predict(merchant)
    return cat if p >= CONFIDENCE else "Uncategorized"
