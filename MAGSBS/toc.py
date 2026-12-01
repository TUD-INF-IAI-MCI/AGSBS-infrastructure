# This is free software, licensed under the LGPL v3. See the file "COPYING" for
# details.
#
# (c) 2015-2020 Sebastian Humenda <shumenda |at|gmx |dot| de>
# ToDo: This file is pending a proper refactoring.
"""This file contains the classes necessary for the automated index
generation.
"""

import collections
import os
import re

import pandocfilters

from . import config, datastructures, errors, mparser
from . import filesystem as fs

MetaInfo = config.MetaInfo

# Alias
HeadingType = datastructures.Heading.Type


class HeadingIndexer:
    """Walk the file system tree from "dir" and have a look in all files which end on
    .md. Take headings of level 1 or 2 and add it to the index.

    Format of index: dict of lists: every filename is the key, the list of heading
    [objects] is the value in the OrderedDict().
    """

    def __init__(self, path, document_cache=None):
        if not os.path.exists(path):
            raise errors.StructuralError("Directory doesn't exist.", path)
        self.__dir = path
        self.__document_cache = document_cache
        self.__index = collections.OrderedDict()

    def is_empty(self):
        return not bool(self.__index)

    def walk(self):
        """walk()
        By calling the function, the actual index is build.
        """
        conf = config.ConfFactory().get_conf_instance_safe(self.__dir)
        if not conf[MetaInfo.GenerateToc]:
            return  # don't generate a TOC
        for directory, _, files in fs.get_markdown_files(self.__dir):
            for file in files:
                path = os.path.join(directory, file)
                headings = self.__retrieve_headings_from(path)
                if os.path.split(directory)[-1].startswith("anh"):
                    for heading in headings:  # reference
                        heading.set_type(datastructures.Heading.Type.APPENDIX)
                # preface headings
                elif re.search(r"^v\d\d", os.path.split(directory)[-1]):
                    for heading in headings:  # reference
                        heading.set_type(datastructures.Heading.Type.PREFACE)

                full_fn = os.path.join(directory, file)
                self.__index[full_fn] = headings

    def __retrieve_headings_from(self, path):
        """Retrieve headings from path and annotate them with 'unedited' if the
        file was not edited yet.
        """
        if self.__document_cache is not None:
            return self.__retrieve_headings_from_ast(path)

        with open(path, encoding="utf-8") as cnt:
            paragraphs = mparser.file2paragraphs(cnt.read())
        headings = mparser.extract_headings(path, mparser.rm_codeblocks(paragraphs))
        heading_lines = [h.get_line_number() for h in headings]

        all_lines_are_headings = lambda x: all(l.startswith("#") for l in x)
        # check whether any text has been inserted and if not; if so, return
        # unmodified heading list
        for start_line, lines in paragraphs.items():
            if len(lines) > 2:
                # is it an actual heading:
                if not all_lines_are_headings(lines):
                    return headings
            elif len(lines) == 2:
                # only paragraphs with underlined headings or two ##-headings
                # are accepted:
                if not all_lines_are_headings(lines) and not (
                    ("----" in lines[1] or "====" in lines[1])
                    and start_line in heading_lines
                ):
                    return headings  # modification detected, was edited
            else:  # paragraph with exactly one line
                if start_line not in heading_lines:
                    return headings

        #  at this point, no modifications found, construct new headings
        conf = config.ConfFactory().get_conf_instance(path)
        trans = config.Translate()
        trans.set_language(conf[MetaInfo.Language])

        for heading in headings:
            heading.set_text(
                "{} ({})".format(
                    heading.get_text(), trans.get_translation("not edited")
                )
            )
        return headings

    def __retrieve_headings_from_ast(self, path):
        """Retrieve headings from a cached Pandoc AST."""
        json_ast = self.__document_cache.get_or_load(path)
        if not json_ast:
            return []

        headings = []
        for value in self.__header_values_from(json_ast.get("blocks", [])):
            heading = self.__heading_from_ast(path, value)
            if (
                headings
                and headings[-1].get_text().strip() == heading.get_text().strip()
            ):
                continue
            headings.append(heading)

        if headings and self.__document_has_only_headings(json_ast):
            conf = config.ConfFactory().get_conf_instance(path)
            trans = config.Translate()
            trans.set_language(conf[MetaInfo.Language])
            for heading in headings:
                heading.set_text(
                    "{} ({})".format(
                        heading.get_text(), trans.get_translation("not edited")
                    )
                )
        return headings

    @classmethod
    def __header_values_from(cls, value):
        if isinstance(value, dict):
            if value.get("t") == "Header" and "c" in value:
                yield value["c"]
                return
            yield from cls.__header_values_from(value.get("c"))
        elif isinstance(value, list):
            for item in value:
                yield from cls.__header_values_from(item)

    @staticmethod
    def __heading_from_ast(path, value):
        level = value[0]
        attributes = value[1] if len(value) > 1 else ["", [], []]
        inlines = value[2] if len(value) > 2 else []
        identifier = attributes[0] if attributes else None
        classes = attributes[1] if len(attributes) > 1 else []
        heading = datastructures.Heading(
            pandocfilters.stringify(inlines),
            level,
            identifier=identifier,
            is_numbered="unnumbered" not in classes,
        )
        heading.set_chapter_number(datastructures.extract_chapter_number(path))
        return heading

    @staticmethod
    def __document_has_only_headings(json_ast):
        blocks = json_ast.get("blocks", [])
        return bool(blocks) and all(
            isinstance(block, dict) and block.get("t") == "Header" for block in blocks
        )

    def get_index(self):
        tmp = collections.OrderedDict()
        for key in sorted(self.__index):
            tmp[key] = self.__index[key]
        return tmp


