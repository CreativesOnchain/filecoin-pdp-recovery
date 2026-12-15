"""Stage the evidence layout repair in a new clone. No commit or push is made."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

REPO = "https://github.com/CreativesOnchain/filecoin-pdp-recovery.git"
BEFORE = "16e49a787d03861571c34db20b57597a24776902"
AFTER = "d345c677ade100f969ae8c6380c44ee62e7033e2"
PATCH_SHA256 = "88ccdf0b2dc3d7c107fe7c68505ad823d581a9a08a5147026b6c5f39e755a12a"
PATCH = Path(__file__).resolve().with_name("PDP-Upload-Fix.patch")

def git(folder, *args):
    return subprocess.check_output(["git", *args], cwd=folder, text=True).strip()

def prepare(folder, check_only):
    def checked(*args):
        return git(folder,*args)
    before = checked("rev-parse", "HEAD^{tree}")
    if before == AFTER:
        print("The public file layout already matches the verified release.")
    elif before != BEFORE:
        raise SystemExit("Repository changed. Stopped before applying the patch or running any project code.")
    elif check_only:
        raise SystemExit("The repair is not on the public main branch yet.")
    else:
        if hashlib.sha256(PATCH.read_bytes()).hexdigest()!=PATCH_SHA256:
            raise SystemExit("Unexpected patch checksum. Extract the original archive again.")
        checked("apply", "--index", "--check", str(PATCH))
        checked("apply", "--index", str(PATCH))
        print(checked("diff","--cached","--shortstat"))
    if checked("write-tree") != AFTER or checked("diff", "--name-only"):
        raise SystemExit("Unexpected file contents. Stopped before replay.")
    checked("diff","--cached","--check")
    subprocess.run([sys.executable, "-B", "reproduce.py"], cwd=folder, check=True)
    if before == AFTER:
        print("Public main verified. No changes needed.")
    else:
        print("Repair staged in",folder)
        print("No commit or push was made. See step 2 in READ-ME.txt.")

def main():
    if sys.version_info < (3, 11):
        raise SystemExit("Use Python 3.11 or later.")
    if sys.argv[1:] not in ([],["--verify"]):
        raise SystemExit("Usage: python prepare.py [--verify]")
    verify = bool(sys.argv[1:])
    def clone(folder):
        subprocess.run(["git","clone","--single-branch","--branch","main",
                        "-c","core.autocrlf=false", REPO,str(folder)],check=True)
        prepare(folder,verify)
    if verify:
        with tempfile.TemporaryDirectory(prefix="pdp-check-") as temp:
            clone(Path(temp)/"public")
    else:
        dest = PATCH.parent / "pdp-ready"
        if dest.exists():
            raise SystemExit("pdp-ready already exists. Use a fresh directory or run with --verify.")
        clone(dest)

if __name__=="__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Stopped. Check that Git is installed and the repository is reachable. {error}")
