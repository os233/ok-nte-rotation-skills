"""Local review and guarded first association. Embedded into a host run_task."""
import hashlib
import json
import os
from pathlib import Path


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def check(names, roster, slot):
    expected = list(roster)
    expected[slot - 1] = None
    if names != expected:
        raise ValueError("need three known peers in order and one unknown portrait")


def rescan(names, roster, before, after):
    if before == after or names != roster:
        raise ValueError("fresh four-slot match not confirmed")


def validate_db(db, plan):
    if not isinstance(db["team_presets"], list) or any(
        row["is_fixed"] is not False for row in db["team_presets"]
    ):
        raise ValueError("global fixed team")
    target = plan["roster"][plan["slot"] - 1]
    ids = [k for k, row in db["characters"].items() if row["name"] == target]
    if len(ids) > 1 or (ids and db["characters"][ids[0]]["feature_ids"]):
        raise ValueError("ambiguous name or already associated")
    return ids[0] if ids else None


def review(plan, directory):
    raw = (directory / "portrait.json").read_bytes()
    record = json.loads(raw)
    image = (directory / "portrait.png").read_bytes()
    if (record["plan"] != plan or digest(raw) != CONFIRM or record["image"] != digest(image)
            or json.loads((directory / "status.json").read_bytes())["state"] != "succeeded"):
        raise ValueError("preview or identity changed")
    return image


def scan(task, manager):
    from src.char.core.CharFactory import get_char_feature_by_pos

    task.next_frame()
    if not task.in_team_and_world() or task.is_boss() or task.find_lv() or task.has_health_bar():
        raise ValueError("not an idle world frame")
    active, _, count = task.in_team()
    if not active or count != 4:
        raise ValueError("expected four world slots")
    frame = task.frame.copy()
    names, images = [], []
    for index in range(4):
        image, _, _ = get_char_feature_by_pos(task, index, frame)
        ok, cid, _ = manager.match_feature(task, image)
        names.append(manager.get_character_info_by_id(cid)["char_name"] if ok else None)
        images.append(image)
    return names, images, digest(frame.tobytes())


def associate(manager, path, folder, original, plan, approved, existing):
    target = plan["roster"][plan["slot"] - 1]
    backup = folder / "db.before.json"
    with backup.open("xb") as stream:
        stream.write(original)
    if backup.read_bytes() != original or path.read_bytes() != original:
        raise ValueError("backup or database changed")
    db = manager._db
    with manager._data_lock, db._lock:
        expected = json.loads(original)
        if db._data != expected or path.read_bytes() != original:
            raise ValueError("stale service database")
        cid = existing or manager.create_character(target, "")
        if not existing:
            if not cid or cid in expected["characters"]:
                raise ValueError("creation failed")
            expected["characters"][cid] = {"name": target, "impl_id": "", "feature_ids": []}
        if db._data != expected or json.loads(path.read_bytes()) != expected:
            raise ValueError("creation unconfirmed; inspect backup")
        width, height = plan["size"]
        try:
            fid = manager.add_feature_to_character(cid, approved, width=width, height=height)
        except Exception:
            if not existing and db._data == expected and json.loads(path.read_bytes()) == expected:
                manager.delete_character(cid)
            raise
        if not fid and not existing and db._data == expected and json.loads(path.read_bytes()) == expected:
            manager.delete_character(cid)
        if not fid or fid in expected["features"]:
            raise ValueError("feature not saved; inspect backup")
        expected["features"][fid] = {"width": width, "height": height}
        expected["characters"][cid]["feature_ids"].append(fid)
        if db._data != expected or json.loads(path.read_bytes()) != expected:
            raise ValueError("association unconfirmed; inspect backup")
        return cid, fid, expected


def execute(task, plan):
    import cv2
    import numpy as np
    from src.char.custom.CustomCharManager import DB_PATH, CustomCharManager

    folder = Path(task.artifact_directory)
    path = Path(DB_PATH).resolve()
    if (os.getpid() != plan["pid"] or path != Path(plan["db"])
            or folder.parent.resolve() != path.parents[2] / "logs/mcp"):
        raise ValueError("wrong host or profile")
    import psutil

    if [p.pid for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() == "htgame.exe"] != [plan["game_pid"]]:
        raise ValueError("game changed")
    manager = CustomCharManager()
    original = path.read_bytes()
    if digest(original) != plan["db_hash"]:
        raise ValueError("database changed")
    existing = validate_db(json.loads(original), plan)
    roster, slot = plan["roster"], plan["slot"]
    names, images, stamp = scan(task, manager)
    check(names, roster, slot)
    portrait = images[slot - 1]
    if portrait.size == 0 or portrait.std() < 8:
        raise ValueError("empty portrait")
    plan = {**plan, "size": [task.width, task.height]}
    if not CONFIRM:
        success, encoded = cv2.imencode(".png", portrait)
        if not success:
            raise ValueError("crop encoding failed")
        image = encoded.tobytes()
        record = {"plan": plan, "image": digest(image), "names": names}
        raw = json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf8")
        (folder / "portrait.png").write_bytes(image)
        (folder / "portrait.json").write_bytes(raw)
        return {"next": "confirm_identity", "review_id": digest(raw)}
    preview = folder.parent / PREVIEW
    image = review(plan, preview)
    approved = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
    if approved is None or approved.shape != portrait.shape or cv2.norm(
        approved, portrait, cv2.NORM_L2
    ) / portrait.size ** 0.5 > 12:
        raise ValueError("reviewed portrait no longer matches")
    (preview / "save.attempt").touch(exist_ok=False)
    cid, fid, expected = associate(manager, path, folder, original, plan, approved, existing)
    try:
        task.sleep(0.35)
        after, _, next_stamp = scan(task, manager)
        rescan(after, roster, stamp, next_stamp)
        if json.loads(path.read_bytes()) != expected or manager._db._data != expected:
            raise ValueError("database changed during rescan")
    except Exception:
        if json.loads(path.read_bytes()) == expected and manager._db._data == expected:
            manager.remove_feature_from_character(cid, fid)
            if not existing:
                manager.delete_character(cid)
            if json.loads(path.read_bytes()) != json.loads(original):
                raise ValueError("rollback unconfirmed; inspect db.before.json")
        raise
    (folder / "verified.json").write_text(
        json.dumps({"names": after, "feature": fid, "before": stamp, "after": next_stamp}),
        encoding="utf8")
    return {"next": "restore_active", "rescanned": True, "names": after}


CONFIRM = None
PREVIEW = None
PLAN = None
