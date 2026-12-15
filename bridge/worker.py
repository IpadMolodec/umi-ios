#!/usr/bin/env python3
# Safe one-shot GitHub task worker for the UMI Termux/Debian bridge.
# Only fixed read-only operations are accepted. Task JSON cannot provide commands,
# paths, URLs, or shell fragments.

import argparse
import fcntl
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BRANCH = "termux-bridge"
LOCAL_BRANCH = "bridge-test"
MAX_TASK_BYTES = 4096
MAX_STDOUT = 12000
MAX_STDERR = 4000
TASK_ID_RE = re.compile(r"^[A-Za-z0-9]{1,32}$")

# Every operation is fixed in code. No task-supplied command or path is executed.
OPERATIONS = {
    "ping": None,
    "disk": ["df", "-h"],
    "memory": ["free", "-h"],
    "git_status": ["git", "-C", "/root/umi-ios", "status", "--short", "--branch"],
    "git_log": ["git", "-C", "/root/umi-ios", "log", "-5", "--oneline"],
    "xnu_source_probe": ["find", "/root", "-maxdepth", "9", "-type", "f", "-path", "*/bsd/kern/bsd_init.c"],
    "apfs_files": ["find", "/root/apfs-fuse", "-maxdepth", "2", "-type", "f"],
    "apfs_io_review": ["python3", "/root/umi-ios/bridge/scripts/apfs_io_review.py"],
    "apfs_fix_diskimagefile_syntax": ["python3", "/root/umi-ios/bridge/scripts/fix_diskimagefile_syntax.py"],
    "apfs_build": ["cmake", "--build", "/root/apfs-fuse/build", "-j2"],
    "apfs_export_appos_checked": ["python3", "/root/umi-ios/bridge/scripts/export_appos_checked.py"],
    "apfs_export_systemos_checked": ["python3", "/root/umi-ios/bridge/scripts/export_systemos_checked.py"],
    "apfs_export_os_checked": ["python3", "/root/umi-ios/bridge/scripts/export_os_checked.py"],
    "audit_appos_fresh": ["python3", "/root/tools/audit-apfs-export.py", "/root/ios16-export-test/AppOS-iofix-0076"],
    "audit_systemos_fresh": ["python3", "/root/tools/audit-apfs-export.py", "/root/ios16-export-test/SystemOS-iofix-0082"],
    "audit_os_existing": ["python3", "/root/tools/audit-apfs-export.py", "/root/ios16-export-test/OS-iofix-0087"],
    "inventory_os_shallow": ["python3", "/root/umi-ios/bridge/scripts/inventory_os_shallow.py"],
    "inventory_os_detail": ["python3", "/root/umi-ios/bridge/scripts/inventory_os_detail.py"],
    "audit_os_recursive": ["python3", "/root/umi-ios/bridge/scripts/audit_os_recursive.py"],
    "audit_os_symlinks_crossvol": ["python3", "/root/umi-ios/bridge/scripts/audit_os_symlinks_crossvol.py"],
    "check_systemos_libstdcxx": ["python3", "/root/umi-ios/bridge/scripts/check_systemos_libstdcxx.py"],
    "apfs_patch_read_errors": ["python3", "/root/umi-ios/bridge/scripts/patch_apfsdir_read_errors.py"],
    "audit_appos": [
        "python3", "/root/tools/audit-apfs-export.py",
        "/root/ios16-export-test/AppOS",
    ],
    "apfs_dir_attribute_source": ["grep", "-n", "-A90", "-B15", "GetAttribute", "/root/apfs-fuse/ApfsLib/ApfsDir.cpp"],
    "apfs_symlink_constants": ["grep", "-n", "-E", "SYMLINK_EA_NAME|XATTR_DATA_STREAM|XATTR_DATA_EMBEDDED|j_xattr", "/root/apfs-fuse/ApfsLib/ApfsDir.h", "/root/apfs-fuse/ApfsLib/ApfsDir.cpp"],
    "apfs_symlink_definitions": ["grep", "-R", "-n", "-E", "SYMLINK_EA_NAME|XATTR_DATA_STREAM|XATTR_DATA_EMBEDDED|#define.*XATTR", "/root/apfs-fuse"],
    "apfs_readfile_source": ["grep", "-n", "-A55", "-B12", "ReadFile", "/root/apfs-fuse/ApfsLib/ApfsDir.cpp"],
    "apfs_readblocks_source": ["grep", "-R", "-n", "-A35", "-B8", "ReadBlocks", "/root/apfs-fuse/ApfsLib"],
    "apfs_container_readblocks_source": ["grep", "-R", "-n", "-A45", "-B10", "ApfsContainer::ReadBlocks", "/root/apfs-fuse/ApfsLib"],
    "apfs_disk_read_source": ["grep", "-R", "-n", "-A45", "-B10", "Disk::Read", "/root/apfs-fuse/ApfsLib"],
    "apfs_disk_read_candidates": ["grep", "-R", "-n", "-E", "Read\\(|class .*Disk|struct .*Disk", "/root/apfs-fuse"],
    "apfs_device_linux_read_source": ["grep", "-n", "-A85", "-B10", "bool DeviceLinux::Read", "/root/apfs-fuse/ApfsLib/DeviceLinux.cpp"],
    "apfs_device_dmg_read_source": ["grep", "-n", "-A130", "-B10", "bool DeviceDMG::Read", "/root/apfs-fuse/ApfsLib/DeviceDMG.cpp"],
    "apfs_diskimagefile_read_source": ["grep", "-n", "-A70", "-B12", "DiskImageFile::Read", "/root/apfs-fuse/ApfsLib/DiskImageFile.cpp"],
    "apfs_diskimagefile_read_calls": ["grep", "-R", "-n", "-A8", "-B8", "m_image.Read", "/root/apfs-fuse/ApfsLib"],
    "apfs_diskimagefile_all_read_calls": ["grep", "-R", "-n", "-A12", "-B8", "m_img.Read", "/root/apfs-fuse/ApfsLib"],
    "apfs_diskimagefile_read_callers": ["grep", "-R", "-n", "-E", "m_(img|image)\\.Read|DiskImageFile.*Read", "/root/apfs-fuse/ApfsLib"],
    "apfs_sparse_image_source": ["grep", "-n", "-A130", "-B12", "DeviceSparseImage::", "/root/apfs-fuse/ApfsLib/DeviceSparseImage.cpp"],
    "apfs_diskimagefile_header": ["grep", "-n", "-A90", "-B15", "class DiskImageFile", "/root/apfs-fuse/ApfsLib/DiskImageFile.h"],
    "apfs_device_dmg_open_source": ["grep", "-n", "-A145", "-B10", "bool DeviceDMG::Open", "/root/apfs-fuse/ApfsLib/DeviceDMG.cpp"],
    "apfs_fuse_git_status": ["git", "-C", "/root/apfs-fuse", "status", "--short", "--branch"],
    "ios_recent_logs": [
        "find", "/root/umi-ios", "-maxdepth", "3", "-type", "f", "-name", "*.log",
    ],
    "termux_agent_probe": None,
    "termux_git_log": None,
    "termux_git_status": None,
    "termux_disk": None,
    "termux_memory": None,
    "termux_apfs_files": None,
    "termux_audit_appos": None,
    "termux_apfs_export_source": None,
    "termux_apfs_export_source_tail": None,
    "termux_ios_recent_logs": None,
}


