"""Conservative offline routing. An unfamiliar city needs a supported country."""

import re

NAMES = {
    "us": "United States|United States of America|USA|US|U.S.|U.S.A.",
    "in": "India|IN",
    "gb": "UK|United Kingdom|Great Britain|Britain|GB|England|Scotland|Wales|Northern Ireland",
    "ca": "Canada",
    "au": "Australia|AU",
    "de": "Germany|Deutschland|DE",
    "fr": "France|FR",
    "nl": "Netherlands|The Netherlands|Holland|NL",
}
REGIONS = {
    "us": "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York State|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington State|West Virginia|Wisconsin|Wyoming|CA|TX|NY|WA|MA|FL|IL",
    "in": "Andhra Pradesh|Assam|Bihar|Chhattisgarh|Goa|Gujarat|Haryana|Himachal Pradesh|Jharkhand|Karnataka|Kerala|Madhya Pradesh|Maharashtra|Odisha|Punjab|Rajasthan|Tamil Nadu|Telangana|Uttar Pradesh|Uttarakhand|West Bengal|Pan India|Pan-India",
    "ca": "Ontario|Quebec|British Columbia|Alberta|ON|BC",
    "au": "New South Wales|Queensland|Victoria|NSW",
    "de": "Bavaria",
}
CITIES = {
    "us": "Austin|Dallas|San Antonio|Houston|San Francisco|San Jose|Los Angeles|San Diego|Seattle|Boston|Chicago|Miami|Atlanta|Denver|New York|New York City|NYC|Philadelphia|Phoenix|Raleigh|Portland|Washington DC|Washington|DC|Charlotte|Pittsburgh|Detroit|Las Vegas|Brooklyn|Orlando|Tampa|Minneapolis|Nashville|Columbus|Salt Lake City|San Mateo|Mountain View",
    "in": "Bangalore|Bengaluru|Hyderabad|Mumbai|Delhi|New Delhi|Delhi NCR|NCR|Gurugram|Chennai|Pune|Noida|Kolkata|Gurgaon|Ahmedabad|Kochi|Jaipur|Indore|Coimbatore|Chandigarh|Surat|Lucknow|Nagpur|Mysore|Mysuru|Thane|Navi Mumbai|Bhubaneswar|Vadodara|Trivandrum|Thiruvananthapuram|Visakhapatnam",
    "gb": "London|Manchester|Birmingham|Leeds|Edinburgh|Bristol|Glasgow|Oxford|Cardiff|Liverpool|Belfast",
    "ca": "Toronto|Vancouver|Montreal|Calgary|Ottawa|Edmonton",
    "au": "Sydney|Melbourne|Brisbane|Perth|Adelaide|Canberra",
    "de": "Berlin|Munich|Hamburg|Frankfurt|Cologne",
    "fr": "Paris|Lyon|Marseille",
    "nl": "Amsterdam|Rotterdam|Utrecht|The Hague",
}
MARKETS = "US, India, UK, Canada, Australia, Germany, France or the Netherlands"
LOCATION_HELP = f"Choose a supported location, including its country ({MARKETS})."


def _lookup(groups):
    return {
        name.casefold(): code
        for code, names in groups.items()
        for name in names.split("|")
    }


AREAS = _lookup(NAMES) | _lookup(REGIONS)
PLACES = AREAS | _lookup(CITIES)


def parts(location):
    text = re.sub(
        r"^(?:remote|anywhere|across|all of|based)\s+(?:in\s+)?",
        "",
        location.strip(),
        flags=re.I,
    )
    return [x.strip(" .?!") for x in text.casefold().split(",") if x.strip(" .?!")]


def country(location):
    pieces = parts(location)
    if not pieces:
        return None
    # A trailing qualifier takes priority, including London, Ontario and Paris, Texas.
    last = pieces[-1]
    if last in PLACES:
        return PLACES[last]
    for area in sorted(AREAS, key=len, reverse=True):
        if last.endswith(" " + area) and area != "in":
            return AREAS[area]
    return None


def multiple(location):
    pieces = parts(location)
    return (
        bool(
            re.search(
                r"\b(?:or|anywhere|worldwide|multiple|across|global)\b|[/&]",
                location,
                re.I,
            )
        )
        or sum(p in PLACES and p not in AREAS for p in pieces) > 1
    )


def broad(location):
    pieces = parts(location)
    return not pieces or pieces[0] in AREAS or multiple(location)