class ChapterNumberEnumerator:
    """Track headings and calculate chapter numbers. For that to work it is
    crucial that the headings are registered in the right order.

    Example:
    c = ChapterNumberEnumerator()
    c.register(some_level1_heading)
    c.register(some_level1_heading)
    c.register(some_level2_heading)
    assert c.get_heading_enumeration()) == '2.1'
    """

    MAX_DEPTH = 6

    def __init__(self):
        self.__registered = [0 for x in range(6)]
        self.__lastchapter = None

    def register(self, heading):
        """Register heading for chapter number calculation.
        For this the heading object must provide the get_level and
        get_chapter_number methods.
        """
        if not hasattr(heading, "get_level") or not hasattr(
            heading, "get_chapter_number"
        ):
            raise TypeError(
                "The heading object must provide a "
                "get_level and get_chapter_number method, got " + str(type(heading))
            )
        elif heading.get_chapter_number() is None or heading.get_level() is None:
            raise ValueError(
                "Neither get_level() nor get_chapter_number() "
                "may be None for the given heading"
            )
            # each chapter has its own sections, so if new chapter, reset all
            # section counter
        if heading.get_chapter_number() != self.__lastchapter:
            self.__registered = [0 for x in range(ChapterNumberEnumerator.MAX_DEPTH)]
            self.__registered[0] = heading.get_chapter_number()
            self.__lastchapter = heading.get_chapter_number()
        # increment received level
        if heading.get_level() > 1:
            self.__registered[heading.get_level() - 1] += 1
            # all headings below level must be reset to 0 (e.g. 2.1.1 is
            # followed by 2.2 not 2.2.1)
            for index in range(heading.get_level(), len(self.__registered)):
                self.__registered[index] = 0

    def get_heading_enumeration(self):
        """Return current number/enumeration as shown in table of contents.
        The result is a list of integers representing the current heading.
        """
        chapter_number = self.__registered[:]
        # strip all 0's beginning from the right; this way leading 0's are kept
        while chapter_number and chapter_number[-1] == 0:
            chapter_number = chapter_number[:-1]
        # if chapter_number is empty, probably chapter 0, so insert the 0 back
        return chapter_number if chapter_number else [0]


