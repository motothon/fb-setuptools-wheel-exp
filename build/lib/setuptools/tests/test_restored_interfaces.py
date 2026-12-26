"""Tests for the interfaces described in ``TASK.md`` (FeatureBench L1).

They cover command ``initialize_options`` defaults, ``bdist_wheel.get_abi_tag``
and ``pyprojecttoml.apply_configuration``.
"""

from __future__ import annotations

import sys
import sysconfig
from inspect import cleandoc

import pytest
from packaging import tags

from setuptools.command import bdist_wheel as bdist_wheel_mod
from setuptools.command.bdist_wheel import get_abi_tag
from setuptools.command.build_ext import build_ext as st_build_ext
from setuptools.command.install_egg_info import install_egg_info
from setuptools.config import pyprojecttoml
from setuptools.dist import Distribution
from setuptools.errors import FileError, InvalidConfigError

from distutils.command.build_ext import build_ext as du_build_ext
from distutils.command.build_scripts import build_scripts
from distutils.command.install_data import install_data
from distutils.command.install_headers import install_headers
from distutils.command.install_lib import install_lib


# --- initialize_options ---------------------------------------------------


def test_install_data_initialize_options():
    dist = Distribution({"data_files": [("share", ["a.txt"])]})
    cmd = install_data(dist)
    # ``Command.__init__`` resets ``force`` afterwards; check the method itself
    cmd.initialize_options()
    assert cmd.install_dir is None
    assert cmd.outfiles == []
    assert cmd.root is None
    assert cmd.force is False
    assert cmd.data_files == [("share", ["a.txt"])]
    assert cmd.data_files is dist.data_files
    assert cmd.warn_dir is True


def test_build_scripts_initialize_options():
    cmd = build_scripts(Distribution())
    for attr in ("build_dir", "scripts", "force", "executable"):
        assert getattr(cmd, attr) is None


def test_install_headers_initialize_options():
    cmd = install_headers(Distribution())
    cmd.initialize_options()
    assert cmd.install_dir is None
    assert cmd.force is False
    assert cmd.outfiles == []
    assert cmd.get_outputs() == []


def test_install_lib_initialize_options():
    cmd = install_lib(Distribution())
    cmd.initialize_options()
    assert cmd.install_dir is None
    assert cmd.build_dir is None
    assert cmd.force is False
    assert cmd.compile is None
    assert cmd.optimize is None
    assert cmd.skip_build is None


_DU_BUILD_EXT_NONE = (
    "extensions",
    "build_lib",
    "plat_name",
    "build_temp",
    "package",
    "include_dirs",
    "define",
    "undef",
    "libraries",
    "library_dirs",
    "rpath",
    "link_objects",
    "debug",
    "force",
    "compiler",
    "swig",
    "swig_cpp",
    "swig_opts",
    "user",
    "parallel",
)


def test_distutils_build_ext_initialize_options():
    cmd = du_build_ext(Distribution())
    for attr in _DU_BUILD_EXT_NONE:
        assert getattr(cmd, attr) is None, attr
    assert cmd.inplace is False


def test_setuptools_build_ext_initialize_options():
    cmd = st_build_ext(Distribution())
    # inherited options
    for attr in _DU_BUILD_EXT_NONE:
        assert getattr(cmd, attr) is None, attr
    assert cmd.inplace is False
    # setuptools-specific
    assert cmd.shlib_compiler is None
    assert cmd.shlibs == []
    assert cmd.ext_map == {}
    assert cmd.editable_mode is False


def test_install_egg_info_initialize_options():
    cmd = install_egg_info(Distribution())
    assert cmd.install_dir is None


def test_option_tables_preserved():
    assert install_data.boolean_options == ['force']
    assert [o[0] for o in install_data.user_options] == [
        'install-dir=',
        'root=',
        'force',
    ]
    assert install_lib.negative_opt == {'no-compile': 'compile'}
    assert du_build_ext.boolean_options == [
        'inplace',
        'debug',
        'force',
        'swig-cpp',
        'user',
    ]
    assert install_egg_info.user_options == [
        ('install-dir=', 'd', "directory to install to")
    ]


# --- get_abi_tag ----------------------------------------------------------


