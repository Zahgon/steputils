# Faster handwritten STEP-file lexer and parser
# Copyright (c) 2020-2022 Manfred Moitzi
# License: MIT License
from __future__ import annotations
from typing import Iterable, Union, Tuple, List, Optional, TextIO, Sequence
from string import ascii_letters, digits, ascii_uppercase, hexdigits
from datetime import datetime
from collections import OrderedDict, ChainMap
from io import StringIO
import re

from .exceptions import ParseError, StepFileStructureError
from .strings import step_encoder, step_decoder, StringBuffer, EOF

__all__ = [
    "timestamp",
    "is_string",
    "is_integer",
    "is_real",
    "is_binary",
    "is_reference",
    "is_keyword",
    "is_enum",
    "is_unset_parameter",
    "is_typed_parameter",
    "is_parameter_list",
    "is_entity",
    "is_simple_entity_instance",
    "is_complex_entity_instance",
    "keyword",
    "reference",
    "enum",
    "binary",
    "unset_parameter",
    "parameter_list",
    "simple_entity_instance",
    "simple_instance",
    "complex_entity_instance",
    "new_step_file",
    "load",
    "loads",
    "readfile",
    "STEP_FILE_ENCODING",
]
# ISO 10303-21: http://www.steptools.com/stds/step/IS_final_p21e3.html

# ISO 10303-21-2016 allows UTF-8 encoding, prior versions of the standard used used IOS-8859-1 encoding, but
# lower code points (<127) are the same for both encodings.
STEP_FILE_ENCODING = "utf-8"
END_OF_INSTANCE = ";\n"

BACKSLASH = "\\"
APOSTROPHE = "'"
SPECIAL = '!"*$%&.#+,-()?/:;<=>@[]{|}^`~'
SINGLE_CHAR_TOKENS = ";,*$()="
FIRST_KEYWORD_CHAR = ascii_uppercase + "_"
KEYWORD_CHARS = (
    ascii_letters + digits + "_-"
)  # should accept ISO-10303-21 and lower case letters

STRING_CHARS = ascii_letters + digits + " _" + SPECIAL + BACKSLASH
IGNORE_DELIMETERS = "\n\r\f\t"
FIRST_NUMBER_CHARS = "-+01234567890"
NUMBER_CHARS = FIRST_NUMBER_CHARS + ".eE"
FIRST_ENUM_CHARS = ascii_uppercase + "_."
ENUM_CHARS = ascii_uppercase + digits + "_."

ENUMERATION = re.compile(r"\.[A-Z_][A-Z0-9_]*\.")
REFERENCE = re.compile(r"[#]\d+")
KEYWORD = re.compile(r"(?:!|)[A-Z_][0-9A-Za-z_]*")  # allow lowercase letters

PARAM_TERMINATOR = ",)"  # one of them has to follow EVERY parameter


class StringDecodingError(ParseError):
    pass


class ParameterList(tuple):
    """Typing helper class for parameter list."""

    # list: (arg1, list2, ...)
    #
    # The elements of aggregates (SET, BAG, LIST, ARRAY) are given in parentheses,
    # separated by ",".
    def __str__(self):
        return "({})".format(",".join(parameter_string(p) for p in self))


AnyList = Union[Tuple, List, ParameterList]


class StructureToken(str):
    """Typing helper class for ';', ',', '(', ')', '='."""

    pass


class Reference(str):
    """Typing helper class for entity instance name."""

    pass


class Keyword(str):
    """Typing helper class for keyword."""

    pass


class UserKeyword(Keyword):
    """Typing helper class for user keyword."""

    pass


class Enumeration(str):
    """Typing helper class for enumeration."""

    pass


class UnsetParameter(str):
    """Typing helper class for unset parameter."""

    pass


class TypedParameter:
    """Typed parameter, `type_name` is the type of the parameter, `param` is the
    parameter itself.
    """

    def __init__(self, name: str, param):
        self.type_name = Keyword(name)
        self.param = param

    def __str__(self):
        return f"{self.type_name}({parameter_string(self.param)})"


class Binary:
    """Binary type for exporting, loaded binary data is converted to `int` automatically."""

    def __init__(self, value: int, unused: int = 0):
        self.value: int = value
        self.unused: int = unused

    def __str__(self):
        return '"{}{:X}"'.format(self.unused, self.value)


class Entity:
    """STEP-file entity, `name` is the type of the entity, `params` are the entity
    parameters as a :class:`ParameterList`.
    """

    def __init__(self, name: str, params: AnyList):
        self.name = Keyword(name)
        self.params = ParameterList(params or tuple())

    def __str__(self):
        return self.name + parameter_string(self.params)


