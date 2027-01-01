from metrum.analysis.form.models import FormSpec

METER_NAMES: dict[int, str] = {
    1: "Monosyllabe",
    2: "Dissyllabe",
    3: "Trisyllabe",
    4: "Tétrasyllabe",
    5: "Pentasyllabe",
    6: "Hexasyllabe",
    7: "Heptasyllabe",
    8: "Octosyllabe",
    9: "Ennéasyllabe",
    10: "Décasyllabe",
    11: "Hendécasyllabe",
    12: "Alexandrin",
}

STANZA_SINGLE_NAMES: dict[int, tuple[str, str]] = {
    2: ("Distique", "Suite de distiques"),
    3: ("Tercet", "Suite de tercets"),
    4: ("Quatrain", "Suite de quatrains"),
    5: ("Quintil", "Suite de quintils"),
    6: ("Sizain", "Suite de sizains"),
    8: ("Huitain", "Suite de huitains"),
    10: ("Dizain", "Suite de dizains"),
}

FORM_SPECS: dict[str, FormSpec] = {
    "libre": FormSpec(
        form_id="libre",
        label="Poème libre",
        rules_summary=(
            "Aucune contrainte imposée ; vous pouvez fixer un mètre seul si souhaité."
        ),
    ),
    "haiku": FormSpec(
        form_id="haiku",
        label="Haïku",
        rules_summary="1 strophe de 3 vers en 5–7–5 syllabes (sans rimes exigées).",
        fixed_syllables=(5, 7, 5),
        expected_stanzas=((3,),),
    ),
    "tanka": FormSpec(
        form_id="tanka",
        label="Tanka",
        rules_summary=(
            "5 vers (1 strophe ou 3 + 2) en 5–7–5–7–7 syllabes (sans rimes exigées)."
        ),
        fixed_syllables=(5, 7, 5, 7, 7),
        expected_stanzas=((5,), (3, 2)),
    ),
    "sonnet": FormSpec(
        form_id="sonnet",
        label="Sonnet classique",
        rules_summary=(
            "4 strophes (4–4–3–3), quatrains ABBA ABBA, "
            "tercets CCD EDE (français) ou CCD EED (italien)."
        ),
        expected_stanzas=((4, 4, 3, 3),),
        check_gender_alternation=True,
    ),
    "sonnet_libre": FormSpec(
        form_id="sonnet_libre",
        label="Sonnet libre",
        rules_summary=(
            "4 strophes (4–4–3–3, 14 vers) rimées sans imposer "
            "ABBA ABBA ni CCD EDE."
        ),
        expected_stanzas=((4, 4, 3, 3),),
    ),
    "quatrains": FormSpec(
        form_id="quatrains",
        label="Quatrains",
        rules_summary=(
            "Strophes de 4 vers à rimes régulières (ABAB, ABBA, AABB ou AAAA)."
        ),
        uniform_stanza_size=4,
        check_gender_alternation=True,
    ),
    "distiques": FormSpec(
        form_id="distiques",
        label="Distiques",
        rules_summary="Strophes de 2 vers rimant ensemble (rimes suivies AA, BB…).",
        uniform_stanza_size=2,
        check_gender_alternation=True,
    ),
}


def format_meter_label(meter: str | int) -> str:
    """Retourne un libellé lisible pour un mètre (ex. ``12 -> Alexandrin (12)``)."""
    if meter == "libre":
        return "Libre"
    if meter == "isometric":
        return "Isométrique"
    if isinstance(meter, int):
        name = METER_NAMES.get(meter)
        return f"{name} ({meter})" if name else f"{meter} syllabes"
    return str(meter)