def _patch(monkeypatch, soabi, impl, debug=False):
    real = sysconfig.get_config_var

    def fake(name):
        return soabi if name == "SOABI" else real(name)

    monkeypatch.setattr(sysconfig, "get_config_var", fake)
    monkeypatch.setattr(tags, "interpreter_name", lambda: impl)
    if debug:
        monkeypatch.setattr(sys, "gettotalrefcount", lambda: 1, raising=False)
    else:
        monkeypatch.delattr(sys, "gettotalrefcount", raising=False)


@pytest.mark.parametrize(
    ("soabi", "impl", "debug", "expected"),
    [
        ("cp313-win_amd64", "cp", False, "cp313"),
        ("cp313-win_amd64", "cp", True, "cp313d"),
        ("cp313t-win_amd64", "cp", True, "cp313td"),
        ("cp313t-win_amd64", "cp", False, "cp313t"),
        ("cpython-312-x86_64-linux-gnu", "cp", False, "cp312"),
        ("cpython-313t-x86_64-linux-gnu", "cp", False, "cp313t"),
        ("cpython-312d-x86_64-linux-gnu", "cp", False, "cp312d"),
        ("pypy36-pp73", "pp", False, "pypy36_pp73"),
        ("pypy37-pp73-darwin", "pp", False, "pypy37_pp73"),
        ("graalpy231-310-native-x86_64-linux", "graalpy", False, "graalpy231_310_native"),
        ("unknown-python-310", "unknown-python", False, "unknown_python_310"),
    ],
)
def test_get_abi_tag(monkeypatch, soabi, impl, debug, expected):
    _patch(monkeypatch, soabi, impl, debug)
    assert get_abi_tag() == expected


def test_get_abi_tag_no_soabi_cpython_emulated(monkeypatch):
    def fake(name):
        return {"SOABI": None, "Py_DEBUG": 1}.get(name)

    monkeypatch.setattr(sysconfig, "get_config_var", fake)
    monkeypatch.setattr(tags, "interpreter_name", lambda: "cp")
    monkeypatch.setattr(tags, "interpreter_version", lambda: "39")
    assert get_abi_tag() == "cp39d"


def test_get_abi_tag_no_soabi_warns_when_flag_unset(monkeypatch):
    monkeypatch.setattr(sysconfig, "get_config_var", lambda name: None)
    monkeypatch.setattr(tags, "interpreter_name", lambda: "cp")
    monkeypatch.setattr(tags, "interpreter_version", lambda: "310")
    monkeypatch.delattr(sys, "gettotalrefcount", raising=False)
    with pytest.warns(RuntimeWarning, match="Config variable 'Py_DEBUG' is unset"):
        assert get_abi_tag() == "cp310"


def test_get_abi_tag_unknown_without_soabi(monkeypatch):
    monkeypatch.setattr(sysconfig, "get_config_var", lambda name: None)
    monkeypatch.setattr(tags, "interpreter_name", lambda: "other")
    assert get_abi_tag() is None


def test_get_tag_uses_abi_tag_for_platform_wheels(monkeypatch):
    # get_tag lower-cases get_abi_tag() for non-pure wheels.
    dist = Distribution({"name": "pkg", "version": "1.0"})
    cmd = bdist_wheel_mod.bdist_wheel(dist)
    cmd.ensure_finalized()
    cmd.root_is_pure = False
    impl, abi, plat = cmd.get_tag()
    assert abi == str(get_abi_tag()).lower()
    assert (impl, abi, plat) in {(t.interpreter, t.abi, t.platform) for t in tags.sys_tags()}


def test_wheel_dist_name_uses_safer_name_and_version():
    dist = Distribution({"name": "my-pkg.name", "version": "1.0-1"})
    cmd = bdist_wheel_mod.bdist_wheel(dist)
    assert cmd.wheel_dist_name == "my_pkg.name-1.0.post1"


# --- apply_configuration --------------------------------------------------


def _write(tmp_path, name, text):
    (tmp_path / name).write_text(cleandoc(text), encoding="utf-8")


