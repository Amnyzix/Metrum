import json
from pathlib import Path

from metrum.analysis.atmosphere import analyze_atmosphere
from metrum.analysis.figures import analyze_figures
from metrum.analysis.rhymes import analyze_rhymes
from metrum.core.models import SyllableMode
from metrum.core.parser import PoemParser
from metrum.core.phonetics import enrich_poem_phonetics
from metrum.core.prosody import count_verse_syllables
from metrum.core.tokenizer import tokenize_poem


def _run_atmosphere(text: str):
    poem = PoemParser.parse(text)
    tokenize_poem(poem)
    enrich_poem_phonetics(poem)
    sylls = [
        count_verse_syllables(v, mode=SyllableMode.METRIC)
        for s in poem.stanzas
        for v in s.verses
    ]
    rhymes = analyze_rhymes(poem)
    figures = analyze_figures(poem)
    return analyze_atmosphere(poem, rhymes, figures, sylls)


def test_atmosphere_empty_poem():
    res = _run_atmosphere("")
    assert res.dominant_emotion is None
    assert res.emotions == []
    assert res.valence_arc == []


def test_atmosphere_emotions_and_negation():
    joy = _run_atmosphere(
        "Le soleil rit dans l'air léger du clair matin,\n"
        "Les oiseaux chantent fort sous la brise fleurie,\n"
        "Mon cœur danse de joie au milieu du jardin,\n"
        "Et le printemps sourit à la terre ravie !"
    )
    assert joy.dominant_emotion == "Joie"
    assert joy.emotions[0].spans
    assert joy.valence_arc[0].valence > 0
    assert joy.breath.exclamation_count == 1

    rage = _run_atmosphere(
        "Le tonnerre claque et frappe le roc noir,\n"
        "Le sang brûle de rage au fond de la bataille,\n"
        "La haine crie, brise le fer du désespoir,\n"
        "Et la tempête mord le cri de la muraille !"
    )
    assert rage.dominant_emotion == "Révolte"
    assert rage.valence_arc[0].valence < 0

    neg = _run_atmosphere("Il marche sans joie et sans peur dans la rue.")
    emo_keys = {e.key for e in neg.emotions}
    assert "joie" not in emo_keys
    assert "angoisse" not in emo_keys


def test_atmosphere_musicality_contrast():
    fluid = _run_atmosphere(
        "La lune lente illumine la vallée calme\n"
        "Le mur murmure un rêve en silence profond"
    )
    perc = _run_atmosphere(
        "Le pacte brutal claque, tape et pique\n"
        "Le roc craque et coupe le cap sec"
    )
    assert fluid.musicality.fluidity_balance < perc.musicality.fluidity_balance
    assert fluid.musicality.nasal_label in ("Peu nasal", "Modéré", "Très résonant")
    assert any(h.kind == "fluid" for h in fluid.musicality.highlights)
    assert any(h.kind == "percussive" for h in perc.musicality.highlights)


def test_atmosphere_sound_sense_alignment():
    rage_perc = _run_atmosphere(
        "Le pacte brutal claque, tape la colère,\n"
        "La haine pique et coupe le cri sec de rage !"
    )
    assert rage_perc.dominant_emotion == "Révolte"
    assert rage_perc.sound_sense.status in ("aligned", "neutral")
    assert rage_perc.sound_sense.detail

    tender_perc = _run_atmosphere(
        "Ton cœur doux palpite, capté par la tendresse,\n"
        "Petit pacte parfait qu'attaque tout baiser"
    )
    assert tender_perc.dominant_emotion == "Tendresse"
    assert tender_perc.sound_sense.status in ("aligned", "contrast", "neutral")
    assert tender_perc.sound_sense.detail


