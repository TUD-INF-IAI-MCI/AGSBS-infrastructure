# This file does NOT test pandoc, but MAGSBS.pandoc ;)
# pylint: disable=too-many-public-methods,import-error,too-few-public-methods,missing-docstring,unused-variable,multiple-imports,invalid-name
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from xml.dom import minidom

import pandocfilters

import MAGSBS.datastructures as datastructures
import MAGSBS.errors as errors
import MAGSBS.pandoc as pandoc
from MAGSBS.config import MetaInfo

# these are the already normalized keys of the MetaInfo enum
META_DATA = {
    "Editor": "unique1",
    "SourceAuthor": "dummy",
    "WorkingGroup": "unique2",
    "Institution": "unique3",
    "Source": "unique4",
    "LectureTitle": "unique5",
    "SemesterOfEdit": "unique1990",
    "Language": "de",
    "path": "None",
}


def get_html_converter(meta_data=META_DATA, language="de"):
    h = pandoc.output_formats.html.HtmlConverter(meta_data, language=language)
    h.setup()
    return h


def get_epub_converter(meta_data=META_DATA):
    h = pandoc.output_formats.epub.EpubConverter(meta_data, language="de")
    h.setup()
    return h


def mkcache(file):
    return datastructures.FileCache(
        [
            (".", [os.path.dirname(file)], []),
            (os.path.dirname(file), [], [os.path.basename(file)]),
        ]
    )


class CleverTmpDir(tempfile.TemporaryDirectory):
    def __init__(self):
        self.cwd = os.getcwd()
        super().__init__()

    def __enter__(self):
        super().__enter__()
        os.chdir(self.name)

    def __exit__(self, a, b, c):
        os.chdir(self.cwd)
        super().__exit__(a, b, c)


