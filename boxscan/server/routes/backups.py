"""Backups of a profile's box: made, downloaded, checked and restored."""
from pathlib import Path
from uuid import uuid4

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse

from ...box import backup, export
from .context import Context, json_body
from ..routing import Routes


MAX_BACKUP_UPLOAD_BYTES = 8 * 1024 ** 3


def router(ctx: Context) -> Routes:
    routes = Routes()
    # The shared names, read as they were when these routes were inside api.create_app.
    store = ctx.store
    boxes = ctx.boxes
    boxes_lock = ctx.boxes_lock
    profile_id = ctx.profile_id
    current_profile = ctx.current_profile
    profile_root = ctx.profile_root

    @routes.get("/api/backups")
    def backups_list():
        return {"backups": backup.listing(profile_root())}

    @routes.post("/api/backups")
    async def backups_create(request: Request):
        payload = await json_body(request)
        with_scans = payload.get("with_scans") is True
        manifest = backup.create(store.root, with_scans=with_scans,
                                 with_videos=with_scans and payload.get("with_videos") is True,
                                 app_version=export.app_version(), box_dir=profile_root(),
                                 profile=current_profile())
        return {"name": Path(manifest["path"]).name, "bytes": manifest["bytes"], "box": manifest["box"],
                "with_scans": manifest["with_scans"], "with_videos": manifest["with_videos"]}

    @routes.get("/api/backups/{name}")
    def backups_download(name: str):
        path = backup.folder(profile_root()) / name
        if not backup.NAME.match(name) or not path.is_file():
            raise HTTPException(404, "백업 파일을 찾을 수 없습니다.")
        return FileResponse(path, media_type="application/zip", filename=name)

    @routes.post("/api/backups/preview")
    async def backups_preview(request: Request):
        """Receive a backup zip, check it, and keep it until the user confirms the restore."""
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "백업 파일을 그대로 보내 주세요.")
        uploads = backup.folder(profile_root()) / "uploads"
        uploads.mkdir(exist_ok=True)
        token = uuid4().hex
        path = uploads / f"{token}.zip"
        size = 0
        try:
            with path.open("xb") as output:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_BACKUP_UPLOAD_BYTES:
                        raise HTTPException(413, "백업 파일이 너무 큽니다.")
                    output.write(chunk)
            summary = backup.inspect(path)
        except backup.BackupError as error:
            path.unlink(missing_ok=True)
            raise HTTPException(422, str(error)) from None
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return {"token": token, "summary": summary}

    @routes.post("/api/backups/restore")
    async def backups_restore(request: Request):
        payload = await json_body(request)
        token, name = payload.get("token"), payload.get("name")
        if isinstance(token, str) and len(token) == 32 and all(c in "0123456789abcdef" for c in token):
            path = backup.folder(profile_root()) / "uploads" / f"{token}.zip"
        elif isinstance(name, str) and backup.NAME.match(name):
            path = backup.folder(profile_root()) / name
        else:
            raise HTTPException(422, "복원할 백업을 다시 선택하세요.")
        if not path.is_file():
            raise HTTPException(404, "백업 파일을 찾을 수 없습니다. 다시 올려 주세요.")
        try:
            result = backup.restore(store.root, path, export.app_version(), box_dir=profile_root(),
                                    profile=current_profile())
            with boxes_lock:
                boxes.pop(profile_id(), None)  # the database file was replaced
        except backup.BackupError as error:
            raise HTTPException(422, str(error)) from None
        if token:
            path.unlink(missing_ok=True)
        result["safety_backup"] = Path(result["safety_backup"]).name
        return result

    return routes
