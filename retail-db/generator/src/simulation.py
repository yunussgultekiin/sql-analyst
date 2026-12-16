from collections import defaultdict
from dataclasses import astuple, dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import accumulate
import numpy as np
from numpy.random import Generator
from .master_data import MasterDataBuilder, category_specs, price_point
from .model import (
    CENTS_PER_LIRA,
    CORPORATE_SEGMENT,
    INDIVIDUAL_SEGMENT,
    PREMIUM_SEGMENT,
    Campaign,
    CategorySpec,
    Customer,
    MasterData,
    Payment,
    Product,
    ProductReturn,
    Receipt,
    ReceiptLine,
    RetailDataset,
    SalesLedger,
    Store,
    cents,
    money
)
from .reference_data import (
    BANK_TRANSFER,
    CASH,
    CASH_ON_DELIVERY,
    CREDIT_CARD,
    DEBIT_CARD,
    GIFT_VOUCHER,
    LOYALTY_POINTS,
    SHOPPING_LOAN,
    STORES
)
from .sampling import RandomStreams, weighted_choice, weighted_index
from .settings import SimulationSettings

MINUTES_PER_HOUR = 60
SECONDS_PER_MINUTE = 60
PER_MILLE = 1000
MONTHLY_INFLATION: tuple[float, ...] = (0.0, 0.023, 0.025, 0.030, 0.015, 0.014, 0.021, 0.020, 0.032, 0.025, 0.009, 0.010)
STORE_TRAFFIC_WEIGHTS = {spec.name: spec.traffic_weight for spec in STORES}
PHYSICAL_MONTHLY_TRAFFIC: tuple[float, ...] = (0.80, 0.75, 0.85, 0.90, 0.95, 1.00, 1.05, 1.00, 0.95, 0.95, 1.50, 1.25)
ONLINE_MONTHLY_TRAFFIC: tuple[float, ...] = (0.80, 0.75, 0.85, 0.90, 0.95, 0.95, 1.00, 0.95, 0.95, 1.00, 1.75, 1.30)
PHYSICAL_WEEKDAY_TRAFFIC: tuple[float, ...] = (0.85, 0.85, 0.90, 0.95, 1.10, 1.35, 1.20)
ONLINE_WEEKDAY_TRAFFIC: tuple[float, ...] = (1.05, 1.00, 1.00, 1.00, 0.95, 0.95, 1.10)
PHYSICAL_HOURLY_TRAFFIC: dict[int, float] = {
    10: 0.04,
    11: 0.06,
    12: 0.07,
    13: 0.08,
    14: 0.08,
    15: 0.08,
    16: 0.09,
    17: 0.10,
    18: 0.11,
    19: 0.11,
    20: 0.10,
    21: 0.08
}
ONLINE_HOURLY_TRAFFIC: dict[int, float] = {
    0: 0.020,
    1: 0.012,
    2: 0.008,
    3: 0.006,
    4: 0.005,
    5: 0.006,
    6: 0.012,
    7: 0.022,
    8: 0.035,
    9: 0.045,
    10: 0.052,
    11: 0.055,
    12: 0.058,
    13: 0.057,
    14: 0.055,
    15: 0.054,
    16: 0.054,
    17: 0.056,
    18: 0.060,
    19: 0.066,
    20: 0.072,
    21: 0.074,
    22: 0.063,
    23: 0.018
}
SEGMENT_ACTIVITY: dict[str, float] = {INDIVIDUAL_SEGMENT: 1.0, PREMIUM_SEGMENT: 1.8, CORPORATE_SEGMENT: 1.4}
ACTIVITY_SHAPE = 0.7
IDENTIFIED_IN_STORE_SHARE = 0.58
HOME_CITY_SHARE = 0.85
IN_STORE_ATTEMPTS = 8
ONLINE_ATTEMPTS = 1000
IN_STORE_EXTRA_LINES_MEAN = 1.35
ONLINE_EXTRA_LINES_MEAN = 1.15
MAX_EXTRA_LINES = 7
MULTI_UNIT_PRICE_LIMIT_CENTS = 200_000
CONSUMER_MULTI_UNIT = ((1, 2, 3), (0.78, 0.17, 0.05))
CORPORATE_MULTI_UNIT = ((1, 2, 3, 5), (0.40, 0.30, 0.20, 0.10))
CAMPAIGN_UPTAKE = 0.75
POPULARITY_NOISE = 0.25
IN_STORE_PRIMARY_PAYMENT_WEIGHTS: dict[str, float] = {CREDIT_CARD: 0.58, DEBIT_CARD: 0.20, CASH: 0.15, SHOPPING_LOAN: 0.06, BANK_TRANSFER: 0.01}
ONLINE_PRIMARY_PAYMENT_WEIGHTS: dict[str, float] = {
    CREDIT_CARD: 0.66,
    DEBIT_CARD: 0.12,
    BANK_TRANSFER: 0.07,
    CASH_ON_DELIVERY: 0.09,
    SHOPPING_LOAN: 0.06
}
FALLBACK_PAYMENT_METHOD = CREDIT_CARD
CARD_CODES = frozenset({CREDIT_CARD, DEBIT_CARD})
CREDIT_CARD_INSTALLMENTS: tuple[tuple[int, float], ...] = ((2, 0.10), (3, 0.30), (4, 0.10), (6, 0.25), (9, 0.15), (12, 0.10))
SHOPPING_LOAN_INSTALLMENTS: tuple[tuple[int, float], ...] = ((6, 0.20), (9, 0.15), (12, 0.35), (18, 0.15), (24, 0.15))
LOYALTY_POINTS_SHARE = 0.05
GIFT_VOUCHER_SHARE = 0.025
CASH_SPLIT_SHARE = 0.03
GIFT_VOUCHER_THRESHOLD = LOYALTY_POINTS_SHARE + GIFT_VOUCHER_SHARE
CASH_SPLIT_THRESHOLD = GIFT_VOUCHER_THRESHOLD + CASH_SPLIT_SHARE
GIFT_VOUCHER_VALUES_LIRA: tuple[int, ...] = (250, 500, 1000)
LOYALTY_POINTS_MINIMUM_LIRA = 50
LOYALTY_POINTS_MAXIMUM_LIRA = 800
CASH_SPLIT_MINIMUM_CENTS = 200_000
CASH_SPLIT_STEP_CENTS = 10_000
CASH_SPLIT_MAXIMUM_FRACTION = 2
SHOPPING_LOAN_MINIMUM_CENTS = 1_000_000
CASH_ON_DELIVERY_MAXIMUM_CENTS = 2_500_000
CASH_MAXIMUM_CENTS = 5_000_000
INSTALLMENT_MINIMUM_CENTS = 200_000
INSTALLMENT_SHARE = 0.35
CONTACTLESS_LIMIT_CENTS = 150_000
CONTACTLESS_SHARE_BELOW_LIMIT = 0.90
CONTACTLESS_SHARE_ABOVE_LIMIT = 0.45
IN_STORE_RETURN_RATE = 0.025
ONLINE_RETURN_RATE = 0.07
IN_STORE_RETURN_REASONS: tuple[str, ...] = ("Arızalı ürün", "Fikir değişikliği", "Beklentiyi karşılamadı")
ONLINE_RETURN_REASONS: tuple[str, ...] = ("Arızalı ürün", "Fikir değişikliği", "Beklentiyi karşılamadı", "Hasarlı teslimat", "Yanlış ürün gönderimi")
MAX_RETURN_DAYS = 14
SERVICE_OPENING_HOUR = 10
SERVICE_CLOSING_HOUR = 21