class EntityInstance:
    def __init__(self, ref: str):
        self.ref = Reference(ref)


class SimpleEntityInstance(EntityInstance):
    """Simple instance entity, `ref` is the instance name as string (e.g. ``'#100'``),
    `entity` is the :class:`Entity` object.
    """

    def __init__(self, ref: str, entity: Entity):
        super().__init__(ref)
        self.entity = entity

    def __str__(self):
        return f"{self.ref}={str(self.entity)}{END_OF_INSTANCE}"


class ComplexEntityInstance(EntityInstance):
    """A complex entity instance consist of multiple :class:`Entity` objects, `ref` is
    the instance name as string (e.g. ``'#100'``)
    """

    def __init__(self, ref: str, entities: list[Entity]):
        super().__init__(ref)
        self.entities = entities or list()

    def __str__(self):
        estr = "".join(str(e) for e in self.entities)
        return f"{self.ref}=({estr}){END_OF_INSTANCE}"


class HeaderSection:
    """The HEADER section has a fixed structure consisting of 3 to 6 groups in the given
    order. Except for the data fields time_stamp and FILE_SCHEMA all fields may contain
    empty strings.

    """

    REQUIRED_HEADER_ENTITIES = ("FILE_DESCRIPTION", "FILE_NAME", "FILE_SCHEMA")
    OPTIONAL_HEADER_ENTITIES = (
        "FILE_POPULATION",
        "SECTION_LANGUAGE",
        "SECTION_CONTENT",
    )
    KNOWN_HEADER_ENTITIES = set(REQUIRED_HEADER_ENTITIES) | set(
        OPTIONAL_HEADER_ENTITIES
    )

    def __init__(self, entities: dict = None):
        self.entities: dict[str:Entity] = entities or OrderedDict()

    def add(self, entity: Entity) -> None:
        """Add or replace header entry."""
        self.entities[entity.name] = entity

    def __getitem__(self, name: str) -> Entity:
        """Returns header entry by `name`, raise :class:`KeyError` if not found."""
        return self.entities[name]

    def __contains__(self, name: str) -> bool:
        """Returns `True` if header entry `name` exist."""
        return name in self.entities

    def get(self, name: str) -> Optional[Entity]:
        """Returns header entry by `name` or ``None`` if not found."""
        pass

    def set_file_description(
        self, description: Optional[Sequence] = None, level: str = "2;1"
    ) -> None:
        pass

    def set_file_name(
        self,
        name: str,
        time_stamp: str = "",
        author: Sequence[str] = ("",),
        organization: Sequence[str] | str = "",
        preprocessor_version: str = "",
        organization_system: str = "",
        authorization: str = "",
    ) -> None:
        pass

    def set_file_schema(self, schemas: Iterable) -> None:
        schema = ParameterList(schemas) if schemas else ParameterList()
        self.add(Entity("FILE_SCHEMA", ParameterList((schema,))))

    def write(self, fp: TextIO) -> None:
        def write_entities(names, optional=False):
            for name in names:
                try:
                    entity = self[name]
                except KeyError:
                    if not optional:
                        raise StepFileStructureError(
                            f"Missing required header entity: {name}"
                        )
                else:
                    fp.write(str(entity))
                    fp.write(END_OF_INSTANCE)

        fp.write("HEADER" + END_OF_INSTANCE)
        write_entities(names=HeaderSection.REQUIRED_HEADER_ENTITIES, optional=False)
        write_entities(names=HeaderSection.OPTIONAL_HEADER_ENTITIES, optional=True)
        fp.write("ENDSEC" + END_OF_INSTANCE)

        unknown_header_entities = (
            set(self.entities.keys()) - HeaderSection.KNOWN_HEADER_ENTITIES
        )
        if len(unknown_header_entities):
            raise StepFileStructureError(
                f"Found unsupported header entities: {unknown_header_entities}"
            )


