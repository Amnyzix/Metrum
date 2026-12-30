from parser import PoemParser
from pathlib import Path

from models import Poem


def get_poem_text(file_path) -> str:
    base_dir = Path(__file__).resolve().parent

    file = base_dir / file_path
    content = file.read_text(encoding="utf-8")
    return content


def build_poem(file_path) -> Poem:
    return PoemParser.parse(get_poem_text(file_path))


if __name__ == "__main__":
    print(build_poem("../tests/poem_test.txt"))
