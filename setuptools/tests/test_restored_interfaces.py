"""Tests for the interfaces listed in TASK.md (command initialisation,
wheel ABI tags and ``pyproject.toml`` application)."""

from __future__ import annotations

import os
import sysconfig
import textwrap
import zipfile

import pytest

from setuptools.command import bdist_wheel as bw
from setuptools.command.bdist_wheel import get_abi_tag
from setuptools.config.pyprojecttoml import apply_configuration
from setuptools.dist import Distribution
from setuptools.errors import FileError, InvalidConfigError

from distutils.command.build_ext import build_ext as orig_build_ext
from distutils.command.build_scripts import build_scripts
from distutils.command.install_data import install_data
from distutils.command.install_headers import install_headers
from distutils.command.install_lib import install_lib as orig_install_lib


# ---------------------------------------------------------------- get_abi_tag
@pytest.mark.parametrize(
    ("impl", "soabi", "debug", "expected"),
    [
        ("cp", "cpython-313-x86_64-linux-gnu", False, "cp313"),
        ("cp", "cpython-313t-x86_64-linux-gnu", False, "cp313t"),
        ("cp", "cp314-win_amd64", False, "cp314"),
        ("cp", "cp314t-win_amd64", False, "cp314t"),
        ("cp", "cp314-win_amd64", True, "cp314d"),
        ("pp", "pypy36-pp73-x86_64-linux-gnu", False, "pypy36_pp73"),
        ("graalpy", "graalpy231-310-native-x86_64-linux", False, "graalpy231_310_native"),
        ("xx", "foo.bar-baz", False, "foo_bar_baz"),
        ("xx", None, False, None),
    ],
)
def test_get_abi_tag_from_soabi(monkeypatch, impl, soabi, debug, expected):
    real = sysconfig.get_config_var
    monkeypatch.setattr(
        bw.sysconfig,
        "get_config_var",
        lambda name: soabi if name == "SOABI" else real(name),
    )
    monkeypatch.setattr(bw.tags, "interpreter_name", lambda: impl)
    if debug:
        monkeypatch.setattr(bw.sys, "gettotalrefcount", lambda: 0, raising=False)
    else:
        monkeypatch.delattr(bw.sys, "gettotalrefcount", raising=False)
    assert get_abi_tag() == expected


@pytest.mark.parametrize(("py_debug", "suffix"), [(1, "d"), (0, "")])
def test_get_abi_tag_without_soabi_cpython(monkeypatch, py_debug, suffix):
    values = {"SOABI": None, "Py_DEBUG": py_debug}
    monkeypatch.setattr(bw.sysconfig, "get_config_var", values.get)
    monkeypatch.setattr(bw.tags, "interpreter_name", lambda: "cp")
    monkeypatch.setattr(bw.tags, "interpreter_version", lambda: "39")
    assert get_abi_tag() == f"cp39{suffix}"


def test_get_abi_tag_warns_when_py_debug_unset(monkeypatch):
    monkeypatch.setattr(bw.sysconfig, "get_config_var", lambda name: None)
    monkeypatch.setattr(bw.tags, "interpreter_name", lambda: "cp")
    monkeypatch.setattr(bw.tags, "interpreter_version", lambda: "39")
    monkeypatch.delattr(bw.sys, "gettotalrefcount", raising=False)
    with pytest.warns(RuntimeWarning, match="Py_DEBUG"):
        assert get_abi_tag() == "cp39"


def test_get_abi_tag_current_interpreter_is_str():
    tag = get_abi_tag()
    assert isinstance(tag, str) and tag
    assert "-" not in tag and "." not in tag


# ------------------------------------------------------ initialize_options
@pytest.fixture
def dist():
    return Distribution({
        "name": "demo",
        "data_files": [("share", ["a.txt"])],
        "headers": ["h.h"],
    })


def test_install_data_initialize_options(dist):
    cmd = install_data(dist)
    # Command.__init__ resets ``force`` afterwards; check the method itself
    cmd.initialize_options()
    assert cmd.install_dir is None
    assert cmd.outfiles == []
    assert cmd.root is None
    assert cmd.force is False
    assert cmd.data_files == [("share", ["a.txt"])]
    assert cmd.warn_dir is True


def test_build_scripts_initialize_options(dist):
    cmd = build_scripts(dist)
    assert (cmd.build_dir, cmd.scripts, cmd.force, cmd.executable) == (None,) * 4


def test_install_headers_initialize_options(dist):
    cmd = install_headers(dist)
    # Command.__init__ resets ``force`` afterwards; check the method itself
    cmd.initialize_options()
    assert cmd.install_dir is None
    assert cmd.force is False
    assert cmd.outfiles == []


def test_distutils_build_ext_initialize_options(dist):
    cmd = orig_build_ext(dist)
    none_attrs = (
        "extensions build_lib plat_name build_temp package include_dirs define undef "
        "libraries library_dirs rpath link_objects debug force compiler swig "
        "swig_cpp swig_opts user parallel"
    ).split()
    assert {a: getattr(cmd, a) for a in none_attrs} == dict.fromkeys(none_attrs)
    assert cmd.inplace is False