class test_HTMLConverter(unittest.TestCase):
    def setUp(self):
        self.original_directory = os.getcwd()
        self.tmpdir = tempfile.mkdtemp()
        os.chdir(self.tmpdir)
        self.call_cleanup_on_me = None  # used for the OutputFormatters

    def tearDown(self):
        os.chdir(self.original_directory)
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        if self.call_cleanup_on_me:
            self.call_cleanup_on_me.cleanup()

    def convert_html(self, converter=None, document="Body\n"):
        """Convert a document and parse the complete generated HTML."""
        with CleverTmpDir():
            path = os.path.join("k99", "k99.md")
            os.mkdir(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as file:
                file.write(document)
            h = converter if converter is not None else get_html_converter()
            h.convert([path], cache=mkcache(path))
            return minidom.parse(path.replace(".md", ".html"))

    def test_that_translated_agsbs_styles_are_in_html_head(self):
        """Keep AGSBS colours and translated labels in the generated head."""
        labels = (
            ("de", "Anmerkung des Bearbeiters", "Roter Rahmen", "Titel"),
            ("en", "Note of editor", "Red frame", "title"),
            ("fr", "Note de l'éditeur", "Cadre rouge autour du texte", "title"),
        )
        for language, annotation, frame, title in labels:
            with self.subTest(language=language):
                h = get_html_converter(language=language)
                document = self.convert_html(h)
                head = document.getElementsByTagName("head")[0]
                styles = head.getElementsByTagName("style")
                css = "\n".join(node.firstChild.data for node in styles)
                self.assertIn(".underline", css)
                self.assertIn(".annotation", css)
                self.assertIn(".frame.red { border-color: #FF0000; }", css)
                self.assertIn(".box.blue { border-color: #0000FF; }", css)
                self.assertIn(annotation, css)
                self.assertIn(frame, css)
                self.assertIn(title, css)

    def test_that_pandoc_smallcaps_are_styled_in_html_output(self):
        with CleverTmpDir():
            path = os.path.join("k99", "k99.md")
            os.mkdir(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as file:
                file.write("This is normal text and [Small caps]{.smallcaps}.\n")
            h = get_html_converter()
            h.set_profile(pandoc.formats.ConversionProfile.VisuallyImpairedDefault)
            h.convert([path], cache=mkcache(path))
            with open(path.replace(".md", ".html"), encoding="utf-8") as f:
                data = f.read()
            self.assertTrue('class="smallcaps"' in data)
            self.assertTrue("font-variant: small-caps" in data)

    def test_that_agsbs_header_include_is_used_in_html_output(self):
        with CleverTmpDir():
            path = os.path.join("k99", "k99.md")
            os.mkdir(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as file:
                file.write("Body\n")
            h = get_html_converter()
            h.convert([path], cache=mkcache(path))
            with open(path.replace(".md", ".html"), encoding="utf-8") as f:
                data = f.read()
            self.assertTrue('<meta name="generator" content="pandoc" />' in data)
            self.assertTrue('<meta name="Einrichtung" content="unique3" />' in data)
            self.assertTrue(".annotation" in data)

    def test_that_unsupported_formats_are_detected(self):
        with self.assertRaises(NotImplementedError):
            pandoc.converter.Pandoc().get_formatter_for_format("mp4")

    def test_that_all_meta_data_is_inserted_into_head(self):
        document = self.convert_html()
        head = document.getElementsByTagName("head")[0]
        tags = head.getElementsByTagName("meta")
        metadata = {
            node.getAttribute("name"): node.getAttribute("content") for node in tags
        }
        self.assertEqual(metadata["author"], META_DATA["SourceAuthor"])
        self.assertEqual(metadata["Einrichtung"], META_DATA["Institution"])
        self.assertEqual(metadata["Arbeitsgruppe"], META_DATA["WorkingGroup"])
        self.assertEqual(metadata["Vorlagedokument"], META_DATA["Source"])
        self.assertEqual(metadata["Lehrgebiet"], META_DATA["LectureTitle"])
        self.assertEqual(
            metadata["Semester der Bearbeitung"], META_DATA["SemesterOfEdit"]
        )
        self.assertEqual(metadata["Bearbeiter"], META_DATA["Editor"])
        self.assertEqual(sum(node.getAttribute("name") == "author" for node in tags), 1)
        self.assertFalse(any(node.hasAttribute("href") for node in tags))
        self.assertFalse(document.getElementsByTagName("header"))

    def test_that_updated_metadata_is_escaped_in_html_output(self):
        """Preserve special characters when metadata changes after setup."""
        h = get_html_converter()
        value = 'Müller & O\'Neil "<AGSBS>" {value}'
        meta = {key: value for key in META_DATA}
        meta["Language"] = "fr"
        meta["path"] = None
        h.set_meta_data(meta)
        document = self.convert_html(h, "# Title & \\<test\\>\n\nBody\n")
        head = document.getElementsByTagName("head")[0]
        for node in head.getElementsByTagName("meta"):
            if node.getAttribute("name") not in ("", "generator", "viewport"):
                self.assertEqual(node.getAttribute("content"), value)
        self.assertEqual(document.documentElement.getAttribute("lang"), "fr")
        title = head.getElementsByTagName("title")[0].firstChild.data
        self.assertEqual(title, "Title & <test>")

    def test_title_is_contained_in_document(self):
        with CleverTmpDir():
            path = os.path.join("k99", "k99.md")
            os.mkdir(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as file:
                file.write("It works!\n=======\n\nbla\nblub\n")
            h = get_html_converter()
            h.convert([path], cache=mkcache(path))
            with open(path.replace(".md", ".html")) as f:
                data = f.read()
            self.assertTrue("<title>It works!</title>" in data)
            self.assertTrue("<h1" in data and "It works!" in data)
            self.assertFalse('<header id="title-block-header">' in data)

    def test_that_missing_key_raises_conf_error(self):
        meta = dict(META_DATA)
        meta.pop("SourceAuthor")
        self.assertRaises(errors.ConfigurationError, get_html_converter, meta)

    def test_that_language_is_set_on_document(self):
        meta = META_DATA.copy()
        meta["Language"] = "fr"
        with CleverTmpDir():
            path = os.path.join("k99", "k99.md")  # path within lecture
            os.mkdir(os.path.dirname(path))
            with open(path, "w") as file:
                file.write("It works!\n=========\n\nblah\nblub\n")
            h = get_html_converter(meta)
            h.convert([path], cache=mkcache(path))
            with open(path.replace(".md", ".html")) as f:
                data = f.read()
            self.assertTrue(
                'lang="fr"' in data and 'xml:lang="fr"' in data,
                repr(data[:250]),
            )

    def test_conentfilter_link_converter(self):
        """ast contains a link: 'target.md#target_id'.
        It should get converted to 'target.html#target_id'.
        """
        ast = {
            "blocks": [
                {
                    "t": "Link",
                    "c": [["", [], []], [], ["target.md#target_id", ""]],
                }
            ]
        }
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.html_link_converter, "html", None
        )
        self.assertTrue("target.html#target_id" in json.dumps(ast))

    def test_that_excluded_descriptions_file_is_written_for_long_formulas(self):
        long_formula = (
            "llloooooooooooooooooooooooooooooooooooooooooooooooooong "
            "foooooooooooooooormmmmmmmmmmmmmmmmmmmmmmmmmmmmmmm"
            "ullllllllaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        )
        with CleverTmpDir():
            path = os.path.join("k99", "k99.md")
            os.mkdir(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as file:
                file.write(f"${long_formula}$\n")
            h = get_html_converter()
            h.convert([path], cache=mkcache(path))

            html_path = path.replace(".md", ".html")
            excluded_path = os.path.join(
                os.path.dirname(path), "excluded-descriptions.html"
            )

            with open(html_path, encoding="utf-8") as file:
                html = file.read()
            self.assertIn('href="excluded-descriptions.html#', html)
            self.assertNotIn('href="k99/excluded-descriptions.html#', html)
            self.assertTrue(
                os.path.exists(excluded_path),
                f"expected excluded formula descriptions at {excluded_path}",
            )
            with open(excluded_path, encoding="utf-8") as file:
                excluded = file.read()
            self.assertIn(long_formula, excluded)


################################################################################


class test_EPUBConverter(unittest.TestCase):
    def setUp(self):
        self.original_directory = os.getcwd()
        self.tmpdir = tempfile.mkdtemp()
        os.chdir(self.tmpdir)
        self.call_cleanup_on_me = None  # used for the OutputFormatters

    def tearDown(self):
        os.chdir(self.original_directory)
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        if self.call_cleanup_on_me:
            self.call_cleanup_on_me.cleanup()

    def test_that_setup_writes_css_template(self):
        h = get_epub_converter()
        self.call_cleanup_on_me = h
        self.assertTrue(os.path.exists(h.css_path))
        with open(h.css_path, encoding="utf-8") as file:
            css = file.read()
        self.assertTrue("span.smallcaps" in css)
        self.assertTrue("font-variant: small-caps" in css)

    def test_that_formula_errors_point_to_chapter_file(self):
        """Report file and line of erroneous formula, not lecture root."""
        chapter = os.path.join("k01", "k01.md")
        os.mkdir("k01")
        with open(chapter, "w", encoding="utf-8") as file:
            file.write("# Title\n\nSome $x^2$ formula.\n")
        h = get_epub_converter()
        self.call_cleanup_on_me = h
        error = errors.MathError("bad", "x^2", formula_count=1)
        with (
            unittest.mock.patch.object(
                pandoc.output_formats.epub.EpubConverter,
                "_EpubConverter__get_json_ast",
                return_value={"blocks": []},
            ),
            unittest.mock.patch(
                "MAGSBS.pandoc.contentfilter.convert_formulas", side_effect=error
            ),
            self.assertRaises(errors.MathError) as ctx,
        ):
            h.convert([chapter], path=self.tmpdir)
        self.assertEqual(ctx.exception.path, chapter)
        self.assertEqual(ctx.exception.line, 3)

    def test_that_lecture_wide_errors_point_to_lecture_root(self):
        """Report lecture root for errors without affected file."""
        h = get_epub_converter()
        self.call_cleanup_on_me = h
        error = errors.SubprocessError(["pandoc"], "failed")
        with (
            unittest.mock.patch.object(
                pandoc.output_formats.epub.EpubConverter,
                "_EpubConverter__generate_ast",
                side_effect=error,
            ),
            self.assertRaises(errors.SubprocessError) as ctx,
        ):
            h.convert(["k01/k01.md"], path=self.tmpdir)
        self.assertEqual(ctx.exception.path, self.tmpdir)

    def test_conentfilter_link_converter(self):
        """ast contains a link: 'target.html#target_id'.
        It should get converted to 'ch003.xhtml#target_id'.
        meta contains the key 'target_id' with the chapter number '3' as value.
        """
        ast = {
            "blocks": [
                {
                    "t": "Link",
                    "c": [["", [], []], [], ["target.html#target_id", ""]],
                }
            ]
        }
        meta = {"ids": {"target_id": 3}}
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_link_converter, "epub", meta
        )
        self.assertTrue("ch003.xhtml#target_id" in json.dumps(ast))

    def test_conentfilter_convert_header_ids(self):
        """meta conatins 'k03' which is used as prefix for IDs.
        ast contains a header with the id: 'header_id'.
        It should get converted to 'k03_header_id'.
        ast contains an image link with the id: 'image_id'.
        It should get converted to 'image_k03_image_id'.
        """
        ast = {
            "blocks": [
                {
                    "t": "Link",
                    "c": [
                        ["", [], []],
                        [
                            {
                                "t": "Image",
                                "c": [
                                    ["", [], []],
                                    [],
                                    ["k02/bilder/image.png", ""],
                                ],
                            }
                        ],
                        ["image#image_id", ""],
                    ],
                },
                {"t": "Header", "c": [1, ["header_id", [], []], []]},
            ]
        }
        meta = "k03"
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_convert_header_ids, "epub", meta
        )
        self.assertTrue("k03_header_id" in json.dumps(ast))
        self.assertTrue("image#image_k03_image_id" in json.dumps(ast))

    def test_conentfilter_convert_image_header_ids(self):
        """ast contains a header with the id: 'image_id'.
        It should get converted to 'image_image_id'.
        """
        ast = {"blocks": [{"t": "Header", "c": [1, ["image_id", [], []], []]}]}
        ast = pandocfilters.walk(
            ast,
            pandoc.contentfilter.epub_convert_image_header_ids,
            "epub",
            None,
        )
        self.assertTrue("image_image_id" in json.dumps(ast))

    def test_conentfilter_remove_images_from_toc(self):
        """ast contains a header with the id: 'header_id1', Level 1 and text 'Text'.
        It should get converted to
        '<p id=\\"header_id1\\" class=\\"header pagebreak\\" data-level=\\"1\\">Text</p>'.
        ast contains a header with the id: 'header_id2', Level 2 and text 'Text'.
        It should get converted to
        '<p id=\\"header_id2\\" class=\\"header\\" data-level=\\"2\\">Text</p>'.
        """
        ast = {
            "blocks": [
                {
                    "t": "Header",
                    "c": [
                        1,
                        ["header_id1", [], []],
                        [{"t": "Str", "c": "Text"}],
                    ],
                },
                {
                    "t": "Header",
                    "c": [
                        2,
                        ["header_id2", [], []],
                        [{"t": "Str", "c": "Text"}],
                    ],
                },
            ]
        }
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_remove_images_from_toc, "epub", None
        )
        self.assertTrue(
            '<p id=\\"header_id2\\" class=\\"header\\" data-level=\\"2\\">Text</p>'
            in json.dumps(ast)
        )
        self.assertTrue(
            '<p id=\\"header_id1\\" class=\\"header pagebreak\\" data-level=\\"1\\">Text</p>'
            in json.dumps(ast)
        )

    def test_conentfilter_update_image_location(self):
        """meta conatins 'k03' which is used as prefix for URI.
        ast contains a image with path: 'image.png'.
        It should get converted to 'k03/image.png'.
        """
        ast = {"blocks": [{"t": "Image", "c": [["", [], []], [], ["image.png", ""]]}]}
        meta = "k03"
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_update_image_location, "epub", meta
        )
        self.assertTrue("k03/image.png" in json.dumps(ast))

    def test_conentfilter_create_back_link_ids(self):
        """ast contains a link with the id: 'target_id'.
        It should get converted to 'target_id_back'.
        """
        ast = {
            "blocks": [
                {
                    "t": "Link",
                    "c": [["", [], []], [], ["target.html#target_id", ""]],
                }
            ]
        }
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_create_back_link_ids, "epub", None
        )
        self.assertTrue("target_id_back" in json.dumps(ast))

    def test_conentfilter_create_back_links(self):
        """meta contains the key 'image_id_back' with the chapter number '3' as value.
        ast contains a RawBlock which includes the id in a paragraph: 'image_id'.
        The paragraph should contain the backlink with the target 'image_id_back'
        after the filter.
        """
        ast = {
            "blocks": [
                {
                    "t": "RawBlock",
                    "c": [
                        "html",
                        '<p id="image_id" class="header" data-level="2">Image</p>',
                    ],
                }
            ]
        }
        meta = {"ids": {"image_id_back": 3}}
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_create_back_links, "epub", meta
        )
        self.assertTrue(
            '<a href=\\"ch003.xhtml#image_id_back\\">Image</a>' in json.dumps(ast)
        )

    def test_conentfilter_collect_ids(self):
        """meta contains '{'chapter': 1, 'ids': {}}'.
        'chapter' in meta should be increased to 2.
        'ids' should contain '{'image_id': 1, 'header_id': 2, 'target_id': 2}'
        after the filter.
        """
        ast = {
            "blocks": [
                {
                    "t": "RawBlock",
                    "c": [
                        "html",
                        '<p id="image_id" class="header" data-level="2">Image</p>',
                    ],
                },
                {"t": "Header", "c": [1, ["header_id", [], []], []]},
                {
                    "t": "Link",
                    "c": [
                        ["target_id", [], []],
                        [],
                        ["target.html#target_id", ""],
                    ],
                },
            ]
        }
        meta = {"chapter": 1, "ids": {}}
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_collect_ids, "epub", meta
        )
        self.assertTrue(meta["chapter"] == 2)
        self.assertTrue("image_id" in meta["ids"] and meta["ids"]["image_id"] == 1)
        self.assertTrue("header_id" in meta["ids"] and meta["ids"]["header_id"] == 2)
        self.assertTrue("target_id" in meta["ids"] and meta["ids"]["target_id"] == 2)

    def test_conentfilter_unnumbered_toc(self):
        """ast contains a header with the id: 'header_id'.
        The class 'unnumbered' should be added to the ast.
        """
        ast = {"blocks": [{"t": "Header", "c": [1, ["header_id", [], []], []]}]}
        ast = pandocfilters.walk(
            ast, pandoc.contentfilter.epub_unnumbered_toc, "epub", None
        )
        self.assertTrue('["unnumbered"]' in json.dumps(ast))


