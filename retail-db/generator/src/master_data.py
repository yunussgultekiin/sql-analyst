import math
import re
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from operator import attrgetter
from typing import Any
from faker import Faker
from numpy.random import Generator
from .model import (
    CENTS_PER_LIRA,
    CORPORATE_SEGMENT,
    INDIVIDUAL_SEGMENT,
    PREMIUM_SEGMENT,
    Brand,
    BrandSpec,
    Campaign,
    Category,
    CategorySpec,
    City,
    Customer,
    MasterData,
    PaymentMethod,
    Product,
    Region,
    Store,
    money
)
from .reference_data import BRANDS, CAMPAIGNS, CATEGORIES, PAYMENT_METHODS, REGION_BY_CITY, STORES
from .sampling import RandomStreams, weighted_choice
from .settings import SimulationSettings

FAKER_LOCALE = "tr_TR"
CUSTOMER_CITY_WEIGHTS: dict[str, float] = {
    "İstanbul": 0.36,
    "Ankara": 0.16,
    "İzmir": 0.12,
    "Bursa": 0.08,
    "Antalya": 0.08,
    "Adana": 0.07,
    "Konya": 0.07,
    "Denizli": 0.06
}
SEGMENT_WEIGHTS: dict[str, float] = {INDIVIDUAL_SEGMENT: 0.85, PREMIUM_SEGMENT: 0.10, CORPORATE_SEGMENT: 0.05}
PHONE_FORMATS = (
    "+90 {area} {block} {pair} {last}",
    "0 ({area}) {block} {pair} {last}",
    "0{area} {block} {pair}{last}",
    "90{area}{block}{pair}{last}"
)
EMAIL_DOMAINS = ("example.com", "example.org")
SECONDARY_EMAIL_DOMAIN_SHARE = 0.3
NEW_PRODUCT_SHARE = 0.22
NEW_CUSTOMER_SHARE = 0.12
FIRST_CUSTOMER_YEAR = 2016
LAST_REGISTRATION_DAY = (12, 20)
MODEL_SUFFIX_RANGE = (10, 100)
PRICE_STEP_CENTS = 1000
PRICE_ENDING_CENTS = 10
ASCII_FOLD = str.maketrans("çğıöşüÇĞİÖŞÜâîûÂÎÛ", "cgiosuCGIOSUaiuAIU")
NON_ALPHANUMERIC = re.compile(r"[^a-z0-9]")

def ascii_fold(text: str) -> str:
    return text.translate(ASCII_FOLD)

def slug(text: str) -> str:
    return NON_ALPHANUMERIC.sub("", ascii_fold(text).lower())

def random_date(rng: Generator, start: date, end: date) -> date:
    return start + timedelta(days=int(rng.integers(0, (end - start).days + 1)))

def price_point(cents: float) -> int:
    return math.ceil(round(cents) / PRICE_STEP_CENTS) * PRICE_STEP_CENTS - PRICE_ENDING_CENTS

def phone_number(customer_id: int, format_index: int = 0) -> str:
    digits = f"000{customer_id:07d}"
    return PHONE_FORMATS[format_index].format(area=digits[:3], block=digits[3:6], pair=digits[6:8], last=digits[8:])

def numbered(items: Iterable[Any], key: Callable[[Any], Any] | None = None) -> enumerate[Any]:
    return enumerate(sorted(items, key=key), start=1)

def category_id_by_name(categories: list[Category]) -> dict[str, int]:
    return {category.name: category.category_id for category in categories}

def category_specs(categories: list[Category]) -> dict[int, CategorySpec]:
    ids = category_id_by_name(categories)
    return {ids[spec.name]: spec for spec in CATEGORIES}

class ProductBuilder:
    def __init__(self, rng: Generator, category_ids: dict[str, int], brands: list[Brand]) -> None:
        self._rng = rng
        self._category_ids = category_ids
        self._brand_ids = {brand.name: brand.brand_id for brand in brands}
        self._used_names: set[str] = set()

    def build(self) -> list[Product]:
        products: list[Product] = []
        for spec in CATEGORIES:
            products.extend(self._category_products(spec, first_id=len(products) + 1))
        return products

    def _category_products(self, spec: CategorySpec, first_id: int) -> list[Product]:
        brands = [brand for brand in BRANDS if spec.name in brand.categories]
        low, high = math.log(spec.min_price), math.log(spec.max_price)
        products = []
        for offset, log_price in enumerate(self._rng.uniform(low, high, spec.product_count)):
            brand = brands[int(self._rng.integers(len(brands)))]
            line_index = min(int((log_price - low) / (high - low) * len(spec.model_lines)), len(spec.model_lines) - 1)
            name = self._unique_name(brand, spec.model_lines[line_index], line_index)
            list_price = money(price_point(math.exp(log_price) * CENTS_PER_LIRA))
            category_id = self._category_ids[spec.name]
            products.append(Product(first_id + offset, category_id, self._brand_ids[brand.name], name, list_price, self._launch_date()))
        return products

    def _unique_name(self, brand: BrandSpec, model_line: str, line_index: int) -> str:
        while True:
            name = f"{brand.name} {model_line} {brand.code}-{line_index + 1}{int(self._rng.integers(*MODEL_SUFFIX_RANGE))}"
            if name not in self._used_names:
                self._used_names.add(name)
                return name

    def _launch_date(self) -> date:
        if self._rng.random() < NEW_PRODUCT_SHARE:
            return random_date(self._rng, date(2025, 1, 1), date(2025, 10, 31))
        return random_date(self._rng, date(2021, 1, 1), date(2024, 12, 31))