def test_install_lib_initialize_options(dist):
    cmd = orig_install_lib(dist)
    # Command.__init__ resets ``force`` afterwards; check the method itself
    cmd.initialize_options()
    for attr in ("install_dir", "build_dir", "compile", "optimize", "skip_build"):
        assert getattr(cmd, attr) is None
    assert cmd.force is False


def test_install_lib_finalize_rejects_bad_optimize(dist):
    cmd = dist.get_command_obj("install_lib")
    cmd.optimize = "7"
    with pytest.raises(Exception, match="optimize must be 0, 1, or 2"):
        cmd.finalize_options()


def test_setuptools_build_ext_initialize_options(dist):
    cmd = dist.get_command_obj("build_ext")
    assert cmd.shlib_compiler is None
    assert cmd.shlibs == []
    assert cmd.ext_map == {}
    assert cmd.editable_mode is False
    assert cmd.extensions is None  # inherited distutils option


def test_install_egg_info_initialize_options(dist):
    cmd = dist.get_command_obj("install_egg_info")
    assert cmd.install_dir is None


def test_install_data_and_headers_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "h.h").write_text("h", encoding="utf-8")
    d = Distribution({
        "name": "demo",
        "data_files": [("share", ["a.txt"]), ("empty", [])],
        "headers": ["h.h"],
    })
    d.script_name = "setup.py"
    target = tmp_path / "target"

    data = install_data(d)
    data.install_dir = str(target)
    data.root = data.force = None
    data.ensure_finalized()
    data.run()
    assert (target / "share" / "a.txt").is_file()
    assert str(target / "empty") in data.get_outputs()

    headers = install_headers(d)
    headers.install_dir = str(target / "inc")
    headers.ensure_finalized()
    headers.run()
    assert headers.get_outputs() == [str(target / "inc" / "h.h")]


# ---------------------------------------------------- apply_configuration
def _write(path, text):
    path.write_text(textwrap.dedent(text), encoding="utf-8")


