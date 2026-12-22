import os, tarfile, time

BACKUP_DIR = "/root/illumoria-backups"
PATHS = ["/etc/illumoria-manager", "/etc/ssh/sshd_config.d/illumoria-manager.conf"]

def create_backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    name = "illumoria-backup-%s.tar.gz" % time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(BACKUP_DIR, name)
    with tarfile.open(path, "w:gz") as tar:
        for p in PATHS:
            if os.path.exists(p):
                tar.add(p, arcname=p.lstrip("/"))
    os.chmod(path, 0o600)
    return path

def list_backups():
    if not os.path.isdir(BACKUP_DIR):
        return []
    return sorted(os.path.join(BACKUP_DIR, f) for f in os.listdir(BACKUP_DIR)
                  if f.endswith(".tar.gz"))

def restore_backup(path):
    with tarfile.open(path, "r:gz") as tar:
        for member in tar.getmembers():
            if member.name.startswith("/") or ".." in member.name.split("/"):
                raise ValueError("unsafe path in archive: " + member.name)
        tar.extractall("/")
    return True
