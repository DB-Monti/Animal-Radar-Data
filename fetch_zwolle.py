"""
AnimalRadar – data-ophaler voor heel Nederland (GBIF + iNaturalist)

Toont alle zeldzame en zeer zeldzame gewervelde dieren (vogels, zoogdieren,
reptielen, amfibieën) in Nederland.

Nederland is verdeeld in tegels van ca. 55 x 55 km. Per tegel:
  1. Tel per soort hoeveel waarnemingen er in heel Nederland zijn (dit en vorig jaar).
  2. Zeldzaamheid is landelijk: een soort met weinig waarnemingen in heel
     Nederland is bijzonder, waar je hem ook ziet:
       <= NATIONAAL_ZEER_ZELDZAAM_MAX  -> "Zeer Zeldzaam"
       <= NATIONAAL_ZELDZAAM_MAX       -> "Zeldzaam"
       <= NATIONAAL_VRIJ_ZELDZAAM_MAX  -> "Vrij Zeldzaam"
       daarboven: algemeen, wordt niet getoond (konijn, merel, roodborst...)
     Ontsnapte en uitgezette dieren (papegaaien, siervogels, exoten) tellen niet mee.
  3. Haal van die soorten de waarnemingen op, met Nederlandse naam.
  4. Soorten uit ALTIJD_TONEN komen er altijd bij.
  5. Aanvulling via iNaturalist (laatste INAT_DAGEN dagen; direct beschikbaar).
  6. Kwetsbare soorten krijgen afgevlakte coördinaten (~1 km).

Uitvoer (map data/):
  data/index.json         -> overzicht van alle tegels (grenzen, bestand, aantal)
  data/tile_rXcY.json     -> waarnemingen per tegel
  data/species.json       -> lijst met soorten en in welke tegels ze voorkomen (voor de zoekbalk)
  data/photos.json        -> één foto per soort (iNaturalist, alleen open licenties)
                             Wordt bewaard tussen runs; alleen nieuwe soorten worden opgezocht.
                             Verwijder dit bestand om alle foto's opnieuw op te halen.
De website laadt alleen de tegels rond de gekozen locatie / het kaartbeeld.
"""
import collections
import json
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone

# ---------------------------------------------------------------------------
# Instellingen
# ---------------------------------------------------------------------------

# Nederland in tegels (rijen x kolommen). Tegels zonder data worden overgeslagen.
LAT_START, LAT_END, LAT_STEP = 50.70, 53.70, 0.50   # ~55 km per rij
LNG_START, LNG_END, LNG_STEP = 3.30, 7.30, 0.80     # ~55 km per kolom

OUTPUT_DIR = "data"

# Periode: vorig jaar + dit jaar
THIS_YEAR = datetime.now().year
YEARS = f"{THIS_YEAR - 1},{THIS_YEAR}"

# iNaturalist alleen voor recente waarnemingen (oudere staan al in GBIF)
INAT_DAGEN = 90
INAT_PLACE_NL = 7506  # iNaturalist place_id van Nederland

# Drempels (aantal waarnemingen per tegel in de periode)
ZEER_ZELDZAAM_MAX = 5      # alleen gebruikt als de landelijke telling mislukt
ZELDZAAM_MAX = 25

# Landelijke zeldzaamheid: aantal waarnemingen in heel Nederland (dit + vorig jaar)
# (GBIF bevat maar een deel van alle Nederlandse meldingen, dus de aantallen zijn lager
#  dan je op Waarneming.nl ziet. Het landelijke aantal per soort staat als "nat" in species.json.)
NATIONAAL_ZEER_ZELDZAAM_MAX = 50
NATIONAAL_ZELDZAAM_MAX = 400
NATIONAAL_VRIJ_ZELDZAAM_MAX = 1500   # vaker gezien = algemeen, niet tonen

# Soorten zonder foto: zoveel per run opnieuw proberen
FOTO_HERPROBEER = 40

# Maximaal aantal waarnemingen per soort per tegel
MAX_PER_SOORT = 25

# Tijdsbewaking: na zoveel minuten worden geen nieuwe tegels/foto's meer opgehaald
# en wordt opgeslagen wat er is (tegels die niet aan de beurt kwamen houden hun
# vorige bestand). Houd dit ruim onder de timeout-minutes van de workflow.
MAX_LOOPTIJD_MIN = 110
FOTO_LOOPTIJD_MIN = 120

# Aantal gelijktijdige verzoeken aan GBIF (soortinformatie en namen)
GBIF_THREADS = 4   # niet te veel tegelijk, anders gaat GBIF verzoeken weigeren

# Diergroepen die meedoen (wetenschappelijke naam -> GBIF-key als terugval)
DIERGROEPEN = {"Aves": 212, "Mammalia": 359, "Reptilia": 358, "Amphibia": 131,
               "Actinopterygii": 204, "Elasmobranchii": 121,      # beenvissen, haaien en roggen
               # andere namen voor vissenklassen in de GBIF-taxonomie (alleen als GBIF ze kent)
               "Actinopteri": None, "Teleostei": None, "Petromyzonti": None, "Hyperoartia": None}
VISSEN_KLASSEN = {"Actinopterygii", "Actinopteri", "Teleostei", "Petromyzonti", "Hyperoartia"}
REPTIEL_KLASSEN = {"Reptilia", "Squamata", "Lepidosauria", "Testudines", "Sauropsida"}

# GBIF wijzigt soms zijn indeling. Daarom zoeken we de klasse ook op via een bekende soort:
# zo vinden we altijd de juiste groep, hoe GBIF die ook noemt.
KLASSE_VIA_SOORT = {
    "Vipera berus": "reptiel", "Lacerta agilis": "reptiel", "Natrix helvetica": "reptiel",
    "Emys orbicularis": "reptiel", "Esox lucius": "vis", "Salmo salar": "vis", "Gasterosteus aculeatus": "vis",
}
GELDIGE_KLASSEN = set(DIERGROEPEN)   # wordt bij de start aangevuld

# Bekende, mooie soorten die niet zeldzaam zijn maar wel leuk om te zien.
# Ze krijgen het label "Opvallend" en maximaal MAX_PER_OPVALLEND waarnemingen per tegel.
# (Is zo'n soort landelijk toch zeldzaam, dan krijgt hij gewoon het zeldzaamheidslabel.)
MAX_PER_OPVALLEND = 10
OPVALLEND = {
    "Alcedo atthis": "IJsvogel",
    "Platalea leucorodia": "Lepelaar",
    "Ardea alba": "Grote zilverreiger",
    "Ciconia ciconia": "Ooievaar",
    "Botaurus stellaris": "Roerdomp",
    "Tyto alba": "Kerkuil",
    "Strix aluco": "Bosuil",
    "Asio otus": "Ransuil",
    "Athene noctua": "Steenuil",
    "Asio flammeus": "Velduil",
    "Accipiter gentilis": "Havik",
    "Pernis apivorus": "Wespendief",
    "Circus aeruginosus": "Bruine kiekendief",
    "Circus cyaneus": "Blauwe kiekendief",
    "Falco subbuteo": "Boomvalk",
    "Milvus milvus": "Rode wouw",
    "Oriolus oriolus": "Wielewaal",
    "Dryocopus martius": "Zwarte specht",
    "Picus viridis": "Groene specht",
    "Luscinia megarhynchos": "Nachtegaal",
    "Luscinia svecica": "Blauwborst",
    "Panurus biarmicus": "Baardman",
    "Recurvirostra avosetta": "Kluut",
    "Limosa limosa": "Grutto",
    "Numenius arquata": "Wulp",
    "Cygnus columbianus": "Kleine zwaan",
    "Branta leucopsis": "Brandgans",
    "Mergellus albellus": "Nonnetje",
    "Cinclus cinclus": "Waterspreeuw",
    "Lanius collurio": "Grauwe klauwier",
    "Meles meles": "Das",
    "Martes martes": "Boommarter",
    "Martes foina": "Steenmarter",
    "Mustela erminea": "Hermelijn",
    "Mustela nivalis": "Wezel",
    "Sciurus vulgaris": "Eekhoorn",
    "Erinaceus europaeus": "Egel",
    "Capreolus capreolus": "Ree",
    "Vulpes vulpes": "Vos",
    "Lepus europaeus": "Haas",
    "Dama dama": "Damhert",
    "Phoca vitulina": "Gewone zeehond",
    "Halichoerus grypus": "Grijze zeehond",
    "Phocoena phocoena": "Bruinvis",
    "Vipera berus": "Adder",
    "Natrix helvetica": "Ringslang",
    "Lacerta agilis": "Zandhagedis",
    "Zootoca vivipara": "Levendbarende hagedis",
    "Anguis fragilis": "Hazelworm",
    "Triturus cristatus": "Kamsalamander",
    "Hyla arborea": "Boomkikker",
    "Epidalea calamita": "Rugstreeppad",
    "Coronella austriaca": "Gladde slang",
    "Podarcis muralis": "Muurhagedis",
    "Salamandra salamandra": "Vuursalamander",
    "Alytes obstetricans": "Vroedmeesterpad",
    "Bombina variegata": "Geelbuikvuurpad",
    "Pelobates fuscus": "Knoflookpad",
    "Rana arvalis": "Heikikker",
    "Ichthyosaura alpestris": "Alpenwatersalamander",
    "Salmo salar": "Zalm",
    "Salmo trutta": "Zeeforel",
    "Hippocampus hippocampus": "Kortsnuitzeepaardje",
    "Hippocampus guttulatus": "Langsnuitzeepaardje",
    "Esox lucius": "Snoek",
}

