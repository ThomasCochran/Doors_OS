# Porch's Python sources. tests/test_packaging.py checks this list is complete.
python.install_sources(
  files('__init__.py', '__main__.py', 'cli.py', 'cli_output.py'),
  subdir: 'porch',
)
python.install_sources(
  files('core/__init__.py', 'core/appimage.py', 'core/appstream.py', 'core/bundle.py', 'core/config.py', 'core/deb.py', 'core/detect.py', 'core/download.py', 'core/errors.py', 'core/flatpak_backend.py', 'core/flatpakref.py', 'core/inspect.py', 'core/installed.py', 'core/installer.py', 'core/integration.py', 'core/log.py', 'core/metadata.py', 'core/packagekit.py', 'core/paths.py', 'core/permissions.py', 'core/preflight.py', 'core/registry.py', 'core/shortcuts.py', 'core/squashfs.py', 'core/store.py', 'core/units.py', 'core/versions.py', 'core/windows.py', 'core/wine.py'),
  subdir: 'porch' / 'core',
)
python.install_sources(
  files('gui/__init__.py', 'gui/application.py', 'gui/dialogs.py', 'gui/installed_view.py', 'gui/pages.py', 'gui/preferences.py', 'gui/status_views.py', 'gui/store_view.py', 'gui/tasks.py', 'gui/uninstall_wizard.py', 'gui/widgets.py', 'gui/window.py', 'gui/windows_view.py', 'gui/wizard.py'),
  subdir: 'porch' / 'gui',
)
install_data(
  'data/io.github.darktardigrade.Porch.desktop',
  'data/windows-alternatives.json',
  install_dir: python.get_install_dir() / 'porch' / 'data',
)
install_data(
  'data/icons/io.github.darktardigrade.Porch.svg',
  'data/icons/io.github.darktardigrade.Porch-symbolic.svg',
  install_dir: python.get_install_dir() / 'porch' / 'data' / 'icons',
)
