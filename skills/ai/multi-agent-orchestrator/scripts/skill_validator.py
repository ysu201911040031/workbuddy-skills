"""Check this bundle's metadata, relative links and Python syntax, not runtime behavior."""
import re
from pathlib import Path


def validate(root):
    text = (root / "SKILL.md").read_text(encoding="utf-8")
    header = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not header:
        raise ValueError("missing metadata")
    fields = dict(line.split(": ", 1) for line in header[1].splitlines())
    if fields["name"] != root.name or not fields["description"].strip():
        raise ValueError("bad name or description")
    for file in [root / "SKILL.md", *root.glob("references/*.md")]:
        for link in re.findall(r"\]\(([^)]+)\)", file.read_text(encoding="utf-8")):
            if link.startswith("https://"):
                continue
            target = (file.parent / link).resolve()
            if root not in target.parents or not target.is_file():
                raise ValueError(f"invalid resource: {link}")
    for file in root.glob("scripts/*.py"):
        compile(file.read_text(encoding="utf-8"), str(file), "exec")


if __name__ == "__main__":
    validate(Path(__file__).resolve().parents[1])
    print("Metadata, references and syntax OK")