# Soorten die altijd getoond worden, met vaste naam/zeldzaamheid
ALTIJD_TONEN = [
    {"scientificName": "Canis lupus", "name": "Wolf", "emoji": "🐺", "size": "wolf", "sizeLabel": "Groot roofdier (Topfauna)", "rarity": "Zeer Zeldzaam"},
    {"scientificName": "Lutra lutra", "name": "Otter", "emoji": "🦦", "size": "medium", "rarity": "Zeer Zeldzaam"},
    {"scientificName": "Castor fiber", "name": "Bever", "emoji": "🦫", "size": "medium", "rarity": "Vrij Zeldzaam"},
    {"scientificName": "Haliaeetus albicilla", "name": "Zeearend", "emoji": "🦅", "size": "birds", "rarity": "Zeer Zeldzaam"},
    {"scientificName": "Pandion haliaetus", "name": "Visarend", "emoji": "🦅", "size": "birds", "rarity": "Zeer Zeldzaam"},
    {"scientificName": "Bubo bubo", "name": "Oehoe", "emoji": "🦉", "size": "birds", "rarity": "Zeer Zeldzaam"},
    {"scientificName": "Ciconia nigra", "name": "Zwarte ooievaar", "emoji": "🐦", "size": "birds", "rarity": "Zeer Zeldzaam"},
    {"scientificName": "Grus grus", "name": "Kraanvogel", "emoji": "🐦", "size": "birds", "rarity": "Vrij Zeldzaam"},
    {"scientificName": "Falco peregrinus", "name": "Slechtvalk", "emoji": "🦅", "size": "birds", "rarity": "Vrij Zeldzaam"},
    {"scientificName": "Corvus corax", "name": "Raaf", "emoji": "🐦‍⬛", "size": "birds", "rarity": "Zeldzaam"},
    {"scientificName": "Cervus elaphus", "name": "Edelhert", "emoji": "🦌", "size": "large", "rarity": "Vrij Zeldzaam"},
    {"scientificName": "Sus scrofa", "name": "Wild zwijn", "emoji": "🐗", "size": "large", "rarity": "Regelmatig"},
]

# Kwetsbare soorten: coördinaten altijd afvlakken (naast alle 'Zeer Zeldzaam')
KWETSBAAR = {
    "Canis lupus", "Lutra lutra", "Bubo bubo", "Haliaeetus albicilla", "Pandion haliaetus",
    "Ciconia nigra", "Falco peregrinus", "Felis silvestris", "Vipera berus", "Coronella austriaca",
    "Meles meles", "Martes martes", "Tyto alba", "Athene noctua", "Asio otus", "Asio flammeus", "Strix aluco",
    "Botaurus stellaris", "Lacerta agilis", "Natrix helvetica", "Acipenser sturio", "Lyrurus tetrix",
    "Accipiter gentilis", "Pernis apivorus", "Milvus milvus", "Dryocopus martius",
}

# Huisdieren / mensen / ontsnapte dieren die we nooit willen tonen
UITSLUITEN = {
    "Homo sapiens", "Canis familiaris", "Felis catus", "Bos taurus", "Ovis aries", "Capra hircus",
    "Equus caballus", "Sus domesticus", "Oryctolagus cuniculus domesticus", "Cavia porcellus",
    "Bubalus bubalis", "Bos indicus", "Lama glama", "Vicugna pacos",
    # Pluimvee en siervogels die vaak ontsnappen
    "Gallus gallus", "Numida meleagris", "Pavo cristatus", "Meleagris gallopavo", "Cairina moschata",
}
UITSLUITEN_WOORDEN = ("familiaris", "domesticus", "domestica", "catus")