class WorkerError(RuntimeError):
    pass


def git(*args, check=True, timeout=30):
    p = subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True,
        timeout=timeout, check=False,
    )
    if check and p.returncode != 0:
        raise WorkerError((p.stderr or p.stdout or f"git exited {p.returncode}").strip())
    return p.stdout


def validate_task(raw, expected_id):
    if len(raw) > MAX_TASK_BYTES:
        raise WorkerError("task exceeds 4096-byte limit")
    try:
        task = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorkerError(f"invalid task JSON: {exc}") from exc
    if not isinstance(task, dict) or set(task) != {"id", "op", "args"}:
        raise WorkerError("task must contain exactly: id, op, args")
    task_id, op, args = task["id"], task["op"], task["args"]
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        raise WorkerError("invalid task id")
    if task_id != expected_id:
        raise WorkerError("task id does not match filename")
    if not isinstance(op, str) or op not in OPERATIONS:
        raise WorkerError("operation is not allowlisted")
    if args != {}:
        raise WorkerError("this worker version accepts only empty args")
    return op


def run_operation(op):
    command = OPERATIONS[op]
    if op in ("termux_agent_probe", "termux_git_log", "termux_git_status", "termux_disk", "termux_memory", "termux_apfs_files", "termux_audit_appos", "termux_apfs_export_source", "termux_apfs_export_source_tail", "termux_ios_recent_logs"):
        if op == "termux_agent_probe":
            headers = {"Content-Type": "application/json"}
        else:
            token_path = Path("/root/.config/termux-agent/token")
            if not token_path.is_file():
                return {"returncode": 1, "stdout": "", "stderr": "Termux token is not installed in Debian"}
            token = token_path.read_text(encoding="utf-8").strip()
            if not token:
                return {"returncode": 1, "stdout": "", "stderr": "Termux token file is empty"}
            headers = {"Content-Type": "application/json", "Authorization": "Bearer " + token}
        termux_task = {
            "termux_git_log": "git_log",
            "termux_git_status": "git_status",
            "termux_disk": "disk",
            "termux_memory": "memory",
            "termux_apfs_files": "apfs_files",
            "termux_audit_appos": "audit_appos",
            "termux_apfs_export_source": "apfs_export_source",
            "termux_apfs_export_source_tail": "apfs_export_source_tail",
            "termux_ios_recent_logs": "ios_recent_logs",
        }.get(op, "git_log")
        request = urllib.request.Request(
            "http://127.0.0.1:18000/run",
            data=json.dumps({"task": termux_task}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                body = response.read(16000).decode("utf-8", errors="replace")
                return {"returncode": 0, "stdout": body, "stderr": ""}
        except urllib.error.HTTPError as exc:
            return {"returncode": 1, "stdout": "", "stderr": f"Termux agent returned HTTP {exc.code}"}
        except Exception as exc:
            return {"returncode": 1, "stdout": "", "stderr": f"Termux agent unreachable: {exc}"}
    if command is None:
        return {"returncode": 0, "stdout": "pong", "stderr": ""}
    p = subprocess.run(
        command, cwd=REPO, capture_output=True, text=True,
        timeout=300 if op == "apfs_export_os_checked" else 600 if op in ("audit_os_recursive", "audit_os_symlinks_crossvol") else 120 if op in ("audit_appos", "audit_appos_fresh", "audit_systemos_fresh", "audit_os_existing", "audit_os_recursive", "apfs_build", "apfs_export_systemos_checked", "check_systemos_libstdcxx") else 30, check=False,
    )
    return {
        "returncode": p.returncode,
        "stdout": p.stdout[-MAX_STDOUT:],
        "stderr": p.stderr[-MAX_STDERR:],
    }


def remote_has_result(task_id, task_sha256):
    """A result is reusable only for the exact bytes of the queued task."""
    path = f"bridge/outbox/{task_id}-result.json"
    p = subprocess.run(
        ["git", "show", f"origin/{BRANCH}:{path}"],
        cwd=REPO, capture_output=True, text=True, check=False,
    )
    if p.returncode != 0:
        return False
    try:
        existing = json.loads(p.stdout)
    except json.JSONDecodeError:
        return False
    return (
        existing.get("id") == task_id
        and existing.get("task_sha256") == task_sha256
        and isinstance(existing.get("result"), dict)
    )


def publish(task_id, op, task_sha256, result):
    out_path = REPO / "bridge" / "outbox" / f"{task_id}-result.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"id": task_id, "op": op, "task_sha256": task_sha256,
         "status": "ok" if result.get("returncode") == 0 else "error",
         "result": result},
        ensure_ascii=False, indent=2,
    ) + "\n"
    out_path.write_text(payload, encoding="utf-8")
    git("add", "--", str(out_path.relative_to(REPO)))
    git(
        "-c", "user.name=Termux Bridge",
        "-c", "user.email=bridge@localhost",
        "commit", "-m", f"Bridge result {task_id}",
    )
    git("push", "origin", f"HEAD:{BRANCH}", timeout=60)


