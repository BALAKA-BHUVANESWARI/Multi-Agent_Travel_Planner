"""Hand-checked photo articles for the places of the five curated destinations.

The automatic match (tools/explore_tools.py) accepts an article only when its name and position agree with the place,
so many curated places ("Water sports at Calangute") found nothing. Each article below was chosen by hand, and its
first pictures were looked at on 2026-11-29. A note is shown wherever the pictures are of the area or of the kind of
thing and not of exactly the place or activity in the plan. A curated place that is not listed here goes through the
automatic match and may show no photos. Wikipedia articles change: if a picture is wrong, fix or remove the line here.
"""

# place id -> (Wikipedia article, note shown above the photos; "" when the article is the place itself)
CURATED_PHOTOS: dict[str, tuple[str, str]] = {
    "goa-baga": ("Baga, Goa", "Photos from the article on Baga, the village by this beach."),
    "goa-aguada": ("Fort Aguada", ""),
    "goa-basilica": ("Basilica of Bom Jesus", "Photos of the Basilica of Bom Jesus only."),
    "goa-fontainhas": ("Fontainhas (quarter)", ""),
    "goa-cruise": ("Mandovi River", "Photos of the Mandovi river, not of a particular cruise."),
    "goa-vagator": ("Vagator Beach", ""),
    "goa-water": ("Calangute", "Photos of the Calangute area, not of one activity or operator."),
    "goa-anjuna": ("Anjuna", "Photos of the Anjuna area, not of particular cafes or stalls."),
    "goa-seafood": ("Goan cuisine", "Example photos of Goan food, not a particular restaurant."),
    "goa-palolem": ("Palolem Beach", ""),
    "goa-temple": ("Mangueshi Temple", ""),
    "goa-aviation": ("Naval Aviation Museum (Goa)", ""),
    "jp-amber": ("Amber Fort", ""),
    "jp-citypalace": ("City Palace, Jaipur", ""),
    "jp-hawamahal": ("Hawa Mahal", ""),
    "jp-jantar": ("Jantar Mantar, Jaipur", ""),
    "jp-nahargarh": ("Nahargarh Fort", ""),
    "jp-albert": ("Albert Hall Museum", ""),
    "jp-streetfood": ("Rajasthani cuisine", "Example photos of Rajasthani food, not a particular stall."),
    "jp-jalmahal": ("Jal Mahal", "Photos from the article on Jal Mahal."),
    "jp-galtaji": ("Galtaji", ""),
    "jp-birla": ("Birla Mandir, Jaipur", ""),
    "mn-solang": ("Solang Valley", ""),
    "mn-hadimba": ("Hidimba Devi Temple", ""),
    "mn-vashisht": ("Vashisht, Himachal Pradesh", "Photos from around Vashisht village."),
    "mn-mall": ("Manali, Himachal Pradesh", "Photos of Manali and its surroundings, not only Mall Road."),
    "mn-rafting": ("Beas River", "Photos of the Beas river, not of a rafting trip."),
    "mn-tibetan": ("Momo (food)", "Example photos of momos, not this monastery or a particular cafe."),
    "mn-naggar": ("Naggar Castle", ""),
    "kc-nets": ("Chinese fishing nets", "Photos of Chinese fishing nets; some were taken outside Kochi."),
    "kc-mattancherry": ("Mattancherry Palace", ""),
    "kc-jewtown": ("Paradesi Synagogue", "Photos from the article on the Paradesi Synagogue."),
    "kc-kathakali": ("Kathakali", "Example photos of Kathakali, not a particular show."),
    "kc-backwaters": ("Kerala backwaters", "Example photos of Kerala's backwaters, not a particular cruise."),
    "kc-hillpalace": ("Hill Palace, Kochi", ""),
    "kc-marine": ("Marine Drive, Kochi", ""),
    "kc-cherai": ("Cherai Beach", ""),
    "kc-stfrancis": ("Church of Saint Francis, Kochi", "Photos of St. Francis Church only."),
    "kc-sadya": ("Sadya", "Example photos of a Kerala sadya, not a particular restaurant."),
    "ud-citypalace": ("City Palace, Udaipur", ""),
    "ud-pichola": ("Lake Pichola", ""),
    "ud-jagdish": ("Jagdish Temple, Udaipur", ""),
    "ud-saheliyon": ("Saheliyon-ki-Bari", ""),
    "ud-sajjangarh": ("Monsoon Palace", ""),
    "ud-bagore": ("Bagore Ki Haveli", ""),
    "ud-fatehsagar": ("Fateh Sagar Lake", ""),
    "ud-cooking": ("Rajasthani cuisine", "Example photos of Rajasthani food, not a particular class."),
    "ud-ambrai": ("Lake Pichola", "Photos of Lake Pichola, not of a particular place to eat."),
    "ud-eklingji": ("Eklingji", "A photo from the article on Eklingji."),
}

# place id -> parts of picture file names that show somewhere else, although the article includes them
SKIP: dict[str, list[str]] = {
    "mn-naggar": ["Scandal_Point"],          # a tourism office in Shimla
}