def test_apply_configuration_dynamic_fields(tmp_path):
    _write(
        tmp_path,
        "pyproject.toml",
        """
        [project]
        name = "myproj"
        dynamic = ["version", "readme", "dependencies", "optional-dependencies"]

        [tool.setuptools]
        py-modules = ["mod"]

        [tool.setuptools.dynamic]
        version = {attr = "mod.__version__"}
        readme = {file = "README.md", content-type = "text/markdown"}
        dependencies = {file = "requirements.txt"}
        optional-dependencies.extra = {file = "extra.txt"}
        """,
    )
    _write(tmp_path, "mod.py", "__version__ = '4.2'")
    _write(tmp_path, "README.md", "# hello")
    _write(tmp_path, "requirements.txt", "# comment\nreq-a>=1\n\nreq-b")
    _write(tmp_path, "extra.txt", "req-c")

    dist = Distribution({"src_root": str(tmp_path)})
    result = pyprojecttoml.apply_configuration(dist, tmp_path / "pyproject.toml")

    assert result is dist
    assert dist.get_name() == "myproj"
    assert dist.get_version() == "4.2"
    assert dist.metadata.long_description == "# hello"
    assert dist.metadata.long_description_content_type == "text/markdown"
    assert dist.install_requires == ["req-a>=1", "req-b"]
    assert dist.extras_require == {"extra": ["req-c"]}
    assert dist.py_modules == ["mod"]
    assert {"README.md", "requirements.txt", "extra.txt"} <= dist._referenced_files


def test_apply_configuration_entry_points(tmp_path):
    _write(
        tmp_path,
        "pyproject.toml",
        """
        [project]
        name = "myproj"
        version = "1"

        [project.scripts]
        cli = "mod:main"

        [project.entry-points.grp]
        ep = "mod:obj"
        """,
    )
    dist = pyprojecttoml.apply_configuration(
        Distribution({"src_root": str(tmp_path), "py_modules": []}),
        tmp_path / "pyproject.toml",
    )
    assert dist.entry_points == {
        "grp": ["ep = mod:obj"],
        "console_scripts": ["cli = mod:main"],
    }


def test_apply_configuration_missing_file(tmp_path):
    with pytest.raises(FileError, match="does not exist"):
        pyprojecttoml.apply_configuration(Distribution(), tmp_path / "nope.toml")


def test_apply_configuration_invalid(tmp_path):
    _write(
        tmp_path,
        "pyproject.toml",
        """
        [project]
        name = "myproj"
        version = "1"
        requires = ["x"]
        """,
    )
    with pytest.raises(ValueError, match="invalid pyproject.toml config"):
        pyprojecttoml.apply_configuration(Distribution(), tmp_path / "pyproject.toml")


def test_apply_configuration_dynamic_not_configured(tmp_path):
    _write(
        tmp_path,
        "pyproject.toml",
        """
        [project]
        name = "myproj"
        version = "1"
        dynamic = ["classifiers"]
        """,
    )
    path = tmp_path / "pyproject.toml"
    with pytest.raises(InvalidConfigError, match="No configuration found for dynamic"):
        pyprojecttoml.apply_configuration(Distribution({"py_modules": []}), path)

    # ``ignore_option_errors`` silences the unresolved dynamic field
    dist = pyprojecttoml.apply_configuration(
        Distribution({"py_modules": []}), path, ignore_option_errors=True
    )
    assert dist.get_name() == "myproj"


def test_apply_configuration_ignore_errors_in_directive(tmp_path):
    _write(
        tmp_path,
        "pyproject.toml",
        """
        [project]
        name = "myproj"
        dynamic = ["version"]

        [tool.setuptools]
        py-modules = []

        [tool.setuptools.dynamic]
        version = {attr = "missing_module.__version__"}
        """,
    )
    path = tmp_path / "pyproject.toml"
    with pytest.raises(Exception):
        pyprojecttoml.apply_configuration(Distribution(), path)
    dist = pyprojecttoml.apply_configuration(
        Distribution(), path, ignore_option_errors=True
    )
    assert dist.get_name() == "myproj"


def test_apply_configuration_unrelated_pyproject_is_noop(tmp_path):
    _write(tmp_path, "pyproject.toml", "[tool.other]\nvalue = 42")
    dist = Distribution({"name": "keep"})
    assert pyprojecttoml.apply_configuration(dist, tmp_path / "pyproject.toml") is dist
    assert dist.get_name() == "keep"
