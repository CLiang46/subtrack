"""Merchant normalization and rule-based categorization."""
import re

CATEGORY_RULES = {
    "Streaming": ["NETFLIX", "SPOTIFY", "DISNEY", "HULU", "HBO", "MAX", "PRIME", "YOUTUBE", "APPLE TV", "PARAMOUNT"],
    "Software": ["ADOBE", "ICLOUD", "DROPBOX", "GITHUB", "NOTION", "MICROSOFT", "OPENAI", "GOOGLE ONE", "1PASSWORD"],
    "Health": ["GYM", "FITNESS", "PELOTON", "PLANET", "HEADSPACE", "CALM"],
    "Groceries": ["WHOLE FOODS", "TRADER JOE", "SAFEWAY", "KROGER", "COSTCO", "ALDI"],
    "Dining": ["CHIPOTLE", "STARBUCKS", "MCDONALD", "DOORDASH", "UBER EATS", "GRUBHUB"],
    "Transport": ["UBER", "LYFT", "SHELL", "CHEVRON", "EXXON", "BP"],
    "Utilities": ["COMCAST", "VERIZON", "AT&T", "PG&E", "WATER", "ELECTRIC", "T-MOBILE"],
}

_NOISE = re.compile(r"^(SQ \*|TST\*|PAYPAL \*|PP\*|AMZN MKTP\s*)|[#*]?\d{3,}.*$|\s+(INC|LLC|CO|COM)\b\.?")


def normalize_merchant(desc: str) -> str:
    """'Netflix.com 8004 CA' -> 'NETFLIX'. Strips processor prefixes, ids, suffixes."""
    s = desc.upper().strip()
    s = _NOISE.sub("", s)
    s = re.sub(r"\.(COM|NET|ORG)\b", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -*#")
    return s or desc.upper().strip()


def categorize(merchant: str, default: str = "Uncategorized") -> str:
    for cat, keys in CATEGORY_RULES.items():
        if any(re.search(rf"\b{re.escape(k)}\b", merchant) for k in keys):
            return cat
    return default
