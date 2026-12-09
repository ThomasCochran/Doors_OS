desktop_file = files('../src/porch/data/io.github.darktardigrade.Porch.desktop')
install_data(desktop_file, install_dir: datadir / 'applications')

metainfo_file = files('io.github.darktardigrade.Porch.metainfo.xml')
install_data(metainfo_file, install_dir: datadir / 'metainfo')

install_data('../src/porch/data/icons/io.github.darktardigrade.Porch.svg',
             install_dir: datadir / 'icons' / 'hicolor' / 'scalable' / 'apps')
install_data('../src/porch/data/icons/io.github.darktardigrade.Porch-symbolic.svg',
             install_dir: datadir / 'icons' / 'hicolor' / 'symbolic' / 'apps')

desktop_validate = find_program('desktop-file-validate', required: false)
if desktop_validate.found()
  test('validate desktop file', desktop_validate, args: [desktop_file])
endif
appstreamcli = find_program('appstreamcli', required: false)
if appstreamcli.found()
  test('validate metainfo', appstreamcli, args: ['validate', '--no-net', metainfo_file])
endif