# Ontsnapte, uitgezette of uitgestorven dieren: geen Nederlandse natuur
EXOOT_FAMILIES = {
    "Psittacidae", "Psittaculidae", "Cacatuidae", "Psittrichasiidae", "Strigopidae",   # papegaaien, parkieten
    "Estrildidae", "Ploceidae", "Viduidae", "Thraupidae", "Leiothrichidae",            # siervogeltjes
    "Rheidae", "Dromaiidae", "Struthionidae", "Casuariidae",                           # loopvogels
    "Numididae", "Cracidae", "Musophagidae", "Bucerotidae", "Ramphastidae",
    "Macropodidae", "Rhinocerotidae", "Elephantidae", "Camelidae", "Procyonidae",
    "Phoenicopteridae", "Cardinalidae", "Pycnonotidae", "Paradoxornithidae", "Anhimidae",
    # terrariumdieren: slangen, schildpadden, hagedissen en kikkers die hier niet in het wild leven
    "Boidae", "Pythonidae", "Eleutherodactylidae", "Emydidae", "Testudinidae", "Chelydridae", "Kinosternidae",
    "Trionychidae", "Iguanidae", "Chamaeleonidae", "Gekkonidae", "Phyllodactylidae", "Varanidae", "Agamidae",
    "Dendrobatidae", "Ceratophryidae",
}
# Families met veel ontsnapte siersoorten: alleen deze (wilde) soorten tellen mee
ALLEEN_WILDE_SOORTEN = {
    "Anatidae": {
        "Anser anser", "Anser albifrons", "Anser erythropus", "Anser fabalis", "Anser serrirostris",
        "Anser brachyrhynchus", "Branta leucopsis", "Branta bernicla", "Branta ruficollis",
        "Cygnus olor", "Cygnus columbianus", "Cygnus cygnus", "Tadorna tadorna",
        "Anas platyrhynchos", "Anas crecca", "Anas acuta", "Anas carolinensis", "Anas rubripes",
        "Mareca penelope", "Mareca strepera", "Mareca americana", "Spatula clypeata", "Spatula querquedula",
        "Spatula discors", "Netta rufina", "Aythya ferina", "Aythya fuligula", "Aythya marila", "Aythya nyroca",
        "Aythya collaris", "Aythya affinis", "Somateria mollissima", "Somateria spectabilis", "Melanitta nigra",
        "Melanitta fusca", "Melanitta perspicillata", "Clangula hyemalis", "Bucephala clangula",
        "Mergellus albellus", "Mergus merganser", "Mergus serrator",
    },
    "Columbidae": {"Columba palumbus", "Columba oenas", "Columba livia", "Streptopelia decaocto",
                   "Streptopelia turtur", "Streptopelia orientalis"},
    "Phasianidae": {"Phasianus colchicus", "Perdix perdix", "Coturnix coturnix", "Lyrurus tetrix",
                    "Tetrao urogallus", "Lagopus lagopus", "Lagopus muta"},
}
EXOOT_SOORTEN = {
    # verwilderde huisdieren
    "Equus asinus", "Equus caballus", "Capra hircus",
    # duiven
    "Streptopelia roseogrisea", "Streptopelia hypopyrrha", "Spilopelia senegalensis", "Spilopelia chinensis",
    "Chalcophaps indica", "Ocyphaps lophotes",
    # eenden, ganzen, zwanen
    "Tadorna cana", "Tadorna tadornoides", "Tadorna variegata", "Tadorna ferruginea", "Spatula rhynchotis",
    "Anas poecilorhyncha", "Cygnus atratus", "Anser indicus", "Aix galericulata", "Branta hutchinsii",
    "Alopochen aegyptiaca", "Branta canadensis", "Aix sponsa", "Dendrocygna viduata",
    # fazanten en kwartels (de gewone fazant blijft)
    "Chrysolophus pictus", "Chrysolophus amherstiae", "Syrmaticus reevesii", "Syrmaticus ellioti",
    "Lophura nycthemera", "Lophura swinhoii", "Crossoptilon auritum", "Coturnix japonica", "Synoicus chinensis",
    # overige vogels
    "Platalea alba", "Mycteria ibis", "Bubo africanus", "Glaucidium brasilianum", "Haliaeetus leucocephalus",
    "Grus japonensis", "Grus canadensis", "Ardeola grayii", "Threskiornis aethiopicus",
    "Anthropoides virgo", "Parabuteo unicinctus", "Dacelo novaeguineae", "Sinosuthora webbiana",
    "Serinus canaria", "Leiothrix lutea", "Garrulax canorus", "Acridotheres tristis", "Lamprotornis superbus",
    "Bubo bengalensis", "Grus vipio", "Balearica regulorum", "Balearica pavonina",
    "Urocissa erythroryncha", "Cyanopica cyanus", "Zosterops japonicus", "Sturnus vulgaris domesticus",
    # zoogdieren
    "Tamiops swinhoei", "Tamiasciurus hudsonicus", "Sciurus carolinensis", "Muntiacus reevesi",
    "Callosciurus erythraeus", "Callosciurus finlaysonii", "Myocastor coypus", "Neovison vison",
    "Callosciurus prevostii", "Tamias striatus", "Tamias sibiricus", "Herpestes ichneumon", "Leptailurus serval",
    # amfibieën die hier niet in het wild voorkomen
    "Salamandra atra", "Salamandra corsica", "Hyla meridionalis", "Pelophylax perezi",
    "Hyla orientalis", "Hyla intermedia", "Triturus carnifex", "Triturus marmoratus", "Podarcis siculus",
    # reptielen uit terraria
    "Graptemys pseudogeographica", "Trachemys scripta", "Pseudemys concinna", "Pseudemys nelsoni",
    "Pantherophis guttatus", "Elaphe schrenckii", "Tarentola mauritanica", "Python regius",
    "Testudo hermanni", "Testudo graeca", "Chelydra serpentina", "Macrochelys temminckii",
    "Zamenis scalaris", "Zamenis longissimus", "Natrix maura", "Natrix tessellata", "Lacerta bilineata",
    "Lacerta viridis", "Pantherophis obsoletus", "Lampropeltis getula", "Lampropeltis triangulum",
    # vissen uit vijvers, aquaria en kwekerijen
    "Carassius auratus", "Ctenopharyngodon idella", "Hypophthalmichthys molitrix", "Hypophthalmichthys nobilis",
    "Lepomis gibbosus", "Pseudorasbora parva", "Oncorhynchus mykiss", "Umbra pygmaea", "Ameiurus nebulosus",
    "Ameiurus melas", "Poecilia reticulata", "Cyprinus rubrofuscus", "Leuciscus idus", "Neogobius melanostomus",
    "Ponticola kessleri", "Neogobius fluviatilis", "Proterorhinus semilunaris", "Acipenser baerii",
    "Knipowitschia caucasica", "Tridentiger bifasciatus", "Tridentiger trigonocephalus", "Babka gymnotrachelus",
    "Acipenser gueldenstaedtii", "Acipenser ruthenus", "Polyodon spathula",
    "Carcharodon carcharias",   # witte haai: komt hier niet voor (foute of museummelding)
    # uitgestorven
    "Coelodonta antiquitatis", "Mammuthus primigenius",
}
# Waarnemingen van dieren in gevangenschap of uitgezet (veld establishmentMeans / degreeOfEstablishment)
GEVANGEN_WAARDEN = {"managed", "captive", "cultivated", "released"}

BASIS_FILTERS = {
    "country": "NL",
    "hasCoordinate": "true",
    "hasGeospatialIssue": "false",
    "occurrenceStatus": "PRESENT",
    "year": YEARS,
    "basisOfRecord": ["HUMAN_OBSERVATION", "MACHINE_OBSERVATION", "OBSERVATION"],
}

# ---------------------------------------------------------------------------
# Tegels
# ---------------------------------------------------------------------------


def make_tiles():
    tiles, r, lat = [], 0, LAT_START
    while lat < LAT_END - 1e-9:
        c, lng = 0, LNG_START
        while lng < LNG_END - 1e-9:
            tiles.append({
                "id": f"r{r}c{c}",
                "latMin": round(lat, 4), "latMax": round(lat + LAT_STEP, 4),
                "lngMin": round(lng, 4), "lngMax": round(lng + LNG_STEP, 4),
            })
            c, lng = c + 1, lng + LNG_STEP
        r, lat = r + 1, lat + LAT_STEP
    return tiles


def tile_filters(tile):
    f = dict(BASIS_FILTERS)
    f["decimalLatitude"] = f"{tile['latMin']},{tile['latMax']}"
    f["decimalLongitude"] = f"{tile['lngMin']},{tile['lngMax']}"
    return f


def tile_for_point(tiles, lat, lng):
    for t in tiles:
        if t["latMin"] <= lat < t["latMax"] and t["lngMin"] <= lng < t["lngMax"]:
            return t
    return None

# ---------------------------------------------------------------------------
# API-hulpfuncties
# ---------------------------------------------------------------------------

API = "https://api.gbif.org/v1/"
INAT_API = "https://api.inaturalist.org/v1/"
_cache = {}


FOUTEN = {"aantal": 0}   # mislukte verzoeken (na alle herhalingen), voor de controle per tegel


def http_get(url, pause=0.05, retries=5):
    if url in _cache:
        return _cache[url]
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AnimalRadar/3.0 (animalradar.nl)"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            _cache[url] = data
            time.sleep(pause)  # vriendelijk voor de API
            return data
        except Exception as e:
            last_err = e
            druk = "429" in str(e) or "503" in str(e) or "timed out" in str(e).lower()
            time.sleep((10 if druk else 2) * (attempt + 1))   # bij drukte langer wachten
    FOUTEN["aantal"] += 1
    raise last_err


def gbif_get(path, params=None, retries=5):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    return http_get(url, pause=0.05, retries=retries)


def inat_get(path, params=None, retries=3):
    url = INAT_API + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    return http_get(url, pause=1.0, retries=retries)  # iNaturalist vraagt max ~1 verzoek/sec


def match_key(name, rank=None):
    params = {"name": name, "strict": "true"}
    if rank:
        params["rank"] = rank
    d = gbif_get("species/match", params)
    # Alleen een exacte match gebruiken; anders geeft GBIF een bredere groep terug
    # (bijv. alle gewervelden), en dan komen er vissen en zeediertjes mee.
    if d.get("matchType") not in ("EXACT", "VARIANT"):
        return None
    if rank and str(d.get("rank", "")).upper() != rank.upper():
        return None
    return d.get("acceptedUsageKey") or d.get("usageKey")


