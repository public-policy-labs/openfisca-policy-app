"""Multilingual labels: a catalog maps ``language -> key -> text``.

No displayed text is hard-coded in the engine: tables and messages are built from catalog keys. The
default language (``fr``) is the reference; :meth:`Catalog.missing` lists the keys another language
still lacks, so a translation can be prepared incrementally (fallback: default language, then the key).
"""

from __future__ import annotations

from collections.abc import Mapping

DEFAULT_LANGUAGE = "fr"


class Catalog:
    """Texts by language and key, with fallback to the default language and then to the key itself.

    >>> c = Catalog({"fr": {"hello": "Bonjour {name}"}, "en": {}})
    >>> c.text("hello", "en", name="Ada")
    'Bonjour Ada'
    >>> c.missing("en")
    ['hello']
    """

    def __init__(self, texts: Mapping[str, Mapping[str, str]], default_language: str = DEFAULT_LANGUAGE):
        self.default_language = default_language
        self.texts = {language: dict(entries) for language, entries in texts.items()}
        self.texts.setdefault(default_language, {})

    @property
    def languages(self) -> tuple[str, ...]:
        return tuple(sorted(self.texts))

    def keys(self) -> set[str]:
        return set().union(*(set(entries) for entries in self.texts.values()))

    def text(self, key: str, language: str | None = None, **values) -> str:
        language = language or self.default_language
        template = self.texts.get(language, {}).get(key)
        if template is None:
            template = self.texts[self.default_language].get(key, key)
        return template.format(**values) if values else template

    def missing(self, language: str) -> list[str]:
        """Keys present in some language but absent from ``language`` (sorted)."""
        return sorted(self.keys() - set(self.texts.get(language, {})))

    def merged(self, other: Catalog) -> Catalog:
        """New catalog: ``self`` overridden by ``other`` (key by key, language by language)."""
        texts = {language: dict(entries) for language, entries in self.texts.items()}
        for language, entries in other.texts.items():
            texts.setdefault(language, {}).update(entries)
        return Catalog(texts, self.default_language)