def test_atmosphere_ten_registers():
    seeds_path = Path("data/semantic_seeds_fr.json")
    seeds = json.loads(seeds_path.read_text(encoding="utf-8"))["emotion_seeds"]
    expected_keys = {
        "melancolie",
        "nostalgie",
        "tendresse",
        "passion",
        "joie",
        "espoir",
        "serenite",
        "merveille",
        "angoisse",
        "revolte",
    }
    assert set(seeds.keys()) == expected_keys
    all_words = [w for ws in seeds.values() for w in ws]
    assert len(all_words) == len(set(all_words))

    samples = {
        "Nostalgie": (
            "Je revois la maison de mon enfance ancienne,\n"
            "Les souvenirs d'antan reviennent dans le vent,\n"
            "Jadis nous riions tard, avant que l'oubli vienne\n"
            "Effacer les regrets d'un passé si vivant."
        ),
        "Passion": (
            "Ton baiser brûlant m'enivre d'une fièvre ardente,\n"
            "Je frémis dans l'étreinte et le vertige fou,\n"
            "Le désir me dévore, ivresse haletante,\n"
            "Et ma bouche cherche encore un ardent rendez-vous."
        ),
        "Espoir": (
            "Après l'hiver pesant renaît une promesse,\n"
            "Nous gardons le courage et la foi dans demain,\n"
            "L'avenir nous appelle et l'éclaircie se dresse\n"
            "Pour guider notre envol vers un autre chemin."
        ),
        "Sérénité": (
            "Sous le tilleul paisible où repose la plaine,\n"
            "La paix s'étend sans hâte et calme mon esprit,\n"
            "Tout respire l'harmonie et la quiétude pleine\n"
            "D'un soir tranquille où l'âme doucement s'endort."
        ),
        "Émerveillement": (
            "Devant l'immensité du ciel mystérieux,\n"
            "Je contemple en extase un miracle sublime,\n"
            "Toute cette splendeur enchante mes deux yeux\n"
            "Et la grâce infinie illumine l'abîme."
        ),
        "Angoisse": (
            "Un frisson glacé monte au bord du gouffre noir,\n"
            "Je tremble sous la peur d'un spectre qui me hante,\n"
            "L'effroi serre ma gorge et l'ombre du cauchemar\n"
            "M'entraîne vers le néant dans la nuit d'épouvante."
        ),
        "Mélancolie": (
            "Les sanglots longs des violons de l'automne\n"
            "Blessent mon cœur d'une langueur monotone,\n"
            "Je me souviens des jours anciens et je pleure."
        ),
    }
    for expected_label, text in samples.items():
        res = _run_atmosphere(text)
        assert res.dominant_emotion == expected_label, (
            f"Attendu {expected_label}, obtenu {res.dominant_emotion}"
        )


def test_atmosphere_enjambment_and_voice():
    correspondances = _run_atmosphere(
        "La Nature est un temple où de vivants piliers\n"
        "Laissent parfois sortir de confuses paroles ;\n"
        "L'homme y passe à travers des forêts de symboles\n"
        "Qui l'observent avec des regards familiers."
    )
    assert correspondances.breath.enjambments
    assert correspondances.breath.enjambments[0].from_verse == 1
    assert correspondances.breath.enjambments[0].to_verse == 2
    assert correspondances.breath.enjambments[0].spans
    assert correspondances.stanza_progression == []

    hugo = _run_atmosphere(
        "Demain, dès l'aube, à l'heure où blanchit la campagne,\n"
        "Je partirai. Vois-tu, je sais que tu m'attends.\n"
        "J'irai par la forêt, j'irai par la montagne.\n"
        "Je ne puis demeurer loin de toi plus longtemps.\n\n"
        "Je marcherai les yeux fixés sur mes pensées,\n"
        "Sans rien voir au dehors, sans entendre aucun bruit,\n"
        "Seul, inconnu, le dos courbé, les mains croisées,\n"
        "Triste, et le jour pour moi sera comme la nuit."
    )
    assert hugo.dominant_emotion == "Mélancolie"
    assert hugo.voice.stance_label == "Intime (je → tu)"
    assert hugo.voice.first_person > 0 and hugo.voice.second_person > 0
    assert "futur" in hugo.voice.dominant_tenses
    assert len(hugo.valence_arc) == 2
    assert len(hugo.stanza_progression) == 2
    assert hugo.stanza_progression[0].stanza_index == 1
    assert hugo.stanza_progression[1].stanza_index == 2
    assert hugo.stanza_progression[1].words
    assert len(hugo.breath.syllable_profile) == 8
