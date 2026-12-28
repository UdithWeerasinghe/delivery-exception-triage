"""Turn a prediction into a business decision. Plain rules, no AI."""

import re

TEAMS = {
    "billing_dispute": "Customer Accounts",
    "damaged_goods": "Claims",
    "food_safety": "Food Safety and Quality",
    "late_delivery": "Transport Control",
    "missing_or_wrong_items": "Warehouse Operations",
}
REVIEW_TEAM = "Manual Review Desk"

# Words that point to a food safety risk. If they appear and the model chose another
# category, a person must look at the case. This covers the main failure scenario.
_SAFETY_WORDS = re.compile(
    r"\b(?:warm|thaw\w*|defrost\w*|melt\w*|spoil\w*|rotten|mou?ld\w*|expired|use[- ]by|"
    r"temperature|degrees|\d+ ?c\b|smells?|slimy|insects?|pests?|refrigerat\w*|contaminat\w*)\b",
    re.IGNORECASE,
)


def mentions_safety_risk(text):
    return bool(_SAFETY_WORDS.search(text))


def route(text, prediction, minimum_score):
    """Return the owning team and the reasons, if any, why a person must review the case."""
    if prediction is None:
        reasons = ["classifier_unavailable"]
        if mentions_safety_risk(text):
            reasons.append("possible_food_safety_risk")
        return {"team": REVIEW_TEAM, "suggestedTeam": None, "reviewReasons": reasons}

    category, reasons = prediction["category"], []
    if prediction["score"] < minimum_score:
        reasons.append("low_confidence")
    if category != "food_safety" and mentions_safety_risk(text):
        reasons.append("possible_food_safety_risk")
    return {
        "team": REVIEW_TEAM if reasons else TEAMS[category],
        "suggestedTeam": TEAMS[category],
        "reviewReasons": reasons,
    }