def species_info(key):
    return gbif_get(f"species/{key}")


def dutch_name(key, fallback):
    if fallback in NAAM_CORRECTIES:
        return NAAM_CORRECTIES[fallback]
    try:
        d = gbif_get(f"species/{key}/vernacularNames", {"limit": 200})
        for v in d.get("results", []):
            if v.get("language") in ("nld", "nl", "dut"):
                n = str(v.get("vernacularName", "")).strip()
                if n:
                    return nette_naam(n)
    except Exception:
        pass
    return fallback


def nette_naam(n):
    """Eerste letter hoofdletter, de rest van de woorden zoals in het Nederlands gebruikelijk klein."""
    woorden = n.split(" ")
    for i in range(1, len(woorden)):
        w = woorden[i]
        if len(w) > 1 and w[0].isupper() and w[1:].islower() and "'" not in woorden[i - 1]:
            woorden[i] = w.lower()
    n = " ".join(woorden)
    return n[:1].upper() + n[1:]


VIS_TAXA = []        # GBIF-groepen voor vissen die niet als klasse werken (via taxonKey)
VIS_SOORTEN = set()  # soortnummers die bij die vissengroepen horen


def _facet_counts(basis, veld, keys, page, max_offset=20000, vis=False):
    counts, offset = {}, 0
    if not keys:
        return counts
    while True:
        params = dict(basis)
        params.update({veld: keys, "limit": 0, "facet": "speciesKey",
                       "facetLimit": page, "facetOffset": offset})
        d = gbif_get("occurrence/search", params)
        facets = d.get("facets") or []
        rows = facets[0].get("counts", []) if facets else []
        for r in rows:
            counts[int(r["name"])] = int(r["count"])
            if vis:
                VIS_SOORTEN.add(int(r["name"]))
        if len(rows) < page or offset > max_offset:
            break
        offset += page
    return counts


def national_counts(class_keys):
    """Aantal waarnemingen per soort in heel Nederland (via GBIF facets)."""
    counts = _facet_counts(BASIS_FILTERS, "classKey", class_keys, 1000)
    counts.update(_facet_counts(BASIS_FILTERS, "taxonKey", VIS_TAXA, 1000, vis=True))
    return counts


def nationale_zeldzaamheid(count):
    if count <= NATIONAAL_ZEER_ZELDZAAM_MAX:
        return "Zeer Zeldzaam"
    if count <= NATIONAAL_ZELDZAAM_MAX:
        return "Zeldzaam"
    return "Vrij Zeldzaam"


def species_counts(tile, class_keys):
    """Aantal waarnemingen per soort in een tegel (via GBIF facets)."""
    counts = _facet_counts(tile_filters(tile), "classKey", class_keys, 500, max_offset=10**9)
    counts.update(_facet_counts(tile_filters(tile), "taxonKey", VIS_TAXA, 500, max_offset=10**9, vis=True))
    return counts


def fetch_occurrences(tile, taxon_key, limit):
    params = tile_filters(tile)
    params.update({"taxonKey": taxon_key, "limit": limit})
    return gbif_get("occurrence/search", params).get("results", [])


def fetch_occurrences_batch(tile, keys):
    """Alle waarnemingen van veel (zeldzame) soorten tegelijk, gegroepeerd per soort.
    Zeldzame soorten hebben per definitie weinig waarnemingen, dus een paar
    verzoeken met 300 resultaten volstaan in plaats van één verzoek per soort."""
    per_key = {k: [] for k in keys}
    keys = list(keys)
    for i in range(0, len(keys), 100):
        chunk = keys[i:i + 100]
        offset = 0
        while True:
            params = tile_filters(tile)
            params.update({"taxonKey": chunk, "limit": 300, "offset": offset})
            d = gbif_get("occurrence/search", params)
            for occ in d.get("results", []):
                k = occ.get("speciesKey")
                if k in per_key and len(per_key[k]) < MAX_PER_SOORT:
                    per_key[k].append(occ)
            offset += 300
            if d.get("endOfRecords", True) or offset >= 20000:
                break
    return per_key

# ---------------------------------------------------------------------------
# Indeling: emoji, categorie en label
# ---------------------------------------------------------------------------

VOGEL_EMOJI = {
    "Accipitriformes": "🦅", "Falconiformes": "🦅", "Strigiformes": "🦉", "Anseriformes": "🦆",
    "Gruiformes": "🐦", "Ciconiiformes": "🐦", "Pelecaniformes": "🐦", "Phoenicopteriformes": "🦩",
    "Columbiformes": "🕊️", "Galliformes": "🐓", "Psittaciformes": "🦜",
}
SLANG_FAMILIES = {"Colubridae", "Viperidae", "Natricidae"}
WALVIS_FAMILIES = {"Balaenopteridae", "Balaenidae", "Physeteridae", "Kogiidae", "Monodontidae",
                   "Ziphiidae", "Delphinidae", "Phocoenidae"}

# Correcties voor Nederlandse namen die in GBIF niet (goed) staan
NAAM_CORRECTIES = {
    "Physeter macrocephalus": "Potvis",
    "Balaenoptera physalus": "Gewone vinvis",
    "Balaenoptera musculus": "Blauwe vinvis",
    "Balaenoptera acutorostrata": "Dwergvinvis",
    "Megaptera novaeangliae": "Bultrug",
    "Egretta garzetta": "Kleine zilverreiger",
    "Mustela nivalis": "Wezel",
    "Raja brachyura": "Blonde rog",
    "Lampetra planeri": "Beekprik",
    "Lampetra fluviatilis": "Rivierprik",
    "Salmo salar": "Zalm",
    "Salmo trutta": "Zeeforel",
    "Gadus morhua": "Kabeljauw",
    "Pleuronectes platessa": "Schol",
    "Scomber scombrus": "Makreel",
    "Trachurus trachurus": "Horsmakreel",
    "Dicentrarchus labrax": "Zeebaars",
    "Thunnus thynnus": "Blauwvintonijn",
    "Sparus aurata": "Goudbrasem",
    "Martes foina": "Steenmarter",
    "Mustela erminea": "Hermelijn",
    "Ciconia ciconia": "Ooievaar",
    "Botaurus stellaris": "Roerdomp",
    "Panurus biarmicus": "Baardman",
    "Halichoerus grypus": "Grijze zeehond",
    "Phoca vitulina": "Gewone zeehond",
    "Pusa hispida": "Ringelrob",
    "Lagenorhynchus albirostris": "Witsnuitdolfijn",
    "Delphinus delphis": "Gewone dolfijn",
    "Phocoena phocoena": "Bruinvis",
}


