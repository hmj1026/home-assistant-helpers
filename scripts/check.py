#!/usr/bin/env python3
"""Repository checks to run before opening a pull request.

Usage: scripts/check.py [--evals [extra `claude plugin eval` args...]]

Without --evals: layout rules, skill cross-references, and Claude Code's plugin
validator on the plugin and the marketplace. With --evals: also runs the eval
suite (paid; runs scaffold scripts).
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "domotics-helpers"
SKILL = PLUGIN / "skills" / "ha-dashboard-studio"
SHIPPABLE = {".md", ".json", ".yaml", ".yml", ".txt", ".png"}

errors: list[str] = []


def fail(msg: str) -> None:
    errors.append(msg)


def check_plugin_ships_no_scripts() -> None:
    for path in PLUGIN.rglob("*"):
        if path.is_dir() or path.name in {"LICENSE", ".DS_Store"}:
            continue
        if path.suffix not in SHIPPABLE:
            fail(
                f"{path.relative_to(ROOT)}: the shipped plugin may hold only "
                f"{sorted(SHIPPABLE)} files (no scripts). Put scaffolding and "
                "tooling under evals/ or scripts/ at the repository root."
            )


def check_eval_cases() -> None:
    expected = "../../plugins/domotics-helpers"
    for case in sorted((ROOT / "evals").glob("*/case.yaml")):
        text = case.read_text()
        if not re.search(rf"^plugins:\s*\n\s*-\s*{re.escape(expected)}\s*$", text, re.M):
            fail(f"{case.relative_to(ROOT)}: must load the plugin with `plugins:\\n  - {expected}`.")
        if "scaffold_script: place-files.sh" in text:
            script = case.parent / "place-files.sh"
            if "fixtures/" not in script.read_text():
                fail(f"{script.relative_to(ROOT)}: must seed the working directory from evals/fixtures/.")
        if not list((case.parent / "graders").glob("*.md")):
            fail(f"{case.parent.relative_to(ROOT)}: needs at least one grader in graders/.")


def check_marketplace() -> None:
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    for entry in market.get("plugins", []):
        src = entry.get("source")
        if isinstance(src, str) and not (ROOT / src).is_dir():
            fail(f"marketplace.json: plugin {entry.get('name')!r} source {src!r} is not a directory.")


def slug(heading: str) -> str:
    s = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return s.replace(" ", "-")


def headings(md: Path, level: str = "#+") -> list[str]:
    return [m.group(1) for m in re.finditer(rf"^{level} (.+)$", md.read_text(), re.M)]


def table_row_ids(text: str, row_label: str) -> set[str]:
    m = re.search(rf"^\| `{row_label}` \| (.+?) \|", text, re.M)
    return set(re.findall(r"`([\w-]+)`", m.group(1))) if m else set()


def check_skill_references() -> None:
    skill_md = (SKILL / "SKILL.md").read_text()
    for md in sorted(SKILL.rglob("*.md")):
        for ref, anchor in re.findall(r"`?(references/[\w-]+\.md)(?:#([\w-]+))?", md.read_text()):
            target = SKILL / ref
            if not target.exists():
                fail(f"{md.relative_to(ROOT)}: links to missing {ref}.")
            elif anchor and anchor not in {slug(h) for h in headings(target)}:
                fail(f"{md.relative_to(ROOT)}: {ref}#{anchor} has no matching heading.")

    style_files = {p.stem for p in (SKILL / "styles").glob("*.yaml")}
    for p in (SKILL / "styles").glob("*.yaml"):
        if not re.search(rf"^id: {re.escape(p.stem)}$", p.read_text(), re.M):
            fail(f"{p.relative_to(ROOT)}: `id:` must equal the file name ({p.stem}).")
    pairs = {
        "style": (style_files, "styles/*.yaml"),
        "layout": ({h for h in headings(SKILL / "references/layouts.md", "##")} - {"The first view"},
                   "references/layouts.md ## headings"),
        "palette": ({h for h in headings(SKILL / "references/palettes.md", "##")} - {"Check for every palette"},
                    "references/palettes.md ## headings"),
    }
    for label, (defined, where) in pairs.items():
        listed = table_row_ids(skill_md, label)
        if listed != defined:
            fail(f"SKILL.md `{label}` options {sorted(listed)} differ from {where} {sorted(defined)}.")
    pitched = set(re.findall(r"^\| `([\w-]+)` \|", (SKILL / "references/concepts.md").read_text(), re.M))
    if pitched != style_files:
        fail(f"references/concepts.md style cards {sorted(pitched)} differ from styles/*.yaml {sorted(style_files)}.")
    density_hdr = re.search(r"^\| \| (`.+)$", (SKILL / "references/cards.md").read_text(), re.M)
    density = set(re.findall(r"`([\w-]+)`", density_hdr.group(1))) if density_hdr else set()
    if table_row_ids(skill_md, "density") != density:
        fail("SKILL.md `density` options differ from the density table in references/cards.md.")


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd), flush=True)
    if subprocess.run(cmd, cwd=ROOT).returncode != 0:
        fail(f"`{' '.join(cmd)}` failed.")


def main() -> int:
    check_plugin_ships_no_scripts()
    check_eval_cases()
    check_marketplace()
    check_skill_references()
    run(["claude", "plugin", "validate", "--strict", "--profile", "directory", str(PLUGIN)])
    run(["claude", "plugin", "validate", "--strict", str(ROOT)])
    if len(sys.argv) > 1 and sys.argv[1] == "--evals":
        run(["claude", "plugin", "eval", "--scaffold", "--allow-tools", "Write", "Edit", "Bash", *sys.argv[2:]])
    for e in errors:
        print(f"check: {e}", file=sys.stderr)
    print("check: OK" if not errors else f"check: {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
