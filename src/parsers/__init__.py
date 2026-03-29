"""Parsers package."""
from .wiktionary import WiktionaryParser
from .kaikki import KaikkiParser
from .scowl import ScowlParser
from .wordnet import WordNetParser
from .wikipedia import WikipediaTitlesParser
from .common_crawl import CommonCrawlWETParser
from .wordlist import WordlistParser

__all__ = [
    "WiktionaryParser",
    "KaikkiParser",
    "ScowlParser",
    "WordNetParser",
    "WikipediaTitlesParser",
    "CommonCrawlWETParser",
    "WordlistParser",
]

PARSER_MAP = {
    "wiktionary_xml": WiktionaryParser,
    "wiktionary_titles": WikipediaTitlesParser,  # Wiktionary page titles
    "kaikki_jsonl": KaikkiParser,
    "wordlist_txt": ScowlParser,
    "wordnet_index": WordNetParser,
    "wikipedia_titles": WikipediaTitlesParser,
    "common_crawl_wet": CommonCrawlWETParser,
}


def get_parser(source_type: str):
    return PARSER_MAP.get(source_type)
