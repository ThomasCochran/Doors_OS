project(
  'porch',
  version: '0.1.0',
  license: 'GPL-3.0-or-later',
  meson_version: '>= 0.62.0',
)

app_id = 'io.github.darktardigrade.Porch'
python = import('python').find_installation('python3')
if not python.language_version().version_compare('>= 3.11')
  error('Porch needs Python 3.11 or newer')
endif

prefix = get_option('prefix')
datadir = prefix / get_option('datadir')

subdir('src/porch')
subdir('data')

conf = configuration_data()
conf.set('PYTHON', python.full_path())
conf.set('PYTHONDIR', python.get_install_dir())
configure_file(
  input: 'bin/porch.in',
  output: 'porch',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

test(
  'unit tests',
  python,
  args: ['-m', 'pytest', '-q', '-p', 'no:cacheprovider', '-m', 'not network',
         '--basetemp', meson.current_build_dir() / 'pytest-tmp'],
  workdir: meson.project_source_root(),
  env: ['PYTHONPATH=' + meson.project_source_root() / 'src'],
  timeout: 300,
)
