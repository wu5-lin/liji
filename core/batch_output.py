"""批处理输出在同一文件系统暂存，整批生成成功后再更新正式目录。"""
import warnings
from datetime import datetime
from pathlib import Path
from secrets import token_hex
from tempfile import mkdtemp


RESULTS_NAME = "NP-SAM_results"
_ARTIFACTS = {
    "data": {".csv", ".npz"},
    "original": {".png"},
    "overlay": {".png"},
    "histogram": {".png", ".pdf"},
}
_SUMMARIES = (
    "summary_stats.csv",
    "combined_figure.png", "combined_figure.pdf",
    "combined_sem_figure.png", "combined_sem_figure.pdf", "combined_sem_figure.tiff",
)


def desktop_destination(base, suffix=""):
    """The Windows clock may return the same timestamp for consecutive exports."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return base / f"{stamp}-{token_hex(6)}{suffix}"


def _artifacts(root):
    """只扫描本工具的输出位置，不递归进用户子目录，不碰手工精修结果。"""
    for name in _SUMMARIES:
        if (root / name).is_file():
            yield Path(name)
    for subdir, extensions in _ARTIFACTS.items():
        folder = root / subdir
        if not folder.exists():
            continue
        if folder.resolve() != root.resolve() / subdir:
            raise ValueError(f"结果子目录不能指向其他位置: {folder}")
        for path in folder.iterdir():
            if (path.is_file() and path.suffix.lower() in extensions
                    and not path.stem.lower().endswith("_refined")):
                yield path.relative_to(root)


def _remove_empty_dirs(root):
    for subdir in _ARTIFACTS:
        path = root / subdir
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def prepare_results_dir(folder, *, staged=None, full_batch=True):
    """更新批处理产物。仅导出当前图时，不动其他图和汇总。

    整批重跑时，将不再生成的旧产物移到 previous 下，避免混入本次汇总。
    替换期间暂存同名旧文件，遇到文件被占用等异常时回滚。
    """
    root = Path(folder) / RESULTS_NAME
    root.mkdir(parents=True, exist_ok=True)
    if root.resolve() != Path(folder).resolve() / RESULTS_NAME:
        raise ValueError(f"结果目录不能指向其他位置: {root}")

    incoming = set(_artifacts(staged)) if staged is not None else set()
    existing = set(_artifacts(root))
    stale = existing - incoming if full_batch else set()
    replaced = existing & incoming
    if stale:
        previous = root / "previous"
        previous.mkdir(exist_ok=True)
        if previous.resolve() != root.resolve() / "previous":
            raise ValueError(f"历史结果目录不能指向其他位置: {previous}")
        backup = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=previous))
    else:
        backup = Path(mkdtemp(prefix=".backup-", dir=root))
    moved = []
    published = []
    try:
        for rel in sorted(stale | replaced):
            dest = backup / rel
            dest.parent.mkdir(exist_ok=True)
            (root / rel).replace(dest)
            moved.append(rel)
        for rel in sorted(incoming):
            dest = root / rel
            dest.parent.mkdir(exist_ok=True)
            (staged / rel).replace(dest)
            published.append(rel)
    except BaseException:
        # 备份在暂存区之外；即使回滚被系统阻止，也保留可手工恢复的原件。
        for rel in reversed(published):
            (root / rel).replace(staged / rel)
        for rel in reversed(moved):
            (backup / rel).replace(root / rel)
        _remove_empty_dirs(backup)
        backup.rmdir()
        raise

    # 新结果已就位。清理备份遇到占用，应提示保留位置，不应报告整批失败。
    try:
        for rel in replaced:
            (backup / rel).unlink()
        _remove_empty_dirs(backup)
        if not stale:
            backup.rmdir()
        elif full_batch:
            _remove_empty_dirs(root)
    except OSError as exc:
        warnings.warn(f"结果已更新，未能完全清理备份 {backup}: {exc}")
    return root
