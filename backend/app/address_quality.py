"""Derive address-quality reason codes without retaining the street address."""
import re
import unicodedata

CITIES = {
    "karachi": ("karachi", "کراچی"),
    "lahore": ("lahore", "لاہور"),
    "islamabad": ("islamabad", "اسلام آباد", "اسلاماباد"),
    "rawalpindi": ("rawalpindi", "راولپنڈی", "راول پنڈی", "pindi"),
    "faisalabad": ("faisalabad", "فیصل آباد", "فیصلاباد"),
    "multan": ("multan", "ملتان"),
    "peshawar": ("peshawar", "پشاور"),
    "quetta": ("quetta", "کوئٹہ", "کوئیٹہ"),
    "sialkot": ("sialkot", "سیالکوٹ"),
    "hyderabad": ("hyderabad", "حیدرآباد", "حیدر آباد"),
    "gujranwala": ("gujranwala", "گوجرانوالہ", "گوجرانوالا"),
    "sukkur": ("sukkur", "سکھر"),
    "bahawalpur": ("bahawalpur", "بہاولپور", "بہاول پور"),
    "sargodha": ("sargodha", "سرگودھا"),
}
CITY_BY_ALIAS = {alias: city for city, aliases in CITIES.items() for alias in aliases}
ID_WORD = re.compile(r"\b(?:house|home|flat|plot|shop|street|st|gali|makaan|makan|ghar|"
                     r"مکان|گھر|فلیٹ|پلاٹ|دکان|گلی|سٹریٹ|اسٹریٹ)\s+(?:no\.?\s+|number\s+|نمبر\s+)?"
                     r"#?\s*(?:[a-z]?\d+[a-z]?|[a-z](?=\s*[-/]))\b")
NUMBER_AND_STREET = re.compile(r"(?<!\w)\d+[a-z]?\s+[\w ]{2,35}\b(?:road|lane|street|avenue|گلی|روڈ)\b")
LANDMARK = re.compile(r"\b(?:near|opposite|behind|next to|by|qareeb|samne|paas|masjid|"
                      r"mosque|hospital|school|landmark|قریب|سامنے|پاس|مسجد|ہسپتال|اسکول)\b")
REASONS = {
    "too_short": "Address is too short",
    "missing_identifier": "House or street identifier is missing",
    "landmark_only": "Address relies on a landmark",
    "city_mismatch": "City in the address differs from the order city",
    "city_misspelling": "City in the address may be misspelled",
    "missing_address": "Street address is blank",
    "missing_city": "Shipping city is blank",
    "placeholder_address": "Street address uses placeholder text",
    "city_only": "Street address repeats the delivery city",
}
CLARIFICATION = "Please confirm your delivery city and share your house or flat number, street and area."
PLACEHOLDER = re.compile(r"(?:n[ /.-]*a|none|unknown|test(?: address)?|dummy(?: address)?|asdf+|x{3,}|[-. ]+)")


def normalized(text):
    text = unicodedata.normalize("NFKC", str(text or "")).casefold().translate(str.maketrans("يك", "یک"))
    return " ".join("".join(char for char in text if not unicodedata.combining(char)).split())


def city_key(city):
    text = normalized(city)
    return CITY_BY_ALIAS.get(text, text)


def _one_edit(left, right):
    if len(left) == len(right):
        differing = [i for i, (a, b) in enumerate(zip(left, right)) if a != b]
        return len(differing) == 1 or (len(differing) == 2 and differing[1] == differing[0] + 1
                                        and left[differing[0]:differing[1]+1] ==
                                        right[differing[0]:differing[1]+1][::-1])
    if len(left) < len(right):
        left, right = right, left
    return len(left) == len(right) + 1 and any(left[:i] + left[i+1:] == right for i in range(len(left)))


