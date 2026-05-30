import os
import re
import time
import json
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

BUSINESS_TYPES = {
    "todos": ["negocios", "empresas", "comercios"],
}

GOOGLE_BLOCKED = False


def _places_api(business_type, location, api_key):
    url = "https://places.googleapis.com/v1/places:searchText"
    headers = {
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": (
            "places.displayName,places.formattedAddress,places.internationalPhoneNumber,"
            "places.websiteUri,places.rating,places.userRatingCount,places.id"
        ),
        "Content-Type": "application/json",
    }
    body = {
        "textQuery": f"{business_type} en {location}",
        "languageCode": "es",
        "maxResultCount": 20,
    }

    try:
        resp = requests.post(url, json=body, headers=headers, timeout=15)
        data = resp.json()
    except Exception as e:
        return None, f"Error de conexión: {e}"

    if "error" in data:
        err = data["error"]
        return None, f"API error: {err.get('code', '?')} - {err.get('message', '')}"

    places = data.get("places", [])
    businesses = []
    for place in places:
        name = place.get("displayName", {}).get("text", "")
        address = place.get("formattedAddress", "")
        phone = place.get("internationalPhoneNumber", "") or ""
        website = place.get("websiteUri", "") or ""
        rating = place.get("rating")
        total_ratings = place.get("userRatingCount", 0)

        businesses.append({
            "name": name,
            "address": address,
            "phone": phone,
            "email": "",
            "website": website,
            "has_website": bool(website),
            "rating": rating,
            "total_ratings": total_ratings,
            "source": "Google Places API",
        })

    return businesses, None


