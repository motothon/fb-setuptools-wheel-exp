import os

from setuptools import Command, namespaces
from setuptools.archive_util import unpack_archive



from distutils import dir_util, log


class install_egg_info(namespaces.Installer, Command):
    """Install an .egg-info directory for the package"""

    description = "Install an .egg-info directory for the package"

    user_options = [
        ('install-dir=', 'd', "directory to install to"),
    ]























    def get_outputs(self):
        return self.outputs














