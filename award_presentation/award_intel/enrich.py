"""
enrich.py - fills Brand and Product type from text we already have, WITHOUT inventing anything.

Sources, in order of trust:
  1. Management entry (supplement)                                   -> source "Entered",  confidence High
  2. Product type: PSC code on the solicitation / award               -> "PSC code",          High
                   FSC prefix in the title ("6515--...") or an NSN     -> "FSC in title/NSN",  High
                   keywords in our item / title                        -> "Item keywords",     Medium
                   keywords in the SAM.gov notice or award description -> "Notice/award text", Low
  3. Brand:        a known manufacturer name in our item / title       -> "Item text",         High
                   a known manufacturer in notice / award description  -> "Notice/award text", Medium
                   "Brand name: X" / "Manufacturer: X" written in text -> "Brand-name phrase", Medium
     Otherwise Brand stays "Unknown". A brand is never guessed from the product type.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------------------------
# Manufacturer dictionary: display name -> regex (word-bounded). Extend freely; keep only real brands
# whose name is not an ordinary English word (or give them a stricter pattern).
# ---------------------------------------------------------------------------------------------
_BRANDS = {
    # IT / electronics / AV
    "Dell": r"DELL(?:\s*EMC)?", "HP": r"HEWLETT[\s-]*PACKARD|HPE|HP\s+(?:LASERJET|ELITEBOOK|PROBOOK|ZBOOK|PRINTER|TONER|ENVY|PAVILION|ELITEDESK|PRODESK|Z\d)", "Lenovo": r"LENOVO", "Apple": r"APPLE\s+(?:MAC|IPAD|IPHONE|MACBOOK)|MACBOOK|IPAD",
    "Microsoft": r"MICROSOFT|SURFACE\s+PRO", "Cisco": r"CISCO", "Juniper": r"JUNIPER\s+NETWORKS|JUNIPER\s+(?:EX|SRX|MX)\d*",
    "Panasonic": r"PANASONIC|TOUGHBOOK", "Samsung": r"SAMSUNG", "Sony": r"SONY", "LG": r"LG\s+ELECTRONICS",
    "NVIDIA": r"NVIDIA", "Intel": r"INTEL\s+(?:XEON|CORE|NUC)", "AMD": r"AMD\s+(?:EPYC|RYZEN|RADEON)",
    "NetApp": r"NETAPP", "Pure Storage": r"PURE\s+STORAGE|PURE\s+FLASHARRAY", "Liqid": r"LIQID", "VMware": r"VMWARE",
    "Palo Alto Networks": r"PALO\s+ALTO\s+NETWORKS", "Fortinet": r"FORTINET|FORTIGATE", "Aruba": r"ARUBA\s+NETWORKS|ARUBA\s+(?:AP|CX)",
    "Netgear": r"NETGEAR", "Ubiquiti": r"UBIQUITI|UNIFI", "APC": r"APC\s+(?:UPS|SMART|BACK)|SCHNEIDER\s+APC", "Eaton": r"EATON",
    "Vertiv": r"VERTIV|LIEBERT", "Tripp Lite": r"TRIPP[\s-]*LITE", "Optoma": r"OPTOMA", "Epson": r"EPSON", "Canon": r"CANON",
    "Konica Minolta": r"KONICA(?:\s+MINOLTA)?", "Xerox": r"XEROX", "Brother": r"BROTHER\s+(?:PRINTER|HL|MFC|TONER)",
    "Lexmark": r"LEXMARK", "Ricoh": r"RICOH", "Zebra": r"ZEBRA\s+(?:PRINTER|TECHNOLOGIES|ZT|ZD|SCANNER)", "Honeywell": r"HONEYWELL",
    "Shure": r"SHURE", "Bose": r"BOSE", "Crestron": r"CRESTRON", "Extron": r"EXTRON", "Polycom": r"POLYCOM|POLY\s+STUDIO",
    "Logitech": r"LOGITECH", "Garmin": r"GARMIN", "Motorola": r"MOTOROLA", "L3Harris": r"L3\s*HARRIS|HARRIS\s+(?:RADIO|FALCON|AN/)",
    "Kenwood": r"KENWOOD", "Icom": r"ICOM", "FLIR": r"FLIR|TELEDYNE\s+FLIR", "Axis": r"AXIS\s+(?:CAMERA|COMMUNICATIONS)",
    "Getac": r"GETAC", "Toshiba": r"TOSHIBA", "Ushio": r"USHIO", "Ashcroft": r"ASHCROFT", "Loren Cook": r"LOREN\s+COOK",
    "Waterloo Healthcare": r"WATERLOO\s+HEALTH\w*", "Brewer": r"BREWER\s+(?:FLEX|EXAM|ACCESS)", "Smiths": r"SMITHS\s+(?:TUBULAR|DETECTION|MEDICAL)", "Barco": r"BARCO", "Glenair": r"GLENAIR", "Amphenol": r"AMPHENOL", "TE Connectivity": r"TE\s+CONNECTIVITY",
    "Keysight": r"KEYSIGHT|AGILENT", "Tektronix": r"TEKTRONIX", "Fluke": r"FLUKE", "Rohde & Schwarz": r"ROHDE\s*(?:&|AND)\s*SCHWARZ",
    "Megger": r"MEGGER", "Anritsu": r"ANRITSU", "National Instruments": r"NATIONAL\s+INSTRUMENTS",
    # industrial / mechanical
    "Grainger": r"GRAINGER", "3M": r"3M(?=\s+(?:SCOTCH|PELTOR|COMPANY|BRAND|DUST|RESPIRATOR|N95|FILTER|TAPE|ABRASIVE|SAFETY|REFLECTIVE))", "Caterpillar": r"CATERPILLAR|\bCAT\s+(?:ENGINE|GENERATOR|\d{3})", "Cummins": r"CUMMINS",
    "Kohler": r"KOHLER", "Generac": r"GENERAC", "John Deere": r"JOHN\s+DEERE|DEERE", "Kubota": r"KUBOTA", "Bobcat": r"BOBCAT",
    "JLG": r"JLG", "Genie": r"GENIE\s+(?:LIFT|BOOM|S-|Z-|GS)", "Toyota": r"TOYOTA", "Ford": r"FORD\s+(?:F-?\d|TRANSIT|EXPLORER|EXPEDITION)",
    "Chevrolet": r"CHEVROLET|CHEVY", "Polaris": r"POLARIS", "Mercury Marine": r"MERCURY\s+MARINE|MERCURY\s+OUTBOARD",
    "Yamaha": r"YAMAHA", "Honda": r"HONDA", "Ingersoll Rand": r"INGERSOLL[\s-]*RAND", "Atlas Copco": r"ATLAS\s+COPCO",
    "Sullair": r"SULLAIR", "Grundfos": r"GRUNDFOS", "Bell & Gossett": r"BELL\s*(?:&|AND)\s*GOSSETT", "Goulds": r"GOULDS",
    "Gorman-Rupp": r"GORMAN[\s-]*RUPP", "Graco": r"GRACO", "Parker": r"PARKER\s+(?:HANNIFIN|HOSE|FITTING)", "Swagelok": r"SWAGELOK",
    "Emerson": r"EMERSON", "Rosemount": r"ROSEMOUNT", "Fisher": r"FISHER\s+(?:CONTROLS|VALVE)", "Siemens": r"SIEMENS", "ABB": r"ABB",
    "Schneider Electric": r"SCHNEIDER\s+ELECTRIC|SQUARE\s+D", "Rockwell / Allen-Bradley": r"ALLEN[\s-]*BRADLEY|ROCKWELL\s+AUTOMATION",
    "General Electric": r"GENERAL\s+ELECTRIC|\bGE\s+(?:HEALTHCARE|APPLIANCES|AVIATION)", "Starline": r"STARLINE",
    "Milwaukee": r"MILWAUKEE\s+(?:TOOL|M12|M18)", "DeWalt": r"DEWALT", "Makita": r"MAKITA", "Snap-on": r"SNAP[\s-]*ON",
    "Stanley": r"STANLEY\s+(?:TOOL|BLACK)", "Klein Tools": r"KLEIN\s+TOOLS", "Jiffy Air Tool": r"JIFFY\s+AIR", "Lincoln Electric": r"LINCOLN\s+ELECTRIC",
    "Miller Electric": r"MILLER\s+(?:ELECTRIC|WELD)", "Hypertherm": r"HYPERTHERM", "Haas": r"HAAS\s+(?:CNC|VF|ST|AUTOMATION)",
    "Eriez": r"ERIEZ", "Franklin Miller": r"FRANKLIN\s+MILLER", "Space Guard": r"SPACE\s+GUARD", "Det-Tronics": r"DET[\s-]*TRONICS",
    "Keckley": r"KECKLEY", "Trane": r"TRANE", "Carrier": r"CARRIER\s+(?:HVAC|CHILLER|AIR|CORPORATION)", "Lennox": r"LENNOX",
    "Daikin": r"DAIKIN", "Mitsubishi Electric": r"MITSUBISHI\s+ELECTRIC", "York": r"YORK\s+(?:CHILLER|HVAC|INTERNATIONAL)",
    "Big Ass Fans": r"BIG\s+ASS\s+FANS", "Tennant": r"TENNANT", "Nilfisk": r"NILFISK", "Karcher": r"K[AÄ]RCHER", "Toro": r"TORO",
    "Husqvarna": r"HUSQVARNA", "Stihl": r"STIHL", "Hobart": r"HOBART", "Vulcan": r"VULCAN\s+(?:RANGE|FRYER|OVEN)", "Rational": r"RATIONAL\s+(?:OVEN|ICOMBI)",
    "Manitowoc": r"MANITOWOC", "Hoshizaki": r"HOSHIZAKI", "True Manufacturing": r"TRUE\s+(?:REFRIGERATOR|FREEZER|MANUFACTURING)",
    "Seaboss": r"SEABOSS", "Columbus McKinnon": r"COLUMBUS\s+MCKINNON|CM\s+LODESTAR", "Harrington": r"HARRINGTON\s+HOIST",
    # medical / lab
    "Stryker": r"STRYKER", "Medtronic": r"MEDTRONIC", "Philips": r"PHILIPS", "GE Healthcare": r"GE\s+HEALTHCARE", "Baxter": r"BAXTER",
    "Olympus": r"OLYMPUS", "Zeiss": r"ZEISS", "Thermo Fisher": r"THERMO\s+(?:FISHER|SCIENTIFIC)", "Hamilton Beach": r"HAMILTON\s+BEACH",
    "Welch Allyn": r"WELCH\s+ALLYN", "Hill-Rom": r"HILL[\s-]*ROM", "Midmark": r"MIDMARK", "Steris": r"STERIS", "Mindray": r"MINDRAY",
    "Masimo": r"MASIMO", "BD": r"BECTON\s+DICKINSON", "Cardinal Health": r"CARDINAL\s+HEALTH", "Sara Flex": r"SARA\s*FLEX",
    "Labconco": r"LABCONCO", "Eppendorf": r"EPPENDORF", "Mettler Toledo": r"METTLER[\s-]*TOLEDO", "Ohaus": r"OHAUS",
    # furniture / office / safety / outdoor
    "Steelcase": r"STEELCASE", "Herman Miller": r"HERMAN\s+MILLER", "HON": r"\bHON\s+(?:CHAIR|DESK|FILE)", "Knoll": r"KNOLL",
    "Lista": r"LISTA\s+(?:CABINET|DRAWER)", "Penco": r"PENCO", "Lyon": r"LYON\s+(?:LOCKER|SHELV|WORKSPACE)", "Spacesaver": r"SPACESAVER",
    "MSA": r"MSA\s+(?:SAFETY|G1|ALTAIR)", "Scott Safety": r"SCOTT\s+(?:SAFETY|AV-|SCBA)", "Drager": r"DR[AÄ]GER", "Ansell": r"ANSELL",
    "Streamlight": r"STREAMLIGHT", "Surefire": r"SUREFIRE", "Pelican": r"PELICAN\s+(?:CASE|\d{4})", "Oakley": r"OAKLEY",
    "Peltor": r"PELTOR", "Ops-Core": r"OPS[\s-]*CORE", "Crye": r"CRYE\s+PRECISION", "Rogue": r"ROGUE\s+(?:FITNESS|RACK)",
    "Life Fitness": r"LIFE\s+FITNESS", "Precor": r"PRECOR", "Concept2": r"CONCEPT\s*2", "Technogym": r"TECHNOGYM",
}
from award_intel.brands_extra import BRANDS_EXTRA, PRODUCT_LINES  # noqa: E402

for _n, _rx in BRANDS_EXTRA.items():
    _BRANDS.setdefault(_n, _rx)
_BRANDS_UPPER = {n.upper() for n in _BRANDS}
_LINE_RX = [(re.compile(r"(?<![A-Z0-9])(?:" + rx + r")(?![A-Z0-9])"), name) for rx, name in PRODUCT_LINES.items() if name]
_BRAND_RX = [(name, re.compile(r"(?<![A-Z0-9])(?:" + rx + r")(?![A-Z0-9])")) for name, rx in _BRANDS.items()]
_PHRASE = re.compile(r"(?:BRAND[\s-]*NAME(?:\s+ONLY)?(?:\s+OR\s+EQUAL)?|MANUFACTURER|MFR|MFG|OEM)\s*([:\"\u201c]?)\s*"
                     r"([A-Z][A-Z0-9&\.\-]{2,})")
_STOP = {"OR", "EQUAL", "ONLY", "RFQ", "REQUIREMENT", "REQUIREMENTS", "JUSTIFICATION", "PRODUCT", "PRODUCTS", "ITEM", "ITEMS",
         "PARTS", "PART", "SPECIFIC", "THE", "AND", "FOR", "NOT", "NAME", "SOLE", "SOURCE", "SET", "ASIDE", "TOTAL", "SMALL",
         "BUSINESS", "PURCHASE", "PROCUREMENT", "EQUIPMENT", "SUPPLIES", "SERVICE", "SERVICES", "NEW", "WITH", "ITS", "MUST",
         "BE", "IS", "ARE", "TO", "OF", "IN", "ON", "NOTICE", "SOLICITATION", "PARTS.", "N/A", "NONE", "UNKNOWN", "SPARE",
         "REPLACEMENT", "COMPATIBLE", "AUTHORIZED", "DISTRIBUTOR", "RESELLER", "QUOTE", "QUOTES", "BRAND", "MANUFACTURER"}

# ---------------------------------------------------------------------------------------------
# Product type keywords -> category (same names as the PSC/FSG groups in master.py)
# ---------------------------------------------------------------------------------------------
_PRODUCT_KEYWORDS = [
    ("IT services", r"SOFTWARE\s+(?:SUPPORT|MAINTENANCE|SUBSCRIPTION)|LICENSES?|SUBSCRIPTIONS?|SAAS|CLOUD\s+SERVICE"),
    ("IT equipment & software", r"LAPTOPS?|NOTEBOOKS?\s+COMPUTER|DESKTOPS?|WORKSTATIONS?|SERVERS?|COMPUTERS?|TABLETS?|MONITORS?\s+(?:LCD|LED|\d)|"
                                r"NETWORK|SWITCH(?:ES)?\s+(?:NETWORK|ETHERNET|CISCO)|ROUTERS?|FIREWALLS?|STORAGE\s+(?:ARRAY|SYSTEM)|NAS\b|SAN\b|"
                                r"HARD\s+DRIVES?|SSD|BOX\s+PCS?|THIN\s+CLIENTS?|DOCKING|KEYBOARDS?|SOFTWARE|BARCODE\s+SCANNERS?"),
    ("Office machines", r"PRINTERS?|TONER|COPIERS?|SHREDDERS?(?!.*QUAD)|LAMINAT\w*|PROJECTORS?|SCANNERS?|MAILERS?"),
    ("Communication & detection equipment", r"RADIOS?|ANTENNA|HEADSETS?|TRANSCEIVER|INTERCOM|LAND\s+MOBILE|SATCOM|RF\s+AMPLIFIER|"
                                            r"AMPLIFIERS?|CELL\s+PHONE|BOOSTER|WIRELESS|MICROPHONES?|SPEAKERS?|AUDIO|VIDEO\s+WALL|"
                                            r"SURVEILLANCE|RADAR|SONAR|DETECTOR|NIGHT\s+VISION|THERMAL\s+IMAG\w*"),
    ("Photographic equipment", r"CAMERAS?|CAMCORDERS?|PHOTOGRAPHIC|LENS(?:ES)?|TRIPODS?"),
    ("Medical & dental supplies", r"MEDICAL|CLINICAL\w*|SURGICAL|ULTRASOUND|OPHTHALM\w*|DENTAL|PATIENT|HOSPITAL\s+BED|STRETCHER|"
                                  r"WHEELCHAIR|DEFIBRILLATOR|INFUSION|ENDOSCOP\w*|X-?RAY|EXAM\s+(?:TABLE|CHAIR)|PROCEDURE\s+CHAIRS?|VETERINARY"),
    ("Instruments & lab equipment", r"LAB(?:ORATORY)?\s|MICROSCOPE|CENTRIFUGE|SPECTROMETER|OSCILLOSCOPE|ANALYZERS?|TESTERS?|"
                                    r"TEST\s+(?:KIT|SET|EQUIPMENT)|METERS?\b|GAUGES?|SENSORS?|TRANSMITTERS?|CALIBRAT\w*|SCALES?\b|"
                                    r"BIO\s*SAFETY\s+CABINETS?|FUME\s+HOOD|INCUBATOR|MONITORING|SHAKER\s+TABLE|WEATHER\s+STATION"),
    ("Refrigeration & HVAC", r"HVAC|A/C\b|AIR\s+CONDITION\w*|CHILLERS?|HEAT\s+PUMP|FURNACE|BOILER|REFRIGERAT\w*|FREEZER|ICE\s+MACHINE|"
                             r"DEHUMIDIF\w*|HUMIDIF\w*|AIR\s+HANDLER|HEATERS?|FANS?\b|VENTILAT\w*|EVAPORATIVE\s+COOLER|CONDENSER"),
    ("Electric wire & power distribution", r"GENERATORS?|UPS\b|UNINTERRUPTIBLE|TRANSFORMERS?|SWITCHGEAR|PANELBOARD|BUSWAY|"
                                           r"CIRCUIT\s+BREAKER|TRANSFER\s+SWITCH|POWER\s+(?:SUPPLY|DISTRIBUTION|CABLE)|CABLES?|WIRE\b|"
                                           r"FREQUENCY\s+CONVERTER|BATTER(?:Y|IES)|CHARGERS?|SOLAR|INVERTER"),
    ("Lighting & lamps", r"LIGHT(?:S|ING)?\b|LAMPS?|LED\s+(?:FIXTURE|BULB)|FLASH\s*LIGHT|LUMINAIRE|FLOODLIGHT"),
    ("Pumps & compressors", r"PUMPS?|COMPRESSORS?|BLOWERS?"),
    ("Valves", r"VALVES?"),
    ("Pipe, hose & fittings", r"HOSE|PIPE|PIPING|FITTINGS?|COUPLING|TUBING"),
    ("Materials handling equipment", r"FORKLIFT|HOIST|WINCH|CRANE|PALLET\s+JACK|CONVEYOR|BOOM\s+LIFT|AERIAL\s+LIFT|SCISSOR\s+LIFT|"
                                     r"LIFT\s+TRUCK|TELEHANDLER|TELESCOPIC|DOLLY|HAND\s+TRUCK|SHELVING|RACKING|LCRTF"),
    ("Vehicles & trailers", r"VEHICLES?|TRUCKS?|TRAILERS?|UTV|ATV|TRACTOR(?!\s+MOWER)|BUS(?:ES)?\b|SUV|VAN\b|PICKUP|AMBULANCE|GOLF\s+CART"),
    ("Tires & tubes", r"TIRES?|TYRES?"),
    ("Engines & turbines", r"ENGINES?|OUTBOARD|TURBINE|MOTORS?\b"),
    ("Ship & marine equipment", r"MARINE|BOAT|VESSEL|OUTBOARD|DAVIT|ANCHOR|BUOY|DOCK"),
    ("Aircraft components", r"AIRCRAFT|AVIONIC\w*|HELICOPTER|ROTOR|PROPELLER|PARAGLID\w*|UAV|DRONE|UAS\b"),
    ("Construction & mining equipment", r"EXCAVATOR|BACKHOE|LOADER|BULLDOZER|SKID\s+STEER|COMPACTOR|GRADER|DUMP\s+TRUCK"),
    ("Agricultural machinery", r"MOWERS?|SPRAYER|TILLER|SEEDER|HARVEST\w*|ORCHARD"),
    ("Metalworking machinery", r"LATHE|CNC|MILLING|PLASMA\s+CUTTER|WELDER|WELDING|PRESS\s+BRAKE|GRINDING\s+MACHINE|LASER\s+CLEAN"),
    ("Special industry machinery", r"SEPARATOR|SHREDDER|MIXER|EXTRUDER|PRINTING\s+PRESS|INDUSTRIAL\s+MACHINE|HYDRAULIC\s+ASSEMBLY"),
    ("Hand tools", r"TOOLS?\b|TOOL\s+(?:BOX|KIT|SET)|DRILLS?|WRENCH|SOCKET|SCREWDRIVER|PLIERS|SAWS?\b"),
    ("Furniture", r"FURNITURE|CHAIRS?|DESKS?|TABLES?(?!.*SHAKER)|CABINETS?|LOCKERS?|BOOKCASE|SHELVES|MATTRESS|BEDS?\b|SOFA|SEATING|WHITEBOARD"),
    ("Food service equipment", r"KITCHEN|OVEN|FRYER|GRIDDLE|DISHWASHER|POT\s+WASHER|STEAMER|FOOD\s+SERVICE|WATER\s+BOTTLE\s+STATION"),
    ("Cleaning equipment & supplies", r"VACUUM|SCRUBBER|PRESSURE\s+WASHER|FLOOR\s+(?:MACHINE|CLEANER)|JANITORIAL|CLEANING|SWEEPER|MOP"),
    ("Recreational & athletic equipment", r"TREADMILL|FITNESS|EXERCISE|GYM|WEIGHTS?|MATS?\b|WRESTLING|SPORTS?|ATHLETIC|VIBRATION\s+PLATE|"
                                          r"SKI|SNOWBOARD|BAND\s+EQUIPMENT|MUSICAL"),
    ("Clothing & individual equipment", r"UNIFORMS?|CLOTHING|GLOVES?|BOOTS?|JACKETS?|HELMETS?|BODY\s+ARMOR|VEST|TACTICAL\s+GEAR|"
                                        r"TRAINING\s+GEAR|BACKPACK|PROTECTIVE\s+EQUIPMENT|PPE\b"),
    ("Textiles, tents & flags", r"TENTS?|SHELTERS?\b|TARPS?|FLAGS?|NETTING|CANVAS|PARACHUTE"),
    ("Fire, rescue & safety equipment", r"FIRE\s+(?:FIGHT\w*|EXTINGUISH\w*|TRUCK|SUPPRESSION|ALARM)|DELUGE|RESCUE|SCBA|HAZMAT|SPILL|"
                                        r"SAFETY\s+(?:EQUIPMENT|SHOWER)|EYEWASH|GAS\s+DETECT\w*"),
    ("Alarm & security systems", r"ALARM|ACCESS\s+CONTROL|SECURITY\s+SYSTEM|INTRUSION|CCTV|BADGE|TURNSTILE|X-?RAY\s+SCANNER|GUARDING\s+SYSTEM"),
    ("Lumber & millwork", r"LUMBER|PLYWOOD|TIMBER|CEDAR|MILLWORK"),
    ("Construction materials", r"GRAVEL|AGGREGATE|CONCRETE|ASPHALT|CEMENT|REBAR|DRYWALL|ROOFING|INSULATION|GUTTERS?|FORMS?\b"),
    ("Prefab structures", r"MODULAR\s+BUILDING|STORAGE\s+BUILDINGS?|SHED|CONTAINER(?:S)?\s+(?:OFFICE|STORAGE)|SCAFFOLD|BATHROOM\s+TRAILER|SHELTER\s+SYSTEM"),
    ("Chemicals", r"CHEMICALS?|GLYCOL|SOLVENT|REAGENT|SEALANT|ADHESIVE|LUBRICANT|ABSORBENT|DEICER"),
    ("Fuels & lubricants", r"FUEL|DIESEL|GASOLINE|PROPANE|OIL\b|GREASE"),
    ("Brushes, paints & adhesives", r"PAINTS?\b|COATING|PRIMER|BRUSH"),
    ("Hardware & abrasives", r"ABRASIVE|GRIT|FASTENERS?|BOLTS?|SCREWS?|NUTS?\b|HARDWARE|HINGE|LOCKS?\b"),
    ("Metal bars & sheets", r"ALLOY\s+BAR|STEEL\s+(?:PLATE|SHEET|BAR)|ALUMINUM\s+(?:SHEET|PLATE|BAR|COMPONENTS)|NICKEL|TITANIUM|METAL\s+STOCK"),
    ("Containers & packaging", r"BOXES?\b|CONTAINERS?|CRATES?|PACKAGING|BINS?\b|DRUMS?\b|CASES?\b"),
    ("Food", r"FOOD|MEALS?|BEVERAGE|WATER\s+BOTTLED|SNACK|RATIONS?"),
    ("Toiletries", r"TOILETR\w*|SOAP|SHAMPOO|HYGIENE"),
    ("Books & maps", r"BOOKS?\b|MAPS?\b|PUBLICATIONS|MANUALS?"),
    ("Training aids", r"TRAINING\s+(?:SYSTEM|SIMULATOR|AID|DEVICE)|SIMULATOR|MANNEQUIN|MANIKIN|TARGETS?\b"),
    ("Maintenance & repair", r"REPAIR|MAINTENANCE|OVERHAUL|SERVICING"),
    ("Lease / rental of equipment", r"LEASE|RENTAL|RENT\b"),
    ("Construction", r"CONSTRUCTION|RENOVAT\w*|PAINTING|INSTALLATION\s+OF|DEMOLITION|PAVING"),
]
_PRODUCT_RX = [(cat, re.compile(r"(?<![A-Z0-9])(?:" + rx + r")(?:S|ES)?(?![A-Z])")) for cat, rx in _PRODUCT_KEYWORDS]
_FSC_PREFIX = re.compile(r"^\s*(\d{2})\d{2}\s*-{1,2}|^\s*([A-Z])\d{0,3}\s*--")
_NSN = re.compile(r"(?<!\d)(\d{2})\d{2}[-\s]?\d{2}[-\s]?\d{3}[-\s]?\d{4}(?!\d)")


def _up(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").upper())


def find_brand(text: str) -> str:
    t = _up(text)
    if not t:
        return ""
    hits = [(m.start(), name) for name, rx in _BRAND_RX for m in [rx.search(t)] if m]
    if hits:
        return sorted(hits)[0][1]                    # the first brand named in the text
    return ""


def find_brand_phrase(text: str) -> str:
    """'MANUFACTURER: ACME', 'BRAND NAME OR EQUAL: ECHO', 'BRAND NAME ASHCROFT ... ASHCROFT MODEL' -> the brand word.
    Without a colon/quote the word must be repeated in the text or followed by MODEL / P/N, and never be a product word."""
    t = _up(text)
    for m in _PHRASE.finditer(t):
        w = m.group(2).strip(".,;:()[]\"'-")
        if not w or w in _STOP or len(w) < 3 or w.startswith("ONLY") or find_product(w):
            continue
        marked = m.group(1) != ""
        after = t[m.end(2):m.end(2) + 12]
        repeated = len(re.findall(r"(?<![A-Z0-9])" + re.escape(w) + r"(?![A-Z0-9])", t)) >= 2
        if marked or repeated or re.match(r"\s*(?:MODEL|P/N|PART\s+(?:NO|NUMBER)|#)", after):
            return w.title()
    return ""


def find_product_line(text: str) -> str:
    """'MultiRAE' -> Honeywell, 'AN/PRC-117G' -> L3Harris, 'RTV-X' -> Kubota: a product line names its maker."""
    t = _up(text)
    hits = [(m.start(), name) for rx, name in _LINE_RX for m in [rx.search(t)] if m]
    return sorted(hits)[0][1] if hits else ""


_EQUAL = re.compile(r"(?:BRAND[\s-]*NAME(?:\s+(?:ONLY|OEM))?|OR\s+EQUAL|NO\s+(?:EQUAL|SUBSTITUT)|SOLE[\s-]*SOURCE|OEM)")


def find_brand_or_equal(text: str, common: frozenset = frozenset()) -> str:
    """Item says 'brand name' / 'or equal' / 'OEM': the first proper name in it that is not a product or common word.
    'CB34B ROLLER or Equal' gives nothing; 'Dredge Goetz Pipe Floats brand name' gives Goetz. Source: Inferred."""
    t = _up(text)
    if not _EQUAL.search(t):
        return ""
    t = re.sub(r"(?:USCGC|CGC|USNS|USS)\s+[A-Z]+(?:\s+[A-Z]+)?", " ", t)       # ship names are not brands
    t = re.sub(r"\b\d{4}--\S*", " ", t)
    q = re.search(r"[\"\u201c]([A-Z][A-Z0-9&.,' -]{2,40})[\"\u201d]", t)
    if q and "EQUAL" not in q.group(1):
        w = q.group(1).split(",")[0].strip()
        w = re.sub(r"\b(?:INC|LLC|CORP|CORPORATION|CO|COMPANY|LTD)\.?$", "", w).strip()
        if w and not find_product(w):
            return w.title()
    for w in re.findall(r"[A-Z0-9][A-Z0-9&'-]{2,}", t):
        if not re.search(r"[A-Z]", w) or w.endswith("-BRAND"):
            continue
        if w in _STOP or w in _COMMON or w in common or find_product(w) or len(w) < 4:
            continue
        return w.title()
    return ""


_COMMON = set("""BRAND NAME ONLY EQUAL OEM SOLE SOURCE NO SUBSTITUTE SUBSTITUTES EQUIVALENT EQUIVALENTS FOR WITH AND THE NEW
USED PURCHASE PROCUREMENT SUPPLY SUPPLIES DELIVERY INSTALL INSTALLATION SERVICE SERVICES REPAIR REPLACEMENT PARTS PART KIT KITS
SYSTEM SYSTEMS UNIT UNITS EQUIPMENT MATERIAL MATERIALS ASSEMBLY ACCESSORIES ACCESSORY COMBINED SYNOPSIS SOLICITATION RFQ RFP
NOTICE AMENDMENT ANNUAL FISCAL YEAR TYPE MODEL SERIES HEAVY DUTY LARGE SMALL MEDIUM PORTABLE ELECTRIC ELECTRICAL DIGITAL MANUAL
AUTOMATIC INDUSTRIAL COMMERCIAL MILITARY TACTICAL FEDERAL NATIONAL FOREST PARK SERVICE ARMY NAVY AIR FORCE BASE CENTER VAMC
DEPARTMENT OFFICE STATION DISTRICT REGION STATE COUNTY CITY NORTH SOUTH EAST WEST UPPER LOWER BLACK WHITE GREEN BLUE RED
STEEL ALUMINUM PLASTIC WOOD CONCRETE RUBBER GLASS DIESEL GAS GASOLINE HYDRAULIC PNEUMATIC SOLAR MOBILE TRAILER TRUCK VEHICLE
VEHICLES CART CARTS TABLE TABLES CHAIR CHAIRS DESK DESKS CABINET CABINETS RACK RACKS BOX BOXES CASE CASES BAG BAGS MACHINE
MACHINES TOOL TOOLS LIGHT LIGHTS LIGHTING POWER WATER FUEL OIL AIR FIRE SAFETY SECURITY TRAINING MEDICAL DENTAL LAB LABORATORY
ITEMS ITEM QUANTITY EACH LOT DAYS WEEKS MONTHS SET SETS PAIR PAIRS CLIN SUBCLIN USCG USFS USGS NOAA NASA NPS BLM BOR USACE
DOD DLA GSA VA IHS DHS CBP FEMA ICE TSA USDA DOE DOI DOT FAA EPA HHS NIH CDC FDA TANK TANKS BARCODE BLASTING CRASH COMM
TECHNOLOGY TECHNOLOGIES SUPPLY DEPOSITION ALUMINA WIPERS KIT-BRAND REPLICA CAVHS PRINTING MAKERS HEIGHT FUSED ENGINEERING
LENGTH WIDTH WINDOW WINDOWS MARINE GARNET ZIRCONIA DUPLEX STRAINERS FLEXIBLE CONNECTOR CONNECTORS SOFTWARE LAPTOPS PAYLOAD
OSCILLATORS LATHE CONVENTIONAL STORAGE SERVER SERVERS EVALUATION FRAMES COVERS PANEL FLAT PRINTED SELF-STANDING CGC USCGC
MODELING STATIC DISPLAYS MODELS SPECIFIC BNO SCANNER SCANNERS RADIOMETER RADIOMETERS REQUIREMENT SPECIFIC GRIT MINI SPRAY DRYER
DETECTOR DETECTORS ANALYZER ANALYZERS MIXER MIXERS PRINTER PRINTERS CAMERA CAMERAS IMAGING INSECT HANDHELD TABLETOP COTTON
VALVE VALVES HEATER HEATERS BARRIER BARRIERS UNMANNED AIRCRAFT LIDAR DETECTION RANGING SMALL LARGE TWO THREE FOUR FIVE""".split())


_MODEL = re.compile(r"(?<![A-Z0-9])([A-Z][A-Z&\-]{2,}(?:\s+[A-Z][A-Z&\-]{2,})?)\s+(?:MODEL|MOD\.|P/N|PN[:#]|PART\s+(?:NO|NUMBER|#))")


def find_brand_model(text: str) -> str:
    """'ASHCROFT MODEL 1279' / 'PELCO P/N 123' -> the maker named right before a model or part number."""
    for m in _MODEL.finditer(_up(text)):
        words = [w for w in m.group(1).split() if w not in _STOP and w not in _COMMON and not find_product(w)]
        if words and len(words[-1]) >= 3:
            return words[-1].title()
    return ""


_NAICS_PRODUCT = [("3341", "IT equipment & software"), ("3342", "Communication & detection equipment"),
                  ("3343", "Communication & detection equipment"), ("3344", "Electrical & electronic components"),
                  ("3345", "Instruments & lab equipment"), ("3335", "Metalworking machinery"), ("3336", "Engines & turbines"),
                  ("3339", "Pumps & compressors"), ("3331", "Construction & mining equipment"), ("3332", "Special industry machinery"),
                  ("3334", "Refrigeration & HVAC"), ("3351", "Lighting & lamps"), ("3352", "Household furnishings"),
                  ("3353", "Electric wire & power distribution"), ("3359", "Electrical & electronic components"),
                  ("3361", "Vehicles & trailers"), ("3362", "Vehicles & trailers"), ("3363", "Vehicle components"),
                  ("3364", "Aircraft components"), ("3366", "Ship & marine equipment"), ("3369", "Vehicles & trailers"),
                  ("337", "Furniture"), ("3391", "Medical & dental supplies"), ("3399", "Miscellaneous"), ("332", "Hardware & abrasives"),
                  ("331", "Metal bars & sheets"), ("325", "Chemicals"), ("326", "Containers & packaging"), ("327", "Construction materials"),
                  ("321", "Lumber & millwork"), ("322", "Containers & packaging"), ("323", "Books & maps"), ("324", "Fuels & lubricants"),
                  ("315", "Clothing & individual equipment"), ("316", "Clothing & individual equipment"), ("313", "Textiles, tents & flags"),
                  ("314", "Textiles, tents & flags"), ("311", "Food"), ("312", "Food"), ("42343", "IT equipment & software"),
                  ("42345", "Medical & dental supplies"), ("42342", "Office machines"), ("42341", "Photographic equipment"),
                  ("42344", "Food service equipment"), ("42346", "Instruments & lab equipment"), ("42349", "Instruments & lab equipment"),
                  ("4232", "Furniture"), ("4233", "Construction materials"), ("4235", "Metal bars & sheets"),
                  ("4236", "Electrical & electronic components"), ("4237", "Plumbing & heating"), ("42383", "Materials handling equipment"),
                  ("42381", "Construction & mining equipment"), ("42382", "Agricultural machinery"), ("4238", "Special industry machinery"),
                  ("4239", "Miscellaneous"), ("4241", "Office supplies"), ("4243", "Clothing & individual equipment"), ("4244", "Food"),
                  ("4246", "Chemicals"), ("4247", "Fuels & lubricants"), ("4249", "Miscellaneous"), ("4231", "Vehicle components"),
                  ("5112", "IT services"), ("5132", "IT services"), ("5182", "IT services"), ("5415", "IT services"),
                  ("5413", "Architect & engineering"), ("5416", "Professional & admin support"), ("541", "Professional & admin support"),
                  ("5617", "Utilities & housekeeping"), ("562", "Utilities & housekeeping"), ("561", "Professional & admin support"),
                  ("8113", "Maintenance & repair"), ("811", "Maintenance & repair"), ("532", "Lease / rental of equipment"),
                  ("23", "Construction"), ("611", "Education & training"), ("48", "Transportation & travel"),
                  ("49", "Transportation & travel"), ("62", "Medical services")]


def product_from_naics(code) -> str:
    c = str(code or "").strip()
    if not c[:2].isdigit():
        return ""
    for pre, cat in sorted(_NAICS_PRODUCT, key=lambda x: -len(x[0])):
        if c.startswith(pre):
            return cat
    return ""


def find_product(text: str) -> str:
    t = _up(text)
    if not t:
        return ""
    best = None
    for cat, rx in _PRODUCT_RX:
        m = rx.search(t)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), cat)
    return best[1] if best else ""


def fsc_from_text(text: str) -> str:
    """'6515--Barcode scanners' -> '65'; 'Z--MN-MORRIS ...' -> 'Z'; NSN 5140011543869 -> '51'."""
    t = _up(text)
    m = _FSC_PREFIX.match(t)
    if m:
        return m.group(1) or m.group(2)
    n = _NSN.search(t)
    return n.group(1) if n else ""


def derive(m: pd.DataFrame, entered_brand: pd.Series, entered_type: pd.Series,
           notice_text: pd.Series, award_text: pd.Series, product_from_psc) -> pd.DataFrame:
    """Returns brand / product_type with *_source and *_confidence for every row of m."""
    item = (m["item"].fillna("").astype(str) + " | " + m["title"].fillna("").astype(str))
    other = notice_text.fillna("").astype(str) + " | " + award_text.fillna("").astype(str)
    out = pd.DataFrame(index=m.index)

    # ---- product type ----
    et = entered_type.fillna("").astype(str).str.strip()
    psc = m["psc"].map(product_from_psc)
    fsc = item.map(fsc_from_text).map(lambda c: product_from_psc(c + "00") if c and c.isdigit() else product_from_psc(c) if c else "")
    kw_item = item.map(find_product)
    kw_other = other.map(find_product)
    nai = m["naics"].map(product_from_naics)
    order = [(et, "Entered", "High"), (psc, "PSC code", "High"), (fsc, "FSC in title/NSN", "High"),
             (kw_item, "Item keywords", "Medium"), (kw_other, "Notice/award text", "Low"), (nai, "NAICS code", "Low")]
    val = pd.Series("", index=m.index)
    src = pd.Series("", index=m.index)
    conf = pd.Series("", index=m.index)
    for s, label, c in order:
        take = val.eq("") & s.fillna("").ne("")
        val[take], src[take], conf[take] = s[take], label, c
    rest = val.eq("")
    # never leave it blank: fall back to the NAICS code, else the first words of the item itself
    code = m["naics"].fillna("").astype(str).str.extract(r"(\d{4,6})")[0].fillna("") if "naics" in m else pd.Series("", index=m.index)
    words = item.str.split("|").str[0].str.replace(r"[^A-Za-z &/-]", " ", regex=True).str.split().str[:4].str.join(" ").str.title()
    fb = np.where(code.ne(""), "Supplies & equipment (NAICS " + code + ")",
                  np.where(words.str.len() >= 4, words, "General supplies & equipment"))
    val[rest] = pd.Series(fb, index=m.index)[rest]
    src[rest] = np.where(code[rest].ne(""), "NAICS code (no PSC/keyword match)", "Item wording")
    conf[rest] = "Low"
    ptype = val.copy()
    out["product_type"] = val
    out["product_type_source"] = src
    out["product_type_confidence"] = conf

    # ---- brand ----
    b_item = item.map(find_brand)
    b_other = other.map(find_brand)
    b_phrase = (item + " | " + other).map(find_brand_phrase)
    b_model = (item + " | " + other).map(find_brand_model)
    b_line_item = item.map(find_product_line)
    b_line_other = other.map(find_product_line)
    # words used in 3+ different items of this company are ordinary words, never a brand guess
    toks = item.str.upper().str.findall(r"[A-Z][A-Z&'-]{3,}").map(set)
    freq = pd.Series([w for ts in toks for w in ts]).value_counts() if len(toks) else pd.Series(dtype=int)
    common = frozenset(freq[freq >= 3].index) - set(_BRANDS_UPPER)
    b_equal = item.map(lambda t: find_brand_or_equal(t, common))
    # a lost bid won by a maker (winner's name is a known brand): the buy was most likely for that maker's product
    win = m["winning_company"].fillna("").astype(str) if "winning_company" in m else pd.Series("", index=m.index)
    b_winner = win.map(find_brand).where(m["lost"] if "lost" in m else False, "")
    eb = entered_brand.fillna("").astype(str).str.strip()
    has_other = other.str.replace("|", "", regex=False).str.strip().ne("")
    steps = [(eb, "Entered", "High"), (b_item, "Item text", "High"), (b_line_item, "Product line in item", "High"),
             (b_other, "Notice/award text", "Medium"), (b_line_other, "Product line in notice/award", "Medium"),
             (b_phrase, "Brand-name phrase", "Medium"), (b_model, "Maker before model/part #", "Medium"),
             (b_equal, "Inferred: proper name in a brand-name / or-equal item", "Low"),
             (b_winner, "Inferred: winner is the maker", "Low")]
    val, src, conf = (pd.Series("", index=m.index) for _ in range(3))
    for s_, label, c in steps:
        take = val.eq("") & s_.fillna("").ne("")
        val[take], src[take], conf[take] = s_[take], label, c
    # Nothing names a maker: that is itself the answer - the buy is generic / no brand specified.
    none = val.eq("")
    # label it by what was bought, so the slides always say something meaningful
    val[none] = "Generic – " + ptype[none].astype(str)
    src[none] = np.where(has_other[none], "No maker named in item + notice/award text (commodity buy)",
                         "No maker named in item text (commodity buy)")
    conf[none] = np.where(has_other[none], "High", "Medium")
    out["brand"], out["brand_source"], out["brand_confidence"] = val, src, conf

    return out


def is_generic_brand(b) -> bool:
    b = str(b or "")
    return b == "" or b.startswith("Generic") or b in ("No brand specified", "Unknown", "nan", "None")
