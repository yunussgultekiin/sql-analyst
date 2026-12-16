from datetime import date
from decimal import Decimal
from .model import ONLINE_STORE, PHYSICAL_STORE, BrandSpec, CampaignSpec, CategorySpec, PaymentMethodSpec, StoreSpec

CREDIT_CARD = "KK"
DEBIT_CARD = "BK"
CASH = "NAKIT"
SHOPPING_LOAN = "KREDI"
BANK_TRANSFER = "HAVALE"
GIFT_VOUCHER = "CEK"
CASH_ON_DELIVERY = "KAPIDA"
LOYALTY_POINTS = "PUAN"

REGION_BY_CITY: dict[str, str] = {
    "İstanbul": "Marmara",
    "Bursa": "Marmara",
    "Ankara": "İç Anadolu",
    "Konya": "İç Anadolu",
    "İzmir": "Ege",
    "Denizli": "Ege",
    "Antalya": "Akdeniz",
    "Adana": "Akdeniz"
}

STORES: tuple[StoreSpec, ...] = (
    StoreSpec("İstanbul Kadıköy", "İstanbul", PHYSICAL_STORE, date(2016, 4, 9), 1850, 1.35),
    StoreSpec("İstanbul Bakırköy", "İstanbul", PHYSICAL_STORE, date(2014, 10, 18), 2100, 1.40),
    StoreSpec("İstanbul Ümraniye", "İstanbul", PHYSICAL_STORE, date(2019, 3, 2), 1600, 1.20),
    StoreSpec("Ankara Çankaya", "Ankara", PHYSICAL_STORE, date(2015, 9, 12), 1900, 1.25),
    StoreSpec("Ankara Etimesgut", "Ankara", PHYSICAL_STORE, date(2021, 5, 22), 1200, 0.90),
    StoreSpec("İzmir Bornova", "İzmir", PHYSICAL_STORE, date(2017, 6, 3), 1700, 1.10),
    StoreSpec("Bursa Nilüfer", "Bursa", PHYSICAL_STORE, date(2018, 11, 10), 1400, 0.95),
    StoreSpec("Konya Selçuklu", "Konya", PHYSICAL_STORE, date(2025, 6, 14), 1100, 0.85),
    StoreSpec("Denizli Merkezefendi", "Denizli", PHYSICAL_STORE, date(2022, 2, 19), 950, 0.70),
    StoreSpec("Antalya Muratpaşa", "Antalya", PHYSICAL_STORE, date(2019, 9, 21), 1300, 0.95),
    StoreSpec("Adana Seyhan", "Adana", PHYSICAL_STORE, date(2020, 10, 3), 1250, 0.85),
    StoreSpec("Online Mağaza", "İstanbul", ONLINE_STORE, date(2018, 1, 15), None, 1.0)
)

SUMMER_PEAK: tuple[float, ...] = (0.2, 0.2, 0.35, 0.6, 1.2, 2.6, 3.2, 2.4, 0.8, 0.3, 0.2, 0.2)
WINTER_PEAK: tuple[float, ...] = (2.8, 2.4, 1.2, 0.4, 0.15, 0.1, 0.1, 0.1, 0.4, 1.4, 2.6, 3.0)
BACK_TO_SCHOOL: tuple[float, ...] = (0.9, 0.9, 0.9, 0.9, 0.9, 0.9, 1.0, 1.4, 1.8, 1.0, 1.0, 1.0)
HOLIDAY_SCREENS: tuple[float, ...] = (0.9, 0.9, 0.9, 0.9, 0.9, 1.0, 0.9, 0.9, 1.0, 1.0, 1.4, 1.2)

