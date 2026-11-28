import os

from .markdown import MarkdownLoader


def split_doc(filename, doc_content):
    extension = os.path.splitext(filename)[1].lower()
    loader = _choose_loader(extension)
    return loader.split_doc(doc_content)


def _choose_loader(extension: str):
    if (extension == ".md"):
        return MarkdownLoader()

    raise ValueError(f"File of type '{extension}' is not currently supported")


__all__ = [
    "split_doc"
]