class DataSection:
    """
    The DATA section contains application data according to one specific express schema.
    The encoding of this data follows some simple principles.

    The attribute `name`, if not `None`, should be a unique data section name.
    The attribute `schema` defines the schema that shall govern this data section.
    The schema name must appear in the header section `file_schema` entry. If a `name`
    is set, a valid `schema` has to be set also.

    Argument Structure (11.1): DATA('NAME',('SCHEMA'))

    """

    def __init__(
        self,
        name: Optional[str] = None,
        schema: Optional[str] = None,
        instances: Optional[dict] = None,
    ):
        self.name = name
        self.schema = schema
        if name is not None and schema is None:
            raise ValueError("A named data section requires a valid file schema.")
        self.instances: dict[Reference, EntityInstance] = instances or OrderedDict()

    def __iter__(self):
        """Returns iterable of all instances in this data section."""
        return self.instances.values()

    def add(self, instance: EntityInstance) -> None:
        """Append new entity `instance`. Replaces existing instances with same instance
        name if already exists.

        Args:
            instance: entity instance

        """
        self.instances[instance.ref] = instance

    def references(self) -> Iterable[Reference]:
        """Returns iterable of entity instance names."""
        pass

    def __getitem__(self, ref: str) -> EntityInstance:
        """Returns instance by `ref`, raise :class:`KeyError` if not found."""
        return self.instances[ref]

    def __len__(self) -> int:
        """Returns count of instances."""
        return len(self.instances)

    def get(self, ref: str) -> Optional[EntityInstance]:
        """Returns instance by `ref` of ``None`` if not found."""
        pass

    def write(self, fp: TextIO):
        fp.write("DATA")
        if self.name is not None:
            fp.write(f"('{self.name}',('{self.schema}'))")
        fp.write(END_OF_INSTANCE)
        for instance in self.instances.values():
            fp.write(str(instance))
        fp.write("ENDSEC" + END_OF_INSTANCE)


class StepFile:
    """STEP physical file representation (STEP-file).

    A STEP-File has one :class:`HeaderSection`, and at least one :class:`DataSection`.

    """

    def __init__(self):
        self.header = HeaderSection()
        self.data: list[DataSection] = list()
        self._linked_data_sections: Optional[ChainMap] = None

    def __getitem__(self, ref: str):
        """Returns :class:`EntityInstance` by instance name `ref`. Searches all data
        sections if more than one exist.

        Args:
            ref: entity instance name as string e.g. ``'#100'``

        Raises:
              KeyError: instance `id` not found

        """
        if self._linked_data_sections is None:
            self._rebuild_chain_map()
        return self._linked_data_sections[ref]

    def __delitem__(self, ref: str):
        """Deletes entity instance by instance name `ref` from all data sections.

        Args:
            ref: entity instance name as string e.g. ``'#100'``

        Raises:
              KeyError: instance `ref` not found

        """
        deleted = False
        for mapping in self._linked_data_sections.maps:
            if ref in mapping:
                del mapping[ref]
                deleted = True
        if not deleted:
            raise KeyError(ref)

    def __len__(self) -> int:
        """Returns count of all stored entity instances."""
        return len(self._linked_data_sections)

    def __iter__(self) -> Iterable[EntityInstance]:
        """Returns iterable of all instance entities of all data sections."""
        for ds in self.data:
            yield from ds.instances.values()

    def get(self, ref: Reference) -> Optional[EntityInstance]:
        """Returns :class:`EntityInstance` by instance name `ref` or ``None`` if not
        found. Searches all data sections if more than one exist.

        Args:
            ref: entity instance name as string e.g. ``'#100'``

        """
        pass

    def _rebuild_chain_map(self) -> None:
        """Rebuild chain map for searching across multiple data sections."""
        self._linked_data_sections = ChainMap(*[ds.instances for ds in self.data])

    def append(self, data: DataSection) -> None:
        """
        Append new data section `data`.

        Args:
            data: data section

        """
        self.data.append(data)
        self._rebuild_chain_map()

    def new_data_section(
        self, name: Optional[str] = None, schema: Optional[str] = None
    ) -> DataSection:
        """Create a new :class:`DataSection` and append to existing data sections.
        The schema name must appear in the header section `file_schema` entry.

        Args:
            name: name of data section, optional
            schema: schema of data section, optional

        """
        pass

    def write(self, fp: TextIO) -> None:
        """
        Serialize to a STEP-file (ISO 10303-21) formatted stream to ``fp`` (a
        :meth:`write`-supporting file-like object).

        File encoding should be ``'iso-8859-1'`` but can also be ``'ascii'``, because
        ISO 10303-21 requires special encoding for characters > 126 into characters <
        127 as unicode compatible characters, which should be compatible with most
        encodings, but don't use 16-bit encodings!

        Args:
            fp: text stream
        """
        self._set_schemas()
        fp.write("ISO-10303-21" + END_OF_INSTANCE)
        self.header.write(fp)
        for data in self.data:
            data.write(fp)
        fp.write("END-ISO-10303-21" + END_OF_INSTANCE)

    def _set_schemas(self):
        if "FILE_SCHEMA" in self.header.entities:
            return  # file schema explicit set by user
        schemas = {
            section.schema.upper()
            for section in self.data
            if section.schema is not None
        }
        if len(schemas):
            self.header.set_file_schema(schemas)
        else:
            self.header.set_file_schema(("NONE",))

    def save(self, name: str) -> None:
        """Export STEP-file to the file system."""
        pass

    def __str__(self) -> str:
        """
        Serialize to a STEP-file (ISO 10303-21) formatted ``str``.

        Special encoding for characters > 126 into characters < 127 as unicode compatible
        characters according to ISO 10303-21 standard will be applied.

        """
        fp = StringIO()
        self.write(fp)
        s = fp.getvalue()
        fp.close()
        return s

    def has_reference(self, ref: str) -> bool:
        """Returns `True` if reference `ref` exist in any data section."""
        pass


