from pathlib import Path

from models import Poem, Stanza, Verse


def get_poem_text(file_path) -> str:
    base_dir = Path(__file__).resolve().parent

    file = base_dir / file_path
    content = file.read_text(encoding="utf-8")
    return content


class PoemParser:
    @staticmethod
    def parse(source_text):
        poem = Poem(source_text, [], None)

        verses = []
        stanza_id = 1
        verse_id = 1

        for line in source_text.splitlines():
            line = line.strip()
            if line == "":
                if verses:
                    poem.stanzas.append(Stanza(stanza_id, verses))
                    verses = []
                    stanza_id += 1
            else:
                verses.append(Verse(verse_id, line))
                verse_id += 1

        if verses:
            poem.stanzas.append(Stanza(stanza_id, verses))
        return poem


def build_poem(file_path) -> Poem:
    return PoemParser.parse(get_poem_text(file_path))


if __name__ == "__main__":
    print(build_poem("../tests/poem_test.txt"))