#: Texts of the engine itself (column headers, validation messages). The French validation messages are
#: those of ``ceq_tunisie.moteur.validation`` word for word, so the Tunisian app is unchanged.
ENGINE_CATALOG = Catalog({
    "fr": {
        "column.aggregate": "Agrégat",
        "column.concept": "Concept",
        "column.decile": "Décile",
        "column.baseline": "Référence",
        "column.reform": "Réforme",
        "column.delta": "Écart",
        "column.delta_pct": "Écart (%)",
        "column.gini": "Gini",
        "column.headcount": "Taux de pauvreté",
        "unit.millions": "M {currency}/an",
        "unit.per_capita": "{currency}/an/tête",
        "column.instrument": "Instrument",
        "column.kakwani": "Kakwani",
        "column.winners_pct": "Gagnants (%)",
        "column.gain_over_5_pct": "Gagnants : plus de 5 % (%)",
        "column.losers_pct": "Perdants (%)",
        "column.loss_over_5_pct": "Perdants : plus de 5 % (%)",
        "column.unchanged_pct": "Inchangés (%)",
        "column.mean_change_per_capita": "Variation moyenne ({currency}/an/tête)",
        "error.parameter_not_found": "paramètre introuvable : {path} (à « {segment} »)",
        "error.not_a_number": "« {path} » : « {value} » n'est pas un nombre",
        "error.not_finite": "« {path} » : valeur non finie ({value})",
        "error.rate_out_of_range": "« {path} » : taux de {percent:g} %, hors de 0 à 100 %",
        "error.negative": "« {path} » : valeur négative ({value:g})",
        "error.thresholds_not_increasing": ("barème « {scale} » ({year}) : seuils non strictement croissants "
                                            "({thresholds})"),
        "error.unknown_country": "pays inconnu : {code} (pays installés : {installed})",
        "error.scale_not_reducible": ("{path} : le seuil {threshold} du barème de {source} n'est pas un seuil du "
                                      "barème de {target} ; remise au droit antérieur impossible sans changer le "
                                      "nombre de tranches"),
    },
    "en": {
        "column.aggregate": "Aggregate",
        "column.concept": "Concept",
        "column.decile": "Decile",
        "column.baseline": "Baseline",
        "column.reform": "Reform",
        "column.delta": "Delta",
        "column.delta_pct": "Delta (%)",
        "column.gini": "Gini",
        "column.headcount": "Poverty headcount",
        "unit.millions": "M {currency}/year",
        "unit.per_capita": "{currency}/year/capita",
        "column.instrument": "Instrument",
        "column.kakwani": "Kakwani",
        "column.winners_pct": "Winners (%)",
        "column.gain_over_5_pct": "Winners: over 5% (%)",
        "column.losers_pct": "Losers (%)",
        "column.loss_over_5_pct": "Losers: over 5% (%)",
        "column.unchanged_pct": "Unchanged (%)",
        "column.mean_change_per_capita": "Mean change ({currency}/year/capita)",
        "error.parameter_not_found": "parameter not found: {path} (at “{segment}”)",
        "error.not_a_number": "“{path}”: “{value}” is not a number",
        "error.not_finite": "“{path}”: non-finite value ({value})",
        "error.rate_out_of_range": "“{path}”: rate of {percent:g} %, outside 0 to 100 %",
        "error.negative": "“{path}”: negative value ({value:g})",
        "error.thresholds_not_increasing": ("scale “{scale}” ({year}): thresholds not strictly increasing "
                                            "({thresholds})"),
        "error.unknown_country": "unknown country: {code} (installed countries: {installed})",
        "error.scale_not_reducible": ("{path}: threshold {threshold} of the {source} scale is not a threshold "
                                      "of the {target} scale; going back to prior law needs a different number "
                                      "of brackets"),
    },
    "es": {
        "column.aggregate": "Agregado",
        "column.concept": "Concepto",
        "column.decile": "Decil",
        "column.baseline": "Escenario base",
        "column.reform": "Reforma",
        "column.delta": "Diferencia",
        "column.delta_pct": "Diferencia (%)",
        "column.gini": "Gini",
        "column.headcount": "Tasa de pobreza",
        "unit.millions": "M {currency}/año",
        "unit.per_capita": "{currency}/año/persona",
        "column.instrument": "Instrumento",
        "column.kakwani": "Kakwani",
        "column.winners_pct": "Ganadores (%)",
        "column.gain_over_5_pct": "Ganadores: más del 5 % (%)",
        "column.losers_pct": "Perdedores (%)",
        "column.loss_over_5_pct": "Perdedores: más del 5 % (%)",
        "column.unchanged_pct": "Sin cambio (%)",
        "column.mean_change_per_capita": "Variación media ({currency}/año/persona)",
        "error.parameter_not_found": "parámetro no encontrado: {path} (en «{segment}»)",
        "error.not_a_number": "«{path}»: «{value}» no es un número",
        "error.not_finite": "«{path}»: valor no finito ({value})",
        "error.rate_out_of_range": "«{path}»: tasa de {percent:g} %, fuera del rango de 0 a 100 %",
        "error.negative": "«{path}»: valor negativo ({value:g})",
        "error.thresholds_not_increasing": ("escala «{scale}» ({year}): umbrales no estrictamente crecientes "
                                            "({thresholds})"),
        "error.unknown_country": "país desconocido: {code} (países instalados: {installed})",
        "error.scale_not_reducible": ("{path}: el umbral {threshold} de la escala de {source} no es un umbral de la "
                                      "escala de {target}; no se puede volver a la ley anterior sin cambiar el número "
                                      "de tramos"),
    },
    "ar": {
        "column.aggregate": "المجمّع",
        "column.concept": "المفهوم",
        "column.decile": "العُشير",
        "column.baseline": "الوضع المرجعي",
        "column.reform": "الإصلاح",
        "column.delta": "الفارق",
        "column.delta_pct": "الفارق (%)",
        "column.gini": "جيني",
        "column.headcount": "نسبة الفقر",
        "unit.millions": "مليون {currency}/سنة",
        "unit.per_capita": "{currency}/سنة/فرد",
        "column.instrument": "الأداة",
        "column.kakwani": "كاكواني",
        "column.winners_pct": "الرابحون (%)",
        "column.gain_over_5_pct": "الرابحون: أكثر من 5% (%)",
        "column.losers_pct": "الخاسرون (%)",
        "column.loss_over_5_pct": "الخاسرون: أكثر من 5% (%)",
        "column.unchanged_pct": "دون تغيير (%)",
        "column.mean_change_per_capita": "متوسط التغيّر ({currency}/سنة/فرد)",
        "error.parameter_not_found": "مَعلَمة غير موجودة: {path} (عند «{segment}»)",
        "error.not_a_number": "«{path}»: «{value}» ليس عددًا",
        "error.not_finite": "«{path}»: قيمة غير منتهية ({value})",
        "error.rate_out_of_range": "«{path}»: نسبة {percent:g} %، خارج المجال من 0 إلى 100 %",
        "error.negative": "«{path}»: قيمة سالبة ({value:g})",
        "error.thresholds_not_increasing": ("جدول «{scale}» ({year}): عتبات غير تصاعدية تمامًا "
                                            "({thresholds})"),
        "error.unknown_country": "بلد غير معروف: {code} (البلدان المثبّتة: {installed})",
        "error.scale_not_reducible": ("{path}: العتبة {threshold} من جدول {source} ليست عتبة من جدول {target}؛ "
                                      "لا يمكن الرجوع إلى القانون السابق دون تغيير عدد الشرائح"),
    },
})
