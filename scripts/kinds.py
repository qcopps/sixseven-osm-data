"""The 16 new place kinds of the Six-seven app (December 2026), shared by every extraction script.

new_kind(tags) gives the app's kind of an OpenStreetMap object, or None. Objects already imported by the
bar / pub / café / restaurant pipeline are left out (except nightclubs, which that pipeline stored as bars:
the database turns them into "nightclub" after the import).
"""
import osmium

OLD_AMENITIES = {"bar", "pub", "cafe", "restaurant", "biergarten"}
PROTECT_CLASSES = {"1", "1a", "1b", "2", "3", "4"}

# Keys an object needs for new_kind() to look at it (for osmium KeyFilter).
KEYS = ("amenity", "shop", "tourism", "leisure", "natural", "landuse", "aeroway", "boundary", "historic")

# Area assembly (multipolygon relations) only for these tags, never for every landuse / boundary.
AREA_TAGS = (("leisure", "park"), ("leisure", "stadium"), ("leisure", "nature_reserve"), ("natural", "beach"),
             ("landuse", "winter_sports"), ("aeroway", "aerodrome"), ("boundary", "national_park"),
             ("boundary", "protected_area"), ("amenity", "marketplace"), ("tourism", "museum"),
             ("tourism", "camp_site"), ("tourism", "hotel"), ("historic", "castle"), ("tourism", "attraction"),
             ("amenity", "theatre"), ("amenity", "cinema"), ("amenity", "music_venue"), ("amenity", "nightclub"))

# osmium-tool tags-filter expressions that keep what the kinds need (to shrink an extract first).
TAGS_FILTER = ["nwr/amenity=ice_cream,marketplace,music_venue,nightclub,theatre,cinema",
               "nwr/shop=bakery,pastry,ice_cream,wine",
               "nwr/tourism=hotel,hostel,motel,camp_site,guest_house,chalet,museum,attraction",
               "nwr/leisure=park,stadium,nature_reserve", "nwr/natural=beach", "nwr/landuse=winter_sports",
               "nwr/aeroway=aerodrome", "nwr/boundary=national_park,protected_area", "nwr/historic=castle,monument"]


def area_filter():
    return osmium.filter.TagFilter(*AREA_TAGS)


def new_kind(t, guest=False):
    """App kind of an object with tags t, or None. guest=True also takes guest houses and chalets
    (safari lodges and camps outside Europe)."""
    a, s, tr, le = t.get("amenity"), t.get("shop"), t.get("tourism"), t.get("leisure")
    if a in OLD_AMENITIES:
        return None
    if s in ("bakery", "pastry"):
        return "bakery"
    if a == "ice_cream" or s == "ice_cream":
        return "ice_cream"
    if s == "wine":
        return "wine_shop"
    if a == "marketplace":
        return "market"
    if a == "music_venue" or (a == "theatre" and t.get("theatre:type") == "concert_hall"):
        return "music_venue"
    if a == "nightclub":
        return "nightclub"
    if a == "theatre":
        return "theatre"
    if a == "cinema":
        return "cinema"
    if le == "stadium":
        return "stadium"
    if le == "park":
        return "park"
    if t.get("natural") == "beach":
        return "beach"
    if t.get("landuse") == "winter_sports":
        return "ski_resort"
    if t.get("aeroway") == "aerodrome" and t.get("iata"):
        return "airport"
    if le == "nature_reserve" or t.get("boundary") == "national_park" or \
            (t.get("boundary") == "protected_area" and t.get("protect_class") in PROTECT_CLASSES):
        return "nature_reserve"
    if tr == "museum":
        return "museum"
    if t.get("wikidata") and (t.get("historic") in ("castle", "monument") or tr == "attraction"):
        return "museum"
    if tr in ("hotel", "hostel", "motel", "camp_site") or (guest and tr in ("guest_house", "chalet")):
        return "hotel"
    return None
