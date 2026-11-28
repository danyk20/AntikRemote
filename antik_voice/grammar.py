"""GBNF grammar for Slovak voice commands, generated from the channel catalog.

Whisper decodes only sentences this grammar allows, so short commands come out as valid commands.
Used only in the command window after the wake word.
"""

NUMBERS = ["jeden", "dva", "tri", "päť", "desať", "pätnásť", "dvadsať", "tridsať"]


def _literal(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_grammar() -> str:
    numbers = " | ".join(_literal(n) for n in NUMBERS)
    return "\n".join([
        'root ::= command punct?',
        'punct ::= "." | "?" | "!"',
        'command ::= play | volume | sound | fullscreen | timer | status',
        # Channel names are inflected in Slovak ("Jednotka" -> "Jednotku"), so any short word is allowed here;
        # the parser's fuzzy channel matching resolves the name afterwards.
        'play ::= ("Prepni" | "prepni" | "Prepnúť" | "prepnúť") " na " word (" " word)?',
        'word ::= [A-Za-z0-9ÁÉÍÓÚÝČĎĽĹŇŔŠŤŽáéíóúýčďľĺňŕšťž+&:-]+',
        f'volume ::= ("Zvýš" | "zvýš" | "Zníž" | "zníž") " hlasitosť" (" o " ({numbers}))? | ("Nastav" | "nastav") " hlasitosť na " ({numbers})',
        'sound ::= ("Stlm" | "stlm" | "Zapni" | "zapni" | "Vypni" | "vypni") " zvuk"',
        'fullscreen ::= ("Zapni" | "zapni" | "Vypni" | "vypni") " celú obrazovku"',
        f'timer ::= ("Vypni" | "vypni") " o " ({numbers}) " minút" | "Zruš časovač" | "zruš časovač"',
        'status ::= "Čo beží teraz" | "čo beží teraz"',
    ]) + "\n"


if __name__ == "__main__":
    print(build_grammar()[:600])