CATEGORIES: tuple[CategorySpec, ...] = (
    CategorySpec(
        "Televizyon",
        28,
        11_999,
        94_999,
        0.07,
        (
            '32" HD Smart TV',
            '43" Full HD Smart TV',
            '50" 4K UHD Smart TV',
            '55" 4K UHD Smart TV',
            '65" 4K QLED Smart TV',
            '75" 4K QLED Smart TV',
            '65" OLED Smart TV'
        ),
        HOLIDAY_SCREENS
    ),
    CategorySpec(
        "Cep Telefonu",
        30,
        6_999,
        84_999,
        0.11,
        ("64 GB Akıllı Telefon", "128 GB Akıllı Telefon", "256 GB Akıllı Telefon", "256 GB Pro Akıllı Telefon", "512 GB Ultra Akıllı Telefon")
    ),
    CategorySpec(
        "Dizüstü Bilgisayar",
        26,
        15_999,
        109_999,
        0.06,
        ('14" Ofis Dizüstü', '15.6" Ofis Dizüstü', '14" Ultrabook', '15.6" Oyun Dizüstü', '16" İş İstasyonu'),
        BACK_TO_SCHOOL
    ),
    CategorySpec(
        "Tablet",
        16,
        4_999,
        44_999,
        0.05,
        ('8" Tablet 64 GB', '10.1" Tablet 128 GB', '11" Tablet 256 GB', '12.4" Pro Tablet 256 GB'),
        BACK_TO_SCHOOL
    ),
    CategorySpec(
        "Ses ve Kulaklık",
        30,
        499,
        17_999,
        0.12,
        ("Kablolu Kulaklık", "Kablosuz Kulak İçi Kulaklık", "Bluetooth Hoparlör", "Gürültü Önleyici Kulaklık", "Soundbar", "Soundbar 5.1")
    ),
    CategorySpec(
        "Buzdolabı",
        20,
        21_999,
        94_999,
        0.04,
        ("No Frost Buzdolabı 480 L", "No Frost Buzdolabı 540 L", "Gardırop Tipi Buzdolabı 600 L", "Inverter Gardırop Buzdolabı 640 L")
    ),
    CategorySpec(
        "Çamaşır Makinesi",
        18,
        16_999,
        47_999,
        0.04,
        ("8 kg Çamaşır Makinesi", "9 kg Çamaşır Makinesi", "10 kg Inverter Çamaşır Makinesi", "Kurutmalı Çamaşır Makinesi")
    ),
    CategorySpec(
        "Bulaşık Makinesi",
        14,
        14_999,
        41_999,
        0.03,
        ("4 Programlı Bulaşık Makinesi", "5 Programlı Bulaşık Makinesi", "6 Programlı Bulaşık Makinesi", "Ankastre Bulaşık Makinesi")
    ),
    CategorySpec(
        "Klima",
        16,
        18_999,
        64_999,
        0.03,
        ("9000 BTU Inverter Klima", "12000 BTU Inverter Klima", "18000 BTU Inverter Klima", "24000 BTU Inverter Klima"),
        SUMMER_PEAK
    ),
    CategorySpec(
        "Isıtıcı",
        18,
        999,
        11_999,
        0.04,
        ("Fanlı Isıtıcı", "Halojen Isıtıcı", "Seramik Isıtıcı", "Konvektör Isıtıcı", "Yağlı Radyatör"),
        WINTER_PEAK
    ),
    CategorySpec(
        "Küçük Ev Aletleri",
        40,
        599,
        14_999,
        0.16,
        ("Su Isıtıcı", "Tost Makinesi", "Ütü", "Saç Kurutma Makinesi", "Blender Seti", "Türk Kahvesi Makinesi", "Airfryer", "Espresso Makinesi")
    ),
    CategorySpec("Elektrikli Süpürge", 16, 2_499, 34_999, 0.05, ("Torbalı Süpürge", "Torbasız Süpürge", "Dikey Şarjlı Süpürge", "Robot Süpürge")),
    CategorySpec(
        "Aksesuar",
        28,
        149,
        3_499,
        0.2,
        (
            "USB-C Şarj Kablosu",
            "Telefon Kılıfı",
            "Ekran Koruyucu",
            "HDMI Kablo",
            "Hızlı Şarj Adaptörü",
            "Kablosuz Mouse",
            "Powerbank 10000 mAh",
            "Duvar TV Askı Aparatı"
        )
    )
)

