"""Handle lecture and conversion configuration. The configuration is XML in the
dublincore format (at least roughly) and has a separate namespace for
MAGSBS-specific extensions.
"""
# vim: set expandtab sts=4 ts=4 sw=4:
# This is free software, licensed under the LGPL v3. See the file "COPYING" for
# details.
#
# (c) 2014-2026 Sebastian Humenda <shumenda |at| gmx |dot| de>
# pylint: disable=line-too-long,too-few-public-methods

import datetime
import enum
import os
import re
import sys
import xml.etree.ElementTree as ET
from xml.dom import minidom

import packaging.version

from . import common, roman
from .errors import ConfigurationError

VERSION = packaging.version.Version("0.9")

## default values
CONF_FILE_NAME = ".lecture_meta_data.dcxml"

# all tokens which can mark a start of the page
PAGENUMBERINGTOKENS = ["slide", "folie", "seite", "page"]
PAGENUMBERINGTOKENS += [
    t.title() for t in PAGENUMBERINGTOKENS
]  # recognize with both case spellings

# regular expression to recognize page numbers, includes both arabic and roman
# numbers
ROMAN_NUMBER = re.compile(
    roman.roman_numeral_pattern_string.strip().lstrip("^").rstrip("$"),
    re.VERBOSE | re.IGNORECASE,
)
PAGENUMBERING_PATTERN = re.compile(
    r"""
        # recognize all different languages which are supported for the words
        # "slide" and "page"
        -\s*(%s)\s+
        # arabic or roman numbers, optionally with range; the last terms are needed
        # to ensure that either all numbers are matched or none of them to make
        # it less confusing.
        (\d+|(?i:%s))(?:-(\d+|(?i:%s))\s*-|\s+-|-(?:\W+|$))
        """
    % (
        "|".join(PAGENUMBERINGTOKENS),
        ROMAN_NUMBER.pattern,
        ROMAN_NUMBER.pattern,
    ),
    re.VERBOSE,
)


# pylint: disable=inconsistent-return-statements,protected-access
def get_semester():
    """Guess the current semester from the current time. Semesters are based on
    the German university system.
    """
    month = datetime.datetime.now().month
    year = datetime.datetime.now().year
    if month < 3 or month >= 9:
        year = year - 1 if month < 3 else year  # WS starts at end of last year
        return f"WS {year}/{year + 1}"
    return f"SS {year}"


def get_lnum_of_tag(path, tag):
    """Find (xml) `tag` in `path` and return its line number. This function
    assumes one tag per line, as it is written by the LectureMetaData.write()
    method.
    """
    tag = tag.replace("{http://purl.org/dc/elements/1.1}", "").replace(
        "{http://elvis.inf.tu-dresden.de}", "MAGSBS:"
    )
    with open(path, encoding="utf-8") as f:
        for lnum, line in enumerate(f.readlines()):
            if tag in line:
                return lnum + 1


class MetaInfo(enum.Enum):
    # pylint: disable=invalid-name
    AppendixPrefix = "MAGSBS:appendixPrefix"
    AutoNumberingOfChapter = "MAGSBS:autoNumberingOfChapter"
    Editor = "dc:creator"
    GenerateToc = "MAGSBS:generateToc"
    Institution = "dc:publisher"
    Language = "dc:language"
    LectureTitle = "dc:title"
    PageNumberingGap = "MAGSBS:pageNumberingGap"
    Rights = "dc:rights"
    SemesterOfEdit = "dc:date"
    Source = "dc:source"
    SourceAuthor = "MAGSBS:sourceAuthor"
    TocDepth = "MAGSBS:tocDepth"
    WorkingGroup = "dc:contributor"


