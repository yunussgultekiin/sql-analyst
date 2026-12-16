from dataclasses import dataclass, field, fields
from datetime import date, datetime
from decimal import Decimal
from typing import Any

MONTHS_PER_YEAR = 12
CENTS_PER_LIRA = 100
MONEY_DECIMALS = 2
PHYSICAL_STORE = "physical"
ONLINE_STORE = "online"
INDIVIDUAL_SEGMENT = "Bireysel"
PREMIUM_SEGMENT = "Premium"
CORPORATE_SEGMENT = "Kurumsal"

@dataclass(frozen=True)
class StoreSpec:
    name: str
    city: str
    store_type: str
    opened_on: date
    floor_area_m2: int | None
    traffic_weight: float

@dataclass(frozen=True)
class CategorySpec:
    name: str
    product_count: int
    min_price: int
    max_price: int
    demand_share: float
    model_lines: tuple[str, ...]
    seasonality: tuple[float, ...] = (1.0,) * MONTHS_PER_YEAR

@dataclass(frozen=True)
class BrandSpec:
    name: str
    code: str
    origin_country: str
    categories: tuple[str, ...]

@dataclass(frozen=True)
class CampaignSpec:
    name: str
    discount_rate: Decimal
    starts_on: date
    ends_on: date
    category: str | None

@dataclass(frozen=True)
class PaymentMethodSpec:
    code: str
    name: str

@dataclass(frozen=True, slots=True)
class Region:
    region_id: int
    name: str

@dataclass(frozen=True, slots=True)
class City:
    city_id: int
    region_id: int
    name: str

@dataclass(frozen=True, slots=True)
class Store:
    store_id: int
    city_id: int
    name: str
    store_type: str
    opened_on: date
    floor_area_m2: int | None

    @property
    def is_online(self) -> bool:
        return self.store_type == ONLINE_STORE

@dataclass(frozen=True, slots=True)
class Category:
    category_id: int
    name: str

@dataclass(frozen=True, slots=True)
class Brand:
    brand_id: int
    name: str
    origin_country: str

@dataclass(frozen=True, slots=True)
class Product:
    product_id: int
    category_id: int
    brand_id: int
    name: str
    list_price: Decimal
    launched_on: date

@dataclass(frozen=True, slots=True)
class Customer:
    customer_id: int
    city_id: int
    full_name: str
    email: str
    phone: str
    segment: str
    registered_on: date

    @property
    def is_corporate(self) -> bool:
        return self.segment == CORPORATE_SEGMENT

@dataclass(frozen=True, slots=True)
class Campaign:
    campaign_id: int
    category_id: int | None
    name: str
    discount_rate: Decimal
    starts_on: date
    ends_on: date

    def is_active_on(self, day: date) -> bool:
        return self.starts_on <= day <= self.ends_on

@dataclass(frozen=True, slots=True)
class PaymentMethod:
    payment_method_id: int
    code: str
    name: str

@dataclass(frozen=True, slots=True)
class Receipt:
    receipt_id: int
    store_id: int
    customer_id: int | None
    campaign_id: int | None
    issued_at: datetime

@dataclass(frozen=True, slots=True)
class ReceiptLine:
    receipt_id: int
    line_number: int
    product_id: int
    quantity: int
    unit_price: Decimal
    discount_amount: Decimal

@dataclass(frozen=True, slots=True)
class Payment:
    payment_id: int
    receipt_id: int
    payment_method_id: int
    amount: Decimal
    installment_count: int
    is_contactless: bool

@dataclass(frozen=True, slots=True)
class ProductReturn:
    product_return_id: int
    receipt_id: int
    line_number: int
    returned_at: datetime
    quantity: int
    reason: str

@dataclass(frozen=True)
class MasterData:
    regions: list[Region]
    cities: list[City]
    stores: list[Store]
    categories: list[Category]
    brands: list[Brand]
    products: list[Product]
    customers: list[Customer]
    campaigns: list[Campaign]
    payment_methods: list[PaymentMethod]

@dataclass(frozen=True)
class SalesLedger:
    receipts: list[Receipt] = field(default_factory=list)
    receipt_lines: list[ReceiptLine] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)
    product_returns: list[ProductReturn] = field(default_factory=list)

@dataclass(frozen=True)
class RetailDataset:
    master: MasterData
    sales: SalesLedger

    def tables(self) -> dict[str, tuple[type, list[Any]]]:
        master, sales = self.master, self.sales
        return {
            "region": (Region, master.regions),
            "city": (City, master.cities),
            "store": (Store, master.stores),
            "category": (Category, master.categories),
            "brand": (Brand, master.brands),
            "product": (Product, master.products),
            "customer": (Customer, master.customers),
            "campaign": (Campaign, master.campaigns),
            "payment_method": (PaymentMethod, master.payment_methods),
            "receipt": (Receipt, sales.receipts),
            "receipt_line": (ReceiptLine, sales.receipt_lines),
            "payment": (Payment, sales.payments),
            "product_return": (ProductReturn, sales.product_returns)
        }

def column_names(row_type: type) -> tuple[str, ...]:
    return tuple(column.name for column in fields(row_type))

def row_values(row: Any, columns: tuple[str, ...]) -> tuple[Any, ...]:
    return tuple(getattr(row, column) for column in columns)

def by_key(rows: list[Any], key: str) -> dict[Any, Any]:
    return {getattr(row, key): row for row in rows}

def money(cents: int) -> Decimal:
    return Decimal(cents).scaleb(-MONEY_DECIMALS)

def cents(amount: Decimal) -> int:
    return int(amount.scaleb(MONEY_DECIMALS))