def _city_issue(address, expected):
    if not expected:
        return None
    # Prefer a final comma-delimited city, then a recognized one/two-token suffix.
    tail = re.split("[,،;؛]", address)[-1].strip(" .۔")
    tail = re.sub(r"^(?:city|شہر)\s*:?\s+", "", tail)
    tokens = tail.split()
    options = [" ".join(tokens[-length:]) for length in (2, 1) if len(tokens) >= length]
    for candidate in options:
        if candidate in CITY_BY_ALIAS or candidate == expected:
            return "city_mismatch" if city_key(candidate) != expected else None
    aliases = (alias for alias, city in CITY_BY_ALIAS.items() if city == expected and len(alias) >= 4)
    if any(_one_edit(alias, candidate) for alias in aliases for candidate in options):
        return "city_misspelling"
    return None


def classify_address(address, city):
    if address is None:
        return None
    address = normalized(address)
    issues = []
    expected = city_key(city)
    if not expected:
        issues.append("missing_city")
    if not address:
        return issues + ["missing_address"]
    if PLACEHOLDER.fullmatch(address):
        return issues + ["placeholder_address"]
    if expected and city_key(address.strip(" .,،۔")) == expected:
        return issues + ["city_only"]
    if len(re.findall(r"\w+", address)) < 4:
        issues.append("too_short")
    if not (ID_WORD.search(address) or NUMBER_AND_STREET.search(address)):
        issues.append("missing_identifier")
        if LANDMARK.search(address):
            issues.append("landmark_only")
    if issue := _city_issue(address, expected):
        issues.append(issue)
    return issues


# Canonical Pakistani areas/neighborhoods mapped from English, Roman Urdu, and Urdu aliases.
_AREA_ALIASES = (
    ("Gulistan-e-Johar", ("gulistan-e-johar", "gulistan e johar", "gulistan johar", "گلستان جوہر")),
    ("Gulshan-e-Iqbal", ("gulshan-e-iqbal", "gulshan e iqbal", "gulshan iqbal", "گلشن اقبال", "گلشن")),
    ("Gulshan-e-Ravi", ("gulshan-e-ravi", "gulshan e ravi", "gulshan ravi", "گلشن راوی")),
    ("North Nazimabad", ("north nazimabad", "نارتھ ناظم آباد", "نارتھ ناظم اباد")),
    ("Nazimabad", ("nazimabad", "ناظم آباد", "ناظم اباد")),
    ("DHA", ("dha", "defence housing authority", "defense housing authority", "defence", "defense",
             "ڈی ایچ اے", "ڈیفنس")),
    ("Bahria Town", ("bahria town", "bahria", "بحریہ ٹاؤن", "بحریہ ٹاون", "بحریہ")),
    ("Johar Town", ("johar town", "جوہر ٹاؤن", "جوہر ٹاون", "جوہر")),
    ("Model Town", ("model town", "ماڈل ٹاؤن", "ماڈل ٹاون")),
    ("Satellite Town", ("satellite town", "سٹیلائٹ ٹاؤن", "سیٹلائٹ ٹاؤن")),
    ("Garden Town", ("garden town", "گارڈن ٹاؤن", "گارڈن ٹاون")),
    ("Wapda Town", ("wapda town", "واپڈا ٹاؤن", "واپڈا ٹاون")),
    ("Faisal Town", ("faisal town", "فیصل ٹاؤن", "فیصل ٹاون")),
    ("Allama Iqbal Town", ("allama iqbal town", "iqbal town", "علامہ اقبال ٹاؤن", "اقبال ٹاؤن")),
    ("Valencia Town", ("valencia town", "valencia", "ویلنسیا ٹاؤن")),
    ("University Town", ("university town", "یونیورسٹی ٹاؤن")),
    ("Ghauri Town", ("ghauri town", "ghori town", "غوری ٹاؤن")),
    ("Lake City", ("lake city", "لیک سٹی")),
    ("Blue Area", ("blue area", "بلیو ایریا")),
    ("Scheme 33", ("scheme 33", "scheme-33", "سکیم 33", "اسکیم 33")),
    ("Federal B Area", ("federal b area", "f.b area", "fb area", "ایف بی ایریا")),
    ("Clifton", ("clifton", "کلفٹن")),
    ("Saddar", ("saddar", "sadar", "صدر")),
    ("PECHS", ("pechs", "p.e.c.h.s", "p e c h s", "پی ای سی ایچ ایس")),
    ("PWD", ("pwd", "پی ڈبلیو ڈی")),
    ("Gulberg", ("gulberg", "گلبرگ")),
    ("Cantt", ("cantt", "cantonment", "کینٹ")),
    ("Shadman", ("shadman", "شادمان")),
    ("Cavalry Ground", ("cavalry ground", "کیولری گراؤنڈ")),
    ("Askari", ("askari", "عسکری")),
    ("Hayatabad", ("hayatabad", "حیات آباد", "حیات اباد")),
    ("Bahadurabad", ("bahadurabad", "بہادر آباد", "بہادر اباد")),
    ("Tariq Road", ("tariq road", "طارق روڈ")),
    ("Zamzama", ("zamzama", "زمزمہ")),
    ("Malir", ("malir", "ملیر")),
    ("Korangi", ("korangi", "کورنگی")),
    ("Landhi", ("landhi", "لانڈھی")),
    ("Shah Faisal", ("shah faisal", "شاہ فیصل")),
    ("Latifabad", ("latifabad", "لطیف آباد")),
    ("Qasimabad", ("qasimabad", "قاسم آباد")),
    ("Township", ("township", "ٹاون شپ", "ٹاؤن شپ")),
    ("Samanabad", ("samanabad", "سمن آباد")),
    ("Ichhra", ("ichhra", "اچھرہ")),
    ("Sabzazar", ("sabzazar", "سبزہ زار")),
    ("Bani Gala", ("bani gala", "بنی گالا")),
    ("Chaklala", ("chaklala", "چکلالہ")),
    ("Westridge", ("westridge", "ویسٹ رج")),
    ("Peoples Colony", ("people's colony", "peoples colony", "پیپلز کالونی")),
    ("Soan Garden", ("soan garden", "سوان گارڈن")),
    ("Jinnah Garden", ("jinnah garden", "جناح گارڈن")),
)