def days_of_year(year: int) -> list[date]:
    first_day = date(year, 1, 1)
    return [first_day + timedelta(days=offset) for offset in range((date(year + 1, 1, 1) - first_day).days)]

def clock(day: date, hour: int, minute: int, second: int) -> datetime:
    return datetime.combine(day, time(hour, minute, second))

class PriceIndex:
    def __init__(self, monthly_inflation: tuple[float, ...] = MONTHLY_INFLATION) -> None:
        self._levels = list(accumulate(monthly_inflation, lambda level, rate: level * (1 + rate), initial=1.0))[1:]

    def unit_price_cents(self, list_price_cents: int, launched_on: date, sold_on: date) -> int:
        base_month = launched_on.month if launched_on.year == sold_on.year else 1
        ratio = self._levels[sold_on.month - 1] / self._levels[base_month - 1]
        return price_point(list_price_cents * ratio)

@dataclass(frozen=True, slots=True)
class ReceiptSlot:
    issued_at: datetime
    store: Store

@dataclass(frozen=True)
class ChannelProfile:
    monthly: tuple[float, ...]
    weekday: tuple[float, ...]
    hourly: dict[int, float]

class TrafficModel:
    def __init__(self, settings: SimulationSettings, stores: list[Store], rng: Generator) -> None:
        self._settings = settings
        self._stores = stores
        self._rng = rng
        self._days = days_of_year(settings.year)
        self._physical_profile = ChannelProfile(PHYSICAL_MONTHLY_TRAFFIC, PHYSICAL_WEEKDAY_TRAFFIC, PHYSICAL_HOURLY_TRAFFIC)
        self._online_profile = ChannelProfile(ONLINE_MONTHLY_TRAFFIC, ONLINE_WEEKDAY_TRAFFIC, ONLINE_HOURLY_TRAFFIC)

    def slots(self) -> list[ReceiptSlot]:
        online_target = round(self._settings.target_receipts * self._settings.online_receipt_share)
        physical_stores = [store for store in self._stores if not store.is_online]
        online_stores = [store for store in self._stores if store.is_online]
        slots = self._channel_slots(physical_stores, self._settings.target_receipts - online_target, self._physical_profile)
        slots += self._channel_slots(online_stores, online_target, self._online_profile)
        return sorted(slots, key=lambda slot: (slot.issued_at, slot.store.store_id))

    def _channel_slots(self, stores: list[Store], target: int, profile: ChannelProfile) -> list[ReceiptSlot]:
        weights = np.array([[self._expected_weight(store, day, profile) for day in self._days] for store in stores])
        counts = self._rng.poisson(weights * target / weights.sum())
        hours = np.array(list(profile.hourly))
        hour_probabilities = np.array(list(profile.hourly.values())) / sum(profile.hourly.values())
        slots = []
        for (store_index, day_index), count in np.ndenumerate(counts):
            slots.extend(self._day_slots(stores[store_index], self._days[day_index], int(count), hours, hour_probabilities))
        return slots

    def _expected_weight(self, store: Store, day: date, profile: ChannelProfile) -> float:
        if day < store.opened_on:
            return 0.0
        return STORE_TRAFFIC_WEIGHTS[store.name] * profile.monthly[day.month - 1] * profile.weekday[day.weekday()]

    def _day_slots(self, store: Store, day: date, count: int, hours: np.ndarray, hour_probabilities: np.ndarray) -> list[ReceiptSlot]:
        chosen_hours = self._rng.choice(hours, size=count, p=hour_probabilities)
        minutes = self._rng.integers(0, MINUTES_PER_HOUR, size=count)
        seconds = self._rng.integers(0, SECONDS_PER_MINUTE, size=count)
        return [
            ReceiptSlot(clock(day, int(hour), int(minute), int(second)), store)
            for hour, minute, second in zip(chosen_hours, minutes, seconds)
        ]

