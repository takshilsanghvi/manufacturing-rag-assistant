"""One-time, interactive first-admin setup. Run as a module from project root."""

from getpass import getpass

from backend.app.auth.passwords import hash_password
from backend.app.core.config import load_settings
from backend.app.persistence.accounts import Accounts
from backend.app.persistence.database import Database


def main():
    accounts = Accounts(Database(load_settings().sqlite_path))
    try:
        accounts.initialize()
        username = input("Administrator username (3-64 letters/digits/._-): ").strip()
        password = getpass("Administrator password: ")
        if password != getpass("Confirm password: "):
            raise ValueError("Passwords do not match.")
        accounts.create(username, hash_password(password), bootstrap=True)
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(f"Admin setup failed: {exc}") from exc
    print("Administrator created. You can now sign in; the password was not saved as plaintext.")


if __name__ == "__main__":
    main()
