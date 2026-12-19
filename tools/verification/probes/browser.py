"""Browser acceptance behavior."""

import json
import html
import urllib.error
import urllib.request
from . import dispatch
from .guest import record, wait_until, focus_window, windows, screenshot, user_command


def browser_state():
    with urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=2) as response:
        pages = json.load(response)
    for page in pages:
        if page.get('url') == 'file:///tmp/chromium-smoke.html' and page.get('title', '').startswith('DUX-VERIFY '):
            # Chromium's HTTP discovery endpoint HTML-escapes target titles.
            return json.loads(html.unescape(page['title'].removeprefix('DUX-VERIFY ')))
    return None


def focus_browser():
    browser = next(window for window in windows() if window.get('app_id', '').lower().startswith('chromium'))
    focus_window(browser['id'])
    assert browser_state(), 'The graphical verification page is unavailable.'


def file_chooser():
    wait_until(
        'Chromium file-picker request', lambda: (state := browser_state()) is not None and state['file'] == 'pending'
    )
    # Dux Files gives its portal dialogs their own app id; our session rule floats them.
    wait_until(
        'Dux Files handling Chromium open-file dialog as a floating window',
        lambda: any(
            window.get('app_id') == 'dev.duxlabs.files.chooser' and window.get('is_floating') for window in windows()
        ),
    )
    screenshot('02-file-chooser.png')


def captured_frame():
    state = browser_state()
    if state and state['capture'].startswith('error:'):
        raise RuntimeError(state['capture'])
    if state and state['capture'] == 'passed' and state['frames'] >= 3 and state['width'] > 0 and state['height'] > 0:
        pixels = state.get('pixels', {})
        if (
            pixels.get('nonBlack', 0) >= 10
            and pixels.get('maximum', 0) - pixels.get('minimum', 0) > 60
            and pixels.get('colors', 0) >= 8
        ):
            return state
    return False


def capture():
    state = wait_until('Chromium screen sharing producing nonblank video content', captured_frame)
    record('screen-sharing', state)
    screenshot('02-screen-sharing.png')


BROWSER_PAGE = """<!doctype html>
<meta charset="utf-8"><meta name="color-scheme" content="light dark">
<title>Dux verification loading</title>
<style>body { font: 24px sans-serif; color-scheme: light dark; padding: 40px; }
button { font: inherit; padding: 16px; } video, canvas { width: 500px; display: block; }
[hidden] { display: none !important; }</style>
<h1>Offline Dux verification</h1><p id="status"></p>
<button id="share" autofocus>Share a screen or window (C)</button>
<input id="picker" type="file" hidden><video muted autoplay></video><canvas hidden></canvas>
<script>
const media = matchMedia('(prefers-color-scheme: dark)');
const state = {scheme: '', changes: 0, capture: 'idle', frames: 0, width: 0, height: 0, file: 'idle'};
// Only Arabic glyphs here. Spaces and ASCII digits use the primary Latin font.
function arabicSample(family) {
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d');
  context.font = '36px ' + family;
  context.fillText('مرحبا١٢٣', 0, 75);
  return canvas.toDataURL();
}
state.arabicNaskh = arabicSample('system-ui') === arabicSample('Noto Naskh Arabic');
function publish() {
  state.scheme = media.matches ? 'dark' : 'light';
  document.title = 'DUX-VERIFY ' + JSON.stringify(state);
  document.getElementById('status').textContent = JSON.stringify(state);
}
media.addEventListener('change', () => { state.changes++; publish(); });
const picker = document.getElementById('picker');
picker.addEventListener('cancel', () => { state.file = 'cancelled'; publish(); });
picker.addEventListener('change', () => { state.file = 'selected:' + picker.files[0].name; publish(); });
document.addEventListener('keydown', event => {
  if (event.key === 'c') document.getElementById('share').click();
  if (event.key === 'o') { state.file = 'pending'; publish(); picker.click(); }
});
document.getElementById('share').onclick = async () => {
  state.capture = 'pending'; publish();
  try {
    const stream = await navigator.mediaDevices.getDisplayMedia({video: true, audio: false});
    const video = document.querySelector('video');
    video.srcObject = stream;
    const canvas = document.querySelector('canvas');
    canvas.width = 320; canvas.height = 200;
    const context = canvas.getContext('2d', {willReadFrequently: true});
    function sampleFrame() {
      try {
        state.frames++;
        state.width = video.videoWidth; state.height = video.videoHeight;
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
        let nonBlack = 0, minimum = 765, maximum = 0;
        const colors = new Set();
        for (let y = 8; y < canvas.height; y += 16) {
          for (let x = 8; x < canvas.width; x += 16) {
            const i = (y * canvas.width + x) * 4;
            const sum = pixels[i] + pixels[i+1] + pixels[i+2];
            if (sum > 60) nonBlack++;
            minimum = Math.min(minimum, sum); maximum = Math.max(maximum, sum);
            colors.add([pixels[i] >> 3, pixels[i+1] >> 3, pixels[i+2] >> 3].join(','));
          }
        }
        state.pixels = {nonBlack, minimum, maximum, colors: colors.size};
        if (state.frames >= 3 && nonBlack >= 10 && maximum - minimum > 60 && colors.size >= 8) {
          state.capture = 'passed'; canvas.hidden = false; video.hidden = true;
          stream.getTracks().forEach(track => track.stop());
        } else {
          video.requestVideoFrameCallback(sampleFrame);
        }
        publish();
      } catch (error) {
        state.capture = 'error: ' + error.name + ': ' + error.message; publish();
        stream.getTracks().forEach(track => track.stop());
      }
    }
    video.requestVideoFrameCallback(sampleFrame);
    await video.play();
  } catch (error) { state.capture = 'error: ' + error.name + ': ' + error.message; publish(); }
};
publish();
</script>
"""


