"""What the writer saw in a picture, kept on disk: a reference picture is looked at once, not once per ComfyUI start.

One small file per picture and question, named by a hash, so two machines that share the models folder never write the same file."""
import hashlib

from .. import data_store


def _file(key):
    return data_store.path("seen", hashlib.sha256("\n".join(map(str, key)).encode()).hexdigest()[:40] + ".txt")


def recall(*key):
    """The text kept for this key, or None."""
    try:
        return _file(key).read_text(encoding="utf-8")
    except OSError:
        return None


def keep(text, *key):
    data_store.write_text(_file(key), text)