def classify(info):
    cls, order, family = info.get("class"), info.get("order"), info.get("family")
    if cls == "Aves":
        return {"emoji": VOGEL_EMOJI.get(order, "🐦"), "size": "birds", "sizeLabel": "Bijzondere vogel"}
    if cls == "Mammalia":
        if family in WALVIS_FAMILIES or order == "Cetacea":
            emoji = "🐬" if family in ("Delphinidae", "Phocoenidae") else "🐋"
            return {"emoji": emoji, "size": "medium", "sizeLabel": "Zeezoogdier"}
        if family in ("Phocidae", "Otariidae", "Odobenidae"):
            return {"emoji": "🦭", "size": "medium", "sizeLabel": "Zeezoogdier"}
        if family in ("Cervidae", "Suidae", "Bovidae") or order in ("Artiodactyla", "Cetartiodactyla"):
            emoji = "🐗" if family == "Suidae" else "🦌"
            return {"emoji": emoji, "size": "large", "sizeLabel": "Groot wild"}
        if order == "Chiroptera":
            return {"emoji": "🦇", "size": "medium", "sizeLabel": "Vleermuis"}
        if order == "Eulipotyphla":
            return {"emoji": "🦔", "size": "medium", "sizeLabel": "Klein zoogdier"}
        if order == "Rodentia":
            return {"emoji": "🐭", "size": "medium", "sizeLabel": "Klein zoogdier"}
        if order == "Lagomorpha":
            return {"emoji": "🐇", "size": "medium", "sizeLabel": "Middelgroot zoogdier"}
        if family == "Canidae":
            return {"emoji": "🦊", "size": "medium", "sizeLabel": "Middelgroot zoogdier"}
        if family == "Felidae":
            return {"emoji": "🐈", "size": "medium", "sizeLabel": "Middelgroot zoogdier"}
        if family == "Mustelidae":
            return {"emoji": "🦡", "size": "medium", "sizeLabel": "Middelgroot zoogdier"}
        return {"emoji": "🐾", "size": "medium", "sizeLabel": "Zoogdier"}
    if cls in REPTIEL_KLASSEN:
        if family in SLANG_FAMILIES:
            emoji = "🐍"
        elif order == "Testudines":
            emoji = "🐢"
        else:
            emoji = "🦎"
        return {"emoji": emoji, "size": "herps", "sizeLabel": "Reptiel"}
    if cls == "Amphibia":
        emoji = "🦎" if order == "Caudata" else "🐸"
        return {"emoji": emoji, "size": "herps", "sizeLabel": "Amfibie"}
    if cls == "Elasmobranchii":
        return {"emoji": "🦈", "size": "fish", "sizeLabel": "Haai of rog"}
    if cls in VISSEN_KLASSEN or info.get("_vis"):
        return {"emoji": "🐟", "size": "fish", "sizeLabel": "Vis"}
    return {"emoji": "🐾", "size": "medium", "sizeLabel": "Natuurwaarneming"}


def is_excluded(name):
    n = (name or "").strip()
    if not n:
        return False
    if " x " in f" {n.lower()} " or "×" in n:  # kruisingen
        return True
    if n.lower().endswith((" spec", " spec.", " sp", " sp.")):  # alleen geslacht bekend
        return True
    if any(n.startswith(x) for x in UITSLUITEN):
        return True
    return any(w in n.lower().split() for w in UITSLUITEN_WOORDEN)


def is_exoot(info, sci):
    """Ontsnapt, uitgezet of uitgestorven: hoort niet bij de Nederlandse natuur."""
    if sci in EXOOT_SOORTEN or info.get("family") in EXOOT_FAMILIES or info.get("order") == "Psittaciformes":
        return True
    wild = ALLEEN_WILDE_SOORTEN.get(info.get("family"))
    if wild is not None and sci not in wild:
        return True
    return bool(info.get("extinct"))


def is_gevangen(occ):
    waarden = " ".join(str(occ.get(k) or "") for k in ("establishmentMeans", "degreeOfEstablishment")).lower()
    return any(w in waarden for w in GEVANGEN_WAARDEN)


LANDNAMEN = {"netherlands", "the netherlands", "nederland", "países bajos", "paises bajos", "pays-bas", "niederlande", "paesi bassi", "holanda", "holland", "nl", "nld", "países baixos", "nizozemsko", "holandia", "alankomaat", "nederländerna", "nederlandene", "hollandia", "olanda"}


def nette_plek_deel(p):
    """Haalt postcodes en de landnaam (in welke taal ook) uit een plaatsaanduiding van iNaturalist."""
    p = re.sub(r"\b\d{4}\s?[A-Za-z]{2}\b", "", str(p or "")).strip()
    return "" if p.lower() in LANDNAMEN else p


def is_protected(meta):
    return meta["rarity"] == "Zeer Zeldzaam" or meta["scientificName"] in KWETSBAAR

# ---------------------------------------------------------------------------
# Records bouwen (compact: de website vult badge/kleur zelf in)
# ---------------------------------------------------------------------------


# Soorten die in Nederland alleen in een klein gebied wild voorkomen. Daarbuiten gaat het
# vrijwel altijd om ontsnapte of uitgezette (terrarium)dieren: die tonen we niet.
# (zuidgrens, noordgrens, westgrens, oostgrens)
WILD_GEBIED = {
    "Salamandra salamandra": (50.7, 51.0, 5.6, 6.1),   # vuursalamander: alleen Zuid-Limburg
}


def buiten_wild_gebied(sci, lat, lng):
    g = WILD_GEBIED.get(sci)
    return bool(g) and not (g[0] <= float(lat) <= g[1] and g[2] <= float(lng) <= g[3])


def make_record(rid, meta, lat, lng, place, date, protected, source, url, desc):
    rec = {
        "id": rid,
        "name": meta["name"],
        "sci": meta["scientificName"],
        "emoji": meta["emoji"],
        "size": meta["size"],
        "label": meta["sizeLabel"],
        "lat": lat,
        "lng": lng,
        "place": place,
        "seenAt": date,
        "rarity": meta["rarity"],
        "src": source,
    }
    if protected:
        rec["protected"] = True
    if url:
        rec["url"] = url
    if desc:
        rec["desc"] = desc[:500]
    return rec


def build_records(occurrences, meta, inat_ids_in_gbif):
    out = []
    protected = is_protected(meta)
    for occ in occurrences:
        if is_excluded(occ.get("scientificName")) or is_gevangen(occ):
            continue
        if str(occ.get("institutionCode", "")).lower() == "inaturalist" and occ.get("catalogNumber"):
            inat_ids_in_gbif.add(str(occ.get("catalogNumber")))
        lat, lng = occ.get("decimalLatitude"), occ.get("decimalLongitude")
        date = (occ.get("eventDate") or "")[:10]
        if lat is None or lng is None or len(date) < 10:   # alleen waarnemingen met een volledige datum
            continue
        if buiten_wild_gebied(meta["scientificName"], lat, lng):
            continue
        if protected:
            lat, lng = round(float(lat), 2), round(float(lng), 2)
            place = occ.get("municipality") or occ.get("county") or occ.get("stateProvince") or "Nederland"
        else:
            lat, lng = round(float(lat), 4), round(float(lng), 4)
            place = occ.get("locality") or occ.get("municipality") or occ.get("stateProvince") or "Nederland"
        key = occ.get("key")
        out.append(make_record(
            key, meta, lat, lng, place, date, protected, "GBIF",
            f"https://www.gbif.org/occurrence/{key}" if key else "",
            occ.get("occurrenceRemarks") or occ.get("eventRemarks") or "",
        ))
    return out


def fetch_inat_observations(tile):
    """Recente, door de community bevestigde, wilde waarnemingen in een tegel."""
    d1 = (datetime.now(timezone.utc) - timedelta(days=INAT_DAGEN)).strftime("%Y-%m-%d")
    results, page = [], 1
    while page <= 10:
        d = inat_get("observations", {
            "place_id": INAT_PLACE_NL,
            "swlat": tile["latMin"], "swlng": tile["lngMin"],
            "nelat": tile["latMax"], "nelng": tile["lngMax"],
            "iconic_taxa": "Aves,Mammalia,Reptilia,Amphibia",
            "quality_grade": "research",
            "captive": "false",
            "d1": d1,
            "order_by": "observed_on", "order": "desc",
            "locale": "nl",
            "per_page": 200, "page": page,
        })
        batch = d.get("results", [])
        results.extend(batch)
        if len(batch) < 200 or len(results) >= d.get("total_results", 0):
            break
        page += 1
    return results


