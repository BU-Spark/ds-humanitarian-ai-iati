"""Static world country list (ISO 3166-1): ISO-2|ISO-3|English|French|Spanish, extra names after ';'.
Used by tools/qframe.py only to recognise countries OUTSIDE the snapshot's 13 hotspots, so they are never a topic.
The 13 hotspots come from benchmark/snapshot/nodes_countries.csv and win over this list."""

_RAW = """
AF|AFG|Afghanistan|Afghanistan|Afganistán
AL|ALB|Albania|Albanie|Albania
DZ|DZA|Algeria|Algérie|Argelia
AD|AND|Andorra|Andorre|Andorra
AO|AGO|Angola|Angola|Angola
AG|ATG|Antigua and Barbuda|Antigua-et-Barbuda|Antigua y Barbuda
AR|ARG|Argentina|Argentine|Argentina
AM|ARM|Armenia|Arménie|Armenia
AU|AUS|Australia|Australie|Australia
AT|AUT|Austria|Autriche|Austria
AZ|AZE|Azerbaijan|Azerbaïdjan|Azerbaiyán
BS|BHS|Bahamas|Bahamas|Bahamas
BH|BHR|Bahrain|Bahreïn|Baréin
BD|BGD|Bangladesh|Bangladesh|Bangladés
BB|BRB|Barbados|Barbade|Barbados
BY|BLR|Belarus|Biélorussie|Bielorrusia
BE|BEL|Belgium|Belgique|Bélgica
BZ|BLZ|Belize|Belize|Belice
BJ|BEN|Benin|Bénin|Benín
BT|BTN|Bhutan|Bhoutan|Bután
BO|BOL|Bolivia|Bolivie|Bolivia
BA|BIH|Bosnia and Herzegovina|Bosnie-Herzégovine|Bosnia y Herzegovina
BW|BWA|Botswana|Botswana|Botsuana
BR|BRA|Brazil|Brésil|Brasil
BN|BRN|Brunei|Brunei|Brunéi
BG|BGR|Bulgaria|Bulgarie|Bulgaria
BF|BFA|Burkina Faso|Burkina Faso|Burkina Faso
BI|BDI|Burundi|Burundi|Burundi
CV|CPV|Cabo Verde;Cape Verde|Cap-Vert|Cabo Verde
KH|KHM|Cambodia|Cambodge|Camboya
CM|CMR|Cameroon|Cameroun|Camerún
CA|CAN|Canada|Canada|Canadá
CF|CAF|Central African Republic|République centrafricaine|República Centroafricana
TD|TCD|Chad|Tchad|Chad
CL|CHL|Chile|Chili|Chile
CN|CHN|China|Chine|China
CO|COL|Colombia|Colombie|Colombia
KM|COM|Comoros|Comores|Comoras
CG|COG|Republic of the Congo;Congo-Brazzaville|République du Congo|República del Congo
CR|CRI|Costa Rica|Costa Rica|Costa Rica
CI|CIV|Côte d'Ivoire;Ivory Coast|Côte d'Ivoire|Costa de Marfil
HR|HRV|Croatia|Croatie|Croacia
CU|CUB|Cuba|Cuba|Cuba
CY|CYP|Cyprus|Chypre|Chipre
CZ|CZE|Czechia;Czech Republic|Tchéquie|Chequia
DK|DNK|Denmark|Danemark|Dinamarca
DJ|DJI|Djibouti|Djibouti|Yibuti
DM|DMA|Dominica|Dominique|Dominica
DO|DOM|Dominican Republic|République dominicaine|República Dominicana
EC|ECU|Ecuador|Équateur|Ecuador
EG|EGY|Egypt|Égypte|Egipto
SV|SLV|El Salvador|Salvador|El Salvador
GQ|GNQ|Equatorial Guinea|Guinée équatoriale|Guinea Ecuatorial
ER|ERI|Eritrea|Érythrée|Eritrea
EE|EST|Estonia|Estonie|Estonia
SZ|SWZ|Eswatini;Swaziland|Eswatini|Esuatini
ET|ETH|Ethiopia|Éthiopie|Etiopía
FJ|FJI|Fiji|Fidji|Fiyi
FI|FIN|Finland|Finlande|Finlandia
FR|FRA|France|France|Francia
GA|GAB|Gabon|Gabon|Gabón
GM|GMB|Gambia|Gambie|Gambia
GE|GEO|Georgia|Géorgie|Georgia
DE|DEU|Germany|Allemagne|Alemania
GH|GHA|Ghana|Ghana|Ghana
GR|GRC|Greece|Grèce|Grecia
GD|GRD|Grenada|Grenade|Granada
GT|GTM|Guatemala|Guatemala|Guatemala
GN|GIN|Guinea|Guinée|Guinea
GW|GNB|Guinea-Bissau|Guinée-Bissau|Guinea-Bisáu
GY|GUY|Guyana|Guyana|Guyana
HT|HTI|Haiti|Haïti|Haití
HN|HND|Honduras|Honduras|Honduras
HU|HUN|Hungary|Hongrie|Hungría
IS|ISL|Iceland|Islande|Islandia
IN|IND|India|Inde|India
ID|IDN|Indonesia|Indonésie|Indonesia
IR|IRN|Iran|Iran|Irán
IQ|IRQ|Iraq|Irak|Irak
IE|IRL|Ireland|Irlande|Irlanda
IL|ISR|Israel|Israël|Israel
IT|ITA|Italy|Italie|Italia
JM|JAM|Jamaica|Jamaïque|Jamaica
JP|JPN|Japan|Japon|Japón
JO|JOR|Jordan|Jordanie|Jordania
KZ|KAZ|Kazakhstan|Kazakhstan|Kazajistán
KE|KEN|Kenya|Kenya|Kenia
KI|KIR|Kiribati|Kiribati|Kiribati
KP|PRK|North Korea|Corée du Nord|Corea del Norte
KR|KOR|South Korea|Corée du Sud|Corea del Sur
KW|KWT|Kuwait|Koweït|Kuwait
KG|KGZ|Kyrgyzstan|Kirghizistan|Kirguistán
LA|LAO|Laos|Laos|Laos
LV|LVA|Latvia|Lettonie|Letonia
LB|LBN|Lebanon|Liban|Líbano
LS|LSO|Lesotho|Lesotho|Lesoto
LR|LBR|Liberia|Liberia|Liberia
LY|LBY|Libya|Libye|Libia
LI|LIE|Liechtenstein|Liechtenstein|Liechtenstein
LT|LTU|Lithuania|Lituanie|Lituania
LU|LUX|Luxembourg|Luxembourg|Luxemburgo
MG|MDG|Madagascar|Madagascar|Madagascar
MW|MWI|Malawi|Malawi|Malaui
MY|MYS|Malaysia|Malaisie|Malasia
MV|MDV|Maldives|Maldives|Maldivas
ML|MLI|Mali|Mali|Malí
MT|MLT|Malta|Malte|Malta
MH|MHL|Marshall Islands|Îles Marshall|Islas Marshall
MR|MRT|Mauritania|Mauritanie|Mauritania
MU|MUS|Mauritius|Maurice|Mauricio
MX|MEX|Mexico|Mexique|México
FM|FSM|Micronesia|Micronésie|Micronesia
MD|MDA|Moldova|Moldavie|Moldavia
MC|MCO|Monaco|Monaco|Mónaco
MN|MNG|Mongolia|Mongolie|Mongolia
ME|MNE|Montenegro|Monténégro|Montenegro
MA|MAR|Morocco|Maroc|Marruecos
MZ|MOZ|Mozambique|Mozambique|Mozambique
MM|MMR|Myanmar|Myanmar|Myanmar
NA|NAM|Namibia|Namibie|Namibia
NR|NRU|Nauru|Nauru|Nauru
NP|NPL|Nepal|Népal|Nepal
NL|NLD|Netherlands|Pays-Bas|Países Bajos
NZ|NZL|New Zealand|Nouvelle-Zélande|Nueva Zelanda
NI|NIC|Nicaragua|Nicaragua|Nicaragua
NE|NER|Niger|Niger|Níger
NG|NGA|Nigeria|Nigeria|Nigeria
MK|MKD|North Macedonia|Macédoine du Nord|Macedonia del Norte
NO|NOR|Norway|Norvège|Noruega
OM|OMN|Oman|Oman|Omán
PK|PAK|Pakistan|Pakistan|Pakistán
PW|PLW|Palau|Palaos|Palaos
PS|PSE|Palestine|Palestine|Palestina
PA|PAN|Panama|Panama|Panamá
PG|PNG|Papua New Guinea|Papouasie-Nouvelle-Guinée|Papúa Nueva Guinea
PY|PRY|Paraguay|Paraguay|Paraguay
PE|PER|Peru|Pérou|Perú
PH|PHL|Philippines|Philippines|Filipinas
PL|POL|Poland|Pologne|Polonia
PT|PRT|Portugal|Portugal|Portugal
QA|QAT|Qatar|Qatar|Catar
RO|ROU|Romania|Roumanie|Rumania
RU|RUS|Russia|Russie|Rusia
RW|RWA|Rwanda|Rwanda|Ruanda
KN|KNA|Saint Kitts and Nevis|Saint-Christophe-et-Niévès|San Cristóbal y Nieves
LC|LCA|Saint Lucia|Sainte-Lucie|Santa Lucía
VC|VCT|Saint Vincent and the Grenadines|Saint-Vincent-et-les-Grenadines|San Vicente y las Granadinas
WS|WSM|Samoa|Samoa|Samoa
SM|SMR|San Marino|Saint-Marin|San Marino
ST|STP|Sao Tome and Principe|Sao Tomé-et-Principe|Santo Tomé y Príncipe
SA|SAU|Saudi Arabia|Arabie saoudite|Arabia Saudita
SN|SEN|Senegal|Sénégal|Senegal
RS|SRB|Serbia|Serbie|Serbia
SC|SYC|Seychelles|Seychelles|Seychelles
SL|SLE|Sierra Leone|Sierra Leone|Sierra Leona
SG|SGP|Singapore|Singapour|Singapur
SK|SVK|Slovakia|Slovaquie|Eslovaquia
SI|SVN|Slovenia|Slovénie|Eslovenia
SB|SLB|Solomon Islands|Îles Salomon|Islas Salomón
SO|SOM|Somalia|Somalie|Somalia
ZA|ZAF|South Africa|Afrique du Sud|Sudáfrica
SS|SSD|South Sudan|Soudan du Sud|Sudán del Sur
ES|ESP|Spain|Espagne|España
LK|LKA|Sri Lanka|Sri Lanka|Sri Lanka
SD|SDN|Sudan|Soudan|Sudán
SR|SUR|Suriname|Suriname|Surinam
SE|SWE|Sweden|Suède|Suecia
CH|CHE|Switzerland|Suisse|Suiza
SY|SYR|Syria|Syrie|Siria
TW|TWN|Taiwan|Taïwan|Taiwán
TJ|TJK|Tajikistan|Tadjikistan|Tayikistán
TZ|TZA|Tanzania|Tanzanie|Tanzania
TH|THA|Thailand|Thaïlande|Tailandia
TL|TLS|Timor-Leste;East Timor|Timor oriental|Timor Oriental
TG|TGO|Togo|Togo|Togo
TO|TON|Tonga|Tonga|Tonga
TT|TTO|Trinidad and Tobago|Trinité-et-Tobago|Trinidad y Tobago
TN|TUN|Tunisia|Tunisie|Túnez
TR|TUR|Turkey;Türkiye|Turquie|Turquía
TM|TKM|Turkmenistan|Turkménistan|Turkmenistán
TV|TUV|Tuvalu|Tuvalu|Tuvalu
UG|UGA|Uganda|Ouganda|Uganda
UA|UKR|Ukraine|Ukraine|Ucrania
AE|ARE|United Arab Emirates|Émirats arabes unis|Emiratos Árabes Unidos
GB|GBR|United Kingdom|Royaume-Uni|Reino Unido
US|USA|United States;United States of America|États-Unis|Estados Unidos
UY|URY|Uruguay|Uruguay|Uruguay
UZ|UZB|Uzbekistan|Ouzbékistan|Uzbekistán
VU|VUT|Vanuatu|Vanuatu|Vanuatu
VE|VEN|Venezuela|Venezuela|Venezuela
VN|VNM|Vietnam;Viet Nam|Viêt Nam|Vietnam
YE|YEM|Yemen|Yémen|Yemen
ZM|ZMB|Zambia|Zambie|Zambia
ZW|ZWE|Zimbabwe|Zimbabwe|Zimbabue
"""

# ISO-2 codes that are also common upper-case English words; never treated as country codes
CODE_WORDS = {"AM", "AN", "AS", "AT", "BE", "BY", "DO", "GO", "HE", "IN", "IS", "IT", "ME", "MY", "NO", "OF", "ON",
              "OR", "SO", "TO", "UP", "US", "WE", "ID", "OK", "PA", "PE", "MA", "LA", "NE", "CA", "DE", "ES", "SE",
              # ISO-3 codes that are upper-case English words
              "AND", "ARE", "CAN", "PER", "TON", "COM", "DOM", "GIN", "BEN", "MAR", "NOR", "SUR", "TUN"}


def rows():
    out = []
    for line in _RAW.strip().splitlines():
        iso2, iso3, en, fr, es = line.split("|")
        names = [n.strip() for part in (en, fr, es) for n in part.split(";") if n.strip()]
        out.append((iso2, iso3, names))
    return out


__all__ = ["rows", "CODE_WORDS"]