_AREA_PATTERNS = sorted(
    ((alias, canonical) for canonical, aliases in _AREA_ALIASES for alias in aliases),
    key=lambda item: len(item[0]),
    reverse=True,
)
_AREA_REGEX = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(alias) for alias, _ in _AREA_PATTERNS) + r")(?!\w)"
)
_AREA_LOOKUP = dict(_AREA_PATTERNS)

_ROMAN_NUMERALS = {
    "i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5",
    "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10",
}

_MAP_PIN = re.compile(
    r"(?:https?://)?(?:maps\.app\.goo\.gl/\S+|goo\.gl/maps/\S+|"
    r"(?:www\.)?google\.[a-z.]+/maps\S*|maps\.google\.[a-z.]+\S*|"
    r"g\.page/\S+|geo:-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

# Islamabad sector codes: F-6..F-11, G-5..G-15, I-8..I-10, E-7..E-11, H-8..H-13, D-12 (optional /sub)
_ISB_SECTOR = re.compile(
    r"(?<!\w)(?:sector\s+|sec\.?\s+|سیکٹر\s+)?"
    r"((?:f[- ]?(?:[6-9]|1[01])|g[- ]?(?:[5-9]|1[0-5])|i[- ]?(?:[89]|10)|"
    r"e[- ]?(?:[7-9]|1[01])|h[- ]?(?:[89]|1[0-3])|d[- ]?12)(?:/[1-4])?)(?!\w)"
)
_GENERIC_SECTOR = re.compile(
    r"(?<!\w)(?:sector|sec\.?|سیکٹر)\s*(?:no\.?\s+|number\s+|نمبر\s+)?#?\s*([a-z]?\d{1,3}[-/]?[a-z0-9]?|[a-z](?:\s*-\s*\d{1,2})?)(?!\w)"
)
_PHASE = re.compile(
    r"(?<!\w)(?:phase|فیز)\s*(?:no\.?\s+|number\s+|نمبر\s+)?#?\s*(\d{1,2}[a-z]?|viii|vii|iii|iv|vi|ix|ii|i|v|x)(?!\w)"
)
_BLOCK = re.compile(
    r"(?<!\w)(?:block|blk\.?|بلاک)\s*(?:no\.?\s+|number\s+|نمبر\s+)?#?\s*(\d{1,3}\s*-?\s*[a-z]?|[a-z]\s*-?\s*\d{0,2})(?!\w)"
)
_HOUSE = re.compile(
    r"(?<!\w)(?:house|home|makaan|makan|ghar|plot|h\.?\s*no\.?|مکان|گھر|پلاٹ)\s*"
    r"(?:no\.?\s+|number\s+|نمبر\s+)?#?\s*([a-z]?\s*\d+[a-z]?(?:\s*[-/]\s*[a-z0-9]+)?)(?!\w)"
)
_FLAT = re.compile(
    r"(?<!\w)(?:flat|apt\.?|apartment|suite|floor|portion|فلیٹ|اپارٹمنٹ)\s*"
    r"(?:no\.?\s+|number\s+|نمبر\s+)?#?\s*([a-z]?\s*\d+[a-z]?(?:\s*[-/]\s*[a-z0-9]+)?)(?!\w)"
)
_STREET = re.compile(
    r"(?<!\w)(?:street|st\.?|gali|lane|road|rd\.?|سٹریٹ|اسٹریٹ|گلی|روڈ)\s*"
    r"(?:no\.?\s+|number\s+|نمبر\s+)?#?\s*(\d+[a-z]?(?:\s*[-/]\s*[a-z0-9]+)?)(?!\w)"
)
_LANDMARK_PHRASE = re.compile(
    r"(?<!\w)(?:near|opposite|opp\.?|behind|next to|beside|adjacent to|"
    r"qareeb|samne|peeche|paas|کے قریب|کے سامنے|کے پاس|کے پیچھے|قریب|سامنے|پاس)"
    r"\s+([^,،;؛\n]{2,60})"
)
_LANDMARK_NOUN = re.compile(
    r"(?<!\w)(masjid|mosque|hospital|school|college|university|chowk|plaza|"
    r"market|bazaar|park|petrol pump|bank|roundabout|bridge|مسجد|ہسپتال|اسکول|چوک|مارکیٹ|بازار|پلازہ)(?!\w)"
)


def _clean_parse_text(text):
    value = unicodedata.normalize("NFKC", str(text or "")).casefold()
    value = value.translate(str.maketrans({"ي": "ی", "ك": "ک", "ھ": "ہ", "ة": "ہ", "آ": "ا"}))
    value = re.sub(r"[\u200c\u200d\u200e\u200f]", "", value)
    return " ".join("".join(ch for ch in value if not unicodedata.combining(ch)).split())


def _compact_id(value):
    return re.sub(r"\s+", "", value).upper()


def _detect_city(addr_clean, city_arg):
    expected = city_key(city_arg)
    if expected:
        return expected
    tail = re.split(r"[,،;؛]", addr_clean)[-1].strip(" .۔")
    tail = re.sub(r"^(?:city|شہر)\s*:?\s+", "", tail)
    tokens = tail.split()
    for length in (2, 1):
        if len(tokens) >= length:
            candidate = " ".join(tokens[-length:])
            if candidate in CITY_BY_ALIAS:
                return CITY_BY_ALIAS[candidate]
    for alias in sorted(CITY_BY_ALIAS, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", addr_clean):
            return CITY_BY_ALIAS[alias]
    return None


def parse_pakistan_address(address, city=""):
    """Parse a Pakistani delivery address (English, Roman Urdu, Urdu) into structured fields."""
    raw = "" if address is None else str(address)
    has_map_pin = bool(_MAP_PIN.search(raw))
    addr_no_url = _clean_parse_text(_MAP_PIN.sub(" ", raw))

    detected_city = _detect_city(addr_no_url, city)

    # Sector detection (Islamabad sector codes first, then generic Sector N/X)
    sector = None
    isb_match = _ISB_SECTOR.search(addr_no_url)
    if isb_match:
        token = re.sub(r"\s+", "-", isb_match.group(1).strip()).upper()
        # Ensure single hyphen between letter and number e.g. G11 -> G-11
        token = re.sub(r"^([A-Z])(\d)", r"\1-\2", token)
        sector = token
    elif gen_match := _GENERIC_SECTOR.search(addr_no_url):
        sector = f"Sector {_compact_id(gen_match.group(1))}"

    # Area detection (canonical Pakistani neighborhood names)
    area = None
    if area_match := _AREA_REGEX.search(addr_no_url):
        area = _AREA_LOOKUP[area_match.group(1)]
    elif isb_match:
        area = sector.split("/")[0] if sector else None

    phase = None
    if phase_match := _PHASE.search(addr_no_url):
        token = phase_match.group(1).strip()
        token = _ROMAN_NUMERALS.get(token, token.upper())
        phase = f"Phase {token}"

    block = None
    if block_match := _BLOCK.search(addr_no_url):
        block = f"Block {_compact_id(block_match.group(1))}"

    house = None
    if house_match := _HOUSE.search(addr_no_url):
        house = _compact_id(house_match.group(1))

    flat = None
    if flat_match := _FLAT.search(addr_no_url):
        flat = _compact_id(flat_match.group(1))

    street = None
    if street_match := _STREET.search(addr_no_url):
        street = _compact_id(street_match.group(1))

    landmark = None
    if lm_match := _LANDMARK_PHRASE.search(addr_no_url):
        phrase = " ".join(lm_match.group(0).split()[:8]).strip(" .۔")
        landmark = phrase
    elif noun_match := _LANDMARK_NOUN.search(addr_no_url):
        landmark = noun_match.group(1).strip()

    issues = [] if address is None else (classify_address(raw, city) or [])

    missing_fields = []
    if not detected_city:
        missing_fields.append("city")
    if not area and not sector:
        missing_fields.append("area")
    if not (house or flat):
        missing_fields.append("house_or_flat")
    if not street and not block and not phase:
        missing_fields.append("street")

    has_unit = bool(house or flat)
    has_subarea = bool(street or block or sector or phase)
    cue_count = sum(bool(x) for x in (area, sector, phase, block, house, flat, street, landmark, has_map_pin))
    hard_city_error = "city_mismatch" in issues

    if not addr_no_url and not has_map_pin:
        completeness = "incomplete"
    elif (
        not hard_city_error
        and detected_city
        and has_unit
        and ((has_subarea and (area or sector)) or has_map_pin)
        and "too_short" not in issues
    ):
        completeness = "complete"
    elif cue_count >= 2 or (has_map_pin and (detected_city or cue_count >= 1)):
        completeness = "partial"
    else:
        completeness = "incomplete"

    if "city_mismatch" in issues:
        recommended_action = "confirm_city"
    elif "city_misspelling" in issues:
        recommended_action = "confirm_city_spelling"
    elif completeness == "complete":
        recommended_action = "none"
    elif not detected_city:
        recommended_action = "request_city_and_address"
    elif not has_unit and landmark:
        recommended_action = "request_house_number"
    elif completeness == "incomplete":
        recommended_action = "request_full_address"
    else:
        recommended_action = "request_missing_details"

    return {
        "city": detected_city,
        "area": area,
        "sector": sector,
        "phase": phase,
        "block": block,
        "house": house,
        "flat": flat,
        "street": street,
        "landmark": landmark,
        "has_map_pin": has_map_pin,
        "completeness": completeness,
        "issues": issues,
        "missing_fields": missing_fields,
        "recommended_action": recommended_action,
    }