class CustomerBuilder:
    def __init__(self, rng: Generator, faker_seed: int, pool_size: int, cities: list[City], year: int) -> None:
        self._rng = rng
        self._faker = Faker(FAKER_LOCALE)
        self._faker.seed_instance(faker_seed)
        self._pool_size = pool_size
        self._cities = cities
        self._year = year
        self._used_emails: set[str] = set()

    def build(self) -> list[Customer]:
        city_weights = [CUSTOMER_CITY_WEIGHTS[city.name] for city in self._cities]
        city_indexes = self._rng.choice(len(self._cities), size=self._pool_size, p=city_weights)
        segments = weighted_choice(self._rng, SEGMENT_WEIGHTS, self._pool_size)
        return [
            self._customer(customer_id, self._cities[city_index].city_id, str(segment))
            for customer_id, (city_index, segment) in enumerate(zip(city_indexes, segments), start=1)
        ]

    def _customer(self, customer_id: int, city_id: int, segment: str) -> Customer:
        first_name, last_name = self._faker.first_name(), self._faker.last_name()
        email = self._email(customer_id, first_name, last_name)
        full_name = f"{first_name} {last_name}"
        return Customer(customer_id, city_id, full_name, email, phone_number(customer_id), segment, self._registration_date())

    def _email(self, customer_id: int, first_name: str, last_name: str) -> str:
        domain = EMAIL_DOMAINS[int(self._rng.random() < SECONDARY_EMAIL_DOMAIN_SHARE)]
        email = f"{slug(first_name)}.{slug(last_name)}@{domain}"
        if email in self._used_emails:
            email = f"{slug(first_name)}.{slug(last_name)}{customer_id}@{domain}"
        self._used_emails.add(email)
        return email

    def _registration_date(self) -> date:
        if self._rng.random() < NEW_CUSTOMER_SHARE:
            return random_date(self._rng, date(self._year, 1, 1), date(self._year, *LAST_REGISTRATION_DAY))
        return random_date(self._rng, date(FIRST_CUSTOMER_YEAR, 1, 1), date(self._year - 1, 12, 31))

class MasterDataBuilder:
    def __init__(self, settings: SimulationSettings, streams: RandomStreams) -> None:
        self._settings = settings
        self._streams = streams

    def build(self) -> MasterData:
        regions = [Region(region_id, name) for region_id, name in numbered(set(REGION_BY_CITY.values()))]
        cities = self._cities(regions)
        categories = [Category(category_id, spec.name) for category_id, spec in numbered(CATEGORIES, key=attrgetter("name"))]
        brands = [Brand(brand_id, spec.name, spec.origin_country) for brand_id, spec in numbered(BRANDS, key=attrgetter("name"))]
        ids = category_id_by_name(categories)
        streams = self._streams
        return MasterData(
            regions=regions,
            cities=cities,
            stores=self._stores(cities),
            categories=categories,
            brands=brands,
            products=ProductBuilder(streams.catalog, ids, brands).build(),
            customers=CustomerBuilder(streams.customers, streams.faker_seed, self._settings.customer_pool_size, cities, self._settings.year).build(),
            campaigns=self._campaigns(ids),
            payment_methods=[PaymentMethod(method_id, spec.code, spec.name) for method_id, spec in numbered(PAYMENT_METHODS, key=attrgetter("code"))]
        )

    def _cities(self, regions: list[Region]) -> list[City]:
        region_ids = {region.name: region.region_id for region in regions}
        return [City(city_id, region_ids[REGION_BY_CITY[name]], name) for city_id, name in numbered(REGION_BY_CITY)]

    def _stores(self, cities: list[City]) -> list[Store]:
        city_ids = {city.name: city.city_id for city in cities}
        return [
            Store(store_id, city_ids[spec.city], spec.name, spec.store_type, spec.opened_on, spec.floor_area_m2)
            for store_id, spec in enumerate(STORES, start=1)
        ]

    def _campaigns(self, category_ids: dict[str, int]) -> list[Campaign]:
        return [
            Campaign(campaign_id, category_ids.get(spec.category), spec.name, spec.discount_rate, spec.starts_on, spec.ends_on)
            for campaign_id, spec in numbered(CAMPAIGNS, key=attrgetter("starts_on", "name"))
        ]
