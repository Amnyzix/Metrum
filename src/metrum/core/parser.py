from metrum.core.models import Poem, Stanza, Verse


class PoemParser:
    @staticmethod
    def parse(source_text: str) -> Poem:
        poem = Poem(source_text, [], None)

        verses = []
        stanza_id = 1
        verse_id = 1

        for line_no, line in enumerate(source_text.splitlines(), start=1):
            line = line.strip()
            if line == "":
                if verses:
                    poem.stanzas.append(Stanza(stanza_id, verses))
                    verses = []
                    stanza_id += 1
            else:
                verses.append(Verse(verse_id, line, line_number=line_no))
                verse_id += 1

        if verses:
            poem.stanzas.append(Stanza(stanza_id, verses))
        return poem