def build_inat_record(obs, meta):
    coords = (obs.get("geojson") or {}).get("coordinates")
    if coords and len(coords) == 2:
        lng, lat = coords
    elif obs.get("location"):
        lat, lng = [float(x) for x in obs["location"].split(",")]
    else:
        return None
    date = (obs.get("observed_on") or "")[:10]
    if len(date) < 10 or buiten_wild_gebied(meta["scientificName"], lat, lng):
        return None
    protected = is_protected(meta) or bool(obs.get("obscured"))
    parts = [p for p in (nette_plek_deel(p) for p in str(obs.get("place_guess") or "").split(",")) if p]
    if protected:
        lat, lng = round(float(lat), 2), round(float(lng), 2)
        place = parts[-1] if parts else "Nederland"   # landnaam is al weggehaald: laatste deel = provincie of plaats
    else:
        lat, lng = round(float(lat), 4), round(float(lng), 4)
        place = ", ".join(parts[:2]) if parts else "Nederland"
    return make_record(
        f"inat-{obs.get('id')}", meta, lat, lng, place, date, protected, "iNaturalist",
        f"https://www.inaturalist.org/observations/{obs.get('id')}",
        (obs.get("description") or "").strip(),
    )


def handmatige_meldingen():
    """Handmatig ingevoerde, geverifieerde meldingen (bijv. uit BIJ12-rapportages of nieuws)."""
    wolf = {"name": "Wolf", "scientificName": "Canis lupus", "emoji": "🐺", "size": "wolf",
            "sizeLabel": "Groot roofdier (Topfauna)", "rarity": "Zeer Zeldzaam"}
    return [
        make_record("hasselt-wolf-2026-10", wolf, 52.59, 6.10, "Hasselt (Overijssel)", "2026-10-22",
                    True, "Handmatig (geverifieerd)", "",
                    "Geverifieerde melding van een wolf in de regio Hasselt / Zwarte Waterland."),
    ]

# ---------------------------------------------------------------------------
# Eén tegel verwerken
# ---------------------------------------------------------------------------


SCI_NAAR_KEY = {}   # wetenschappelijke naam -> GBIF-soortnummer (voor het landelijke aantal)


def process_tile(tile, class_keys, vaste_soorten, stats, nat_counts, opvallende_soorten=None):
    records, seen = [], set()
    meta_by_name, meta_by_key = {}, {}
    inat_ids_in_gbif = set()

    def add(recs):
        for item in recs:
            sig = f"{item['name']}_{item['lat']}_{item['lng']}_{item['seenAt']}"
            if sig not in seen:
                seen.add(sig)
                records.append(item)

    def remember(key, meta):
        meta_by_name[meta["scientificName"]] = meta
        meta_by_key[key] = meta
        SCI_NAAR_KEY[meta["scientificName"]] = key

    # Tellen per soort; lege tegel (zee/buitenland) -> overslaan
    try:
        counts = species_counts(tile, class_keys)
    except Exception as e:
        print(f"  Fout bij tellen: {e}")
        return []
    if not counts:
        return []

    # Vaste soorten
    for key, meta in vaste_soorten.items():
        remember(key, meta)
        if key not in counts:
            continue
        try:
            add(build_records(fetch_occurrences(tile, key, MAX_PER_SOORT), meta, inat_ids_in_gbif))
        except Exception as e:
            print(f"  Fout bij {meta['name']}: {e}")

    # Opvallende (bekende, mooie) soorten: max. MAX_PER_OPVALLEND per tegel, tegelijk ophalen
    opv = [(k, m) for k, m in (opvallende_soorten or {}).items() if k in counts and k not in vaste_soorten]

    def opv_ophalen(km):
        k, m = km
        try:
            return k, m, fetch_occurrences(tile, k, MAX_PER_OPVALLEND)
        except Exception as e:
            print(f"  Fout bij {m['name']}: {e}")
            return k, m, []

    with ThreadPoolExecutor(GBIF_THREADS) as pool:
        for k, m, occs in pool.map(opv_ophalen, opv):
            remember(k, m)
            n0 = len(records)
            add(build_records(occs, m, inat_ids_in_gbif))
            stats["Opvallend"] = stats.get("Opvallend", 0) + (1 if len(records) > n0 else 0)
    opv_keys = {k for k, _ in opv}

    # Automatisch: soorten die in heel Nederland weinig gezien worden
    if nat_counts:
        rare = {k: nat_counts.get(k, 0) for k in counts
                if nat_counts.get(k, 0) <= NATIONAAL_VRIJ_ZELDZAAM_MAX and k not in vaste_soorten and k not in opv_keys}
    else:  # landelijke telling mislukt: terugvallen op zeldzaamheid per tegel
        rare = {k: c for k, c in counts.items() if c <= ZELDZAAM_MAX and k not in vaste_soorten}

    def prefetch(key):  # soortinformatie + Nederlandse naam (gecachet, ook over tegels heen)
        try:
            info = species_info(key)
            sci = info.get("canonicalName") or info.get("scientificName") or ""
            if not is_excluded(sci) and info.get("rank") in (None, "SPECIES"):
                dutch_name(key, sci)
        except Exception as e:
            print(f"  Fout bij soortinfo {key}: {e}")

    with ThreadPoolExecutor(GBIF_THREADS) as pool:
        list(pool.map(prefetch, rare))

    rare_meta = {}
    for key, count in rare.items():
        try:
            info = species_info(key)
            sci = info.get("canonicalName") or info.get("scientificName") or ""
            if is_excluded(sci) or info.get("rank") not in (None, "SPECIES"):
                continue
            if key in VIS_SOORTEN:
                info["_vis"] = True
            if info.get("class") not in GELDIGE_KLASSEN and not info.get("_vis"):  # alleen gewervelde dieren
                continue
            if is_exoot(info, sci):
                stats["exoten"] += 1
                continue
            if nat_counts:
                rarity = nationale_zeldzaamheid(count)
            else:
                rarity = "Zeer Zeldzaam" if count <= ZEER_ZELDZAAM_MAX else "Zeldzaam"
            meta = classify(info)
            meta.update({"name": dutch_name(key, sci), "scientificName": sci, "rarity": rarity})
            remember(key, meta)
            rare_meta[key] = meta
        except Exception as e:
            print(f"  Fout bij soort {key}: {e}")

    # Soorten met weinig waarnemingen in deze tegel: samen in een paar verzoeken.
    # Soorten met veel waarnemingen hier: los, met maximaal MAX_PER_SOORT resultaten.
    weinig = [k for k in rare_meta if counts.get(k, 0) <= MAX_PER_SOORT]
    veel = [k for k in rare_meta if counts.get(k, 0) > MAX_PER_SOORT]
    try:
        occ_per_key = fetch_occurrences_batch(tile, weinig)
    except Exception as e:
        print(f"  Fout bij ophalen zeldzame soorten: {e}")
        occ_per_key = {}

    def los(key):
        try:
            return key, fetch_occurrences(tile, key, MAX_PER_SOORT)
        except Exception as e:
            print(f"  Fout bij soort {key}: {e}")
            return key, []

    with ThreadPoolExecutor(GBIF_THREADS) as pool:
        for key, occs in pool.map(los, veel):
            occ_per_key[key] = occs
    for key, meta in rare_meta.items():
        recs = build_records(occ_per_key.get(key, []), meta, inat_ids_in_gbif)
        if recs:
            add(recs)
            stats[meta["rarity"]] = stats.get(meta["rarity"], 0) + 1

    # iNaturalist
    try:
        inat_obs = fetch_inat_observations(tile)
    except Exception as e:
        print(f"  Fout bij iNaturalist: {e}")
        inat_obs = []
    for obs in inat_obs:
        try:
            if str(obs.get("id")) in inat_ids_in_gbif:
                continue
            taxon = obs.get("taxon") or {}
            if taxon.get("rank") not in ("species", "subspecies"):
                continue
            sci = " ".join(str(taxon.get("name", "")).split()[:2])
            if not sci or is_excluded(sci):
                continue
            meta = meta_by_name.get(sci)
            if meta is None:
                key = match_key(sci)
                if key is None:
                    continue
                meta = meta_by_key.get(key)
                if meta is None:
                    if nat_counts:
                        if nat_counts.get(key, 0) > NATIONAAL_VRIJ_ZELDZAAM_MAX:
                            continue  # algemene soort in Nederland
                    elif key in counts:
                        continue  # gewone soort in deze omgeving
                    info = species_info(key)
                    if key in VIS_SOORTEN:
                        info["_vis"] = True
                    if (info.get("class") not in GELDIGE_KLASSEN and not info.get("_vis")) or is_exoot(info, sci):
                        continue
                    common = str(taxon.get("preferred_common_name") or "").strip()
                    meta = classify(info)
                    meta.update({
                        "name": NAAM_CORRECTIES.get(sci) or (nette_naam(common) if common else dutch_name(key, sci)),
                        "scientificName": sci,
                        "rarity": nationale_zeldzaamheid(nat_counts.get(key, 0)) if nat_counts else "Zeer Zeldzaam",
                    })
                    remember(key, meta)
                    stats[meta["rarity"]] = stats.get(meta["rarity"], 0) + 1
                meta_by_name[sci] = meta
            rec = build_inat_record(obs, meta)
            if rec:
                before = len(records)
                add([rec])
                stats["iNaturalist"] += len(records) - before
        except Exception as e:
            print(f"  Fout bij iNaturalist-waarneming {obs.get('id')}: {e}")

    return records

