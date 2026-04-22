# Created: 12.01.2020
# Copyright (c) 2020 Manfred Moitzi
# License: MIT License
from typing import Iterable, Optional


class Literal(str):
    @classmethod
    def action(cls, toks):
        pass


class StringLiteral(Literal):
    @classmethod
    def action(cls, toks):
        pass

    @classmethod
    def decode(cls, toks):
        pass


class LogicalLiteral(Literal):
    pass


class BuiltInConstant(Literal):
    pass


class BuiltInFunction(Literal):
    pass


class BuiltInProcedure(Literal):
    pass


class Type(Literal):
    pass


class SimpleID(Literal):
    pass


class Operand(Literal):
    pass


def is_literal(item):
    pass


class AST:
    def __init__(self, name: str, children: Iterable):
        self.name = name
        self._children = tuple(children)

    @property
    def children(self):
        pass

    @property
    def value(self):
        pass

    def __repr__(self):
        content = ', '.join(repr(c) for c in self.children)
        return f'({self.name}, {content})'

    def __len__(self):
        return len(self.children)

    def __iter__(self):
        return iter(self.children)

    def __getitem__(self, item):
        return self.children[item]

    @staticmethod
    def action(toks):
        pass


class Primary(AST):
    @staticmethod
    def action(toks):
        pass


class BoundSpec(AST):
    @staticmethod
    def action(toks):
        pass


class IndexQualifier(AST):
    @staticmethod
    def action(toks):
        pass
