# py-cycle-map

A small, dependency-free Python CLI that maps resolvable in-project imports and identifies cyclic import groups. It reads source as text, parses it with Python's \`ast\` module, and never imports or runs the project being scanned.

## Requirements

Python 3.9 or newer. No third-party packages.

## Quick start

\`\`\`sh
python py_cycle_map.py examples/demo_app
\`\`\`

Expected summary (the absolute scan path will differ):

\`\`\`text
Python import map: /path/to/py-cycle-map/examples/demo_app
Modules: 3 | local import edges: 2 | cyclic groups: 0 | parse errors: 0
No cycles or parse errors found.
\`\`\`

The example's \`main.py\` imports \`pkg.helper\`; \`pkg/__init__.py\` also imports that helper relatively. To emit a machine-readable report:

\`\`\`sh
python py_cycle_map.py examples/demo_app --format json
\`\`\`

To make a detected cycle fail a CI step:

\`\`\`sh
python py_cycle_map.py src --fail-on-cycles
\`\`\`

That option returns status 1 when at least one cyclic group is found, otherwise 0. Invalid command-line paths are reported by argparse. Syntax and decoding problems appear in the report; they do not stop analysis of other modules.

## What it reports

- Each discovered module and its path relative to the scan root.
- Resolved local import edges (\`from\` module → \`to\` module).
- Strongly connected groups of modules that form import cycles, including self-import cycles.
- Files that could not be parsed and warnings such as duplicate module paths or invalid relative imports.

JSON has the keys \`root\`, \`modules\`, \`edges\`, \`cycles\`, \`parse_errors\`, and \`warnings\`. Output ordering is deterministic for the same tree.

## Resolution notes and limits

This is a static aid, not a complete Python import simulator. It resolves the longest in-tree module prefix found under the scan directory. For \`from package import item\`, it prefers an in-tree \`package.item\` module when present; otherwise it attributes the import to the local \`package\` module. Imports that cannot be matched to a scanned file are omitted (they may be standard-library, third-party, dynamically loaded, or outside the chosen root). Namespace directories without Python files are not represented as modules. Conditional imports are included because the source is parsed, not executed. Dynamic imports, runtime \`sys.path\` changes, platform-specific import hooks, and precise name binding are out of scope.

The scanner skips \`.git\`, \`.hg\`, \`.svn\`, \`__pycache__\`, \`.venv\`, \`venv\`, \`node_modules\`, \`build\`, and \`dist\` directories. Scan the parent of a package to give it an importable dotted name. A root-level \`__init__.py\` is skipped with a warning because the scan directory itself has no package name. If two files map to one module name, the lexically first relative path is analyzed and the ambiguity is reported.

## Tests

\`\`\`sh
python -m unittest discover -s tests -v
\`\`\`

The tests cover absolute and relative local imports, cyclic groups, malformed source, ignored generated/vendor directories, JSON output, and the CI exit status.

## License

MIT; see [LICENSE](LICENSE).
