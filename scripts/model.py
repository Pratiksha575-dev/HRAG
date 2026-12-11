"""Choose which AI model VYOMA answers with, and carry a model to a PC without internet. Standard library only.

    HRAG_model.bat                      menu (double-click)
    HRAG_model.bat list                 installed models, the current one marked
    HRAG_model.bat use qwen3.5:9b       answer with this model (restart the server afterwards)
    HRAG_model.bat pack gpt-oss:20b E:\\models-to-carry
    HRAG_model.bat add E:\\models-to-carry
Only the HRAG_CHAT_MODEL line of .env is ever changed; documents need nothing, because search uses its own model."""
from __future__ import annotations

import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
SETTING = "HRAG_CHAT_MODEL"


def store() -> Path:
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def manifest_path(name: str) -> Path:
    name, _, tag = name.partition(":")
    parts = name.split("/")
    if len(parts) == 1:
        parts = ["registry.ollama.ai", "library"] + parts
    elif len(parts) == 2:
        parts = ["registry.ollama.ai"] + parts
    return Path("manifests", *parts, tag or "latest")


def installed(root: Path) -> list:
    """Model names found on disk, without needing Ollama to be running."""
    out = []
    for path in sorted((root / "manifests").glob("**/*")):
        if path.is_file():
            parts = list(path.relative_to(root / "manifests").parts)
            if parts[:2] == ["registry.ollama.ai", "library"]:
                parts = parts[2:]
            elif parts[0] == "registry.ollama.ai":
                parts = parts[1:]
            out.append("/".join(parts[:-1]) + ":" + parts[-1])
    return out


def current(env: Path) -> str:
    if env.is_file():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith(SETTING + "="):
                return line.split("=", 1)[1].strip()
    return ""


def use(name: str, env: Path) -> None:
    """Rewrite one line of .env; every other line is kept exactly."""
    lines = env.read_text(encoding="utf-8-sig").splitlines() if env.is_file() else []
    new = f"{SETTING}={name}"
    at = [i for i, line in enumerate(lines) if line.strip().startswith(SETTING + "=")]
    if at:
        lines[at[-1]] = new
    else:
        lines.append(new)
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")


def files_of(root: Path, name: str) -> list:
    """The manifest of a model and every data file it names, relative to the model folder."""
    rel = manifest_path(name)
    if not (root / rel).is_file():
        raise SystemExit(f"{name} is not installed here. Installed: {', '.join(installed(root)) or 'none'}")
    data = json.loads((root / rel).read_text(encoding="utf-8"))
    digests = [data["config"]["digest"]] + [layer["digest"] for layer in data["layers"]]
    return [rel] + [Path("blobs", d.replace(":", "-")) for d in dict.fromkeys(digests)]


def copy(files: list, source: Path, target: Path) -> int:
    total = 0
    for i, rel in enumerate(files, 1):
        src, dst = source / rel, target / rel
        size = src.stat().st_size
        total += size
        if dst.is_file() and dst.stat().st_size == size and rel.parts[0] == "blobs":
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        print(f"  copying {i} of {len(files)} ({size / 1e9:.2f} GB)...", flush=True)
        shutil.copyfile(src, dst)
    return total


def pack(name: str, folder: Path) -> None:
    total = copy(files_of(store(), name), store(), folder / "models")
    print(f"{name} ({total / 1e9:.1f} GB) is in {folder}. On the other PC run:  HRAG_model.bat add <that folder>")
    print("The other PC needs an Ollama as new as this one, or newer.")


def add(folder: Path) -> None:
    source = folder / "models" if (folder / "models").is_dir() else folder
    names = installed(source)
    if not names:
        raise SystemExit(f"No packed model found in {folder}")
    for name in names:
        copy(files_of(source, name), source, store())
        print(f"Added {name}. Restart Ollama if it does not show it.")


def show(env: Path) -> list:
    now = current(env)
    names = [n for n in installed(store()) if "embed" not in n]
    try:
        with urllib.request.urlopen("http://localhost:11434/api/version", timeout=3) as r:
            print("Ollama", json.loads(r.read())["version"])
    except OSError:
        print("Ollama is not running.")
    print(f"Answering with: {now or '(default llama3.1:8b)'}\n")
    for i, n in enumerate(names, 1):
        print(f"  {i}. {n}{'   <- current' if now in (n, n.removesuffix(':latest')) else ''}")
    return names


def main(args: list) -> None:
    if args[:1] == ["list"]:
        show(ENV_FILE)
    elif args[:1] == ["use"] and len(args) == 2:
        files_of(store(), args[1])                                   # refuses a model that is not installed
        use(args[1], ENV_FILE)
        print(f"VYOMA will answer with {args[1]}. Restart the HRAG server.")
    elif args[:1] == ["pack"] and len(args) == 3:
        pack(args[1], Path(args[2]))
    elif args[:1] == ["add"] and len(args) == 2:
        add(Path(args[1]))
    elif not args:
        names = show(ENV_FILE)
        choice = input("\nNumber of the model to use (Enter = leave as it is): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(names):
            main(["use", names[int(choice) - 1]])
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