ASCII_ONLY_ENCODED_PARAMETERS = {Enumeration, Keyword, Reference, UnsetParameter}


def _to_unicode(s, l, t) -> str:
    pass


def quoted_string(s: str) -> str:
    return f"'{step_encoder(s)}'"


def parameter_string(p) -> str:
    if p is None:
        return "$"
    type_ = type(p)
    if type_ in ASCII_ONLY_ENCODED_PARAMETERS:
        # faster without step encoding
        return p
    elif type_ is str:  # quote with apostrophe
        return quoted_string(p)
    # tuple, list, ParameterList, TypedParameter, float, int, Binary
    if isinstance(p, (tuple, list)):
        p = ParameterList(p)
    elif type(p) == float:
        return str(p).upper()  # 1e-10 -> 1E-10
    return str(p)


class Lexer:
    def __init__(self, s: str):
        self.buffer = StringBuffer(s)

    def __iter__(self):
        return self.parse()

    @property
    def line_number(self):
        pass

    def parse(self) -> Iterable[str]:
        pass

    def comment(self):
        """Skip comments."""
        pass

    def string(self) -> str:
        """Return string without quotes."""
        pass

    def binary(self):
        pass

    def number(self):
        pass

    def enum(self):
        pass

    def keyword(self) -> str:
        pass

    def reference(self) -> str:
        """References: #1234"""
        pass


PARAMETER_TYPES = {
    int,
    float,
    str,
    Enumeration,
    UnsetParameter,
    Reference,
    TypedParameter,
}


class Parser:
    def __init__(self, lexer):
        self.tokens = list(lexer.parse())
        self.tokens.reverse()  # popping values from start to end
        self.current_instance = None

    @property
    def lookahead(self):
        pass

    def pop(self):
        pass

    def _keyword(self):
        # Lexer accepts invalid keywords if they are a valid reference e.g. "#1=#100(100);"
        # -> parser check is required
        pass

    def _typed_param(self) -> TypedParameter:
        pass

    def _parameter_list(self) -> ParameterList:
        pass

    def _entity(self) -> Entity:
        pass

    def _instance(self) -> EntityInstance:
        pass

    def _header(self) -> HeaderSection:
        pass

    def _data_section(self) -> DataSection:
        pass

    def _pop_endsec(self):
        pass

    def parse(self) -> StepFile:
        # TODO: ANCHOR, REFERENCE and SIGNATURE sections (2016) - maybe just to ignore it
        pass


# Public Interface


def timestamp() -> str:
    """Factory function returns an ISO formatted UTC timestamp."""
    pass


def is_string(e) -> bool:
    """Returns ``True`` if `e` is a ``str``."""
    pass


def is_integer(e) -> bool:
    """Returns ``True`` if `e` is an ``int``."""
    pass


def is_real(e) -> bool:
    """Returns ``True`` if `e` is a ``float``."""
    pass


def is_binary(e) -> bool:
    """Returns ``True`` if `e` is a :class:`Binary`."""
    pass


def is_reference(e) -> bool:
    """Returns ``True`` if `e` is an :class:`EntityInstanceName`."""
    pass


def is_keyword(e) -> bool:
    """Returns ``True`` if `e` is a :class:`Keyword`."""
    pass


def is_enum(e) -> bool:
    """Returns ``True`` if `e` is an :class:`Enumeration`."""
    pass


def is_unset_parameter(e) -> bool:
    """Returns ``True`` if `e` is an unset or omitted parameter (:class:`UnsetParameter`)."""
    pass


def is_typed_parameter(e) -> bool:
    """Returns ``True`` if `e` is a :class:`TypedParameter`."""
    pass


def is_parameter_list(e) -> bool:
    """Returns ``True`` if `e` is a :class:`ParameterList`."""
    pass


