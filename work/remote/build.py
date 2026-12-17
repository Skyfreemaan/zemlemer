"""Export an isolated two-file NSPD worker for one supported CI host."""
import argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CONFIGS = {'sourcecraft': '.sourcecraft/ci.yaml', 'gitverse': '.gitverse/workflows/nspd.yaml'}
FILES = ('work/daily/geo_source.py', 'work/daily/cadastre.py', 'work/publish/evidence.py', 'work/src/cities.js')


def build(provider, destination):
    dest = Path(destination).expanduser().resolve()
    if dest == REPO or REPO in dest.parents:
        raise ValueError('Укажите новую папку вне репозитория')
    config = dest / CONFIGS[provider]
    source = (HERE / 'worker.py.in').read_text(encoding='utf-8')
    files = []
    for name in FILES:
        path = REPO / name
        if path.is_symlink() or path.resolve() != path:
            raise ValueError('Неожиданная ссылка')
        data = path.read_text(encoding='utf-8')
        # Keep each reviewed file readable in the standalone Python script.
        value = "r'''" + data + "'''" if "'''" not in data and data.endswith('\n') else repr(data)
        files.append('    ' + repr(name) + ': ' + value + ',')
    source = source.replace('@BUNDLE@', '\n'.join(files))
    template = (HERE / (provider + '.yaml.in')).read_text(encoding='utf-8')
    dest.mkdir(parents=True, exist_ok=False)
    config.parent.mkdir(parents=True)
    (dest / 'worker.py').write_text(source, encoding='utf-8')
    config.write_text(template, encoding='utf-8')
    print(dest / 'worker.py')
    print(config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Собрать отдельную проверку НСПД')
    parser.add_argument('provider', choices=CONFIGS)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    build(args.provider, args.destination)
