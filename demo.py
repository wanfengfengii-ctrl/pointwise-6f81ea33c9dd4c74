import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mix.service import serve_mix
from program.bootstrap import load_example_manifest
from relay import post_json, running
from speech.service import serve_speech


def call(port, route, body):
    status, result = post_json(port, route, body)
    if status != 200:
        raise RuntimeError(f'{route}: HTTP {status} {result}')
    return result


def main():
    manifest = load_example_manifest()
    with TemporaryDirectory(prefix='lecture-demo-') as directory:
        speech_db = Path(directory) / 'speech.sqlite3'
        mix_db = Path(directory) / 'broadcast.sqlite3'
        with running(serve_speech(speech_db)) as speech_port, running(serve_mix(mix_db, speech_port)) as port:
            seeded = call(port, '/examples/seed', {'example_ids': ['lecture']})
            show_id = seeded['examples'][0]['show_id']
            played = []
            for route, body in manifest['demonstration']:
                result = call(port, route, {'show_id': show_id, **body})
                if route == '/advance':
                    played.append(result)
            final = call(port, '/seal', {'show_id': show_id, 'request_id': 'show-close'})
            book = call(port, '/books/read', {'book_id': final['book_id']})
        with running(serve_speech(speech_db)) as speech_port, running(serve_mix(mix_db, speech_port)) as port:
            readback = call(port, '/books/read', {'book_id': final['book_id']})
            background = call(port, '/receipts', {'show_id': show_id, 'kind': 'background', 'request_id': 'bg5'})
        expected = [60, 20, 20, 20, 45]
        actual = [beat['gain'] for beat in played]
        downstream = {'gains': [beat['gain'] for beat in readback['beats']],
                      'after_restart': readback == book, 'last_preset': background['preset']}
        downstream_expected = {'gains': expected, 'after_restart': True, 'last_preset': 45}
        if actual != expected or downstream != downstream_expected:
            raise RuntimeError(f'lecture output differs: {actual!r}, {downstream!r}')
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v_overlap', 'input': manifest['demonstration'], 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream,
            'code_paths': ['background/schedule.py', 'mix/progression.py', 'mix/gain.py', 'review/readback.py'],
            'oracle': '拍 1 静音取 60，拍 2 至 4 有实送取 20，拍 5 静音取拍 4 生效的 45。',
        }, ensure_ascii=False))
        print(json.dumps(readback, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
