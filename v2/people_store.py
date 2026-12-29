"""People kept outside the workflows: each one is a folder of pictures, input/people/<name>, with a description, tags and what each
picture shows in the Samurai Forge data folder. The folder is the set: a picture put there by hand belongs to the person too."""
import asyncio
import filecmp
import re
import shutil

from aiohttp import web
from server import PromptServer

from .. import data_store, image_library

FOLDER = image_library.PEOPLE
FILE = "people.json"


def _name(value):
    name = " ".join(str(value or "").split())
    if not name or len(name) > 80 or name.startswith(".") or name.endswith(".") or re.search(r'[/\\:*?"<>|\x00-\x1f]', name):
        raise ValueError('Give the person a name without / \\ : * ? " < > | and not starting or ending with a dot.')
    return name


def _folder(name):
    return image_library.input_root() / FOLDER / _name(name)


def _store():
    return data_store.read_json(data_store.folder() / FILE)


def _keep(store):
    data_store.write_json(data_store.folder() / FILE, store)


def _pictures(name):
    folder = _folder(name)
    return sorted(path.name for path in folder.iterdir() if path.is_file() and path.suffix.lower() in image_library.EXTENSIONS) if folder.is_dir() else []


def person(name, store=None):
    about = (_store() if store is None else store).get(name, {})
    known = about.get("pictures", {})
    return {"name": name, "description": about.get("description", ""), "tags": about.get("tags", []),
            "pictures": [{"file": f"{FOLDER}/{name}/{file}", "note": known.get(file, {}).get("note", ""), "pin": bool(known.get(file, {}).get("pin"))} for file in _pictures(name)]}


def everyone():
    root, store = image_library.input_root() / FOLDER, _store()
    return [person(path.name, store) for path in sorted(root.iterdir(), key=lambda path: path.name.lower()) if path.is_dir() and not path.name.startswith(".")] if root.is_dir() else []


def _bring(folder, file):
    """The name in the person's folder of an input picture; one from elsewhere is copied, so what uses the original keeps working."""
    source = image_library.resolve(file)
    if source.parent == folder:
        return source.name
    target = folder / source.name
    if not (target.exists() and filecmp.cmp(source, target, shallow=False)):
        target = image_library._unique(target)
        shutil.copy2(source, target)
    return target.name


def save(name, pictures=(), description=None, tags=None):
    """Makes or changes a person. `pictures` are added: [{"file", "note", "pin"}]. Returns the person and where each file went."""
    name, folder = _name(name), _folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    went = {}
    with image_library._store_lock:
        store, known, notes = _store(), image_library.tags(), image_library.descriptions()
        about = store.setdefault(name, {})
        before = {name.lower(), *about.get("tags", [])}
        if description is not None:
            about["description"] = str(description).strip()
        if tags is not None:
            about["tags"] = list(dict.fromkeys(tag for word in tags if (tag := str(word).strip().lower()[:40])))[:30]
        for entry in pictures:
            file = _bring(folder, entry["file"])
            path = went[entry["file"]] = f"{FOLDER}/{name}/{file}"
            # what is not said stays as it was
            shown = about.setdefault("pictures", {}).setdefault(file, {})
            if "note" in entry:
                shown["note"] = str(entry["note"] or "").strip()
            if "pin" in entry:
                shown["pin"] = bool(entry["pin"])
            if path != entry["file"]:
                for table in (known, notes):
                    if entry["file"] in table and path not in table:
                        table[path] = dict(table[entry["file"]]) if table is known else table[entry["file"]]
        # their name and tags are the user's own, so a new look by the vision model leaves them in place
        mine = list(dict.fromkeys([name.lower(), *about.get("tags", [])]))
        for file in _pictures(name):
            path = f"{FOLDER}/{name}/{file}"
            entry = known.setdefault(path, {"people": 1, "gender": "none", "nsfw": False, "subject": "person", "style": "", "tags": [], "caption": "", "theme": "people", "model": "manual"})
            entry["own"] = list(dict.fromkeys([*mine, *(tag for tag in entry.get("own", []) if tag not in before)]))
            entry["tags"] = list(dict.fromkeys([*entry["own"], *(tag for tag in entry.get("tags", []) if tag not in before)]))[:50]
        image_library.save_tags(known)
        image_library.save_descriptions(notes)
        _keep(store)
    return {"person": person(name), "went": went}


def rename(name, to):
    source, target = _folder(name), _folder(to)
    if target.exists() or not source.is_dir():
        raise ValueError(f"There is already a person called {_name(to)}." if target.exists() else "That person is not there any more.")
    moves = {f"{FOLDER}/{_name(name)}/{file}": f"{FOLDER}/{_name(to)}/{file}" for file in _pictures(name)}
    source.rename(target)
    image_library.carry(moves)
    with image_library._store_lock:
        store, known = _store(), image_library.tags()
        store[_name(to)] = store.pop(_name(name), {})
        _keep(store)
        for path in moves.values():
            for field in ("own", "tags"):
                if path in known:
                    known[path][field] = [tag for tag in known[path].get(field, []) if tag != _name(name).lower()]
        image_library.save_tags(known)
    for follow in image_library.moved:
        follow(list(moves.items()))
    return save(to)


def remove(name, file=None):
    """Deletes one picture of a person, or the person with all their pictures; anything else in the folder stays."""
    folder, files = _folder(name), _pictures(name)
    gone = files if file is None else [one for one in files if f"{FOLDER}/{_name(name)}/{one}" == file]
    for one in gone:
        (folder / one).unlink()
    image_library.carry(dict.fromkeys(f"{FOLDER}/{_name(name)}/{one}" for one in gone))
    with image_library._store_lock:
        store = _store()
        for one in gone:
            store.get(_name(name), {}).get("pictures", {}).pop(one, None)
        if file is None:
            store.pop(_name(name), None)
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        _keep(store)
    return {"deleted": len(gone)}


routes = PromptServer.instance.routes


async def _answer(work, *args):
    try:
        return web.json_response(await asyncio.get_running_loop().run_in_executor(None, work, *args))
    except (ValueError, OSError) as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.get("/samuraiforge/v2/people")
async def _people_route(request):
    return await _answer(lambda: {"people": everyone()})


@routes.post("/samuraiforge/v2/people/save")
async def _save_route(request):
    body = await request.json()
    pictures = [entry for entry in body.get("pictures") or [] if isinstance(entry, dict) and isinstance(entry.get("file"), str)]
    return await _answer(save, body.get("name"), pictures, body.get("description"), body["tags"] if isinstance(body.get("tags"), list) else None)


@routes.post("/samuraiforge/v2/people/rename")
async def _rename_route(request):
    body = await request.json()
    return await _answer(rename, body.get("name"), body.get("to"))


@routes.post("/samuraiforge/v2/people/delete")
async def _delete_route(request):
    body = await request.json()
    return await _answer(remove, body.get("name"), body.get("file"))
