"""Create an installable VSIX from an explicit runtime file list."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_NS = "http://schemas.microsoft.com/developer/vsx-schema/2011"
TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"


def xml(element):
    return ET.tostring(element, encoding="utf-8", xml_declaration=True)


def package_manifest(manifest):
    package = ET.Element("PackageManifest", Version="2.0.0", xmlns=MANIFEST_NS)
    meta = ET.SubElement(package, "Metadata")
    ET.SubElement(meta, "Identity", Id=manifest["name"], Version=manifest["version"],
                  Publisher=manifest["publisher"], Language="en-US")
    ET.SubElement(meta, "DisplayName").text = manifest["displayName"]
    ET.SubElement(meta, "Description").text = manifest["description"]
    ET.SubElement(meta, "Categories").text = ", ".join(manifest["categories"])
    ET.SubElement(meta, "Tags").text = ",".join(manifest["keywords"])
    ET.SubElement(meta, "License").text = "extension/LICENSE"
    ET.SubElement(meta, "Icon").text = f"extension/{manifest['icon']}"
    props = ET.SubElement(meta, "Properties")
    ET.SubElement(props, "Property", Id="Microsoft.VisualStudio.Code.Engine", Value=manifest["engines"]["vscode"])
    source = manifest["repository"]["url"]
    for link, url in [("Source", source), ("GitHub", source), ("Support", manifest["bugs"]["url"]),
                      ("Learn", manifest["homepage"])]:
        ET.SubElement(props, "Property", Id=f"Microsoft.VisualStudio.Services.Links.{link}", Value=url)
    targets = ET.SubElement(package, "Installation")
    ET.SubElement(targets, "InstallationTarget", Id="Microsoft.VisualStudio.Code")
    ET.SubElement(package, "Dependencies")
    assets = ET.SubElement(package, "Assets")
    for name, path in [
        ("Manifest", "package.json"), ("Content.Details", "README.md"), ("Content.Changelog", "CHANGELOG.md"),
        ("Content.License", "LICENSE"), ("Icons.Default", manifest["icon"]),
    ]:
        family = "Code" if name == "Manifest" else "Services"
        ET.SubElement(assets, "Asset", Type=f"Microsoft.VisualStudio.{family}.{name}",
                      Path=f"extension/{path}", Addressable="true")
    return xml(package)


def main():
    manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    files = [ROOT / name for name in ("README.md", "CHANGELOG.md", "LICENSE", "package.json", "backend/run.py",
                                     "backend/mcp_server.py", manifest["icon"],
                                     "backend/requirements-minilm.txt")]
    for folder, pattern in [("out", "*.js"), ("backend/repolens_core", "*.py"), ("media", "*"),
                            ("demo/parcel_service", "*.py"), ("demo/parcel_service", "README.md"),
                            ("docs", "*.md"), ("docs", "walkthrough.html"), ("eval", "results-*.json")]:
        files.extend(file for file in (ROOT / folder).glob(pattern) if file.is_file())
    if not (ROOT / manifest["main"]).is_file():
        raise SystemExit("Compile the extension before packaging.")
    content_types = ET.Element("Types", xmlns=TYPES_NS)
    for suffix, mime in sorted({
        **{file.suffix[1:]: "application/octet-stream" for file in files},
        "vsixmanifest": "text/xml", "json": "application/json",
    }.items()):
        ET.SubElement(content_types, "Default", Extension=suffix, ContentType=mime)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    target = dist / f"{manifest['name']}-{manifest['version']}.vsix"
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        archive.writestr(ZipInfo("extension.vsixmanifest"), package_manifest(manifest), ZIP_DEFLATED)
        archive.writestr(ZipInfo("[Content_Types].xml"), xml(content_types), ZIP_DEFLATED)
        for file in sorted(files):
            info = ZipInfo("extension/" + file.relative_to(ROOT).as_posix())
            archive.writestr(info, file.read_bytes(), ZIP_DEFLATED)
    with ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise SystemExit("Package integrity check failed.")
    checksum = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".sha256").write_text(f"{checksum}  {target.name}\n", encoding="utf-8")
    print(f"{target.relative_to(ROOT)} ({target.stat().st_size:,} bytes)\nSHA-256 {checksum}")


if __name__ == "__main__":
    main()
