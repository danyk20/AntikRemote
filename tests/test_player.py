import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from antik_remote.catalog import load_channels, search
from antik_remote.player import Player


class CatalogTests(unittest.TestCase):
    def test_channel_lookup(self):
        channels = load_channels()
        self.assertEqual(search(channels, "markiza")[0].id, "markiza")
        self.assertEqual(search(channels, "STV 1")[0].name, "Jednotka")
        self.assertEqual(search(channels, ""), list(channels.values()))


class BrowserTests(unittest.IsolatedAsyncioTestCase):
    async def test_channel_switch_keeps_fullscreen_when_player_is_replaced(self):
        channels = load_channels()
        first, second = channels["stv_1"], channels["markiza"]
        with tempfile.TemporaryDirectory() as directory:
            player = Player(Path(directory), browser="chrome", headless=True)
            try:
                page = await player.open()

                async def guide(route):
                    await route.fulfill(content_type="text/html", body="""
                        <a href="/tv/stv_1" aria-current="page">Jednotka</a>
                        <a href="/tv/markiza">Markíza</a>
                        <div class="player"></div>
                        <script>
                        const canvas = document.createElement('canvas');
                        const ctx = canvas.getContext('2d');
                        setInterval(() => ctx.fillRect(0, 0, 10, 10), 50);
                        function mount() {
                            document.querySelector('.player').innerHTML =
                                '<div class="plyr"><video muted autoplay></video>' +
                                '<button data-plyr="fullscreen">Fullscreen</button></div>';
                            document.querySelector('video').srcObject = canvas.captureStream(20);
                        }
                        for (const link of document.querySelectorAll('a')) {
                            link.onclick = event => {
                                event.preventDefault();
                                document.querySelector('[aria-current]').removeAttribute('aria-current');
                                link.setAttribute('aria-current', 'page');
                                history.pushState({}, '', link.href);
                                setTimeout(mount, 750);
                            };
                        }
                        mount();
                        </script>""")

                await page.route("https://webtv.sk/**", guide)
                self.assertFalse((await player.tune(first, channels)).fullscreen)
                self.assertTrue((await player.set_fullscreen(True, channels)).fullscreen)
                await page.evaluate("""() => {
                    window.previousVideo = document.querySelector('video');
                    window.fullscreenChanges = [];
                    document.addEventListener('fullscreenchange', () =>
                        window.fullscreenChanges.push(Boolean(document.fullscreenElement)));
                }""")
                switched = await player.tune(second, channels)
                self.assertEqual(switched.playing_channel, second)
                self.assertTrue(switched.fullscreen)
                self.assertTrue(await page.evaluate("window.previousVideo !== document.querySelector('video')"))
                self.assertEqual(await page.evaluate("window.fullscreenChanges"), [])
                self.assertFalse((await player.set_fullscreen(False, channels)).fullscreen)
            finally:
                await player.close()

    async def test_switch_tracks_media_and_manual_navigation(self):
        channels = load_channels()
        with tempfile.TemporaryDirectory() as directory:
            player = Player(Path(directory), browser="chrome", headless=True)
            try:
                page = await player.open()

                async def guide(route):
                    path = urlsplit(route.request.url).path
                    # The browser plays real frames from a local canvas, with no ANTIK account.
                    await route.fulfill(content_type="text/html", body=f"""
                        <a aria-current="page" href="{path}">Selected</a>
                        <div class="plyr"><video muted></video>
                        <button data-plyr="play" onclick="document.querySelector('video').play()">Play</button></div>
                        <script>
                        const canvas = document.createElement('canvas');
                        const ctx = canvas.getContext('2d');
                        setInterval(() => ctx.fillRect(0, 0, 10, 10), 50);
                        document.querySelector('video').srcObject = canvas.captureStream(20);
                        </script>""")

                await page.route("https://webtv.sk/**", guide)
                for key in ["stv_1", "markiza"]:
                    status = await player.tune(channels[key], channels)
                    self.assertEqual(status.playing_channel, channels[key])
                    if key == "stv_1":
                        audio = await player.change_audio(channels[key], {"volume": 35})
                        self.assertEqual((audio.volume, audio.muted), (35, True))
                        await player.change_audio(channels[key], {"muted": False})
                    else:
                        self.assertEqual((status.volume, status.muted), (35, False))
                for delta, volume in [(7, 42), (-9, 33), (100, 100), (-100, 0)]:
                    audio = await player.change_audio(channels["markiza"], {"delta": delta})
                    self.assertEqual((audio.volume, audio.muted), (volume, False))
                await player.change_audio(channels["markiza"], {"muted": True})
                await player.change_audio(channels["markiza"], {"volume": 40})
                await page.evaluate("document.querySelector('video').pause()")
                paused = await player.observe(channels)
                self.assertEqual(paused.state, "paused")
                self.assertIsNone(paused.playing_channel)
                self.assertEqual((paused.volume, paused.muted), (40, True))
                await page.goto(channels["stv_1"].url)
                await page.locator("button").click()
                actual = await player.observe(channels)
                self.assertEqual(actual.playing_channel, channels["stv_1"])
                self.assertEqual((actual.volume, actual.muted), (40, True))
                await page.locator("a").evaluate("a => a.removeAttribute('aria-current')")
                self.assertIsNone((await player.observe(channels)).playing_channel)
                await page.close()
                idle = await player.observe(channels)
                self.assertEqual((idle.state, idle.volume, idle.muted), ("idle", None, None))
            finally:
                await player.close()
