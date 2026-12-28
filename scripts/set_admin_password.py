"""Set or change the Dhana admin password (needed for the Admin pages / skill editor)."""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dhana import auth  # noqa: E402

if __name__ == "__main__":
    print("Set the Dhana admin password (at least 8 characters).")
    while True:
        p1 = getpass.getpass("New password: ")
        if len(p1) < 8:
            print("Too short, try again.")
            continue
        if getpass.getpass("Repeat password: ") != p1:
            print("Passwords do not match, try again.")
            continue
        break
    auth.set_password(p1)
    print("Saved. Existing admin logins were signed out.")