@dataclass(frozen=True)
class WeightedPool:
    customers: list[Customer]
    cumulative: np.ndarray

class CustomerSampler:
    def __init__(self, customers: list[Customer], rng: Generator) -> None:
        self._rng = rng
        activity = {customer.customer_id: self._rng.gamma(ACTIVITY_SHAPE) * SEGMENT_ACTIVITY[customer.segment] for customer in customers}
        by_city: defaultdict[int, list[Customer]] = defaultdict(list)
        for customer in customers:
            by_city[customer.city_id].append(customer)
        self._everyone = self._pool(customers, activity)
        self._by_city = {city_id: self._pool(members, activity) for city_id, members in by_city.items()}

    def pick(self, store: Store, day: date) -> Customer | None:
        if store.is_online:
            return self._sample(self._everyone, day, ONLINE_ATTEMPTS)
        if self._rng.random() >= IDENTIFIED_IN_STORE_SHARE:
            return None
        pool = self._by_city.get(store.city_id, self._everyone) if self._rng.random() < HOME_CITY_SHARE else self._everyone
        return self._sample(pool, day, IN_STORE_ATTEMPTS)

    def _sample(self, pool: WeightedPool, day: date, attempts: int) -> Customer | None:
        for _ in range(attempts):
            customer = pool.customers[weighted_index(self._rng, pool.cumulative)]
            if customer.registered_on <= day:
                return customer
        return None

    def _pool(self, customers: list[Customer], activity: dict[int, float]) -> WeightedPool:
        return WeightedPool(customers, np.cumsum([activity[customer.customer_id] for customer in customers]))

@dataclass(frozen=True, slots=True)
class LineDraft:
    product: Product
    quantity: int
    unit_price_cents: int
    discount_cents: int = 0

    @property
    def gross_cents(self) -> int:
        return self.quantity * self.unit_price_cents

    @property
    def net_cents(self) -> int:
        return self.gross_cents - self.discount_cents