################################################################################


class TestNavbarGeneration(unittest.TestCase):
    def setUp(self):
        self.files = (
            (".", ("anh01", "v01", "k01"), ("index.html",)),
            ("anh01", [], ("anh01.md",)),
            ("k01", (), ("k01.md",)),
            ("v01", (), ("v01.md",)),
        )
        self.cache = datastructures.FileCache(self.files)
        self.pagenumbers = []
        for i in range(1, 50):
            self.pagenumbers.append(datastructures.PageNumber("Seite", i))

        # set up test directory
        self.original_directory = os.getcwd()
        self.tmpdir = tempfile.mkdtemp()
        os.chdir(self.tmpdir)
        for d, _, files in self.files:
            if not os.path.exists(d):
                os.mkdir(d)
            for f in files:
                with open(os.path.join(d, f), "w") as file:
                    file.write("\n")

    def tearDown(self):
        os.chdir(self.original_directory)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def gen_nav(self, path, cache=None, pnums=None, conf=None):
        h = get_html_converter()
        pnums = pnums if pnums else self.pagenumbers
        return h.generate_page_navigation(
            path, (cache if cache else self.cache), pnums, conf=conf
        )

    def test_that_navbar_is_generated(self):
        start, end = self.gen_nav("k01/k01.md")
        self.assertTrue(start != None and end != None)
        self.assertTrue(isinstance(start, str) and isinstance(end, str))

    def test_that_pnum_gap_is_used(self):
        conf = {MetaInfo.Language: "de", MetaInfo.PageNumberingGap: 10}
        start, end = self.gen_nav("k01/k01.md", conf=conf)
        self.assertTrue("[5]" not in start + end)  # links to page 5 don't exist
        self.assertTrue(
            "[10]" in start + end,  # links to page 10 do exist
            "page number 10 doesn't exist; got: " + repr(start),
        )

    def test_that_roman_numbers_work(self):
        h = get_html_converter()
        pnums = [
            datastructures.PageNumber("page", i, is_arabic=False) for i in range(1, 20)
        ]
        conf = {MetaInfo.Language: "de", MetaInfo.PageNumberingGap: 5}
        path = "k01/k01.md"  # that has been initilized in the setup method
        start, end = h.generate_page_navigation(path, self.cache, pnums, conf=conf)
        self.assertTrue(
            "[V]" in start + end,
            "Expected page number V in output, but couldn't be found: " + repr(start),
        )

    def test_that_language_is_used(self):
        conf = {MetaInfo.Language: "en", MetaInfo.PageNumberingGap: 5}
        start, end = map(str.lower, self.gen_nav("k01/k01.md", conf=conf))
        self.assertTrue("nhalt]" not in start + end)
        self.assertTrue("table of contents]" in start + end)

    def test_that_link_to_next_file_if_missing_is_omitted(self):
        start, end = self.gen_nav("anh01/anh01.md")
        self.assertTrue(
            "k01/k01.html" in start + end,
            "previous chapter k01/k01.md not found; navbar: " + repr(start),
        )
        chapter_navigation = None
        for chapter_navigation in start.split("\n"):
            if chapter_navigation.endswith("inhalt.html)"):
                break
        self.assertTrue(
            chapter_navigation != None,
            (
                "A link to the next chapter should not exist, since there is "
                "none. However something makes this test believe that there is "
                "actually another link. Here's the navigation bar: "
            )
            + repr(start),
        )