def file_chooser_cancelled():
    wait_until(
        'Chromium file chooser cancellation',
        lambda: (state := browser_state()) is not None and state['file'] == 'cancelled',
    )


def capture_picker():
    wait_until(
        'GNOME screen-sharing source chooser',
        lambda: any(
            'portal' in window.get('app_id', '').lower() and window.get('title') == 'Share Screen'
            for window in windows()
        ),
    )
    screenshot('02-screen-share-picker.png')


def quiet_notifications():
    # Popups stack in the top-right corner, including Niri's own "Screenshot
    # captured" after every probe screenshot, and can cover Chromium's share
    # dialog when its window sits there. Do Not Disturb lapses on its own;
    # no later stage checks notifications.
    user_command('dms', 'ipc', 'call', 'notifications', 'enableDoNotDisturbFor', '10')
    user_command('dms', 'ipc', 'call', 'notifications', 'dismissAllPopups')


def capture_confirmable():
    def ready():
        # Enter must reach Chromium, not the closing portal dialog.
        if not any(
            window.get('is_focused') and window.get('app_id', '').lower().startswith('chromium') for window in windows()
        ):
            return False
        # Chromium previews the screen the portal granted through PipeWire.
        # Screenshots taken as soon as an active link from Niri's screencast
        # to Chromium appeared all showed Share enabled, some before the first
        # preview frame had drawn.
        nodes, links = {}, []
        for obj in json.loads(user_command('pw-dump', capture=True).stdout):
            info = obj.get('info') or {}
            if obj.get('type') == 'PipeWire:Interface:Node':
                props = info.get('props') or {}
                nodes[obj['id']] = (props.get('node.name'), props.get('media.class'))
            elif obj.get('type') == 'PipeWire:Interface:Link' and info.get('state') == 'active':
                links.append((info.get('output-node-id'), info.get('input-node-id')))
        return any(
            nodes.get(source) == ('niri', 'Stream/Output/Video')
            and nodes.get(sink) == ('chromium', 'Stream/Input/Video')
            for source, sink in links
        )

    wait_until('Chromium share dialog holding the portal screen', ready)


if __name__ == '__main__':
    dispatch(
        'browser',
        {
            'focus-browser': focus_browser,
            'file-chooser': file_chooser,
            'file-chooser-cancelled': file_chooser_cancelled,
            'capture': capture,
            'capture-source': lambda: screenshot('02-chromium-share-source.png'),
            'capture-picker': capture_picker,
            'capture-confirmable': capture_confirmable,
            'quiet-notifications': quiet_notifications,
        },
    )
