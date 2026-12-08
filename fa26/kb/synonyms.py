"""
kb/synonyms.py -- groups of words that mean the same thing in IATI hunger
records: English, French (many WFP records) and the sector's abbreviations.

When a question uses any member of a group, search also looks for the
others, so "school meals in Haiti" finds "repas scolaires" and
"communities building assets" finds "FFA". Matching ignores case and
accents and allows a plural "s".

The list is lenient on purpose (the team prefers false positives to false
negatives): it includes looser wordings ("public works" for cash for work,
"age scolaire" for school meals), so a question finds more activities and
ranks the closest ones first. Keep groups to one concept each, and leave out
words that mostly mean something unrelated (French "bons", "genre").

Two limits, measured on the data (review of 2026-12-02): the KB tokenizer
stems words, so a bare member must not share a stem with common unrelated
text ("savings" -> save -> "save lives", "cooperative" -> "Cooperation" in
organisation names, "marketing" -> "markets", "wasting" -> "waste", "plants",
"tools"); and a member must not widen the concept one way ("school children"
is not "school meals"). tests/test_kb.py checks every single-word member
against the dataset.

This is a plain list on purpose: it is easy to read and check, and every
change can be measured with `python -m kb.evaluate` on both question sets.
"""

GROUPS = [
    # --- assistance types ---------------------------------------------------
    ["school meals", "school meal", "school feeding", "school lunch", "home-grown school feeding",
     "HGSF", "repas scolaire", "repas scolaires", "alimentation scolaire", "cantine scolaire",
     "cantines scolaires", "school canteen", "age scolaire", "ecolier", "ecoliers"],
    ["food assistance for assets", "food for assets", "FFA", "food for work", "FFW", "cash for work",
     "CFW", "cash for assets", "asset creation", "asset creation and livelihoods", "ACL",
     "creation d'actifs", "assistance alimentaire pour la creation d'actifs", "vivres contre travail",
     "argent contre travail", "HIMO", "public works", "paid work", "labour-intensive", "labor-intensive", "labour intensive", "community assets", "productive assets", "asset rehabilitation", "asset building", "food for asset", "travaux publics", "travaux communautaires", "haute intensite de main d'oeuvre"],
    ["food assistance", "food aid", "food distribution", "general food distribution", "GFD",
     "unconditional resource transfer", "assistance alimentaire", "aide alimentaire",
     "distribution de vivres", "distributions de vivres", "distribution alimentaire",
     "distributions alimentaires", "food basket", "food parcel", "food ration", "food rations", "food kits", "in-kind food", "in-kind assistance", "vivres", "denrees alimentaires", "assistance en nature", "panier alimentaire"],
    ["cash transfer", "cash-based transfer", "cash based transfer", "CBT", "cash assistance",
     "multipurpose cash", "multi-purpose cash", "MPCA", "MPCT", "unconditional cash",
     "transfert monetaire", "transferts monetaires", "transferts en especes", "assistance monetaire", "cash grant", "cash distribution", "cash support", "monetary transfer", "transferts en espece", "cash and voucher", "CVA"],
    ["voucher", "e-voucher", "bons d'achat", "coupons alimentaires", "bons alimentaires", "food voucher", "value voucher", "commodity voucher", "cheque alimentaire"],
    ["social protection", "protection sociale", "safety net", "social safety net", "filet de securite",
     "filets de securite", "filets sociaux", "social assistance", "assistance sociale", "social transfer", "social transfers", "transferts sociaux", "shock-responsive", "shock responsive"],
    ["anticipatory action", "early action", "action anticipatoire", "actions anticipatoires"],
    ["capacity strengthening", "capacity building", "renforcement des capacites"],

    # --- nutrition ------------------------------------------------------------
    ["malnutrition", "undernutrition", "acute malnutrition", "MAM", "SAM", "CMAM",
     "moderate acute malnutrition", "severe acute malnutrition", "malnutrition aigue", "denutrition",
     "therapeutic feeding", "supplementary feeding", "RUTF", "RUSF", "stunting", "retard de croissance", "emaciation", "MUAC", "nutrition treatment", "nutritional treatment", "prise en charge nutritionnelle", "malnourished", "malnutris"],
    ["pregnant and lactating women", "pregnant and breastfeeding women", "pregnant women",
     "lactating women", "breastfeeding women", "nursing mothers", "PLW", "PLWG", "PLW/G",
     "femmes enceintes", "femmes allaitantes", "femmes enceintes et allaitantes",
     "femmes enceintes ou allaitantes", "lactating", "breastfeeding", "pregnant", "nursing women", "new mothers", "allaitantes", "enceintes"],
    ["children under five", "children under 5", "under-five", "under five", "under-5",
     "enfants de moins de cinq ans", "enfants de moins de 5 ans", "young children", "infants", "6-59 months", "6 to 59 months", "nourrissons", "jeunes enfants"],
    ["fortification", "fortified", "enrichissement", "enrichi", "enrichis"],
    ["hunger", "faim", "zero hunger", "faim zero", "famine", "starvation"],
    ["food security", "food insecurity", "food insecure", "securite alimentaire",
     "insecurite alimentaire", "FSL", "EFSL", "EFSVL", "food security and livelihoods", "food and nutrition security", "securite alimentaire et nutritionnelle"],

    # --- livelihoods and farming ---------------------------------------------
    ["livelihood", "moyens d'existence", "moyens de subsistance", "income generation", "income-generating", "activites generatrices de revenus", "AGR"],
    ["smallholder", "smallholder farmer", "small-scale farmer", "small farmer", "petit exploitant",
     "petits exploitants", "petits producteurs", "petits agriculteurs", "small-scale producer", "small producer", "family farming", "family farm", "agriculture familiale", "exploitations familiales", "farmer group", "producer group"],
    ["market access", "access to market", "access to markets", "acces aux marches", "value chain",
     "chaine de valeur", "chaines de valeur", "filiere", "purchase for progress", "P4P",
     "local procurement", "achats locaux", "market linkage", "market linkages", "market system", "market systems", "market development", "commercialisation", "agribusiness",],
    ["farmer", "agriculteur", "producteurs agricoles", "paysan", "grower", "cultivateur", "producteur"],
    ["seed", "semence", "seedling", "planting material", "boutures"],
    ["agricultural inputs", "farm inputs", "intrants agricoles", "intrants", "fertiliser", "fertilizer", "engrais", "farm tools", "agricultural tools", "outils", "outils agricoles"],
    ["livestock", "betail", "cheptel", "elevage", "animal health", "veterinary", "sante animale", "fodder", "fourrage", "goats", "cattle", "camels", "chevres", "bovins", "restocking"],
    ["pastoralist", "agro-pastoralist", "agropastoralist", "eleveur", "pasteur", "agropasteur"],
    ["fishing", "fisheries", "fisher", "fishermen", "peche", "pecheur", "fish", "aquaculture", "poisson", "pisciculture"],
    ["savings group", "village savings and loan", "VSLA", "savings and loan", "AVEC",
     "epargne et credit", "microfinance", "micro-finance", "microcredit", "loan", "credit", "revolving fund", "tontine", "village savings", "epargne"],

    # --- people ---------------------------------------------------------------
    ["internally displaced", "internally displaced people", "internally displaced persons", "IDP",
     "displaced people", "displaced persons", "deplaces internes", "personnes deplacees", "deplace", "displaced", "displacement", "IDP camps", "IDPs"],
    ["refugee", "refugie", "asylum seeker", "demandeurs d'asile", "refugee camp", "camps de refugies"],
    ["returnee", "rapatrie"],
    ["women", "femmes", "woman", "female", "femme"],
    ["girls", "filles"],
    ["children", "enfants", "child", "enfant"],
    ["household", "menage", "families", "familles"],

    # --- shocks ---------------------------------------------------------------
    ["drought", "secheresse", "dry spell", "water scarcity", "rainfall deficit", "El Nino"],
    ["flood", "flooding", "flash flood", "inondation", "heavy rains", "fortes pluies"],
    ["cyclone", "hurricane", "typhoon", "tropical storm", "ouragan"],
    ["locust", "criquet"],
    ["disaster risk reduction", "DRR", "reduction des risques de catastrophe", "emergency preparedness",
     "preparation aux situations d'urgence"],
    ["climate change adaptation", "adaptation au changement climatique"],

    # --- water ----------------------------------------------------------------
    ["WASH", "water sanitation and hygiene", "water, sanitation and hygiene", "EHA",
     "eau hygiene et assainissement", "eau, hygiene et assainissement", "sanitation", "assainissement", "water supply", "safe water", "clean water", "drinking water", "eau potable", "latrine", "hygiene", "hygiene kits", "hygiene promotion", "water trucking", "borehole"],
    ["HIV", "VIH"],
]