class TestFile2JsonAst(unittest.TestCase):
    """Load Markdown files as Pandoc AST."""

    def test_that_pandoc_errors_name_file(self):
        """Attach absolute path of file to Pandoc error."""
        with (
            tempfile.NamedTemporaryFile("w", suffix=".md") as file,
            unittest.mock.patch(
                "MAGSBS.pandoc.contentfilter.load_pandoc_ast",
                side_effect=errors.SubprocessError(["pandoc"], "failed"),
            ),
            self.assertRaises(errors.SubprocessError) as ctx,
        ):
            pandoc.contentfilter.file2json_ast(file.name)
        self.assertEqual(ctx.exception.path, os.path.abspath(file.name))


class TestExecute(unittest.TestCase):
    """Run subprocesses with UTF-8 text exchange."""

    ECHO = [
        sys.executable,
        "-c",
        "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())",
    ]

    def test_that_text_round_trips_as_utf8(self):
        """Send and receive umlauts as UTF-8, independent of locale and stdout."""
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with (
            unittest.mock.patch("locale.getencoding", return_value="ascii"),
            unittest.mock.patch("sys.stdout", stdout),
        ):
            self.assertEqual(pandoc.formats.execute(self.ECHO, "Größe ∑"), "Größe ∑")

    def test_that_failing_command_reports_stderr(self):
        """Include stderr of failed command in error."""
        args = [sys.executable, "-c", "import sys; sys.exit('Fehler: Größe')"]
        with self.assertRaises(errors.SubprocessError) as ctx:
            pandoc.formats.execute(args)
        self.assertIn("Fehler: Größe", ctx.exception.message)

    def test_that_missing_command_raises_subprocess_error(self):
        """Report missing program as SubprocessError."""
        with self.assertRaises(errors.SubprocessError):
            pandoc.formats.execute(["matuc-does-not-exist"])
