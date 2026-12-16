from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any
from numpy.random import Generator
from .master_data import PHONE_FORMATS, ascii_fold, phone_number
from .model import Customer, Payment, Receipt, ReceiptLine, RetailDataset, by_key

VARIED_PRODUCT_COUNT = 8
PRODUCT_NAME_VARIANT_WEIGHTS = (0.55, 0.15, 0.15, 0.15)
PHONE_FORMAT_WEIGHTS = (0.55, 0.15, 0.15, 0.15)
DUPLICATE_ROW_RATE = 0.008
PAYMENT_SEPARATOR = ";"
CONTACTLESS_MARKER = "+T"
SALES_LINE_COLUMNS = (
    "receipt_no",
    "issued_at",
    "store_no",
    "store_name",
    "store_type",
    "city_name",
    "region_name",
    "customer_no",
    "customer_name",
    "customer_phone",
    "campaign_name",
    "campaign_discount_rate",
    "line_number",
    "product_no",
    "product_name",
    "category_name",
    "brand_name",
    "brand_origin_country",
    "list_price",
    "quantity",
    "unit_price",
    "discount_amount",
    "payments"
)

@dataclass(frozen=True)
class RawTable:
    name: str
    columns: tuple[str, ...]
    rows: list[tuple[Any, ...]]

def product_name_variants(name: str) -> tuple[str, str, str, str]:
    model_name, _, model_code = name.rpartition(" ")
    return name, name.upper(), ascii_fold(name), f"{model_name} ({model_code})"

def payment_token(code: str, payment: Payment) -> str:
    contactless_marker = CONTACTLESS_MARKER if payment.is_contactless else ""
    installment_suffix = f"x{payment.installment_count}" if payment.installment_count > 1 else ""
    return f"{code}{contactless_marker}:{payment.amount}{installment_suffix}"

def group_by_receipt[RowT: (ReceiptLine, Payment)](rows: list[RowT]) -> defaultdict[int, list[RowT]]:
    grouped: defaultdict[int, list[RowT]] = defaultdict(list)
    for row in rows:
        grouped[row.receipt_id].append(row)
    return grouped

