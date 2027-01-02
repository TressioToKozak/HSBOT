"""The whole program in its hidden mode: policy, drawing, gestures, decoding, verified moves."""
import pytest

from season15 import app as A

pytestmark = pytest.mark.skipif(not A.default_model().is_file(), reason='needs runs/season15/best_agent.pt')
BASE = ['app', '--no-mouse', '--speed', '60', '--countdown', '0', '--between', '0.1', '--exit-when-done']


@pytest.fixture
def run(monkeypatch, tmp_path):
    def start(*args):
        apps, init = [], A.App.__init__
        monkeypatch.setattr(A, 'ROOT', tmp_path)
        monkeypatch.setattr(A.App, '__init__', lambda self, a: (apps.append(self), init(self, a))[1])
        model = A.Path(A.__file__).parents[1] / 'runs/season15/best_agent.pt'
        monkeypatch.setattr('sys.argv', BASE + ['--model', str(model), *args])
        return A.main(), apps[0]
    return start


def stop_after(monkeypatch, moves):
    original = A.App.perform

    def perform(self, action):
        original(self, action)
        if self.counts['moves'] == moves:
            self.stop('test')
    monkeypatch.setattr(A.App, 'perform', perform)


def test_plays_consecutive_matches(run):
    code, app = run('--games', '2', '--seed', '500')
    assert code == 0 and [r['seed'] for r in app.results] == [500, 501]
    assert all(1 <= r['placement'] <= 8 and r['verified'] > 30 for r in app.results)
    assert app.counts['moves'] == sum(r['verified'] for r in app.results)


def test_stop_applies_nothing_more(run, monkeypatch):
    stop_after(monkeypatch, 10)
    code, app = run('--games', '1', '--seed', '7')
    assert code == 3 and app.counts['moves'] == app.match.verified == 10 and not app.results


def test_disturbed_gestures_pause_instead_of_failing(run, monkeypatch):
    stop_after(monkeypatch, 3)
    broken, pauses = [7], []
    release, ready = A.App.on_release, A.App.wait_ready

    def on_release(self, event):
        if broken[0]:
            broken[0] -= 1
            event.x = event.y = 3
        release(self, event)

    def wait_ready(self):
        if self.paused:
            pauses.append(self.counts['moves'])
            self.paused = False
        ready(self)
    monkeypatch.setattr(A.App, 'on_release', on_release)
    monkeypatch.setattr(A.App, 'wait_ready', wait_ready)
    code, app = run('--games', '1', '--seed', '7')
    assert code == 3 and pauses == [0] and app.counts == dict(moves=3, retries=7)