class TocFormatter:
    """TocFormatter(OrderedDict(), lang, depth=4, __appendix_prefix=False)
    Take the ordered dict produced by HeadingIndexer() and transform it
    to a markdown file containing the formatted table of contents. With the
    specified path, the TocFormatter is able to fetch the configuration to format
    the TOC corrrectly.
    """

    def __init__(self, index, path, file_extension="html"):
        self.__index = index
        self.__path = path
        c = config.ConfFactory()
        self.conf = c.get_conf_instance(path)
        self.__appendix_prefix = self.conf[MetaInfo.AppendixPrefix]
        self.__headings = {
            HeadingType.APPENDIX: [],
            HeadingType.NORMAL: [],
            HeadingType.PREFACE: [],
        }
        if self.conf[MetaInfo.GenerateToc] == 1:
            self.build_index()
        self.__file_extension = file_extension

    def build_index(self):
        """Walk through dictionary of file names and headings and create cache
        mapping from heading type to a list of headings. The list of headings
        contains 1) chapter number, 2) heading and 3) path to the file. In short
        this method builds the tree of information required for the TOC.
        """
        enumerators = {
            HeadingType.NORMAL: ChapterNumberEnumerator(),
            HeadingType.APPENDIX: ChapterNumberEnumerator(),
            HeadingType.PREFACE: ChapterNumberEnumerator(),
        }

        for path, headings in self.__index.items():
            path, file = os.path.split(path)
            # necessary for relative link
            directory_above = os.path.split(path)[-1]
            for heading in headings:
                if heading.get_level() > self.conf[MetaInfo.TocDepth]:
                    continue  # skip headings above configured threshold
                h_type = heading.get_type()
                if not isinstance(h_type, HeadingType):
                    raise TypeError(
                        (
                            "Internal error: Heading %s has incorrect"
                            " heading type %s\nFile: %s"
                        )
                        % (
                            heading.get_text(),
                            type(h_type),
                            os.path.join(directory_above, file),
                        )
                    )
                if heading.is_numbered():
                    # only numbered headings are registered for numbering and
                    # included in the TOC
                    enumerators[h_type].register(heading)
                    self.__headings[h_type].append(
                        (
                            enumerators[h_type].get_heading_enumeration(),
                            heading,
                            os.path.join(directory_above, file),
                        )
                    )

    def format(self):
        """Format all headings into a markdown page."""
        if self.conf[MetaInfo.GenerateToc] == 0:
            return ""
        l10n = config.Translate()
        l10n.set_language(self.conf[MetaInfo.Language])
        _ = l10n.get_translation
        title = (
            _("table of contents").title() + " - " + self.conf[MetaInfo.LectureTitle]
        )
        output = ["%s\n" % title, "=" * len(title), "\n\n"]

        def add_entry(file_name, toc_entry):
            if os.path.exists(file_name) or os.path.exists(file_name.lower()):
                output.append(toc_entry)

        # if manual title page exists, link to it
        add_entry(
            "titel.md",
            "[%s](titel.%s\n\n" % (_("title page").title(), self.__file_extension),
        )

        if self.__headings[HeadingType.PREFACE]:
            output += self.format_section(
                _("preface").title(), self.__headings[HeadingType.PREFACE]
            )

        # include section title "chapters" if a preface exists
        output += self.format_section(
            _("chapters").title() if self.__headings[HeadingType.PREFACE] else None,
            self.__headings[HeadingType.NORMAL],
        )
        if self.__headings[HeadingType.APPENDIX]:
            title = None if self.__appendix_prefix else _("appendix").title()
            output += self.format_section(title, self.__headings[HeadingType.APPENDIX])
        output.append("\n\n")

        add_entry(
            "taktil.md",
            "[{}](taktil.{})\\\n".format(
                _("list of tactile graphics").capitalize(),
                self.__file_extension,
            ),
        )
        add_entry(
            "copyright.md",
            "[{}](copyright.{})\\\n".format(
                _("copyright notice").capitalize(), self.__file_extension
            ),
        )

        if output[-1].endswith("\\\n"):  # strip \\ from last line
            output[-1] = output[-1][:-2] + "\n"

        # include info.md, if it exists
        add_entry(
            "info.md",
            ("\n\n* * * * *\n\n[{}](info.{})\n").format(
                _("remarks about the accessible version").capitalize(),
                self.__file_extension,
            ),
        )
        return "".join(output) + "\n"

    def format_section(self, title, headings):
        """Format a section of the table of contents. Sections are i.e. appendix
        or preface. Title can be none to create a section without heading.
        Returned is a list of chunks which can be joined to a string.
        """
        chunks = []
        if title:
            chunks = [title, "\n", "-" * len(title), "\n\n"]
        for index, (chapter_number, heading, path) in enumerate(headings):
            chunks.append(
                "\n%s" % self.__heading2toclink(chapter_number, heading, path)
            )
            if index != len(headings) - 1:
                chunks.append("\\")
        chunks.append("\n\n")
        return chunks

    def __heading2toclink(self, chapter_number, heading, path):
        """Convert a heading to a link as required in a TOC.
        The enumerator object must provide a method called format_chap_number
        yielding the formatted chapter number.
        """
        prefix = ""
        if self.__appendix_prefix and heading.get_type() == HeadingType.APPENDIX:
            prefix = "A."
        path = path.replace(".md", "." + self.__file_extension)
        # replace \ through / on windows:
        if "\\" in path:
            path = path.replace("\\", "/")

        if heading.is_numbered() and self.conf[MetaInfo.AutoNumberingOfChapter]:
            # when heading is numbered return it with number
            return "[{}{} {}]({}#{})".format(
                prefix,
                ".".join(map(str, chapter_number)),  # (int, int...) -> str
                heading.get_text(),
                path,
                heading.get_id(),
            )

        # unnumbered headings don't have their number, so space is used only
        # if prefix is used
        space = " " if prefix else ""
        return f"[{prefix}{space}{heading.get_text()}]({path}#{heading.get_id()})"