class RawExporter:
    def __init__(self, dataset: RetailDataset, rng: Generator) -> None:
        master, sales = dataset.master, dataset.sales
        self._master = master
        self._sales = sales
        self._rng = rng
        self._regions = by_key(master.regions, "region_id")
        self._cities = by_key(master.cities, "city_id")
        self._stores = by_key(master.stores, "store_id")
        self._categories = by_key(master.categories, "category_id")
        self._brands = by_key(master.brands, "brand_id")
        self._products = by_key(master.products, "product_id")
        self._customers = by_key(master.customers, "customer_id")
        self._campaigns = by_key(master.campaigns, "campaign_id")
        self._payment_codes = {method.payment_method_id: method.code for method in master.payment_methods}
        self._lines_by_receipt = group_by_receipt(sales.receipt_lines)
        self._payments_by_receipt = group_by_receipt(sales.payments)

    def export(self) -> list[RawTable]:
        return [
            self._store_registry(),
            self._product_catalog(),
            self._customer_registry(),
            self._campaign_calendar(),
            self._payment_method_list(),
            self._sales_line(),
            self._product_return_log()
        ]

    def _store_registry(self) -> RawTable:
        columns = ("store_no", "store_name", "store_type", "city_name", "region_name", "opened_on", "floor_area_m2")
        rows = [
            (store.store_id, store.name, store.store_type, *self._location(store.city_id), store.opened_on, store.floor_area_m2)
            for store in self._master.stores
        ]
        return RawTable("store_registry", columns, rows)

    def _product_catalog(self) -> RawTable:
        columns = ("product_no", "product_name", "category_name", "brand_name", "brand_origin_country", "list_price", "launched_on")
        rows = [
            (*self._product_columns(product.product_id, product.name), product.list_price, product.launched_on)
            for product in self._master.products
        ]
        return RawTable("product_catalog", columns, rows)

    def _customer_registry(self) -> RawTable:
        columns = ("customer_no", "full_name", "email", "phone", "segment", "city_name", "region_name", "registered_on")
        return RawTable("customer_registry", columns, [self._customer_row(customer) for customer in self._master.customers])

    def _customer_row(self, customer: Customer) -> tuple[Any, ...]:
        location = self._location(customer.city_id)
        return customer.customer_id, customer.full_name, customer.email, customer.phone, customer.segment, *location, customer.registered_on

    def _campaign_calendar(self) -> RawTable:
        columns = ("campaign_name", "discount_rate", "starts_on", "ends_on", "category_name")
        rows = [
            (campaign.name, campaign.discount_rate, campaign.starts_on, campaign.ends_on, self._category_name(campaign.category_id))
            for campaign in self._master.campaigns
        ]
        return RawTable("campaign_calendar", columns, rows)

    def _payment_method_list(self) -> RawTable:
        rows = [(method.code, method.name) for method in self._master.payment_methods]
        return RawTable("payment_method_list", ("payment_code", "payment_name"), rows)

    def _sales_line(self) -> RawTable:
        product_counts = Counter(line.product_id for line in self._sales.receipt_lines)
        varied_products = {product_id for product_id, _ in product_counts.most_common(VARIED_PRODUCT_COUNT)}
        rows: list[tuple[Any, ...]] = []
        for receipt in self._sales.receipts:
            header = self._receipt_header(receipt)
            payments = self._payments_text(receipt.receipt_id)
            for line in self._lines_by_receipt[receipt.receipt_id]:
                row = (*header, *self._line_columns(line, line.product_id in varied_products), payments)
                rows.extend([row, row] if self._rng.random() < DUPLICATE_ROW_RATE else [row])
        return RawTable("sales_line", SALES_LINE_COLUMNS, rows)

    def _product_return_log(self) -> RawTable:
        columns = ("receipt_no", "line_number", "product_no", "product_name", "returned_at", "quantity", "reason")
        product_by_line = {(line.receipt_id, line.line_number): self._products[line.product_id] for line in self._sales.receipt_lines}
        rows = []
        for product_return in self._sales.product_returns:
            receipt_id, line_number = product_return.receipt_id, product_return.line_number
            product = product_by_line[(receipt_id, line_number)]
            returned = (product_return.returned_at, product_return.quantity, product_return.reason)
            rows.append((receipt_id, line_number, product.product_id, product.name, *returned))
        return RawTable("product_return_log", columns, rows)

    def _payments_text(self, receipt_id: int) -> str:
        payments = self._payments_by_receipt[receipt_id]
        return PAYMENT_SEPARATOR.join(payment_token(self._payment_codes[payment.payment_method_id], payment) for payment in payments)

    def _receipt_header(self, receipt: Receipt) -> tuple[Any, ...]:
        store = self._stores[receipt.store_id]
        campaign = self._campaigns.get(receipt.campaign_id)
        campaign_columns = (campaign.name, campaign.discount_rate) if campaign else (None, None)
        store_columns = (store.store_id, store.name, store.store_type, *self._location(store.city_id))
        return receipt.receipt_id, receipt.issued_at, *store_columns, *self._customer_columns(receipt.customer_id), *campaign_columns

    def _customer_columns(self, customer_id: int | None) -> tuple[int | None, str | None, str | None]:
        if customer_id is None:
            return None, None, None
        format_index = int(self._rng.choice(len(PHONE_FORMATS), p=PHONE_FORMAT_WEIGHTS))
        return customer_id, self._customers[customer_id].full_name, phone_number(customer_id, format_index)

    def _line_columns(self, line: ReceiptLine, has_varied_name: bool) -> tuple[Any, ...]:
        product = self._products[line.product_id]
        name = self._varied_name(product.name) if has_varied_name else product.name
        product_columns = self._product_columns(product.product_id, name)
        return line.line_number, *product_columns, product.list_price, line.quantity, line.unit_price, line.discount_amount

    def _varied_name(self, name: str) -> str:
        variants = product_name_variants(name)
        return variants[int(self._rng.choice(len(variants), p=PRODUCT_NAME_VARIANT_WEIGHTS))]

    def _product_columns(self, product_id: int, name: str) -> tuple[int, str, str, str, str]:
        product = self._products[product_id]
        brand = self._brands[product.brand_id]
        return product.product_id, name, self._categories[product.category_id].name, brand.name, brand.origin_country

    def _location(self, city_id: int) -> tuple[str, str]:
        city = self._cities[city_id]
        return city.name, self._regions[city.region_id].name

    def _category_name(self, category_id: int | None) -> str | None:
        return self._categories[category_id].name if category_id is not None else None
