"""
FolderWatcher — monitors mounted local folders and refreshes symlinks.
Uses watchdog for real-time file change detection.

Usage (called from server startup):
    from tools.folder_watcher import start_folder_watcher
    start_folder_watcher()
"""
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)
_observer = None


def _refresh_symlinks(mount_dir: Path, src_dir: Path):
    """Re-link new/changed files in a mounted folder."""
    import platform, shutil
    if not src_dir.exists():
        return
    for item in src_dir.iterdir():
        if item.is_file() and not item.name.startswith("."):
            target = mount_dir / item.name
            if not target.exists():
                try:
                    if platform.system() == "Windows":
                        shutil.copy2(item, target)
                    else:
                        target.symlink_to(item)
                    logger.info(f"[FolderWatcher] Linked new file: {item.name}")
                except Exception as e:
                    logger.warning(f"[FolderWatcher] Cannot link {item.name}: {e}")


def start_folder_watcher(uploads_dir: Path = None):
    """Start background file watcher for all mounted folders."""
    global _observer
    try:
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler
    except ImportError:
        logger.warning("[FolderWatcher] watchdog not installed — auto-sync disabled. Run: pip install watchdog")
        return

    if uploads_dir is None:
        root = Path(__file__).resolve().parent.parent
        uploads_dir = root / "WorkDatabase" / "uploads"

    if not uploads_dir.exists():
        return

    class Handler(FileSystemEventHandler):
        def __init__(self, mount_dir: Path, src_dir: Path):
            self.mount_dir = mount_dir
            self.src_dir = src_dir
        def on_created(self, event):
            if not event.is_directory:
                _refresh_symlinks(self.mount_dir, self.src_dir)
        def on_modified(self, event):
            if not event.is_directory:
                _refresh_symlinks(self.mount_dir, self.src_dir)

    observer = Observer()
    watched = 0
    for mount_dir in uploads_dir.iterdir():
        if mount_dir.is_dir() and mount_dir.name.startswith("__folder__"):
            manifest_f = mount_dir / "_FOLDER_MANIFEST.json"
            if manifest_f.exists():
                try:
                    m = json.loads(manifest_f.read_text(encoding="utf-8"))
                    src = Path(m["source_path"])
                    if src.exists():
                        observer.schedule(Handler(mount_dir, src), str(src), recursive=False)
                        watched += 1
                        logger.info(f"[FolderWatcher] Watching: {src}")
                except Exception as e:
                    logger.warning(f"[FolderWatcher] Cannot watch {mount_dir.name}: {e}")

    if watched > 0:
        _observer = observer
        observer.start()
        logger.info(f"[FolderWatcher] Started — {watched} folder(s)")


def stop_folder_watcher():
    global _observer
    if _observer and _observer.is_alive():
        _observer.stop()
        _observer.join()
        logger.info("[FolderWatcher] Stopped")