# ---------------------------------------------------------------------------
# Foto's per soort (iNaturalist, alleen Creative Commons)
# ---------------------------------------------------------------------------

OPEN_LICENTIES = {"cc0", "cc-by", "cc-by-sa", "cc-by-nc", "cc-by-nc-sa", "cc-by-nd", "cc-by-nc-nd"}
PHOTOS_FILE = os.path.join(OUTPUT_DIR, "photos.json")


def _usable_photo(photo):
    if not photo or str(photo.get("license_code") or "").lower() not in OPEN_LICENTIES:
        return None
    url = photo.get("medium_url") or str(photo.get("url") or "").replace("/square.", "/medium.")
    if not url.startswith("https://"):
        return None
    return {
        "url": url,
        "credit": str(photo.get("attribution") or "").strip(),
        "license": str(photo.get("license_code")).upper(),
    }


def find_species_photo(sci):
    d = inat_get("taxa", {"q": sci, "per_page": 10, "locale": "nl", "is_active": "true"})
    results = d.get("results", [])
    taxon = next((t for t in results if str(t.get("name", "")).lower() == sci.lower()), None) \
        or next((t for t in results if str(t.get("matched_term", "")).lower() == sci.lower()
                 and t.get("rank") in ("species", "subspecies")), None)
    if not taxon:
        return None
    photo = _usable_photo(taxon.get("default_photo"))
    if photo:
        photo["taxon"] = taxon.get("id")
        return photo
    # Standaardfoto niet vrij te gebruiken: zoek een andere foto van deze soort
    full = inat_get(f"taxa/{taxon.get('id')}").get("results", [])
    for tp in (full[0].get("taxon_photos", []) if full else []):
        photo = _usable_photo(tp.get("photo"))
        if photo:
            photo["taxon"] = taxon.get("id")
            return photo
    return None


def update_photos(sci_names, deadline):
    try:
        with open(PHOTOS_FILE, encoding="utf-8") as f:
            photos = json.load(f)
    except Exception:
        photos = {}
    missing = sorted(n for n in sci_names if n and n not in photos)
    zonder = [n for n in sci_names if n and n in photos and not photos[n]]
    random.shuffle(zonder)
    missing += zonder[:FOTO_HERPROBEER]       # soorten zonder foto af en toe opnieuw proberen
    print(f"Foto's: {len(photos)} bekend, {len(missing)} soorten opzoeken "
          f"(waarvan {min(len(zonder), FOTO_HERPROBEER)} opnieuw)...")
    for sci in missing:
        if time.time() > deadline:
            print("  Tijdslimiet voor foto's bereikt; de rest volgt bij de volgende run.")
            break
        try:
            gevonden = find_species_photo(sci)
            if gevonden or not photos.get(sci):
                photos[sci] = gevonden  # None = geen vrije foto gevonden
        except Exception as e:
            print(f"  Geen foto voor {sci}: {e}")
    with open(PHOTOS_FILE, "w", encoding="utf-8") as f:
        json.dump(photos, f, ensure_ascii=False, indent=0)
    found = sum(1 for n in sci_names if photos.get(n))
    print(f"Foto's: {found} van {len(sci_names)} soorten hebben een foto.")

# ---------------------------------------------------------------------------
# Hoofdprogramma
# ---------------------------------------------------------------------------


