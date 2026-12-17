"""Sphinx configuration for alembic-pg-autogen documentation."""

import os
from importlib.metadata import metadata
from importlib.metadata import version as package_version

project = "alembic-pg-autogen"
project_copyright = "2026, eddie.land"
author = "Edward Jones"

# The installed package's version, which comes from the latest git tag. A build between two tags gives a dev version,
# such as 0.7.1.dev3. The part after `+` is the commit, which the page does not need.
release = package_version(project).partition("+")[0]
version = ".".join(release.split(".")[:2])

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.intersphinx",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx_copybutton",
    "sphinx_llms_txt",
    "sphinxext.opengraph",
    # Markdown pages: the changelog page includes CHANGELOG.md.
    "myst_parser",
]

# Read the Docs serves each version at /<language>/<version>/ and gives its URL here. sphinx-llms-txt and OpenGraph
# write absolute links from it. A local build uses the URL of the stable version.
html_baseurl = os.environ.get("READTHEDOCS_CANONICAL_URL", "https://alembic-pg-autogen.readthedocs.io/en/stable/")

# -- Open Graph ----------------------------------------------------------------
ogp_site_url = html_baseurl

# -- llms.txt ------------------------------------------------------------------
llms_txt_summary = metadata(project)["Summary"]

# -- MyST ----------------------------------------------------------------------
# An anchor for each changelog heading.
myst_heading_anchors = 3

# -- autodoc -----------------------------------------------------------------
# docs/api.rst lists the public API by hand. The type hints go in each parameter's description, not the signature.
autodoc_member_order = "bysource"
autodoc_typehints = "description"

# -- Napoleon ------------------------------------------------------------------
# The docstrings are Google style.
napoleon_google_docstring = True
napoleon_numpy_docstring = False

# -- Intersphinx --------------------------------------------------------------
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "alembic": ("https://alembic.sqlalchemy.org/en/latest/", None),
    "sqlalchemy": ("https://docs.sqlalchemy.org/en/20/", None),
}

# -- HTML output ---------------------------------------------------------------
# The sidebar shows the version, so a reader knows which release the page describes.
html_theme = "furo"
html_logo = "logo.png"
html_title = f"{project} {release}"
html_theme_options = {
    "source_repository": "https://github.com/eddieland/alembic-pg-autogen",
    "source_branch": "main",
    "source_directory": "docs/",
}
