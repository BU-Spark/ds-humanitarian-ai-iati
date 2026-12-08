"""
Central configuration for the IATI Hunger Hotspots knowledge graph prototype.

Scope (per Brent's email, July 2026):
  - Orgs: Oxfam GB vs Oxfam America, with WFP as comparison
  - Theme: hunger-related activities
  - Geography: FAO-WFP Hunger Hotspots (June-November 2026 outlook, CE0155EN)
"""

# ---------------------------------------------------------------------------
# Publishers (IATI Registry CKAN publisher slugs)
# Verify with: python 01_download.py --find-publisher oxfam
# ---------------------------------------------------------------------------
PUBLISHERS = {
    "oxfamgb": {
        "label": "Oxfam GB",
        "short": "Oxfam GB",
        "org_ref": "GB-CHC-202918",
    },
    "oxfamus": {
        "label": "Oxfam America",
        "short": "Oxfam America",
        "org_ref": "US-EIN-237069110",
    },
    "wfp": {
        "label": "World Food Programme",
        "short": "WFP",
        "org_ref": "XM-DAC-41140",
    },
}

# ---------------------------------------------------------------------------
# Hunger Hotspots geographies (June-Nov 2026 outlook), ISO 3166-1 alpha-2
# tier: 1 = highest concern, 2 = very high concern, 3 = hotspot
# ---------------------------------------------------------------------------
HOTSPOTS = {
    "SD": {"name": "Sudan",                            "tier": 1},
    "SS": {"name": "South Sudan",                      "tier": 1},
    "YE": {"name": "Yemen",                            "tier": 1},
    "PS": {"name": "Palestine",                        "tier": 1},
    "NG": {"name": "Nigeria",                          "tier": 1},
    "SO": {"name": "Somalia",                          "tier": 1},
    "AF": {"name": "Afghanistan",                      "tier": 2},
    "CD": {"name": "Democratic Republic of the Congo", "tier": 2},
    "HT": {"name": "Haiti",                            "tier": 2},
    "LB": {"name": "Lebanon",                          "tier": 3},
    "MG": {"name": "Madagascar",                       "tier": 3},
    "MM": {"name": "Myanmar",                          "tier": 3},
    "ML": {"name": "Mali",                             "tier": 3},
}

# Dataset short_names to always download regardless of the country
# heuristic (e.g. regional files with ambiguous 2-letter suffixes)
EXTRA_DATASETS = {"wfp-wa"}

# ---------------------------------------------------------------------------
# Hunger relevance filters
# ---------------------------------------------------------------------------

# OECD DAC 5-digit purpose codes (IATI sector vocabulary "1", or "2" prefixes)
HUNGER_DAC_CODES = {
    "12240",  # Basic nutrition
    "31110", "31120", "31130", "31140", "31150", "31161", "31162", "31163",
    "31164", "31165", "31166", "31181", "31182", "31191", "31192", "31193",
    "31194", "31195",  # Agriculture
    "31310", "31320", "31381", "31382", "31391",  # Fishing
    "43071",  # Food security policy & admin management
    "43072",  # Household food security programmes
    "43073",  # Food safety and quality
    "52010",  # Food assistance
    "72040",  # Emergency food assistance
    "72010",  # Material relief assistance and services (broad; toggle below)
}

# 3-digit DAC categories treated as hunger-relevant when publishers report
# at category level (vocabulary "2")
HUNGER_DAC_CATEGORIES = {"311", "313", "520"}

# Humanitarian Global Clusters (IATI sector vocabulary "10")
HUNGER_CLUSTER_CODES = {
    "6",   # Food Security
    "9",   # Nutrition
    "26512", "26513",  # OCHA FTS variants sometimes seen for FSC/Nutrition
}

# Whether 72010 (general material relief) counts as hunger-related.
# It is broad; keep False for a tighter prototype slice, True for recall.
INCLUDE_GENERAL_EMERGENCY = False

# Keyword fallback applied to title + description when an activity has no
# usable sector coding (case-insensitive substring match, so plurals like
# "livelihoods" still match). Sector *names* are never searched: Oxfam GB's
# own category "A Sustainable Livelihood" would otherwise match everything
# filed under it.
#
# Strong terms are specific to hunger -> match_basis "keyword".
HUNGER_KEYWORDS_STRONG = [
    "food security", "food insecurity", "food assistance", "food aid",
    "emergency food", "hunger", "famine", "nutrition", "malnutrition",
    "school feeding", "IPC",
    "EFSVL", "FS&L",  # Oxfam: (Emergency) Food Security & (Vulnerable) Livelihoods
    # from John's filter (branch john)
    "food distribution", "food voucher", "therapeutic feeding",
    "undernutrition", "food access", "food production", "food-insecure",
    "food insecure",
    # French: many WFP records (Haiti, Mali, DRC) are published in French.
    # "nutrition"/"malnutrition" above already match "nutritionnel(le)".
    "sécurité alimentaire", "insécurité alimentaire", "assistance alimentaire",
    "aide alimentaire", "alimentation scolaire", "cantines scolaires", "faim",
]

