"""Uploaded files go to Cloudinary when CLOUDINARY_URL is set, otherwise to local disk.

Stored paths stay /images/x, /uploads/x, /resume-files/x, so the frontend is unaffected.
"""
import io
import mimetypes
import os
import re
import traceback

import requests
from dotenv import load_dotenv

load_dotenv()  # the SDK reads CLOUDINARY_URL when imported

import cloudinary
import cloudinary.uploader
import cloudinary.utils
from fastapi import HTTPException
from fastapi.responses import FileResponse, RedirectResponse, Response

CLOUD = bool(os.getenv("CLOUDINARY_URL"))
if not CLOUD:
    print("WARNING: CLOUDINARY_URL not set, uploads go to local disk")

# URL prefix -> local folder
DIRS = {"images": "profile_images", "uploads": "uploads", "resume-files": "resume",
        "chat-files": "chat_files"}
for folder in DIRS.values():
    os.makedirs(folder, exist_ok=True)


def _asset(prefix: str, name: str):
    stem, ext = os.path.splitext(name)
    ext = ext.lstrip(".").lower()
    if prefix != "resume-files" and ext in {"png", "jpg", "jpeg", "gif", "webp"}:
        kind = "image"
    elif ext in {"mp4", "mp3"}:
        kind = "video"
    else:  # raw files keep the extension in their id
        kind, stem, ext = "raw", name, ""
    delivery = "authenticated" if prefix in ("resume-files", "chat-files") else "upload"
    return f"elevate/{prefix}/{stem}", ext, {"resource_type": kind, "type": delivery}


def _local(prefix: str, name: str) -> str:
    return os.path.join(DIRS[prefix], os.path.basename(name))


def save(prefix: str, name: str, data: bytes) -> str:
    if CLOUD:
        public_id, _, options = _asset(prefix, name)
        cloudinary.uploader.upload(io.BytesIO(data), public_id=public_id, **options)
    else:
        with open(_local(prefix, name), "wb") as f:
            f.write(data)
    return f"/{prefix}/{name}"


def serve(prefix: str, name: str):
    path = _local(prefix, name)
    if os.path.isfile(path):  # files saved before Cloudinary
        return FileResponse(path, filename=name if prefix == "resume-files" else None)
    if not CLOUD:
        raise HTTPException(status_code=404, detail="File not found")
    public_id, ext, options = _asset(prefix, name)
    if prefix != "resume-files":
        url, _ = cloudinary.utils.cloudinary_url(public_id, format=ext or None, secure=True, **options)
        return RedirectResponse(url)
    # private: fetched by the server so the link never reaches the browser
    res = requests.get(cloudinary.utils.private_download_url(public_id, ext, **options), timeout=30)
    if res.status_code != 200:
        raise HTTPException(status_code=404, detail="File not found")
    return Response(res.content, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{os.path.basename(name)}"'})


def serve_private(prefix: str, name: str, range_header: str = ""):
    """Sends the bytes through this server, so the storage link never reaches the browser."""
    headers = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
    path = _local(prefix, name)
    if os.path.isfile(path):
        return FileResponse(path, headers=headers)
    if not CLOUD:
        raise HTTPException(status_code=404, detail="File not found")
    public_id, ext, options = _asset(prefix, name)
    if options["type"] == "upload":  # chat files sent before they became private
        url, _ = cloudinary.utils.cloudinary_url(public_id, format=ext or None, secure=True, **options)
    else:
        url = cloudinary.utils.private_download_url(public_id, ext, **options)
    # shortcut: fetches the whole file for every range request (10MB upload cap); stream if the cap grows
    res = requests.get(url, timeout=30)
    if res.status_code != 200:
        raise HTTPException(status_code=404, detail="File not found")
    data, status = res.content, 200
    headers["Accept-Ranges"] = "bytes"
    wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)  # video seeking
    if wanted and any(wanted.groups()):
        first, last = wanted.groups()
        start = int(first) if first else max(len(data) - int(last), 0)
        end = min(int(last), len(data) - 1) if first and last else len(data) - 1
        if start > end:
            raise HTTPException(status_code=416, detail="Range not satisfiable")
        headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
        data, status = data[start:end + 1], 206
    media_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return Response(data, status_code=status, media_type=media_type, headers=headers)


def delete(url):
    """Best effort: a failed cleanup must not fail the user's request."""
    parts = (url or "").split("/")
    if len(parts) != 3 or parts[1] not in DIRS:
        return
    prefix, name = parts[1], parts[2]
    try:
        if os.path.isfile(_local(prefix, name)):
            os.remove(_local(prefix, name))
        if CLOUD:
            public_id, _, options = _asset(prefix, name)
            cloudinary.uploader.destroy(public_id, invalidate=True, **options)
    except Exception:
        traceback.print_exc()