def main():
    start = time.time()
    stats = {"Zeer Zeldzaam": 0, "Zeldzaam": 0, "Vrij Zeldzaam": 0, "iNaturalist": 0, "exoten": 0}
    tiles = make_tiles()

    # Diergroepen
    class_keys = []
    diag_klassen = {}
    for cls_name, fallback in DIERGROEPEN.items():
        try:
            key = match_key(cls_name, "CLASS") or fallback
        except Exception:
            key = fallback
        aantal = None
        if key:
            try:   # hoeveel waarnemingen GBIF voor deze groep in Nederland heeft (controle)
                q = dict(BASIS_FILTERS); q.update({"classKey": key, "limit": 0})
                aantal = gbif_get("occurrence/search", q).get("count")
            except Exception:
                pass
        if key and key not in class_keys:
            class_keys.append(key)
        diag_klassen[cls_name] = {"key": key, "waarnemingen_nl": aantal}
        print(f"Diergroep {cls_name}: {key} ({aantal} waarnemingen in NL)")

    # Klassen via bekende soorten (vangnet als GBIF de groepen anders noemt)
    for sci, soort in KLASSE_VIA_SOORT.items():
        try:
            k = match_key(sci)
            info = species_info(k) if k else {}
            ck, cn = info.get("classKey"), info.get("class")
            if ck and cn:
                (REPTIEL_KLASSEN if soort == "reptiel" else VISSEN_KLASSEN).add(cn)
                GELDIGE_KLASSEN.add(cn)
                if ck not in class_keys:
                    class_keys.append(ck)
                diag_klassen.setdefault(f"{cn} (via {sci})", {"key": ck})
                print(f"Klasse via {sci}: {cn} ({ck})")
        except Exception as e:
            print(f"Klasse via {sci} niet gevonden: {e}")

    # Vissen: GBIF heeft beenvissen niet (meer) als klasse. We zoeken voor een paar bekende vissen
    # de hoogste groep in hun stamboom die NIET ook boven zoogdieren of haaien staat.
    def ouders(sci):
        k = match_key(sci)
        lijst = gbif_get(f"species/{k}/parents") if k else []
        return k, (lijst if isinstance(lijst, list) else [])

    try:
        gedeeld = {o.get("key") for sci in ("Vulpes vulpes", "Raja clavata") for o in ouders(sci)[1]}
    except Exception as e:
        gedeeld = set()
        print(f"Stamboom niet opgehaald: {e}")
    for sci in ("Esox lucius", "Salmo salar", "Gasterosteus aculeatus", "Anguilla anguilla", "Acipenser sturio",
                "Gadus morhua", "Pleuronectes platessa", "Hippocampus hippocampus", "Perca fluviatilis",
                "Cyprinus carpio", "Alosa fallax", "Chelon labrosus", "Silurus glanis", "Atherina presbyter",
                "Belone belone", "Lophius piscatorius", "Zeus faber", "Cottus perifretum", "Osmerus eperlanus"):
        try:
            k, lijst = ouders(sci)
            eigen = [o for o in lijst if o.get("key") not in gedeeld]
            if not eigen and k:
                info = species_info(k)
                eigen = [{"key": info.get("orderKey"), "canonicalName": info.get("order"), "rank": "ORDER"}]
            if not eigen or not gedeeld or not eigen[0].get("key"):
                continue
            o = eigen[0]
            if o["key"] in VIS_TAXA or o["key"] in class_keys:
                continue
            q = dict(BASIS_FILTERS); q.update({"taxonKey": o["key"], "limit": 0})
            n = gbif_get("occurrence/search", q).get("count", 0)
            diag_klassen[f"{o.get('canonicalName')} (vissen via {sci}, {o.get('rank')})"] = {"key": o["key"], "waarnemingen_nl": n}
            print(f"Vissengroep via {sci}: {o.get('canonicalName')} ({o.get('rank')}) {o['key']} -> {n} waarnemingen")
            if n:
                VIS_TAXA.append(o["key"])
        except Exception as e:
            print(f"Vissengroep via {sci} niet gevonden: {e}")

    # Landelijke tellingen (één keer, voor de zeldzaamheid)
    try:
        nat_counts = national_counts(class_keys)
        verdeling = collections.Counter(
            "algemeen" if c > NATIONAAL_VRIJ_ZELDZAAM_MAX else nationale_zeldzaamheid(c) for c in nat_counts.values())
        print(f"Landelijk: {len(nat_counts)} soorten geteld -> {dict(verdeling)}")
    except Exception as e:
        print(f"Landelijke telling mislukt ({e}); zeldzaamheid wordt per tegel bepaald.")
        nat_counts = {}

    # Vaste soorten (één keer opzoeken, geldt voor alle tegels)
    vaste_soorten = {}
    for sp in ALTIJD_TONEN:
        try:
            key = match_key(sp["scientificName"])
            if not key:
                print(f"Soort niet gevonden in GBIF: {sp['scientificName']}")
                continue
            meta = classify(species_info(key))
            meta.update({k: v for k, v in sp.items() if k in ("name", "emoji", "size", "sizeLabel", "rarity")})
            meta["scientificName"] = sp["scientificName"]
            vaste_soorten[key] = meta
        except Exception as e:
            print(f"Fout bij {sp['name']}: {e}")

    # Opvallende soorten (één keer opzoeken). Landelijk zeldzaam? Dan via de gewone zeldzaamheid.
    opvallende_soorten = {}
    for sci, naam in OPVALLEND.items():
        try:
            key = match_key(sci)
            if not key or key in vaste_soorten:
                continue
            if nat_counts and nat_counts.get(key, 0) <= NATIONAAL_VRIJ_ZELDZAAM_MAX:
                continue
            info = species_info(key)
            if key in VIS_SOORTEN:
                info["_vis"] = True
            meta = classify(info)
            meta.update({"name": naam, "scientificName": sci, "rarity": "Opvallend"})
            opvallende_soorten[key] = meta
        except Exception as e:
            print(f"Fout bij opvallende soort {sci}: {e}")
    print(f"Opvallende soorten: {len(opvallende_soorten)}")

    # Tegels verwerken (met tijdsbewaking)
    per_tile = {}
    tegel_fouten = {}
    diag_tegels = {}
    deadline = start + MAX_LOOPTIJD_MIN * 60
    for i, tile in enumerate(tiles, 1):
        if time.time() > deadline:
            print(f"Tijdslimiet bereikt: tegel {tile['id']} en verder houden hun vorige gegevens.")
            break
        t0 = time.time()
        fouten_voor = FOUTEN["aantal"]
        recs = process_tile(tile, class_keys, vaste_soorten, stats, nat_counts, opvallende_soorten)
        per_tile[tile["id"]] = recs
        tegel_fouten[tile["id"]] = FOUTEN["aantal"] - fouten_voor
        print(f"[{i}/{len(tiles)}] tegel {tile['id']}: {len(recs)} waarnemingen ({time.time() - t0:.0f} s)")

    # Handmatige meldingen in de juiste tegel
    for rec in handmatige_meldingen():
        t = tile_for_point(tiles, rec["lat"], rec["lng"])
        if t and t["id"] in per_tile:
            per_tile[t["id"]].append(rec)

    # Wegschrijven
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    index_tiles, total = [], 0
    all_sci = set()
    species_index = {}  # voor de zoekfunctie op de website
    for tile in tiles:
        fname = f"tile_{tile['id']}.json"
        path = os.path.join(OUTPUT_DIR, fname)
        if tile["id"] in per_tile:          # deze run verwerkt: (over)schrijven of opruimen
            recs = per_tile[tile["id"]]
            if not recs:
                if os.path.exists(path):
                    os.remove(path)
                continue
            fout = tegel_fouten.get(tile["id"], 0)
            oud = None
            if fout and os.path.exists(path):
                try:
                    with open(path, encoding="utf-8") as f:
                        oud = json.load(f)
                except Exception:
                    oud = None
            if oud and len(recs) < 0.7 * len(oud):
                # Te veel mislukte verzoeken: liever de vorige (volledige) versie houden
                print(f"Tegel {tile['id']}: {fout} mislukte verzoeken, {len(recs)} i.p.v. {len(oud)} waarnemingen -> vorige versie gehouden.")
                recs = oud
                diag_tegels[tile["id"]] = {"fouten": fout, "gehouden": True, "aantal": len(oud)}
            else:
                recs.sort(key=lambda x: x["seenAt"], reverse=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(recs, f, ensure_ascii=False, separators=(",", ":"))
                diag_tegels[tile["id"]] = {"fouten": fout, "gehouden": False, "aantal": len(recs)}
        elif os.path.exists(path):          # niet aan de beurt gekomen: vorige versie houden
            with open(path, encoding="utf-8") as f:
                recs = json.load(f)
        else:
            continue
        all_sci.update(r.get("sci") for r in recs)
        for r in recs:
            key = r.get("sci") or r.get("name")
            sp = species_index.setdefault(key, {"name": r.get("name"), "emoji": r.get("emoji"), "tiles": {}})
            sp["tiles"][tile["id"]] = sp["tiles"].get(tile["id"], 0) + 1
        index_tiles.append({**tile, "file": fname, "count": len(recs)})
        total += len(recs)

    for sci, sp in species_index.items():     # landelijk aantal (GBIF, 2 jaar) erbij, handig om de grenzen te kiezen
        key = SCI_NAAR_KEY.get(sci)
        if key is not None and key in nat_counts:
            sp["nat"] = nat_counts[key]
    with open(os.path.join(OUTPUT_DIR, "species.json"), "w", encoding="utf-8") as f:
        json.dump(species_index, f, ensure_ascii=False, separators=(",", ":"))

    update_photos({n for n in all_sci if n}, start + FOTO_LOOPTIJD_MIN * 60)

    with open(os.path.join(OUTPUT_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump({
            "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "total": total,
            "tiles": index_tiles,
        }, f, ensure_ascii=False, indent=1)

    mins = (time.time() - start) / 60
    # Controlebestand: handig om te zien of alles goed ging (data/log.json)
    try:
        soort_per_groep = collections.Counter()
        for r in (r for recs in per_tile.values() for r in recs):
            soort_per_groep[r.get("size", "?")] += 1
        with open(os.path.join(OUTPUT_DIR, "log.json"), "w", encoding="utf-8") as f:
            json.dump({
                "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "minuten": round((time.time() - start) / 60, 1),
                "diergroepen": diag_klassen,
                "landelijk_geteld": len(nat_counts),
                "opvallende_soorten": len(opvallende_soorten),
                "mislukte_verzoeken": FOUTEN["aantal"],
                "waarnemingen_per_groep": dict(soort_per_groep),
                "tegels": diag_tegels,
                "stats": stats,
            }, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print(f"log.json niet geschreven: {e}")

    print(f"Klaar in {mins:.1f} min! {total} waarnemingen in {len(index_tiles)} tegels "
          f"({stats['Zeer Zeldzaam']} zeer zeldzame, {stats['Zeldzaam']} zeldzame en {stats['Vrij Zeldzaam']} "
          f"vrij zeldzame soort-tegelcombinaties; {stats['exoten']} keer een exoot overgeslagen; "
          f"{stats['iNaturalist']} extra via iNaturalist).")


if __name__ == "__main__":
    main()