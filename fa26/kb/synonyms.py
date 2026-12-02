"""
kb/synonyms.py -- groups of words that mean the same thing in IATI hunger
records: English, French (many WFP records) and the sector's abbreviations.

When a question uses any member of a group, search also looks for the
others, so "school meals in Haiti" finds "repas scolaires" and
"communities building assets" finds "FFA". Matching ignores case and
accents and allows a plural "s".

Keep groups to one concept each. A member that also means something
unrelated (French "bons", "genre") does not belong here: it would bring in
records that only share the word. Abbreviations are kept only when they are
specific to the sector.

This is a plain list on purpose: it is easy to read and check, and every
change can be measured with `python -m kb.evaluate` on both question sets.
"""

GROUPS = [
    # --- assistance types ---------------------------------------------------
    ["school meals", "school meal", "school feeding", "school lunch", "home-grown school feeding",
     "HGSF", "repas scolaire", "repas scolaires", "alimentation scolaire", "cantine scolaire",
     "cantines scolaires"],
    ["food assistance for assets", "food for assets", "FFA", "food for work", "FFW", "cash for work",
     "CFW", "cash for assets", "asset creation", "asset creation and livelihoods", "ACL",
     "creation d'actifs", "assistance alimentaire pour la creation d'actifs", "vivres contre travail",
     "argent contre travail", "HIMO"],
    ["food assistance", "food aid", "food distribution", "general food distribution", "GFD",
     "unconditional resource transfer", "assistance alimentaire", "aide alimentaire",
     "distribution de vivres", "distributions de vivres", "distribution alimentaire",
     "distributions alimentaires"],
    ["cash transfer", "cash-based transfer", "cash based transfer", "CBT", "cash assistance",
     "multipurpose cash", "multi-purpose cash", "MPCA", "MPCT", "unconditional cash",
     "transfert monetaire", "transferts monetaires", "transferts en especes", "assistance monetaire"],
    ["voucher", "e-voucher", "bons d'achat", "coupons alimentaires", "bons alimentaires"],
    ["social protection", "protection sociale", "safety net", "social safety net", "filet de securite",
     "filets de securite", "filets sociaux", "social assistance", "assistance sociale"],
    ["anticipatory action", "early action", "action anticipatoire", "actions anticipatoires"],
    ["capacity strengthening", "capacity building", "renforcement des capacites"],

    # --- nutrition ------------------------------------------------------------
    ["malnutrition", "undernutrition", "acute malnutrition", "wasting", "MAM", "SAM", "CMAM",
     "moderate acute malnutrition", "severe acute malnutrition", "malnutrition aigue", "denutrition",
     "therapeutic feeding", "supplementary feeding"],
    ["pregnant and lactating women", "pregnant and breastfeeding women", "pregnant women",
     "lactating women", "breastfeeding women", "nursing mothers", "PLW", "PLWG", "PLW/G",
     "femmes enceintes", "femmes allaitantes", "femmes enceintes et allaitantes",
     "femmes enceintes ou allaitantes"],
    ["children under five", "children under 5", "under-five", "under five", "under-5",
     "enfants de moins de cinq ans", "enfants de moins de 5 ans"],
    ["fortification", "fortified", "enrichissement", "enrichi", "enrichis"],
    ["hunger", "faim", "zero hunger", "faim zero"],
    ["food security", "food insecurity", "food insecure", "securite alimentaire",
     "insecurite alimentaire", "FSL", "EFSL", "EFSVL", "food security and livelihoods"],

    # --- livelihoods and farming ---------------------------------------------
    ["livelihood", "moyens d'existence", "moyens de subsistance"],
    ["smallholder", "smallholder farmer", "small-scale farmer", "small farmer", "petit exploitant",
     "petits exploitants", "petits producteurs", "petits agriculteurs"],
    ["market access", "access to market", "access to markets", "acces aux marches", "value chain",
     "chaine de valeur", "chaines de valeur", "filiere", "purchase for progress", "P4P",
     "local procurement", "achats locaux"],
    ["farmer", "agriculteur", "producteurs agricoles", "paysan"],
    ["seed", "semence"],
    ["agricultural inputs", "farm inputs", "intrants agricoles", "intrants"],
    ["livestock", "betail", "cheptel", "elevage"],
    ["pastoralist", "agro-pastoralist", "agropastoralist", "eleveur", "pasteur", "agropasteur"],
    ["fishing", "fisheries", "fisher", "fishermen", "peche", "pecheur"],
    ["savings group", "village savings and loan", "VSLA", "savings and loan", "AVEC",
     "epargne et credit", "microfinance", "micro-finance", "microcredit"],

    # --- people ---------------------------------------------------------------
    ["internally displaced", "internally displaced people", "internally displaced persons", "IDP",
     "displaced people", "displaced persons", "deplaces internes", "personnes deplacees", "deplace"],
    ["refugee", "refugie", "asylum seeker", "demandeurs d'asile"],
    ["returnee", "rapatrie", "retourne"],
    ["women", "femmes"],
    ["girls", "filles"],
    ["children", "enfants"],
    ["household", "menage"],

    # --- shocks ---------------------------------------------------------------
    ["drought", "secheresse"],
    ["flood", "flooding", "flash flood", "inondation"],
    ["cyclone", "hurricane", "typhoon", "tropical storm", "ouragan"],
    ["locust", "criquet"],
    ["disaster risk reduction", "DRR", "reduction des risques de catastrophe", "emergency preparedness",
     "preparation aux situations d'urgence"],
    ["climate change adaptation", "adaptation au changement climatique"],

    # --- water ----------------------------------------------------------------
    ["WASH", "water sanitation and hygiene", "water, sanitation and hygiene", "EHA",
     "eau hygiene et assainissement", "eau, hygiene et assainissement", "sanitation", "assainissement"],
    ["HIV", "VIH"],
]