# Context rule (from John's filter): these terms are a strong signal when the
# text also mentions food, nutrition or hunger, e.g. "cash voucher (for food)"
# or "agriculture ... nutrition". Without that they only count via the weak
# list below.
HUNGER_CONTEXT_TERMS = [
    "agricultur", "smallholder", "farmer", "crop", "livestock", "harvest",
    "livelihood", "resilien", "cash transfer", "voucher", "drought",
]
FOOD_CONTEXT_TERMS = ["food", "nutrition", "hunger"]

# Weak terms are often but not always hunger-related. An activity matching
# only these is kept but labelled match_basis "keyword_weak" for review.
HUNGER_KEYWORDS_WEAK = [
    "food", "agriculture", "agricultural", "livestock", "crop", "harvest",
    "livelihood", "cash transfer", "drought", "farmer", "smallholder",
]

# Organisation names containing hunger words. Removed from the text before
# keyword matching, so mentioning a partner like WFP is not a hunger signal
# by itself (regex, case-insensitive).
ORG_NAME_PATTERNS = [
    r"(UN |United Nations )?World Food Program(me)?",
    r"Food (and|&) Agricultur(e|al) Organi[sz]ation",
    r"Welthungerhilfe",
    r"Action (Against|contre la) (Hunger|Faim)",
    r"International Fund for Agricultural Development",
    r"International Crop Research[\w\s-]*",
    r"Food for the Hungry",
]

# SDG sector vocabularies: 7 = goals, 8 = targets. Goal 2 (Zero Hunger) and
# its targets count as a strong signal in the fallback.
SDG_HUNGER_GOAL = "2"

# Food-adjacent terms deliberately NOT in the filter (see docs/hunger-filter.md).
# A dropped activity mentioning one is sent to the manual review queue
# instead of being lost silently.
REVIEW_NEAR_MISS_TERMS = [
    "cash for work", "cash-for-work", "purchase for progress",
    "P4P", "agribusiness", "market access", "irrigation", "fisher",
]

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
import pathlib
import os
ROOT = pathlib.Path(__file__).resolve().parents[1]
def _env_path(name, default):
    """Optional path override. The scheduled refresh (live_updates.py) uses
    these to run parse -> resolve against a verified snapshot export and
    write into a staging directory, so a failed rebuild never touches the
    real outputs. Leave them unset for normal manual runs."""
    value = os.environ.get(name)
    return pathlib.Path(value).resolve() if value else default


# pipeline paths (download -> parse -> resolve); IATI_GRAPH_DIR is the pipeline OUTPUT folder, not the served dataset
RAW_DIR = _env_path("IATI_RAW_DIR", ROOT / "data" / "raw")
GRAPH_DIR = _env_path("IATI_GRAPH_DIR", ROOT / "data" / "graph")
REVIEW_DIR = ROOT / "data" / "review"
REVIEW_QUEUE = _env_path("IATI_REVIEW_QUEUE", REVIEW_DIR / "hunger_review_queue.csv")
REVIEW_DECISIONS = _env_path("IATI_REVIEW_DECISIONS", REVIEW_DIR / "hunger_review_decisions.csv")
# the one pinned dataset shared by src/ask.py, src/tools/adapter.py, the web layer, the KB build and the benchmark:
# IATI_DATASET_DIR, else fa26/benchmark/snapshot; its manifest.json describes it (src/dataset.py). It changes only
# through scripts/build_dataset.py pin, never by the pipeline or the scheduled refresh writing GRAPH_DIR.
from dataset import DATASET_DIR as SNAPSHOT_DIR  # noqa: E402
# kb_search KB: IATI_KB_PATH (the Docker image sets it), else the default build location
KB_PATH = pathlib.Path(os.environ["IATI_KB_PATH"]) if os.environ.get("IATI_KB_PATH") else ROOT / "data" / "kb" / "kb.sqlite"

REGISTRY_API = "https://iatiregistry.org/api/3/action"
