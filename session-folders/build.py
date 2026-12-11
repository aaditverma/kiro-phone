#!/usr/bin/env python3
"""Pack Session Folders into a .vsix (a zip) without Node.js or npm, laid out the way
`vsce package` lays it out: the files under extension/, README.md as readme.md, and
the files .vscodeignore names left out. Prints the package's path.

  python3 session-folders/build.py [OUTPUT_FOLDER]

The package lands in OUTPUT_FOLDER, or next to this file. Install it with
  kiro --install-extension <the printed path>
(./setup --folders does both), then reload each Kiro window, and quit and reopen Kiro
for Agent Focus."""
import fnmatch
import json
import os
import sys
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
TYPES = {".css": "text/css", ".js": "application/javascript", ".json": "application/json",
         ".md": "text/markdown", ".png": "image/png", ".svg": "image/svg+xml", ".txt": "text/plain"}


def ignored_patterns():
    try:
        lines = open(os.path.join(HERE, ".vscodeignore"), encoding="utf-8").read().splitlines()
    except OSError:
        lines = []
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")] + [".vscodeignore", "*.vsix"]


def is_ignored(rel, patterns):
    for p in patterns:
        if p.endswith("/**"):
            if rel.startswith(p[:-2]):
                return True
        elif "/" in p:
            if fnmatch.fnmatch(rel, p):
                return True
        elif fnmatch.fnmatch(os.path.basename(rel), p):
            return True
    return False


def files():
    """(path on disk, path in the package) for every file that goes in, sorted."""
    patterns = ignored_patterns()
    out = []
    for root, dirs, names in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for n in sorted(names):
            full = os.path.join(root, n)
            rel = os.path.relpath(full, HERE).replace(os.sep, "/")
            if is_ignored(rel, patterns):
                continue
            inside = "readme.md" if rel.lower() == "readme.md" else rel
            out.append((full, "extension/" + inside))
    return sorted(out, key=lambda x: x[1])


def manifest(pkg):
    tags = "keybindings" if (pkg.get("contributes") or {}).get("keybindings") else ""
    has_readme = os.path.exists(os.path.join(HERE, "README.md"))
    readme = ('\n      <Asset Type="Microsoft.VisualStudio.Services.Content.Details" '
              'Path="extension/readme.md" Addressable="true" />') if has_readme else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id="{escape(pkg['name'])}" Version="{escape(pkg['version'])}" Publisher="{escape(pkg['publisher'])}" />
    <DisplayName>{escape(pkg.get('displayName') or pkg['name'])}</DisplayName>
    <Description xml:space="preserve">{escape(pkg.get('description') or '')}</Description>
    <Tags>{tags}</Tags>
    <Categories>{escape(','.join(pkg.get('categories') or ['Other']))}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{escape(pkg['engines']['vscode'])}" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionDependencies" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionPack" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace" />
      <Property Id="Microsoft.VisualStudio.Code.LocalizedLanguages" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.EnabledApiProposals" Value="" />
      <Property Id="Microsoft.VisualStudio.Code.ExecutesCode" Value="true" />
      <Property Id="Microsoft.VisualStudio.Services.GitHubFlavoredMarkdown" Value="true" />
      <Property Id="Microsoft.VisualStudio.Services.Content.Pricing" Value="Free"/>
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />{readme}
  </Assets>
</PackageManifest>
"""


def build(out_dir=None):
    pkg = json.load(open(os.path.join(HERE, "package.json"), encoding="utf-8"))
    entries = files()
    exts = sorted({os.path.splitext(inside)[1].lower() for _, inside in entries} | {".vsixmanifest"})
    types = "".join(f'<Default Extension="{e}" ContentType="{TYPES.get(e, "text/xml" if e == ".vsixmanifest" else "application/octet-stream")}"/>'
                    for e in exts)
    out_dir = out_dir or HERE
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{pkg['name']}-{pkg['version']}.vsix")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="utf-8"?>\n'
                   f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">{types}</Types>\n')
        z.writestr("extension.vsixmanifest", manifest(pkg))
        for full, inside in entries:
            z.write(full, inside)
    return out


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
