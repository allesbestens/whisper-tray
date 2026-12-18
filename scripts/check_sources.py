"""Check Python 3.10 grammar and inline local documentation references."""
import ast
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

root = Path(__file__).resolve().parents[1]
python = [*root.glob('*.py'), *(root / 'tests').glob('*.py'), *(root / 'scripts').glob('*.py')]
markdown = [*root.glob('*.md'), *(root / 'docs').glob('*.md')]
for path in python:
    ast.parse(path.read_text(encoding='utf-8'), filename=str(path), feature_version=(3, 10))
for path in markdown:
    for link in re.findall(r'\]\(([^)\s]+)\)', path.read_text(encoding='utf-8')):
        address = urlsplit(link)
        if not address.scheme and not address.netloc and address.path:
            assert (path.parent / unquote(address.path)).is_file(), (path, link)
print(f'{len(python)} Python-Dateien und Links in {len(markdown)} Markdown-Dateien geprüft.')
