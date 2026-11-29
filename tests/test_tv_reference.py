import unittest

import numpy as np

from antik_remote.voice.tv_reference import (
    LoopbackReceiver,
    ReferenceBuffer,
    Resampler,
    find_loopback_device,
)


class BufferTests(unittest.TestCase):
    def test_push_and_read_keep_order(self):
        buf = ReferenceBuffer()
        buf.push(np.array([1, 2, 3], dtype=np.int16))
        buf.push(np.array([4, 5], dtype=np.int16))
        np.testing.assert_array_equal(buf.read(4), [1, 2, 3, 4])
        np.testing.assert_array_equal(buf.read(1), [5])

    def test_underrun_is_zero_padded(self):
        buf = ReferenceBuffer()
        buf.push(np.array([7, 8], dtype=np.int16))
        np.testing.assert_array_equal(buf.read(4), [7, 8, 0, 0])
        self.assertEqual(buf.buffered(), 0)

    def test_overflow_drops_oldest(self):
        buf = ReferenceBuffer(max_seconds=1.0)  # 16000 samples
        buf.push(np.arange(16000, dtype=np.int16))
        buf.push(np.full(10, 9, dtype=np.int16))
        self.assertEqual(buf.buffered(), 16000)
        self.assertEqual(buf.read(16000)[-1], 9)
        self.assertEqual(buf.read(1)[0], 0)  # only zero padding left

    def test_shift_positive_delays_and_negative_advances(self):
        buf = ReferenceBuffer()
        buf.push(np.array([1, 2, 3], dtype=np.int16))
        buf.shift(2)
        np.testing.assert_array_equal(buf.read(5), [0, 0, 1, 2, 3])
        buf.push(np.array([1, 2, 3], dtype=np.int16))
        buf.shift(-1)
        np.testing.assert_array_equal(buf.read(2), [2, 3])

    def test_active_after_push_only(self):
        buf = ReferenceBuffer()
        self.assertFalse(buf.active())
        buf.push(np.zeros(1, dtype=np.int16))
        self.assertTrue(buf.active())
        self.assertFalse(buf.active(within=-1))


class LoopbackTests(unittest.TestCase):
    DEVICES = [
        {"name": "Built-in Microphone", "max_input_channels": 2},
        {"name": "Built-in Output", "max_input_channels": 0},
        {"name": "BlackHole 2ch", "max_input_channels": 2},
    ]

    def test_finds_blackhole_input(self):
        self.assertEqual(find_loopback_device(devices=self.DEVICES), 2)
        self.assertEqual(find_loopback_device("blackhole", devices=self.DEVICES), 2)

    def test_output_only_device_does_not_count(self):
        self.assertIsNone(find_loopback_device("Built-in Output", devices=self.DEVICES))
        self.assertIsNone(find_loopback_device(devices=self.DEVICES[:2]))

    def test_callback_downmixes_and_resamples(self):
        receiver = LoopbackReceiver(ReferenceBuffer())
        receiver._resampler = Resampler(48000)
        stereo = np.zeros((2400, 2), dtype=np.int16)
        stereo[:, 0], stereo[:, 1] = 1000, 3000
        receiver._callback(stereo, 2400, None, None)
        self.assertEqual(receiver.packets, 1)
        self.assertEqual(receiver.buffer.buffered(), 800)

    def test_missing_device_runs_without_reference(self):
        receiver = LoopbackReceiver(ReferenceBuffer(), device="no such device").start()
        self.assertFalse(receiver.running())
        receiver.stop()


class ResamplerTests(unittest.TestCase):
    def test_no_drift_across_uneven_packets(self):
        from antik_remote.voice.tv_reference import Resampler

        for rate in (44100, 48000):
            resampler = Resampler(rate)
            total = sum(resampler.process(np.zeros(4096, dtype=np.int16)).size for _ in range(rate * 60 // 4096))
            expected = (rate * 60 // 4096) * 4096 * 16000 / rate
            self.assertLessEqual(abs(total - expected), 1, rate)

    def test_keeps_speech_band_and_removes_high_tone(self):
        from antik_remote.voice.tv_reference import Resampler

        t = np.arange(48000) / 48000
        low = (8000 * np.sin(2 * np.pi * 1000 * t)).astype(np.int16)
        high = (8000 * np.sin(2 * np.pi * 15000 * t)).astype(np.int16)
        for signal, keep in ((low, True), (high, False)):
            resampler = Resampler(48000)
            out = np.concatenate([resampler.process(signal[i:i + 4096]) for i in range(0, signal.size, 4096)])
            rms = np.sqrt(np.mean(out[1000:].astype(np.float64) ** 2))
            if keep:
                self.assertGreater(rms, 8000 / np.sqrt(2) * 0.9)
            else:
                self.assertLess(rms, 8000 / np.sqrt(2) * 0.05)


if __name__ == "__main__":
    unittest.main()