class LectureMetaData(dict):
    """The lecture conversion needs meta data which is then embedded into the HTML
    document. Those fields are e.g. source, editor, etc.

    This class provides a writer and also a reader for those files. A usage scenario
    could look like this:

    l = LectureMetaData("directory")
    l.read()
    l[MetaInfo.Editor] = 'Max Mustermann'
    l.write()

    In the directory "directory", this class looks for a configuration file with
    meta data. It is read. If none is present, this class will silently assume the
    default values.

    The class behaves like a dictionary, but only accepts keys of type MetaInfo.

    Please note: you should not use this class, except if you can make sure that
    exactly one instance at a time exists for a given path. Use the ConfFactory
    instead.
    """

    DEFAULTS = {
        MetaInfo.WorkingGroup: "AG SBS",
        MetaInfo.Language: "de",
        MetaInfo.Institution: "TU Dresden",
        MetaInfo.Rights: "Access limited to members",
        MetaInfo.TocDepth: 5,
        MetaInfo.AppendixPrefix: 0,
        MetaInfo.PageNumberingGap: 5,
        MetaInfo.GenerateToc: 1,
        MetaInfo.AutoNumberingOfChapter: 1,
    }
    NUMERICAL = (
        MetaInfo.TocDepth,
        MetaInfo.AppendixPrefix,
        MetaInfo.PageNumberingGap,
        MetaInfo.GenerateToc,
        MetaInfo.AutoNumberingOfChapter,
    )

    def __init__(self, file_path, version=VERSION):
        """Set default values."""
        super().__init__()
        self.__path = file_path
        for key in MetaInfo:
            if key in self.NUMERICAL:
                super().__setitem__(key, 0)
            else:
                super().__setitem__(key, "Unknown")
        for key, value in LectureMetaData.DEFAULTS.items():
            self[key] = value
        if self[MetaInfo.Editor] == "Unknown":
            # guess editor
            # pylint: disable=import-outside-toplevel
            if "win32" in sys.platform or "wind" in sys.platform:
                import getpass

                self[MetaInfo.Editor] = getpass.getuser()
            else:  # on unixoids, use pwd
                import pwd

                if pwd.getpwuid(os.getuid())[4]:
                    editor = pwd.getpwuid(os.getuid())[4]
                else:
                    editor = pwd.getpwuid(os.getuid())[0]  # login name
                # on some systems, real name end with commas, strip those
                while editor and not editor[-1].isalpha():
                    editor = editor[:-1]
                self[MetaInfo.Editor] = editor
        self[MetaInfo.SemesterOfEdit] = get_semester()  # guess current semester
        self.__changed = False
        self.__version = version

    def write(self):
        """Write back configuration, if it was changed."""
        if not self.__changed:
            return
        root = ET.Element("metadata")
        root.attrib["xmlns:dc"] = "http://purl.org/dc/elements/1.1"
        root.attrib["xmlns:MAGSBS"] = "http://elvis.inf.tu-dresden.de"
        for key, value in self.items():
            if key.value.startswith("MAGSBS:"):
                c = ET.SubElement(root, key.value)
            else:
                c = ET.SubElement(root, key.value)
            c.text = str(value)
        # add version number
        c = ET.SubElement(root, "MAGSBS:version")
        c.text = str(self.__version)
        # re-format XML
        out = minidom.parseString(
            '<?xml version="1.0" encoding="UTF-8"?>'
            + ET.tostring(root, encoding="unicode")
        ).toprettyxml(indent="  ", encoding="utf-8")
        with open(self.__path, "wb") as f:
            f.write(out)

    def get_path(self):
        return self.__path

    def read(self):
        normalize_keys = lambda k: k.split(":")[-1]  # strip namespace
        xmlkey2dict = {normalize_keys(key.value): key for key in MetaInfo}

        with open(self.__path, encoding="utf-8") as data_source:
            root = ET.fromstring(data_source.read())
            normalize_tag = lambda x: x[x.find("}") + 1 :] if "}" in x else x
            version_read = False
            for child in root:
                tag = normalize_tag(child.tag)
                if tag == "version":
                    version_read = True
                    self.__check_for_version(self.__path, child.text)
                elif tag not in xmlkey2dict:
                    raise ConfigurationError(
                        _(
                            "Unknown key %s, skipping. Please"
                            " update the configuration and rerun the operation."
                        )
                        % tag,
                        path=self.__path,
                    )
                else:
                    key = xmlkey2dict[tag]  # get enum
                    value = child.text
                    if key in self.NUMERICAL:
                        try:
                            value = int(value)
                        except ValueError:
                            raise ConfigurationError(
                                _(
                                    "Option {tag} has invalid, non-numerical "
                                    "value of {value}"
                                ).format(tag=tag, value=value),
                                self.__path,
                            ) from None
                    try:
                        self[key] = value
                    except IndexError:
                        msg = _("Malformed XML in configuration: ") + ET.dump(child)
                        raise ConfigurationError(msg, self.__path)
            if not version_read:
                self.__check_for_version(self.__path, "0.1")
        self.__changed = False

    def __check_for_version(self, path, value):
        """Check whether version exists and fail otherwise."""
        try:
            version = packaging.version.Version(value)
        except ValueError:
            raise ConfigurationError(
                _("invalid version number: {}").format(repr(value)),
                path,
                line=get_lnum_of_tag(path, "MAGSBS:version"),
            )
        # semantic versioning: check the first two version parts only, ignore
        # bug fix releasses
        if (
            self.__version.major == version.major
            and self.__version.minor == version.minor
        ):
            # a newer bug fix release is available
            if self.__version.minor < version.minor:
                common.WarningRegistry().register_warning(
                    f"A newer version of Matuc is available: {version}"
                )
            # do nothing
        elif version < self.__version:
            self.__changed = True
            self.write()  # overwrite version number in configuration which is too old
        else:
            raise ConfigurationError(
                _(
                    "Matuc is too old, the configuration "
                    "requires version {}, but version {} is running."
                ).format(version, VERSION),
                path,
                get_lnum_of_tag(path, "MAGSBS:version"),
            )

    def __setitem__(self, k, v):
        if not isinstance(k, MetaInfo):
            raise ConfigurationError(
                "Keys can only be of type MetaInfo, got " + str(type(k)),
                path=self.get_path(),
            )
        if k in self.NUMERICAL:
            try:
                v = int(v)
            except ValueError:
                raise ConfigurationError(
                    _("Option {} couldn't be converted to a number: {}").format(k, v),
                    self.__path,
                ) from None
        if k not in self.keys():
            raise ConfigurationError(_("the key %s is unknown") % k, self.__path)
        super().__setitem__(k, v)
        self.__changed = True

    def __eq__(self, other):
        if not isinstance(other, LectureMetaData):
            return False
        # xor will filter the symetric diff. of both dictionaries; they are
        # equals if there are not elements
        has_elements = set(self.items()) ^ set(other.items())
        return not has_elements


