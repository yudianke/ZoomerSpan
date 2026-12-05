"""Child-process targets for test_extract_proc.py (must be importable by a spawned interpreter)."""
import os
import time


def sleeper(conn, content, settings, file_hash):
    conn.send(("ok", {"pid": os.getpid()}))  # never reached in the timeout test: sleeps first
    conn.close()


def hang(conn, content, settings, file_hash):
    path = content.split(b"\n", 1)[-1].decode()  # content = optional header line + the path where the child records its pid
    with open(path, "w") as handle:
        handle.write(str(os.getpid()))
    time.sleep(600)


def crash(conn, content, settings, file_hash):
    os._exit(7)


def boom(conn, content, settings, file_hash):
    conn.send(("error", "ValueError"))
    conn.close()
