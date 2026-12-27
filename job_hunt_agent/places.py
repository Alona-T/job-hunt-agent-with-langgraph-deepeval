"""Country lookups for location text such as "Remote - US" or "Austin, TX"."""

from __future__ import annotations

import re

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
CA_PROVINCES = {
    "AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
    "NL": "Newfoundland", "NS": "Nova Scotia", "ON": "Ontario", "PE": "Prince Edward Island",
    "QC": "Quebec", "SK": "Saskatchewan",
}  # fmt: skip
COUNTRIES = {
    "CA": ("Canada",),
    "US": ("United States", "USA", "U.S.A.", "U.S.", "US"),
    "GB": ("United Kingdom", "UK", "U.K.", "England", "Scotland", "Wales"),
    "IE": ("Ireland",), "DE": ("Germany",), "FR": ("France",), "ES": ("Spain",),
    "PT": ("Portugal",), "IT": ("Italy",), "NL": ("Netherlands",), "PL": ("Poland",),
    "RO": ("Romania",), "UA": ("Ukraine",), "CH": ("Switzerland",), "SE": ("Sweden",),
    "IN": ("India",), "IL": ("Israel",), "JP": ("Japan",), "SG": ("Singapore",),
    "PH": ("Philippines",), "AU": ("Australia",), "NZ": ("New Zealand",),
    "BR": ("Brazil",), "MX": ("Mexico",), "AR": ("Argentina",), "CO": ("Colombia",),
    "ZA": ("South Africa",),
}  # fmt: skip
ANYWHERE = re.compile(r"\b(worldwide|anywhere|global(?:ly)?|any country)\b", re.I)
NORTH_AMERICA = re.compile(r"\bnorth america\b", re.I)


def has_word(word: str, text: str) -> bool:
    """Whole-word match. Short codes must be upper case: "US" is not "us"."""
    flags = 0 if len(word) <= 4 and word.isupper() else re.I
    return re.search(rf"(?<![\w]){re.escape(word)}(?![\w])", text, flags) is not None


def countries_in(text: str) -> set[str]:
    """Countries named in the text, directly or through a state or province."""
    found = {code for code, names in COUNTRIES.items() if any(has_word(n, text) for n in names)}
    if NORTH_AMERICA.search(text):
        found |= {"CA", "US"}
    if any(has_word(name, text) for name in CA_PROVINCES.values()):
        found.add("CA")
    # "New Mexico" names a state, not Mexico.
    if any(has_word(name, text) for name in US_STATES.values()):
        found.add("US")
        if has_word("New Mexico", text) and not has_word("Mexico", text.replace("New Mexico", "")):
            found.discard("MX")
    # Two-letter codes count only after a city, as in "Austin, TX". So "Toronto, ON"
    # is Canada, and "San Jose, CA" is California.
    for code in re.findall(r"[A-Za-z.\-' ]+,\s*([A-Z]{2})\b", text):
        if code in CA_PROVINCES:
            found.add("CA")
        elif code in US_STATES:
            found.add("US")
    return found


def split_places(location: str) -> list[str]:
    """ "Toronto, ON; Vancouver, BC" lists two places."""
    return [p.strip() for p in re.split(r"[;|\n•]|\s/\s|\bor\b", location) if p.strip()]


def is_country_only(place: str) -> bool:
    """True for "Canada" or "United States", which say nothing about a city."""
    rest = place
    for names in COUNTRIES.values():
        for name in names:
            if has_word(name, rest):
                rest = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "", rest)
    rest = NORTH_AMERICA.sub("", rest)
    return not re.sub(r"[\W_]|\b(only|and)\b", "", rest)
