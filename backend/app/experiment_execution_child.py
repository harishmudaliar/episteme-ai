"""Small stdio-free subprocess entry point for bounded experiment targets."""
import importlib
import json
import sys
import traceback


class ResultWriter:
    def __init__(self, result_path: str):
        self.result_path = result_path

    def send(self, value):
        with open(self.result_path, 'w', encoding='utf-8') as handle:
            json.dump(value, handle, allow_nan=False)

    def close(self):
        pass


def main(request_path: str, result_path: str):
    writer = ResultWriter(result_path)
    try:
        with open(request_path, encoding='utf-8') as handle:
            request = json.load(handle)
        target = importlib.import_module(request['module'])
        for name in request['qualname'].split('.'):
            target = getattr(target, name)
        target(writer, *request.get('arguments', []))
    except BaseException as exc:
        try:
            writer.send({'error': str(exc)[:2000] or type(exc).__name__})
        except Exception:
            pass


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(2)
    main(sys.argv[1], sys.argv[2])