def test_apply_configuration_dynamic_fields(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    _write(pkg / "__init__.py", "__version__ = '1.2.3'\n")
    _write(tmp_path / "README.md", "# Hello\n")
    _write(tmp_path / "reqs.txt", "# comment\nrequests>=2\n\nattrs\n")
    _write(
        tmp_path / "pyproject.toml",
        """
        [project]
        name = "demo-proj"
        dynamic = ["version", "readme", "dependencies", "entry-points", "scripts"]

        [tool.setuptools]
        packages = ["pkg"]

        [tool.setuptools.dynamic]
        version = {attr = "pkg.__version__"}
        readme = {file = ["README.md"], content-type = "text/markdown"}
        dependencies = {file = "reqs.txt"}
        entry-points = {file = "eps.ini"}
        """,
    )
    _write(tmp_path / "eps.ini", "[console_scripts]\ndemo = pkg:main\n")

    d = Distribution()
    result = apply_configuration(d, tmp_path / "pyproject.toml")

    assert result is d
    assert d.get_name() == "demo-proj"
    assert d.get_version() == "1.2.3"
    assert d.metadata.long_description == "# Hello\n"
    assert d.metadata.long_description_content_type == "text/markdown"
    assert d.install_requires == ["requests>=2", "attrs"]
    assert d.entry_points["console_scripts"] == ["demo = pkg:main"]
    assert d.packages == ["pkg"]
    assert {"README.md", "reqs.txt"} <= set(d._referenced_files)


def test_apply_configuration_missing_file(tmp_path):
    with pytest.raises(FileError, match="does not exist"):
        apply_configuration(Distribution(), tmp_path / "pyproject.toml")


def test_apply_configuration_invalid(tmp_path):
    _write(tmp_path / "pyproject.toml", "[project]\nname = 42\n")
    with pytest.raises(ValueError, match="invalid pyproject.toml config"):
        apply_configuration(Distribution(), tmp_path / "pyproject.toml")


def test_apply_configuration_missing_dynamic_source(tmp_path):
    _write(
        tmp_path / "pyproject.toml",
        '[project]\nname = "x"\nversion = "1"\ndynamic = ["readme"]\n',
    )
    with pytest.raises(InvalidConfigError, match="dynamic 'readme'"):
        apply_configuration(Distribution(), tmp_path / "pyproject.toml")


def test_apply_configuration_ignore_option_errors(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write(
        tmp_path / "pyproject.toml",
        """
        [project]
        name = "x"
        dynamic = ["version"]

        [tool.setuptools]
        py-modules = []

        [tool.setuptools.dynamic]
        version = {attr = "does_not_exist.__version__"}
        """,
    )
    with pytest.raises(Exception):
        apply_configuration(Distribution(), tmp_path / "pyproject.toml")
    d = apply_configuration(
        Distribution(), tmp_path / "pyproject.toml", ignore_option_errors=True
    )
    assert d.get_name() == "x"


def test_apply_configuration_unrelated_file_is_noop(tmp_path):
    _write(tmp_path / "pyproject.toml", "[tool.black]\nline-length = 88\n")
    d = Distribution({"name": "keep"})
    assert apply_configuration(d, tmp_path / "pyproject.toml") is d
    assert d.get_name() == "keep"


# ---------------------------------------------------------- bdist_wheel e2e
def test_bdist_wheel_pure_python(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    _write(pkg / "__init__.py", "x = 1\n")
    _write(tmp_path / "hdr.h", "/* h */\n")
    _write(tmp_path / "data.txt", "d\n")
    _write(
        tmp_path / "pyproject.toml",
        """
        [project]
        name = "My.Pkg"
        version = "1.0-beta"

        [tool.setuptools]
        packages = ["pkg"]
        data-files = {share = ["data.txt"]}
        """,
    )
    d = Distribution()
    d.script_name = "setup.py"
    d.script_args = ["-q", "bdist_wheel", "--dist-dir", str(tmp_path / "dist")]
    d.parse_config_files()
    d.parse_command_line()
    d.run_commands()

    (whl,) = os.listdir(tmp_path / "dist")
    assert whl == "my_pkg-1.0b0-py3-none-any.whl"
    with zipfile.ZipFile(tmp_path / "dist" / whl) as zf:
        names = set(zf.namelist())
    assert "pkg/__init__.py" in names
    assert "my_pkg-1.0b0.data/data/share/data.txt" in names
    assert "my_pkg-1.0b0.dist-info/METADATA" in names
    assert "my_pkg-1.0b0.dist-info/WHEEL" in names


# ------------------------------------------- distutils compiler customisation
class _FakeUnixCompiler:
    compiler_type = 'unix'

    def __init__(self):
        from distutils.compilers.C.unix import Compiler

        self.executables = Compiler.executables
        self.exes = {}

    def set_executables(self, **kw):
        self.exes.update(kw)


def test_customize_compiler_env_cflags_replace_config(monkeypatch):
    from distutils import sysconfig as dsc

    dsc.get_config_vars()
    sc_vars = {
        'AR': 'sc_ar',
        'CC': 'sc_cc',
        'CXX': 'sc_cxx',
        'ARFLAGS': '--sc-arflags',
        'CFLAGS': '--sc-cflags',
        'CCSHARED': '--sc-ccshared',
        'LDSHARED': 'sc_ldshared',
        'LDCXXSHARED': 'sc_ldcxxshared',
        'SHLIB_SUFFIX': 'sc_shutil_suffix',
    }
    for key, value in sc_vars.items():
        monkeypatch.setitem(dsc._config_vars, key, value)
    monkeypatch.setattr(dsc, '_customize_macos', lambda: None)
    env = {
        'AR': 'env_ar',
        'CC': 'env_cc',
        'CPP': 'env_cpp',
        'CXX': 'env_cxx --env-cxx-flags',
        'LDSHARED': 'env_ldshared',
        'LDFLAGS': '--env-ldflags',
        'ARFLAGS': '--env-arflags',
        'CFLAGS': '--env-cflags',
        'CPPFLAGS': '--env-cppflags',
    }
    for key in ('CXXFLAGS', 'LDCXXSHARED', 'RANLIB'):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    comp = _FakeUnixCompiler()
    dsc.customize_compiler(comp)
    assert comp.exes['archiver'] == 'env_ar --env-arflags'
    assert comp.exes['preprocessor'] == 'env_cpp --env-cppflags'
    assert comp.exes['compiler'] == 'env_cc --env-cflags --env-cppflags'
    assert comp.exes['compiler_so'] == 'env_cc --env-cflags --env-cppflags --sc-ccshared'
    assert comp.exes['compiler_cxx'] == 'env_cxx --env-cxx-flags --sc-cflags --env-cppflags'
    assert comp.exes['linker_so'] == 'env_ldshared --env-ldflags --env-cflags --env-cppflags'
    assert comp.exes['linker_exe'] == 'env_cc'


def test_unix_cxx_link_does_not_duplicate_compiler(monkeypatch):
    from distutils.compilers.C.unix import Compiler

    cc = Compiler()
    cc.set_executables(
        compiler_cxx='ccache g++-4.2',
        linker_so_cxx='ccache g++-4.2 -bundle -undefined dynamic_lookup',
        linker_exe='ccache gcc-4.2',
        linker_exe_cxx='ccache g++-4.2',
    )
    calls = []
    monkeypatch.setattr(cc, 'spawn', calls.append)
    monkeypatch.setattr(cc, '_need_link', lambda *a: True)
    monkeypatch.setattr(cc, 'mkpath', lambda *a: None)

    cc.link(None, [], 'a.out', target_lang='c++')
    assert calls[-1][:5] == ['ccache', 'g++-4.2', '-bundle', '-undefined', 'dynamic_lookup']
    cc.link_executable([], 'a.out', target_lang='c++')
    assert calls[-1][:4] == ['ccache', 'g++-4.2', '-o', cc.executable_filename('a.out')]