def _scrape_google_search(business_type, location):
    global GOOGLE_BLOCKED
    if GOOGLE_BLOCKED:
        return [], True

    query = f"{business_type} en {location}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "es-ES,es;q=0.9",
        "Accept": "text/html,application/xhtml+xml",
    }

    url = f"https://www.google.com/search?q={quote(query)}&hl=es&gl=es&num=20"

    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code in (403, 429):
            GOOGLE_BLOCKED = True
            return [], True
        resp.raise_for_status()
    except requests.RequestException:
        GOOGLE_BLOCKED = True
        return [], True

    soup = BeautifulSoup(resp.text, "lxml")
    businesses = []
    seen = set()

    for item in _extract_local_results(soup):
        name = item.get("name", "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        businesses.append(item)

    return businesses, False


def _extract_local_results(soup):
    businesses = []

    containers = soup.select('[data-local-attribute]')
    if not containers:
        containers = soup.select('[data-frev]')
    if not containers:
        containers = soup.select('.VkpGBb')
    if not containers:
        containers = soup.select('.rllt__details')
    if not containers:
        containers = soup.select('div.g-local')
    if not containers:
        containers = _find_local_pack_via_sections(soup)

    for container in containers:
        business = _parse_business_container(container, soup)
        if business and business.get("name"):
            businesses.append(business)

    return businesses


def _find_local_pack_via_sections(soup):
    sections = soup.find_all("div", role="region")
    for section in sections:
        label = section.get("aria-label", "")
        if "local" in label.lower() or "resultado" in label.lower():
            items = section.find_all("div", recursive=False)
            if items:
                return items
    return []


def _parse_business_container(container, soup):
    name_el = (
        container.select_one('[data-attrid="title"]')
        or container.select_one("h3")
        or container.select_one('[role="heading"]')
        or container.select_one("a[href*='maps']")
    )
    name = name_el.get_text(strip=True) if name_el else ""

    address = ""
    phone = ""
    website = ""
    rating = None
    total_ratings = 0

    text_items = container.get_text("\n", strip=True).split("\n")
    for item in text_items:
        item = item.strip()
        if not item:
            continue
        if re.match(r'^[\d\.]+', item) and not rating and item.replace('.', '').replace(',', '').isdigit():
            try:
                rating = float(item.replace(',', '.'))
            except ValueError:
                pass
        elif re.match(r'^\+?\d{2,3}[-\s]?\d{2,3}[-\s]?\d{2,3}[-\s]?\d{2,3}', item):
            phone = item
        elif re.match(r'^[\w\.-]+@[\w\.-]+\.\w+$', item):
            pass
        elif re.match(r'^(C\/|Calle|Avda|Avenida|Plaza|Paseo|Camino|Carretera)', item):
            address = item

    website_links = container.select("a[href]")
    for a in website_links:
        href = a.get("href", "")
        if "http" in href and "google" not in href.lower():
            website = href
            break

    if not name:
        return None

    return {
        "name": name,
        "address": address,
        "phone": phone,
        "email": "",
        "website": website,
        "has_website": bool(website),
        "rating": rating,
        "total_ratings": total_ratings,
        "source": "Google Search",
    }


OVERPASS_BBOX_SEVILLA = "37.340,37.440,-6.030,-5.910"

OSM_TAG_MAP = {
    "restaurante": "amenity=restaurant",
    "restaurantes": "amenity=restaurant",
    "cafeteria": "amenity=cafe",
    "cafeterias": "amenity=cafe",
    "café": "amenity=cafe",
    "cafes": "amenity=cafe",
    "bar": "amenity=bar",
    "bares": "amenity=bar",
    "tienda": "shop",
    "tiendas": "shop",
    "comercio": "shop",
    "comercios": "shop",
    "peluqueria": "shop=hairdresser",
    "peluquerias": "shop=hairdresser",
    "taller": "shop=car_repair",
    "talleres": "shop=car_repair",
    "mecanico": "shop=car_repair",
    "mecanicos": "shop=car_repair",
    "farmacia": "amenity=pharmacy",
    "farmacias": "amenity=pharmacy",
    "supermercado": "shop=supermarket",
    "supermercados": "shop=supermarket",
    "panaderia": "shop=bakery",
    "panaderias": "shop=bakery",
    "carniceria": "shop=butcher",
    "carnicerias": "shop=butcher",
    "hotel": "tourism=hotel",
    "hoteles": "tourism=hotel",
    "dentista": "amenity=dentist",
    "dentistas": "amenity=dentist",
    "gimnasio": "leisure=fitness_centre",
    "gimnasios": "leisure=fitness_centre",
    "clinica": "amenity=clinic",
    "clinicas": "amenity=clinic",
    "libreria": "shop=books",
    "librerias": "shop=books",
    "ferreteria": "shop=hardware",
    "ferreterias": "shop=hardware",
    "floristeria": "shop=florist",
    "floristerias": "shop=florist",
    "optico": "shop=optician",
    "opticos": "shop=optician",
    "zapateria": "shop=shoes",
    "zapaterias": "shop=shoes",
    "ropa": "shop=clothes",
}


def _osm_tags_for_business(business_type):
    bt = business_type.lower().strip()
    if bt in OSM_TAG_MAP:
        return [OSM_TAG_MAP[bt]]
    for word in bt.replace(",", " ").split():
        word = word.strip().rstrip("s")
        if word in OSM_TAG_MAP:
            return [OSM_TAG_MAP[word]]
    return ["shop", "amenity=restaurant", "amenity=cafe", "amenity=bar", "office", "craft", "leisure"]


def _scrape_overpass(business_type, location):
    tags = _osm_tags_for_business(business_type)
    queries = []
    for tag in tags:
        if "=" in tag:
            k, v = tag.split("=", 1)
            filters = f'["{k}"="{v}"]'
        else:
            filters = f'["{tag}"]'
        queries.append(
            f'node{filters}({OVERPASS_BBOX_SEVILLA});'
            f'way{filters}({OVERPASS_BBOX_SEVILLA});'
            f'relation{filters}({OVERPASS_BBOX_SEVILLA});'
        )

    overpass_query = f"[out:json];({' '.join(queries)});out center 50;"
    url = f"https://overpass-api.de/api/interpreter?data={quote(overpass_query)}"

    try:
        resp = requests.get(url, timeout=25)
        if resp.status_code != 200:
            return []
        data = resp.json()
    except Exception:
        return []

    businesses = []
    seen = set()
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        name = tags.get("name", "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())

        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")

        addr_parts = []
        for k in ("addr:street", "addr:housenumber", "addr:city", "addr:postcode"):
            v = tags.get(k)
            if v:
                addr_parts.append(v)

        website = tags.get("website", "") or tags.get("contact:website", "")
        phone = tags.get("phone", "") or tags.get("contact:phone", "")
        email = tags.get("email", "") or tags.get("contact:email", "")

        businesses.append({
            "name": name,
            "address": ", ".join(addr_parts) if addr_parts else "",
            "phone": phone,
            "email": email,
            "website": website,
            "has_website": bool(website),
            "rating": None,
            "total_ratings": 0,
            "source": "OpenStreetMap (Overpass API)",
        })

    return businesses


def _scrape_directory_paginas_amarillas(business_type, location):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "es-ES,es;q=0.9",
    }

    query = quote(f"{business_type} en {location}")
    urls = [
        f"https://www.paginasamarillas.es/search/{query}/all-ma/",
        f"https://www.cylex.es/search?q={query}",
    ]

    businesses = []
    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "lxml")

            items = soup.select('[data-lli]') or soup.select('.resultado') or soup.select('.business-card')
            for item in items:
                name_el = item.select_one("h2, h3, .name, [itemprop='name']")
                name = name_el.get_text(strip=True) if name_el else ""

                if not name:
                    continue

                address_el = item.select_one("[itemprop='address'], .address, .direccion")
                address = address_el.get_text(strip=True) if address_el else ""

                phone_el = item.select_one("[itemprop='telephone'], .phone, .telefono")
                phone = phone_el.get_text(strip=True) if phone_el else ""

                web_el = item.select_one("[itemprop='url'], a.website, .web")
                website = web_el.get("href", "") if web_el else ""
                if website and website.startswith("/"):
                    website = f"https://www.paginasamarillas.es{website}"

                businesses.append({
                    "name": name,
                    "address": address,
                    "phone": phone,
                    "email": "",
                    "website": website,
                    "has_website": bool(website),
                    "rating": None,
                    "total_ratings": 0,
                    "source": "Páginas Amarillas",
                })
        except Exception:
            continue

    return businesses


def search_businesses(business_type, location="Sevilla", api_key=None):
    results = []
    errors = []

    if api_key:
        api_results, api_error = _places_api(business_type, location, api_key)
        if api_results:
            results.extend(api_results)
        if api_error:
            errors.append(api_error)
    else:
        errors.append("API Key no configurada. Usando scraping.")

    if not results:
        scrape_results, blocked = _scrape_google_search(business_type, location)
        if scrape_results:
            results.extend(scrape_results)
        elif blocked:
            errors.append("Google ha bloqueado la petición. Intentando OpenStreetMap...")
            osm_results = _scrape_overpass(business_type, location)
            if osm_results:
                results.extend(osm_results)
            else:
                errors.append("Sin resultados en OpenStreetMap. Intentando directorios...")
                dir_results = _scrape_directory_paginas_amarillas(business_type, location)
                if dir_results:
                    results.extend(dir_results)

    if not results and not errors:
        errors.append(f"No se encontraron resultados para '{business_type}' en {location}.")

    no_website = [b for b in results if not b["has_website"]]
    with_website = [b for b in results if b["has_website"]]

    return {
        "total": len(results),
        "sin_web": len(no_website),
        "con_web": len(with_website),
        "resultados": results,
        "errores": errors,
        "busqueda": f"{business_type} en {location}",
    }