def process_pending():
    git("fetch", "origin", BRANCH)
    git("merge", "--ff-only", f"origin/{BRANCH}")

    names = git("ls-tree", "-r", "--name-only", f"origin/{BRANCH}", "--", "bridge/inbox")
    task_paths = sorted(
        line.strip() for line in names.splitlines()
        if re.fullmatch(r"bridge/inbox/[A-Za-z0-9]{1,32}-[A-Za-z0-9_-]+\.json", line.strip())
    )

    # Result paths are keyed only by task ID. Reject duplicate IDs before
    # processing so two inbox files cannot overwrite the same result.
    ids = []
    for task_path in task_paths:
        match = re.fullmatch(
            r"bridge/inbox/([A-Za-z0-9]{1,32})-[A-Za-z0-9_-]+\\.json", task_path
        )
        if match:
            ids.append(match.group(1))
    duplicates = sorted({task_id for task_id in ids if ids.count(task_id) > 1})
    if duplicates:
        raise WorkerError("duplicate task IDs in inbox: " + ", ".join(duplicates))

    for path in task_paths:
        filename_match = re.fullmatch(
            r"bridge/inbox/([A-Za-z0-9]{1,32})-[A-Za-z0-9_-]+\.json", path
        )
        if filename_match is None:
            continue
        task_id = filename_match.group(1)
        raw = subprocess.run(
            ["git", "show", f"origin/{BRANCH}:{path}"],
            cwd=REPO, capture_output=True, check=False, timeout=15,
        )
        if raw.returncode != 0:
            continue
        task_sha256 = hashlib.sha256(raw.stdout).hexdigest()
        if remote_has_result(task_id, task_sha256):
            continue
        try:
            op = validate_task(raw.stdout, task_id)
            result = run_operation(op)
        except Exception as exc:
            op = "invalid task"
            result = {"returncode": 1, "stdout": "", "stderr": str(exc)[:MAX_STDERR]}
        publish(task_id, op, task_sha256, result)
        print(f"Processed {task_id}: {op} [{task_sha256[:12]}]", flush=True)
        return True

    return False