@common.Singleton
class ConfFactory:
    """
    Factory which returns the corresponding instance of a user configuration. They
    are however not thread-safe.
    The "corresponding" configuration (object) is selected using first the root
    configuration and then, if present, the corresponding subdirectory configuration
    (if in a subdirectory).
    """

    def __init__(self):
        self._instances = {}

    def get_conf_instance(self, path):
        """get_conf_instance(path)
        Get a configuration object representing a configuration for a given
        path.
        If no configuration is found the method searches in the directories
        above, as long as it can determine whether it's still in the lecture.
        If no configuration is found, the default configuration object is
        returned.
        """
        if path is None:
            raise ValueError("Path expected")
        if path == "":
            path = os.getcwd()
        if not os.path.exists(path):
            raise ConfigurationError("specified path doesn't exist", path)
        if os.path.isfile(path):
            path = os.path.dirname(path)
        conf_path = os.path.abspath(os.path.join(path, CONF_FILE_NAME))
        if conf_path in self._instances:
            return self._instances[conf_path]
        # check directory above if in a subdirectory of a lecture
        if not os.path.exists(conf_path) and not common.is_lecture_root(path):
            dir_above = os.path.split(os.path.abspath(path))[0]
            if common.is_lecture_root(dir_above):
                conf_path = os.path.join(dir_above, CONF_FILE_NAME)
        try:
            self._instances[conf_path] = LectureMetaData(conf_path)
            if os.path.exists(conf_path):
                self._instances[conf_path].read()
        except UnicodeDecodeError:
            raise ValueError(
                _("{path}: File must be encoded in UTF-8").format(path=conf_path)
            ) from None
        except ET.ParseError as e:
            raise ConfigurationError(
                _("Configuration errorneous: ") + str(e),
                conf_path,
                e.position[0],
            ) from None
        return self._instances[conf_path]

    def get_conf_instance_safe(self, path):
        """Same as get_conf_instance, but returns a default configuration object
        if configuration could not be read due to an underlying error. This
        method should be used with care, it might swallow errors. It is intended
        to be used with the Mistkerl checkers.
        """
        try:
            return self.get_conf_instance(path)
        except (ET.ParseError, ConfigurationError, OSError, UnicodeDecodeError):
            return LectureMetaData(path)