class ProductSampler:
    def __init__(self, products: list[Product], category_specs: dict[int, CategorySpec], rng: Generator) -> None:
        self._products = products
        self._rng = rng
        self._popularity = self._popularity_weights(products, category_specs)
        self._seasonality = np.array([category_specs[product.category_id].seasonality for product in products])
        self._launch_ordinals = np.array([product.launched_on.toordinal() for product in products])
        self._cumulative_by_day: dict[date, np.ndarray] = {}

    def sample(self, day: date, size: int) -> list[Product]:
        cumulative = self._cumulative(day)
        chosen: dict[int, None] = {}
        while len(chosen) < size:
            chosen.setdefault(weighted_index(self._rng, cumulative))
        return [self._products[index] for index in chosen]

    def _cumulative(self, day: date) -> np.ndarray:
        if day not in self._cumulative_by_day:
            weights = self._popularity * self._seasonality[:, day.month - 1] * (self._launch_ordinals <= day.toordinal())
            self._cumulative_by_day[day] = np.cumsum(weights)
        return self._cumulative_by_day[day]

    def _popularity_weights(self, products: list[Product], category_specs: dict[int, CategorySpec]) -> np.ndarray:
        weights = np.zeros(len(products))
        for category_id, spec in category_specs.items():
            indexes = np.array([index for index, product in enumerate(products) if product.category_id == category_id])
            log_prices = np.log([float(products[index].list_price) for index in indexes])
            noisy_log_prices = log_prices + self._rng.normal(0, POPULARITY_NOISE, len(indexes))
            ranks = np.argsort(np.argsort(noisy_log_prices)) + 1
            zipf = 1.0 / ranks
            weights[indexes] = spec.demand_share * zipf / zipf.sum()
        return weights

class BasketBuilder:
    def __init__(self, sampler: ProductSampler, price_index: PriceIndex, rng: Generator) -> None:
        self._sampler = sampler
        self._price_index = price_index
        self._rng = rng

    def lines(self, day: date, is_online: bool, customer: Customer | None) -> list[LineDraft]:
        extra_lines_mean = ONLINE_EXTRA_LINES_MEAN if is_online else IN_STORE_EXTRA_LINES_MEAN
        size = 1 + min(int(self._rng.poisson(extra_lines_mean)), MAX_EXTRA_LINES)
        is_corporate = customer is not None and customer.is_corporate
        return [self._line(product, day, is_corporate) for product in self._sampler.sample(day, size)]

    def _line(self, product: Product, day: date, is_corporate: bool) -> LineDraft:
        unit_price_cents = self._price_index.unit_price_cents(cents(product.list_price), product.launched_on, day)
        return LineDraft(product, self._quantity(unit_price_cents, is_corporate), unit_price_cents)

    def _quantity(self, unit_price_cents: int, is_corporate: bool) -> int:
        if unit_price_cents >= MULTI_UNIT_PRICE_LIMIT_CENTS:
            return 1
        quantities, probabilities = CORPORATE_MULTI_UNIT if is_corporate else CONSUMER_MULTI_UNIT
        return int(self._rng.choice(quantities, p=probabilities))

