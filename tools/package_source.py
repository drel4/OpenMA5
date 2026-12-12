"""Create a GitHub-ready source archive without requiring release artifacts."""
import hashlib
from pathlib import Path
import zipfile

from package_release import ROOT, ROOT_FILES, SOURCE_DIRS, SOURCE_SUFFIXES, TEST_SUPPORT


def main():
    files = {ROOT / name for name in (*ROOT_FILES, *TEST_SUPPORT)}
    for folder in SOURCE_DIRS:
        if folder == 'docs':
            continue  # Local historical reports are not part of the GitHub tree.
        for path in (ROOT / folder).rglob('*'):
            if path.is_file() and path.suffix.lower() in SOURCE_SUFFIXES and not any(
                part in ('__pycache__', '.gradle', '.git', 'build', 'downloads')
                for part in path.relative_to(ROOT / folder).parts
            ):
                files.add(path)
    destination = ROOT / 'package' / 'OpenMA5-GitHub-source.zip'
    destination.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(files):
            if not path.is_file():
                raise FileNotFoundError(path)
            archive.write(path, 'OpenMA5/' + path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        assert not any(Path(name).suffix.lower() in (
            '.keystore', '.jks', '.pem', '.key', '.exe', '.dll', '.apk', '.wav',
            '.obj', '.pdb', '.pyc', '.sf2', '.mmf', '.mid'
        ) for name in archive.namelist())
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.zip.sha256').write_text(
        digest + '  ' + destination.name + '\n', encoding='ascii')
    print('{}: {} source files, {} bytes'.format(destination, len(files), destination.stat().st_size))


if __name__ == '__main__':
    main()