class Translate:
    """t = Translate()
    t.set_language(lang)
    _ = t.get_translation
    print(_("translate me"))

    Custom translation class which can alter the language according to the set
    language. set_language raises ValueError if the language is unknown.
    """

    supported_languages = ["de", "fr", "en"]

    def __init__(self):
        self.en_fr = {
            "page": "page",
            "slide": "diapositive",
            "preface": "introduction",
            "appendix": "appendice",
            "table of contents": "table des matières",
            "chapters": "chapitres",
            "description of image": "description à l'image",
            "pages": "pages",
            "external image description": "description de l'image externe",
            "next": "suivant",
            "previous": "précédent",
            "chapter": "chapitre",
            "paper": "document",
            "remarks about the accessible version": "remarques concernant la version accessible",
            "note of editor": "Note de l'éditeur",
            "title page": "couverture",
            "glossary": "glossaire",
            "index": "index",
            "list of abbreviations": "abréviations",
            "list of tactile graphics": "list de la graphiques tactiles",
            "copyright notice": "avis de droit d'auteur",
            "not edited": "pas édité",
            "end of frame": "Fin cadre autour du texte",
            "end of box": "Fin de la bulle de texte",
        }
        for colour, trans in {
            "black": ("noir", "noire"),
            "blue": ("bleu", "bleue"),
            "brown": ("marron",) * 2,
            "grey": ("gris", "grise"),
            "green": ("vert", "verte"),
            "orange": ("orange",) * 2,
            "red": ("rouge",) * 2,
            "violet": ("violett", "violette"),
            "yellow": ("jaune",) * 2,
        }.items():
            masc, fem = trans
            self.en_fr["%s frame" % colour] = f"Cadre {masc} autour du texte"
            self.en_fr["%s box" % colour] = f"Bulle {fem} de texte"

        self.en_de = {
            "preface": "vorwort",
            "appendix": "anhang",
            "page": "Seite",
            "slide": "Folie",
            "table of contents": "inhaltsverzeichnis",
            "chapters": "kapitel",
            "description of image": "Beschreibung von Bild",
            "pages": "Seiten",
            "external image description": "Bildbeschreibung ausgelagert",
            "next": "weiter",
            "previous": "zurück",
            "chapter": "kapitel",
            "paper": "blatt",
            "remarks about the accessible version": "Hinweise zur barrierefreien Version",
            "note of editor": "Anmerkung des Bearbeiters",
            "title page": "Titelseite",
            "glossary": "Glossar",
            "index": "index",
            "list of abbreviations": "Abkürzungsverzeichnis",
            "list of tactile graphics": "Verzeichnis taktiler Grafiken",
            "copyright notice": "Hinweise zum Urheberrecht",
            "not edited": "nicht Übertragen",
            "end of frame": "Rahmenende",
            "end of box": "Ende des Kastens",
            "title": "Titel",
        }  # insert colours
        for colour, trans in {
            "black": "schwarzer",
            "blue": "blauer",
            "brown": "brauner",
            "grey": "grauer",
            "green": "grüner",
            "orange": "oranger",
            "red": "roter",
            "violet": "violetter",
            "yellow": "gelber",
        }.items():
            self.en_de["%s frame" % colour] = f"{trans} Rahmen"
            self.en_de["%s box" % colour] = f"{trans} Kasten"

        self.lang = "de"

    def set_language(self, lang):
        """Select target language; reject unsupported ones."""
        if lang not in self.supported_languages:
            supported_languages = ", ".join(self.supported_languages)
            raise ValueError(
                _("unsupported language {lang}; known languages: {languages}").format(
                    lang=lang, languages=supported_languages
                )
            )
        self.lang = lang

    def get_translation(self, origin):
        if self.lang == "en":
            return origin
        try:
            trans = getattr(self, "en_" + self.lang)
        except AttributeError:
            return origin
        try:
            return trans[origin]
        except KeyError:
            return origin

    def get_translation_and_upper_first(self, origin):
        s = self.get_translation(origin)
        return s[:1].upper() + s[1:] if s else ""
