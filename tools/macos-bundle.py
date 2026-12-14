"""Package a native Homebrew build as a locally signed, relocatable macOS app."""
from pathlib import Path
import shutil
import subprocess
import tempfile


def run(*args):
    subprocess.run(args, check=True)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def relocate(binary, libraries, sources):
    """Copy the dependency graph and rewrite all non-system install names."""
    run("lipo", "-verify_arch", "arm64", binary)
    names = output("otool", "-L", binary).splitlines()[1:]
    changes = []
    if binary.parent == libraries:
        changes.extend(["-id", "@loader_path/" + binary.name])
        names = names[1:]  # The first entry in a dylib is its own ID.
    for entry in names:
        name = entry.strip().split(" (compatibility version")[0]
        if name.startswith(("/usr/lib/", "/System/Library/")):
            continue
        source = Path(name)
        if not source.is_absolute():
            raise ValueError(f"Unresolved dependency of {binary}: {name}")
        bundle(source, libraries, sources)
        changes.extend(["-change", name, "@executable_path/../Libraries/" + source.name])
    if changes:
        run("install_name_tool", *changes, binary)


def bundle(source, libraries, sources):
    dest = libraries / source.name
    if dest in sources:
        if not source.samefile(sources[dest]):
            raise ValueError(f"Conflicting libraries named {source.name}")
        return
    sources[dest] = source
    shutil.copyfile(source, dest)
    dest.chmod(0o755)
    relocate(dest, libraries, sources)


def package(stage):
    run("make", "DESTDIR=" + str(stage), "install")
    app = stage / "Teo-ng.app"
    contents = app / "Contents"
    resources = contents / "Resources"
    libraries = contents / "Libraries"
    exe = contents / "MacOS/teo"
    for folder in (exe.parent, libraries, resources / "share"):
        folder.mkdir(parents=True)
    (stage / "usr/bin/teo").rename(exe)
    (stage / "usr/share/games/teo").rename(resources / "teo")
    (stage / "etc").rename(resources / "etc")
    locale = stage / "usr/share/locale"
    if locale.is_dir():
        locale.rename(resources / "share/locale")
    shutil.copyfile("data/teo.icns", resources / "teo.icns")
    shutil.copyfile("data/Info.plist", contents / "Info.plist")

    sources = {}
    relocate(exe, libraries, sources)
    # Homebrew's sdl2-compat loads SDL3 with dlopen, invisible to otool.
    if any("sdl2-compat" in str(path.resolve()) for path in sources.values()):
        sdl3 = Path(output("brew", "--prefix", "sdl3")) / "lib/libSDL3.dylib"
        bundle(sdl3, libraries, sources)

    for dylib in sources:
        run("codesign", "--force", "--sign", "-", dylib)
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    run(exe, "--help")
    run("ditto", "-c", "-k", "--keepParent", "--norsrc", app, "Teo-ng-arm64.zip")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="teo-") as directory:
        package(Path(directory))
