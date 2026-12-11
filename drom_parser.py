"""Парсер объявлений о продаже подержанных автомобилей во Владивостоке с сайта drom.ru (открытые страницы, персональные данные не собираются)."""
import re
import time
import random
import requests
import pandas as pd
from bs4 import BeautifulSoup

BASE = "https://auto.drom.ru/vladivostok/used/all/"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept-Language": "ru-RU,ru;q=0.9",
}

session = requests.Session()
session.headers.update(HEADERS)


def get_soup(url, pause=(1.5, 2.5)):
    """Загружает страницу с случайной паузой между запросами и возвращает BeautifulSoup."""
    time.sleep(random.uniform(*pause))
    r = session.get(url, timeout=25)
    r.raise_for_status()
    r.encoding = r.apparent_encoding
    soup = BeautifulSoup(r.text, "html.parser")
    for t in soup(["style", "script"]):
        t.decompose()
    return soup


def page_url(n):
    return BASE if n == 1 else f"{BASE}page{n}/"


def parse_listing_page(n):
    """Карточки с одной страницы списка: ссылка, цена и тип кузова."""
    soup = get_soup(page_url(n))
    rows = []
    for card in soup.select('div[data-ftid="bulls-list_bull"]'):
        a = card.select_one('a[data-ftid="bull_title"]')
        price_tag = card.select_one('[data-ftid="bull_price"]')
        if a is None or price_tag is None:
            continue
        price = re.sub(r"\D", "", price_tag.get_text())
        if not price:
            continue
        title = a.get_text(strip=True)
        body = None
        img = card.select_one("img[alt]")
        if img is not None:
            alt = img["alt"]
            head = title.split(",")[0]
            idx = alt.find(head)
            if idx > 0:
                body = alt[:idx].strip() or None
        url = a["href"]
        m = re.search(r"drom\.ru/vladivostok/([^/]+)/([^/]+)/(\d+)\.html", url)
        if not m:
            continue
        rows.append({"ad_id": m.group(3), "brand": m.group(1), "model": m.group(2),
                     "price": int(price), "body": body, "url": url, "page": n})
    return rows


def parse_detail(url):
    """Таблица характеристик одного объявления (контакты продавца не собираются)."""
    soup = get_soup(url)
    tbl = soup.select_one("table")
    spec = {}
    if tbl is not None:
        for tr in tbl.select("tr"):
            th, td = tr.find("th"), tr.find("td")
            if th and td:
                spec[th.get_text(strip=True)] = td.get_text(" ", strip=True)
    return spec


def to_number(text, default=None):
    if text is None:
        return default
    digits = re.sub(r"[^\d.,]", "", text).replace(",", ".")
    try:
        return float(digits)
    except ValueError:
        return default


def parse_spec(spec):
    engine = spec.get("Двигатель", "")
    fuel = engine.split(",")[0].strip() if engine else None
    vol = re.search(r"(\d+\.\d+)\s*л", engine)
    return {
        "year": to_number(spec.get("Год выпуска")),
        "fuel": fuel,
        "engine_volume": float(vol.group(1)) if vol else None,
        "power_hp": to_number(spec.get("Мощность", "").split("л.с")[0]) if spec.get("Мощность") else None,
        "transmission": spec.get("Коробка передач"),
        "drive": spec.get("Привод"),
        "color": spec.get("Цвет"),
        "mileage": to_number(spec.get("Пробег", "").split("км")[0]) if spec.get("Пробег") else None,
        "owners": to_number(spec.get("Владельцы")),
        "steering": spec.get("Руль"),
        "generation": spec.get("Поколение"),
    }


def collect(pages, out_csv):
    """Страницы списка -> карточки -> страницы объявлений -> CSV (сохраняется после каждых десяти объявлений)."""
    cards = []
    for n in pages:
        got = parse_listing_page(n)
        cards.extend(got)
        print(f"страница {n}: карточек {len(got)}, всего {len(cards)}", flush=True)
    seen, uniq = set(), []
    for c in cards:
        if c["ad_id"] not in seen:
            seen.add(c["ad_id"])
            uniq.append(c)
    pd.DataFrame(uniq).to_csv(out_csv.replace(".csv", "_cards.csv"), index=False)
    rows = []
    for i, c in enumerate(uniq, 1):
        try:
            rec = {**c, **parse_spec(parse_detail(c["url"]))}
        except Exception as e:  # проблема сети или разметки: пропускаем объявление и идём дальше
            print("пропуск", c["url"], e, flush=True)
            continue
        rows.append(rec)
        if i % 10 == 0:
            pd.DataFrame(rows).to_csv(out_csv, index=False)
            print(f"объявления {i}/{len(uniq)}", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(out_csv, index=False)
    return df


if __name__ == "__main__":
    import sys
    stride_pages = list(range(1, 61, 3))[:int(sys.argv[1]) if len(sys.argv) > 1 else 20]
    collect(stride_pages, "data/raw_cars.csv")
