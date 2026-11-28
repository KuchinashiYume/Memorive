"""Front matter of RawMD, CleanMD and card files: between the first two lines that are only "---"
(trailing spaces allowed), so a value such as "title: A---B" does not end it.
"""
import re

_FENCE = re.compile(r"(?m)^\ufeff?---[ \t]*(?=\r?$)")  # a byte-order mark may open the file


def front_matter_fences(text):
    found = _FENCE.finditer(text)
    first = next(found, None)
    second = next(found, None)
    return None if second is None else (first, second)


def split_front_matter(text):
    """For a file whose values hold no "---", the same three parts as text.split("---", 2); after starts
    right after the closing "---", line break included.
    """
    found = front_matter_fences(text)
    if found is None:
        return None
    first, second = found
    return text[:first.start()], text[first.end():second.start()], text[second.end():]
