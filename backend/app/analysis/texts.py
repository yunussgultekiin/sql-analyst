from dataclasses import dataclass
from typing import Literal

Language = Literal["en", "tr"]

DEFAULT_LANGUAGE: Language = "en"

@dataclass(frozen=True)
class Texts:
    rows_label: str
    change_label: str
    peak_label: str
    top_category_label: str
    top_three_label: str
    period_range: str
    rows_basis: str
    measure_basis: str
    change_finding: str
    peak_finding: str
    increase_finding: str
    top_category_finding: str
    top_three_finding: str
    correlation_finding: str
    strong: str
    moderate: str
    positive: str
    negative: str
    outlier_finding: str
    right_skew_finding: str
    left_skew_finding: str
    missing_finding: str
    by_title: str
    by_two_title: str
    scatter_title: str
    correlation_title: str
    histogram_title: str
    count_axis: str
    categories_note: str
    rows_note: str
    small_measures_note: str
    two_label_note: str
    and_separator: str
    month_names: tuple[str, ...]

ENGLISH = Texts(
    rows_label="Rows",
    change_label="Change in {phrase}",
    peak_label="Peak {phrase}",
    top_category_label="Top {phrase}",
    top_three_label="Top 3 share",
    period_range="{first} → {last}",
    rows_basis="the returned rows",
    measure_basis="the {phrase} of the returned rows",
    change_finding="{name} changed by {change} from {first} to {last}.",
    peak_finding="{name} peaked in {peak_period} ({peak_value}) and was lowest in {trough_period} ({trough_value}).",
    increase_finding="Largest period-over-period increase in {phrase}: {from_period} → {to_period} ({change}).",
    top_category_finding="{category} accounts for {share} of {basis}.",
    top_three_finding="The top 3 {phrase} values account for {share} of {basis}.",
    correlation_finding="{first} and {second_phrase} show a {strength} {direction} correlation (Pearson {pearson:.2f}, Spearman {spearman:.2f}).",
    strong="strong",
    moderate="moderate",
    positive="positive",
    negative="negative",
    outlier_finding="Outliers detected in {columns}.",
    right_skew_finding="Strongly right-skewed: {columns}.",
    left_skew_finding="Strongly left-skewed: {columns}.",
    missing_finding="Missing values: {columns}.",
    by_title="{values} by {dimension_phrase}",
    by_two_title="{values} by {first_phrase} and {second_phrase}",
    scatter_title="{y} vs {x_phrase}",
    correlation_title="Correlation between measures",
    histogram_title="Distribution of {phrase}",
    count_axis="Count",
    categories_note="Top {limit} of {total} categories",
    rows_note="Top {limit} of {total} rows",
    small_measures_note="Not shown, too small next to {first_phrase}: {names}",
    two_label_note="Top {first_limit} of {first_total} {first_phrase} values, top {second_limit} of {second_total} {second_phrase} values",
    and_separator=" and ",
    month_names=("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
)

TURKISH = Texts(
    rows_label="Satır",
    change_label="{name} değişimi",
    peak_label="En yüksek {phrase}",
    top_category_label="En büyük {phrase}",
    top_three_label="İlk 3 payı",
    period_range="{first} → {last}",
    rows_basis="dönen satırların",
    measure_basis="dönen satırlardaki toplam {phrase} değerinin",
    change_finding="{name}, {first} ile {last} arasında {change} değişti.",
    peak_finding="{name} en yüksek {peak_period} döneminde ({peak_value}), en düşük {trough_period} döneminde ({trough_value}) oldu.",
    increase_finding="{name} için dönemler arası en büyük artış: {from_period} → {to_period} ({change}).",
    top_category_finding="{category}, {basis} {share} kadarını oluşturuyor.",
    top_three_finding="İlk 3 {phrase} değeri, {basis} {share} kadarını oluşturuyor.",
    correlation_finding=(
        "{first} ile {second_phrase} arasında {strength} {direction} korelasyon var "
        "(Pearson {pearson:.2f}, Spearman {spearman:.2f})."
    ),
    strong="güçlü",
    moderate="orta düzeyde",
    positive="pozitif",
    negative="negatif",
    outlier_finding="Aykırı değer bulunan sütunlar: {columns}.",
    right_skew_finding="Belirgin biçimde sağa çarpık: {columns}.",
    left_skew_finding="Belirgin biçimde sola çarpık: {columns}.",
    missing_finding="Eksik değerler: {columns}.",
    by_title="{dimension} bazında {values_phrase}",
    by_two_title="{first} ve {second_phrase} bazında {values_phrase}",
    scatter_title="{y} ve {x_phrase} ilişkisi",
    correlation_title="Ölçüler arasındaki korelasyon",
    histogram_title="{name} dağılımı",
    count_axis="Adet",
    categories_note="{total} kategoriden ilk {limit}",
    rows_note="{total} satırdan ilk {limit}",
    small_measures_note="{first} yanında çok küçük kaldığı için gösterilmedi: {names}",
    two_label_note="{first_total} {first_phrase} değerinden ilk {first_limit}, {second_total} {second_phrase} değerinden ilk {second_limit}",
    and_separator=" ve ",
    month_names=("Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara")
)

TEXTS: dict[Language, Texts] = {"en": ENGLISH, "tr": TURKISH}
