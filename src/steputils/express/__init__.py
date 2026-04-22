# Copyright (c) 2020 Manfred Moitzi
# License: MIT License
import antlr4
from .expressLexer import expressLexer
from .expressParser import expressParser


def tokens(text):
    pass


class Parser:
    def __init__(self, text):
        self.parser = expressParser(tokens(text))

    def schema(self):
        pass