def main():
    parser = argparse.ArgumentParser(description="Run the safe GitHub bridge worker.")
    parser.add_argument("--once", action="store_true", help="process at most one task (default)")
    parser.add_argument("--watch", action="store_true", help="poll GitHub continuously for tasks")
    parser.add_argument("--interval", type=int, default=15, help="poll interval in seconds (default: 15)")
    args = parser.parse_args()

    if args.interval < 5 or args.interval > 300:
        raise WorkerError("poll interval must be between 5 and 300 seconds")
    if not (REPO / ".git").exists():
        raise WorkerError(f"repository not found: {REPO}")
    current = git("branch", "--show-current").strip()
    if current != LOCAL_BRANCH:
        raise WorkerError(
            f"expected local branch {LOCAL_BRANCH!r}, currently on {current!r}; "
            "switch branches manually before running"
        )

    # Serialize workers sharing this Termux/Debian filesystem. This prevents
    # two local worker processes from executing/publishing the same inbox item.
    lock_path = Path("/tmp/umi-bridge-worker.lock")
    with lock_path.open("w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise WorkerError("another bridge worker already holds the local lock") from exc
        while True:
            processed = process_pending()
            if not args.watch:
                if not processed:
                    print("No pending tasks.")
                return 0
            if not processed:
                print(f"No pending tasks; next poll in {args.interval}s.", flush=True)
                time.sleep(args.interval)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (WorkerError, subprocess.TimeoutExpired) as exc:
        print(f"worker error: {exc}", file=sys.stderr)
        raise SystemExit(1)
