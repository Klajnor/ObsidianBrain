"""`git pull --ff-only` всех хранилищ; ключ хранилища берётся из GIT_SSH_COMMAND_<ИМЯ>.

Каталог без `.git` не ошибка: он пропускается.
"""

import sys

from common import VAULTS
from git_publish import _failure_reason, _run


def main() -> int:
    """Ошибка одного хранилища не останавливает остальные; код возврата 1 при сбое."""
    failed = 0
    for vault in VAULTS:
        if not (vault / ".git").exists():
            print(f"{vault.name}: пропуск, не git-репозиторий")
            continue
        try:
            result = _run(vault, "pull", "--ff-only", timeout=90)
        except RuntimeError as exc:
            print(f"{vault.name}: {exc}", file=sys.stderr)
            failed += 1
            continue
        if result.returncode:
            print(f"{vault.name}: {_failure_reason(result.stderr)}", file=sys.stderr)
            failed += 1
            continue
        print(f"{vault.name}: {result.stdout.strip() or 'уже актуально'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())