class CampaignSelector:
    def __init__(self, campaigns: list[Campaign], rng: Generator) -> None:
        self._campaigns = campaigns
        self._rng = rng

    def apply(self, day: date, lines: list[LineDraft]) -> tuple[Campaign | None, list[LineDraft]]:
        candidates = [
            campaign
            for campaign in self._campaigns
            if campaign.is_active_on(day) and any(self._is_eligible(campaign, line) for line in lines)
        ]
        if not candidates or self._rng.random() >= CAMPAIGN_UPTAKE:
            return None, lines
        campaign = max(candidates, key=lambda candidate: (candidate.discount_rate, -candidate.campaign_id))
        return campaign, [self._discounted(campaign, line) if self._is_eligible(campaign, line) else line for line in lines]

    def _is_eligible(self, campaign: Campaign, line: LineDraft) -> bool:
        return campaign.category_id is None or campaign.category_id == line.product.category_id

    def _discounted(self, campaign: Campaign, line: LineDraft) -> LineDraft:
        rate_per_mille = int(campaign.discount_rate * PER_MILLE)
        return replace(line, discount_cents=(line.gross_cents * rate_per_mille + PER_MILLE // 2) // PER_MILLE)

@dataclass(frozen=True, slots=True)
class PaymentDraft:
    method_code: str
    amount_cents: int
    installment_count: int = 1
    is_contactless: bool = False

class PaymentPlanner:
    def __init__(self, rng: Generator) -> None:
        self._rng = rng

    def plan(self, total_cents: int, is_online: bool, customer: Customer | None) -> list[PaymentDraft]:
        partial = self._partial_payment(total_cents, is_online, customer)
        if partial is None:
            return [self._primary_payment(total_cents, is_online, customer, None)]
        remaining_cents = total_cents - partial.amount_cents
        if remaining_cents == 0:
            return [partial]
        return [partial, self._primary_payment(remaining_cents, is_online, customer, partial.method_code)]

    def _partial_payment(self, total_cents: int, is_online: bool, customer: Customer | None) -> PaymentDraft | None:
        draw = self._rng.random()
        if draw < LOYALTY_POINTS_SHARE:
            return self._loyalty_points(total_cents) if customer is not None else None
        if draw < GIFT_VOUCHER_THRESHOLD:
            return self._gift_voucher(total_cents)
        if draw < CASH_SPLIT_THRESHOLD and not is_online and total_cents >= CASH_SPLIT_MINIMUM_CENTS:
            return self._cash_split(total_cents)
        return None

    def _loyalty_points(self, total_cents: int) -> PaymentDraft:
        points_lira = int(self._rng.integers(LOYALTY_POINTS_MINIMUM_LIRA, LOYALTY_POINTS_MAXIMUM_LIRA + 1))
        return PaymentDraft(LOYALTY_POINTS, min(total_cents, points_lira * CENTS_PER_LIRA))

    def _gift_voucher(self, total_cents: int) -> PaymentDraft:
        voucher_lira = int(self._rng.choice(GIFT_VOUCHER_VALUES_LIRA))
        return PaymentDraft(GIFT_VOUCHER, min(total_cents, voucher_lira * CENTS_PER_LIRA))

    def _cash_split(self, total_cents: int) -> PaymentDraft:
        maximum_steps = total_cents // (CASH_SPLIT_MAXIMUM_FRACTION * CASH_SPLIT_STEP_CENTS)
        return PaymentDraft(CASH, int(self._rng.integers(1, maximum_steps + 1)) * CASH_SPLIT_STEP_CENTS)

    def _primary_payment(self, amount_cents: int, is_online: bool, customer: Customer | None, partial_code: str | None) -> PaymentDraft:
        code = self._primary_method(amount_cents, is_online, customer, partial_code)
        return PaymentDraft(code, amount_cents, self._installments(code, amount_cents), self._is_contactless(code, amount_cents, is_online))

    def _primary_method(self, amount_cents: int, is_online: bool, customer: Customer | None, partial_code: str | None) -> str:
        weights = ONLINE_PRIMARY_PAYMENT_WEIGHTS if is_online else IN_STORE_PRIMARY_PAYMENT_WEIGHTS
        code = str(weighted_choice(self._rng, weights))
        is_corporate = customer is not None and customer.is_corporate
        is_not_allowed = (
            code == partial_code
            or (code == SHOPPING_LOAN and amount_cents < SHOPPING_LOAN_MINIMUM_CENTS)
            or (code == CASH_ON_DELIVERY and amount_cents > CASH_ON_DELIVERY_MAXIMUM_CENTS)
            or (code == CASH and amount_cents > CASH_MAXIMUM_CENTS)
            or (code == BANK_TRANSFER and not is_online and not is_corporate)
        )
        return FALLBACK_PAYMENT_METHOD if is_not_allowed else code

    def _installments(self, code: str, amount_cents: int) -> int:
        if code == SHOPPING_LOAN:
            return self._weighted_count(SHOPPING_LOAN_INSTALLMENTS)
        if code != CREDIT_CARD or amount_cents < INSTALLMENT_MINIMUM_CENTS or self._rng.random() >= INSTALLMENT_SHARE:
            return 1
        return self._weighted_count(CREDIT_CARD_INSTALLMENTS)

    def _weighted_count(self, options: tuple[tuple[int, float], ...]) -> int:
        counts, probabilities = zip(*options)
        return int(self._rng.choice(counts, p=probabilities))

    def _is_contactless(self, code: str, amount_cents: int, is_online: bool) -> bool:
        if is_online or code not in CARD_CODES:
            return False
        share = CONTACTLESS_SHARE_BELOW_LIMIT if amount_cents <= CONTACTLESS_LIMIT_CENTS else CONTACTLESS_SHARE_ABOVE_LIMIT
        return bool(self._rng.random() < share)

@dataclass(frozen=True, slots=True)
class ReturnDraft:
    line_number: int
    returned_at: datetime
    quantity: int
    reason: str

class ReturnSimulator:
    def __init__(self, year: int, rng: Generator) -> None:
        self._last_day = date(year, 12, 31)
        self._rng = rng

    def returns_for(self, issued_at: datetime, is_online: bool, lines: list[LineDraft]) -> list[ReturnDraft]:
        rate = ONLINE_RETURN_RATE if is_online else IN_STORE_RETURN_RATE
        reasons = ONLINE_RETURN_REASONS if is_online else IN_STORE_RETURN_REASONS
        drafts = []
        for line_number, line in enumerate(lines, start=1):
            if self._rng.random() >= rate:
                continue
            returned_at = self._returned_at(issued_at)
            if returned_at.date() > self._last_day:
                continue
            quantity = int(self._rng.integers(1, line.quantity + 1))
            drafts.append(ReturnDraft(line_number, returned_at, quantity, str(self._rng.choice(reasons))))
        return drafts

    def _returned_at(self, issued_at: datetime) -> datetime:
        return_day = issued_at.date() + timedelta(days=int(self._rng.integers(1, MAX_RETURN_DAYS + 1)))
        hour = int(self._rng.integers(SERVICE_OPENING_HOUR, SERVICE_CLOSING_HOUR + 1))
        minute = int(self._rng.integers(0, MINUTES_PER_HOUR))
        second = int(self._rng.integers(0, SECONDS_PER_MINUTE))
        return clock(return_day, hour, minute, second)

class SalesSimulator:
    def __init__(self, settings: SimulationSettings, master: MasterData, streams: RandomStreams) -> None:
        sampler = ProductSampler(master.products, category_specs(master.categories), streams.baskets)
        self._traffic = TrafficModel(settings, master.stores, streams.traffic)
        self._customers = CustomerSampler(master.customers, streams.customers)
        self._baskets = BasketBuilder(sampler, PriceIndex(), streams.baskets)
        self._campaigns = CampaignSelector(master.campaigns, streams.baskets)
        self._payments = PaymentPlanner(streams.payments)
        self._returns = ReturnSimulator(settings.year, streams.returns)
        self._payment_method_ids = {method.code: method.payment_method_id for method in master.payment_methods}

    def simulate(self) -> SalesLedger:
        ledger = SalesLedger()
        for receipt_id, slot in enumerate(self._traffic.slots(), start=1):
            self._record_receipt(ledger, receipt_id, slot)
        return ledger

    def _record_receipt(self, ledger: SalesLedger, receipt_id: int, slot: ReceiptSlot) -> None:
        day = slot.issued_at.date()
        is_online = slot.store.is_online
        customer = self._customers.pick(slot.store, day)
        campaign, lines = self._campaigns.apply(day, self._baskets.lines(day, is_online, customer))
        customer_id = customer.customer_id if customer else None
        campaign_id = campaign.campaign_id if campaign else None
        ledger.receipts.append(Receipt(receipt_id, slot.store.store_id, customer_id, campaign_id, slot.issued_at))
        ledger.receipt_lines.extend(self._receipt_line(receipt_id, line_number, line) for line_number, line in enumerate(lines, start=1))
        for draft in self._payments.plan(sum(line.net_cents for line in lines), is_online, customer):
            ledger.payments.append(self._payment(len(ledger.payments) + 1, receipt_id, draft))
        for draft in self._returns.returns_for(slot.issued_at, is_online, lines):
            ledger.product_returns.append(ProductReturn(len(ledger.product_returns) + 1, receipt_id, *astuple(draft)))

    def _payment(self, payment_id: int, receipt_id: int, draft: PaymentDraft) -> Payment:
        method_id = self._payment_method_ids[draft.method_code]
        return Payment(payment_id, receipt_id, method_id, money(draft.amount_cents), draft.installment_count, draft.is_contactless)

    def _receipt_line(self, receipt_id: int, line_number: int, line: LineDraft) -> ReceiptLine:
        return ReceiptLine(receipt_id, line_number, line.product.product_id, line.quantity, money(line.unit_price_cents), money(line.discount_cents))

class RetailSimulator:
    def __init__(self, settings: SimulationSettings, streams: RandomStreams) -> None:
        self._settings = settings
        self._streams = streams

    def simulate(self) -> RetailDataset:
        master = MasterDataBuilder(self._settings, self._streams).build()
        return RetailDataset(master, SalesSimulator(self._settings, master, self._streams).simulate())