def is_entity(e) -> bool:
    """Returns ``True`` if `e` is a :class:`Entity`."""
    pass


def is_simple_entity_instance(e) -> bool:
    """Returns ``True`` if `e` is a :class:`SimpleEntityInstance`."""
    pass


def is_complex_entity_instance(e) -> bool:
    """Returns ``True`` if `e` is a :class:`ComplexEntityInstance`."""
    pass


def keyword(name: str) -> Keyword:
    """Factory function to create a new :class:`Keyword` object. Only uppercase letters
    and digits are allowed, standard keyword has to start with an uppercase letter and
    user defined keyword has to start with ``'!'``.
    """
    pass


def reference(ref: str) -> Reference:
    """Factory function to create a new :class:`Reference` object (Entity Instance Name).
    A reference has to start with ``'#'`` followed by only digits e.g. ``'#100'``
    """
    pass


def enum(enum: str) -> Enumeration:
    """Factory function to create a new :class:`Enumeration` object. An enumeration is
    surrounded ``'.'`` and only uppercase letters and digits are allowed
    e.g. ``'.TRUE.'`` or ``'.FALSE.'``.
    """
    pass


def binary(value: int, unset: int = 0) -> Binary:
    """Factory function to create a new :class:`Binary` object. Only for export used,
    `unset` specifies the uppermost unset bits.
    """
    pass


def unset_parameter(char: str) -> UnsetParameter:
    """Factory function to create a new :class:`UnsetParameter` object. Unset attribute
    values are given as ``'$'``. Explicit attributes which got re-declared as derived in
    a subtype are encoded as ``'*'`` in the position of the supertype attribute.
    """
    pass


def parameter_list(*args) -> ParameterList:
    """Factory function to create a new :class:`ParameterList` object."""
    pass


def typed_parameter(type_name: str, param) -> TypedParameter:
    """Factory function to create a new :class:`TypedParameter` object.

    Args:
         type_name: type name as ``str`` or :class:`Keyword` object.
         param: typed parameter
    """
    pass


def entity(name: str, params: AnyList) -> Entity:
    """Factory function to create a new :class:`Entity` object.

    Args:
         name: entity name as str or :class:`Keyword` object
         params: entity parameters as ``tuple``, ``list`` or :class:`ParameterList`

    """
    pass


def simple_entity_instance(ref: str, entity: Entity) -> SimpleEntityInstance:
    """Factory function to create a new :class:`SimpleEntityInstance` object.

    Args:
        ref: instance reference as ``str`` or :class:`Reference` object.
        entity: entity as :class:`Entity` object
    """
    pass


def simple_instance(ref: str, name: str, params: AnyList) -> SimpleEntityInstance:
    """Factory function to create a new :class:`SimpleEntityInstance` object.
    This method creates the :class:`Entity` object automatically.

    Args:
        ref: instance reference as ``str`` or :class:`Reference` object.
        name: entity name as str or :class:`Keyword` object
        params: entity parameters as ``tuple``, ``list`` or :class:`ParameterList`

    """
    pass


def complex_entity_instance(ref: str, entities: list[Entity]) -> ComplexEntityInstance:
    """Factory function to create a new :class:`ComplexEntityInstance` object.

    Args:
        ref: instance reference as ``str`` or :class:`Reference` object.
        entities: list of :class:`Entity` objects.

    """
    pass


def new_step_file() -> StepFile:
    """Factory function to create a new :class:`StepFile` object."""
    pass


def loads(s: str) -> StepFile:
    """Load STEP-file (ISO 10303-21:2002) from unicode string.

    Decoding for special characters > 126 to unicode characters according to ISO
    10303-21:2002 standard will be applied.

    Args:
        s: STEP-file content as unicode string

    """
    pass


def load(fp: TextIO) -> StepFile:
    """Load STEP-file (ISO 10303-21:2002) from text stream.

    A special encoding form characters > 126 is applied in STEP-Files, therefore an
    encoding setting at opening files is not necessary, reading as ``'ascii'`` works
    fine. Decoding of this special characters will be applied.
    ISO 10303-21:2016 files are not supported yet, they are ``'UTF-8'`` encoded, this
    encoding can be used also for older STEP-files, because code points < 127 are equal
    to ``'ISO-8859-1'`` or default ``'ascii'`` encoding.

    Args:
        fp: STEP-file content as text stream yielding unicode strings

    """
    pass


def readfile(filename: str) -> StepFile:
    """Read STEP-file (ISO 10303-21:2002) `filename` from file system."""
    pass