BRANDS: tuple[BrandSpec, ...] = (
    BrandSpec("Varnelo", "VR", "İtalya", ("Küçük Ev Aletleri", "Bulaşık Makinesi", "Çamaşır Makinesi", "Buzdolabı")),
    BrandSpec("Quintora", "QT", "Almanya", ("Buzdolabı", "Çamaşır Makinesi", "Bulaşık Makinesi", "Elektrikli Süpürge")),
    BrandSpec(
        "Melvorin",
        "ML",
        "Türkiye",
        ("Buzdolabı", "Çamaşır Makinesi", "Bulaşık Makinesi", "Klima", "Isıtıcı", "Televizyon", "Küçük Ev Aletleri")
    ),
    BrandSpec("Trelvik", "TK", "İsveç", ("Elektrikli Süpürge", "Küçük Ev Aletleri")),
    BrandSpec("Halvexa", "HX", "Güney Kore", ("Televizyon", "Cep Telefonu", "Tablet", "Ses ve Kulaklık", "Klima")),
    BrandSpec("Orbelin", "OB", "Japonya", ("Televizyon", "Ses ve Kulaklık", "Dizüstü Bilgisayar")),
    BrandSpec("Kiranta", "KR", "Türkiye", ("Isıtıcı", "Küçük Ev Aletleri", "Klima", "Aksesuar")),
    BrandSpec("Dovresta", "DV", "Çin", ("Cep Telefonu", "Tablet", "Aksesuar", "Ses ve Kulaklık", "Elektrikli Süpürge")),
    BrandSpec("Yelmora", "YL", "Türkiye", ("Televizyon", "Aksesuar", "Isıtıcı")),
    BrandSpec("Pexaron", "PX", "Tayvan", ("Dizüstü Bilgisayar", "Tablet", "Aksesuar")),
    BrandSpec("Lindqar", "LQ", "Hollanda", ("Küçük Ev Aletleri", "Ses ve Kulaklık")),
    BrandSpec("Tarvelo", "TL", "Fransa", ("Küçük Ev Aletleri", "Isıtıcı")),
    BrandSpec("Kenvaro", "KV", "Çin", ("Cep Telefonu", "Dizüstü Bilgisayar", "Klima", "Televizyon")),
    BrandSpec("Brisanta", "BS", "İspanya", ("Ses ve Kulaklık", "Aksesuar")),
    BrandSpec("Sorvanti", "SV", "ABD", ("Cep Telefonu", "Dizüstü Bilgisayar", "Tablet"))
)

CAMPAIGNS: tuple[CampaignSpec, ...] = (
    CampaignSpec("Yeni Yıl İndirimi", Decimal("0.100"), date(2025, 1, 2), date(2025, 1, 12), None),
    CampaignSpec("Kış Isıtıcı Fırsatı", Decimal("0.150"), date(2025, 1, 13), date(2025, 2, 28), "Isıtıcı"),
    CampaignSpec("Sevgililer Günü Fırsatı", Decimal("0.080"), date(2025, 2, 7), date(2025, 2, 14), "Ses ve Kulaklık"),
    CampaignSpec("Bahar Temizliği", Decimal("0.120"), date(2025, 3, 15), date(2025, 4, 15), "Elektrikli Süpürge"),
    CampaignSpec("Anneler Günü İndirimi", Decimal("0.100"), date(2025, 5, 1), date(2025, 5, 11), "Küçük Ev Aletleri"),
    CampaignSpec("Yaz Klima Kampanyası", Decimal("0.120"), date(2025, 6, 1), date(2025, 7, 31), "Klima"),
    CampaignSpec("Babalar Günü İndirimi", Decimal("0.080"), date(2025, 6, 6), date(2025, 6, 15), "Cep Telefonu"),
    CampaignSpec("Okula Dönüş", Decimal("0.100"), date(2025, 8, 20), date(2025, 9, 20), "Dizüstü Bilgisayar"),
    CampaignSpec("Beyaz Eşya Haftası", Decimal("0.120"), date(2025, 10, 6), date(2025, 10, 12), "Buzdolabı"),
    CampaignSpec("Kasım İndirimi", Decimal("0.200"), date(2025, 11, 1), date(2025, 11, 30), None),
    CampaignSpec("Yıl Sonu Fırsatları", Decimal("0.100"), date(2025, 12, 15), date(2025, 12, 31), None)
)

PAYMENT_METHODS: tuple[PaymentMethodSpec, ...] = (
    PaymentMethodSpec(CREDIT_CARD, "Kredi Kartı"),
    PaymentMethodSpec(DEBIT_CARD, "Banka Kartı"),
    PaymentMethodSpec(CASH, "Nakit"),
    PaymentMethodSpec(SHOPPING_LOAN, "Alışveriş Kredisi"),
    PaymentMethodSpec(BANK_TRANSFER, "Havale/EFT"),
    PaymentMethodSpec(GIFT_VOUCHER, "Hediye Çeki"),
    PaymentMethodSpec(CASH_ON_DELIVERY, "Kapıda Ödeme"),
    PaymentMethodSpec(LOYALTY_POINTS, "Sadakat Puanı")
)
